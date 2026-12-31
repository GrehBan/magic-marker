"""Tests for marker objects and the registry."""

import pytest

from magic_marker import Marker, MarkerRegistry, marker_qualname


class Field(Marker):
    """Markers used by these tests."""


class Other(Marker):
    """A second marker class with the same names."""


class Tagged(Marker):
    """A marker that carries extra state."""

    def __init__(self, name: str, default: int = 0) -> None:
        """Store a default next to the name."""
        super().__init__(name)
        self.default = default


type Alias = int


def test_instance_attribute_creates_child() -> None:
    """Attribute access extends the dotted name and keeps the class."""
    child = Field("body").path.value
    assert type(child) is Field
    assert child.name == "body.path.value"
    assert repr(child) == "Field('body.path.value')"


def test_class_attribute_creates_marker() -> None:
    """Unknown class attributes become markers."""
    assert Field.REQUEST.PARAM == Field("REQUEST.PARAM")


@pytest.mark.parametrize("target", [Field, Field("body")])
def test_private_attribute_raises(target: object) -> None:
    """Private names never create markers."""
    with pytest.raises(AttributeError):
        _ = target._private  # type: ignore[attr-defined]


def test_any_public_name_is_a_path_segment() -> None:
    """A misspelled name is a new marker; this is the documented design."""
    assert hasattr(Field, "regster")
    assert Field.name == Field("name")
    assert Field("body").name == "body"


def test_equality_uses_class_and_name() -> None:
    """Equal markers are interchangeable in sets and dictionaries."""
    assert Field("a") == Field("a")
    assert len({Field("a"), Field("a")}) == 1
    assert Field("a") != Field("b")
    assert Field("a") != Other("a")
    assert Field("a") != "a"


def test_equality_includes_extra_attributes() -> None:
    """Markers with different state are not equal."""
    assert Tagged("page", 1) == Tagged("page", 1)
    assert Tagged("page", 1) != Tagged("page", 2)


def test_decorator_keeps_the_decorated_class() -> None:
    """Using a marker as a decorator registers and returns the class."""

    @Field("decorator")
    class Decorated(Marker):
        pass

    assert isinstance(Decorated, type)
    assert Decorated.__name__ == "Decorated"


def test_call_returns_its_argument() -> None:
    """Registering an instance or alias returns it unchanged."""
    marker = Field("a")
    other = Field("b")
    assert marker(other) is other
    assert marker(Alias) is Alias


def test_marker_qualname() -> None:
    """Qualified names include the module and class."""
    assert marker_qualname(Field) == f"{__name__}.Field"
    assert marker_qualname(Field("x")) == f"{__name__}.Field.x"
    assert marker_qualname(Alias) == f"{__name__}.Alias"


def test_subclass_is_registered() -> None:
    """Defining a marker subclass registers it."""
    assert Marker.__registry__.resolve("Field", Field) is Field


@pytest.mark.parametrize(
    "name", [f"{__name__}.Field.auth", "Field.auth"], ids=["full", "relative"]
)
def test_registry_resolves_full_and_relative_names(name: str) -> None:
    """A dotted name may be qualified or relative to the owner's module."""
    registry = MarkerRegistry()
    registry.register(Field("auth"))
    assert registry.resolve(name, Field) is Field


def test_registry_returns_none_for_unknown_name() -> None:
    """Unknown names resolve to nothing."""
    assert MarkerRegistry().resolve("nope", Field) is None
