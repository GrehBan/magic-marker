# Performance report

Measured on January 1, 2027, on an AMD Ryzen 5 7535HS with Python 3.15.2, unless
another version is named. Version 0.3.0 is compared with 0.2.0, the release
before it, by the same script in turns. Each number is the best of several runs, in
microseconds, without the cost of the measurement itself. Numbers of two runs
may differ by about 5%.

**In short:** a search is two to five times as fast as in 0.2.0. It is two to five
times as fast as the other ways that find the same in live annotations, and
about eight to thirteen times in strings. Only code that overlooks markers is
faster.

## A class with 8 attributes

```python
from typing import Annotated, Optional

from magic_marker import Marker, find_fields


class Field(Marker):
    size: int = 0


a, b = Field.a, Field.b


class Live:
    x1: int
    x2: str
    x3: Annotated[int, a]
    x4: list[int]
    x5: dict[str, list[int]]
    x6: Annotated[str, a] | None
    x7: Optional[int]
    x8: list[Annotated[int, b]]


class Text:
    x1: "int"
    x2: "str"
    x3: "Annotated[int, a]"
    x4: "list[int]"
    x5: "dict[str, list[int]]"
    x6: "Annotated[str, a] | None"
    x7: "Optional[int]"
    x8: "list[Annotated[int, b]]"


assert find_fields(Live, a) == find_fields(Text, a) == ["x3", "x6"]
```

The dataclass and the pydantic model have the annotations of `Live`.

| Operation | 0.2.0 | 0.3.0 | Speedup |
| --- | ---: | ---: | ---: |
| `find_fields`, live | 11.7 | 4.6 | 2.5× |
| `find_fields`, live, inherited | 12.4 | 5.5 | 2.2× |
| `find_fields`, strings | 38.8 | 7.8 | 5.0× |
| `find_fields`, strings, first search | 74.9 | 19.2 | 3.9× |
| `find_fields`, strings, `shallow=True` | 28.8 | 6.8 | 4.2× |
| `find_fields`, strings, `strict=True` | 38.9 | 12.1 | 3.2× |
| `get_field_metadata`, live | 14.2 | 4.5 | 3.2× |
| `get_field_metadata`, strings | 42.0 | 8.2 | 5.2× |
| `get_field_annotations` | 1.37 | 0.47 | 2.9× |
| `find_in_mapping`, live | 10.9 | 4.4 | 2.5× |
| `dataclasses.find_fields` | 12.7 | 5.2 | 2.5× |
| `pydantic.find_fields` | 14.3 | 5.6 | 2.6× |

"First search" means that no text was seen before, so nothing is in the caches.

## One annotation

| Operation | 0.2.0 | 0.3.0 | Speedup |
| --- | ---: | ---: | ---: |
| `has_metadata(int, ...)` | 0.14 | 0.05 | 3.0× |
| `has_metadata(list[int], ...)` | 1.29 | 0.24 | 5.3× |
| `has_metadata(Annotated[int, a], ...)` | 0.98 | 0.23 | 4.2× |
| `has_metadata(Annotated[int, a] \| None, ...)` | 1.61 | 0.75 | 2.2× |
| `has_metadata`, three containers and a union | 5.29 | 1.88 | 2.8× |
| `has_metadata`, a `type` alias | 1.55 | 1.03 | 1.5× |
| `has_metadata`, a generic `type` alias | 2.69 | 2.02 | 1.3× |
| `has_metadata("int", ...)` | 2.49 | 0.76 | 3.3× |
| `has_metadata("Annotated[int, a]", ...)` | 4.27 | 1.17 | 3.7× |
| the same, first time | 8.84 | 1.97 | 4.5× |
| `has_metadata("Annotated[int, Field.a]", ...)` | 6.62 | 1.80 | 3.7× |
| `has_metadata("Annotated[int, Field.a(size=1)]", ...)` | 10.5 | 4.3 | 2.5× |
| `has_metadata`, a string with three containers and a union | 15.1 | 5.1 | 3.0× |
| `get_metadata(Annotated[int, a], ...)` | 1.55 | 0.19 | 8.3× |
| `get_metadata("Annotated[int, Field.a(size=1)]", ...)` | 16.6 | 6.1 | 2.7× |
| `is_classvar(ClassVar[int], ...)` | 0.23 | 0.09 | 2.5× |
| `is_classvar("ClassVar[int]", ...)` | 0.89 | 0.91 | 1.0× |

## Markers

