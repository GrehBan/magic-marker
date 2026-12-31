"""Guard the packaging configuration."""

import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_imports_without_third_party_packages() -> None:
    """The package declares no dependencies, so it must need none."""
    code = (
        f"import sys; sys.path.insert(0, {str(ROOT / 'src')!r});"
        " import magic_marker, magic_marker.dataclasses,"
        " magic_marker.pydantic"
    )
    subprocess.run([sys.executable, "-I", "-S", "-c", code], check=True)


def test_sdist_contains_the_wheel_packages() -> None:
    """A wheel built from the sdist must find the source."""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    targets = config["tool"]["hatch"]["build"]["targets"]
    included = targets["sdist"]["only-include"]

    assert all((ROOT / path).exists() for path in included)
    assert set(targets["wheel"]["packages"]) <= set(included)
