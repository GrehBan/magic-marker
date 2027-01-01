# Getting started

## Requirements

- Python 3.13 or newer
- No runtime dependencies

Pydantic is optional: [the adapter](classes.md#pydantic-models) works with
version 2.10 or newer, and Python 3.14 needs 2.12. The
[mypy plugin](type-checkers.md#the-mypy-plugin) needs mypy 2.x.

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

[CHANGELOG.md](../CHANGELOG.md) lists what each version changes.

## First search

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

`name` has its annotation in quotes, `page` has not. Both are found, and the
string was never run.

## Three words

Everything in the library is said with three words:

| Word | Meaning | In the example |
| --- | --- | --- |
| **marker** | An object that is put into `Annotated[...]` to say something about a field. It has a class and a dotted name | `Request.query.page` |
| **target** | What you search for: a marker, a marker class, a `type` alias, or any other object used as metadata | `Request.body` |
| **owner** | The class whose names a string annotation may use | `CreateUser` |

`find_fields` works the owner out from the class. The functions for a single
annotation cannot know it, so they ask for it.

## Which function do I need?

| I want to | Use |
| --- | --- |
| list the fields that carry a marker | [`find_fields`](classes.md) |
| do that for a dataclass or a pydantic model | `find_fields` from [the submodule](classes.md#dataclasses) |
| ask about several markers, or read their values | [`get_field_metadata`](metadata.md) |
| check one annotation | [`has_metadata`](searching.md) or `marker.exists` |
| search the parameters of a function | [`find_in_mapping`](searching.md#a-mapping-of-annotations) |
| be sure that no marker was missed | [`strict=True`](strict.md) |
| see what could not be read | [`find_unresolved`](strict.md#all-unresolved-names-at-once) |
| ignore the items of a list | [`shallow=True`](searching.md#shallow-search) |
| leave class variables out | [`is_classvar`](searching.md#detecting-classvar) |

## Mark a field in three ways

```python
from typing import Annotated

from magic_marker import Marker, find_fields


class Field(Marker):
    """Free paths: every name is a marker."""


class Secret(Marker):
    """The class itself is the marker."""


class MaxLen(Marker):
    """A marker with a value."""

    value: int = 0


class User:
    id: Annotated[int, Field.key]
    password: Annotated[str, Secret]
    name: Annotated[str, MaxLen(value=80)]


assert find_fields(User, Field.key) == ["id"]
assert find_fields(User, Secret) == ["password"]
assert find_fields(User, MaxLen) == ["name"]
```

- Take **paths** for a family of related marks, such as where a value comes
  from. Declare them with `paths=(...)` once they have settled.
- Take **a class of its own** for a single idea. An import error or the editor
  then catches a misspelling.
- Take **fields** if the mark has a value.

## What surprises at first

- **A misspelled class in a string is silent.** `"Annotated[str, Secert]"` finds
  nothing, because `Secert` may be a type that exists for type checkers only.
  Pass [`strict=True`](strict.md) where a missed marker would do harm.
- **A string inside `Annotated` is a value.** `Annotated[str, "Field.key"]` has
  the text as its metadata, and no marker.
- **A search looks into containers.** `list[Annotated[str, Secret]]` counts for
  the field, unless you say `shallow=True`.
- **A search ignores the fields of a marker.** `find_fields(User, MaxLen)` asks
  whether there is one. [Read the metadata](metadata.md) to get its value.
- **Nothing is remembered between calls.** See
  [keep the answer](recipes.md#keep-the-answer).

Go on with [Markers](markers.md), or look for your case in the
[Recipes](recipes.md).
