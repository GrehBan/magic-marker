# Searching annotations

This page is about single annotations and mappings of them. For the fields of a
class see [Fields of a class](classes.md).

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

## What matches

| Target | Matches | Does not match |
| --- | --- | --- |
| a marker, `Field.a` | every `Field.a`, whatever its fields are | `Field`, `Field.a.b`, `Other.a` |
| a marker class, `MaxLen` | `MaxLen`, `MaxLen(value=80)` | `MaxLen.title`, a subclass of `MaxLen`, another class named `MaxLen` |
| a `type` alias, `Required` | `Required`, `Required[int]` | another alias with the same value |
| a number, a string, bytes | the same type and value: `1` | `True`, `1.0` |
| any other object | this very object | an equal one |

The reasons are in [Design decisions](design.md#what-is-compared).

```python
from typing import Annotated

from magic_marker import has_metadata


class Model:
    pass


assert has_metadata(Annotated[int, 1], 1, Model)
assert not has_metadata(Annotated[int, 1], True, Model)

limits = [1, 5]
assert has_metadata(Annotated[int, limits], limits, Model)
assert not has_metadata(Annotated[int, limits], [1, 5], Model)
```

A class that is the annotation itself is no metadata: `has_metadata(int, int,
Model)` is false, and `has_metadata(Annotated[str, int], int, Model)` is true.

## Where a search looks

| Form | Deep, the default | With `shallow=True` |
| --- | --- | --- |
| `Annotated[T, ...]` | metadata and `T` | metadata and `T` |
| `A \| B`, `Union`, `Optional` | each member | each member |
| `ClassVar`, `Final`, `Required`, `NotRequired`, `ReadOnly`, `InitVar` | inside | inside |
| `type` alias, also a generic one | its value | its value |
| an alias such as `Pair = tuple[T, T]` | arguments and the alias | arguments where the alias lets them through |
| a string, a `ForwardRef` | the text | the text |
| `list`, `dict`, `tuple`, `type`, your own generic class | each argument | no |
| `Callable[[A], B]` | `A` and `B` | no |
| `Literal[...]` | no, its arguments are values | no |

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

The return annotation has the key `return`, as in `__annotations__`. `owner`
has to be a class. For a function at the top of a module pass any class of that
module:

```python
from typing import Annotated

from magic_marker import Marker, find_in_mapping


class Inject(Marker):
    pass


def handle(db: "Annotated[object, Inject]", user_id: int) -> None:
    pass


class Here:
    """Stands for the names of this module."""


assert find_in_mapping(handle.__annotations__, Inject, Here) == ["db"]
```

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

`ClassVar` is looked for as the outermost type only. `Final[int]` does not count,
although type checkers may take such an attribute for a class variable.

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
