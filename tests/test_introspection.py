"""Tests for annotation inspection."""

import sys
from types import ModuleType
from typing import Annotated, ClassVar, ForwardRef, Literal

import pytest

from magic_marker import (
    AnnotationTooComplexError,
    Marker,
    UnknownMarkerError,
    find_fields,
    find_in_mapping,
    has_metadata,
    is_classvar,
)

needs_lazy_annotations = pytest.mark.skipif(
    sys.version_info < (3, 14),
    reason="unquoted unknown names need Python 3.14",
)


class Field(Marker):
    """Markers used by these tests."""

    def helper(self) -> None:
        """Be a real attribute that must not count as a child marker."""


class Other(Marker):
    """An unrelated marker class."""


class Closed(Marker, paths=("body.path",)):
    """A marker class with declared paths."""


required = Field("required")
body = Field("body")
closed_body = Closed("body")
ModuleAlias = "Annotated[int, required]"

type Required[T] = Annotated[T, required]


class Model:
    """An owner without attributes."""


def found(annotation: object, target: object = required) -> bool:
    """Search from the plain owner."""
    return has_metadata(annotation, target, Model)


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
        "Annotated[int, Unimported.required]",
    ],
)
def test_does_not_find_marker(annotation: object) -> None:
    """Other classes, plain strings and opaque expressions do not match."""
    assert not found(annotation)


def test_finds_alias() -> None:
    """A PEP 695 alias can be the target."""
    assert found(Required[int], Required)
    assert found("list[Required[int]]", Required)


def test_unimported_marker_class_is_not_found() -> None:
    """Names are resolved from the owner only; there is no global registry."""

    class Local(Marker):
        pass

    assert not found("Annotated[int, Local.a]", Local.a)


@needs_lazy_annotations
def test_searches_forward_references_from_annotationlib() -> None:
    """Annotations with unknown names can still be searched."""
    from annotationlib import Format, get_annotations

    class Record:
        value: Annotated[Undefined, required]  # noqa: F821
        other: list[Undefined]  # noqa: F821

    annotations = get_annotations(Record, format=Format.FORWARDREF)
    assert has_metadata(annotations["value"], required, Record)
    assert not has_metadata(annotations["other"], required, Record)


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

    assert not has_metadata(name, required, Defaults)
    assert not has_metadata(f"Defaults.{name}", required, Model)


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
    assert has_metadata("Annotated[int, local]", Base.local, Child)
    assert found("Annotated[int, Child.local]", Base.local)


def test_module_name_wins_over_inherited_attribute() -> None:
    """An inherited attribute does not hide a module-level name."""
    assert has_metadata("Annotated[int, required]", required, Child)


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

    result = has_metadata("Annotated[int, marker]", module.marker, Local)
    assert result is annotated


@pytest.mark.parametrize("base", [object, dict, Marker])
def test_builtins_are_not_resolved_through_bases(base: type) -> None:
    """Inheriting from a type does not bring builtins into scope."""

    class Sub(base):  # type: ignore[misc, valid-type]
        pass

    assert not has_metadata("Annotated[int, str]", str, Sub)


@pytest.mark.parametrize(
    ("annotation", "target"),
    [
        ("Annotated[int, body.path]", body.path),
        ("Annotated[int, body.path.value]", body.path.value),
        ("Annotated[int, Field.body.path]", body.path),
        ("Annotated[int, closed_body.path]", Closed.body.path),
        ("Annotated[int, Closed.body.path]", Closed.body.path),
    ],
)
def test_finds_dotted_path(annotation: str, target: object) -> None:
    """A path may start from a marker class or a variable."""
    assert found(annotation, target)


