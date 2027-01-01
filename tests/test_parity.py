"""A string annotation means what the same live annotation means."""

import typing
from collections.abc import Callable
from dataclasses import InitVar
from typing import (
    Annotated,
    Any,
    ClassVar,
    Generic,
    ParamSpec,
    TypeVar,
    TypeVarTuple,
    Union,
)

import pytest

from magic_marker import (
    AnnotationTooComplexError,
    Marker,
    UnknownMarkerError,
    UnresolvedAnnotationError,
    get_metadata,
    has_metadata,
    is_classvar,
)


class Field(Marker):
    """An open marker class with a field."""

    size: int = 0
    shared = Marker("shared")


class Bare(Marker):
    """A marker class with a field that has no default."""

    size: int


class Rated(Marker):
    """A marker class with its own constructor."""

    def __init__(self, label: str | None = None, rate: int = 0) -> None:
        """Rename the first parameter."""
        super().__init__(label)
        self.rate = rate


class Closed(Marker, paths=("a.b",)):
    """A marker class with declared paths."""


class Model:
    """The owner of the annotations."""


inst = Field.a
conf = Field(size=3)
NAME = "a"
SIZE = 7
METAS = (Field.a, Field.b)

EXPRESSIONS = [
    # Names and paths.
    "Field",
    "Field.a",
    "Field.a.b",
    "Field.name",
    "inst",
    "inst.b",
    "conf",
    "conf.a",
    "Closed.a.b",
    "Marker.Field",
    # Calls of a class.
    "Field('a')",
    "Field('a.b')",
    "Field('a', size=1)",
    "Field(marker_name='a')",
    "Field()",
    "Field(size=1)",
    "Marker('Field')",
    "Rated('a')",
    "Rated('a', 2)",
    "Rated(rate=2)",
    "Rated(label='a')",
    "Closed('a')",
    # Calls of a marker.
    "Field.a()",
    "Field.a(size=1)",
    "Field.a(size=-1)",
    "Field.a(size=(1, 2))",
    "inst(size=1)",
    "conf(size=1)",
    "Rated.a(rate=2)",
    # Chains.
    "Field('a').b",
    "Field().a",
    "Field(size=1).a",
    "Field(size=1)(size=2)",
    "Field.a(size=1).b",
    "Field.a(size=1)(size=2)",
    "Field.a(size=1).b(size=2).c",
    "inst(size=1).b",
    "Marker('Field').a",
    "Closed('a').b",
    "Closed().a",
    # Arguments that are names or markers.
    "Field(NAME)",
    "Field(NAME).b",
    "Field(size=SIZE)",
    "Field.a(size=SIZE)",
    "Field.a(size=Field.b)",
    "Field.a(size=Field('b', size=1))",
    # Attributes that a marker has.
    "Field.size",
    "Field.a.size",
    "inst.size",
    "conf.size",
    "Field.a.shared",
    "Field.a.shared.b",
    "Rated.rate",
    "Field.a(size=3).size",
    "Field.a(size=3)().size",
    "Field(size=3).size",
    "conf().size",
    "conf(size=5).size",
    "Field(size=3).a.size",
    "Field.a(size=Field.b).size",
    "Bare.a",
    "Bare.a(size=3)",
    "Bare('a', size=3)",
    "Bare(size=3).size",
    # Other metadata.
    "5",
    "-5",
    "1.5",
    "True",
    "None",
    "'doc'",
    "b'doc'",
    "(1, 2)",
    "[1]",
    "{'a': 1}",
    "{1, 2}",
    "[Field.a, [inst]]",
    "(Field.a, SIZE)",
    "{'a': Field.a}",
    "[*METAS, 1]",
    "*METAS",
    "*(Field.a, 5)",
    "Field.a(size=[Field.b])",
    "Field(*['a'])",
    "len",
    "Model",
]

