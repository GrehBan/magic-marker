"""Tests for the shallow mode and for reading metadata."""

import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, ClassVar, Final, Optional, Union

import pytest
from pydantic import BaseModel, Field

from magic_marker import (
    Marker,
    UnknownMarkerError,
    find_fields,
    find_in_mapping,
    get_field_metadata,
    get_metadata,
    has_metadata,
)
from magic_marker import dataclasses as dc
from magic_marker import pydantic as pd


class Tag(Marker, paths=("a", "b")):
    """Markers used by these tests."""


a, b = Tag.a, Tag.b
Marked = Annotated[int, a]

type Wrapped[T] = Annotated[T, a]
type Listed[T] = list[T]
type Maybe[T] = T | None
type Recursive[T] = Annotated[T, a] | Recursive[list[T]]
type Json = list[Json] | Annotated[str, b]
OldWrapper = Annotated[int, a]
OldList = list[Annotated[int, a]]


class Owner:
    """Namespace the strings are read with."""


@pytest.mark.parametrize(
    ("live", "source", "shallow_result"),
    [
        (Marked, "Annotated[int, a]", True),
        (Marked | None, "Annotated[int, a] | None", True),
        (Union[str, Marked], "Union[str, Annotated[int, a]]", True),  # noqa: UP007
        (Optional[Marked], "Optional[Annotated[int, a]]", True),  # noqa: UP045
        (ClassVar[Marked], "ClassVar[Annotated[int, a]]", True),
        (Final[Marked], "Final[Annotated[int, a]]", True),
        (Wrapped[int], "Wrapped[int]", True),
        (Maybe[Marked], "Maybe[Annotated[int, a]]", True),
        (Maybe[Maybe[Marked]], "Maybe[Maybe[Annotated[int, a]]]", True),
        (Maybe[Wrapped[int]], "Maybe[Wrapped[int]]", True),
        (Recursive[int], "Recursive[int]", True),
        (OldWrapper, "OldWrapper", True),
        (Annotated[list[int], a], "Annotated[list[int], a]", True),
        (list[Marked], "list[Annotated[int, a]]", False),
        (dict[str, Marked], "dict[str, Annotated[int, a]]", False),
        (Callable[[Marked], int], "Callable[[Annotated[int, a]], int]", False),
        (Callable[[int], Marked], "Callable[[int], Annotated[int, a]]", False),
        (list[Wrapped[int]], "list[Wrapped[int]]", False),
        (Listed[Marked], "Listed[Annotated[int, a]]", False),
        (OldList, "OldList", False),
    ],
)
def test_shallow_search_stays_out_of_containers(
    live: object, source: str, shallow_result: bool
) -> None:
    """Live objects and strings agree, and the default stays deep."""
    for annotation in (live, source):
        assert has_metadata(annotation, a, Owner)
        found = has_metadata(annotation, a, Owner, shallow=True)
        assert found is shallow_result
        assert bool(get_metadata(annotation, Owner, shallow=True)) is (
            shallow_result
        )
        assert a.exists(annotation, Owner, shallow=True) is shallow_result


def test_shallow_search_of_a_recursive_alias_and_an_alias_target() -> None:
    """A self-reference ends, and an alias can still be the target."""
    assert has_metadata(Json, b, Owner, shallow=True)
    assert has_metadata(Wrapped[int], Wrapped, Owner, shallow=True)
    assert not has_metadata("list[Wrapped[int]]", Wrapped, Owner, shallow=True)


def test_shallow_search_of_names() -> None:
    """``find_fields`` and ``find_in_mapping`` take the mode too."""

    class Model:
        top: Annotated[int, a]
        inner: list[Annotated[int, a]]

    assert find_fields(Model, a) == ["top", "inner"]
    assert find_fields(Model, a, shallow=True) == ["top"]
    assert find_in_mapping(Model.__annotations__, a, Model, shallow=True) == [
        "top"
    ]


