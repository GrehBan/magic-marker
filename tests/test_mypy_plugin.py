"""Run mypy with the plugin over a module of marker calls."""

import re
from pathlib import Path

import pytest

pytest.importorskip("mypy")
from mypy import api

SOURCE = Path(__file__).parents[1] / "src"

# A line must have an error exactly if it ends with ``# E: <part of it>``.
MODULE = """
from typing import Any, assert_type

from magic_marker import Marker


class Field(Marker, paths=("a.b",)):
    max_len: int = 0
    _hidden: int = 0


class Sub(Field):
    unit: str = ""


class Init(Marker):
    def __init__(self, label: str, size: int = 0, *rest: int) -> None:
        super().__init__(label)
        self.size = size


class Open(Marker):
    def __init__(self, label: str, **extra: int) -> None:
        super().__init__(label)


class Box[T](Marker):
    def __init__(self, label: str, value: T) -> None:
        super().__init__(label)
        self.value = value


class Own(Marker):
    def __call__(self, *args: Any, **kwargs: Any) -> "Own":
        return self


class Other:
    def __call__(self, count: int) -> int:
        return count


def takes(marker: Field) -> None: ...


assert_type(Field.a(max_len=1), Field)
assert_type(Field("a")(), Field)
takes(Field.a(max_len=1))
Field.a(maxlen=1)  # E: Unexpected keyword argument "maxlen"
Field.a(max_len="x")  # E: incompatible type "str"; expected "int"
Field.a(1)  # E: Too many positional arguments
Field.a(_hidden=1)  # E: Unexpected keyword argument "_hidden"
Field.a(marker_name="x")  # E: Unexpected keyword argument "marker_name"

assert_type(Sub.a.b(unit="m")(max_len=1), Sub)
takes(Sub.a(max_len=1, unit="m"))
Sub.a(unit=1)  # E: incompatible type "int"; expected "str"

Field(max_len=1)(max_len=2)
Field("a", max_len=1)
Field(maxlen=1)  # E: Unexpected keyword argument "maxlen"
Field(max_len="x")  # E: incompatible type "str"; expected "int"

Init.a(size=1)
Init.a(sise=1)  # E: Unexpected keyword argument "sise"
Init.a(label="x")  # E: Unexpected keyword argument "label"
Open.a(anything=1)
Open.a(anything="x")  # E: incompatible type "str"; expected "int"

Box("a", 1)(value=2)
Box("a", 1)(value="x")  # E: incompatible type "str"; expected "int"

Marker.a()
Marker.a(x=1)  # E: Unexpected keyword argument "x"
Own("a")(1, whatever=2)
Other()(1)
Other()("x")  # E: incompatible type "str"; expected "int"


def local() -> None:
    class Inner(Marker):
        size: int = 0

    Inner.a(size=1)
    Inner.a(sise=1)  # E: Unexpected keyword argument "sise"


def either(marker: Field | Init) -> None:
    marker(max_len=1)  # E: Unexpected keyword argument "max_len"
"""


def errors(text: str) -> dict[int, str]:
    """Map line numbers to the errors that mypy reports there."""
    found: dict[int, str] = {}
    for line, message in re.findall(
        r"^[^:\n]+:(\d+): error: (.*)", text, re.M
    ):
        found[int(line)] = found.get(int(line), "") + message
    return found


def test_plugin_checks_calls(tmp_path: Path) -> None:
    """Errors are where the module says, with and without the cache."""
    module = tmp_path / "calls.py"
    module.write_text(MODULE)
    config = tmp_path / "mypy.ini"
    config.write_text(
        "[mypy]\n"
        "strict = true\n"
        f"mypy_path = {SOURCE}\n"
        "plugins = magic_marker.mypy_plugin\n"
    )
    arguments = [
        f"--config-file={config}",
        f"--cache-dir={tmp_path / 'cache'}",
        str(module),
    ]
    expected = {
        number: line.partition("# E: ")[2]
        for number, line in enumerate(MODULE.splitlines(), 1)
        if "# E: " in line
    }

    for _ in range(2):
        output, crash, _status = api.run(arguments)
        found = errors(output)

        assert not crash
        assert found.keys() == expected.keys(), output
        for number, part in expected.items():
            assert part in found[number]
        module.write_text(MODULE + "\n")
