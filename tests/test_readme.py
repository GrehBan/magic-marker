"""Run every Python example in the README on its own."""

import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

README = Path(__file__).parents[1] / "README.md"


def _examples() -> list[object]:
    text = README.read_text(encoding="utf-8")
    examples: list[object] = []
    for match in re.finditer(r"```python\n(.*?)```", text, re.DOTALL):
        line = text[: match.start()].count("\n") + 2
        examples.append(pytest.param(match[1], line, id=f"line{line}"))
    return examples


@pytest.mark.parametrize(("source", "line"), _examples())
def test_readme_example(
    monkeypatch: pytest.MonkeyPatch, source: str, line: int
) -> None:
    """Each example runs in a fresh module, without earlier examples."""
    module = ModuleType(f"readme_line{line}")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    padded = "\n" * (line - 1) + source
    exec(compile(padded, str(README), "exec"), module.__dict__)
