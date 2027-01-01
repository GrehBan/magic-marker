# Reading metadata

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

## A class as metadata

Python puts into the metadata what was written there. So `Annotated[str, Secret]`
gives the class `Secret`, and `Annotated[str, Secret()]` an instance. Both are
equal, so `in` finds either:

```python
from typing import Annotated

from magic_marker import Marker, get_metadata


class MaxLen(Marker):
    value: int = 255


class Model:
    pass


bare = get_metadata(Annotated[str, MaxLen], Model)
assert bare == (MaxLen,)
assert MaxLen() in bare

# ``isinstance`` overlooks the class. Call it to have a marker in any case.
assert not isinstance(bare[0], MaxLen)
assert bare[0]().value == 255
```

## Order and repeats

```python
from typing import Annotated

from magic_marker import get_metadata


class Model:
    pass


assert get_metadata(Annotated[Annotated[int, 1], 2], Model) == (1, 2)
assert get_metadata("dict[Annotated[str, 1], Annotated[int, 2]]", Model) == (
    1,
    2,
)

twice = "tuple[Annotated[int, 1], Annotated[int, 1]]"
assert get_metadata(twice, Model) == (1, 1)
```

Python merges equal members of a union, and so does a string:
`"Annotated[int, 1] | Annotated[int, 1]"` gives `(1,)`.

## What a string gives

The string is not run, so an object is built only if the library knows how:

| In the string | In the result |
| --- | --- |
| `Field.title`, `Field.title(size=80)`, `MaxLen(value=5)` | a new marker, equal to the live one |
| `LIMIT`, `module.LIMIT` | the object with this name |
| `80`, `-1`, `"text"`, `None` | the value |
| `[Field.a, 1]`, `(1, 2)`, `{1}`, `{"k": Field.a}` | the list, tuple, set or dictionary |
| `*COMMON` | the items of the list or tuple |
| `Gt(0)`, `LIMITS[0]`, `1 + 1`, `load()` | nothing, or an error with `strict=True` |

```python
from typing import Annotated

from magic_marker import Marker, UnresolvedAnnotationError, get_metadata


class Field(Marker):
    size: int = 0


class Gt:
    def __init__(self, value: int) -> None:
        self.value = value


LIMIT = 80


class Model:
    pass


text = "Annotated[int, Field.age(size=LIMIT), Gt(0), 5]"
assert get_metadata(text, Model) == (Field.age(size=80), 5)

try:
    get_metadata(text, Model, strict=True)
except UnresolvedAnnotationError as error:
    assert error.parts == ("Gt(0)",)

# Python has made the object already, so a live annotation gives all of it.
assert len(get_metadata(Annotated[int, Gt(0)], Model)) == 1
```

To keep such objects in quoted annotations, give them a name: with
`POSITIVE = Gt(0)` the string `"Annotated[int, POSITIVE]"` returns the object.

## Search or extraction?

| | Search | Extraction |
| --- | --- | --- |
| Functions | `has_metadata`, `find_in_mapping`, `find_fields`, `exists` | `get_metadata`, `get_field_metadata` |
| Answers | is this marker there | what is there |
| Fields of a marker | ignored | returned |
| Makes markers from strings | never | yes, with their `__init__` |
| Finds a `type` alias by itself | yes | no, only what is inside it |
| `strict=True` raises | if the target may have been missed | if anything was left out |
| Stops early | at the first match | no |
