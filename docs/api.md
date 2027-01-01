# API reference

Everything public is in `magic_marker`, `magic_marker.dataclasses` and
`magic_marker.pydantic`. Names that start with an underscore may change at any
time.

## At a glance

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

## Common arguments

| Argument | Meaning |
| --- | --- |
| `annotation` | A type, a string, a `ForwardRef`, or anything else found in `__annotations__` |
| `target` | A marker, a marker class, a `type` alias, or any object used as metadata. [What matches](searching.md#what-matches) |
| `owner` | The class whose names a string may use. It is looked at only if there is a string |
| `cls` | The class whose attributes are read |
| `shallow=False` | Stay out of `list`, `dict`, `Callable` and other containers. [Details](searching.md#where-a-search-looks) |
| `strict=False` | Raise an error if the answer depends on something that could not be read. [Details](strict.md) |

`shallow` and `strict` are given by keyword only.

## Searches

### `has_metadata(annotation, target, owner, *, shallow=False, strict=False)`

Returns whether the annotation carries the target, as a `bool`.

### `find_in_mapping(annotations, target, owner, *, shallow=False, strict=False)`

Returns the keys of the mapping whose annotations carry the target, as a list in
the order of the mapping.

### `find_fields(cls, target, *, shallow=False, strict=False)`

Returns the names of the attributes that carry the target, as a list. Attributes
of base classes come first, in the order of their declaration.

### `find_unresolved(cls, *, shallow=False)`

Returns what a search cannot read, as a dictionary from the attribute to a tuple
of texts. Attributes that were read completely are left out. If the dictionary is
empty, no strict *search* of the class raises `UnresolvedAnnotationError`. A strict
extraction may still, for a call such as `Gt(0)`.

### `is_classvar(annotation, owner)`

Returns whether the outermost type is `ClassVar`, looking through `Annotated`.

## Extraction

### `get_metadata(annotation, owner, *, shallow=False, strict=False)`

Returns the metadata as a tuple, from left to right, the inner `Annotated`
first.

### `get_field_metadata(cls, *, shallow=False, strict=False)`

Returns a dictionary with such a tuple for every attribute, empty for an
attribute without metadata.

### `get_field_annotations(cls)`

Returns the annotations that the functions for a class read, by attribute.

## `magic_marker.dataclasses` and `magic_marker.pydantic`

Both have `find_fields`, `find_unresolved`, `get_field_metadata` and
`get_field_annotations` with the arguments above. They list the fields of a
dataclass or of a model. [The differences](classes.md#which-function-for-which-class)

## `Marker`

`M` is the same class under a short name.

| Expression | Result |
| --- | --- |
| `class X(Marker)` | A marker class, which is a marker itself |
| `class X(Marker, paths=("a", "b.c"))` | The same with these paths only, and those of its parent |
| `X.a`, `X.a.b` | The markers `X("a")` and `X("a.b")` |
| `X("a", size=1)` | A marker with a name and fields |
| `X(size=1)` | The marker `X` itself, configured. `Marker` needs a name |
| `marker(size=1)` | A copy with the fields replaced |
| `marker.size` | The value of a field |
| `marker.exists(annotation, owner, *, shallow=False, strict=False)` | `has_metadata` with the marker as the target. Also on the class |
| `marker == other`, `hash(marker)` | By class, name and fields |
| `repr(marker)` | `X('a', size=1)` |
| `copy`, `deepcopy`, `pickle` | An equal marker |

Errors of markers:

| Error | Raised for |
| --- | --- |
| `UnknownMarkerError` | A path that is not declared, or a field without a value |
| `AttributeError` | A name that starts with `_`, and any attempt to change a marker or its class |
| `TypeError` | A keyword that is no field, a positional argument in a call of a marker, a name that is no string, `Marker()` without a name, `@dataclass` on a marker class, `paths` given as one string |
| `ValueError` | A declared path that attribute access could not reach |

## Errors of searches

| Error | Base class | Raised when |
| --- | --- | --- |
| `UnresolvedAnnotationError` | `LookupError` | `strict=True` and the answer depends on an unread part. Has `parts` and `field` |
| `UnknownMarkerError` | `AttributeError` | A string names a path that its marker class does not declare |
| `AnnotationTooComplexError` | `ValueError` | A string is nested too deeply, about 200 brackets |
| `TypeError` | – | A string calls a marker with wrong arguments, or `cls` or a needed `owner` is not a class of the right kind |

```python
from magic_marker import (
    AnnotationTooComplexError,
    Marker,
    has_metadata,
)


class Model:
    pass


try:
    has_metadata("list[" * 500 + "int" + "]" * 500, Marker("a"), Model)
except AnnotationTooComplexError as error:
    assert isinstance(error, ValueError)
else:
    raise AssertionError
```

Any other text that is not an expression is no error: it matches nothing, and a
strict search reports it.

Evaluating a live annotation or a dataclass may of course raise what the code in
it raises.

## `magic_marker.mypy_plugin`

For the configuration of mypy only. See
[the mypy plugin](type-checkers.md#the-mypy-plugin).