@pytest.mark.parametrize(
    "annotation",
    [
        Annotated[Annotated[int, a], b],
        "Annotated[Annotated[int, a], b]",
        Annotated[str, a] | Annotated[int, b],
        "Annotated[str, Tag.a] | Annotated[int, Tag.b]",
        Annotated[Wrapped[str], b],
        "Annotated[Wrapped[str], b]",
    ],
)
def test_metadata_is_returned_inner_first_and_left_to_right(
    annotation: object,
) -> None:
    """Strings and live objects give the same result."""
    assert get_metadata(annotation, Owner) == (a, b)
    assert get_metadata(annotation, Owner, shallow=True) == (a, b)


def test_metadata_of_an_argument_comes_before_that_of_its_alias() -> None:
    """The argument is the inner type."""
    annotation = Wrapped[Annotated[int, b]]
    assert get_metadata(annotation, Owner) == (b, a)
    assert get_metadata(annotation, Owner, shallow=True) == (b, a)


def test_metadata_written_in_a_string() -> None:
    """Literals are kept, unknown calls are left out, nothing is executed."""
    source = "Annotated[int, Tag.a, 'doc', -5, (1, 2), boom(), 1 + 1]"
    assert get_metadata(source, Owner) == (a, "doc", -5, (1, 2))
    assert has_metadata(source, "doc", Owner)
    assert has_metadata(source, -5, Owner)
    assert not has_metadata(source, -5.0, Owner)


def test_metadata_objects_are_returned_as_they_are() -> None:
    """Extraction keeps the state that a search does not compare."""

    class Sized(Marker):
        def __init__(self, name: str, size: int = 0) -> None:
            super().__init__(name)
            self.size = size

    big = Sized("s", 10)
    found = get_metadata(Annotated[int, big], Owner)
    assert found[0] is big


@pytest.mark.parametrize("annotation", [int, "not ( python", "Unknown[int]"])
def test_annotation_without_metadata(annotation: object) -> None:
    """There is nothing to return."""
    assert get_metadata(annotation, Owner) == ()


def test_extraction_reports_an_undeclared_path() -> None:
    """A typo is an error here as it is in a search."""
    with pytest.raises(UnknownMarkerError):
        get_metadata("Annotated[int, Tag.c]", Owner)


@pytest.mark.skipif(
    sys.version_info < (3, 14),
    reason="unquoted unknown names need Python 3.14",
)
def test_partly_unresolved_annotations() -> None:
    """Forward references are walked in place and not twice."""

    class Model:
        union: Tree | Annotated[int, a]  # noqa: F821
        inside: Tree | list[Annotated[int, a]]  # noqa: F821
        around: Annotated[Tree, a]  # noqa: F821

    assert get_field_metadata(Model) == {
        "union": (a,),
        "inside": (a,),
        "around": (a,),
    }
    assert get_field_metadata(Model, shallow=True) == {
        "union": (a,),
        "inside": (),
        "around": (a,),
    }


def test_field_metadata_of_a_class() -> None:
    """Every attribute is listed, read with the class declaring it."""

    class Base:
        first: Annotated[int, a]
        plain: int

    class Child(Base):
        second: "list[Annotated[int, Tag.b]]"  # noqa: UP037

    assert get_field_metadata(Child) == {
        "first": (a,),
        "plain": (),
        "second": (b,),
    }
    assert get_field_metadata(Child, shallow=True)["second"] == ()


def test_field_metadata_of_a_dataclass() -> None:
    """Only fields are listed."""

    @dataclass
    class Model:
        kind: ClassVar[Annotated[int, a]] = 0
        top: "Annotated[int, Tag.a]" = 0  # noqa: UP037
        inner: list[Annotated[int, b]] = ()  # type: ignore[assignment]

    assert dc.get_field_metadata(Model) == {"top": (a,), "inner": (b,)}
    assert dc.get_field_metadata(Model, shallow=True)["inner"] == ()
    assert dc.find_fields(Model, b, shallow=True) == []


def test_field_metadata_of_a_pydantic_model() -> None:
    """Constraints of pydantic come with the markers."""

    class Model(BaseModel):
        top: Annotated[int, a] = Field(gt=0)
        inner: list[Annotated[int, b]] = []

    found = pd.get_field_metadata(Model)
    assert a in found["top"]
    assert len(found["top"]) > 1
    assert found["inner"] == (b,)
    assert pd.get_field_metadata(Model, shallow=True)["inner"] == ()
    assert pd.find_fields(Model, b, shallow=True) == []
