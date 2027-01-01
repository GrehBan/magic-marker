# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

`magic-marker` finds metadata in annotations without evaluating annotation strings. It requires Python 3.13+ and uses `uv`; `.python-version` pins 3.13 for development.

## Commands

```bash
uv sync --dev
uv run ruff format .
uv run ruff check .
uv run mypy src tests/test_pydantic.py tests/test_dataclasses.py tests/test_typing.py
uv run lint-imports
uv run pyright
uv run pip-audit
uv run pytest
uv run pytest tests/test_marker.py::test_equality_uses_class_and_name   # one test
uv run pytest --cov                                                     # 90% branch floor
uv run pytest tests/test_properties_*.py --hypothesis-profile=thorough  # 5,000 new examples each
uv run --isolated --no-default-groups --group test --with pydantic -p 3.13 pytest      # minimum Python
```

- The `test` group holds pytest, its plugins and hypothesis; `dev` includes it, so `uv sync` installs both.
- Keep the code valid on 3.13: no `sentinel` builtin, and `annotationlib` only behind the version check in `_compat.py`. Tests that need lazy annotations are skipped below 3.14.
- `ruff format .` also reformats the Python code blocks in `README.md` and `docs`.
- `tests/test_docs.py` runs every `python` block in `README.md` and `docs/*.md` in its own fresh module, so each block needs its own imports and definitions. It also checks the links between the pages, and that both indexes (`README.md`, `docs/README.md`) list every page.
- `import-linter` enforces the layers, each importing only what is below it: `dataclasses.py` and `pydantic.py` (not each other), `introspection`, `_shortcut`, `_walk`, `_expression`, `marker`, `_names`, `_compat`. `Marker.exists` needs the search from above, so `introspection` puts it into `Exists.search`.

- `.github/workflows/ci.yml` runs these checks on Python 3.13, 3.14 and 3.15. Change it together with this list; actions are pinned by commit SHA.

## API naming

A search takes what is searched first and the target second: `has_metadata(annotation, target, owner)`, `find_in_mapping(annotations, target, owner)`, `find_fields(cls, target)`. `find_unresolved(cls)` lists what they cannot read. Extraction is `get_metadata(annotation, owner)` and `get_field_metadata(cls)`, and `get_field_annotations(cls)` returns what both read. Every search and extraction takes `shallow` and `strict`. Adapters for a kind of class are submodules that expose the same `find_fields`, `find_unresolved`, `get_field_metadata` and `get_field_annotations`.

## Architecture

The public API is deliberately small and is exactly `__all__` in `__init__.py`; everything else is private. There is no global state apart from the caches of texts in `_names.py` and `_shortcut.py`.

