"""Strategies that write annotations, and the names these annotations use.

A strategy returns source text. What the text means is never worked out here:
``evaluate`` asks Python, and the tests compare the answer with the library.
"""

import typing
from collections.abc import Callable
from dataclasses import InitVar
from typing import (
    Annotated,
    Any,
    ClassVar,
    Generic,
    Literal,
    NamedTuple,
    ParamSpec,
    TypeVar,
    TypeVarTuple,
    Union,
)

from hypothesis import assume
from hypothesis import strategies as st

from magic_marker import Marker

# The sources use these, which no linter can see.
__all__ = [
    "Callable",
    "ClassVar",
    "InitVar",
    "Literal",
    "Union",
    "typing",
]

# What a string must never run.
CALLS: list[str] = []


def boom(*args: object, **kwargs: object) -> Any:
    """Record a call that only evaluating a string makes."""
    CALLS.append("boom")
    return Field.boom


class Trap:
    """A descriptor that records each access."""

    def __get__(self, instance: object, owner: type) -> Any:
        """Record the access."""
        CALLS.append("trap")
        return Field.trap


class Field(Marker):
    """An open marker class with fields."""

    size: object = 0
    tag: object = None
    shared = Marker("shared")


class Bare(Marker):
    """A marker class with a field that has no default."""

    size: object


class Closed(Marker, paths=("a.b", "c")):
    """A marker class with declared paths."""

    size: object = 0


class Rated(Marker):
    """A marker class with its own constructor."""

    def __init__(self, label: str | None = None, rate: object = 0) -> None:
        """Rename the first parameter."""
        super().__init__(label)
        self.rate = rate


class Counted(Marker):
    """A marker class that records the markers made."""

    def __init__(self, marker_name: str | None = None) -> None:
        """Record the call."""
        CALLS.append("made")
        super().__init__(marker_name)


class Model:
    """The owner of the annotations."""

    trap = Trap()


inst = Field.a
conf = Field(size=3)
NAME = "a"
SIZE = 7
METAS = (Field.a, Field.b)
ITEMS = [Field.c, 5]
# ``typing`` shares equal annotations, and ``(1,)`` equals ``(True,)``. An
# item without a hash turns this off.
UNSHARED: list[object] = []

n = Field.n
k = Field.k
T = TypeVar("T")
Ts = TypeVarTuple("Ts")
P = ParamSpec("P")
D = TypeVar("D", default=Annotated[int, k])

type Plain = Annotated[int, inst]
type Tag[X] = Annotated[X, inst]
type Drop[X] = int
type Nested[X] = Tag[X] | None
type Twice[X] = Tag[X] | Tag[list[X]]
type Two[X, Y] = dict[Y, Annotated[X, k]]
type Recursive[X] = X | list[Recursive[X]]
type Second[X, Y] = Y
type Either[X, Y = Annotated[int, k]] = X | Y

Old = Annotated[T, inst]
OldList = list[Annotated[T, inst]]
OldPair = dict[Annotated[str, k], T]
OldTwice = tuple[T, T]
OldText = tuple[T, "Annotated[int, n]", "T"]
OldPlain = tuple[T, Plain]
OldRow = tuple[T, *Ts]
OldCall = Callable[P, T]
OldPreset = dict[T, D]


class Box(Generic[T]):
    """A generic class."""


ALIASES = (Plain, Tag, Drop, Nested, Twice, Two, Recursive, Second, Either)


def evaluate(source: str, **names: object) -> Any:
    """Return what Python makes of a source that a strategy wrote."""
    return eval(source, globals() | names)


def evaluate_type(source: str) -> Any:
    """Evaluate a type, skipping the few that ``typing`` rejects."""
    try:
        return evaluate(source)
    except TypeError:
        assume(False)


def annotated(metadata: str) -> str:
    """Write an annotation whose live form is not shared."""
    return f"Annotated[int, {metadata}, UNSHARED]"


def same(one: object, other: object) -> bool:
    """Compare metadata together with the types of all its parts."""
    if one is other:
        return True
    if type(one) is not type(other):
        return False
    if isinstance(one, Marker):
        return same(one.__getstate__(), other.__getstate__())
    if isinstance(one, (list, tuple)):
        return len(one) == len(other) and all(map(same, one, other))
    if isinstance(one, dict):
        return same(list(one.items()), list(other.items()))
    if isinstance(one, (set, frozenset)):
        return same(sorted(one, key=repr), sorted(other, key=repr))
    # The ``repr`` tells ``0.0`` from ``-0.0``.
    return one == other and repr(one) == repr(other)


