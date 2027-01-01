"""The shortcuts give the answers of the walk, and common annotations use them.

``_walk`` is the reference. What it means is compared with Python itself in
``test_parity.py`` and in the property tests.
"""

import sys
import typing
from collections.abc import Callable, Sequence
from dataclasses import InitVar
from itertools import product
from types import ModuleType
from typing import (
    Annotated,
    Any,
    ClassVar,
    ForwardRef,
    Literal,
    Optional,
    TypeVar,
)

import pytest
from hypothesis import given
from hypothesis import strategies as st

import annotation_strategies as names
import magic_marker._shortcut as shortcut
from annotation_strategies import (
    ALIASES,
    TARGETS,
    Field,
    Model,
    annotation_sources,
    annotation_text,
    evaluate_type,
    same,
    type_expressions,
)
from magic_marker import (
    Marker,
    UnknownMarkerError,
    UnresolvedAnnotationError,
    find_fields,
    find_unresolved,
    get_metadata,
    has_metadata,
    introspection,
    is_classvar,
)
from magic_marker._expression import is_same_metadata, make_metadata
from magic_marker._names import Namespace
from magic_marker._walk import ALIAS, META, walk

WRAPPERS = st.sampled_from(
    ["{}", "{} | None", "Undefined[{}]", "list[{}]", "Optional[{}]", "({})"]
)
TEXTS = st.one_of(
    st.builds(str.format, WRAPPERS, annotation_sources()), annotation_text()
)
OPTIONS = list(product([False, True], repeat=3))


def _read(
    annotation: Any, shallow: bool, strict: bool, extract: bool
) -> Sequence[object] | None:
    """Read an annotation without a walk."""
    is_text = type(annotation) in (str, ForwardRef)
    read = shortcut.read_text if is_text else shortcut.read_live
    return read(annotation, Namespace(Model), shallow, strict, extract)


def _check(annotation: Any, target: object) -> None:
    """Compare the two ways for all options."""
    for shallow, strict, extract in OPTIONS:
        found = _read(annotation, shallow, strict, extract)
        if found is None:
            continue
        # The walk raises for a mistake, and then the shortcut gives up.
        visited = list(
            walk(annotation, Namespace(Model), shallow, repeats=extract)
        )
        metadata = [value for kind, value in visited if kind is META]
        if strict:
            unread = introspection._unread_parts(visited, extract=extract)
            assert unread == ()
        if extract:
            assert same(tuple(found), make_metadata(metadata))
            continue
        aliases = [value for kind, value in visited if kind is ALIAS]
        for wanted in (target, *ALIASES):
            expected = any(
                is_same_metadata(value, wanted) for value in metadata
            ) or any(alias is wanted for alias in aliases)
            assert expected is any(
                is_same_metadata(value, wanted) for value in found
            )


@pytest.mark.filterwarnings("ignore::SyntaxWarning")
@given(TEXTS, TARGETS)
def test_string_is_read_as_by_the_walk(text: str, target: object) -> None:
    """Also if it is no annotation at all."""
    _check(text, target)
    _check(ForwardRef("Field") if "\x00" in text else text, target)


@given(type_expressions(), TARGETS)
def test_live_annotation_is_read_as_by_the_walk(
    source: str, target: object
) -> None:
    """Whatever Python makes of a type."""
    _check(evaluate_type(source), target)


T = TypeVar("T")
mark = Field.mark
type Wrapped[X] = Annotated[X, mark]
type Plain = Annotated[int, mark]
Old = Annotated[T, mark]


class User:
    """A class that strings name."""


COMMON = [
    list[int],
    dict[str, list[int]],
    tuple[int, ...],
    int | None,
    typing.Optional[int],  # noqa: UP045
    typing.List[int],  # noqa: UP006
    Callable[[int], str],
    Callable[..., int],
    typing.Callable[[int], str],  # noqa: UP006
    Literal["a"],
    ClassVar[int],
    list[T],  # type: ignore[valid-type]
    list["User"],
    typing.Optional["User"],  # noqa: UP045
    InitVar[int],
    Annotated[int, mark],
    Annotated[list[int], mark],
    Annotated[int, mark] | None,
    list[Annotated[int, mark]],
    Plain,
    Wrapped[int],
    "int",
    "str | None",
    "list[int]",
    "dict[str, list[User]]",
    "tuple[int, ...]",
    "Optional[User]",
    "list['User']",
    "Callable[[int], str]",
    "Annotated[int, mark]",
    "Annotated[str, Field.mark]",
    "Annotated[str, Field.mark] | None",
    "Annotated[str, Field.mark(size=1)]",
    "list[Annotated[str, mark]]",
    "Annotated[list[int], mark, 1]",
    "Literal['a']",
    "ClassVar[int]",
    "Plain",
    "Wrapped[int]",
    "Old[int]",
    ForwardRef("Annotated[int, mark]"),
]


class Owner:
    """The names of the strings are those of this module."""