**`marker.py`: markers.**
- A marker is its exact class plus a dotted path, stored as `_marker_name`: private names cannot be path segments, so it takes none away. Do not use a double underscore, which is mangled only inside class bodies. `==` also compares extra instance attributes; annotation search does not.
- Markers and their classes are immutable (`__setattr__` on both levels). `_frozen` is true on the class, and `MarkerMeta.__call__` and a configuring call give the instance a false one only while it is being made. Library code that has to go around it uses `_set` and `_delete`. `_state` is the name and the fields, for `==`, `hash`, `repr`, copies and pickles. It leaves out `_internal_names`: `_frozen`, and cached properties, which write past `__setattr__`. A subclass may have private fields of its own, so give private class attributes of `Marker` unusual names. `_make_child` is the fast path of every attribute access and has to do what `cls(path)` does. Reading an attribute of a marker class takes ten times as long as one of a marker, because the metaclass has `__getattr__`, so hot code reads class data through an instance.
- `__init_subclass__` and `_read_hooks` work out what hot code needs to know about a class: `_plain_fields` can be set without a property or a hook, `_taken` are the names that are no paths. A class with one base starts from the data of that base. Classes that are no markers are not sealed, so `_taken` is `None` with such a base and their fields are never plain.
- `_bare` holds the annotated fields and slots without a value. They can be set by a call, and reading one raises instead of making a child.
- Calling a marker returns a copy with fields replaced. The descriptor `MarkerCall` and `dataclass_transform` exist for Pyright only (at runtime `__call__` is a plain method), which derives the keywords of the call from the constructor; the decorator sits on the metaclass so that the positional `_marker_name` field counts. mypy crashes on a generic `__get__` behind `__call__`, hence the `MYPY` branch. `uv run pyright` checks them in `tests/pyright_calls.py`, where each `ignore` is an expected error; `tests/test_mypy_plugin.py` is the same for mypy. Try a change to these signatures in both.
- `mypy_plugin.py` gives mypy the same keywords. Only mypy imports it, so nothing in the package may. It uses internal mypy API and works with mypy 2.x only: the range is in the `mypy` extra, in `_MAJOR` and in the `mypy` job of CI, which needs an entry for each new minor version. Run one with `uv run --isolated --no-default-groups --group test --with "mypy==2.0.*" pytest tests/test_mypy_plugin.py`. `tests/test_mypy_plugin.py` runs mypy over a module whose `# E:` comments are the expected errors. `M` is an alias of `Marker`.
- A marker is identified by its class and its name, classes by identity. A subclass is a marker itself, without a name, and so is an instance whose `_marker_name` is `None`: `X(size=1)` is the configured `X`. The search follows this, `==` and `__hash__` also look at the fields. Equal markers have to hash alike, so the hash leaves out what may differ between them: values that cannot be hashed or may equal such a value (`_LOOSE`), the fields of nested markers, and the fields of a nameless marker whose constructor needs no arguments (`_sets_fields`). The class equals what `cls()` makes, and a hash must not run a constructor. Classes keep `type.__hash__`, because Python looks them up all the time. Do not make `class X(Marker)` equal `Marker("X")`: two classes of one name would both equal it and not each other. `__init__` stays a plain method: as a descriptor it makes Pyright reject `Marker("a")`.
- `exists` is the descriptor `Exists`, so that it works on a class as well. The second argument of its `__get__` is the class of the marker, not the `owner` of a search: the caller passes that one.
- Unknown public attributes create child markers on instances and on classes (`MarkerMeta.__getattr__`). Every public method added to `Marker` removes that name from the paths; `exists` is one.
- `class X(Marker, paths=(...))` closes a class: `_check_path` rejects other names with `UnknownMarkerError`. It is the single check used by the constructor and by string matching. A closed class also constrains its subclasses.

**Inspection: `introspection.py` over `_shortcut.py` and `_walk.py` over `_expression.py` over `_names.py`.**
- `introspection.py` holds the public functions. `search_fields` and `read_fields` take `(name, annotation, owner)` and serve all three kinds of class; an adapter only has to list its fields that way.
- `class_fields` reads each class of the MRO through `_compat.class_annotations` (`Format.FORWARDREF` from 3.14) and keeps the latest annotation of each name with its declaring class as `owner`. Do not replace it with `typing.get_type_hints()`, which evaluates strings.
- `_shortcut.py` reads common annotations without a walk and returns `None` for anything else. It must never answer differently: `_walk.py` is the reference, and `tests/test_properties_shortcut.py` compares both on generated annotations. Change the walk first, then the shortcut, or let it give up. It gives up on a string with a mistake too, as a walk may find the target before it. With `strict` it answers only if nothing was left unread.
- `_walk.py` reads any annotation, for searches and extraction. It keeps an explicit stack and visits live objects and string ASTs alike; both end up in `_form`. A shallow walk enters only `Annotated`, unions, qualifiers, aliases and forward references, and binds alias type parameters to their arguments. Parts that are reached in several ways go through `_enter`, or nested `tuple[T, T]` takes exponential time. A search visits them once. An extraction (`repeats=True`) skips a part only after a visit without metadata: Python shares equal annotations, so anything more would lose metadata that a string repeats. Only `type` aliases, equal strings and lists are visited once, which ends recursion. Strings and `type` aliases are read in `scope.text`, which has no type arguments: Python does not substitute inside them either. `_bind` gives parameters their arguments, and needs all of them: classes may be left out of the arguments only for other forms. `_expand` reads a generic alias. For a search `_expand_once` visits its body once and collects the arguments of all uses in a `_Slot` for each parameter, because which parameters are read depends on the body alone; a default is bound to the arguments of its own use. An extraction shares one scope between equal uses, and from `_NESTED` levels on it looks ahead with a search and leaves out a use without metadata. Without all this, chains of aliases take exponential time. `_default` adds its alias to `expanding`, or a default that uses its own alias never ends. `union_members` merges equal members of a union in a string, as Python does, and only for an extraction. `_object` tells the most common live forms by their exact type, because `typing.get_origin` is slow.
- `_expression.py` is the only reader of a metadata expression in a string. It returns live objects, a `_Written` marker (class, name and how to make it), a `_Display` (list, tuple, set or dictionary) or `MISSING`. `is_same_metadata` is the only comparison.
- What a walk cannot read is yielded as `UNREAD` (types) or as an `_Unread` stand-in (metadata). Only `_check_read` in `introspection.py` looks at it, for `strict`. A new form that is skipped silently has to be reported this way. An unknown bare name that `typing` has is read as that form (`_assumed_form`), but reported too.
- A text with a module of its own, such as a `ForwardRef` of a `TypedDict` or a quoted name in a `type` alias of another module, gets a scope with a `ModuleNamespace`, and the names of the owner are not used. There is one scope per module (`_module_scope`), or aliases that quote each other never end.
- `Parts` stands for `Annotated[...]` where pydantic keeps type and metadata apart. Both readers take it, and it is never returned.
- `_names.py` parses strings and finds names: `find` as evaluating a name would, `lookup` without the builtins. A `Namespace` lists the dictionaries of one owner and lives for one call, so it is no cache. `resolve_type` in `_walk.py` adds the `typing` forms that were imported for type checkers only.
- A string means what the live annotation means. `tests/test_parity.py` compares the two over lists of metadata expressions and of types: add a new form there first.