# --- Metadata -------------------------------------------------------------

CONSTANTS = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-3, 3),
    st.integers(),
    st.floats(allow_nan=False, allow_infinity=False),
    st.complex_numbers(allow_nan=False, allow_infinity=False),
    st.text(max_size=4),
    st.binary(max_size=4),
)
_NAMES = st.sampled_from(["NAME", "SIZE", "METAS", "ITEMS", "len", "Model"])


class Written(NamedTuple):
    """The source of a marker, and what is known about the marker."""

    source: str
    cls: type[Marker]
    path: str | None = None
    is_class: bool = False
    # Fields with a value that an attribute of the source reads.
    readable: frozenset[str] = frozenset()


_FIELDS: dict[type[Marker], list[str]] = {
    Field: ["size", "tag"],
    Bare: ["size"],
    Closed: ["size"],
    Rated: ["rate"],
    Marker: [],
}
# What the class itself gives a value.
_DEFAULTS = {
    Field: frozenset(("size", "tag")),
    Closed: frozenset(("size",)),
}
_STARTS = [
    *(
        Written(cls.__name__, cls, None, True)
        for cls in _FIELDS
        if cls.__base__ is Marker
    ),
    Written("inst", Field, "a"),
    Written("conf", Field),
    Written("Marker.q", Marker, "q"),
    Written("Marker('m')", Marker, "m"),
]
_START = st.sampled_from(
    [s._replace(readable=_DEFAULTS.get(s.cls, frozenset())) for s in _STARTS]
)


def _children(marker: Written) -> list[str]:
    """Return some names that the class allows after the path."""
    if marker.cls is not Closed:
        return ["a", "b", "name"]
    return {None: ["a", "c"], "a": ["b"]}.get(marker.path, [])


@st.composite
def _keywords(
    draw: st.DrawFn, marker: Written, values: st.SearchStrategy[str]
) -> tuple[list[str], frozenset[str]]:
    """Write the fields of a call, and tell which can be read back."""
    names = _FIELDS[marker.cls]
    chosen = (
        draw(st.lists(st.sampled_from(names), unique=True)) if names else []
    )
    written, readable = [], set(marker.readable)
    for name in chosen:
        value = draw(values)
        written.append(f"{name}={value}")
        # A display would be a new object each time it is read, and another
        # constructor may do anything with its arguments.
        if value[0] in "[({" or marker.cls is Rated:
            readable.discard(name)
        else:
            readable.add(name)
    return written, frozenset(readable)


@st.composite
def _step(
    draw: st.DrawFn, marker: Written, values: st.SearchStrategy[str]
) -> Written:
    """Add an attribute or a call that the marker accepts."""
    source, cls, path, is_class, _ = marker
    names = _children(marker)
    kinds = (
        ["call"] + ["child"] * 2 * bool(names) + ["shared"] * (cls is Field)
    )
    kind = draw(st.sampled_from(kinds))
    if kind == "shared":
        return Written(f"{source}.shared", Marker, "shared")
    if kind == "child":
        name = draw(st.sampled_from(names))
        path = name if path is None else f"{path}.{name}"
        defaults = _DEFAULTS.get(cls, frozenset())
        return Written(f"{source}.{name}", cls, path, False, defaults)
    arguments, readable = draw(_keywords(marker, values))
    if is_class and draw(st.booleans()):
        path = "a"
        parameter = "label" if cls is Rated else "marker_name"
        name = draw(st.sampled_from(["'a'", "NAME", f"{parameter}='a'"]))
        # A keyword goes last, because no positional one may follow it.
        arguments = [*arguments, name] if "=" in name else [name, *arguments]
    call = f"{source}({', '.join(arguments)})"
    return Written(call, cls, path, False, readable)


@st.composite
def written_markers(
    draw: st.DrawFn, values: st.SearchStrategy[str]
) -> Written:
    """Write a marker as a chain of attributes and calls."""
    marker = draw(_START)
    for _ in range(draw(st.integers(0, 4))):
        marker = draw(_step(marker, values))
    return marker


@st.composite
def _field_reads(draw: st.DrawFn, values: st.SearchStrategy[str]) -> str:
    """Write a marker, sometimes with an attribute that reads a field."""
    marker = draw(written_markers(values))
    if marker.readable and draw(st.integers(0, 3)) == 0:
        name = draw(st.sampled_from(sorted(marker.readable)))
        return f"{marker.source}.{name}"
    return marker.source