@pytest.mark.parametrize(
    ("annotation", "name"),
    [
        ("Annotated[int, body.name]", "body.name"),
        ("Annotated[int, body._hidden]", "body._hidden"),
        ("Annotated[int, body.helper]", "body.helper"),
        ("Annotated[int, body.exists]", "body.exists"),
        ("Annotated[int, Field.body.exists]", "body.exists"),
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
    "annotation",
    [
        "Annotated[int, Closed.bdy]",
        "Annotated[int, Closed.body.pth]",
        "Annotated[int, closed_body.pth]",
    ],
)
@pytest.mark.parametrize("target", [Closed.body, required, object()])
def test_misspelled_path_in_string_raises(
    annotation: str, target: object
) -> None:
    """A typo in a declared class is reported, whatever is searched for."""
    with pytest.raises(UnknownMarkerError):
        found(annotation, target)


@pytest.mark.parametrize(
    "source",
    [
        "list[" * 300 + "int" + "]" * 300,
        "-" * 200_000 + "a",
    ],
    ids=["brackets", "unary"],
)
def test_too_complex_annotation_raises(source: str) -> None:
    """A parser limit is reported instead of looking like no match."""
    with pytest.raises(AnnotationTooComplexError):
        found(source)
    with pytest.raises(AnnotationTooComplexError):
        is_classvar(source, Model)


@pytest.mark.parametrize("error", [RecursionError, MemoryError])
def test_parser_resource_errors_are_reported(
    error: type[BaseException], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Running out of parser resources is not treated as invalid text."""

    def fail(*args: object, **kwargs: object) -> None:
        raise error

    with monkeypatch.context() as patch:
        patch.setattr("ast.parse", fail)
        with pytest.raises(AnnotationTooComplexError):
            # Parsed strings are cached, so each case needs its own.
            found(f"never_parsed_{error.__name__}")


def test_long_attribute_chain() -> None:
    """Whether the parser accepts it depends on the size of the C stack."""
    try:
        result = found("a" + ".a" * 200_000)
    except AnnotationTooComplexError:
        return
    assert result is False


@pytest.mark.parametrize("source", ["a b", "(", "a[", ")", "\x00", ""])
def test_invalid_annotation_is_opaque(source: str) -> None:
    """Text that is not an expression matches nothing."""
    assert not found(source)
    assert not is_classvar(source, Model)


def test_string_inspection_does_not_execute_code() -> None:
    """Calls and descriptors named in a string are never run."""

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

    assert not has_metadata(
        "Annotated[cls.boom(), item.value, list[item.value]]",
        required,
        Owner,
    )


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
        ForwardRef("ClassVar"),
        ForwardRef("ClassVar[int]"),
        ForwardRef("typing.ClassVar[int]"),
    ],
)
def test_is_classvar(annotation: object) -> None:
    """Resolved and stringized ``ClassVar`` are recognized."""
    assert is_classvar(annotation, Model)


@pytest.mark.parametrize(
    "annotation",
    [
        int,
        "int",
        "list[ClassVar[int]]",
        None,
        ForwardRef("int"),
        ForwardRef("list[ClassVar[int]]"),
        ForwardRef("ClassVar[int] | None"),
    ],
)
def test_is_not_classvar(annotation: object) -> None:
    """Only an outer ``ClassVar`` counts."""
    assert not is_classvar(annotation, Model)


@needs_lazy_annotations
def test_is_classvar_without_runtime_import() -> None:
    """``ClassVar`` missing at runtime arrives as a forward reference."""
    from annotationlib import Format, get_annotations

    namespace: dict[str, object] = {"__name__": __name__}
    exec("class Record:\n    value: ClassVar[int]\n", namespace)
    record = namespace["Record"]
    assert isinstance(record, type)
    annotation = get_annotations(record, format=Format.FORWARDREF)["value"]
    assert isinstance(annotation, ForwardRef)
    assert is_classvar(annotation, record)


class Parent:
    """A class with marked and unmarked attributes."""

    local = Field("local")

    first: Annotated[int, required]
    plain: int
    second: "Annotated[int, required]"  # noqa: UP037
    replaced: Annotated[int, required]
    own: "Annotated[int, local]"  # noqa: UP037


class Derived(Parent):
    """A subclass that redeclares attributes and shadows a name."""

    local = "not a marker"

    last: Required[str]
    plain: Annotated[int, required]
    replaced: int


def test_find_fields_keeps_declaration_order() -> None:
    """Base attributes come first; a redeclaration keeps its place."""
    assert find_fields(Parent, required) == [
        "first",
        "second",
        "replaced",
    ]
    assert find_fields(Derived, required) == [
        "first",
        "plain",
        "second",
        "last",
    ]


def test_find_fields_uses_the_declaring_class() -> None:
    """A subclass cannot change what an inherited annotation means."""
    assert find_fields(Derived, Parent.local) == ["own"]


def test_find_fields_accepts_an_alias() -> None:
    """A PEP 695 alias can be the target."""
    assert find_fields(Derived, Required) == ["last"]


def test_find_fields_without_annotations() -> None:
    """A class without annotations has nothing to report."""
    assert find_fields(Model, required) == []


def test_find_fields_does_not_run_strings() -> None:
    """Calls in string annotations are not executed, and text is skipped."""

    class Owner:
        @staticmethod
        def boom() -> None:
            raise AssertionError("function was called")

        call: "Annotated[int, boom()]"  # noqa: UP037
        text: "just a description"  # noqa: F722
        marked: "Annotated[int, required]"  # noqa: UP037

    assert find_fields(Owner, required) == ["marked"]


def test_find_fields_handles_unknown_names_and_classvar() -> None:
    """Forward references are searched and ``ClassVar`` is not filtered."""

    class Owner:
        later: "Annotated[Undefined, required]"  # noqa: F821
        shared: ClassVar[Annotated[int, required]]

    assert find_fields(Owner, required) == [
        "later",
        "shared",
    ]


@needs_lazy_annotations
def test_find_fields_reads_an_unquoted_unknown_name() -> None:
    """Python 3.14 hands an unknown name over as a forward reference."""

    class Owner:
        later: Annotated[Undefined, required]  # noqa: F821

    assert find_fields(Owner, required) == ["later"]


def test_find_fields_reports_a_redeclared_attribute_once() -> None:
    """An attribute marked in both classes is listed one time."""

    class Old:
        first: Annotated[int, required]
        second: Annotated[int, required]

    class New(Old):
        first: Annotated[str, required]

    assert find_fields(New, required) == [
        "first",
        "second",
    ]


def test_find_in_mapping_keeps_the_order_of_the_mapping() -> None:
    """Names are returned as the mapping lists them."""
    annotations = {
        "b": Annotated[int, required],
        "skipped": int,
        "a": "Annotated[int, required]",
    }
    assert find_in_mapping(annotations, required, Model) == [
        "b",
        "a",
    ]


def test_find_in_mapping_reads_strings_with_the_owner() -> None:
    """The owner decides what a name in a string means."""
    annotations = {"x": "Annotated[int, local]"}
    assert find_in_mapping(annotations, Parent.local, Parent)
    assert not find_in_mapping(annotations, Parent.local, Model)


def test_string_path_to_a_metaclass_attribute_matches_nothing() -> None:
    """Live ``Field.mro`` is a method of ``type``, not a marker."""
    assert not has_metadata("Annotated[int, Field.mro]", Field("mro"), Model)
    assert has_metadata("Annotated[int, Field.a.mro]", Field("a.mro"), Model)


class Stateful(Marker, paths=("foo",)):
    """A closed class whose instances carry one more attribute."""

    def __init__(self, name: str, default: int = 0) -> None:
        """Store the extra attribute."""
        super().__init__(name)
        self.default = default


@pytest.mark.parametrize(
    "target", [Stateful("foo"), Other("x"), object()], ids=repr
)
def test_instance_attribute_is_not_a_path_for_any_target(
    target: object,
) -> None:
    """The answer does not depend on what is searched for."""
    assert not has_metadata(
        "Annotated[int, Stateful.foo.default]", target, Model
    )


def test_attributes_of_the_target_do_not_change_matching() -> None:
    """An attribute added to one marker says nothing about other markers."""
    target = Other("a.extra")
    target.extra = 1

    assert has_metadata("Annotated[int, Other.a.extra]", target, Model)


def test_shadowed_annotation_is_not_inspected() -> None:
    """A redeclared attribute hides the errors of the base annotation."""

    class Base:
        x: "Annotated[int, Stateful.typo]"  # noqa: UP037
        y: "Annotated[int, Stateful.foo]"  # noqa: UP037

    class Derived(Base):
        x: int

    assert find_fields(Derived, Stateful("foo")) == ["y"]
    with pytest.raises(UnknownMarkerError):
        find_fields(Base, Stateful("foo"))
