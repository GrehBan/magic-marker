# How strings are resolved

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
  [strict](strict.md). There is no global registry, so a marker class must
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

## The order of names

For the annotation of a class `Child(Base)` a name is looked for in this order:

```text
1. vars(Child)                       the class body
2. Child.__type_params__             class Child[T]
3. the module of Child
4. vars(Base)                        each class of the MRO
5. the module of Base                only if Base declares annotations
6. builtins
```

`find_fields` passes the class that declares an attribute, so steps 4 and 5
matter only to what a class refers to beyond its own module.

A dotted name such as `models.User.Field` starts with its first part, and each
other part is read from the dictionary of the module or the class before it.

## Live code and strings side by side

```python
from typing import Annotated

from magic_marker import Marker, get_metadata


class Field(Marker):
    size: int = 0


LIMIT = 80
COMMON = [Field.indexed, Field.stored]


class Model:
    pass


for live, text in (
    (Annotated[int, Field.a.b], "Annotated[int, Field.a.b]"),
    (Annotated[int, Field("a")], "Annotated[int, Field('a')]"),
    (Annotated[int, Field.a(size=1)], "Annotated[int, Field.a(size=1)]"),
    (Annotated[int, Field(size=LIMIT)], "Annotated[int, Field(size=LIMIT)]"),
    (Annotated[int, Field.a().b], "Annotated[int, Field.a().b]"),
    (Annotated[int, *COMMON], "Annotated[int, *COMMON]"),
    (Annotated[int, (Field.a, -1)], "Annotated[int, (Field.a, -1)]"),
    (list[Annotated[int, 5]], "list[Annotated[int, 5]]"),
):
    assert get_metadata(live, Model) == get_metadata(text, Model)
```

This is a promise and not a coincidence: see
[how it is tested](testing.md#live-code-against-strings). The few
[exceptions](limits.md#expressions-that-only-running-would-tell) are reported by
a strict extraction.

## Mistakes in a string

```python
from magic_marker import Marker, UnknownMarkerError, has_metadata


class Field(Marker, paths=("title",)):
    size: int = 0


class Model:
    pass


for text, expected in (
    ("Annotated[str, Field.titel]", UnknownMarkerError),
    ("Annotated[str, Field.title(sise=1)]", TypeError),
    ("Annotated[str, Field.title(1)]", TypeError),
):
    try:
        has_metadata(text, Field.title, Model)
    except expected:
        continue
    raise AssertionError(text)
```

A search stops at the first match, so a mistake after it goes unnoticed. An
extraction reads everything and finds it.

## Is it safe for text from outside?

No code in the text is run, whatever it says: no call, no operator, no
subscript and no property. That is checked with random text. Three things are
still worth knowing:

- `ast.parse` takes time and memory in proportion to the length of the text.
  Limit the length if it comes from a stranger.
- `get_metadata` and `get_field_metadata` make the markers that the text
  describes, so the `__init__` of your marker classes runs with the arguments in
  the text. A search makes none.
- The text can name a `type` alias of your module, and following an alias runs
  its definition. That is your code and not the text's.
