"""Properties of searches over the fields of generated classes."""

from dataclasses import dataclass
from typing import Annotated, Any, NamedTuple

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st
from pydantic import BaseModel

import annotation_strategies as names
import magic_marker.dataclasses as dc
import magic_marker.pydantic as pd
from annotation_strategies import Field, evaluate
from magic_marker import (
    Marker,
    UnresolvedAnnotationError,
    find_fields,
    find_in_mapping,
    find_unresolved,
    get_field_annotations,
    get_field_metadata,
    has_metadata,
)


class Declared(NamedTuple):
    """An annotation of one field, and what it is known to contain."""

    annotation: object
    marks: tuple[Marker, ...]
    nested: bool


class Tree(NamedTuple):
    """Classes that inherit from each other, and what each declares."""

    classes: list[type]
    declared: dict[type, dict[str, Declared]]


NAMES = ("one", "two", "three", "four")
MARKS = ("Field.a", "Field.b", "Field.a(size=1)", "local")
FORMS = ("Annotated[int, {}]", "list[Annotated[int, {}]]")


@st.composite
def _annotation(draw: st.DrawFn, local: Marker) -> Declared:
    """Annotate a field, live or in a string.

    ``local`` is an attribute that each class has with its own value.
    """
    marks = draw(st.lists(st.sampled_from(MARKS), max_size=2))
    form = draw(st.sampled_from(FORMS)) if marks else "int"
    source = form.format(", ".join(marks))
    live = evaluate(source, local=local)
    return Declared(
        source if draw(st.booleans()) else live,
        tuple(evaluate(mark, local=local) for mark in marks),
        form.startswith("list"),
    )


@st.composite
def _fields(draw: st.DrawFn, local: Marker, least: int) -> dict[str, Declared]:
    """Annotate some fields in any order."""
    chosen = draw(
        st.lists(
            st.sampled_from(NAMES), unique=True, min_size=least, max_size=4
        )
    )
    return {name: draw(_annotation(local)) for name in chosen}


def _body(fields: dict[str, Declared], local: Marker) -> dict[str, Any]:
    """Return the dictionary of a class with these fields."""
    return {
        "__module__": names.__name__,
        "__annotations__": {k: f.annotation for k, f in fields.items()},
        "local": local,
    }


@st.composite
def class_trees(
    draw: st.DrawFn,
    *,
    root: type = object,
    several: bool = True,
    least: int = 0,
) -> Tree:
    """Make one to four classes, each with bases among the earlier ones.

    Each declares at least ``least`` fields, and with ``several`` it may have
    two bases.
    """
    classes: list[type] = []
    declared: dict[type, dict[str, Declared]] = {}
    for index in range(draw(st.integers(1, 4))):
        local = getattr(Field, f"local{index}")
        fields = draw(_fields(local, least))
        if several:
            bases = draw(
                st.lists(st.sampled_from(classes), unique=True, max_size=2)
                if classes
                else st.just([])
            )
        else:
            bases = classes[-1:]
        try:
            cls = type(root)(
                f"Class{index}", tuple(bases) or (root,), _body(fields, local)
            )
        except TypeError:
            # There is no order for the bases.
            assume(False)
        classes.append(cls)
        declared[cls] = fields
    return Tree(classes, declared)


def latest(tree: Tree, cls: type) -> dict[str, tuple[Declared, type]]:
    """Say what each field of a class is: the last declaration counts."""
    found: dict[str, tuple[Declared, type]] = {}
    for base in reversed(cls.__mro__):
        for name, field in tree.declared.get(base, {}).items():
            found[name] = field, base
    return found


TARGETS = st.sampled_from(
    [Field.a, Field.b, Field.local0, Field.local1, Field.local2, Field]
)


def _carries(field: Declared, target: Any, shallow: bool) -> bool:
    """Compare paths, which are all that differs between these markers."""
    if shallow and field.nested:
        return False
    return any(mark() == target for mark in map(_bare, field.marks))


def _bare(marker: Marker) -> Any:
    """Return the marker without its fields."""
    return Field(marker._marker_name)


