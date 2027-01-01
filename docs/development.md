# Development

```bash
uv sync --dev
uv run ruff format .
uv run ruff check .
uv run mypy src tests/test_pydantic.py tests/test_dataclasses.py tests/test_typing.py
uv run lint-imports
uv run pyright
```

Run the tests, which also execute every Python example in the documentation:

```bash
uv run pytest
```

Measure branch coverage:

```bash
uv run pytest --cov
```

Check the minimum supported Python without touching the development
environment:

```bash
uv run --isolated --no-default-groups --group test --with pydantic -p 3.13 pytest
```

`CLAUDE.md` lists the invariants that a change to the inspection modules has to
keep.

## What CI runs

| Workflow | Job | When | What |
| --- | --- | --- | --- |
| `ci.yml` | Lint and audit | push to `master`, pull requests | `ruff format`, `ruff check`, `lint-imports`, `pyright`, `pip-audit` on Python 3.14 |
| | Plugin | the same | `mypy` and the tests of the plugin with each minor version of mypy from 2.0 |
| | Test | the same | `mypy`, the tests with coverage, and the built wheel in a clean environment, on Python 3.13, 3.14 and 3.15 |
| `properties.yml` | Search for examples | once a week, or by hand | the property tests with 5,000 new examples each, on 3.13 and 3.15 |

Actions are pinned by the hash of a commit, and dependencies by `uv.lock`.

## Adding a form of metadata or type

1. Add it to the lists in `tests/test_parity.py`, and watch it fail.
2. Teach `_expression.py` (metadata) or `_walk.py` (types) to read it. What cannot
   be read has to be yielded as unread, or a strict search stays silent.
3. Let `_shortcut.py` read it too, or check that it gives up.
4. If it can be combined with others, add it to the strategies in
   `tests/annotation_strategies.py`.
5. Say what a user notices in `CHANGELOG.md` and on the page that it belongs to.

## Writing documentation

- Each Python example is run by itself, so it needs its own imports. Show a result
  with `assert` and not in a comment.
- `ruff format .` formats the examples too.
- A link to a page or a heading that does not exist fails the tests.
- Numbers in the [performance](performance.md) and [quality](quality.md) reports
  belong to one day. Measure all of a table again rather than one row.

## Releasing

1. Move *Unreleased* in `CHANGELOG.md` under the new version and a date, and
   add the link at the end of the file.
2. Set the version in `pyproject.toml`, and run `uv lock`.
3. Run all checks, commit and push.

Before 1.0 a minor version may break the API, and the changelog says where.
