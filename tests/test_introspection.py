"""Tests for annotation inspection."""

import sys
from types import ModuleType
from typing import Annotated, ClassVar, ForwardRef, Literal

import pytest

from magic_marker import (
    AnnotationTooComplexError,
    Marker,
    annotation_names,
    declared_annotations,
    is_classvar,
    iter_annotation_refs,
    meta_annotation_exists,
    resolve_qualified_name,
    string_annotation_head,
)
from magic_marker._sentinel import MISSING


class Field(Marker):
    """Markers used by these tests."""

    def helper(self) -> None:
        """Be a real attribute that must not count as a child marker."""


class Other(Marker):
    """An unrelated marker class."""


required = Field("required")
body = Field("body")
ModuleAlias = "Annotated[int, required]"

type Required[T] = Annotated[T, required]


class Model:
    """An owner without attributes."""


def found(annotation: object, target: object = required) -> bool:
    """Search from the plain owner."""
    return meta_annotation_exists(annotation, target, Model)


@pytest.mark.parametrize(
    "annotation",
    [
        Annotated[int, required],
        list[Annotated[int, Field("required")]],
        [(Annotated[int, required],)],
        int | Annotated[str, required],
        Required[int],
        ForwardRef("Annotated[int, required]"),
        "Annotated[int, required]",
        "list['Annotated[int, required]']",
        "Annotated[int, Field.required]",
        "Required[int]",
    ],
)
def test_finds_marker(annotation: object) -> None:
    """Metadata is found at any depth, in objects and strings."""
    assert found(annotation)


@pytest.mark.parametrize(
    "annotation",
    [
        int,
        None,
        Annotated[int, Other("required")],
        Annotated[int, "required"],
        Literal["Annotated[int, required]"],
        "Literal['Annotated[int, required]']",
        "Annotated[int, Field('required')]",
        "Annotated[int, Other.required]",
        "not valid (",
    ],
)
def test_does_not_find_marker(annotation: object) -> None:
    """Other classes, plain strings and opaque expressions do not match."""
    assert not found(annotation)


def test_finds_alias() -> None:
    """A PEP 695 alias can be the target."""
    assert found(Required[int], Required)
    assert found("list[Required[int]]", Required)


def test_metadata_comparison_never_calls_eq() -> None:
    """Arbitrary ``__eq__`` methods are not invoked."""

    class Explosive:
        def __eq__(self, other: object) -> bool:
            raise AssertionError("__eq__ was called")

        __hash__ = object.__hash__

    item = Explosive()
    assert found(Annotated[int, item], item)
    assert not found(Annotated[int, Explosive()], item)


@pytest.mark.parametrize("name", ["text", "items"])
def test_class_attribute_value_is_not_an_annotation(name: str) -> None:
    """Field defaults are not parsed as annotations."""

    class Defaults:
        text: str = "Annotated[int, required]"
        items: list[object] = [Annotated[int, required]]

    assert not meta_annotation_exists(name, required, Defaults)
    assert not meta_annotation_exists(f"Defaults.{name}", required, Model)


def test_module_level_string_alias_is_followed() -> None:
    """A string alias defined in the module is still an annotation."""
    assert found("ModuleAlias")
    assert found("list[ModuleAlias]")


class Base:
    """A base class that defines a marker."""

    local = Field("local")
    required = "shadowed by the module-level marker"


class Child(Base):
    """A subclass that only inherits."""


def test_finds_inherited_marker() -> None:
    """Names are looked up in base classes."""
    assert meta_annotation_exists("Annotated[int, local]", Base.local, Child)
    assert meta_annotation_exists(
        "Annotated[int, Child.local]", Base.local, Model
    )


def test_module_name_wins_over_inherited_attribute() -> None:
    """An inherited attribute does not hide a module-level name."""
    assert resolve_qualified_name(["required"], Child) is required


@pytest.mark.parametrize("annotated", [True, False])
def test_base_module_is_used_only_for_annotated_bases(
    monkeypatch: pytest.MonkeyPatch, annotated: bool
) -> None:
    """A base class from another module brings its names with its fields."""
    module = ModuleType("fake_base")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    body_source = "    value: int\n" if annotated else "    pass\n"
    source = f"marker = object()\nclass Remote:\n{body_source}"
    exec(source, module.__dict__)

    class Local(module.Remote):  # type: ignore[name-defined]
        pass

    value = resolve_qualified_name(["marker"], Local)
    assert value is (module.marker if annotated else MISSING)


@pytest.mark.parametrize("base", [object, dict, Marker])
def test_builtins_are_not_resolved_through_bases(base: type) -> None:
    """Inheriting from a type does not bring builtins into scope."""

    class Sub(base):  # type: ignore[misc, valid-type]
        pass

    assert annotation_names("str", Sub) == [("str", MISSING)]