@given(class_trees(), TARGETS, st.booleans())
def test_last_declaration_counts(
    tree: Tree, target: Any, shallow: bool
) -> None:
    """Each annotation is read with the names of its declaring class."""
    for cls in tree.classes:
        fields = latest(tree, cls)
        expected = [
            name
            for name, (field, _) in fields.items()
            if _carries(field, target, shallow)
        ]
        assert find_fields(cls, target, shallow=shallow) == expected
        assert find_fields(cls, target, shallow=shallow, strict=True) == (
            expected
        )
        assert get_field_metadata(cls, shallow=shallow) == {
            name: () if shallow and field.nested else field.marks
            for name, (field, _) in fields.items()
        }


@given(class_trees(), TARGETS)
def test_one_pass_answers_every_search(tree: Tree, target: Any) -> None:
    """The names and their order are the same in all functions."""
    for cls in tree.classes:
        metadata = get_field_metadata(cls)
        annotations = get_field_annotations(cls)
        assert list(metadata) == list(annotations)
        assert find_fields(cls, target) == [
            name
            for name, items in metadata.items()
            if any(
                has_metadata(Annotated[int, item], target, cls)
                for item in items
            )
        ]


@given(class_trees(), TARGETS, st.booleans())
def test_mapping_is_searched_item_by_item(
    tree: Tree, target: Any, shallow: bool
) -> None:
    """``find_in_mapping`` adds nothing to ``has_metadata``."""
    cls = tree.classes[-1]
    annotations = get_field_annotations(cls)

    assert find_in_mapping(annotations, target, cls, shallow=shallow) == [
        name
        for name, annotation in annotations.items()
        if has_metadata(annotation, target, cls, shallow=shallow)
    ]


@given(class_trees(several=False), TARGETS, st.booleans())
def test_dataclass_is_read_as_a_class(
    tree: Tree, target: Any, shallow: bool
) -> None:
    """Every attribute of these classes is a field.

    With several bases a dataclass may take a field from another base than the
    MRO says, see ``test_field_of_a_diamond_is_the_one_in_effect``.
    """
    for cls in tree.classes:
        dataclass(cls)
        assert dc.find_fields(cls, target, shallow=shallow) == find_fields(
            cls, target, shallow=shallow
        )
        assert dc.get_field_metadata(cls) == get_field_metadata(cls)


class Root(BaseModel):
    """The base of the generated models."""

    model_config = {"ignored_types": (Marker,)}


@given(class_trees(root=Root, several=False), TARGETS, st.booleans())
def test_model_is_read_as_a_class(
    tree: Tree, target: Any, shallow: bool
) -> None:
    """Pydantic evaluates annotations itself, which changes no answer."""
    for cls in tree.classes:
        assert pd.find_fields(cls, target, shallow=shallow) == find_fields(
            cls, target, shallow=shallow
        )
        assert pd.get_field_metadata(cls) == get_field_metadata(cls)


@given(class_trees(least=1), st.data())
def test_strict_error_names_the_field(tree: Tree, data: st.DataObject) -> None:
    """The first field that was not read, with the class declaring it."""
    cls = tree.classes[-1]
    fields = latest(tree, cls)
    broken = data.draw(st.sets(st.sampled_from(sorted(fields)), min_size=1))
    for name in broken:
        fields[name][1].__annotations__[name] = "Annotated[int, Undefined]"
    first = next(name for name in fields if name in broken)

    for function, args in (
        (get_field_metadata, (cls,)),
        (find_fields, (cls, Field.absent)),
    ):
        with pytest.raises(UnresolvedAnnotationError) as caught:
            function(*args, strict=True)
        assert caught.value.field == f"{fields[first][1].__name__}.{first}"
        assert caught.value.parts == ("Undefined",)
    assert find_fields(cls, Field.absent) == []
    unread = find_unresolved(cls)
    assert list(unread) == [name for name in fields if name in broken]
    assert set(unread.values()) == {("Undefined",)}
