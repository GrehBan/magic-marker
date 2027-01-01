# Code quality report

State of January 1, 2027, version 0.3.0:

| Check | Result |
| --- | --- |
| Tests | 1087 pass on Python 3.14 and 3.15; 1077 pass and 10 are skipped on 3.13 |
| Coverage, with branches | 98%, the build fails below 90% |
| `ruff` | clean, no function above a complexity of 10 |
| `mypy`, without untyped definitions | clean for Python 3.13, 3.14 and 3.15, with mypy 2.0 and 2.5; CI also runs the versions between |
| `pyright` | clean, with the expected errors of `tests/pyright_calls.py` |
| Ignored type errors in the package | 2 |
| `import-linter` | layers kept, no exceptions |
| `pip-audit` | no known vulnerabilities in the development tools |
| Runtime dependencies | none |
| Size | 4,026 lines of code and docstrings |

CI runs these checks on every push to `master` and on every pull request. The
tests and `mypy` run on each supported version of Python, and the plugin on each
minor version of mypy 2.

The shortcuts were also checked in two ways that are not a part of the
repository:

- **Old against new.** 45,000 sets of answers for generated annotations and 9,000
  for generated classes were the same before and after, on Python 3.13 and 3.15.
- **Broken on purpose.** 44 faults were put into the shortcuts and into what a
  class knows, one at a time. The tests noticed 34, and cases were added for the
  other ten.

## Coverage by module

| Module | Statements | On 3.13 | On 3.15 |
| --- | ---: | ---: | ---: |
| `introspection` | 225 | 98% | 98% |
| `_shortcut` | 266 | 99% | 99% |
| `_walk` | 379 | 99% | 99% |
| `_expression` | 353 | 98% | 98% |
| `marker` | 353 | 98% | 98% |
| `_names` | 142 | 98% | 98% |
| `_compat` | 18 | 60% | 60% |
| `dataclasses` | 25 | 100% | 100% |
| `pydantic` | 79 | 99% | 99% |
| `mypy_plugin` | 45 | 94% | 94% |

What is not covered is mostly the other branch of a check for the version of
Python, and the handling of a `RecursionError` that no test could bring about.

## Size by module

| Part | Lines |
| --- | ---: |
| `marker` | 741 |
| `_walk` | 724 |
| `introspection` | 624 |
| `_expression` | 612 |
| `_shortcut` | 510 |
| `pydantic` | 258 |
| `_names` | 236 |
| `dataclasses` | 136 |
| `mypy_plugin` | 101 |
| `_compat` | 47 |
| `__init__` | 37 |
| **The package**, with docstrings | **4,026** |
| The tests | 6,418 |

The documentation has 19 pages and 50 examples that the tests run.

## What the checks do not show

- **The reports are of one day.** Nothing measures the speed in CI, as the machines
  there differ too much.
- **The property tests are only as good as the strategies.** What these never
  write is not tested by them.
- **The plugin uses internal API of mypy.** A new minor version can break it, and
  CI finds out only when it runs.
- **The library is young.** The status of the package is *Alpha*, and the API may
  change before 1.0.
