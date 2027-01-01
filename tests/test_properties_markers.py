"""Properties of markers, on generated markers."""

import copy
import keyword
import pickle
from decimal import Decimal
from itertools import product
from types import MappingProxyType
from typing import Annotated, Any

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from annotation_strategies import (
    Bare,
    Field,
    Model,
    Rated,
    evaluate,
)
from magic_marker import Marker, UnknownMarkerError, has_metadata


class Sub(Field):
    """A subclass with the same fields."""


class Slotted(Marker):
    """A marker class that keeps a field in a slot."""

    __slots__ = ("size",)
    size: object


class Pocket:
    """A base with a slot that is no marker class."""

    __slots__ = ("size",)


class Mixed(Marker, Pocket):
    """A marker class with the slot of another base."""


def _twin() -> type[Marker]:
    """Make another class with the name of ``Sub``."""
    return type(Marker)("Sub", (Field,), {"__module__": __name__})


FIELDS: dict[type[Marker], tuple[str, ...]] = {
    Field: ("size", "tag"),
    Sub: ("size", "tag"),
    Bare: ("size",),
    Rated: ("rate",),
    Slotted: ("size",),
    Mixed: ("size",),
}
# ``Rated`` may be equal to its class, which cannot tell the fields.
HASHED = {cls: names for cls, names in FIELDS.items() if cls is not Rated}
TWINS = {_twin(): ("size", "tag"), _twin(): ("size", "tag")}
# Few of them, so that equal markers are common.
PATHS = st.sampled_from([None, "a", "b", "a.b"])
VALUES = st.sampled_from([0, 1, True, "x", (1,), None, Field.a])

type Fields = dict[str, object]


@st.composite
def markers(
    draw: st.DrawFn, classes: dict[type[Marker], tuple[str, ...]] = FIELDS
) -> Marker:
    """Make a marker with a class, a path and some fields."""
    cls = draw(st.sampled_from(list(classes)))
    return cls(draw(PATHS), **draw(fields_of(cls, classes)))


def fields_of(
    cls: type[Marker], classes: dict[type[Marker], tuple[str, ...]] = FIELDS
) -> st.SearchStrategy[Fields]:
    """Choose values for some fields of a class."""
    optional = dict.fromkeys(classes[cls], VALUES)
    return st.fixed_dictionaries({}, optional=optional)


ALL = FIELDS | TWINS
ANY: st.SearchStrategy[Any] = st.one_of(
    markers(ALL), markers(ALL), st.sampled_from([*ALL, Marker])
)


@st.composite
def relatives(draw: st.DrawFn) -> list[Any]:
    """Choose markers of one or two classes, and the classes themselves."""
    some = draw(st.lists(st.sampled_from([*ALL]), min_size=1, max_size=2))
    classes = {cls: ALL[cls] for cls in some}
    item = st.one_of(markers(classes), st.sampled_from(some))
    return draw(st.lists(item, min_size=2, max_size=5))


def _meaning(value: Any) -> tuple[object, ...]:
    """Say what makes a marker: the class, and its path with the fields."""
    marker = value() if isinstance(value, type) else value
    fields = dict(vars(marker))
    if isinstance(marker, (Slotted, Mixed)):
        fields["size"] = getattr(marker, "size", "no value")
    return id(type(marker)), fields


@given(relatives())
def test_equality_compares_what_was_given(items: list[Any]) -> None:
    """A class is the marker that it makes without arguments."""
    for a, b in product(items, repeat=2):
        assert (a == b) is (_meaning(a) == _meaning(b))


@given(relatives())
def test_equality_is_an_equivalence(items: list[Any]) -> None:
    """Sets and dictionaries rely on it, in any order."""
    for a, b, c in product(items, repeat=3):
        assert a == a
        assert (a == b) is (b == a)
        assert (a != b) is not (a == b)
        assert a != b or hash(a) == hash(b)
        assert not (a == b and b == c) or a == c
    backwards = list(reversed(items))
    assert len(set(items)) == len(set(backwards))


@given(markers(HASHED), markers(HASHED))
def test_different_markers_hash_apart(one: Marker, other: Marker) -> None:
    """Otherwise the cache of ``typing`` compares them one by one."""
    assume(one != other)
    assert hash(one) != hash(other)


# Equal values of different types. Some of them cannot be hashed.
TWO_FORMS: list[tuple[Any, Any]] = [
    (0, False),
    (1, Decimal(1)),
    ("a", "a"),
    (b"a", bytearray(b"a")),
    (memoryview(b"a"), b"a"),
    ({1}, frozenset({1})),
    (frozenset({1}), {1: 0}.keys()),
    ({}, MappingProxyType({})),
    ([1], [True]),
    (Field, Field()),
    (Rated, Rated(rate=0)),
]


def _inside(pairs: list[tuple[Any, Any]]) -> tuple[Any, Any]:
    """Put equal values into equal tuples."""
    return tuple(a for a, _ in pairs), tuple(b for _, b in pairs)