TARGETS = [
    Field,
    Field.a,
    Field.b,
    Field.a.b,
    Field.a.b.c,
    Field.shared,
    Field.shared.b,
    Marker("Field"),
    Marker("Field.a"),
    Rated,
    Rated.a,
    Rated.rate,
    Closed.a,
    Closed.a.b,
    0,
    3,
    5,
    -5,
    1.5,
    True,
    1,
    None,
    # Equal to the constant in the string, but another object.
    "".join(["d", "oc"]),
    b"".join([b"d", b"oc"]),
    len,
    Model,
]


@pytest.mark.parametrize("expression", EXPRESSIONS)
def test_string_means_the_same_as_live(expression: str) -> None:
    """Searches, ``exists`` and extraction do not see the difference."""
    source = f"Annotated[int, {expression}]"
    live = eval(source)

    for target in TARGETS:
        expected = has_metadata(live, target, Model)
        assert has_metadata(source, target, Model) is expected, target
        if isinstance(target, (Marker, type(Marker))):
            assert target.exists(source, Model) is expected
    found, expected_items = (get_metadata(a, Model) for a in (source, live))
    assert found == expected_items == live.__metadata__
    assert [type(item) for item in found] == [
        type(item) for item in live.__metadata__
    ]
    # What is extracted is what a search finds.
    for item in found:
        if not isinstance(item, (tuple, list, dict, set)):
            assert has_metadata(source, item, Model)


@pytest.mark.parametrize(
    ("expression", "error"),
    [
        ("Closed.typo", UnknownMarkerError),
        ("Closed('typo')", UnknownMarkerError),
        ("Closed('a').typo", UnknownMarkerError),
        ("Closed.a(size=Closed.typo)", UnknownMarkerError),
        ("Bare.size", UnknownMarkerError),
        ("Bare.a.size", UnknownMarkerError),
        ("Bare(size=3).a.size", UnknownMarkerError),
        ("Field.a(typo=1)", TypeError),
        ("Field(typo=1)", TypeError),
        ("Field.a(exists=1)", TypeError),
        ("Field.a(marker_name='b')", TypeError),
        ("Field.a('b')", TypeError),
        ("Field('a', 1)", TypeError),
        ("Field('a', marker_name='b')", TypeError),
        ("Marker()", TypeError),
    ],
)
def test_string_fails_as_live_does(
    expression: str, error: type[Exception]
) -> None:
    """A mistake is reported by the search and by the extraction."""
    source = f"Annotated[int, {expression}]"

    with pytest.raises(error):
        eval(source)
    with pytest.raises(error):
        has_metadata(source, Field.a, Model)
    with pytest.raises(error):
        get_metadata(source, Model)


class Custom(Marker):
    """A marker class whose call does something else."""

    def __call__(self, *args: object) -> "Custom":
        """Return another marker."""
        return Custom("changed")


@pytest.mark.parametrize(
    "expression",
    [
        "boom()",
        "1 + 1",
        "Field(boom())",
        "Field(**options)",
        "Field(*options)",
        "Field('a' + 'b')",
        "Custom.a(1)",
        "Field.mro",
        "Field.exists",
        "Field.a.exists",
        "Field.a._hidden",
        "Rated.a.rate",
        "Rated('a', 2).rate",
        "Field.a(**options).size",
        "undefined",
        "undefined.a",
        "[Field.a for _ in range(1)]",
        "[boom()]",
        "{**options}",
        "*options",
        "*{Field.a}",
    ],
)
def test_what_needs_evaluation_is_left_out(expression: str) -> None:
    """Neither operation guesses what only running the code would tell."""
    source = f"Annotated[int, {expression}]"

    assert get_metadata(source, Model) == ()
    assert not any(has_metadata(source, t, Model) for t in TARGETS)


@pytest.mark.parametrize(
    "expression",
    [
        "Field.a(size=boom())",
        "Field('a', size=boom())",
        "Field.a(**options)",
        "Field.a(size=boom())(size=1)",
    ],
)
def test_unknown_arguments_hide_the_object_only(expression: str) -> None:
    """The marker is known, but there is no object to return."""
    source = f"Annotated[int, {expression}]"

    assert has_metadata(source, Field.a, Model)
    assert get_metadata(source, Model) == ()
    # A child does not inherit the fields, so it is known again.
    child = f"Annotated[int, {expression}.b]"
    assert get_metadata(child, Model) == (Field.a.b,)


