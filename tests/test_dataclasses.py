"""Tests for the search of dataclass fields."""

import sys
from dataclasses import InitVar, dataclass
from types import ModuleType
from typing import Annotated, ClassVar

import pytest

import magic_marker
from magic_marker import Marker, UnknownMarkerError
from magic_marker.dataclasses import (
    find_fields,
    get_field_annotations,
)


class Body(Marker, paths=("secret",)):
    """Markers with declared paths."""


secret = Body.secret

type Secret[T] = Annotated[T, secret]


@dataclass
class Account:
    """A base dataclass with marked and unmarked fields."""

    shared: ClassVar[Annotated[int, secret]] = 0

    token: Annotated[str, secret]
    note: str = ""
    removed: Annotated[str, secret] = ""


@dataclass
class User(Account):
    """A dataclass that nests, redeclares and adds fields."""

    removed: str = ""
    setup: InitVar[Annotated[int, secret]] = 0
    optional: Annotated[str, secret] | None = None
    items: "list[Annotated[int, secret]] | None" = None  # noqa: UP037
    alias: Secret[int] = 0


def test_finds_marked_fields_in_field_order() -> None:
    """Inherited, nested and stringized fields are found."""
    assert find_fields(User, secret) == [
        "token",
        "optional",
        "items",
        "alias",
    ]


def test_finds_an_alias() -> None:
    """A PEP 695 alias can be the target."""
    assert find_fields(User, Secret) == ["alias"]


def test_field_annotations_exclude_pseudo_fields() -> None:
    """``ClassVar`` and ``InitVar`` are not fields."""
    annotations = get_field_annotations(User)
    assert list(annotations) == [
        "token",
        "note",
        "removed",
        "optional",
        "items",
        "alias",
    ]
    assert annotations["items"] == "list[Annotated[int, secret]] | None"


def test_slots_dataclass() -> None:
    """A class rebuilt for ``__slots__`` is searched the same way."""

    @dataclass(slots=True)
    class Slotted:
        value: "Annotated[int, secret]"  # noqa: UP037

    assert find_fields(Slotted, secret) == ["value"]


def test_does_not_run_strings_and_accepts_unknown_names() -> None:
    """Quoted calls are not executed; forward references are searched."""

    @dataclass
    class Owner:
        @staticmethod
        def boom() -> type:
            raise AssertionError("function was called")

        call: "Annotated[int, boom()]"  # noqa: UP037
        later: "Annotated[Undefined, secret]"  # type: ignore[name-defined]  # noqa: F821

    assert find_fields(Owner, secret) == ["later"]


@pytest.mark.skipif(
    sys.version_info < (3, 14),
    reason="unquoted unknown names need Python 3.14",
)
def test_searches_an_unquoted_unknown_name() -> None:
    """The field type of an unknown name is a forward reference."""

    @dataclass
    class Owner:
        later: Annotated[Undefined, secret]  # type: ignore[name-defined]  # noqa: F821

    assert find_fields(Owner, secret) == ["later"]


def test_inherited_string_is_read_with_the_declaring_class(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A base from another module keeps the meaning of its names."""
    module = ModuleType("fake_dataclass_base")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    module.__dict__["secret"] = secret
    exec(
        "from __future__ import annotations\n"
        "from dataclasses import dataclass\n"
        "from typing import Annotated\n"
        "@dataclass\n"
        "class Remote:\n"
        "    value: Annotated[int, local]\n"
        "    local = secret\n",
        module.__dict__,
    )

    @dataclass
    class Local(module.Remote):  # type: ignore[name-defined, misc]
        local = "not a marker"

    assert find_fields(Local, secret) == ["value"]


def test_misspelled_path_in_a_string_raises() -> None:
    """Typos are reported for dataclasses too."""

    @dataclass
    class Model:
        value: "Annotated[int, Body.sceret]"  # noqa: UP037

    with pytest.raises(UnknownMarkerError):
        find_fields(Model, secret)


def test_rejects_a_plain_class() -> None:
    """Only dataclasses have fields."""

    class Plain:
        value: Annotated[int, secret]

    with pytest.raises(TypeError):
        find_fields(
            Plain,  # type: ignore[arg-type]
            secret,
        )


def test_field_of_a_diamond_is_the_one_in_effect() -> None:
    """A dataclass does not follow the MRO here, and the search follows it."""
    secret = Marker("secret")

    @dataclass
    class Top:
        value: Annotated[int, secret] = 1

    @dataclass
    class Left(Top):
        pass

    @dataclass
    class Right(Top):
        value: int = 2

    @dataclass
    class Bottom(Left, Right):
        pass

    assert Bottom().value == 1
    assert find_fields(Bottom, secret) == ["value"]
    assert magic_marker.find_fields(Bottom, secret) == []
