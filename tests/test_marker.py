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
        return self._marker_name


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
    assert child._marker_name == "body.path.value"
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
    assert Field("body")._marker_name == "body"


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
    assert Extended.header._marker_name == "header"
    assert Extended.body._marker_name == "body"
    assert Inherited.body._marker_name == "body"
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

    assert Named.name._marker_name == "name"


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


class Sized(Marker):
    """A marker class with a field given by an annotation."""

    max_len: int = 0

    def helper(self) -> None:
        """Be a method, which a call must not replace."""


def test_call_returns_a_configured_copy() -> None:
    """The marker that is called stays as it was."""
    base = Sized.title

    first = base(max_len=1)
    second = base(max_len=2)

    assert (base.max_len, first.max_len, second.max_len) == (0, 1, 2)
    assert type(first) is Sized
    assert repr(first) == "Sized('title')"
    assert first != second


def test_call_without_keywords_is_an_equal_copy() -> None:
    """Nothing is shared and nothing changes."""
    base = Sized.title

    assert base() == base
    assert base() is not base


@pytest.mark.parametrize(
    "keyword",
    ["maxlen", "helper", "exists", "_paths", "_marker_name", "marker_name"],
)
def test_call_rejects_what_is_not_a_field(keyword: str) -> None:
    """A typo, a method or the state of ``Marker`` is an error."""
    with pytest.raises(TypeError, match="unexpected keyword|reserved"):
        Sized.title(**{keyword: 1})


def test_call_rejects_positional_arguments() -> None:
    """Fields are named."""
    with pytest.raises(TypeError):
        Sized.title(1)  # type: ignore[call-arg, misc]


def test_call_replaces_attributes_of_the_instance_and_slots() -> None:
    """State set in ``__init__`` and in ``__slots__`` counts as fields."""

    class Stored(Marker):
        __slots__ = ("unit",)

        def __init__(self, marker_name: str, size: int = 0) -> None:
            super().__init__(marker_name)
            self.size = size
            self.unit = "m"

    base = Stored("a")

    changed = base(size=3, unit="km")

    assert (changed.size, changed.unit) == (3, "km")
    assert (base.size, base.unit) == (0, "m")


def test_call_of_a_class_makes_a_marker() -> None:
    """The descriptor serves instances and leaves the constructor alone."""
    assert Sized.__call__("title") == Sized.title


def test_subclass_equals_the_marker_it_names() -> None:
    """``class Secret(Marker)`` stands for ``Marker("Secret")``."""

    class Secret(Marker):
        pass

    class Strong(Secret):
        pass

    assert Secret == Marker("Secret")
    assert Marker("Secret") == Secret
    assert hash(Secret) == hash(Marker("Secret"))
    assert {Secret: 1}[Marker("Secret")] == 1
    assert Secret != Marker("Other")
    # The parent is the class of the marker.
    assert Strong == Secret("Strong")
    assert Strong != Marker("Strong")
    assert Secret != Secret("Secret")
    assert Secret != "Secret"


def test_classes_are_equal_only_to_themselves() -> None:
    """The same name in two modules does not merge two classes."""

    def make() -> type[Marker]:
        class Secret(Marker):
            pass

        return Secret

    one, two = make(), make()

    assert one == one
    assert one != two
    assert len({one, two}) == 2
    assert Marker != Marker("Marker")
    assert len({Marker, Marker("Marker")}) == 2


def test_subclass_equality_covers_the_fields() -> None:
    """A class stands for the marker as its parent would build it."""

    class Rated(Marker):
        def __init__(self, marker_name: str, rate: int = 0) -> None:
            super().__init__(marker_name)
            self.rate = rate

    class Child(Rated):
        pass

    class Strict(Marker):
        def __init__(self, marker_name: str, rate: int) -> None:
            super().__init__(marker_name)

    class Item(Strict):
        pass

    assert Child == Rated("Child")
    assert Child != Rated("Child", 5)
    # ``Strict("Item")`` cannot be built, so nothing is equal to it.
    assert Item != Strict("Item", 1)


def test_children_of_a_subclass_keep_their_names() -> None:
    """The name of the class is not a prefix of its paths."""
    assert Field.body == Field("body")
    assert repr(Field.body) == "Field('body')"


class Secret(Marker):
    """A class that is a marker itself."""


class Holder:
    """An owner with names that the marker classes do not see."""

    tag = Secret
    key = Secret.key


def test_exists_on_a_class_searches_for_the_class() -> None:
    """A class and its own markers are different targets."""
    assert Secret.exists(Annotated[int, Secret], Holder)
    assert Secret.exists(Annotated[int, Marker("Secret")], Holder)
    assert Marker("Secret").exists(Annotated[int, Secret], Holder)
    assert not Secret.exists(Annotated[int, Secret.key], Holder)
    assert not Secret.key.exists(Annotated[int, Secret], Holder)


def test_exists_resolves_names_in_the_owner() -> None:
    """The class of the marker is not the namespace of the annotation."""
    assert Secret.exists("Annotated[int, tag]", Holder)
    assert Secret.key.exists("Annotated[int, key]", Holder)
    assert not Secret.exists("Annotated[int, tag]", Secret)


def test_exists_on_a_class_takes_shallow() -> None:
    """The option reaches the search."""
    nested = list[Annotated[int, Secret]]

    assert Secret.exists(nested, Holder)
    assert not Secret.exists(nested, Holder, shallow=True)


def test_exists_requires_an_owner() -> None:
    """Without it a string could silently match nothing."""
    with pytest.raises(TypeError, match="owner"):
        Secret.exists(Annotated[int, Secret])  # type: ignore[call-arg]


def test_class_without_a_name_is_configured() -> None:
    """``Sized(...)`` configures the marker that the class stands for."""
    configured = Sized(max_len=5)

    assert configured.max_len == 5
    assert Sized.max_len == 0
    assert repr(configured) == "Sized()"
    assert configured(max_len=6) == Sized(max_len=6)
    assert configured.exists(Annotated[int, Sized], Holder)


def test_class_without_fields_equals_the_class() -> None:
    """All three forms of one marker are equal and hash alike."""
    forms = [Sized, Sized(), Marker("Sized")]

    assert all(one == other for one in forms for other in forms)
    assert len(set(forms)) == 1
    assert Sized(max_len=5) not in forms
    assert Sized("Sized") not in forms


def test_named_marker_takes_fields_at_once() -> None:
    """A name and fields together match a call of the marker."""
    assert Sized("title", max_len=5) == Sized.title(max_len=5)


@pytest.mark.parametrize("keyword", ["maxlen", "helper", "exists", "_paths"])
def test_constructor_rejects_what_is_not_a_field(keyword: str) -> None:
    """The constructor is as strict as the call."""
    with pytest.raises(TypeError, match="unexpected keyword"):
        Sized(**{keyword: 1})


def test_marker_itself_needs_a_name() -> None:
    """``Marker`` stands for nothing."""
    with pytest.raises(TypeError, match="needs a name"):
        Marker()


def test_closed_class_can_be_configured() -> None:
    """Declared paths limit the children and not the class itself."""

    class Limit(Marker, paths=("upper",)):
        value: int = 0

    assert Limit(value=3).value == 3
    assert Limit(value=3).upper == Limit.upper
    with pytest.raises(UnknownMarkerError):
        _ = Limit(value=3).lower
