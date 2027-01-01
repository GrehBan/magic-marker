"""Properties of searches and extractions, on generated annotations."""

from typing import Annotated, Any, ForwardRef, get_args, get_origin

import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st

import annotation_strategies as names
from annotation_strategies import (
    ALIASES,
    CALLS,
    ITEM,
    MARKER,
    TARGETS,
    UNREADABLE,
    UNSHARED,
    Counted,
    Model,
    annotated,
    annotation_sources,
    annotation_text,
    broken_expressions,
    evaluate,
    evaluate_type,
    metadata_expressions,
    nested_types,
    same,
    type_expressions,
)
from magic_marker import (
    AnnotationTooComplexError,
    Marker,
    UnknownMarkerError,
    UnresolvedAnnotationError,
    get_metadata,
    has_metadata,
    is_classvar,
)
from magic_marker._names import parse

SHALLOW = st.booleans()
ERRORS = {"TypeError": TypeError, "UnknownMarkerError": UnknownMarkerError}


def outcome(function: Any, *args: object, **options: bool) -> object:
    """Return a result, or the type of the error."""
    try:
        return function(*args, **options)
    except (ValueError, TypeError, AttributeError, LookupError) as error:
        return type(error)


# --- A string means what the live annotation means -------------------------


@given(metadata_expressions())
def test_extraction_returns_the_live_metadata(metadata: str) -> None:
    """Values, types and order are those that Python makes."""
    expected = evaluate(f"({metadata}, UNSHARED)")

    found = get_metadata(annotated(metadata), Model)
    assert same(found, expected), found
    assert same(get_metadata(annotated(metadata), Model, strict=True), found)


