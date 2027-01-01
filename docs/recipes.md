# Recipes

Each example is complete and is run by the tests of this project.

| Recipe | Uses |
| --- | --- |
| [Bind the parts of a request](#bind-the-parts-of-a-request) | `get_field_metadata`, declared paths |
| [Hide secrets of a dataclass](#hide-secrets-of-a-dataclass) | the adapter, `strict=True` |
| [Validate with a configured marker](#validate-with-a-configured-marker) | fields of a marker |
| [Describe the columns of a table](#describe-the-columns-of-a-table) | several fields, one pass |
| [Inject the arguments of a function](#inject-the-arguments-of-a-function) | `find_in_mapping` |
| [Check a class when it is defined](#check-a-class-when-it-is-defined) | `find_unresolved` |
| [Keep the answer](#keep-the-answer) | `functools.cache` |
| [Give a marked type a name](#give-a-marked-type-a-name) | `type` aliases |
| [Skip class variables](#skip-class-variables) | `is_classvar` |
| [Use objects of another library](#use-objects-of-another-library) | extraction and `isinstance` |

## Bind the parts of a request

One pass over the class tells where every field comes from:

```python
from typing import Annotated

from magic_marker import Marker, get_field_metadata

SOURCES = ("path", "query", "body")


class Source(Marker, paths=SOURCES):
    pass


class UpdateUser:
    user_id: Annotated[int, Source.path]
    notify: "Annotated[bool, Source.query]"
    name: Annotated[str, Source.body]


def bind(cls: type, request: dict[str, dict[str, object]]) -> object:
    command = cls()
    for name, metadata in get_field_metadata(cls).items():
        for source in SOURCES:
            if Source(source) in metadata:
                setattr(command, name, request[source][name])
    return command


command = bind(
    UpdateUser,
    {
        "path": {"user_id": 7},
        "query": {"notify": True},
        "body": {"name": "Ada"},
    },
)
assert (command.user_id, command.notify, command.name) == (7, True, "Ada")
```

## Hide secrets of a dataclass

`asdict` also converts nested dataclasses, while `find_fields` answers for one
class. So every level has to be asked:

```python
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Annotated

from magic_marker import Marker
from magic_marker.dataclasses import find_fields


class Secret(Marker):
    pass


@dataclass
class Account:
    login: str
    password: Annotated[str, Secret]
    token: Annotated[str, Secret] | None = None


@dataclass
class Team:
    owner: Account
    members: list[Account] = field(default_factory=list)


def redact(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        hidden = find_fields(type(value), Secret, strict=True)
        return {
            f.name: "***"
            if f.name in hidden
            else redact(getattr(value, f.name))
            for f in fields(value)
        }
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [redact(item) for item in value]
    return value


ada = {"login": "ada", "password": "***", "token": "***"}
assert redact(Account("ada", "qwerty")) == ada
assert redact(Team(Account("ada", "qwerty"), [Account("ada", "x")])) == {
    "owner": ada,
    "members": [ada],
}
```

`strict=True` turns a marker that cannot be resolved into an error instead of a
leak. Keys of a dictionary and objects of other classes are returned as they
are.

## Validate with a configured marker

A search tells that the marker is there. `get_field_metadata` returns it with
its fields:

```python
from typing import Annotated

from magic_marker import Marker, get_field_metadata


class MaxLen(Marker):
    value: int


class Post:
    title: "Annotated[str, MaxLen(value=5)]"
    text: str


def too_long(cls: type, data: dict[str, str]) -> list[str]:
    return [
        name
        for name, metadata in get_field_metadata(cls).items()
        for item in metadata
        if isinstance(item, MaxLen) and len(data[name]) > item.value
    ]


assert too_long(Post, {"title": "Hello", "text": "..."}) == []
assert too_long(Post, {"title": "Hello!", "text": "..."}) == ["title"]
```

## Skip class variables

```python
from typing import Annotated, ClassVar

from magic_marker import (
    Marker,
    find_fields,
    get_field_annotations,
    is_classvar,
)

key = Marker("key")


class Row:
    table: ClassVar[Annotated[str, key]] = "rows"
    id: Annotated[int, key]


annotations = get_field_annotations(Row)
assert find_fields(Row, key) == ["table", "id"]
assert [
    name
    for name in find_fields(Row, key)
    if not is_classvar(annotations[name], Row)
] == ["id"]
```

## Describe the columns of a table

A marker with several fields replaces a small configuration language:

```python
from typing import Annotated

from magic_marker import Marker, get_field_metadata


class Column(Marker):
    type: str
    primary: bool = False
    null: bool = False


class User:
    id: Annotated[int, Column(type="INTEGER", primary=True)]
    email: "Annotated[str, Column(type='TEXT')]"
    note: Annotated[str | None, Column(type="TEXT", null=True)]
    cached_name: str


def create_table(cls: type) -> str:
    lines = []
    for name, metadata in get_field_metadata(cls).items():
        for column in metadata:
            if isinstance(column, Column):
                line = f"{name} {column.type}"
                line += " PRIMARY KEY" if column.primary else ""
                line += "" if column.null or column.primary else " NOT NULL"
                lines.append(line)
    return f"CREATE TABLE {cls.__name__.lower()} ({', '.join(lines)})"


assert create_table(User) == (
    "CREATE TABLE user (id INTEGER PRIMARY KEY, email TEXT NOT NULL, note TEXT)"
)
```

## Inject the arguments of a function

```python
from collections.abc import Callable
from typing import Annotated

from magic_marker import Marker, find_in_mapping


class Inject(Marker):
    pass


class Services:
    """Strings in the annotations use the names of this module."""

    clock = "12:00"


def call(function: Callable[..., object], **given: object) -> object:
    names = find_in_mapping(
        function.__annotations__, Inject, Services, strict=True
    )
    injected = {name: getattr(Services, name) for name in names}
    return function(**injected, **given)


def greet(name: str, clock: "Annotated[str, Inject]") -> str:
    return f"{clock} Hello, {name}"


assert call(greet, name="Ada") == "12:00 Hello, Ada"
```

## Check a class when it is defined

A base class can refuse a subclass whose annotations leave a doubt, with a
list of names that are fine:

```python
from typing import Annotated

from magic_marker import Marker, find_unresolved


class Secret(Marker):
    pass


class Entity:
    known_types: frozenset[str] = frozenset({"Decimal"})

    def __init_subclass__(cls) -> None:
        super().__init_subclass__()
        for name, parts in find_unresolved(cls).items():
            if unknown := set(parts) - cls.known_types:
                raise TypeError(f"{cls.__name__}.{name}: {sorted(unknown)}")


class Account(Entity):
    balance: "Decimal"
    password: "Annotated[str, Secret]"


try:

    class Broken(Entity):
        password: "Annotated[str, Secert]"

except TypeError as error:
    assert str(error) == "Broken.password: ['Secert']"
else:
    raise AssertionError
```

A name that is defined further down in the module is still unknown at this
moment. If you need those, check all classes once the program has started.

## Keep the answer

The library does not remember results, because it cannot know when a module or a
model changes. You do:

```python
from functools import cache
from typing import Annotated

from magic_marker import Marker, find_fields


class Secret(Marker):
    pass


@cache
def secret_fields(cls: type) -> tuple[str, ...]:
    return tuple(find_fields(cls, Secret, strict=True))


class User:
    password: Annotated[str, Secret]


assert secret_fields(User) == ("password",)
assert secret_fields(User) is secret_fields(User)
```

Return a tuple, so that no caller changes the list of all others. `cache` keeps
the class alive, which matters only if you create classes all the time.

## Give a marked type a name

```python
from typing import Annotated

from magic_marker import Marker, find_fields


class Secret(Marker):
    pass


type Hidden[T] = Annotated[T, Secret]


class User:
    password: Hidden[str]
    pins: "list[Hidden[int]]"


assert find_fields(User, Secret) == ["password", "pins"]
assert find_fields(User, Hidden) == ["password", "pins"]
```

Type checkers see `password` as a `str`. A function that returns
`Annotated[...]` would not work: a call is no type for them, and it is not run
in a string.

## Use objects of another library

Any object can be metadata. A search compares it by identity, so to find all
objects of a class, read the metadata:

```python
from dataclasses import dataclass
from typing import Annotated

from magic_marker import get_field_metadata


@dataclass(frozen=True)
class Gt:
    value: int


class Order:
    amount: Annotated[int, Gt(0)]
    note: str


limits = {
    name: [item.value for item in metadata if isinstance(item, Gt)]
    for name, metadata in get_field_metadata(Order).items()
}
assert limits == {"amount": [0], "note": []}
```

In quoted annotations such a call [is left out](metadata.md#what-a-string-gives).
