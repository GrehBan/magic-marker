"""Tests for marker objects."""

import builtins
import copy
import pickle
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property, partialmethod
from itertools import product
from typing import Annotated, Any, ClassVar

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
    assert repr(first) == "Sized('title', max_len=1)"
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
    """Calling a marker configures it, and the constructor stays alone."""
    assert Sized("title") == Sized.title
    assert Sized.__call__(Sized.title, max_len=5) == Sized.title(max_len=5)


def test_class_is_not_a_marker_with_its_name() -> None:
    """A class is a marker of its own, whatever its parent can name."""

    class Secret(Marker):
        pass

    class Strong(Secret):
        pass

    assert Secret != Marker("Secret")
    assert Marker("Secret") != Secret
    assert Secret != Secret("Secret")
    assert Strong != Secret("Strong")
    assert Strong != Secret
    assert Secret != "Secret"
    assert len({Secret, Strong, Marker("Secret"), Secret("Strong")}) == 4


def test_equality_is_transitive() -> None:
    """The size of a set does not depend on the order of its items."""

    def make() -> type[Marker]:
        class Secret(Marker):
            size: int = 0

        return Secret

    one, two = make(), make()
    values = [
        value
        for cls in (one, two)
        for value in (cls, cls(), cls(size=1), cls.a, cls.a(size=1))
    ]
    values += [Marker("Secret"), Marker("Secret.a"), Marker]

    for a, b, c in product(values, repeat=3):
        assert (a == b) is (b == a)
        assert a != b or hash(a) == hash(b)
        assert not (a == b and b == c) or a == c
    backwards = list(reversed(values))
    assert len(set(values)) == len(set(backwards)) == 11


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


def test_class_equality_covers_the_fields() -> None:
    """A class equals the marker that it makes without arguments."""

    class Rated(Marker):
        def __init__(
            self, marker_name: str | None = None, rate: int = 0
        ) -> None:
            super().__init__(marker_name)
            self.rate = rate

    class Strict(Marker):
        def __init__(self, marker_name: str | None, rate: int) -> None:
            super().__init__(marker_name)

    assert Rated == Rated()
    assert Rated != Rated(rate=5)
    assert Rated != Rated("Rated")
    # ``Strict()`` cannot be made, so nothing is equal to the class.
    assert Strict != Strict(None, 1)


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
    assert not Secret.exists(Annotated[int, Marker("Secret")], Holder)
    assert not Marker("Secret").exists(Annotated[int, Secret], Holder)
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
    """``Sized(...)`` configures the marker that the class is."""
    configured = Sized(max_len=5)

    assert configured.max_len == 5
    assert Sized.max_len == 0
    assert repr(configured) == "Sized(max_len=5)"
    assert configured(max_len=6) == Sized(max_len=6)
    assert configured.exists(Annotated[int, Sized], Holder)


def test_class_without_fields_equals_the_class() -> None:
    """Both forms of one marker are equal and hash alike."""
    assert Sized == Sized()
    assert Sized() == Sized
    assert {Sized: 1}[Sized()] == 1
    assert Sized != Sized(max_len=5)


def test_named_marker_takes_fields_at_once() -> None:
    """A name and fields together match a call of the marker."""
    assert Sized("title", max_len=5) == Sized.title(max_len=5)


@pytest.mark.parametrize("keyword", ["maxlen", "helper", "exists", "_paths"])
def test_constructor_rejects_what_is_not_a_field(keyword: str) -> None:
    """The constructor is as strict as the call."""
    with pytest.raises(TypeError, match="unexpected keyword"):
        Sized(**{keyword: 1})


def test_marker_itself_needs_a_name() -> None:
    """``Marker`` is the base of markers and not one itself."""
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


class Bare(Marker):
    """A marker class with a field that has no default."""

    size: int
    unit: str = ""
    _hidden: int


def test_field_without_a_default_can_be_set() -> None:
    """The annotation alone declares the field."""
    assert Bare.a(size=1).size == 1
    assert Bare("a", size=1) == Bare.a(size=1)
    assert Bare(size=1)(unit="m").size == 1
    with pytest.raises(TypeError, match="unexpected keyword"):
        Bare.a(_hidden=1)


