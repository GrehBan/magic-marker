# Type checkers

CI runs Pyright and mypy, both with expected errors.

| | Pyright, Pylance | mypy | mypy with the plugin |
| --- | --- | --- | --- |
| `Field.title` has the type `Field` | yes | yes | yes |
| Keywords of `Field.title(...)` | checked | any accepted | checked |
| A field without a default | required in every call | any accepted | optional |
| Misspelled path | runtime only | runtime only | runtime only |

Pyright derives the keywords of a call from the constructor, with the help of
`dataclass_transform` and a descriptor behind `__call__`. mypy 2.5 loses the
parameters on the way, so the plugin gives it the same signature. The plugin
uses internal API of mypy, which changed in 2.0, so it accepts mypy `>=2.0,<3`
and refuses other versions with an error. CI checks the package and the plugin
with every minor version from 2.0 and with the newest release.

## The mypy plugin

```toml
[tool.mypy]
plugins = ["magic_marker.mypy_plugin"]
```

With it, mypy reports a misspelled keyword, a value of the wrong type and a
positional argument:

```python
from magic_marker import Marker


class Field(Marker):
    max_len: int = 0


marker = Field.title(max_len=80)  # fine
# Field.title(max_length=80)      # unexpected keyword
# Field.title(max_len="80")       # wrong type
# Field.title(80)                 # positional argument
```

Without the plugin mypy accepts any keyword with any value. A misspelled one
then raises `TypeError` when the program runs, and a wrong type goes unnoticed:
nothing checks values at runtime.

| Question | Answer |
| --- | --- |
| Why not a signature that mypy understands? | It takes the class behind a descriptor as `type[Field]` and drops the parameters of its constructor, and a generic `__get__` behind `__call__` makes it recurse without end |
| What does it do? | It replaces the signature of `Marker.__call__` with the keywords of the constructor, all of them optional |
| What does it cost? | About 1% of the time of a check with 3000 calls |
| What if my mypy is too old or too new? | It refuses to load and says which version it needs. Remove the line from the configuration, and mypy accepts any keyword |
| Does the package need mypy? | No, only mypy imports the plugin |

## Paths are not checked

`Field.titel` has the type `Field` for every checker, as attributes of a marker
are made on access. Three things help:

- declare the paths, so that the first import of the module fails;
- give an idea a class of its own, whose name is checked everywhere;
- keep a marker in a constant, `TITLE = Field.title`, and use that.

## Annotations stay normal types

`Annotated[str, Field.title]` is a `str` for every checker, and so is a field
with a `type` alias such as `Hidden[str]`. The markers do not get in the way of
pydantic, dataclasses or an IDE.

## Typing of the package

The package has a `py.typed` file, so its own annotations are used.
`find_fields` of the submodules accepts only dataclasses or models, and a
checker reports any other class. `Marker.exists` has the signature of
`has_metadata` without the target.
