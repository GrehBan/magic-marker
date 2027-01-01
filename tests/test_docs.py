"""Run every Python example of the documentation and follow its links."""

import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parents[1]
GUIDE = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
PAGES = [*GUIDE, ROOT / "CHANGELOG.md"]
_CODE = re.compile(r"^```.*?^```$", re.DOTALL | re.MULTILINE)


def _name(page: Path) -> str:
    return page.relative_to(ROOT).as_posix()


def _examples() -> list[object]:
    examples: list[object] = []
    for page in GUIDE:
        text = page.read_text(encoding="utf-8")
        for match in re.finditer(r"```python\n(.*?)```", text, re.DOTALL):
            line = text[: match.start()].count("\n") + 2
            place = f"{_name(page)}:{line}"
            examples.append(pytest.param(match[1], page, line, id=place))
    return examples


def _anchors(page: Path) -> set[str]:
    """Return the anchors that GitHub gives to the headings of a page."""
    text = _CODE.sub("", page.read_text(encoding="utf-8"))
    return {
        re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        for heading in re.findall(r"^#+ (.+)$", text, re.MULTILINE)
    }


@pytest.mark.parametrize(("source", "page", "line"), _examples())
def test_example(
    monkeypatch: pytest.MonkeyPatch, source: str, page: Path, line: int
) -> None:
    """Each example runs in a fresh module, without earlier examples."""
    module = ModuleType(f"example_{page.stem.replace('-', '_')}_{line}")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    padded = "\n" * (line - 1) + source
    exec(compile(padded, str(page), "exec"), module.__dict__)


@pytest.mark.parametrize("page", PAGES, ids=_name)
def test_links_lead_somewhere(page: Path) -> None:
    """Each link inside the repository names a file and a heading in it."""
    text = _CODE.sub("", page.read_text(encoding="utf-8"))
    broken = []
    for link in re.findall(r"\]\(([^)\s]+)\)", text):
        if link.startswith("https://"):
            continue
        path, _, anchor = link.partition("#")
        target = (page.parent / path).resolve() if path else page
        if not target.exists() or (anchor and anchor not in _anchors(target)):
            broken.append(link)
    assert not broken


def test_index_lists_every_page() -> None:
    """A page that nothing links to would not be found."""
    for index in (ROOT / "README.md", ROOT / "docs" / "README.md"):
        text = index.read_text(encoding="utf-8")
        for page in (ROOT / "docs").glob("*.md"):
            link = page.relative_to(index.parent, walk_up=True).as_posix()
            assert page == index or f"]({link})" in text, link
