"""Tests for the search of pydantic model fields."""

from typing import Annotated, ClassVar

import pytest
from pydantic import BaseModel, Field

from magic_marker import Marker, UnknownMarkerError
from magic_marker.pydantic import (
    find_meta_annotation_in_pydantic_attributes,
    get_field_annotations,
)


class Body(Marker, paths=("secret",)):
    """Markers with declared paths."""


class Open(Marker):
    """Markers that accept any path."""


secret = Body.secret


class Account(BaseModel):
    """A base model with marked and unmarked fields."""

    shared: ClassVar[Annotated[int, secret]] = 0

    token: Annotated[str, secret]
    note: str = ""
    removed: Annotated[str, secret] = ""


class User(Account):
    """A model that nests, redeclares and constrains fields."""

    removed: str = ""
    optional: Annotated[str, secret] | None = None
    items: list[Annotated[int, secret]] = []
    count: Annotated[int, secret, Field(gt=0, alias="total")] = 1


def test_finds_marked_fields_in_model_order() -> None:
    """Inherited, nested and constrained fields are found."""
    assert find_meta_annotation_in_pydantic_attributes(secret, User) == [
        "token",
        "optional",
        "items",
        "count",
    ]


def test_field_annotations_follow_model_fields() -> None:
    """``ClassVar`` is not a field, and metadata is kept."""
    annotations = get_field_annotations(User)
    assert list(annotations) == list(User.model_fields)
    assert annotations["token"] == Annotated[str, secret]


@pytest.mark.parametrize("marker", [Open("body"), Marker("plain")])
def test_open_markers_do_not_disturb_pydantic(marker: Marker) -> None:
    """Dynamic attributes do not change validation or the schema."""

    class Model(BaseModel):
        value: Annotated[int, marker]

    assert Model(value=1).value == 1
    assert (
        Model.model_json_schema()["properties"]["value"]["type"] == "integer"
    )
    assert find_meta_annotation_in_pydantic_attributes(marker, Model) == [
        "value"
    ]


def test_finds_marker_before_and_after_a_model_is_rebuilt() -> None:
    """A field with a type that is not defined yet is still searched."""

    class Node(BaseModel):
        child: "Annotated[Leaf, secret]"  # noqa: UP037

    before = find_meta_annotation_in_pydantic_attributes(secret, Node)

    class Leaf(BaseModel):
        pass

    Node.model_rebuild(_types_namespace={"Leaf": Leaf, "secret": secret})
    after = find_meta_annotation_in_pydantic_attributes(secret, Node)

    assert before == after == ["child"]


def test_misspelled_marker_path_is_still_an_error() -> None:
    """Pydantic does not hide ``UnknownMarkerError``."""
    with pytest.raises(UnknownMarkerError):

        class Model(BaseModel):
            value: Annotated[int, Body.sceret]

        find_meta_annotation_in_pydantic_attributes(secret, Model)
