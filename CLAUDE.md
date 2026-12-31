# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

`magic-marker` is a small typed library for marker objects and for inspecting annotations without evaluating them. It requires Python 3.15+ and uses `uv`.

## Commands

```bash
uv sync --dev
uv run ruff format .
uv run ruff check .
uv run mypy src
uv run pip-audit
```

- `ruff format .` also reformats the Python code blocks in `README.md`. Use `ruff format src` to leave the README alone.
- There is no `tests/` directory yet, and `pytest` is not in the dev dependency group. `pyproject.toml` already configures it (`testpaths = ["tests"]`, `--import-mode=importlib`, 90% branch coverage floor for coverage runs):

  ```bash
  uv run --with pytest pytest
  uv run --with pytest pytest tests/test_marker.py::test_name
  ```

- `import-linter` is installed, but no contracts are defined.

## Architecture

Two modules under `src/magic_marker/` carry the design. `__init__.py` defines the public API through `__all__`.

**`marker.py`: markers and the registry.**
- A marker is identified by its exact class plus a dotted `name`.
- Unknown public attributes create child markers, both on instances (`m.a`) and on classes (`MarkerMeta.__getattr__`, so `SomeMarker.REQUEST.PARAM` works). Names starting with `_` raise `AttributeError`. A misspelled attribute therefore yields a new marker instead of an error.
- `Marker.__registry__` is a single global registry. Subclasses register themselves in `__init_subclass__`; calling a marker registers another marker or a PEP 695 alias. It stores the marker *class* (or alias) under a qualified name, not the instance.

**`introspection.py`: two paths that meet.**
- `meta_annotation_exists` walks live annotation objects (`Annotated`, generics, lists/tuples, `ForwardRef`, `TypeAliasType`) with an explicit work list.
- When it reaches a string, `_expand_string` hands it to `iter_annotation_refs`, which walks the parsed AST. Names are resolved by `resolve_qualified_name`, with `Marker.__registry__` as the fallback for names missing from the owner's namespace.

## Invariants

The point of the library is that inspecting an annotation has no side effects. Keep these when changing `introspection.py`:

- Never `eval` annotation strings or use `typing.get_type_hints()`. Parse with `ast.parse(mode="eval")`.
- Resolve names only through `vars()` of classes and modules, never `getattr`. This avoids running descriptors, and on markers it would invent child markers.
- Compare metadata by identity, or by exact class and `name` for markers. Never call `==` on arbitrary metadata.
- Cache only parsed ASTs, never owners, resolved values or match results.
- Do not traverse `Literal` arguments. Calls, strings and arbitrary expressions in `Annotated` metadata positions stay opaque.
- Reading a PEP 695 alias's `__value__` does execute its lazy definition. This is the accepted exception.

## Style

Ruff enforces a 79-character line length, Google-style docstrings and a McCabe limit of 10. `UP040` and `UP046` are ignored. mypy is strict about untyped definitions and generics.

`README.md` documents the public API with examples, so update it when that API changes.

## Known packaging problems

- `_sentinel.py` imports `typing_extensions`, but `dependencies = []`. It works in the dev environment only because mypy pulls that package in, so a plain install fails on import.
- `[tool.hatch.build.targets.sdist]` includes `src/typed_exceptions`, which does not exist, so the sdist omits the package source.