def _lookalike(value: object) -> object:
    """Return an equal constant of another type, if there is one."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    return complex(value) if isinstance(value, (int, float)) else None


@given(metadata_expressions(), TARGETS, st.data())
def test_search_answers_as_for_the_live_annotation(
    metadata: str, other: object, data: st.DataObject
) -> None:
    """For a target that is there, and for one that may be."""
    source = annotated(metadata)
    live = evaluate(source)
    # Evaluated again, because a display is another object each time.
    items = evaluate(f"({metadata}, UNSHARED)")
    present = data.draw(st.sampled_from(items))
    # There is only one empty tuple, which says nothing about a search.
    assume(present != ())

    for target in (present, other, _lookalike(present)):
        expected = has_metadata(live, target, Model)
        if isinstance(target, (str, bytes, complex, float, int)):
            # Both could be wrong in the same way.
            assert expected is any(
                type(item) is type(target) and item == target for item in items
            )
        assert has_metadata(source, target, Model) is expected
        if isinstance(target, (Marker, type(Marker))):
            assert target.exists(source, Model) is expected


@given(broken_expressions())
def test_mistake_raises_as_live_code_does(broken: tuple[str, str]) -> None:
    """One mistake gives one error, in a search and in an extraction."""
    metadata, name = broken
    source = annotated(metadata)

    for function, args in (
        (evaluate, (source,)),
        (get_metadata, (source, Model)),
        (has_metadata, (source, names.Field.a, Model)),
    ):
        with pytest.raises(ERRORS[name]):
            function(*args)


@given(st.lists(st.tuples(ITEM, UNREADABLE), min_size=1, max_size=3))
def test_what_is_left_out_is_reported(pairs: list[tuple[str, str]]) -> None:
    """Nothing is missing in silence, and nothing else is lost."""
    known = ", ".join(item for item, _ in pairs)
    source = annotated(", ".join(part for pair in pairs for part in pair))

    expected = evaluate(f"({known}, UNSHARED)")
    assert same(get_metadata(source, Model), expected)
    with pytest.raises(UnresolvedAnnotationError) as caught:
        get_metadata(source, Model, strict=True)
    for _, unread in pairs:
        assert unread in caught.value.parts


@given(type_expressions())
def test_generated_type_means_the_same_in_a_string(source: str) -> None:
    """The metadata, its order and the aliases are those of the live type."""
    live = evaluate_type(source)

    for shallow in (False, True):
        found = get_metadata(source, Model, shallow=shallow)
        assert found == get_metadata(live, Model, shallow=shallow)
        assert found == get_metadata(
            source, Model, shallow=shallow, strict=True
        )
        # It is written only inside of values.
        assert not has_metadata(
            source, names.Field.hidden, Model, shallow=shallow
        )
        for alias in ALIASES:
            assert has_metadata(
                source, alias, Model, shallow=shallow
            ) is has_metadata(live, alias, Model, shallow=shallow)


def _every_mark(annotation: Any) -> list[object]:
    """Read a live annotation in the simplest way, each part every time."""
    if get_origin(annotation) is Annotated:
        inner = _every_mark(annotation.__origin__)
        return [*inner, *annotation.__metadata__]
    return [m for part in get_args(annotation) for m in _every_mark(part)]


@given(nested_types())
def test_shared_parts_repeat_their_metadata(source: str) -> None:
    """Skipping what is known to be empty leaves nothing out."""
    live = evaluate_type(source)
    expected = tuple(_every_mark(live))

    assert get_metadata(live, Model) == expected
    assert get_metadata(source, Model) == expected
    for target in (names.n, names.k, names.Field.absent):
        for annotation in (live, source):
            assert has_metadata(annotation, target, Model) is (
                target in expected
            )


@given(
    type_expressions(2),
    st.lists(
        st.sampled_from(
            [
                "ClassVar[{}]",
                "typing.Final[{}]",
                "Annotated[{}, n]",
                "Annotated[{!r}, n]",
                "list[{}]",
            ]
        ),
        max_size=4,
    ),
)
def test_classvar_is_the_outermost_type(
    source: str, layers: list[str]
) -> None:
    """``Annotated`` and quotes do not hide it, and nothing else shows it."""
    outer = [layer for layer in layers if not layer.startswith("Annotated")]
    expected = bool(outer) and outer[-1].startswith("ClassVar")
    for layer in layers:
        source = layer.format(source)

    assert is_classvar(evaluate_type(source), Model) is expected
    assert is_classvar(source, Model) is expected
    assert is_classvar(ForwardRef(source), Model) is expected


@given(type_expressions(), SHALLOW)
def test_quotes_change_nothing(source: str, shallow: bool) -> None:
    """Text inside text and a reference mean what the text means."""
    expected = get_metadata(source, Model, shallow=shallow)

    for form in (repr(source), ForwardRef(source), ForwardRef(repr(source))):
        assert get_metadata(form, Model, shallow=shallow) == expected
    marked = get_metadata(f"Annotated[{source!r}, n]", Model, shallow=shallow)
    assert marked == (*expected, names.n)


# --- The functions agree with each other ------------------------------------


@given(annotation_sources(), SHALLOW)
def test_what_is_extracted_is_found(source: str, shallow: bool) -> None:
    """A search finds each marker and each constant."""
    for item in get_metadata(source, Model, shallow=shallow):
        if not isinstance(item, (list, tuple, dict, set)):
            assert has_metadata(source, item, Model, shallow=shallow)


@given(annotation_sources(), TARGETS)
@example("Annotated[Tag[Tag[int]], n]", None)
def test_shallow_sees_a_part(source: str, target: object) -> None:
    """It finds nothing that a deep search misses.

    It may repeat more: a generic alias is entered at each use.
    """
    everything = get_metadata(source, Model)

    for item in get_metadata(source, Model, shallow=True):
        assert any(same(item, other) for other in everything)
    if has_metadata(source, target, Model, shallow=True):
        assert has_metadata(source, target, Model)


@given(annotation_sources(), TARGETS, SHALLOW)
def test_strict_changes_no_answer(
    source: str, target: object, shallow: bool
) -> None:
    """It gives the same answer or none."""
    found = get_metadata(source, Model, shallow=shallow)
    strict = outcome(get_metadata, source, Model, shallow=shallow, strict=True)
    assert strict is UnresolvedAnnotationError or same(strict, found)

    answer = has_metadata(source, target, Model, shallow=shallow)
    sure = outcome(
        has_metadata, source, target, Model, shallow=shallow, strict=True
    )
    assert sure is answer or (sure is UnresolvedAnnotationError and not answer)


@given(MARKER, st.lists(UNREADABLE), st.lists(UNREADABLE))
def test_found_target_needs_no_more(
    marker: names.Written, before: list[str], after: list[str]
) -> None:
    """Unknown parts do not matter once the target is found."""
    metadata = ", ".join([*before, marker.source, *after])
    source = f"Annotated[Undefined, {metadata}]"

    target = evaluate(marker.source)
    assert has_metadata(source, target, Model, strict=True)


@given(st.lists(annotation_sources(), min_size=1, max_size=4), TARGETS)
def test_earlier_calls_do_not_matter(
    sources: list[str], target: object
) -> None:
    """Only syntax trees are kept, so the order of calls says nothing."""

    def ask(source: str) -> tuple[object, object, object]:
        return (
            get_metadata(source, Model),
            has_metadata(source, target, Model),
            is_classvar(source, Model),
        )

    parse.cache_clear()
    first = [ask(source) for source in sources]
    again = [ask(source) for source in reversed(sources)]
    assert same(first, again[::-1])


@given(annotation_sources(), TARGETS)
def test_container_hides_from_a_shallow_search_only(
    source: str, target: object
) -> None:
    """A deep search does not care where the metadata is."""
    assume(parse(source) is not None)
    inside = f"list[{source}]"

    assert same(get_metadata(inside, Model), get_metadata(source, Model))
    assert get_metadata(inside, Model, shallow=True) == ()
    assert has_metadata(inside, target, Model) is has_metadata(
        source, target, Model
    )
    assert not has_metadata(inside, target, Model, shallow=True)
    # ``Callable`` takes such a list.
    assert same(get_metadata([source], Model), get_metadata(source, Model))
    assert get_metadata([source], Model, shallow=True) == ()


# --- No text does any harm ---------------------------------------------------

DOCUMENTED = (
    AnnotationTooComplexError,
    UnknownMarkerError,
    UnresolvedAnnotationError,
    TypeError,
)


@pytest.mark.filterwarnings("ignore::SyntaxWarning")
@given(st.one_of(annotation_text(), annotation_sources()), SHALLOW, SHALLOW)
def test_any_text_is_safe(text: str, shallow: bool, strict: bool) -> None:
    """Only documented errors, no foreign code and no marker in a search."""
    target = Counted.a
    CALLS.clear()

    is_classvar(text, Model)
    for wanted in (target, Counted, names.Field.a):
        try:
            has_metadata(text, wanted, Model, shallow=shallow, strict=strict)
        except DOCUMENTED:
            pass
    assert CALLS == []
    try:
        get_metadata(text, Model, shallow=shallow, strict=strict)
    except DOCUMENTED:
        pass
    # An extraction makes the markers that it returns.
    assert set(CALLS) <= {"made"}


@given(
    st.sampled_from(
        [
            ("list[", "int", "]"),
            ("Annotated[", "int", ", n]"),
            ("Annotated[int, ", "n", "]"),
            ("Annotated[int, Field", ".a", "]"),
            ("Annotated[int, [", "n", "]]"),
            ("(", "int", ")"),
            ("-", "1", ""),
            ("", "int", " | int"),
            ("", "int", "[int]"),
            ("Field.a(size=", "n", ")"),
            ("", "n", "(size=1)"),
            ("", "n", ".a"),
        ]
    ),
    st.integers(0, 3000),
    st.sampled_from(["{}", "Annotated[int, {}]", "list[{}]"]),
    SHALLOW,
)
def test_depth_is_read_or_reported(
    parts: tuple[str, str, str], depth: int, place: str, strict: bool
) -> None:
    """Never a ``RecursionError``, whatever the depth."""
    opening, core, closing = parts
    text = place.format(opening * depth + core + closing * depth)

    for function, args in (
        (is_classvar, (text, Model)),
        (has_metadata, (text, names.Field.b, Model)),
        (get_metadata, (text, Model)),
    ):
        options = {} if function is is_classvar else {"strict": strict}
        try:
            function(*args, **options)
        except DOCUMENTED:
            pass


assert UNSHARED == []