def test_search_creates_no_marker() -> None:
    """Only extraction runs a constructor."""
    created = []

    class Counted(Marker):
        def __init__(self, marker_name: str | None = None) -> None:
            created.append(marker_name)
            super().__init__(marker_name)

    class Owner:
        tag = Counted

    target = Counted.a
    created.clear()
    for source in ("tag.a", "tag('a')", "tag('a')()", "tag().a"):
        assert has_metadata(f"Annotated[int, {source}]", target, Owner)
    assert created == []


def test_arbitrary_objects_are_not_compared() -> None:
    """Identity decides, as the ``==`` of metadata may do anything."""

    class Loud:
        def __eq__(self, other: object) -> bool:
            raise AssertionError("compared")

        __hash__ = None  # type: ignore[assignment]

    loud = Loud()

    class Owner:
        value = loud

    for source in ("value", "Field.a(size=value)", "Field.a"):
        assert not has_metadata(f"Annotated[int, {source}]", Loud(), Owner)
        assert not has_metadata(f"Annotated[int, {source}]", "doc", Owner)
    assert has_metadata("Annotated[int, value]", loud, Owner)
    with pytest.raises(TypeError, match="keyword"):
        has_metadata("Annotated[int, Field.a(value)]", loud, Owner)


def test_long_chain_of_calls_is_read_or_reported() -> None:
    """A search needs no recursion, and extraction reports the limit."""
    source = f"Annotated[int, Field.a{'(size=1)' * 3000}]"
    try:
        found = has_metadata(source, Field.a, Model)
    except AnnotationTooComplexError:
        return  # The parser gave up first.
    assert found
    try:
        assert get_metadata(source, Model) == (Field.a(size=1),)
    except AnnotationTooComplexError:
        pass


T = TypeVar("T")
U = TypeVar("U")
S = TypeVar("S")
Ts = TypeVarTuple("Ts")
P = ParamSpec("P")
n = Field.n
k = Field.k
D = TypeVar("D", default=Annotated[int, k])

type Plain = Annotated[int, inst]
type Both[X] = Annotated[X, 1] | Annotated[X, 2]
type Tag[X] = Annotated[X, inst]
type Inner[X] = Annotated[list[X], inst]
type Drop[X] = int
type Nested[X] = Tag[X] | None
type Recursive[X] = X | list[Recursive[X]]
type Growing[X] = list[Growing[Annotated[X, inst]]]
type Function[**P] = Callable[P, Annotated[int, inst]]
type Row[*Ts] = tuple[*Ts]
type Rest[X, *Ts] = tuple[X, *Ts]
type Preset[X, Y = Annotated[int, k]] = dict[X, Y]
type First[X, Y] = X
type Second[X, Y] = Y
type Either[X, Y = Annotated[int, k]] = X | Y
type Copied[X, Y = X] = Annotated[Y, inst]
type QuotedDefault[X = "Annotated[int, k]"] = X

# Aliases without the ``type`` statement.
Old = Annotated[T, inst]
OldUnion = Union[T, Annotated[int, inst]]  # noqa: UP007
OldList = list[Annotated[T, inst]]
OldInner = Annotated[list[T], inst]
OldPair = dict[Annotated[str, k], T]
OldTwice = tuple[T, T]
OldRow = tuple[*Ts]
OldNames = Union[*Ts]
OldMiddle = tuple[T, *Ts, S]
OldCall = Callable[P, T]
OldParameters = Callable[P, int]
OldPreset = dict[T, D]
Setup = InitVar[Annotated[int, n]]
OldOrder = tuple[Annotated[U, k], T, U]
OldText = tuple[T, "Annotated[int, n]"]
OldPlain = tuple[T, Plain]
OldName = tuple[T, "T"]
OldLoop = tuple[T, "OldLoop[T] | Annotated[int, n]"]  # type: ignore[misc]
TEXT = "Annotated[int, n]"
LOOP = list["LOOP | Annotated[int, n]"]  # type: ignore[misc]