def _join(items: list[str]) -> str:
    return ", ".join(items)


def _displays(items: st.SearchStrategy[str]) -> st.SearchStrategy[str]:
    """Write markers and displays that contain ``items``."""
    hashable = CONSTANTS.map(repr)
    starred = st.one_of(items, st.sampled_from(["*METAS", "*ITEMS"]))
    several = st.lists(starred, max_size=3)
    return st.one_of(
        _field_reads(items),
        _field_reads(items),
        several.map(lambda found: f"[{_join(found)}]"),
        several.map(lambda found: f"({''.join(f'{i}, ' for i in found)})"),
        st.lists(hashable, min_size=1, max_size=3).map(
            lambda found: f"{{{_join(found)}}}"
        ),
        st.lists(st.tuples(hashable, items), max_size=2).map(
            lambda found: f"{{{_join([f'{k}: {v}' for k, v in found])}}}"
        ),
    )


_LEAVES = st.one_of(
    CONSTANTS.map(repr), _NAMES, _START.map(lambda s: s.source)
)
ITEM = st.recursive(_LEAVES, _displays, max_leaves=5)
MARKER = written_markers(ITEM)


def metadata_expressions() -> st.SearchStrategy[str]:
    """Write one or more items of metadata, all of which can be read."""
    unpacked = st.one_of(
        st.sampled_from(["*METAS", "*ITEMS"]),
        st.lists(ITEM, max_size=2).map(lambda found: f"*[{_join(found)}]"),
    )
    item = st.one_of(ITEM, ITEM, _field_reads(ITEM), unpacked)
    return st.lists(item, min_size=1, max_size=3).map(_join)


TARGETS = st.one_of(
    MARKER.map(lambda marker: evaluate(marker.source)),
    st.sampled_from([Field, Field.a, Field.b, Field.a.b, Bare, Closed.a]),
    CONSTANTS,
    st.sampled_from([len, Model, METAS, *ALIASES]),
)

# --- Mistakes -------------------------------------------------------------


@st.composite
def broken_expressions(
    draw: st.DrawFn,
) -> tuple[str, str]:
    """Write metadata with one mistake, and name the error."""
    marker = draw(MARKER)
    source, cls, _, is_class, readable = marker
    mistakes = []
    # Another constructor checks its arguments only when it runs.
    if not (is_class and cls is Rated):
        mistakes += [("(typo=1)", "TypeError"), ("(exists=1)", "TypeError")]
    if not is_class:
        mistakes += [("('b')", "TypeError"), ("(SIZE)", "TypeError")]
        mistakes += [("(marker_name='b')", "TypeError")]
    if cls is Closed:
        mistakes += [(".typo", "UnknownMarkerError")]
        if is_class:
            mistakes += [("('typo')", "UnknownMarkerError")]
    if cls is Bare and "size" not in readable and not source.endswith(")"):
        mistakes += [(".size", "UnknownMarkerError")]
    assume(mistakes)
    step, error = draw(st.sampled_from(mistakes))
    place = draw(
        st.sampled_from(["{}", "[1, {}]", "Field.a(size={})", "{}, *METAS"])
    )
    before = draw(st.sampled_from(["", "5, ", "inst, "]))
    return before + place.format(source + step), error


UNREADABLE = st.sampled_from(
    [
        "boom()",
        "boom().a",
        "undefined",
        "undefined.a",
        "1 + 1",
        "f'{boom()}'",
        "[boom()]",
        "(1, undefined)",
        "{'a': boom()}",
        "*undefined",
        "trap.a",
        "Model.trap",
        "Field(boom())",
        "Field(**undefined)",
        "Field.a(size=boom())",
        "Field.a(size=[undefined])",
        "Field.a(**undefined)",
        "Rated('a', 2).rate",
        "Rated(boom()).a(rate=1)",
        "Field.a.exists",
        "Field.mro",
    ]
)

# --- Types ----------------------------------------------------------------

