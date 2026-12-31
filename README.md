# magic-marker

`magic-marker` is a small Python 3.15 library for creating typed markers,
inspecting annotation metadata, and resolving forward references without
eagerly executing arbitrary annotation expressions.

It is useful for libraries that need to understand annotations while
importing modules, building schemas, validating model fields, or implementing
framework-specific metadata.

## Features

- Define marker classes and create nested marker paths.
- Attach markers as `typing.Annotated` metadata.
- Search annotations recursively, including aliases and forward references.
- Match dynamic markers by marker class and dotted path.
- Read forward annotations through Python's annotation format APIs.
- Detect `ClassVar` in resolved and stringized annotations.
- Parse and inspect annotation names without importing or evaluating arbitrary
  Python expressions.

## Requirements

- Python 3.15 or newer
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

from magic_marker import (
    Marker,
    declared_annotations,
    meta_annotation_exists,
)


class Request(Marker):
    """Markers for request-related fields."""


body = Request("body")


class CreateUserRequest:
    name: Annotated[str, body]


annotation = CreateUserRequest.__annotations__["name"]

assert meta_annotation_exists(annotation, body, CreateUserRequest)
```

Markers can be chained by accessing attributes:

```python
path = body.path.value

print(path)  # Request('body.path.value')
print(path.name)  # "body.path.value"
```

Unknown public attributes return a child marker of the same class. Accessing
private attributes raises `AttributeError`:

```python
Request("body").path  # Request('body.path')

try:
    Request("body")._private
except AttributeError:
    pass
```

Marker subclasses are registered automatically when their classes are created.

## Marker API

### `Marker`

`Marker` represents one named marker. Instantiate it directly or subclass it
to give markers a named type:

```python
from magic_marker import Marker

query = Marker("query")
print(repr(query))  # Marker('query')


class PathMarker(Marker):
    pass


path = PathMarker.REQUEST.PARAM
print(repr(path))  # PathMarker('REQUEST.PARAM')
```

Calling a marker registers a marker instance or PEP 695 alias:

```python
marker = Marker("field")
marker(marker)
```

Calling an instance is mainly useful to the registry, and the call returns the
same marker.

### `MarkerRegistry`

`MarkerRegistry` stores keys made from an owner marker class and a qualified
marker name:

```python
from magic_marker import Marker, MarkerRegistry

registry = MarkerRegistry()


class Header(Marker):
    pass


authorization = Header("authorization")
registry.register(authorization)
```

`MarkerRegistry.resolve(name, owner)` provides a fallback lookup for names that
are absent from an owner's namespace:

```python
resolved = registry.resolve(
    "magic_marker.Header.authorization",
    Header,
)
```

Most applications should use `Marker.__registry__` rather than maintain a
separate registry.

### `marker_qualname`

`marker_qualname(marker)` produces a registry-qualified name:

```python
from magic_marker import Marker, marker_qualname


class Query(Marker):
    pass


marker = Query("page")

print(marker_qualname(marker))
# "<module>.Query.page"
```

For a PEP 695 alias, it returns the module and alias name.

## Annotation introspection

The functions in `magic_marker` inspect annotations without using
`typing.get_type_hints()`, because eager hint resolution can execute forward
references or arbitrary expressions.

### Reading declared annotations

`declared_annotations(cls)` uses Python's annotation API in forward-reference
format:

```python
from magic_marker import declared_annotations


class User:
    name: "str"


annotations = declared_annotations(User)
print(annotations)
# {'name': ForwardRef('str')}
```

This preserves unresolved forward references instead of immediately evaluating
them.

### Finding metadata

`meta_annotation_exists(annotation, meta_annotation, owner)` searches an
annotation at any nesting depth:

```python
from typing import Annotated

from magic_marker import Marker, meta_annotation_exists


class Field(Marker):
    pass


required = Field("required")

annotation = list[Annotated[str, "required"]]

# A string reference is resolved from owner dictionaries.
class Model:
    pass


# Markers compare by exact class and dotted name.
assert meta_annotation_exists(
    Annotated[str, required],
    required,
    Model,
)
```

The search handles:

- `typing.Annotated`
- nested generic types
- lists and tuples
- `ForwardRef`
- PEP 695 `TypeAliasType` values
- unresolved string annotations
- dynamic `Marker` instances

Marker metadata matches by exact marker class and path. Other metadata values
match by identity rather than arbitrary `==` calls.

For PEP 695 aliases:

```python
from typing import Annotated

from magic_marker import (
    Marker,
    declared_annotations,
    meta_annotation_exists,
)


class Field(Marker):
    pass