**Property tests: `tests/test_properties_*.py` over `tests/annotation_strategies.py`.**
- Strategies write source text and `evaluate` asks Python what it means. Do not work the meaning out in a strategy. Where the live and the string path share code, both can be wrong alike, so compare with an independent rule too.
- Do not set `max_examples` in a test, or the `thorough` profile has no effect. `.github/workflows/properties.yml` runs it weekly; on push and pull requests the examples are fixed.
- `typing` merges equal members of a union, however they are written, and caches equal annotations, `(1,)` and `(True,)` included. `annotated()` and the marks in `type_expressions` avoid both.
- After a change to a strategy, break the code on a copy and check that a property fails.

**`pydantic.py`: pydantic models, without importing pydantic.**
- It takes as `owner` the class that declared each field, found by `introspection.class_fields`. Pydantic resolves a name missing there with the names of the subclass, so `_as_declared` falls back to the declaring class for such a field.
- It reads `__pydantic_fields__` through protocols; pydantic is a dev dependency only, used by the tests.
- The protocols must accept a real `BaseModel` under mypy (`model_fields` cannot: it is a descriptor). Check with `uv run mypy src tests/test_pydantic.py tests/test_dataclasses.py`.

**`dataclasses.py`: dataclass fields.**
- It searches `fields(cls)`, and takes as `owner` the class that declared each `Field`, found by the identity of the object in `__dataclass_fields__`.

## Invariants

Inspecting a string annotation has no side effects. Keep these when changing the inspection modules:

- Never `eval` annotation strings or use `typing.get_type_hints()`. Parse with `ast.parse(mode="eval")`.
- Resolve names only through `vars()` of classes and modules, never `getattr`. This avoids running descriptors, and on markers it would invent child markers.
- Compare metadata by identity, or by exact class and `_marker_name` for markers. Only the types in `_CONSTANTS` are compared by value. Never call `==` on arbitrary metadata, which includes `in` on a list of it.
- Never create a marker while matching; compare names instead. Only `get_metadata` calls `_Written.make`, because it has to return an object. The instance attributes of a marker that does not exist yet come from `__static_attributes__`, never from the search target.
- Cache only what depends on a text alone, such as its AST, and never owners, resolved values or match results.
- Parser limits raise `AnnotationTooComplexError`; other invalid text is silently opaque.
- Plain strings, lists and tuples found in class attributes are field defaults and are not traversed.
- Do not traverse `Literal` arguments. In `Annotated` metadata positions a string is a value and not an annotation. Calls there are never evaluated: only calls of markers are read, and what is unknown stays `MISSING`.
- Reading a PEP 695 alias's `__value__` does run code. So does reading unquoted annotations (on 3.13 they already ran when the class was defined), which only `find_fields` does: no `annotationlib` format avoids execution (`Format.STRING` also calls `__annotate__` with real globals once).

## Style

Ruff enforces a 79-character line length, Google-style docstrings and a McCabe limit of 10. `UP040` and `UP046` are ignored. mypy is strict about untyped definitions and generics.

`README.md` is a short overview, and `docs` documents everything: update `docs/api.md` and the page of the topic when the public API changes, `docs/architecture.md` and `docs/design.md` when the inner workings do, `docs/limits.md` when a limit comes or goes. The numbers in `docs/performance.md` and `docs/quality.md` belong to one day and version, so measure a whole table again rather than one row. Record what a user notices under `Unreleased` in `CHANGELOG.md`; a release moves it under the version of `pyproject.toml`, and `uv lock` follows. The package is not on PyPI, where the name belongs to another project.