@pytest.mark.parametrize("shallow", [False, True])
@pytest.mark.parametrize("annotation", COMMON, ids=str)
def test_common_annotation_needs_no_walk(
    annotation: object, shallow: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A walk takes several times as long."""
    options = {"shallow": shallow}
    expected = has_metadata(annotation, mark, Owner, **options)
    metadata = get_metadata(annotation, Owner, **options)

    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("took a walk")

    monkeypatch.setattr(introspection, "walk", fail)
    assert has_metadata(annotation, mark, Owner, **options) is expected
    assert not has_metadata(annotation, Field.other, Owner, **options)
    assert get_metadata(annotation, Owner, **options) == metadata
    assert is_classvar(annotation, Owner) is ("ClassVar" in str(annotation))


@pytest.mark.parametrize(
    "text",
    [
        "int",
        "list[dict[str, User]] | None",
        "Optional[Unknown]",
        "list['User']",
        "Annotated[int, mark]",
        "Annotated[str, Field.mark.more] | None",
    ],
)
def test_simple_string_is_not_parsed(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The parser takes most of the time of a first search."""

    def fail(source: str) -> None:
        raise AssertionError("parsed")

    monkeypatch.setattr(shortcut, "parse", fail)
    monkeypatch.setattr(introspection, "parse", fail)
    found = has_metadata(text, mark, Owner)
    assert found is (text == "Annotated[int, mark]")
    assert not is_classvar(text, Owner)


@pytest.mark.parametrize(
    "text",
    [
        "Annotated[int, if]",
        "Annotated[int, mark.if]",
        "Annotated[int, .mark]",
        "Annotated[int, mark.]",
        "Annotated[int, mark,]",
        "Annotated[, mark]",
        "Annotated[]",
        "Annotated[int]",
        "Annotated[int mark]",
        "Annotated[int, mark]] | None",
        "list[int",
        "int str",
        "None[int]",
        "(Plain)",
        "list[(Plain)]",
        "names.Plain",
        "list[names.Plain]",
    ],
)
def test_text_that_only_looks_simple(text: str) -> None:
    """Taking it apart by hand does not accept more than the parser."""
    visited = list(walk(text, Namespace(Owner), False, repeats=True))
    metadata = make_metadata(v for kind, v in visited if kind is META)

    assert get_metadata(text, Owner) == metadata
    if "Plain" in text:
        alias = names.Plain if "names" in text else Plain
        assert metadata == get_metadata(alias, Owner) != ()


def test_long_annotation_takes_a_walk() -> None:
    """Shared parts would take exponential time without its memory."""
    shared: Any = Annotated[int, mark]
    for _ in range(40):
        shared = tuple[shared, shared]

    assert shortcut.read_live(shared, Owner, False, False, False) is None
    assert has_metadata(shared, mark, Owner)
    assert not has_metadata(shared, Field.other, Owner)


def test_deep_string_is_parsed() -> None:
    """Only the parser tells that it is too deep."""
    text = "list[" * 50 + "int" + "]" * 50
    assert shortcut.read_text(text, Owner, False, False, False) == []


@pytest.mark.parametrize("quoted", ["'User'", "ForwardRef('User')"])
def test_quotes_in_an_alias_are_left_to_the_walk(quoted: str) -> None:
    """They mean the names of the module of the alias."""
    names: dict[str, Any] = {"ForwardRef": ForwardRef}
    exec(f"type Quoting = list[{quoted}]", names)
    alias = names["Quoting"]

    for annotation in (alias, list[alias]):
        assert (
            shortcut.read_live(annotation, Owner, False, False, False) is None
        )


class Late:
    """Names that are imported for type checkers only."""

    one: "list[Missing]"  # type: ignore[name-defined]  # noqa: F821
    two: "Missing"  # type: ignore[name-defined]  # noqa: F821
    three: "Annotated[Missing, mark]"  # type: ignore[name-defined]  # noqa: F821


def test_unknown_names_are_still_reported() -> None:
    """The shortcut for them is only taken without ``strict``."""
    assert find_fields(Late, mark) == ["three"]
    assert find_unresolved(Late) == {
        "one": ("Missing",),
        "two": ("Missing",),
        "three": ("Missing",),
    }
    assert isinstance(mark, Marker)
    assert Optional is typing.Optional


def make_owner(monkeypatch: pytest.MonkeyPatch, source: str) -> Any:
    """Return a class from a module of its own, which ``source`` defines."""
    module = ModuleType("fake_shortcut")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    exec(f"{source}\nclass Owner: pass\n", module.__dict__)
    return module.Owner


def test_annotated_may_be_imported_for_checkers_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A marker class is metadata too, and looks like any other class."""
    owner = make_owner(monkeypatch, "from annotation_strategies import Field")

    for text in ("Annotated[int, Field]", "Annotated[int, Field.a]"):
        assert has_metadata(text, Field, owner) is (text[-2:] == "d]")
        assert len(get_metadata(text, owner)) == 1
        with pytest.raises(UnresolvedAnnotationError, match="'Annotated'"):
            has_metadata(text, Field.other, owner, strict=True)


def test_annotated_may_be_another_class(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The name alone says nothing."""
    source = "from annotation_strategies import Field\nAnnotated = dict\n"
    owner = make_owner(monkeypatch, source)

    assert get_metadata("Annotated[int, Field]", owner) == ()
    assert get_metadata("Annotated[int, Field.a]", owner) == ()


def test_reference_inside_a_type_keeps_its_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The owner may have a class of the same name."""
    make_owner(monkeypatch, f"from {__name__} import Plain as User")
    reference = ForwardRef("User", module="fake_shortcut")

    assert get_metadata(list["User"], Owner) == ()
    assert get_metadata(list[reference], Owner) == (mark,)  # type: ignore[valid-type]


def test_target_before_a_mistake_is_found() -> None:
    """The search ends there, and the mistake is not an error yet."""
    found = "Annotated[int, mark]"
    for mistake in ("Closed.typo", "Field.a(typo=1)", "Field.a(1)"):
        text = f"tuple[{found}, Annotated[int, names.{mistake}]]"
        assert has_metadata(text, mark, Owner)
        with pytest.raises((UnknownMarkerError, TypeError)):
            has_metadata(text, Field.other, Owner)


class Hidden[Plain]:
    """A type parameter with the name of an alias in the module."""

    one: "Plain"
    two: "list[Plain]"


def test_type_parameter_hides_a_name_of_the_module() -> None:
    """Python finds it first, too."""
    assert get_metadata("Plain", Owner) == (mark,)
    assert find_fields(Hidden, mark) == []