class Box(Generic[T]):
    """A generic class."""


FORMS = [
    "int",
    "Annotated[int, n]",
    "Annotated[Annotated[int, n], inst]",
    "Annotated[int, n, n]",
    "Annotated[typing.Literal['x'], n]",
    "Annotated['Annotated[int, n]', k]",
    "Annotated[Nested[Annotated[int, k]], n]",
    "typing.Annotated[int, n]",
    "Annotated[int, n] | None",
    "typing.Optional[Annotated[int, n]]",
    "Union[Annotated[int, n], Annotated[str, k]]",
    "Annotated[int, n] | Annotated[int, n]",
    "Annotated[int, n] | None | Annotated[str, k] | Annotated[int, n]",
    "Annotated[int, n] | (None | Annotated[int, n])",
    "Annotated[int, n] | Annotated[str, n]",
    "Union[Annotated[int, n], Annotated[int, n]]",
    "Union[Annotated[int, n], None | Annotated[int, n]]",
    "Annotated[int, n, n] | Annotated[int, n]",
    "Plain | Plain",
    "ClassVar[Annotated[int, n]]",
    "typing.Final[Annotated[int, n]]",
    "typing.Required[Annotated[int, n]]",
    "InitVar[Annotated[int, n]]",
    "InitVar['Annotated[int, n]']",
    "InitVar[int]",
    "tuple[InitVar[Plain], InitVar[Annotated[int, n]]]",
    "Setup",
    "typing.Literal['n', 'Annotated[int, n]']",
    "list[Annotated[int, n]]",
    "list['Annotated[int, n]']",
    "type[Annotated[int, n]]",
    "tuple[Annotated[int, n], ...]",
    "tuple[()]",
    "tuple[*tuple[Annotated[int, n], ...]]",
    "tuple[Annotated[int, n], Annotated[int, n]]",
    "tuple[Old, Old]",
    "tuple[Old[int], Old[str]]",
    "tuple[Plain, Plain]",
    "typing.List[Annotated[int, n]]",
    "typing.Dict[str, Annotated[int, n]]",
    "Callable[[Annotated[int, n]], Annotated[str, k]]",
    "Callable[..., Annotated[int, n]]",
    "typing.Callable[[Annotated[int, n]], Annotated[int, n]]",
    "typing.Callable[typing.Concatenate[Annotated[int, n], ...], int]",
    "Box[Annotated[int, n]]",
    "Plain",
    "list[Plain]",
    "Annotated[Plain, n]",
    "Tag[int]",
    "Tag[Annotated[int, n]]",
    "Drop[Annotated[int, n]]",
    "Nested[Annotated[int, n]]",
    "Recursive[Annotated[int, n]]",
    "Growing[Annotated[int, n]]",
    "Function[[Annotated[int, n]]]",
    "Row[Annotated[int, n], Annotated[str, k]]",
    "Row[int, Annotated[str, k]]",
    "Row[Annotated[str, k], int]",
    "Rest[int, Annotated[int, n], Annotated[str, k]]",
    "Rest[int]",
    "Preset[int]",
    "Preset[int, int]",
    "First[int, Annotated[int, n]]",
    "First[Annotated[int, n], int]",
    "Second[int, Annotated[int, n]]",
    "Second[Annotated[int, n], int]",
    "Either[int]",
    "Either[int, int]",
    "Either[int, Annotated[int, n]]",
    "Copied[Annotated[int, n]]",
    "Copied[int, Annotated[int, n]]",
    "QuotedDefault[*tuple[()]]",
    "OldRow[Annotated[int, n], Annotated[str, k]]",
    "OldRow[()]",
    "OldRow[*tuple[Annotated[int, n], ...]]",
    "OldMiddle[int, Annotated[int, n], Annotated[str, k], int]",
    "OldMiddle[int, Annotated[int, n]]",
    "OldCall[[Annotated[int, n], int], Annotated[str, k]]",
    "OldCall[..., Annotated[str, k]]",
    "OldParameters[Annotated[int, n], Annotated[str, k]]",
    "OldPreset[int]",
    "OldPreset[Annotated[int, n], str]",
    "OldNames[Annotated[int, n], Annotated[str, k]]",
    "Old",
    "Old[Annotated[int, n]]",
    "OldUnion[Annotated[int, n]]",
    "OldList[Annotated[int, n]]",
    "OldInner[Annotated[int, n]]",
    "Inner[Annotated[int, n]]",
    "OldPair[Annotated[int, n]]",
    "OldTwice[Annotated[int, n]]",
    "OldTwice[OldTwice[Annotated[int, n]]]",
    "OldTwice[OldTwice[int]]",
    "OldTwice[tuple[OldTwice[int], Annotated[int, n]]]",
    "OldTwice[OldTwice[Plain]]",
    "OldOrder[int, Annotated[int, n]]",
    "tuple[OldText[int], OldText[str]]",
    "tuple[OldText[int], 'Annotated[int, n]']",
    "tuple[OldPlain[int], OldPlain[str], Plain]",
    "OldPlain[Plain]",
    "OldName[Annotated[int, n]]",
    "OldLoop[Annotated[int, k]]",
    "TEXT",
    "LOOP",
    "T",
]


