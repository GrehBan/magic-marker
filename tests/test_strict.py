"""A strict search reports what it could not read."""

import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

import pytest
from pydantic import BaseModel

import magic_marker.dataclasses as dc
import magic_marker.pydantic as pd
from magic_marker import (
    Marker,
    UnresolvedAnnotationError,
    find_fields,
    find_in_mapping,
    find_unresolved,
    get_field_metadata,
    get_metadata,
    has_metadata,
)


class Secret(Marker):
    """A marker class."""

    size: int = 0


class Plain:
    """A class that has nothing to do with markers."""


class Model:
    """The owner of the annotations."""


def make() -> Marker:
    """Return what nothing but a call can tell."""
    return Secret("made")


other = Marker("other")

type Broken = Annotated[Undefined, other]  # type: ignore[name-defined]  # noqa: F821


UNREAD = [
    # A name that is misspelled, local or imported for checkers only.
    ("Annotated[int, Typo]", "Typo"),
    ("Annotated[int, Typo.a]", "Typo.a"),
    ("Annotated[int, Typo(size=1)]", "Typo(size=1)"),
    ("Annotated[int, sys.typo]", "sys.typo"),
    ("Anotated[int, other]", "Anotated"),
    ("Annotated[Tree, other]", "Tree"),
    ("list[Tree]", "Tree"),
    ("sys.Tree | None", "sys.Tree"),
    ("list['Tree']", "Tree"),
    # What only running the code would tell.
    ("Annotated[int, make()]", "make()"),
    ("Annotated[int, 1 + 1]", "1 + 1"),
    ("make()", "make()"),
    ("make()[int]", "make()[int]"),
    # Text that is not an annotation.
    ("Annotated[int, other", "Annotated[int, other"),
    ("just a description", "just a description"),
    ("Annotated[()]", "Annotated[()]"),
]


@pytest.mark.parametrize(("source", "part"), UNREAD)
def test_strict_reports_what_was_not_read(source: str, part: str) -> None:
    """The same annotation silently matches nothing by default."""
    assert not has_metadata(source, Secret, Model)
    assert not Secret.exists(source, Model)
    get_metadata(source, Model)

    for search in (
        lambda: has_metadata(source, Secret, Model, strict=True),
        lambda: Secret.exists(source, Model, strict=True),
        lambda: get_metadata(source, Model, strict=True),
    ):
        with pytest.raises(UnresolvedAnnotationError) as caught:
            search()
        assert part in caught.value.parts
        assert caught.value.field == ""
        assert repr(part) in str(caught.value)


@pytest.mark.parametrize(
    "annotation",
    [
        int,
        "int",
        "typing.Optional[int]",
        "typing.Required[int]",
        "typing_extensions.ReadOnly[int]",
        "int | None",
        "dict[str, list[int]]",
        "tuple[int, ...]",
        "Callable[[int], str]",
        "Annotated[int, other]",
        "Annotated[int, 'doc', 5, (1, 2)]",
        "typing.Literal['x', 'Tree']",
        "typing.ClassVar[int]",
        Annotated[int, Plain()],
    ],
)
def test_strict_accepts_what_is_known(annotation: object) -> None:
    """The module ``typing`` may be imported for checkers only."""
    assert not has_metadata(annotation, Secret, Model, strict=True)
    assert get_metadata(annotation, Model, strict=True) == get_metadata(
        annotation, Model
    )


@pytest.mark.parametrize(
    "name",
    [
        "Union",
        "Optional",
        "ClassVar",
        "Final",
        "Required",
        "NotRequired",
        "ReadOnly",
        "Literal",
    ],
)
def test_name_of_a_form_may_be_another_alias(name: str) -> None:
    """``type Required[T] = Annotated[T, Secret]`` for checkers only."""
    source = f"{name}[str]"

    assert not has_metadata(source, Secret, Model)
    for shallow in (False, True):
        with pytest.raises(UnresolvedAnnotationError) as caught:
            has_metadata(source, Secret, Model, shallow=shallow, strict=True)
        assert caught.value.parts == (name,)
    with pytest.raises(UnresolvedAnnotationError, match=name):
        get_metadata(source, Model, strict=True)