@pytest.mark.parametrize(
    ("annotation", "target"),
    [
        ("Annotated[int, body.path]", body.path),
        ("Annotated[int, body.path.value]", body.path.value),
        ("Annotated[int, Field.body.path]", body.path),
        ("Annotated[int, Unknown.required]", None),
    ],
)
def test_path_through_variable(annotation: str, target: object) -> None:
    """A variable holding a marker can start a dotted path."""
    assert found(annotation, target) is (target is not None)


@pytest.mark.parametrize(
    ("annotation", "name"),
    [
        ("Annotated[int, body.name]", "body.name"),
        ("Annotated[int, body._hidden]", "body._hidden"),
        ("Annotated[int, body.helper]", "body.helper"),
        ("Annotated[int, body.path.name]", "body.path.name"),
        ("Annotated[int, Field.body.helper]", "body.helper"),
    ],
)
def test_real_attributes_are_not_child_markers(
    annotation: str, name: str
) -> None:
    """Strings match only what live attribute access would create."""
    assert not found(annotation, Field(name))


@pytest.mark.parametrize(
    "source",
    [
        "list[" * 300 + "int" + "]" * 300,
        "a" + ".a" * 100_000,
        "-" * 100_000 + "a",
    ],
    ids=["brackets", "attributes", "unary"],
)
def test_too_complex_annotation_raises(source: str) -> None:
    """A parser limit is reported instead of looking like no match."""
    with pytest.raises(AnnotationTooComplexError):
        found(source)
    with pytest.raises(AnnotationTooComplexError):
        string_annotation_head(source)
    with pytest.raises(AnnotationTooComplexError):
        annotation_names(source, Model)


@pytest.mark.parametrize("source", ["a b", "(", "a[", ")", "\x00", ""])
def test_invalid_annotation_is_opaque(source: str) -> None:
    """Text that is not an expression yields nothing."""
    assert annotation_names(source, Model) == []
    assert string_annotation_head(source) is None


def test_string_inspection_does_not_execute_code() -> None:
    """Calls written in a string annotation are never run."""

    class Explosive:
        @property
        def value(self) -> object:
            raise AssertionError("descriptor was called")

        @staticmethod
        def boom() -> None:
            raise AssertionError("function was called")

    class Owner:
        item = Explosive()
        cls = Explosive

    assert not meta_annotation_exists(
        "Annotated[cls.boom(), item.value]", required, Owner
    )
    assert resolve_qualified_name(["item", "value"], Owner) is MISSING


def test_declared_annotations_keeps_strings_and_forward_refs() -> None:
    """Quoted names stay strings; unknown names become forward references."""

    class Record:
        quoted: "str"  # noqa: UP037
        unknown: Undefined  # noqa: F821

    annotations = declared_annotations(Record)
    assert annotations["quoted"] == "str"
    assert isinstance(annotations["unknown"], ForwardRef)


def test_declared_annotations_runs_unquoted_code() -> None:
    """Python evaluates unquoted annotations; this is documented."""
    calls: list[str] = []

    class Record:
        value: calls.append("run")

    declared_annotations(Record)
    assert calls


def test_future_annotations_are_not_executed() -> None:
    """Postponed annotations are read as text."""
    namespace: dict[str, object] = {"__name__": __name__}
    exec(
        "from __future__ import annotations\n"
        "class Record:\n    value: boom()\n",
        namespace,
    )
    record = namespace["Record"]
    assert isinstance(record, type)
    assert declared_annotations(record) == {"value": "boom()"}


@pytest.mark.parametrize(
    "annotation",
    [
        ClassVar,
        ClassVar[int],
        "ClassVar",
        "ClassVar[int]",
        "typing.ClassVar[int]",
        "typing_extensions.ClassVar[int]",
        "'ClassVar[int]'",
    ],
)
def test_is_classvar(annotation: object) -> None:
    """Resolved and stringized ``ClassVar`` are recognized."""
    assert is_classvar(annotation, Model)


@pytest.mark.parametrize(
    "annotation", [int, "int", "list[ClassVar[int]]", None, "("]
)
def test_is_not_classvar(annotation: object) -> None:
    """Only an outer ``ClassVar`` counts."""
    assert not is_classvar(annotation, Model)


def test_iter_annotation_refs_splits_metadata() -> None:
    """Direct metadata is flagged and literal values are skipped."""
    refs = iter_annotation_refs(
        "Annotated[list[Literal['x']], required, call()]", Model
    )
    assert [(name, meta) for name, _, meta in refs] == [
        ("required", True),
        ("list", False),
    ]


def test_resolve_empty_name() -> None:
    """There is nothing to resolve in an empty path."""
    assert resolve_qualified_name([], Model) is MISSING
