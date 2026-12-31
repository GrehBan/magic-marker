"""Tests for the search of pydantic model fields."""

import sys
from types import ModuleType
from typing import Annotated, ClassVar

import pytest
from pydantic import BaseModel, Field

from magic_marker import Marker, UnknownMarkerError
from magic_marker.pydantic import (
    find_fields,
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
    assert find_fields(User, secret) == [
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
    assert find_fields(Model, marker) == ["value"]


def test_finds_marker_before_and_after_a_model_is_rebuilt() -> None:
    """A field with a type that is not defined yet is still searched."""

    class Node(BaseModel):
        child: "Annotated[Leaf, secret]"  # noqa: UP037

    before = find_fields(Node, secret)

    class Leaf(BaseModel):
        pass

    Node.model_rebuild(_types_namespace={"Leaf": Leaf, "secret": secret})
    after = find_fields(Node, secret)

    assert before == after == ["child"]


def test_misspelled_marker_path_is_still_an_error() -> None:
    """Pydantic does not hide ``UnknownMarkerError``."""
    with pytest.raises(UnknownMarkerError):

        class Model(BaseModel):
            value: Annotated[int, Body.sceret]

        find_fields(Model, secret)


def test_unresolved_inherited_field_is_read_in_its_own_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A subclass module cannot redirect the names of the base class."""
    remote = ModuleType("remote_models")
    monkeypatch.setitem(sys.modules, remote.__name__, remote)
    exec(  # noqa: S102
        "from typing import Annotated\n"
        "from pydantic import BaseModel\n"
        "from magic_marker import Marker\n"
        "secret = Marker('base')\n"
        "class RemoteBase(BaseModel):\n"
        "    child: 'Annotated[Leaf, secret]'\n",
        vars(remote),
    )
    local = ModuleType("local_models")
    monkeypatch.setitem(sys.modules, local.__name__, local)
    vars(local)["RemoteBase"] = vars(remote)["RemoteBase"]
    exec(  # noqa: S102
        "from magic_marker import Marker\n"
        "secret = Marker('local')\n"
        "class Child(RemoteBase):\n"
        "    pass\n",
        vars(local),
    )
    child = vars(local)["Child"]

    assert find_fields(child, vars(remote)["secret"]) == ["child"]
    assert find_fields(child, vars(local)["secret"]) == []


def test_rejects_a_plain_class() -> None:
    """The error matches the one of the dataclass search."""

    class Plain:
        pass

    with pytest.raises(TypeError, match="not a pydantic model"):
        find_fields(Plain, Marker("m"))  # type: ignore[arg-type]
