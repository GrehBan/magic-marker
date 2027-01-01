# magic-marker

`magic-marker` finds metadata in annotations without evaluating annotation
strings. It is for frameworks that inspect classes at import time, when some
annotations are still text or refer to types that do not exist yet.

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

## Why

- **Strings are read, not run.** A name that exists for type checkers only does
  not break the search, and no code in an annotation is executed.
- **A string means what the live annotation means.** Paths, calls and aliases
  are understood in both, and tests compare the two.
- **Nothing has to be missed in silence.** With `strict=True` a marker that cannot
  be resolved is an error.
- **Markers are typed objects.** They have paths, fields and values, and Pyright
  and mypy check their keywords.
- **It is fast.** A class with 8 attributes takes 5 to 8 µs, where
  `typing.get_type_hints` and a loop take 24 to 109.
- **No dependencies.** Dataclasses and pydantic models have adapters, and
  pydantic is not imported.

If all your annotations are live and the markers are always outermost, a few
lines of your own may be enough: see
[the comparison](docs/performance.md#against-other-ways).

## Installation

Python 3.13 or newer is needed.

```bash
pip install "magic-marker @ git+https://github.com/GrehBan/magic-marker"
```

Do not install `magic-marker` from PyPI: that is another project with the same
name.

## A short tour

```python
from dataclasses import dataclass
from typing import Annotated

from magic_marker import (
    Marker,
    UnresolvedAnnotationError,
    find_fields,
    get_field_metadata,
)
from magic_marker.dataclasses import find_fields as find_dataclass_fields


class Secret(Marker):
    """A class is a marker itself."""


class MaxLen(Marker):
    """A marker with a value."""

    value: int = 255


@dataclass
class User:
    name: Annotated[str, MaxLen(value=80)]
    password: "Annotated[str, Secret] | None"
    old_passwords: list[Annotated[str, Secret]]


# At any depth, or outside of containers only
assert find_dataclass_fields(User, Secret) == ["password", "old_passwords"]
assert find_dataclass_fields(User, Secret, shallow=True) == ["password"]

# The metadata itself, in one pass
assert get_field_metadata(User)["name"] == (MaxLen(value=80),)


# A misspelling, which is silent unless you ask
class Account:
    token: "Annotated[str, Secert]"


assert find_fields(Account, Secret) == []
try:
    find_fields(Account, Secret, strict=True)
except UnresolvedAnnotationError as error:
    assert str(error) == "Account.token: cannot resolve 'Secert'"
```

## Documentation

| Use it | Understand it | Change it |
| --- | --- | --- |
| [Getting started](docs/getting-started.md) | [How it works](docs/architecture.md) | [Testing](docs/testing.md) |
| [Markers](docs/markers.md) | [Design decisions](docs/design.md) | [Development](docs/development.md) |
| [Searching annotations](docs/searching.md) | [Optimizations](docs/optimizations.md) | [Changelog](CHANGELOG.md) |
| [Fields of a class](docs/classes.md) | [Performance report](docs/performance.md) | |
| [Reading metadata](docs/metadata.md) | [Code quality report](docs/quality.md) | |
| [Strict search](docs/strict.md) | | |
| [Strings](docs/strings.md) | | |
| [Recipes](docs/recipes.md) | | |
| [Type checkers](docs/type-checkers.md) | | |
| [API reference](docs/api.md) | | |
| [Known limits](docs/limits.md) | | |

[docs/README.md](docs/README.md) says what each page answers and where to begin.

## Status

Alpha: the API may change before 1.0, and the [changelog](CHANGELOG.md) says
where. CI checks every change on Python 3.13, 3.14 and 3.15.

## License

[MIT](LICENSE)