@pytest.mark.parametrize(
    "access",
    [lambda: Bare.size, lambda: Bare.a.size, lambda: Bare.a(unit="m").b.size],
)
def test_field_without_a_value_is_not_a_path(
    access: Callable[[], object],
) -> None:
    """Reading it used to make a child marker silently."""
    with pytest.raises(UnknownMarkerError, match="without a value"):
        access()


def test_field_without_a_default_in_subclasses() -> None:
    """A subclass inherits the field or gives it a value."""

    class Kept(Bare):
        pass

    class Given(Bare):
        size = 5

    assert Kept.a(size=2).size == 2
    with pytest.raises(UnknownMarkerError):
        _ = Kept.a.size
    assert Given.a.size == 5
    with pytest.raises(ValueError, match="already in use"):

        class Broken(Bare, paths=("size",)):
            pass


def test_slot_without_a_value_is_not_a_path() -> None:
    """A slot is an attribute of the class, but holds nothing yet."""

    class Slotted(Marker):
        __slots__ = ("unit",)
        unit: str

    assert Slotted.a(unit="m").unit == "m"
    with pytest.raises(UnknownMarkerError):
        _ = Slotted.a.unit


@pytest.mark.parametrize(
    "marker",
    [Sized.title, Sized.title(max_len=1), Sized(max_len=1), Tagged("a", 1)],
    ids=repr,
)
def test_marker_cannot_be_changed(marker: Marker) -> None:
    """A key of a dictionary stays the same key."""
    found = {marker: "value"}

    for name in ("max_len", "default", "new", "_marker_name"):
        with pytest.raises(AttributeError, match="immutable"):
            setattr(marker, name, 9)
        with pytest.raises(AttributeError, match="immutable"):
            delattr(marker, name)

    assert found[marker()] == "value"


def test_marker_class_cannot_be_changed() -> None:
    """Defaults are shared by all markers of the class."""
    for cls in (Marker, Sized):
        with pytest.raises(AttributeError, match="immutable"):
            cls.max_len = 3  # type: ignore[attr-defined]
        with pytest.raises(AttributeError, match="immutable"):
            del cls._paths
    assert Sized.title.max_len == 0
    # Python and its decorators store such names.
    Sized.__final__ = True  # type: ignore[attr-defined]
    del Sized.__final__  # type: ignore[attr-defined]


def test_class_hooks_may_set_attributes() -> None:
    """A class is complete only after ``__init_subclass__``."""

    class Registered(Marker):
        label: ClassVar[str] = ""

        def __init_subclass__(cls, **options: Any) -> None:
            super().__init_subclass__(**options)
            cls.label = cls.__name__.lower()

    class Item(Registered, paths=("a",)):
        pass

    assert Item.label == "item"
    assert Item.a.label == "item"


def test_call_runs_the_setter_of_a_property() -> None:
    """The copy may be changed while the call sets its fields."""

    class Doubled(Marker):
        @property
        def size(self) -> int:
            return self._size

        @size.setter
        def size(self, value: int) -> None:
            self._size = value * 2

    changed = Doubled.a(size=2)

    assert changed.size == 4
    with pytest.raises(AttributeError, match="immutable"):
        changed.size = 3


def _pickled(marker: Marker) -> Marker:
    """Return what a pickle of the marker gives."""
    made: Marker = pickle.loads(pickle.dumps(marker))
    return made


@pytest.mark.parametrize("clone", [copy.copy, copy.deepcopy, _pickled])
@pytest.mark.parametrize(
    "marker", [Sized.title(max_len=2), Tagged("a", 1), Bare.a], ids=repr
)
def test_copies_are_equal_and_immutable(
    marker: Marker, clone: Callable[[Marker], Marker]
) -> None:
    """Restoring a marker goes around the protection."""
    made = clone(marker)

    assert made == marker
    assert type(made) is type(marker)
    with pytest.raises(AttributeError, match="immutable"):
        made.size = 1  # type: ignore[attr-defined]


class SlottedTag(Marker):
    """A marker class with a slot, at a place where pickle finds it."""

    __slots__ = ("unit",)
    unit: str


def test_copies_keep_slots() -> None:
    """Slots come in another part of the state."""
    marker = SlottedTag.a(unit="m")

    assert copy.deepcopy(marker) == marker
    assert pickle.loads(pickle.dumps(marker)).unit == "m"


