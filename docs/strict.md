# Strict search

A string can name what does not exist at runtime: a class imported under
`TYPE_CHECKING`, a class defined inside a function, or a misspelling. By
default such a name matches nothing, and the answer looks the same as for a
field without a marker. With `strict=True` it is an error:

```python
from typing import Annotated

from magic_marker import Marker, UnresolvedAnnotationError, find_fields


class Secret(Marker):
    pass


class User:
    login: str
    password: "Annotated[str, Secert]"


assert find_fields(User, Secret) == []

try:
    find_fields(User, Secret, strict=True)
except UnresolvedAnnotationError as error:
    assert str(error) == "User.password: cannot resolve 'Secert'"
    assert error.parts == ("Secert",)
```

**Use it whenever a missed marker is worse than an error**, as for secrets and
permissions. Every search and extraction takes it, including `marker.exists`
and the submodules.

The error is raised for an unknown name, for text that is not an expression and
for code that the library does not run, such as `make_marker()`. What you ask
makes a difference:

- A search raises only if the answer is open. If the target was found, nothing
  else matters: `"Annotated[Tree, Secret]"` is a match with an unknown `Tree`.
  Without a match, `Tree` is an error, because it could be an alias that
  carries the marker. A call of a class such as `Gt(0)` is not an error: it
  makes no marker.
- A bare name that `typing` has too, such as `Required`, is read as the form of
  `typing` if it is unknown, and is still an error when nothing was found. It
  could be an alias of yours: `type Required[T] = Annotated[T, Secret]`. Import
  the form at runtime, or write `typing.Required`, which is never an error.
- `get_metadata` and `get_field_metadata` raise for everything that they would
  leave out, `Gt(0)` included.
- With `shallow=True`, what is inside containers is not read and not reported.

## All unresolved names at once

A strict search stops at the first field that it is not sure about, even if
that field has nothing to do with markers. `find_unresolved` lists what could
not be read in the whole class, so you can allow the names that you know:

```python
from typing import TYPE_CHECKING, Annotated

from magic_marker import Marker, find_fields, find_unresolved

if TYPE_CHECKING:
    from decimal import Decimal


class Secret(Marker):
    pass


class Account:
    balance: "Decimal"
    password: "Annotated[str, Secret]"
    token: "Annotated[str, Secert]"


unresolved = find_unresolved(Account)
assert unresolved == {"balance": ("Decimal",), "token": ("Secert",)}

allowed = {"Decimal"}
problems = {
    name: parts
    for name, parts in unresolved.items()
    if not allowed.issuperset(parts)
}
assert problems == {"token": ("Secert",)}
assert find_fields(Account, Secret) == ["password"]
```

An empty result means that a strict search of this class never raises this
error. The function takes `shallow`, and both submodules have it.

## What counts as unread

| Part of a string | Search with `strict=True` | Extraction with `strict=True` |
| --- | --- | --- |
| `Tree`, an unknown name | error if nothing was found | error |
| `Required[int]`, unknown, and `typing` has the name | error if nothing was found | error |
| `typing.Required[int]` | fine | fine |
| `int[`, no expression | error if nothing was found | error |
| `make()`, a call of a function | error if nothing was found | error |
| `Gt(0)`, a call of a class that is no marker | fine | error |
| `Field.a(size=load())` | fine: the marker is known | error: its field is not |
| an alias that raises | error if nothing was found | error |

A mistake is an error with and without `strict`: an undeclared path raises
`UnknownMarkerError`, and a keyword that is no field raises `TypeError`.

## The error

`UnresolvedAnnotationError` is a `LookupError` with two attributes:

- `parts`, the source of each part that was not read, each once;
- `field`, the class and the attribute, such as `"User.password"`. For a mapping
  it is the owner and the key, and for a single annotation it is empty.

## When to use it

- **Security and money**: secrets, permissions, audit. A miss is a leak.
- **At the start of a program**, or in a test, for all your classes at once. See
  [Check a class when it is defined](recipes.md#check-a-class-when-it-is-defined).
- **Not for classes of other people** whose imports you do not control, unless
  you allow names with [`find_unresolved`](#all-unresolved-names-at-once).

It costs about half as much again for strings, as the
[report](performance.md#a-class-with-8-attributes) shows. Live annotations take
about the same time.
