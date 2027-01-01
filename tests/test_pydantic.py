"""Tests for the search of pydantic model fields."""

import sys
from collections.abc import Callable
from types import ModuleType
from typing import Annotated, Any, ClassVar

import pytest
from pydantic import BaseModel, Field

from magic_marker import Marker, UnknownMarkerError
from magic_marker.pydantic import (
    _forward_texts,
    find_fields,
    get_field_annotations,
    get_field_metadata,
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


_HEADER = (
    "from typing import Annotated, Generic, Literal, Optional, TypeVar\n"
    "from annotated_types import Gt\n"
    "from pydantic import BaseModel, Field\n"
    "from magic_marker import Marker\n"
    "T = TypeVar('T')\n"
)
_ANNOTATION = "'Annotated[Leaf, secret]'"
_MODEL = f"class Base(BaseModel):\n    f: {_ANNOTATION}\n"
_MIXIN = f"class Base:\n    f: {_ANNOTATION}\n"
_GENERIC = (
    f"class Base(BaseModel, Generic[T]):\n    f: {_ANNOTATION}\n    g: T\n"
)
_PLAIN_CHILD = "class Child(Base, BaseModel):\n    pass\n"
_CHILD = "class Child(Base):\n    pass\n"


def _two_modules(
    monkeypatch: pytest.MonkeyPatch, base: str, child: str
) -> tuple[ModuleType, ModuleType]:
    """Define ``Base`` and ``Child`` where ``secret`` means other markers."""
    remote = ModuleType("mixin_base")
    local = ModuleType("mixin_child")
    for module, marker, source in (
        (remote, "base", base),
        (local, "child", child),
    ):
        monkeypatch.setitem(sys.modules, module.__name__, module)
        if module is local:
            vars(local)["Base"] = vars(remote)["Base"]
        exec(  # noqa: S102
            f"{_HEADER}secret = Marker('{marker}')\n{source}", vars(module)
        )
    return remote, local


@pytest.mark.parametrize(
    ("base", "child"),
    [
        (_MODEL, _CHILD),
        (_MODEL, "Leaf = int\n" + _CHILD),
        (_MODEL, _CHILD + "Leaf = int\nChild.model_rebuild()\n"),
        (_GENERIC, "Leaf = int\nclass Child(Base[int]):\n    pass\n"),
        (_MIXIN, _PLAIN_CHILD),
        (_MIXIN, "Leaf = int\n" + _PLAIN_CHILD),
        (
            f"class Base:\n    f: Optional[{_ANNOTATION}]\n",
            "Leaf = int\n" + _PLAIN_CHILD,
        ),
        (
            "class Base:\n"
            "    f: \"dict[str, 'Annotated[Leaf, secret]'] | None\"\n",
            "Leaf = int\n" + _PLAIN_CHILD,
        ),
        (
            "class Base:\n"
            "    f: \"Annotated[Literal['Leaf'], 'Leaf', secret]\"\n",
            "Leaf = int\n" + _PLAIN_CHILD,
        ),
        ("Leaf = int\n" + _MODEL, "Leaf = str\n" + _CHILD),
        ("Leaf = int\n" + _MIXIN, "Leaf = str\n" + _PLAIN_CHILD),
    ],
    ids=[
        "model",
        "child_has_the_name",
        "child_rebuilds",
        "generic",
        "mixin",
        "mixin_child_has_the_name",
        "mixin_optional",
        "mixin_nested_string",
        "mixin_values_are_not_names",
        "model_shadowed",
        "mixin_shadowed",
    ],
)
def test_inherited_field_means_what_its_declaring_class_says(
    monkeypatch: pytest.MonkeyPatch, base: str, child: str
) -> None:
    """Markers of the subclass module never leak into a base field."""
    remote, local = _two_modules(monkeypatch, base, child)
    model = vars(local)["Child"]

    assert "f" in find_fields(model, vars(remote)["secret"])
    assert find_fields(model, vars(local)["secret"]) == []


def test_mixin_field_keeps_its_constraints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Constraints collected by pydantic come along with the base reading."""
    remote, local = _two_modules(
        monkeypatch,
        f"class Base:\n    f: {_ANNOTATION} = Field(gt=0)\n",
        "Leaf = int\n" + _PLAIN_CHILD,
    )

    found = get_field_metadata(vars(local)["Child"])["f"]

    assert vars(remote)["secret"] in found
    assert vars(local)["secret"] not in found
    assert any(type(item).__name__ == "Gt" for item in found)


def test_resolvable_mixin_field_is_left_to_pydantic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A field without unbound names keeps what pydantic evaluated."""
    _, local = _two_modules(
        monkeypatch,
        "class Base:\n    f: \"Annotated[int, Marker('inline')]\"\n",
        _PLAIN_CHILD,
    )

    assert find_fields(vars(local)["Child"], Marker("inline")) == ["f"]


def test_mixin_field_does_not_repeat_its_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pydantic adds only what the string of the mixin does not tell."""
    module = ModuleType("fake_mixin")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    source = """
from typing import Annotated
from annotated_types import Gt
from magic_marker import Marker

class Tag(Marker):
    size: int = 0

limit = Gt(1)

class Mixin:
    value: "Annotated[Leaf, Tag, 'doc', limit, Gt(0), Tag.a(size=1)]"
"""
    exec(source, module.__dict__)
    # The names of the subclass hide those of the mixin.
    other = ModuleType("fake_child")
    monkeypatch.setitem(sys.modules, other.__name__, other)
    source = """
from annotated_types import Gt
from fake_mixin import Mixin, limit
from magic_marker import Marker
from pydantic import BaseModel
from typing import Annotated

Leaf = int

class Tag(Marker):
    size: int = 0

class Child(Mixin, BaseModel):
    pass
"""
    exec(source, other.__dict__)

    metadata = get_field_metadata(other.Child)["value"]

    assert metadata == (
        module.Tag,
        "doc",
        module.limit,
        module.Tag.a(size=1),
        type(module.limit)(0),
    )
    assert find_fields(other.Child, module.Tag) == ["value"]
    assert find_fields(other.Child, other.Tag) == []


def test_redeclared_field_has_the_meaning_of_the_subclass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What the base could not resolve no longer matters."""
    source = "from pydantic import BaseModel\ntag = object()\n"
    for name, text in {
        "fake_base": "class Base(BaseModel):\n    f: 'Annotated[Leaf, tag]'\n",
        "fake_child": "from fake_base import Base\nLeaf = int\n"
        "class Child(Base):\n    f: 'Annotated[Leaf, tag]'\n",
    }.items():
        module = ModuleType(name)
        monkeypatch.setitem(sys.modules, name, module)
        exec("from typing import Annotated\n" + source + text, vars(module))
    base_tag = vars(sys.modules["fake_base"])["tag"]

    assert find_fields(module.Child, module.tag) == ["f"]
    assert find_fields(module.Child, base_tag) == []


def test_texts_of_a_nested_alias_take_no_exponential_time() -> None:
    """``Pair`` nested n times has 2**n ways to its argument."""
    nested: Any = Callable[["Text"], int]  # noqa: F821
    for _ in range(60):
        nested = tuple[nested, nested]

    assert _forward_texts(nested) == ["Text"]


type Maybe[X] = X | None


class Shallow(BaseModel):
    """A field that takes a walk, with metadata that pydantic keeps apart."""

    value: Annotated[Maybe[int], secret]


def test_metadata_of_a_field_that_takes_a_walk() -> None:
    """Both parts of the field are read."""
    for shallow in (False, True):
        assert find_fields(Shallow, secret, shallow=shallow) == ["value"]
        found = get_field_metadata(Shallow, shallow=shallow)
        assert found == {"value": (secret,)}