def test_repr_shows_the_fields() -> None:
    """Markers that are not equal do not look the same."""
    assert repr(Sized.a(max_len=3)) == "Sized('a', max_len=3)"
    assert repr(Sized(max_len=3)) == "Sized(max_len=3)"
    assert repr(Tagged("a", 1)) == "Tagged('a', default=1)"
    assert repr(Sized.a) == "Sized('a')"


@pytest.mark.parametrize("options", [{}, {"frozen": True}, {"slots": True}])
def test_marker_class_cannot_be_a_dataclass(options: dict[str, bool]) -> None:
    """Its constructor would leave out the name, so this fails at once."""

    class Sized(Marker):
        size: int = 0

    with pytest.raises(TypeError, match="Sized cannot be a dataclass"):
        dataclass(**options)(Sized)
    assert Sized.a(size=1).size == 1


class Measured(Marker):
    """A marker with a property that is computed once."""

    size: int = 1

    @cached_property
    def double(self) -> int:
        """Return a value that depends on a field."""
        return self.size * 2


class SlottedMeasured(Measured):
    """The value is next to a slot."""

    __slots__ = ("extra",)


@pytest.mark.parametrize("cls", [Measured, SlottedMeasured])
def test_cached_property_is_no_field(cls: type[Measured]) -> None:
    """Reading it changes neither equality nor the text of the marker."""
    read, other = cls.a(size=2), cls.a(size=2)
    before = repr(read)

    assert read.double == 4
    assert read == other
    assert hash(read) == hash(other)
    assert repr(read) == before
    assert vars(read)["double"] == 4


def test_cached_property_is_not_copied() -> None:
    """A configured copy computes its own value."""
    marker = Measured.a(size=2)

    assert marker.double == 4
    assert marker(size=5).double == 10
    assert Measured() == Measured
    with pytest.raises(TypeError, match="unexpected keyword 'double'"):
        marker(double=1)


def test_empty_slot_is_a_field_without_a_value() -> None:
    """It is not a path, which made the marker contain itself."""

    class Slotted(Marker):
        __slots__ = ("extra",)

    marker = Slotted.a

    assert repr(marker) == "Slotted('a')"
    assert marker == Slotted("a")
    assert marker(extra=1).extra == 1
    with pytest.raises(UnknownMarkerError, match="without a value"):
        _ = marker.extra


@pytest.mark.parametrize("name", [5, b"a", ["a"]])
def test_name_that_is_no_string_is_rejected(name: Any) -> None:
    """A value without its keyword would make a marker nobody finds."""
    with pytest.raises(TypeError, match="a marker name is a string"):
        Secret(name)
    with pytest.raises(TypeError, match="a marker is a string"):
        Secret.exists(f"Annotated[int, Secret({name!r})]", Holder)


class WithSlot:
    """A base class that knows nothing about markers."""

    __slots__ = ("extra",)
    extra: int


class Mixed(Marker, WithSlot):
    """A marker class that gets a slot from another base."""


class Filled(SlottedTag):
    """A class that gives the slot of its base a value."""

    unit = "m"


class Again(SlottedTag):
    """A class that has the slot of its base once more."""

    __slots__ = ("unit",)


@pytest.mark.parametrize("clone", [copy.copy, copy.deepcopy, _pickled])
@pytest.mark.parametrize(
    ("marker", "text"),
    [
        (Mixed.a, "Mixed('a')"),
        (Mixed.a(extra=1), "Mixed('a', extra=1)"),
        (Filled.a, "Filled('a')"),
        (Filled(unit="g"), "Filled(unit='g')"),
        (Again.a(unit="m"), "Again('a', unit='m')"),
    ],
    ids=str,
)
def test_slot_of_a_base_is_a_field(
    marker: Marker, text: str, clone: Callable[[Marker], Marker]
) -> None:
    """It is set or not, like one of the class itself."""
    made = clone(marker)

    assert made == marker
    assert hash(made) == hash(marker)
    assert repr(made) == repr(marker) == text