@pytest.mark.parametrize("shallow", [False, True])
@pytest.mark.parametrize("form", FORMS)
def test_type_means_the_same_in_a_string(form: str, shallow: bool) -> None:
    """The same metadata comes in the same order, and aliases are found."""
    live = eval(form)

    found = get_metadata(live, Model, shallow=shallow)
    assert get_metadata(form, Model, shallow=shallow) == found
    for alias in (Plain, Tag, Drop, Nested, Recursive, Row):
        assert has_metadata(
            form, alias, Model, shallow=shallow
        ) is has_metadata(live, alias, Model, shallow=shallow)
    # A shallow walk sees a part of what a deep one sees.
    everything = get_metadata(live, Model)
    assert all(item in everything for item in found)


def test_metadata_repeats_as_often_as_it_is_written() -> None:
    """Python shares equal annotations, which does not change the result."""
    pair: Any = tuple[Annotated[int, n], Annotated[int, n]]

    assert pair.__args__[0] is pair.__args__[1]
    assert get_metadata(pair, Model) == (n, n)
    # A ``type`` alias is read once, which also ends recursive ones.
    assert get_metadata(tuple[Plain, Plain], Model) == (inst,)
    # A shallow walk follows the argument of a generic one instead.
    assert get_metadata("Tag[Tag[int]]", Model) == (inst,)
    assert get_metadata("Tag[Tag[int]]", Model, shallow=True) == (inst, inst)


@pytest.mark.parametrize("form", ["ClassVar[{}]", "InitVar[{}]"])
def test_shallow_looks_through_qualifiers(form: str) -> None:
    """They say something about the attribute and contain nothing."""
    source = form.format("Annotated[int, n]")

    for annotation in (source, eval(source)):
        assert has_metadata(annotation, n, Model, shallow=True)


def test_shared_arguments_take_no_exponential_time() -> None:
    """``OldTwice`` nested n times has 2**n ways to its argument."""
    depth = 60
    source = "OldTwice[" * depth + "{}" + "]" * depth
    live: Any = int
    for _ in range(depth):
        live = OldTwice[live]

    for shallow in (False, True):
        for annotation in (live, source.format("int"), source.format("Plain")):
            assert not has_metadata(annotation, k, Model, shallow=shallow)
            assert k not in get_metadata(annotation, Model, shallow=shallow)
    assert has_metadata(source.format("Annotated[int, n]"), n, Model)
    unread = source.format("Annotated[Missing, Missing()]")
    assert get_metadata(unread, Model) == ()


def test_shared_parameters_take_no_exponential_time() -> None:
    """A shallow walk puts the argument in place of each parameter."""
    depth = 60
    source = "Both[" * depth + "int" + "]" * depth
    live: Any = int
    for _ in range(depth):
        live = Both[live]

    for annotation in (live, source):
        assert not has_metadata(annotation, k, Model, shallow=True)