def test_unresolved_form_is_still_read() -> None:
    """Most likely it is the form, so a marker inside is found."""
    source = "Required[Annotated[str, Secret]]"

    assert has_metadata(source, Secret, Model, shallow=True, strict=True)
    assert get_metadata(source, Model) == (Secret,)


@pytest.mark.parametrize(
    "source",
    [
        "Annotated[Tree, Secret]",
        "Annotated[int, Typo, Secret]",
        "Annotated[int, Secret(size=make())]",
    ],
)
def test_found_target_needs_no_more(source: str) -> None:
    """A search is sure once it has found the target, an extraction is not."""
    assert has_metadata(source, Secret, Model, strict=True)
    with pytest.raises(UnresolvedAnnotationError):
        get_metadata(source, Model, strict=True)


@pytest.mark.parametrize("item", ["Plain()", "[make()]", "other(**options)"])
def test_search_ignores_what_cannot_be_the_target(item: str) -> None:
    """An instance of another class is no marker, but it is left out."""
    source = f"Annotated[int, {item}]"

    assert not has_metadata(source, Secret, Model, strict=True)
    with pytest.raises(UnresolvedAnnotationError):
        get_metadata(source, Model, strict=True)


def test_shallow_strict_stays_out_of_containers() -> None:
    """What is not entered is not a part of the question."""
    source = "list[Tree]"

    assert not has_metadata(source, Secret, Model, shallow=True, strict=True)
    with pytest.raises(UnresolvedAnnotationError):
        has_metadata("Tree | None", Secret, Model, shallow=True, strict=True)
    with pytest.raises(UnresolvedAnnotationError):
        has_metadata("make()[int]", Secret, Model, shallow=True, strict=True)


class User:
    """A plain class with a misspelled marker."""

    name: str
    password: "Annotated[str, Secert]"  # type: ignore[name-defined]  # noqa: F821, UP037


@dataclass
class Account:
    """A dataclass with the same mistake."""

    name: str
    password: "Annotated[str, Secert]"  # type: ignore[name-defined]  # noqa: F821, UP037


class Form(BaseModel):
    """A model that pydantic cannot complete."""

    name: str
    password: "Annotated[str, Secert]"  # type: ignore[name-defined]  # noqa: F821, UP037


SEARCHES: list[tuple[type, Callable[..., Any], Callable[..., Any]]] = [
    (User, find_fields, get_field_metadata),
    (Account, dc.find_fields, dc.get_field_metadata),
    (Form, pd.find_fields, pd.get_field_metadata),
]


@pytest.mark.parametrize(
    ("cls", "find", "read"), SEARCHES, ids=["class", "dataclass", "pydantic"]
)
def test_strict_names_the_field(
    cls: type, find: Callable[..., Any], read: Callable[..., Any]
) -> None:
    """A secret that is not recognized does not go unnoticed."""
    assert find(cls, Secret) == []

    for search in (
        lambda: find(cls, Secret, strict=True),
        lambda: read(cls, strict=True),
    ):
        with pytest.raises(UnresolvedAnnotationError) as caught:
            search()
        assert caught.value.field == f"{cls.__name__}.password"
        assert caught.value.parts == ("Secert",)
        assert str(caught.value) == (
            f"{cls.__name__}.password: cannot resolve 'Secert'"
        )


def test_strict_mapping() -> None:
    """A mapping is searched like a class."""
    annotations = {"a": "Annotated[int, Secret]", "b": "Typo"}

    assert find_in_mapping(annotations, Secret, Model) == ["a"]
    with pytest.raises(UnresolvedAnnotationError, match="Model.b"):
        find_in_mapping(annotations, Secret, Model, strict=True)


def test_type_parameters_are_known_names() -> None:
    """The parameters of a class are visible in its annotations."""

    class Box[T]:
        item: "Annotated[T, other]"  # noqa: UP037

    assert find_fields(Box, other, strict=True) == ["item"]
    assert find_fields(Box, Secret, strict=True) == []


def test_alias_with_an_unknown_name() -> None:
    """One broken alias does not stop the search of other fields."""

    class Owner:
        broken: Broken
        good: Annotated[int, Secret]

    assert find_fields(Owner, Secret) == ["good"]
    assert find_fields(Owner, Broken) == ["broken"]
    with pytest.raises(UnresolvedAnnotationError, match="Owner.broken"):
        find_fields(Owner, Secret, strict=True)


