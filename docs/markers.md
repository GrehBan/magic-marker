# Markers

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

## Open marker classes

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

## Configuring a marker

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

### Fields without a default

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

### Markers do not change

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
[How strings are resolved](strings.md).

## A class as a marker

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

## Equality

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

## The rules for names

| Name | Is |
| --- | --- |
| `Field.title`, `Field.user.name` | a marker, `name` is a segment like any other |
| `Field.size`, with `size: int = 0` in the class | the value of the field |
| `Field.size`, with `size: int` in the class | `UnknownMarkerError`, the field has no value yet |
| `Field.exists` | the search for the class `Field` |
| `Field.mro` | a method of every class. `Field.a.mro` is a marker |
| `Field._private` | `AttributeError` |
| `Closed.other`, not in `paths` | `UnknownMarkerError` |

`hasattr(Request, "bdy")` is `False` for a path that is not declared, because
`UnknownMarkerError` is an `AttributeError`. For an open class `hasattr` is true
for every public name except a field without a value.

A declaration is checked when the class is created:

```python
from magic_marker import Marker

for paths in (("exists",), ("_private",), ("mro",), ("not a name",)):
    try:

        class Broken(Marker, paths=paths):
            pass

    except ValueError:
        continue
    raise AssertionError(paths)
```

`paths="body"` raises `TypeError`: a single string would be read letter by
letter.

## A constructor of your own

Most marker classes need no `__init__`, as annotated fields are enough. If you
write one, pass the name on, and give everything a default, because a child is
made as `cls(name)`:

```python
from magic_marker import Marker


class Retry(Marker):
    def __init__(self, marker_name: str | None = None, times: int = 3) -> None:
        super().__init__(marker_name)
        self.times = times


assert Retry("http", 5).times == 5
assert Retry.http.times == 3
assert Retry.http(times=7).times == 7
assert Retry("http", 5).timeout.times == 3  # a child starts anew
```

Compared with annotated fields this has three drawbacks:

- making a marker takes longer, as Python code of yours runs each time;
- in a string, `Retry.http.times` cannot be read, because only running the
  constructor would tell;
- if no argument is required, markers without a name that differ only in their
  fields [have equal hashes](optimizations.md#different-markers-have-different-hashes).

## Copies and pickles

`copy`, `deepcopy` and `pickle` give an equal marker without calling its
constructor. `deepcopy` also copies the values of the fields. A pickle holds the
name and the fields, and the class is imported as usual, so it has to be
defined at the top of a module.
