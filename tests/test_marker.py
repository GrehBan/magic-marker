"""Tests for marker objects."""

from typing import Annotated

import pytest

from magic_marker import Marker, UnknownMarkerError


class Field(Marker):
    """An open marker class: any path is allowed."""


class Other(Marker):
    """A second marker class with the same names."""


class Tagged(Marker):
    """A marker that carries extra state."""

    def __init__(self, name: str, default: int = 0) -> None:
        """Store a default next to the name."""
        super().__init__(name)
        self.default = default


class Request(Marker, paths=("body", "query.page.size")):
    """A marker class with declared paths."""

    def helper(self) -> str:
        """Be a real attribute next to the declared paths."""
        return self.name


class Extended(Request, paths=("header",)):
    """A subclass that adds a path."""


class Inherited(Request):
    """A subclass that adds nothing."""


class Nothing(Marker, paths=()):
    """A marker class that declares no paths."""


def test_instance_attribute_creates_child() -> None:
    """Attribute access extends the dotted name and keeps the class."""
    child = Field("body").path.value
    assert type(child) is Field
    assert child.name == "body.path.value"
    assert repr(child) == "Field('body.path.value')"


def test_class_attribute_creates_marker() -> None:
    """Unknown class attributes become markers."""
    assert Field.REQUEST.PARAM == Field("REQUEST.PARAM")


@pytest.mark.parametrize("target", [Field, Field("body"), Request])
def test_private_attribute_raises(target: object) -> None:
    """Private names never create markers."""
    with pytest.raises(AttributeError):
        _ = target._private  # type: ignore[attr-defined]


def test_open_class_accepts_any_name() -> None:
    """Without declared paths a misspelling is a new marker."""
    assert hasattr(Field, "regster")
    assert Field.name == Field("name")
    assert Field("body").name == "body"


def test_declared_paths_and_their_prefixes() -> None:
    """Every declared path can be reached step by step."""
    assert Request.body == Request("body")
    assert Request.query.page.size == Request("query.page.size")
    assert Request("query").page == Request("query.page")
    assert Request.body.helper() == "body"


@pytest.mark.parametrize(
    "access",
    [
        lambda: Request.bdy,
        lambda: Request.body.page,
        lambda: Request.query.pgae,
        lambda: Request("bdy"),
        lambda: Nothing.body,
    ],
    ids=["class", "child", "nested", "constructor", "empty"],
)
def test_undeclared_path_raises(access: object) -> None:
    """A misspelled path is an error."""
    assert callable(access)
    with pytest.raises(UnknownMarkerError):
        access()


def test_unknown_marker_error_is_an_attribute_error() -> None:
    """``hasattr`` reports undeclared names as missing."""
    assert not hasattr(Request, "bdy")
    assert not hasattr(Request("body"), "bdy")


def test_subclass_inherits_and_extends_paths() -> None:
    """A subclass keeps the parent's paths and may add more."""
    assert Extended.header.name == "header"
    assert Extended.body.name == "body"
    assert Inherited.body.name == "body"
    with pytest.raises(UnknownMarkerError):
        _ = Request.header
    with pytest.raises(UnknownMarkerError):
        _ = Inherited.header


@pytest.mark.parametrize(
    "path",
    [
        "",
        "a..b",
        "_private",
        "a._b",
        "not-a-name",
        "a.name",
        "helper",
        "exists",
        "a.exists",
    ],
)
def test_unreachable_declaration_raises(path: str) -> None:
    """A path that attribute access cannot produce is rejected."""
    with pytest.raises(ValueError, match="path|in use"):

        class Broken(Request, paths=(path,)):
            pass


def test_name_is_allowed_as_first_segment() -> None:
    """``Class.name`` creates a marker, unlike ``marker.name``."""

    class Named(Marker, paths=("name",)):
        pass

    assert Named.name.name == "name"


def test_single_string_is_not_a_collection_of_paths() -> None:
    """A lone string would silently declare single letters."""
    with pytest.raises(TypeError):

        class Broken(Marker, paths="body"):
            pass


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


@pytest.mark.parametrize(
    "annotation",
    [
        Annotated[int, Request.body],
        list[Annotated[int, Request("body")]],
        "Annotated[int, Request.body]",
    ],
)
def test_exists_finds_the_marker(annotation: object) -> None:
    """The method searches objects and strings."""
    assert Request.body.exists(annotation, Request)


@pytest.mark.parametrize(
    "annotation",
    [
        int,
        Annotated[int, Request.query],
        Annotated[int, Extended.body],
        "Annotated[int, Request.query]",
    ],
)
def test_exists_ignores_other_markers(annotation: object) -> None:
    """Another path or another class is not this marker."""
    assert not Request.body.exists(annotation, Request)


def test_exists_reports_a_misspelled_path() -> None:
    """Errors from the search are not swallowed."""
    with pytest.raises(UnknownMarkerError):
        Request.body.exists("Annotated[int, Request.bdy]", Request)


def test_exists_is_not_a_path_segment() -> None:
    """The method name is taken from the paths of open classes too."""
    assert not isinstance(Field("a").exists, Marker)
    assert not isinstance(Field.exists, Marker)


def test_metaclass_attribute_cannot_be_declared() -> None:
    """``mro`` comes from ``type``, so class access never makes a marker."""
    with pytest.raises(ValueError, match="already in use"):

        class Bad(Marker, paths=("mro",)):
            pass

    class Fine(Marker, paths=("tree.mro",)):
        pass

    assert Fine.tree.mro == Fine("tree.mro")


def test_equality_compares_slots() -> None:
    """State kept in ``__slots__`` is not invisible."""

    class Slotted(Marker):
        __slots__ = ("unit",)

        def __init__(self, name: str, unit: str = "m") -> None:
            super().__init__(name)
            self.unit = unit

    assert Slotted("a", "m") == Slotted("a", "m")
    assert Slotted("a", "m") != Slotted("a", "km")