def test_slot_of_a_base_may_have_no_value() -> None:
    """An empty one is not a path, and a value of the class is no field."""
    with pytest.raises(UnknownMarkerError, match="without a value"):
        _ = Mixed.a.extra
    assert Mixed.a(extra=2).extra == 2
    assert Mixed == Mixed()
    assert Filled == Filled()
    assert Filled.a.unit == "m"


def test_members_of_a_builtin_base_are_no_fields() -> None:
    """They look like slots, but no marker sets them."""

    class Failure(Marker, Exception):
        pass

    assert repr(Failure("a")) == "Failure('a')"
    assert Failure == Failure()


def test_slots_of_an_older_pickle_are_restored() -> None:
    """Version 0.2.0 wrote them in a part of their own."""
    made = object.__new__(SlottedTag)
    made.__setstate__(({"_marker_name": "a"}, {"unit": "m"}))

    assert made == SlottedTag.a(unit="m")


class Column(Marker):
    """A marker class with a value of its own at every use."""

    name: object = ""
    kind: object = None


class SlottedColumn(Marker):
    """The same with a slot."""

    __slots__ = ("name",)
    name: object


class Titled(Marker):
    """A class whose constructor has to be given a value."""

    def __init__(self, title: object) -> None:
        """Name the marker like the class."""
        super().__init__()
        self.title = title


class Labelled(Marker):
    """The same with a value that has to be named."""

    def __init__(self, *, label: object) -> None:
        """Name the marker like the class."""
        super().__init__()
        self.label = label


@pytest.mark.parametrize(
    "make",
    [
        lambda i: Column(name=f"c{i}"),
        lambda i: Column.a(name=i),
        lambda i: Column.a(name=(1, (i,))),
        lambda i: Column.a(name=Marker(f"m{i}")),
        lambda i: Column.a(name=i, kind=i),
        lambda i: SlottedColumn.a(name=i),
        lambda i: Tagged("a", i),
        lambda i: Titled(i),
        lambda i: Labelled(label=i),
    ],
)
def test_fields_are_a_part_of_the_hash(make: Callable[[int], Marker]) -> None:
    """Without them, hundreds of markers would share one hash."""
    assert len({hash(make(i)) for i in range(500)}) > 490


class Compared:
    """A value that counts how often it is compared."""

    count = 0

    def __init__(self, value: int) -> None:
        """Keep the value."""
        self.value = value

    def __eq__(self, other: object) -> bool:
        """Count the call."""
        Compared.count += 1
        return isinstance(other, Compared) and self.value == other.value

    def __hash__(self) -> int:
        """Hash the value."""
        return hash(self.value)


def test_typing_does_not_compare_all_markers() -> None:
    """Its cache finds an annotation by the hash of the marker."""
    made: list[Any] = [
        Annotated[int, Column(name=Compared(i))] for i in range(300)
    ]

    assert Compared.count < 30
    assert len(set(made)) == 300


def test_order_of_fields_does_not_change_the_hash() -> None:
    """It does not change equality either."""
    one = Column.a(name=1)(kind=2)
    other = Column.a(kind=2)(name=1)

    assert one == other
    assert hash(one) == hash(other)
    assert hash(one) != hash(Column.a(name=2, kind=1))


@pytest.mark.parametrize(
    ("one", "other"),
    [
        (1, True),
        (1, Decimal(1)),
        ({1}, frozenset({1})),
        ({1: 0}.keys(), frozenset({1})),
        (bytearray(b"a"), b"a"),
        (bytearray(b"a"), memoryview(b"a")),
        ({"a": 1}, getattr(builtins, "frozendict", dict)(a=1)),
        (({1}, 2), (frozenset({1}), 2)),
        (Sized, Sized()),
        (Sized.a(max_len={1}), Sized.a(max_len=frozenset({1}))),
    ],
    ids=repr,
)
def test_equal_fields_give_equal_hashes(one: object, other: object) -> None:
    """Also if only one of the two values can be hashed."""
    assert one == other
    assert Column.a(name=one) == Column.a(name=other)
    assert hash(Column.a(name=one)) == hash(Column.a(name=other))


def test_nested_markers_are_hashed_at_once() -> None:
    """Each level holds the one before it twice."""
    marker = Column.a
    for _ in range(2000):
        marker = marker(name=marker, kind=marker)

    assert hash(marker) == hash(marker())


