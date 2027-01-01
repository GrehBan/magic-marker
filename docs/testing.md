# Testing

## In your project

Markers make rules about fields testable:

```python
from typing import Annotated

from magic_marker import Marker, find_fields, get_field_annotations


class Secret(Marker):
    pass


class User:
    login: str
    password: Annotated[str, Secret]
    old_password: "Annotated[str, Secret] | None"


def test_passwords_are_secret() -> None:
    names = {n for n in get_field_annotations(User) if "password" in n}
    assert names <= set(find_fields(User, Secret))


test_passwords_are_secret()
```

## In this project

| File | What it checks |
| --- | --- |
| `test_marker.py` | Paths, calls, fields, immutability, equality, classes as markers, `exists` |
| `test_introspection.py` | Searches, names, aliases, recursion, parser limits |
| `test_extraction.py` | `get_metadata`, `get_field_metadata`, `shallow` |
| `test_parity.py` | The same expression live and in a string |
| `test_properties_shortcut.py` | The shortcuts against the walk, and which annotations need none |
| `test_properties_strings.py` | Generated annotations: live against string, the functions against each other, any text |
| `test_properties_markers.py` | Generated markers: equality, copies, calls, paths, immutability |
| `test_properties_fields.py` | Generated classes: inheritance, and the three kinds of class against each other |
| `test_dataclasses.py`, `test_pydantic.py` | The adapters, with real classes and models |
| `test_strict.py` | What a strict search reports, and what it does not |
| `test_typing.py`, `test_mypy_plugin.py` | What mypy infers and rejects |
| `pyright_calls.py` | What Pyright infers and rejects; only Pyright reads it |
| `test_packaging.py` | The source distribution, and that nothing else has to be installed |
| `test_docs.py` | Every example and every link in the README and in `docs` |

Tests that need the lazy annotations of Python 3.14 are skipped on 3.13. A new
form of metadata or type belongs in the lists of `test_parity.py` first, and in
the strategies of `annotation_strategies.py` if it combines with others.

The property tests use [hypothesis](https://hypothesis.readthedocs.io). A
strategy only writes source text, and Python itself says what the text means, so
the tests do not repeat the logic of the library. A local run tries 100 new
examples for each property, and CI always tries the same ones. A weekly workflow
looks for new examples with the `thorough` profile, which tries 5,000. So can
you:

```bash
uv run pytest tests/test_properties_*.py --hypothesis-profile=thorough
```

Keep an example that failed: add it with `@example(...)` and as a test of its
own.

## Live code against strings

The central promise is that quotes change nothing. `test_parity.py` has lists of
metadata expressions and of types. Each is evaluated by Python and read as a
string by the library, and the two results have to be equal: the values, their
types and their order. Mistakes are compared as well: both sides have to raise
the same kind of error.

The property tests do the same with expressions that nobody wrote down.

## The properties

| Group | Property |
| --- | --- |
| Strings | An extraction returns the live metadata |
| | A search answers as for the live annotation, for any target |
| | One mistake gives the error that live code gives |
| | What is left out is reported by `strict`, and nothing else is lost |
| | A generated type means the same in a string |
| | Shared parts repeat their metadata |
| | `is_classvar` sees the outermost type |
| | Quotes inside quotes and a `ForwardRef` change nothing |
| Functions | What is extracted is found |
| | A shallow search sees a part of what a deep one sees |
| | `strict` changes no answer, it only raises |
| | A target that was found needs nothing else |
| | Earlier calls do not matter |
| | A container hides its items from a shallow search only |
| Safety | Any text gives an answer or a documented error, runs no foreign code, and a search makes no marker |
| | Any depth is read, or reported as too complex |
| Shortcuts | They answer as the walk does, for strings, live annotations and odd texts |
| Markers | Equality is an equivalence, and equal markers hash alike |
| | Markers that differ in a field have different hashes |
| | Copies are equal: `copy`, `deepcopy`, `pickle` and `repr` |
| | A call replaces fields of a copy, in any order |
| | Attributes spell the path, and a closed class has exactly the declared ones |
| | A marker does not change |
| Classes | The last declaration counts, with the names of its class |
| | One pass answers every search |
| | A mapping is searched item by item |
| | A dataclass and a pydantic model are read as a plain class |
| | A strict error names the field and its class |

### How examples are made

A strategy writes source text. It knows which names exist and which fields a
class has, so most texts are valid. What a text *means* is never worked out in a
test: Python evaluates it. Otherwise the tests would repeat the logic of the
library, with its mistakes.

Python has habits that such tests have to know about:

- It merges equal members of a union, so generated members get different marks.
- It keeps equal annotations in a cache. `(1,)` and `(True,)` are equal, so one
  may come back for the other. Expected metadata is evaluated as a tuple and not
  through `Annotated`.
- If a text has two mistakes, Python may report one and the library the other. So
  a broken text has exactly one.

### The shortcuts against the walk

`test_properties_shortcut.py` reads each generated annotation in both ways and
compares the answers. It also lists annotations that have to take the shortcut
and strings that must not be parsed. Without that list the shortcut could give
up on everything, and all comparisons would still pass.

## Are the tests any good?

A test that cannot fail is worth nothing. So faults were put into a copy of the
code, one at a time: an order reversed, a scope forgotten, a comparison of types
left out, the wrong owner. For the shortcuts and for what a class knows there
were 44 of them. The tests noticed 34, and cases were added for the other ten.

After a change to a strategy or to a shortcut, do the same: break the code on a
copy, and see that a test fails.

## Documentation

`test_docs.py` runs every Python example in the README and in `docs`, each in a
module of its own. It also follows every link between these files, down to the
heading.

## What to do with a failure of hypothesis

1. Copy the example that it prints. It is already the smallest one that fails.
2. Add it to the property with `@example(...)`, so that it is always tried.
3. Add an ordinary test with a name that says what went wrong.
4. Fix the code.

On GitHub the weekly run prints a line with `@reproduce_failure`. Put it above the
test to get the same example on your machine.