@pytest.mark.skipif(
    sys.version_info < (3, 14), reason="needs lazily evaluated aliases"
)
def test_alias_is_read_as_far_as_possible() -> None:
    """The names of the owner do not replace those the alias lacks."""

    class Owner:
        Undefined = Annotated[int, Secret]
        value: Broken

    assert find_fields(Owner, other) == ["value"]
    assert find_fields(Owner, Secret) == []


@pytest.mark.skipif(
    sys.version_info < (3, 14), reason="needs lazily evaluated annotations"
)
def test_strict_reports_unquoted_names() -> None:
    """Python puts forward references in place of unknown names."""

    class Owner:
        value: Annotated[int, Missing.a]  # type: ignore[name-defined]  # noqa: F821

    assert find_fields(Owner, Secret) == []
    with pytest.raises(UnresolvedAnnotationError, match=r"Missing\.a"):
        find_fields(Owner, Secret, strict=True)


class Shop:
    """A class with several names that exist for checkers only."""

    id: "Annotated[int, Secret]"  # noqa: UP037
    owner: "Tree"  # type: ignore[name-defined]  # noqa: F821, UP037
    limit: "Annotated[int, Plain(), make()]"  # type: ignore[valid-type]  # noqa: UP037
    items: "list[Item] | Tree | Item"  # type: ignore[name-defined]  # noqa: F821, UP037


def test_everything_unresolved_is_listed() -> None:
    """One call tells what a strict search would stop at, one by one."""
    assert find_unresolved(Shop) == {
        "owner": ("Tree",),
        "limit": ("make()",),
        "items": ("Item", "Tree"),
    }
    assert find_unresolved(Shop, shallow=True) == {
        "owner": ("Tree",),
        "limit": ("make()",),
        "items": ("Tree", "Item"),
    }
    assert find_unresolved(Plain) == {}


@pytest.mark.parametrize(
    ("cls", "find"),
    [
        (User, find_unresolved),
        (Account, dc.find_unresolved),
        (Form, pd.find_unresolved),
    ],
    ids=["class", "dataclass", "pydantic"],
)
def test_unresolved_parts_of_each_kind_of_class(
    cls: type, find: Callable[..., Any]
) -> None:
    """The adapters have the function too."""
    assert find(cls) == {"password": ("Secert",)}
    with pytest.raises(TypeError, match="expected a class"):
        find(None)


class Failing:
    """Aliases that fail with something else than a missing name."""

    type Attribute = Annotated[sys.missing, other]  # type: ignore[name-defined]
    type Type = Annotated[int[str], other]  # type: ignore[type-arg]
    type Value = Annotated[int, 1 / 0]


@pytest.mark.parametrize("name", ["Attribute", "Type", "Value"])
def test_alias_that_raises_does_not_stop_the_search(name: str) -> None:
    """Evaluating an alias runs its code, which may raise anything."""
    alias = vars(Failing)[name]
    annotations = {"broken": alias, "good": Annotated[int, Secret]}

    assert find_in_mapping(annotations, Secret, Model) == ["good"]
    assert find_in_mapping(annotations, alias, Model) == ["broken"]


def test_alias_that_raises_is_reported() -> None:
    """Nobody knows what it would have been."""
    alias = vars(Failing)["Value"]

    with pytest.raises(UnresolvedAnnotationError, match="'Value'"):
        has_metadata(alias, Secret, Model, strict=True)


type UnknownDefault[X = Undefined] = X | None  # type: ignore[name-defined]  # noqa: F821


@pytest.mark.parametrize("shallow", [False, True])
def test_default_of_a_parameter_is_reported(shallow: bool) -> None:
    """It matters only if there is no argument."""
    for annotation in ("UnknownDefault[()]", UnknownDefault[()]):  # type: ignore[misc]
        assert not has_metadata(annotation, Secret, Model, shallow=shallow)
        with pytest.raises(UnresolvedAnnotationError, match="'X'"):
            has_metadata(
                annotation, Secret, Model, shallow=shallow, strict=True
            )
    assert not has_metadata("UnknownDefault[int]", Secret, Model, strict=True)