def alias_chain(first: str, step: str, depth: int = 60) -> Any:
    """Make ``type`` aliases that each use the one before, return the last."""
    names = dict(globals())
    exec(f"type A0[X] = {first}", names)
    for index in range(1, depth):
        body = step.replace("Last", f"A{index - 1}")
        exec(f"type A{index}[X] = {body}", names)
    return names[f"A{depth - 1}"]


@pytest.mark.parametrize(
    "step",
    [
        "Last[X] | Last[list[X]]",
        "Last[list[X]] | Last[X]",
        "Last[X] | Last[X | None]",
        "Last[Last[X]] | None",
    ],
)
def test_different_arguments_take_no_exponential_time(step: str) -> None:
    """Each alias has 2**n uses, and its body is the same in all of them."""
    plain = alias_chain("X | None", step)
    marked = alias_chain("Annotated[X, k] | None", step)
    unread = alias_chain("X | 'Missing'", step)

    assert not has_metadata(plain[int], k, Model, shallow=True)
    assert has_metadata(plain[Annotated[int, k]], k, Model, shallow=True)
    assert has_metadata(marked[int], k, Model, shallow=True)
    assert not has_metadata(marked[int], n, Model, shallow=True)
    assert get_metadata(plain[int], Model, shallow=True) == ()
    beside = Annotated[plain[int], n]
    assert get_metadata(beside, Model, shallow=True) == (n,)
    for read in (
        lambda: has_metadata(unread[int], k, Model, shallow=True, strict=True),
        lambda: get_metadata(unread[int], Model, shallow=True, strict=True),
    ):
        with pytest.raises(UnresolvedAnnotationError, match="'Missing'"):
            read()


def test_argument_is_repeated_where_it_is_read() -> None:
    """Only one of the two uses lets it through a shallow extraction."""
    chain = alias_chain("X | None", "Last[X] | Last[list[X]]")

    annotation = chain[Annotated[int, k]]
    assert get_metadata(annotation, Model, shallow=True) == (k,)


type Endless[X, Y = Endless[X]] = X | Y
type Around[X] = Back[X]
type Back[X, Y = Around[X]] = X | Y
type Follow[X, Y = X] = Annotated[int, 1] | Y


@pytest.mark.parametrize("alias", ["Endless", "Back", "Around"])
@pytest.mark.parametrize("shallow", [False, True])
def test_default_that_uses_its_own_alias_ends(
    alias: str, shallow: bool
) -> None:
    """Python does not mind such a default, as it evaluates it lazily."""
    source = f"{alias}[Annotated[int, n]]"
    for annotation in (source, eval(source)):
        assert has_metadata(annotation, n, Model, shallow=shallow)
        assert not has_metadata(annotation, k, Model, shallow=shallow)
        assert get_metadata(annotation, Model, shallow=shallow) == (n,)


def test_uses_of_an_alias_do_not_mix() -> None:
    """A default means the arguments of its own use, not those of another."""
    hidden = "Follow[int] | Follow[Annotated[int, k], str]"
    shown = "Follow[Annotated[int, k]] | Follow[int, str]"
    for source, found in ((hidden, False), (shown, True)):
        for annotation in (source, eval(source)):
            assert has_metadata(annotation, k, Model, shallow=True) is found


@pytest.mark.parametrize(
    ("form", "expected"),
    [
        ("First[int, Annotated[int, n]]", ()),
        ("First[Annotated[int, n], int]", (n,)),
        ("Second[int, Annotated[int, n]]", (n,)),
        ("Second[Annotated[int, n], int]", ()),
        ("Either[int]", (k,)),
        ("Either[int, int]", ()),
        ("Either[Annotated[int, n]]", (n, k)),
        ("Copied[Annotated[int, n]]", (n, inst)),
        ("Copied[int, Annotated[int, n]]", (n, inst)),
    ],
)
def test_shallow_puts_each_argument_in_its_place(
    form: str, expected: tuple[object, ...]
) -> None:
    """Parameters take arguments by position, and then their defaults."""
    for annotation in (form, eval(form)):
        assert get_metadata(annotation, Model, shallow=True) == expected