@given(
    st.recursive(
        st.sampled_from(TWO_FORMS),
        lambda pairs: st.one_of(
            st.lists(pairs, max_size=3).map(_inside),
            pairs.map(lambda p: (Field.a(size=p[0]), Field.a(size=p[1]))),
        ),
        max_leaves=5,
    ),
    st.sampled_from([Field, Field.b, Slotted.a, Rated("a")]),
)
def test_equal_values_hash_alike(pair: tuple[Any, Any], marker: Any) -> None:
    """However they are nested, and whether or not they can be hashed."""
    name = "rate" if isinstance(marker, Rated) else "size"
    make = marker if isinstance(marker, type) else marker.__call__
    one, other = (make(**{name: value}) for value in pair)

    assert one == other
    assert hash(one) == hash(other)


@given(markers())
def test_copies_are_equal(marker: Marker) -> None:
    """However a marker is copied, its class and its fields stay."""
    for made in (
        copy.copy(marker),
        copy.deepcopy(marker),
        pickle.loads(pickle.dumps(marker)),
        evaluate(repr(marker), Sub=Sub, Slotted=Slotted, Mixed=Mixed),
        marker(),
    ):
        assert made == marker
        assert type(made) is type(marker)
        assert hash(made) == hash(marker)
        assert repr(made) == repr(marker)


@given(markers(), st.data())
def test_call_replaces_fields_of_a_copy(
    marker: Any, data: st.DataObject
) -> None:
    """The last value of a field counts, and the marker itself stays."""
    before = repr(marker)
    first = data.draw(fields_of(type(marker)))
    last = data.draw(fields_of(type(marker)))

    made = marker(**first)(**last)
    assert made == marker(**first | last)
    assert made == marker(**dict(reversed((first | last).items())))
    for name, value in (first | last).items():
        assert getattr(made, name) == value
    assert repr(marker) == before


def _is_free(name: str) -> bool:
    taken = {"size", "tag", "rate", "shared", *dir(type(Marker)), *dir(Marker)}
    return not (
        name.startswith("_") or name in taken or keyword.iskeyword(name)
    )


SEGMENT = st.from_regex(r"[^\W\d]\w{0,5}", fullmatch=True).filter(
    lambda name: name.isidentifier() and _is_free(name)
)


@given(
    st.sampled_from([Field, Sub, Bare, Rated, Slotted]),
    st.lists(SEGMENT, min_size=1, max_size=4),
)
def test_attributes_spell_the_path(
    cls: type[Marker], parts: list[str]
) -> None:
    """Attribute access and the constructor make the same marker."""
    marker: Any = cls
    for part in parts:
        marker = getattr(marker, part)
    path = ".".join(parts)

    assert marker == cls(path)
    assert marker._marker_name == path
    names = {"Sub": Sub, "Slotted": Slotted}
    # Python normalizes the names in a source, and the library reads those.
    written = evaluate(f"{cls.__name__}.{path}", **names)
    owner = type("Owner", (), names | {"__module__": Model.__module__})
    source = f"Annotated[int, {cls.__name__}.{path}]"
    assert has_metadata(source, written, owner)


SHORT = st.lists(st.sampled_from("abc"), min_size=1, max_size=3)


@given(st.lists(SHORT, max_size=4), st.lists(SHORT, max_size=2))
def test_closed_class_has_the_declared_paths(
    declared: list[list[str]], inherited: list[list[str]]
) -> None:
    """With their beginnings, those of the parent, and no others."""
    base = type(Marker)(
        "Base", (Marker,), {}, paths=[".".join(p) for p in inherited]
    )
    cls = type(Marker)(
        "Child", (base,), {}, paths=[".".join(p) for p in declared]
    )
    allowed = {
        ".".join(path[:end])
        for path in declared + inherited
        for end in range(1, len(path) + 1)
    }
    owner = type("Owner", (), {"tag": cls, "__module__": Model.__module__})

    for size in (1, 2, 3):
        for parts in product("abc", repeat=size):
            path = ".".join(parts)
            source = f"Annotated[int, tag.{path}]"
            if path in allowed:
                assert has_metadata(source, cls(path), owner)
                continue
            with pytest.raises(UnknownMarkerError):
                cls(path)
            with pytest.raises(UnknownMarkerError):
                has_metadata(source, cls, owner)


@given(
    markers(),
    st.sampled_from(["size", "tag", "rate", "new", "_marker_name", "_frozen"]),
    VALUES,
)
def test_marker_does_not_change(
    marker: Marker, name: str, value: object
) -> None:
    """Neither a field nor the name, on the marker and on its class."""
    before = repr(marker), hash(marker), vars(type(marker)).copy()

    for item in (marker, type(marker)):
        with pytest.raises(AttributeError, match="immutable"):
            setattr(item, name, value)
        with pytest.raises(AttributeError, match="immutable"):
            delattr(item, name)
    assert (repr(marker), hash(marker), vars(type(marker))) == before


@given(ANY, ANY, st.booleans())
def test_search_compares_class_and_path(
    item: Any, target: Any, nested: bool
) -> None:
    """Fields do not matter, and the name of a class does not either."""

    def identity(value: Any) -> tuple[int, str | None]:
        if isinstance(value, type):
            return id(value), None
        return id(type(value)), value._marker_name

    annotation: Any = Annotated[int, item]
    if nested:
        annotation = dict[str, annotation]
    expected = identity(item) == identity(target)
    assert has_metadata(annotation, target, Model) is expected