def test_hash_runs_no_constructor() -> None:
    """A class hashes like the marker it makes, without making it."""
    made: list[str] = []

    class Loud(Marker):
        def __init__(
            self, marker_name: str | None = None, size: int = 0
        ) -> None:
            super().__init__(marker_name)
            self.size = size
            made.append(repr(self))

    default, sized = Loud(), Loud(size=1)
    made.clear()

    assert hash(Loud) == hash(default) == hash(sized)
    assert made == []
    assert {Loud: 1}[default] == 1
    assert sized not in {Loud: 1}


def test_constructor_may_be_any_callable() -> None:
    """Whether it needs an argument is not known, so the class decides."""

    class Preset(Marker):
        def prepare(self, size: int, marker_name: str | None = None) -> None:
            super().__init__(marker_name)
            self.size = size

        __init__ = partialmethod(prepare, 1)  # type: ignore[assignment]

    assert Preset == Preset()
    assert hash(Preset) == hash(Preset())
    assert hash(Preset("a")) != hash(Preset("b"))


def test_marker_may_register_itself() -> None:
    """Inside its constructor it is the marker that it will be."""
    registry: set[Marker] = set()
    texts: list[str] = []

    class Registered(Marker):
        def __init__(self, marker_name: str, size: int) -> None:
            super().__init__(marker_name)
            self.size = size
            registry.add(self)
            texts.append(repr(self))

    markers = [Registered("a", 1), Registered("a", 1), Registered("a", 2)]

    assert all(marker in registry for marker in markers)
    assert len(registry) == 2
    assert texts == list(map(repr, markers))


def test_hook_of_another_base_sees_each_field() -> None:
    """Setting fields at once must not go past it."""
    seen: list[str] = []

    class Tracking:
        def __setattr__(self, name: str, value: object) -> None:
            seen.append(name)
            super().__setattr__(name, value)

    class Tracked(Marker, Tracking):
        size: int = 0

    class Child(Tracked):
        unit: str = ""

    assert Child.a(size=1, unit="m").size == 1
    assert Child(unit="g").unit == "g"
    assert seen == ["size", "unit", "unit"]


def test_field_may_become_a_property() -> None:
    """A subclass decides what setting the field does."""

    class Base(Marker):
        size: int = 0

    class Doubled(Base):
        @property
        def size(self) -> int:  # type: ignore[override]
            return self._size

        @size.setter
        def size(self, value: int) -> None:
            self._size = value * 2

    class Plain(Doubled):
        size = 1  # type: ignore[assignment]

    class Method(Base):
        def size(self) -> int:  # type: ignore[override]
            return 1

    assert Doubled.a(size=2).size == 4
    assert Plain.a(size=2).size == 2
    with pytest.raises(TypeError, match="unexpected keyword 'size'"):
        Method.a(size=2)


def test_value_of_a_base_may_change() -> None:
    """Classes that are no markers are not sealed."""

    class Mixin:
        size = 0

    class Mixed(Marker, Mixin):
        pass

    assert Mixed.a(size=1).size == 1
    del Mixin.size
    with pytest.raises(TypeError, match="unexpected keyword 'size'"):
        Mixed.a(size=1)
    Mixin.unit = "m"  # type: ignore[attr-defined]
    assert Mixed.a(unit="g").unit == "g"


def test_deepcopy_copies_the_values() -> None:
    """A marker does not change, but a list in a field may."""
    values = [1]
    marker = Column.a(name=values, kind="x")
    made, again = copy.deepcopy([marker, marker])

    assert made == marker
    assert made is again
    assert made.name is not values
    values.append(2)
    assert made.name == [1]


def test_constructor_of_another_base_is_run() -> None:
    """It may come before ``Marker`` in the order of the bases."""

    class Leveled:
        def __init__(self, marker_name: str | None = None) -> None:
            super().__init__(marker_name)  # type: ignore[call-arg]
            self.level = 5

    class Mixed(Leveled, Marker):
        pass

    class Child(Mixed):
        pass

    assert Mixed.a.level == Child.a.b.level == Child("c").level == 5
    with pytest.raises(AttributeError, match="immutable"):
        Child.a.level = 6