_MARKS = st.sampled_from(
    ["n", "k", "n, k", "Field.z(size=1)", "'Field.hidden'"]
)
_LEAF_TYPES = st.sampled_from(
    [
        "int",
        "str",
        "None",
        "Plain",
        "typing.Any",
        "Literal['Annotated[int, Field.hidden]']",
    ]
)
_ONE = [
    "list[{}]",
    "type[{}]",
    "tuple[{}, ...]",
    "typing.List[{}]",
    "typing.Optional[{}]",
    "Callable[..., {}]",
    "Box[{}]",
    "Tag[{}]",
    "Nested[{}]",
    "Twice[{}]",
    "Recursive[{}]",
    "Drop[{}]",
    "Old[{}]",
    "OldList[{}]",
    "OldPair[{}]",
    "OldText[{}]",
    "OldPlain[{}]",
    "OldTwice[{}]",
    "OldRow[{}]",
    "OldPreset[{}]",
    "Either[{}]",
    "tuple[InitVar[{}]]",
]
_TWO = [
    "dict[{}, {}]",
    "tuple[{}, {}]",
    "Callable[[{}], {}]",
    "typing.Callable[[{}], {}]",
    "Two[{}, {}]",
    "Second[{}, {}]",
    "OldRow[int, {}, {}]",
    "OldCall[[{}], {}]",
    "OldPreset[{}, {}]",
    "tuple[OldText[{}], OldText[{}]]",
    "tuple[OldPlain[{}], Plain, {}]",
]
# Zero ends a branch. It is the last, as simple values are tried more often.
_KINDS = st.sampled_from([1, 2, 4, 5, 6, 7, 8, 9, 0])


@st.composite
def type_expressions(draw: st.DrawFn, depth: int = 4) -> str:
    """Write a type with metadata in any part of it."""
    counter = iter(range(1000))

    def build(depth: int) -> str:
        kind = draw(_KINDS) if depth else 0
        if kind == 0:
            return draw(_LEAF_TYPES)
        if kind <= 3:
            return f"Annotated[{build(depth - 1)}, {draw(_MARKS)}]"
        if kind == 4:
            # Quotes inside quotes double with each level.
            return repr(build(min(depth - 1, 2)))
        if kind == 5:
            # Python merges equal members, so each gets a mark of its own.
            one, two = (
                f"Annotated[{build(depth - 1)}, Field.u{next(counter)}]"
                for _ in range(2)
            )
            form = draw(
                st.sampled_from(["{} | {}", "{} | None | {}", "Union[{}, {}]"])
            )
            return form.format(one, two)
        if kind <= 7:
            return draw(st.sampled_from(_ONE)).format(build(depth - 1))
        form = draw(st.sampled_from(_TWO))
        return form.format(build(depth - 1), build(depth - 1))

    return build(depth)


def nested_types() -> st.SearchStrategy[str]:
    """Write types without what is read once: aliases and quotes."""
    return st.recursive(
        st.sampled_from(["int", "Annotated[int, n]", "Annotated[str, k]"]),
        lambda inner: st.one_of(
            st.builds("OldTwice[{}]".format, inner),
            st.builds("OldList[{}]".format, inner),
            st.builds("Annotated[{}, n]".format, inner),
            st.builds("dict[{}, {}]".format, inner, inner),
        ),
        max_leaves=8,
    )


def annotation_sources() -> st.SearchStrategy[str]:
    """Write any annotation: readable, or with parts that are not."""
    unknown = st.lists(st.one_of(UNREADABLE, ITEM), min_size=1, max_size=3)
    return st.one_of(
        type_expressions(),
        metadata_expressions().map(annotated),
        unknown.map(_join).map(annotated),
        st.sampled_from(
            ["Undefined", "list[Undefined]", "boom()", "not a type", "1 +"]
        ),
    )


# --- Any text -------------------------------------------------------------

_TOKENS = st.sampled_from(
    r"""Annotated [ ] ( ) { } Field Closed Counted Counted.a Model .a .size
    .typo .exists .mro .__class__ .__init__ , | ' " int list ClassVar Literal
    boom boom() trap Model.trap METAS * ** = size=1 := lambda:0 if else not
    await yield for : - + 1 1.5 None ... @ 'Field.a' f'{boom()}' b'' é \d
    """.split()
    + [" ", "\n", "\x00", "\ud800", ", "]
)
_GARBAGE = st.lists(_TOKENS, max_size=10).map("".join)


def annotation_text() -> st.SearchStrategy[str]:
    """Write text that may or may not be an annotation."""
    return st.one_of(
        _GARBAGE,
        _GARBAGE.map("Annotated[int, {}]".format),
        _GARBAGE.map("list[{}]".format),
        st.text(max_size=20),
    )
