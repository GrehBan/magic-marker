# magic-marker

`magic-marker` finds metadata in annotations without evaluating annotation
strings. It is for frameworks that inspect classes at import time, when some
annotations are still text or refer to types that do not exist yet.

## Contents

- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [The API](#the-api)
- [Markers](#markers)
- [One annotation](#one-annotation)
- [A mapping of annotations](#a-mapping-of-annotations)
- [Fields of a class](#fields-of-a-class)
- [Shallow search](#shallow-search)
- [Strict search](#strict-search)
- [Reading metadata](#reading-metadata)
- [Detecting `ClassVar`](#detecting-classvar)
- [Reading annotations](#reading-annotations)
- [How strings are resolved](#how-strings-are-resolved)
- [Recipes](#recipes)
- [How it works](#how-it-works)
- [Design decisions](#design-decisions)
- [Optimizations](#optimizations)
- [Type checkers](#type-checkers)
- [Testing](#testing)
- [Performance report](#performance-report)
- [Code quality report](#code-quality-report)
- [Known limits](#known-limits)
- [Development](#development)
- [License](#license)

## Requirements

- Python 3.13 or newer
- No runtime dependencies

## Installation

From a local checkout:

```bash
uv sync --dev
```

Or install it in another environment, from GitHub:

```bash
pip install "magic-marker @ git+https://github.com/GrehBan/magic-marker"
```

Do not install `magic-marker` from PyPI: that is another project with the same
name.

[CHANGELOG.md](CHANGELOG.md) lists what each version changes.

## Quick start

```python
from typing import Annotated

from magic_marker import Marker, find_fields


class Request(Marker, paths=("body", "query.page")):
    """Markers for request-related fields."""


class CreateUser:
    name: "Annotated[str, Request.body]"
    page: Annotated[int, Request.query.page]


assert find_fields(CreateUser, Request.body) == ["name"]
assert find_fields(CreateUser, Request.query.page) == ["page"]
```

## The API

Every search takes what is searched first and what to find second. A *target*
is a marker, any other object used as `Annotated` metadata, or a PEP 695 alias.

| Search in | Call | Returns |
| --- | --- | --- |
| one annotation | `has_metadata(annotation, target, owner)` | `bool` |
| a mapping of annotations | `find_in_mapping(annotations, target, owner)` | names |
| a class | `find_fields(cls, target)` | names |
| a dataclass | `magic_marker.dataclasses.find_fields(cls, target)` | names |
| a pydantic model | `magic_marker.pydantic.find_fields(cls, target)` | names |

`owner` is the class whose names a string annotation may use. `find_fields`
works it out from the class. The functions for a class have the same
names and arguments in the package and in both submodules, and raise
`TypeError` for anything that is not such a class.

The rest of the package:

| Name | Purpose |
| --- | --- |
| `get_metadata(annotation, owner)` | The metadata of one annotation |
| `get_field_metadata(cls)` | The metadata of every attribute |
| `get_field_annotations(cls)` | The annotations that `find_fields` searches |
| `find_unresolved(cls)` | What a search cannot read, by attribute |
| `Marker`, or `M` for short | Base class for markers |
| `marker.exists(annotation, owner)` | Short form of `has_metadata` |
| `is_classvar(annotation, owner)` | Check whether it is a `ClassVar` |
| `UnknownMarkerError` | A marker path that was not declared |
| `AnnotationTooComplexError` | A string too deeply nested to parse |
| `UnresolvedAnnotationError` | A strict search could not read a part of an annotation |

## Markers

A marker has a class and a dotted name. Subclass `Marker` and list the paths
you use, so that a misspelling is an error:

```python
from magic_marker import Marker, UnknownMarkerError


class Request(Marker, paths=("body", "query.page")):
    pass


assert Request.query.page == Request("query.page")

try:
    Request.bdy
except UnknownMarkerError as error:
    assert str(error) == "Request does not declare 'bdy'"
```

Declaring a path also declares its prefixes, here `query`. A subclass keeps the
paths of its parent and may add more. `UnknownMarkerError` is a subclass of
`AttributeError`.

The check happens when the code runs. Static type checkers still accept any
attribute.

### Open marker classes

Without `paths`, every public name is a valid path segment:

```python
from magic_marker import Marker


class Field(Marker):
    pass


assert repr(Field.user.id) == "Field('user.id')"
assert Field.usre != Field.user  # a misspelling is just another marker
```

Names that start with `_` always raise `AttributeError`. A path cannot pass
through an attribute that the marker really has, such as the `exists` method or
a field of a subclass. A class with `paths` cannot declare `exists` at all.
`name` is an ordinary segment: `Field.user.name` is a marker.

A class also finds what `type` defines, so `Field.mro` is a method, and a
declared path cannot start with `mro`.

A child marker is built as `cls(name)`. If a subclass takes more arguments,
give them defaults: a child does not inherit the values of its parent.

### Configuring a marker

Calling a marker returns a copy with some of its fields replaced. A field is an
attribute that the class or the instance already has:

```python
from typing import Annotated

from magic_marker import Marker, find_fields, get_field_metadata


class Field(Marker):
    max_len: int = 0


class User:
    name: Annotated[str, Field.title(max_len=80)]


assert find_fields(User, Field.title) == ["name"]
assert get_field_metadata(User)["name"][0].max_len == 80
assert Field.title.max_len == 0
```

A misspelled keyword raises `TypeError`, and so does a private name or a
method. Pyright and Pylance check the keywords against the fields and their
types. mypy cannot derive this signature and accepts any keyword, unless you
enable the plugin that comes with the package:

```toml
[tool.mypy]
plugins = ["magic_marker.mypy_plugin"]
```

The plugin needs mypy 2.x. The `mypy` extra installs a version that fits:
`pip install "magic-marker[mypy] @ git+https://github.com/GrehBan/magic-marker"`.
Without the plugin, mypy from 1.13 works as well.

#### Fields without a default

An annotation alone declares a field too. Until it is set, reading it raises
`UnknownMarkerError`, and it never counts as a path:

```python
from magic_marker import Marker, UnknownMarkerError


class MaxLen(Marker):
    value: int


assert MaxLen.title(value=80).value == 80

try:
    MaxLen.title.value
except UnknownMarkerError as error:
    assert str(error) == "'value' is a field of MaxLen without a value"
```

`MaxLen.title` itself is a valid marker, because it is what you search for.
Pyright asks for such a field in every call, also when the marker that is
called has it already. Give the field a default if you do not want that.

#### Markers do not change

A marker is shared by annotations and may be a key of a dictionary, so its
attributes cannot be assigned or deleted after its constructor has run, and
neither can those of its class. Both raise `AttributeError`. To change a field,
call the marker:

```python
from magic_marker import Marker


class Field(Marker):
    size: int = 0


marker = Field.a(size=3)
try:
    marker.size = 9
except AttributeError:
    pass

assert marker(size=9).size == 9
assert repr(marker) == "Field('a', size=3)"
```

A constructor of your own may assign attributes as usual, and
`__init_subclass__` may set those of the class. A constructor may also put the
marker into a set or a dictionary, but only once the last field is set, because
the fields are a part of its hash. The values of the fields should be immutable
as well: a list in a field can still be changed.

All of this means the same in a string annotation, see
[How strings are resolved](#how-strings-are-resolved).

### A class as a marker

A subclass is a marker too, so one idea needs one class and no extra name:

```python
from typing import Annotated

from magic_marker import Marker, find_fields


class Secret(Marker):
    pass


class User:
    name: str
    password: Annotated[str, Secret]
    token: "Annotated[str, Secret]"


class MaxLen(Marker):
    value: int = 0


class Post:
    title: Annotated[str, MaxLen(value=80)]


assert find_fields(Post, MaxLen) == ["title"]

assert find_fields(User, Secret) == ["password", "token"]
```

- `Secret.key` is still `Secret("key")`: the name of the class is not a part of
  its paths, and a search for `Secret` does not find `Secret.key`.
- The name of the class means nothing to a search. Two classes named `Secret`
  are different markers, and neither is `Marker("Secret")`.
- Without a name, a call configures this marker: `MaxLen(value=80)` is found as
  `MaxLen`. With a name it makes a child: `MaxLen("title", value=80)`. `Marker`
  itself needs a name.
- A subclass with its own `__init__` has to give the name the default `None` to
  be called without it.
- `Secret.exists(annotation, User)` searches for the class, as
  `Secret.key.exists(annotation, User)` does for a marker.

### Equality

Markers are equal when they have the same class, name and extra instance
attributes, so they work in sets and as dictionary keys:

```python
from magic_marker import Marker

assert len({Marker("query"), Marker("query")}) == 1
```

A class equals its marker without a name and fields: `Secret == Secret()`.

Annotation search compares only the class and name: it asks which marker is
there, and not how it is configured.

The value of a `functools.cached_property` is not a field. It does not take
part in `==` and `repr`, and a configured copy computes its own.

## One annotation

`has_metadata` searches an annotation at any depth:

```python
from typing import Annotated

from magic_marker import Marker, has_metadata


class Field(Marker, paths=("required",)):
    pass


required = Field.required


class Model:
    pass


assert has_metadata(list[Annotated[str, required]], required, Model)
assert has_metadata("Annotated[str, required]", required, Model)
assert has_metadata("Annotated[str, Field.required]", required, Model)

# A string used as metadata is just a string.
assert not has_metadata(Annotated[str, "required"], required, Model)
```

It searches `Annotated`, generic types, lists and tuples, `ForwardRef`, string
annotations and PEP 695 aliases. Markers match by exact class and name. Other
metadata matches by identity, so no `__eq__` method is called. Numbers, strings
and bytes match by type and value.

An alias can be the target too:

```python
from typing import Annotated

from magic_marker import Marker, has_metadata

required = Marker("required")

type Required[T] = Annotated[T, required]


class Model:
    value: Required[str]


annotation = Model.__annotations__["value"]
assert has_metadata(annotation, required, Model)
assert has_metadata(annotation, Required, Model)
```

A marker can also search for itself. `marker.exists(annotation, owner)` is the
same as `has_metadata(annotation, marker, owner)`:

```python
from typing import Annotated

from magic_marker import Marker


class Field(Marker, paths=("required",)):
    pass


class Model:
    value: Annotated[str, Field.required]


assert Field.required.exists(Model.__annotations__["value"], Model)
```

## A mapping of annotations

Use `find_in_mapping` when the annotations do not come from a class body, such
as the signature of a function:

```python
from typing import Annotated

from magic_marker import Marker, find_in_mapping


class Field(Marker, paths=("required",)):
    pass


class Handler:
    def handle(self, user_id: Annotated[int, Field.required], note: str):
        pass


annotations = Handler.handle.__annotations__
assert find_in_mapping(annotations, Field.required, Handler) == ["user_id"]
```

## Fields of a class

`find_fields` returns the names of the annotated attributes that carry the
target. Dataclasses and pydantic models have their own version in a submodule.

### Any class

```python
from typing import Annotated

from magic_marker import Marker, find_fields


class Field(Marker, paths=("required",)):
    pass


class Model:
    id: Annotated[int, Field.required]
    note: str


class User(Model):
    name: "Annotated[str, Field.required]"


assert find_fields(User, Field.required) == ["id", "name"]
```

Inherited attributes come first, in declaration order. A redeclared attribute
is judged only by its latest annotation, and each annotation is read with the
names of the class that declares it. `ClassVar` attributes are included; filter
them with `is_classvar` if you need instance fields only.

### Dataclasses

```python
from dataclasses import dataclass
from typing import Annotated

from magic_marker import Marker
from magic_marker.dataclasses import find_fields


class Field(Marker, paths=("secret",)):
    pass


@dataclass
class User:
    name: str
    password: "Annotated[str, Field.secret]"


assert find_fields(User, Field.secret) == ["password"]
```

The names follow `dataclasses.fields`, so `ClassVar` and `InitVar` attributes
are not included. An inherited field is read with the names of the class that
declares it. A dataclass keeps quoted annotations as text, so they are not
executed.
If two bases have the same field, the one that the dataclass uses is read, even
where that is not the first in the MRO.

### Pydantic models

```python
from typing import Annotated

from pydantic import BaseModel

from magic_marker import Marker
from magic_marker.pydantic import find_fields


class Field(Marker, paths=("secret",)):
    pass


class User(BaseModel):
    name: str
    password: Annotated[str, Field.secret]


assert find_fields(User, Field.secret) == ["password"]
```

The module does not import pydantic, so the library still has no runtime
dependencies. It needs pydantic 2.10 or newer, and Python 3.14 needs 2.12.
The names follow `model_fields`, so `ClassVar` attributes are not included.

A field is read with the names of the class that declares it. If that class
could not resolve it, it keeps its meaning there, even when the module of a
subclass has the missing name and pydantic resolved the field with it. Pydantic
evaluates annotations itself, including strings, so the promise not to execute
them does not cover models.

`get_field_annotations(cls)` returns what is searched: the mapping of field
names to annotations, as the class that declares each field means them.

## Shallow search

By default a search looks at any depth, so a marker on the items of a list
counts for the whole attribute. With `shallow=True` it looks only through
`Annotated`, unions, type qualifiers such as `ClassVar` and `InitVar`, type
aliases, forward references and strings. It stays out of `list`, `dict`,
`Callable` and other containers.

```python
from typing import Annotated

from magic_marker import Marker, find_fields


class Field(Marker, paths=("secret",)):
    pass


class User:
    password: Annotated[str, Field.secret] | None
    old_passwords: list[Annotated[str, Field.secret]]


assert find_fields(User, Field.secret) == ["password", "old_passwords"]
assert find_fields(User, Field.secret, shallow=True) == ["password"]
```

Every search takes `shallow`, including `marker.exists` and the `find_fields`
of the submodules.

## Strict search

A string can name what does not exist at runtime: a class imported under
`TYPE_CHECKING`, a class defined inside a function, or a misspelling. By
default such a name matches nothing, and the answer looks the same as for a
field without a marker. With `strict=True` it is an error:

```python
from typing import Annotated

from magic_marker import Marker, UnresolvedAnnotationError, find_fields


class Secret(Marker):
    pass


class User:
    login: str
    password: "Annotated[str, Secert]"


assert find_fields(User, Secret) == []

try:
    find_fields(User, Secret, strict=True)
except UnresolvedAnnotationError as error:
    assert str(error) == "User.password: cannot resolve 'Secert'"
    assert error.parts == ("Secert",)
```

**Use it whenever a missed marker is worse than an error**, as for secrets and
permissions. Every search and extraction takes it, including `marker.exists`
and the submodules.

The error is raised for an unknown name, for text that is not an expression and
for code that the library does not run, such as `make_marker()`. What you ask
makes a difference:

- A search raises only if the answer is open. If the target was found, nothing
  else matters: `"Annotated[Tree, Secret]"` is a match with an unknown `Tree`.
  Without a match, `Tree` is an error, because it could be an alias that
  carries the marker. A call of a class such as `Gt(0)` is not an error: it
  makes no marker.
- A bare name that `typing` has too, such as `Required`, is read as the form of
  `typing` if it is unknown, and is still an error when nothing was found. It
  could be an alias of yours: `type Required[T] = Annotated[T, Secret]`. Import
  the form at runtime, or write `typing.Required`, which is never an error.
- `get_metadata` and `get_field_metadata` raise for everything that they would
  leave out, `Gt(0)` included.
- With `shallow=True`, what is inside containers is not read and not reported.

### All unresolved names at once

A strict search stops at the first field that it is not sure about, even if
that field has nothing to do with markers. `find_unresolved` lists what could
not be read in the whole class, so you can allow the names that you know:

```python
from typing import TYPE_CHECKING, Annotated

from magic_marker import Marker, find_fields, find_unresolved

if TYPE_CHECKING:
    from decimal import Decimal


class Secret(Marker):
    pass


class Account:
    balance: "Decimal"
    password: "Annotated[str, Secret]"
    token: "Annotated[str, Secert]"


unresolved = find_unresolved(Account)
assert unresolved == {"balance": ("Decimal",), "token": ("Secert",)}

allowed = {"Decimal"}
problems = {
    name: parts
    for name, parts in unresolved.items()
    if not allowed.issuperset(parts)
}
assert problems == {"token": ("Secert",)}
assert find_fields(Account, Secret) == ["password"]
```

An empty result means that a strict search of this class never raises this
error. The function takes `shallow`, and both submodules have it.

## Reading metadata

To ask about several markers, read the metadata once instead of searching once
for each of them:

```python
from typing import Annotated

from magic_marker import Marker, get_field_metadata


class Field(Marker, paths=("key", "secret", "indexed")):
    pass


class User:
    id: Annotated[int, Field.key, Field.indexed]
    password: "Annotated[str, Field.secret]"
    name: str


metadata = get_field_metadata(User)

assert metadata == {
    "id": (Field.key, Field.indexed),
    "password": (Field.secret,),
    "name": (),
}
assert [n for n, found in metadata.items() if Field.indexed in found] == ["id"]
```

`get_metadata(annotation, owner)` does the same for one annotation, and the
submodules have their own `get_field_metadata`. Both take `shallow`.

- Objects are returned as they are, so extra attributes of a marker are kept.
  `in` compares them too, while a search compares only the class and path.
- A marker written in a string is built as the live expression would build it.
  This calls the `__init__` of the marker class. A search never does.
- What a string leaves unknown, such as `Gt(0)` or `Field.a(size=load())`, is
  left out, or is an error with `strict=True`.
- Items come from left to right, the inner `Annotated` first, and repeat as
  often as they are written. A `type` alias or an equal string is read once,
  but with `shallow=True` a generic alias is read at each use.

## Detecting `ClassVar`

```python
from typing import ClassVar

from magic_marker import is_classvar


class Settings:
    timeout: "ClassVar[int]"
    retries: ClassVar[int] = 3


assert is_classvar(Settings.__annotations__["timeout"], Settings)
assert is_classvar(Settings.__annotations__["retries"], Settings)
```

`Annotated` only adds metadata to a type, so `Annotated[ClassVar[int], ...]`
counts too, and so does the name of an alias such as `Shared = ClassVar[int]`.

A `ForwardRef` is read like a string, so `ClassVar` is also recognized when it
is not imported at runtime and the annotations were read with the
`Format.FORWARDREF` of Python 3.14.

## Reading annotations

`has_metadata`, `find_in_mapping` and `get_metadata` inspect annotations that
you pass to them; `find_fields` and `get_field_metadata` read them for you.

Python runs unquoted annotations, so a call such as `value: load()` is
executed: on Python 3.13 when the class is defined, and on 3.14 or newer when
the annotations are read, in every format of `annotationlib.get_annotations`.
To keep annotations from being executed, quote them or use `from __future__
import annotations`.

A name that does not exist yet has to be quoted on Python 3.13:

```python
from typing import Annotated

from magic_marker import Marker, find_fields

required = Marker("required")


class Node:
    parent: "Annotated[Tree, required]"  # ``Tree`` is not defined


assert find_fields(Node, required) == ["parent"]
```

On Python 3.14 the quotes are optional: read such annotations with
`get_annotations(Node, format=Format.FORWARDREF)` from `annotationlib`, or use
`find_fields`, which does that for you.

## How strings are resolved

A string is parsed with `ast.parse(..., mode="eval")` and never evaluated.

- A name is looked up in `owner`, then in the module of `owner`, then in base
  classes. The module of a base class is searched only if that class declares
  annotations. To resolve an inherited annotation exactly as the base class
  would, pass the base class as `owner`.
- The type parameters of `owner` are known names.
- A `ForwardRef` that records a module is read with the names of that module
  only. A `TypedDict` makes such references, so an inherited key keeps the
  meaning it has where it was declared.
- Only class and module dictionaries are read. Descriptors are not invoked.
- A name that cannot be resolved matches nothing, unless the search is
  [strict](#strict-search). There is no global registry, so a marker class must
  be visible from `owner`.
- Metadata means what it means in live code: names, literals, and markers with
  any chain of paths and calls, such as `Field("user").name(max_len=LIMIT)`.
  The arguments, and the items of a list, tuple, set or dictionary, may be any
  of these. `*COMMON` unpacks a list or a tuple.
- Mistakes are errors as in live code: an undeclared path raises
  `UnknownMarkerError`, and a keyword that is not a field raises `TypeError`.
- An attribute that the methods of a marker class assign, such as
  `self.default`, is not a child marker. Attributes added in other ways are not
  seen inside a string.
- A string stored as a class attribute is a field default, not an alias. Use a
  module-level string or a `type` statement for aliases.
- What only running the code would tell matches nothing: calls of anything but
  markers, operators, `Field(load())`, `Field(**options)`, and markers of a
  class with its own `__call__`. If only a field is unknown, as in
  `Field.a(size=load())`, a search still finds the marker.
- A marker class with its own `__init__` is expected to pass its first argument
  on as the name. A search does not check its other arguments.
- `Literal` values are skipped.
- Text that is not an expression matches nothing. Text nested too deeply for
  the parser raises `AnnotationTooComplexError`.

Following a PEP 695 alias evaluates its lazy definition, which does run code.
If a name in it does not exist, Python 3.14 still gives the rest, so
`type T = Annotated[Undefined, key]` is found by `key`. On 3.13 such an alias
matches only itself.

## Recipes

### Bind the parts of a request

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

### Hide secrets of a dataclass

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

### Validate with a configured marker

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

### Skip class variables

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

## How it works

### Layers

Each module imports only what is below it, and `import-linter` checks this.
`Marker.exists` needs the search, which is above it, so `introspection` puts it
there.

| Layer | Lines | Responsibility |
| --- | ---: | --- |
| `dataclasses`, `pydantic` | 136, 258 | List the fields of one kind of class as `(name, annotation, owner)` |
| `introspection` | 624 | The public functions, the fields of any class, `is_classvar` |
| `_shortcut` | 510 | Reads common annotations without a walk |
| `_walk` | 642 | Reads any annotation, live or written |
| `_expression` | 612 | The only reader of a metadata expression in a string, the only comparison |
| `marker` | 741 | Markers: identity, paths, fields, calls, immutability |
| `_names` | 236 | Parse strings, look names up without running descriptors |
| `_compat` | 47 | The difference between Python 3.13 and later versions |

`mypy_plugin` stands apart. Only mypy imports it, and the package does not
depend on mypy.

### The way of an annotation

```text
find_fields(cls, target)
  └─ class_fields            one (name, annotation, owner) per attribute
       └─ Namespace(owner)   names that this owner can see, read when needed
            ├─ read_live     common annotations, the walk does the others
            ├─ read_text
            └─ walk          ┌ live object ─┐
                             │              ├─ _form ─> metadata and aliases
                             └ syntax tree ─┘
                 └─ is_same_metadata(item, target)
```

1. **Fields.** The classes of the MRO are read from the base down. A redeclared
   attribute replaces the earlier one and keeps its position. The class that
   declared it becomes the `owner`. The bases of a `TypedDict` are not in its
   MRO, so they are found separately.
2. **Shortcut.** Most annotations are simple: `list[int]`, `str | None`,
   `Annotated[int, Field.key]`. They are read in one loop, without what a walk
   has to remember. For anything else, and for a string with a mistake, the
   shortcut returns `None`, and the walk starts from the beginning. So the walk
   alone says what an annotation means, and tests compare the two.
3. **Walk.** An explicit stack is used instead of recursion, so the depth of a
   live annotation does not matter. Live objects and syntax trees end up in the
   same function, `_form`, which decides what is entered. This is why `shallow`
   and `Literal` behave alike in both.
4. **Metadata.** Live metadata is yielded as it is. In a string, an expression
   is read step by step: a name, then its attributes and calls. A marker that
   the string would create becomes a stand-in with a class, a name and a way to
   make it.
5. **Answer.** A search compares stand-ins by class and name and creates
   nothing. Only `get_metadata` and `get_field_metadata` make the markers.
6. **What is left.** The walk also yields what it could not read, with its
   source. Nothing looks at it, unless the search is strict and the answer
   depends on it.

### The identity of a marker

| Value | Stands for |
| --- | --- |
| `Field.user.id` | class `Field`, name `user.id` |
| `Field`, a subclass of `Marker` | class `Field`, no name |
| `Field(size=1)`, without a name | the same as `Field`, but configured |

The class and the name are all there is to it for a search. `==` and `hash`
also look at the fields.

### Recursion

A `type` alias, an equal string and a list are visited once. Python puts no type
arguments into a string or a `type` alias, so they mean the same wherever the
generic alias around them is used. Only a reference with names of its own, such
as that of a `TypedDict` from another module, is read separately. All this ends
recursive aliases such as `type Tree = list[Tree]`.

A `type` alias from another module keeps its meaning: quoted names inside it
are looked up in that module, not in the class that uses the alias.

Type parameters take their arguments by position, `*Ts` and `**P` take the
rest, and a parameter without an argument stands for its default.

Other parts may be shared: `Pair = tuple[T, T]` nested 20 times reaches its
argument in a million ways. A search visits a shared part once, as a second
visit cannot change the answer. An extraction has to repeat the metadata that
is written twice, so it skips a part only after a visit that found none. If
there is metadata inside, the result itself is that long.

## Design decisions

| Decision | Reason | Price |
| --- | --- | --- |
| Strings are never evaluated | An annotation may refer to what does not exist yet, and inspecting a class should not run its text | Calls such as `Gt(0)` in a string stay unknown |
| A string means what the live annotation means | One rule to remember; `tests/test_parity.py` compares the two | A mistake in a string raises, instead of matching nothing |
| Unknown names match nothing by default | `Tree` in `"Annotated[Tree, key]"` may be imported for type checkers only | A misspelled *class* name is silent without `strict=True` |
| `strict` covers the whole annotation, not only its metadata | An unknown type may be an alias that carries the marker | Types imported for checkers only are errors too, if nothing was found |
| Names come from `owner`, there is no registry | No global state, and two modules may use the same name | The marker class must be visible from `owner` |
| `vars()` instead of `getattr` for names | `getattr` would run descriptors, and on a marker it would create a child | Attributes that only `getattr` can see are missed |
| Metadata is compared by identity | A foreign `__eq__` may do anything, and some return arrays | An equal but different object is not found |
| A search ignores the fields of a marker | The usual question is "is there a `MaxLen`", with any value | To ask for a value, read the metadata |
| Declared paths are optional | Free paths are handy in a prototype, declared ones catch misspellings | Without `paths` a misspelling is a new marker |
| A call returns a copy | A marker is shared by many annotations | A new object for each call |
| Markers and their classes are immutable | They are keys, and a changed key cannot be found | Making a marker takes about 0.2 µs longer |
| A marker class cannot be a dataclass | The constructor that `@dataclass` writes would take the name away | `TypeError` from the decorator |
| A field without a value is an error | It used to become a child marker silently | The names of fields are not paths |
| `shallow` is off by default | A marker at any depth is found unless you ask otherwise | `list[Annotated[...]]` counts for the whole field |
| pydantic is not imported | No dependencies, no import time | The adapter reads `__pydantic_fields__` through a protocol |
| Common annotations have a shortcut past the walk | They are most of all annotations, and the walk takes 2 to 5 times as long | Two ways to read them, which the tests compare |
| Results are not cached | A module may be changed or a model rebuilt, and an old answer would be wrong | Every call does the work again |

## Optimizations

What makes the common cases fast:

- **Classes leave first.** Most annotations are plain classes and carry
  nothing, so they are answered at once.
- **Common annotations take a shortcut.** See
  [the way of an annotation](#the-way-of-an-annotation).
- **Most strings are not parsed.** If every name in `dict[str, list[User]]` is a
  class, there is no metadata in it, and `Annotated[str, Field.key]` can be
  taken apart at its commas. The parser would take 4 to 9 times as long.
- **Texts are kept.** The last 512 syntax trees are cached, and so are the texts
  that were taken apart. They depend on the text alone, so they can never be out
  of date.
- **Names are read on demand.** The module of the owner and its bases are
  looked at only when a string needs them. All fields of one owner share this.
- **No markers during a search.** Names are compared instead. This is also what
  keeps a search free of side effects.
- **Shared parts are visited once.** The time depends on the length of an
  annotation, and not on the number of ways through it.
- **A marker class knows its names.** When it is created, it notes which names
  are taken and which fields are plain values. One comparison then tells that
  each name in `Field.a.b.c` is a child, or that a call may set its fields
  without looking for properties.
- **Classes are asked through their markers.** Python reads an attribute of a
  class ten times as slowly if its metaclass has `__getattr__`.
- **Classes hash in C.** Python looks up classes all the time, in its own caches
  too, so marker classes keep the hash of `type`.
- **Cheap copies.** A call copies a marker without its constructor or the `copy`
  module.
- **Different markers have different hashes.** `typing` keeps annotations in a
  cache. If the hash left out the fields, each `Annotated[...]` would compare
  its marker with every other `Column(name=...)` in there. Two things are left
  out, because equal markers need equal hashes. One is a value that cannot be
  hashed or may equal such a one, as `frozenset({1}) == {1}`. The other is the
  fields of a marker without a name, if its class has a constructor that needs no
  arguments: the class may be equal to the marker, and only running the
  constructor would tell.
- **Less to do for pydantic.** Base classes are read only until every field has
  its owner. Pydantic keeps the metadata of a field apart from its type, and
  the search looks at both without putting `Annotated[...]` together again.

Tried and rejected, because speed is not worth a wrong answer:

- **Caching results.** It would answer from out-of-date data.
- **Reading `__origin__` with `getattr`.** It made `is_classvar` faster, but
  ran the `__getattr__` of foreign objects and never returned on some proxies.
  A test now guards against this.
- **`attrgetter` for dataclass fields.** It was slower: 1.16 µs instead of
  0.81.
- **Calling `compile` instead of `ast.parse`.** It saved 3%.
- **Compiling the search with mypyc.** It was about twice as fast, but would need
  a wheel for each platform and version of Python. The shortcuts gave more.

## Type checkers

CI runs Pyright and mypy, both with expected errors.

| | Pyright, Pylance | mypy | mypy with the plugin |
| --- | --- | --- | --- |
| `Field.title` has the type `Field` | yes | yes | yes |
| Keywords of `Field.title(...)` | checked | any accepted | checked |
| A field without a default | required in every call | any accepted | optional |
| Misspelled path | runtime only | runtime only | runtime only |

Pyright derives the keywords of a call from the constructor, with the help of
`dataclass_transform` and a descriptor behind `__call__`. mypy 2.5 loses the
parameters on the way, so the plugin gives it the same signature. The plugin
uses internal API of mypy, which changed in 2.0, so it accepts mypy `>=2.0,<3`
and refuses other versions with an error. CI checks the package and the plugin
with every minor version from 2.0 and with the newest release. Setup is
described in [Configuring a marker](#configuring-a-marker).

## Testing

### In your project

Markers make rules about fields testable:

```python
from typing import Annotated

from magic_marker import Marker, find_fields, get_field_annotations


class Secret(Marker):
    pass


class User:
    login: str
    password: Annotated[str, Secret]
    old_password: "Annotated[str, Secret] | None"


def test_passwords_are_secret() -> None:
    names = {n for n in get_field_annotations(User) if "password" in n}
    assert names <= set(find_fields(User, Secret))


test_passwords_are_secret()
```

### In this project

| File | What it checks |
| --- | --- |
| `test_marker.py` | Paths, calls, fields, immutability, equality, classes as markers, `exists` |
| `test_introspection.py` | Searches, names, aliases, recursion, parser limits |
| `test_extraction.py` | `get_metadata`, `get_field_metadata`, `shallow` |
| `test_parity.py` | The same expression live and in a string |
| `test_properties_shortcut.py` | The shortcuts against the walk, and which annotations need none |
| `test_properties_strings.py` | Generated annotations: live against string, the functions against each other, any text |
| `test_properties_markers.py` | Generated markers: equality, copies, calls, paths, immutability |
| `test_properties_fields.py` | Generated classes: inheritance, and the three kinds of class against each other |
| `test_dataclasses.py`, `test_pydantic.py` | The adapters, with real classes and models |
| `test_strict.py` | What a strict search reports, and what it does not |
| `test_typing.py`, `test_mypy_plugin.py` | What mypy infers and rejects |
| `pyright_calls.py` | What Pyright infers and rejects; only Pyright reads it |
| `test_packaging.py`, `test_readme.py` | The source distribution and every example in this file |

Tests that need the lazy annotations of Python 3.14 are skipped on 3.13. A new
form of metadata or type belongs in the lists of `test_parity.py` first, and in
the strategies of `annotation_strategies.py` if it combines with others.

The property tests use [hypothesis](https://hypothesis.readthedocs.io). A
strategy only writes source text, and Python itself says what the text means, so
the tests do not repeat the logic of the library. A local run tries 100 new
examples for each property, and CI always tries the same ones. A weekly workflow
looks for new examples with the `thorough` profile, which tries 5,000. So can
you:

```bash
uv run pytest tests/test_properties_*.py --hypothesis-profile=thorough
```

Keep an example that failed: add it with `@example(...)` and as a test of its
own.

## Performance report

Measured on January 1, 2027 with Python 3.15.2 on an AMD Ryzen 5 7535HS: the
best time of several runs, in microseconds, against release 0.2.0.

| Operation | 0.2.0 | Now | Speedup |
| --- | ---: | ---: | ---: |
| **A class with 8 attributes** | | | |
| `find_fields`, live annotations | 11.9 | 4.7 | 2.6× |
| `find_fields`, strings | 43.0 | 8.8 | 4.9× |
| `find_fields`, strings, first search | 82.3 | 21.6 | 3.8× |
| `find_fields`, strings, `strict=True` | 44.7 | 13.1 | 3.4× |
| `get_field_metadata`, live annotations | 14.2 | 4.4 | 3.2× |
| `get_field_metadata`, strings | 50.1 | 9.7 | 5.2× |
| `dataclasses.find_fields` | 13.2 | 5.1 | 2.6× |
| `pydantic.find_fields` | 14.6 | 5.6 | 2.6× |
| **One annotation** | | | |
| `has_metadata(int, ...)` | 0.15 | 0.06 | 2.4× |
| `has_metadata(list[int], ...)` | 1.26 | 0.26 | 4.8× |
| `has_metadata`, live `Annotated` | 0.98 | 0.25 | 3.9× |
| `has_metadata`, nested live type | 8.1 | 2.5 | 3.2× |
| `has_metadata`, `"Annotated[int, F.a]"` | 6.8 | 1.8 | 3.8× |
| `has_metadata`, `"Annotated[int, a]"`, first time | 8.9 | 2.1 | 4.3× |
| `has_metadata`, nested string | 35.3 | 10.6 | 3.3× |
| `get_metadata`, live `Annotated` | 1.57 | 0.21 | 7.5× |
| `get_metadata`, call in a string | 16.6 | 6.1 | 2.7× |
| `is_classvar(ClassVar[int], ...)` | 0.25 | 0.11 | 2.2× |
| **Markers** | | | |
| `Field.a` | 0.53 | 0.46 | 1.2× |
| `Field.a.b.c` | 1.35 | 1.02 | 1.3× |
| `marker(size=1)` | 1.59 | 0.62 | 2.6× |
| `marker == other` | 0.32 | 0.14 | 2.4× |
| `marker.exists(...)` | 1.47 | 0.39 | 3.7× |

Some operations do more than before and take longer. A hash covers the fields,
and a new marker class notes what it knows about its names:

| Operation | 0.2.0 | Now |
| --- | ---: | ---: |
| `hash(marker)`, one field | 0.13 | 0.41 |
| `class X(Marker)` | 5.1 | 8.2 |
| `Field("a")` | 0.35 | 0.39 |
| `pickle.dumps(marker)` | 1.14 | 1.23 |

The hash pays off in the caches of `typing`. With 130 different
`Column(name=...)` in a program, `Annotated[str, Column(name="id")]` went from
150 µs to 4. This is most of the difference for pydantic below, where 300 classes
with 8 attributes are searched once each, as a program does when it starts. In
milliseconds:

| Classes | To create them | Search, 0.2.0 | Search, now |
| --- | ---: | ---: | ---: |
| Plain, live annotations | 4 | 4.1 | 1.6 |
| Plain, strings | 1 | 21.6 | 8.0 |
| Dataclasses | 66 | 4.8 | 2.0 |
| Pydantic models | 97 | 52 | 2.5 |

Nested aliases no longer take exponential time. `Pair[Pair[...]]` in a string
with `Pair = tuple[T, T]`, 20 levels deep, went from 4.6 s to 0.2 ms, and a chain
of 18 `type` statements with `shallow=True` from 3 s to 0.2 ms.

How much is left? The same work, written by hand for one class, without any
check or other case:

| Operation | By hand | Library |
| --- | ---: | ---: |
| `has_metadata(list[int], ...)` | 0.28 | 0.27 |
| `find_fields`, live annotations | 2.3 | 4.7 |
| `find_fields`, strings | 4.5 | 8.7 |
| `find_fields`, strings, first search | 36.0 | 22.3 |
| `dataclasses.find_fields` | 2.8 | 5.1 |
| `pydantic.find_fields` | 4.0 | 5.6 |

The difference is mostly calls of Python functions, 0.05 µs each, which keep
the cases apart. Other parts belong to Python itself: half of the time of
`Field.a` is its failed lookup of the attribute, and more than half of the first
search in a string with a call is `ast.parse`.

`import magic_marker` takes 9 ms in a fresh interpreter, and 2 ms if the standard
modules it needs are already loaded. The mypy plugin added about 1% to a check of
3000 calls.

Live annotations are about twice as fast to search as strings. To ask about
several markers, call `get_field_metadata` once. To ask the same question on
every request, keep the answer yourself: you know when your classes change.

Any row can be measured with `timeit`:

```bash
uv run python -m timeit \
  -s "from typing import Annotated; from magic_marker import Marker, has_metadata" \
  -s "a = Marker('a'); annotation = Annotated[int, a]" \
  "has_metadata(annotation, a, object)"
```

## Code quality report

State of the same day:

| Check | Result |
| --- | --- |
| Tests | 1029 pass on Python 3.14 and 3.15; 1019 pass and 10 are skipped on 3.13 |
| Coverage, with branches | 98%, the build fails below 90% |
| `ruff` | clean, no function above a complexity of 10 |
| `mypy`, without untyped definitions | clean for Python 3.13, 3.14 and 3.15, with mypy 2.0 to 2.5 |
| `pyright` | clean, with the expected errors of `tests/pyright_calls.py` |
| Ignored type errors in the package | 2 |
| `import-linter` | layers kept, no exceptions |
| `pip-audit` | no known vulnerabilities in the development tools |
| Runtime dependencies | none |
| Size | 3,944 lines of code and docstrings |

CI runs these checks on every push to `master` and on every pull request. The
tests and `mypy` run on each supported version of Python, and the plugin on each
minor version of mypy 2.

The shortcuts were also checked in two ways that are not a part of the
repository:

- **Old against new.** 45,000 sets of answers for generated annotations and 9,000
  for generated classes were the same before and after, on Python 3.13 and 3.15.
- **Broken on purpose.** 44 faults were put into the shortcuts and into what a
  class knows, one at a time. The tests noticed 34, and cases were added for the
  other ten.

## Known limits

- **Five expressions** are not read in a string as in live code, all of them
  rare: a marker of a class with its own `__call__`, `Field.exists`,
  `Field.a.exists`, `Field.mro`, and an attribute that only the constructor
  assigns. Only running the code would tell what they are, so they are left
  out, and a strict extraction reports them.
- **Without `strict=True` a marker that cannot be resolved is not reported.**
  See [Strict search](#strict-search).
- **Repeats in a union.** Python reduces `A | A` to `A`, and so does
  `get_metadata` in a string if both are written alike. Equal members that are
  written differently, or are in a nested `Union[...]`, are returned twice. A
  search is not affected.
- **Type arguments of a base class are not applied.** With
  `class Child(Base[Annotated[int, secret]])` a field `x: T` of `Base` stays
  `T`, as in `typing.get_type_hints`. Pydantic does apply them, so its models
  are not affected.
- **`owner` must be a class.** For a function or a module a `TypeError` is
  raised as soon as a name has to be looked up. Pass any class of the same
  module.
- **Pydantic evaluates annotations itself**, so strings in a model are
  executed.
- **Aliases and unquoted annotations run code** when Python evaluates them.

## Development

```bash
uv sync --dev
uv run ruff format .
uv run ruff check .
uv run mypy src tests/test_pydantic.py tests/test_dataclasses.py tests/test_typing.py
uv run lint-imports
uv run pyright
```

Run the tests, which also execute every Python example in this file:

```bash
uv run pytest
```

Measure branch coverage:

```bash
uv run pytest --cov
```

Check the minimum supported Python without touching the development
environment:

```bash
uv run --isolated --no-default-groups --group test --with pydantic -p 3.13 pytest
```

`CLAUDE.md` lists the invariants that a change to the inspection modules has to
keep.

## License

[MIT](LICENSE)
