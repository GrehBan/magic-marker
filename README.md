# magic-marker

`magic-marker` finds metadata in annotations without evaluating annotation
strings. It is for frameworks that inspect classes at import time, when some
annotations are still text or refer to types that do not exist yet.

## Requirements

- Python 3.13 or newer
- No runtime dependencies

## Installation

From a local checkout:

```bash
uv sync --dev
```

Or install the project in another environment:

```bash
pip install .
```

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
works it out from the class.

The rest of the package:

| Name | Purpose |
| --- | --- |
| `get_metadata(annotation, owner)` | The metadata of one annotation |
| `get_field_metadata(cls)` | The metadata of every attribute |
| `Marker` | Base class for markers |
| `marker.exists(annotation, owner)` | Short form of `has_metadata` |
| `is_classvar(annotation, owner)` | Check whether it is a `ClassVar` |
| `UnknownMarkerError` | A marker path that was not declared |
| `AnnotationTooComplexError` | A string too deeply nested to parse |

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

Names that start with `_` always raise `AttributeError`. Two names are real
attributes of marker instances and cannot continue a path: `name`, so that
`Field("a").name` is the string `"a"`, and the `exists` method. A class with
`paths` cannot declare `exists` at all. A class also finds what `type` defines,
so `Field.mro` is a method, and a declared path cannot start with `mro`.

A child marker is built as `cls(name)`. If a subclass takes more arguments, give
them defaults: a child does not inherit the values of its parent.

### Equality

Markers are equal when they have the same class, name and extra instance
attributes, so they work in sets and as dictionary keys:

```python
from magic_marker import Marker

assert len({Marker("query"), Marker("query")}) == 1
```

Annotation search compares only the class and name.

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
metadata matches by identity, so no `__eq__` method is called.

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
names of the class that declares it. `ClassVar` attributes are included; filter them
with `is_classvar` if you need instance fields only.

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
A field is read with the names of the class that declares it. If that class could
not resolve it, it keeps its meaning there, even when the module of a subclass
has the missing name and pydantic resolved the field with it. The names follow `model_fields`, so `ClassVar` attributes are not
included. Pydantic evaluates annotations itself, including strings, so the
promise not to execute them does not cover models.

`magic_marker.dataclasses` and `magic_marker.pydantic` also provide
`get_field_annotations(cls)`, the mapping of field names to annotations.

## Shallow search

By default a search looks at any depth, so a marker on the items of a list
counts for the whole attribute. With `shallow=True` it looks only through
`Annotated`, unions, type qualifiers such as `ClassVar` and `Final`, type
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
- A marker path written in a string is built as `cls(path)`, as the live
  expression would do. This calls the `__init__` of the marker class. A search
  never does.
- A string keeps names and constants. Calls and other expressions in it, such
  as `Gt(0)`, are left out.
- Items come from left to right, the inner `Annotated` first, and may repeat.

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

A `ForwardRef` is read like a string, so `ClassVar` is also recognized when it
is not imported at runtime and the annotations were read with the
`Format.FORWARDREF` of Python 3.14.

## Reading annotations

`has_metadata`, `find_in_mapping` and `get_metadata` inspect annotations that
you pass to them; `find_fields` and `get_field_metadata` read them for you. Python runs unquoted annotations, so a
call such as `value: load()` is executed: on Python 3.13 when the class is
defined, and on 3.14 or newer when the annotations are read, in every format of
`annotationlib.get_annotations`. To keep annotations from being executed, quote
them or use `from __future__ import annotations`.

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
- Only class and module dictionaries are read. Descriptors are not invoked.
- A name that cannot be resolved matches nothing. There is no global registry,
  so a marker class must be visible from `owner`.
- A dotted path may start from a marker class or from a variable holding a
  marker. An undeclared path raises `UnknownMarkerError`.
- A path through an attribute that the methods of a marker class assign, such as
  `self.default`, is not a marker. Attributes added in other ways are not seen
  inside a string.
- A string stored as a class attribute is a field default, not an alias. Use a
  module-level string or a `type` statement for aliases.
- Calls and other expressions in metadata positions are opaque, and `Literal`
  values are skipped.
- Text that is not an expression matches nothing. Text nested too deeply for
  the parser raises `AnnotationTooComplexError`.

Following a PEP 695 alias evaluates its lazy definition, which does run code.

## Development

```bash
uv sync --dev
uv run ruff format .
uv run ruff check .
uv run mypy src tests/test_pydantic.py tests/test_dataclasses.py tests/test_typing.py
uv run lint-imports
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
uv run --isolated --no-default-groups --with pytest --with pydantic -p 3.13 pytest
```