required = Field("required")

type Required[T] = Annotated[T, required]

class Model:
    value: Required[str]


annotation = declared_annotations(Model)["value"]
assert meta_annotation_exists(annotation, required, Model)
assert meta_annotation_exists(annotation, Required, Model)
```

Alias targets match by identity, including through specializations. Resolving
a trusted PEP 695 alias may execute its lazy definition, just as normal alias
handling does.

### Detecting `ClassVar`

`is_classvar(annotation, owner)` recognizes resolved and stringized
`ClassVar` annotations:

```python
from typing import ClassVar

from magic_marker import is_classvar


class Settings:
    timeout: "ClassVar[int]"
    retries: ClassVar[int] = 3


assert is_classvar(Settings.__annotations__["timeout"], Settings)
assert is_classvar(Settings.__annotations__["retries"], Settings)
```

The function recognizes `ClassVar`, `typing.ClassVar`, and
`typing_extensions.ClassVar`.

### Parsing annotation heads

`string_annotation_head(annotation)` returns the dotted name or subscript head:

```python
from magic_marker import string_annotation_head

assert string_annotation_head("list[str]") == "list"
assert string_annotation_head("typing.Annotated[str, marker]") == "typing.Annotated"
assert string_annotation_head("'typing.ClassVar[int]'") == "typing.ClassVar"
```

Quoted annotations are unwrapped before parsing.

### Resolving names safely

`resolve_qualified_name(parts, owner)` reads dotted names only from class and
module dictionaries:

```python
from magic_marker import resolve_qualified_name


class Model:
    marker = "marker"


value = resolve_qualified_name(["marker"], Model)
```

It does not invoke descriptors or call dotted attributes. `MISSING` is returned
when any part cannot be resolved safely.

### Iterating annotation references

`iter_annotation_refs(annotation, owner, split_metadata=True)` walks an
annotation AST and yields:

```text
(dotted_name, resolved_value_or_MISSING, is_metadata)
```

```python
from magic_marker import Marker, iter_annotation_refs


class Field(Marker):
    pass


required = Field("required")


class Model:
    pass


for name, value, is_metadata in iter_annotation_refs(
    "Annotated[list[str], required]",
    Model,
):
    print(name, value, is_metadata)
```

In split mode, direct metadata in `Annotated` is yielded separately. Calls,
string expressions, and arbitrary expressions in metadata positions remain
opaque.

`Literal` values are excluded from reference traversal.

### Collecting annotation names

`annotation_names(annotation, owner)` is a flat convenience API that yields
name/value pairs:

```python
from magic_marker import annotation_names


class Model:
    pass


print(annotation_names("list[tuple[str, int]]", Model))
```

Quoted types are included. `Literal` values are excluded.

## Matching stringized annotations

String annotations can contain unresolved markers:

```python
from magic_marker import Marker, meta_annotation_exists


class PathMarker(Marker):
    pass


target = PathMarker.REQUEST.PARAM


class Handler:
    pass


assert meta_annotation_exists(
    "Annotated[str, PathMarker.REQUEST.PARAM]",
    target,
    Handler,
)
```

String matching uses the registry and class/module namespaces without calling
dynamic marker attributes. For dotted marker paths, unresolved names are
compared against the target marker's exact class and name.

## Safety and evaluation behavior

`magic-marker` deliberately separates parsing and resolution:

- Annotation strings are parsed with `ast.parse(..., mode="eval")`.
- Parsed ASTs are cached, but owners and resolved values are not cached.
- Class and module dictionaries are used for name resolution.
- Descriptors and arbitrary dotted attribute access are not invoked.
- Metadata comparisons do not call arbitrary `__eq__` methods.
- Marker metadata is matched by identity or marker class and path.
- Forward references are retained unless the caller explicitly chooses an
  evaluation operation.
- `Literal` values are not traversed as annotation references.
- Calls and expression nodes in metadata positions are treated as opaque.

These rules make annotation inspection predictable for framework code and
reduce the risk of import-time side effects.

## Package layout

```text
src/magic_marker/
├── __init__.py       Public package exports
├── marker.py         Marker classes and registry
├── introspection.py  Annotation parsing and resolution
└── _sentinel.py      Internal missing-value sentinel
```

## Development

Install development dependencies and run the quality tools:

```bash
uv sync --dev
uv run ruff format .
uv run ruff check .
uv run mypy src
```

Run tests when the test suite is present:

```bash
uv run pytest
```

The project configuration targets Python 3.15 and enables strict mypy and
Ruff checks for formatting, imports, complexity, docstrings, and typing.