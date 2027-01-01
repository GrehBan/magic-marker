# Fields of a class

`find_fields` returns the names of the annotated attributes that carry the
target. Dataclasses and pydantic models have their own version in a submodule.

## Any class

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

## Dataclasses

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

## Pydantic models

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

## Other kinds of class

`magic_marker.find_fields` reads whatever Python calls a class with annotations,
so `TypedDict`, `NamedTuple`, `Protocol` and generic classes need no adapter:

```python
from typing import Annotated, NamedTuple, NotRequired, TypedDict

from magic_marker import Marker, find_fields


class Key(Marker):
    pass


class Point(NamedTuple):
    x: Annotated[int, Key]
    y: int = 0


class Movie(TypedDict):
    title: Annotated[str, Key]
    year: NotRequired["Annotated[int, Key]"]


class Box[T]:
    content: "Annotated[T, Key]"


assert find_fields(Point, Key) == ["x"]
assert find_fields(Movie, Key) == ["title", "year"]
assert find_fields(Box, Key) == ["content"]
```

Pass the class and not a specialization of it: `find_fields(Box[int], Key)`
raises `TypeError`.

## Which function for which class

| | `magic_marker` | `.dataclasses` | `.pydantic` |
| --- | --- | --- | --- |
| Accepts | any class | dataclasses | pydantic models |
| Lists | every annotated attribute | `dataclasses.fields` | `model_fields` |
| `ClassVar` | included | left out | left out |
| `InitVar` | included | left out | – |
| Order | MRO, base first | as the dataclass | as the model |
| Constraints such as `Gt(0)` | as written | as written | as pydantic keeps them |
| Text in quotes | read, not run | read, not run | run by pydantic itself |
| Another class | – | `TypeError` | `TypeError` |

The general function also takes dataclasses and models. It then reads the
annotations as they were written and knows nothing about fields.

## Inheritance

```python
from typing import Annotated

from magic_marker import Marker, find_fields, get_field_annotations


class Key(Marker):
    pass


class Base:
    id: Annotated[int, Key]
    code: Annotated[str, Key]


class Child(Base):
    code: str  # declared again, without the marker
    slug: Annotated[str, Key]


assert list(get_field_annotations(Child)) == ["id", "code", "slug"]
assert find_fields(Child, Key) == ["id", "slug"]
```

- The position of a name is where it was declared first, its annotation is the
  last one.
- An annotation that was replaced is not read at all, so a mistake in it does
  no harm.
- The `owner` of each annotation is the class that declares it. A base class
  from another module keeps the meaning of its names there, whatever the module
  of the subclass calls by the same name.
