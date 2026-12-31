# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

`magic-marker` finds metadata in annotations without evaluating annotation strings. It requires Python 3.13+ and uses `uv`; the development environment runs 3.15.

## Commands

```bash
uv sync --dev
uv run ruff format .
uv run ruff check .
uv run mypy src tests/test_pydantic.py tests/test_dataclasses.py tests/test_typing.py
uv run lint-imports
uv run pip-audit
uv run pytest
uv run pytest tests/test_marker.py::test_equality_uses_class_and_name   # one test
uv run pytest --cov                                                     # 90% branch floor
uv run --isolated --no-default-groups --with pytest --with pydantic -p 3.13 pytest      # minimum Python
```

- Keep the code valid on 3.13: no `sentinel` builtin, and `annotationlib` only behind the version check in `_compat.py`. Tests that need lazy annotations are skipped below 3.14.
- `ruff format .` also reformats the Python code blocks in `README.md`.
- `tests/test_readme.py` runs every `python` block in `README.md` in its own fresh module, so each block needs its own imports and definitions.
- `import-linter` enforces that `introspection` may import `marker`, `_compat` and `_sentinel`, never the reverse. `dataclasses.py` and `pydantic.py` sit above `introspection` and do not import each other. The one exception is the import inside `Marker.exists`.

- `.github/workflows/ci.yml` runs these checks on Python 3.13, 3.14 and 3.15. Change it together with this list; actions are pinned by commit SHA.

## API naming

A search takes what is searched first and the target second: `has_metadata(annotation, target, owner)`, `find_in_mapping(annotations, target, owner)`, `find_fields(cls, target)`. Extraction is `get_metadata(annotation, owner)` and `get_field_metadata(cls)`. Every search and extraction takes `shallow`. Adapters for a kind of class are submodules that expose the same `find_fields`, `get_field_metadata` and `get_field_annotations`.

## Architecture

The public API is deliberately small and is exactly `__all__` in `__init__.py`; everything else is private. There is no global state apart from the parse cache.

**`marker.py`: markers.**
- A marker is its exact class plus a dotted `name`. `==` also compares extra instance attributes; annotation search does not.
- Unknown public attributes create child markers on instances and on classes (`MarkerMeta.__getattr__`). Every public method added to `Marker` removes that name from the paths; `exists` is one.
- `class X(Marker, paths=(...))` closes a class: `_check_path` rejects other names with `UnknownMarkerError`. It is the single check used by the constructor and by string matching. A closed class also constrains its subclasses.

**`introspection.py`: two paths that meet.**
- `find_fields` reads each class of the MRO through `_compat.class_annotations` (`Format.FORWARDREF` from 3.14) and searches the latest annotation of each name with its declaring class as `owner`. Do not replace it with `typing.get_type_hints()`, which evaluates strings.
- `_Walk` is the only traversal, for searches and extraction. It keeps an explicit stack and visits live objects and string ASTs alike, yielding `_Hit`s. A shallow walk enters only `Annotated`, unions, qualifiers, aliases and forward references, and binds alias type parameters to their arguments.
- A dotted metadata name in a string that does not resolve goes to `_marker_paths`, which decides what live attribute access would have built.

**`pydantic.py`: pydantic models, without importing pydantic.**
- It takes as `owner` the class that declared each field, found by `introspection.declarations`. Pydantic resolves a name missing there with the names of the subclass, so `_as_declared` falls back to the declaring class for such a field.
- It reads `__pydantic_fields__` through protocols; pydantic is a dev dependency only, used by the tests.
- The protocols must accept a real `BaseModel` under mypy (`model_fields` cannot: it is a descriptor). Check with `uv run mypy src tests/test_pydantic.py tests/test_dataclasses.py`.

**`dataclasses.py`: dataclass fields.**
- It searches `fields(cls)`, and takes as `owner` the class that declared each `Field`, found by the identity of the object in `__dataclass_fields__`.

## Invariants

Inspecting a string annotation has no side effects. Keep these when changing `introspection.py`:

- Never `eval` annotation strings or use `typing.get_type_hints()`. Parse with `ast.parse(mode="eval")`.
- Resolve names only through `vars()` of classes and modules, never `getattr`. This avoids running descriptors, and on markers it would invent child markers.
- Compare metadata by identity, or by exact class and `name` for markers. Never call `==` on arbitrary metadata.
- Never create a marker while matching; compare names instead. Only `get_metadata` builds `cls(path)`, because it has to return an object. The instance attributes of a marker that does not exist yet come from `__static_attributes__`, never from the search target.
- Cache only parsed ASTs, never owners, resolved values or match results.
- Parser limits raise `AnnotationTooComplexError`; other invalid text is silently opaque.
- Plain strings, lists and tuples found in class attributes are field defaults and are not traversed.
- Do not traverse `Literal` arguments. Calls, strings and arbitrary expressions in `Annotated` metadata positions stay opaque.
- Reading a PEP 695 alias's `__value__` does run code. So does reading unquoted annotations (on 3.13 they already ran when the class was defined), which only `find_fields` does: no `annotationlib` format avoids execution (`Format.STRING` also calls `__annotate__` with real globals once).

## Style

Ruff enforces a 79-character line length, Google-style docstrings and a McCabe limit of 10. `UP040` and `UP046` are ignored. mypy is strict about untyped definitions and generics.

`README.md` documents the public API with examples, so update it when that API changes.