def test_default_of_a_parameter_is_found() -> None:
    """It is a part of the type only if no argument replaces it."""
    for annotation in ("Preset[int]", eval("Preset[int]")):
        assert has_metadata(annotation, k, Model)
    for annotation in ("Preset[int, int]", eval("Preset[int, int]")):
        assert not has_metadata(annotation, k, Model)


@pytest.mark.parametrize("known", [{"Missing": object}, {}])
def test_chain_of_aliases_takes_no_exponential_time(
    known: dict[str, object],
) -> None:
    """Each alias uses the one before it twice, and may be read in part."""
    names = globals() | known
    exec("type Chain0[X] = X | None", names)
    for i in range(1, 61):
        before = f"Chain{i - 1}[X]"
        # Python would merge two equal members.
        twice = f"{before} | Annotated[{before}, Missing()]"
        exec(f"type Chain{i}[X] = {twice}", names)
    live = names["Chain60"][int]
    owner = type("Owner", (), {"Chain": names["Chain60"]})

    for annotation in (live, "Chain[int]"):
        for shallow in (False, True):
            assert not has_metadata(annotation, k, owner, shallow=shallow)


class Dynamic(Marker):
    """A constructor whose attributes no one can foresee."""

    def __init__(self, marker_name: str | None = None) -> None:
        """Set an attribute by its name."""
        super().__init__(marker_name)
        setattr(self, "level", 5)  # noqa: B010


dynamic = Dynamic.a


def test_attribute_of_one_marker_is_no_child() -> None:
    """A live marker is asked itself, and not only its class."""
    assert dynamic.level == 5
    assert get_metadata("Annotated[int, dynamic.level]", Model) == (5,)
    source = "Annotated[int, dynamic.other]"
    assert get_metadata(source, Model) == (dynamic.other,)


class Helping(type(Marker)):  # type: ignore[misc]
    """A metaclass with an attribute of its own."""

    helper = 5


class Helped(Marker, metaclass=Helping):
    """Its attribute ``helper`` is that of the metaclass."""


class Based(Marker, Box):  # type: ignore[type-arg]
    """A marker class whose other base may get attributes later."""


def test_names_of_a_metaclass_are_no_children() -> None:
    """Live code finds them on the class, and not on its markers."""
    assert Helped.helper == 5
    assert get_metadata("Annotated[int, Helped.helper]", Model) == ()
    with pytest.raises(UnresolvedAnnotationError):
        get_metadata("Annotated[int, Helped.helper]", Model, strict=True)
    source = "Annotated[int, Helped.a.helper]"
    assert get_metadata(source, Model) == (Helped.a.helper,)


def test_name_that_a_base_gets_later_is_no_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The classes of other libraries are not sealed."""
    source = "Annotated[int, Based.a.later]"
    assert get_metadata(source, Model) == (Based("a.later"),)

    monkeypatch.setattr(Box, "later", 7, raising=False)
    assert Based.a.later == 7
    assert get_metadata(source, Model) == (7,)


def test_list_that_contains_itself() -> None:
    """Visiting ends for any live object."""
    loop: list[object] = [Annotated[int, n]]
    loop.append(loop)
    assert get_metadata(loop, Model) == (n,)
    assert typing.get_origin(LOOP) is list


QUALIFIED = ClassVar[int]


@pytest.mark.parametrize(
    ("form", "expected"),
    [
        ("ClassVar", True),
        ("ClassVar[typing.Final[int]]", True),
        ("Annotated[ClassVar[int], n]", True),
        ("Annotated['ClassVar[int]', n]", True),
        ("QUALIFIED", True),
        ("typing.Final[ClassVar[int]]", False),
        ("Annotated[int, ClassVar]", False),
        ("TEXT", False),
        ("LOOP", False),
        ("Plain", False),
    ],
)
def test_classvar_is_the_same_in_a_string(form: str, expected: bool) -> None:
    """Names and ``Annotated`` are looked through in both."""
    assert is_classvar(eval(form), Model) is expected
    assert is_classvar(form, Model) is expected
    assert is_classvar(typing.ForwardRef(form), Model) is expected