| Operation | 0.2.0 | 0.3.0 | Speedup |
| --- | ---: | ---: | ---: |
| `Field.a` | 0.51 | 0.45 | 1.1× |
| `Field.a.b.c` | 1.32 | 1.02 | 1.3× |
| `Closed.a`, with declared paths | 0.66 | 0.58 | 1.1× |
| `Field(size=1)` | 1.65 | 0.76 | 2.2× |
| `marker(size=1)` | 1.57 | 0.61 | 2.6× |
| `marker == other` | 0.30 | 0.12 | 2.5× |
| `marker.exists(...)` | 1.44 | 0.37 | 3.9× |
| `repr(marker)` | 0.76 | 0.60 | 1.3× |
| `copy(marker)` | 0.68 | 0.43 | 1.6× |
| `deepcopy(marker)` | 3.17 | 1.32 | 2.4× |

### What became slower

| Operation | 0.2.0 | 0.3.0 | Why |
| --- | ---: | ---: | --- |
| `hash(marker)`, no fields | 0.09 | 0.16 | It has to check for fields |
| `hash(marker)`, one field | 0.09 | 0.42 | The fields [are a part of it](optimizations.md#different-markers-have-different-hashes) |
| `class X(Marker)` | 5.2 | 7.5 | The class notes what it knows about its names |
| `Field("a")` | 0.33 | 0.36 | The name has to be a string |
| `pickle.dumps(marker)` | 1.16 | 1.19 | Cached properties are left out |

## At the start of a program

300 classes with 8 attributes are created and searched once each, as a framework
does when it is imported. One attribute carries `Column(name=...)` with one of
130 names. In milliseconds:

| Classes | Create, 0.2.0 | Create, 0.3.0 | Search, 0.2.0 | Search, 0.3.0 |
| --- | ---: | ---: | ---: | ---: |
| Plain, live annotations | 1 | 1 | 44 | 5.8 |
| Plain, strings | 1 | 1 | 18 | 5.9 |
| Dataclasses | 110 | 67 | 4.9 | 1.9 |
| Pydantic models | 178 | 138 | 46 | 2.4 |

- The live annotations of plain classes are evaluated when they are first read,
  so that time is in the search. On Python 3.13 it is a part of the creation.
- Most of the difference for live annotations, and the faster creation, come
  from the hash: `typing` looks up each `Annotated[...]` in its cache.
- The search is a small part of the whole: about 2% for pydantic and 3% for
  dataclasses.

`import magic_marker` takes 8 ms in a new interpreter, of which 2 ms are its own.
The rest are modules of the standard library that most programs need anyway.

## How it grows

A quarter of the attributes carries the marker, and the others are `list[int]`:

| Attributes | Live | Strings |
| ---: | ---: | ---: |
| 1 | 0.9 | 1.9 |
| 10 | 3.6 | 7.5 |
| 100 | 30 | 63 |
| 1000 | 290 | 608 |

The marker inside nested `list[...]`:

| Depth | Live | String |
| ---: | ---: | ---: |
| 10 | 2.7 | – |
| 50 | – | 22 |
| 100 | 72 | – |
| 150 | – | 62 |
| 1000 | 528 | `AnnotationTooComplexError` |
| 10,000 | 5084 | `AnnotationTooComplexError` |

Both grow in a straight line. The jump between 10 and 100 is where the walk takes
over. The parser of Python stops at 200 brackets. One form still takes
exponential time, see [Known limits](limits.md#chains-of-generic-aliases).

## Against other ways

What people use without this library, on the classes above. "Recursion" means a
function of a few lines that goes through `typing.get_args`:

| Way | Live | Strings | Finds |
| --- | ---: | ---: | --- |
| **`find_fields`** | **4.7** | **8.2** | both |
| `find_fields`, `strict=True` | – | 12.4 | both |
| Recursion over `inspect.get_annotations` | 9.5 | – | both if live, nothing in strings |
| The same with `eval_str=True` | – | 67 | both |
| Recursion over `typing.get_type_hints` | 24 | 109 | both |
| `typing.get_type_hints`, outermost `Annotated` only | 17 | 98 | overlooks `\| None` |
| `typing-inspection` 0.4.5 after `get_type_hints` | 25 | 108 | overlooks `\| None` |
| `inspect.get_annotations`, outermost `Annotated` only | 2.0 | – | overlooks `\| None`, nothing in strings |

| Way, for fields | Time | Finds |
| --- | ---: | --- |
| **`pydantic.find_fields`** | **5.6** | both |
| Recursion over `model_fields` | 10.6 | both |
| `field.metadata` only | 1.6 | overlooks `\| None` |
| **`dataclasses.find_fields`** | **5.2** | both |
| Recursion over `dataclasses.fields` | 9.7 | both |

On Python 3.13 the lead is smaller: 1.8 to 3.7 times for live annotations, 5 to
9 times for strings and 1.4 times for pydantic.

### The same question, different answers

Is `Field.a` found in these quoted annotations?

| Annotation | `find_fields` | Recursion over `get_type_hints` | over `get_annotations(eval_str=True)` | `typing-inspection` |
| --- | --- | --- | --- | --- |
| `"Annotated[int, Field.a]"` | yes | yes | yes | yes |
| `"Annotated[int, Field.a] \| None"` | yes | yes | yes | **no** |
| `"list[Annotated[int, Field.a]]"` | yes | yes | yes | **no** |
| `list["Annotated[int, Field.a]"]` | yes | yes | **no** | **no** |
| A `type` alias | yes | yes | yes | **no** |
| Inherited from another module | yes | yes | **no** | yes |
| Another field names a type for checkers only | yes | `NameError` | `NameError` | `NameError` |
| `"Annotated[User, Field.a]"`, `User` for checkers only | yes | `NameError` | `NameError` | `NameError` |
| A type that is local to a function | yes | `NameError` | `NameError` | `NameError` |
| `"Annotated[int, Field.a, load()]"` | yes | yes, and runs `load` | yes, and runs `load` | yes, and runs `load` |
| `"Annotated[int, MARKS[0]]"` | **no**, `strict` reports it | yes | yes | yes |

`typing-inspection` is meant to look at the outermost type only, so this is no
fault of it. The table shows what remains to be written around it.

Try it yourself:

```python
import inspect
from typing import (
    TYPE_CHECKING,
    Annotated,
    TypeAliasType,
    get_args,
    get_origin,
    get_type_hints,
)

from magic_marker import Marker, find_fields

if TYPE_CHECKING:
    from models import Team


class Field(Marker):
    pass


class User:
    password: "Annotated[str, Field.secret] | None"


class Member(User):
    team: "Team"


def contains(part: object, target: object) -> bool:
    if get_origin(part) is Annotated:
        return target in part.__metadata__ or contains(part.__origin__, target)
    if isinstance(part, TypeAliasType):
        return contains(part.__value__, target)
    return any(contains(argument, target) for argument in get_args(part))


def by_hand(cls: type, target: object) -> list[str]:
    hints = get_type_hints(cls, include_extras=True)
    return [name for name, hint in hints.items() if contains(hint, target)]


assert by_hand(User, Field.secret) == ["password"]
assert find_fields(User, Field.secret) == ["password"]

assert not any(
    contains(annotation, Field.secret)
    for annotation in inspect.get_annotations(User).values()
)

try:
    by_hand(Member, Field.secret)
except NameError:
    pass
assert find_fields(Member, Field.secret) == ["password"]
```

### Does it matter?

Any of these ways answers in 0.2 µs once its answer is
[kept](recipes.md#keep-the-answer), so speed counts for the first look at each
class only. There a slow way costs 0.1 ms for a class. The stronger argument for
the library is the second table. If all your annotations are live and markers are
always outermost, ten lines of your own do as well.

## How much is left?

The least that Python has to do for `Live`, written for exactly these forms,
without strings, aliases, options or checks:

| Operation | Minimum | Library |
| --- | ---: | ---: |
| `find_fields`, live | 2.0 | 4.9 |
| `dataclasses.find_fields` | 2.1 | 5.3 |
| `pydantic.find_fields` | 3.0 | 5.7 |
| `has_metadata(list[int], ...)` | 0.17 | 0.27 |
| `has_metadata(Annotated[int, a], ...)` | 0.11 | 0.27 |

What is between the two columns pays for the options, for the owner of each
field, for errors that name the field and for functions that can be tested alone.
Half of `Field.a` is the search of Python for an attribute that does not exist,
and about half of the first look at a string with a call is `ast.parse`.

## Advice

- To ask about several markers, call `get_field_metadata` once.
- To ask the same on every request, [keep the answer](recipes.md#keep-the-answer).
- Live annotations are searched about twice as fast as strings. That is no reason
  to remove quotes: it is a few microseconds for a class.

## Measure it yourself

```bash
uv run python -m timeit \
  -s "from typing import Annotated; from magic_marker import Marker, has_metadata" \
  -s "a = Marker('a'); annotation = Annotated[int, a]" \
  "has_metadata(annotation, a, object)"
```
