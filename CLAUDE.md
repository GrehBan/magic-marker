# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

`magic-marker` is a small typed library for marker objects and for inspecting annotations without evaluating them. It requires Python 3.15+ and uses `uv`.

## Commands

```bash
uv sync --dev
uv run ruff format .
uv run ruff check .
uv run mypy src
uv run lint-imports
uv run pip-audit
uv run pytest
uv run pytest tests/test_marker.py::test_marker_qualname   # one test
uv run pytest --cov                                  # 90% branch floor
```

- `ruff format .` also reformats the Python code blocks in `README.md`.
- `tests/test_readme.py` runs every `python` block in `README.md` in its own fresh module, so each block needs its own imports and definitions.
- `import-linter` enforces that `introspection` may import `marker` and `_sentinel`, never the reverse.

## Architecture

Two modules under `src/magic_marker/` carry the design. `__init__.py` defines the public API through `__all__`.

**`marker.py`: markers and the registry.**
- A marker is identified by its exact class plus a dotted `name`. `==` also compares extra instance attributes; annotation search does not.
- Unknown public attributes create child markers, both on instances (`m.a`) and on classes (`MarkerMeta.__getattr__`, so `SomeMarker.REQUEST.PARAM` works). Names starting with `_` raise `AttributeError`. A misspelled attribute therefore yields a new marker instead of an error.
- `Marker.__registry__` is a single global registry. Subclasses register themselves in `__init_subclass__`; calling a marker registers another marker or a PEP 695 alias and returns its argument, so it works as a decorator. It stores the marker *class* (or alias) under a qualified name, not the instance.

**`introspection.py`: two paths that meet.**
- `meta_annotation_exists` walks live annotation objects (`Annotated`, generics, lists/tuples, `ForwardRef`, `TypeAliasType`) with an explicit work list.
- When it reaches a string, `_expand_string` hands it to `iter_annotation_refs`, which walks the parsed AST. Names are resolved by `resolve_qualified_name`, with `Marker.__registry__` as the fallback for names missing from the owner's namespace.

## Invariants

The point of the library is that inspecting a string annotation has no side effects. Keep these when changing `introspection.py`:

- Never `eval` annotation strings or use `typing.get_type_hints()`. Parse with `ast.parse(mode="eval")`.
- Resolve names only through `vars()` of classes and modules, never `getattr`. This avoids running descriptors, and on markers it would invent child markers.
- Compare metadata by identity, or by exact class and `name` for markers. Never call `==` on arbitrary metadata.
- Never create a marker while matching: `_matches_path` compares names instead of accessing attributes.
- Cache only parsed ASTs, never owners, resolved values or match results.
- Parser limits raise `AnnotationTooComplexError`; other invalid text is silently opaque.
- Plain strings, lists and tuples found in class attributes are field defaults and are not traversed.
- Do not traverse `Literal` arguments. Calls, strings and arbitrary expressions in `Annotated` metadata positions stay opaque.
- Two operations do run code: reading a PEP 695 alias's `__value__`, and `declared_annotations`. No `annotationlib` format avoids this (in 3.15, `Format.STRING` also calls `__annotate__` with real globals once), so do not document it as non-evaluating.

## Style

Ruff enforces a 79-character line length, Google-style docstrings and a McCabe limit of 10. `UP040` and `UP046` are ignored. mypy is strict about untyped definitions and generics.

`README.md` documents the public API with examples, so update it when that API changes.

## Packaging

The library has no runtime dependencies (`_sentinel.py` uses the built-in `sentinel`). `tests/test_packaging.py` checks that it imports without site-packages and that the sdist includes what the wheel needs.
