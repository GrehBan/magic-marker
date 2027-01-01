"""Tests for annotation inspection."""

import builtins
import sys
from types import ModuleType
from typing import Annotated, Any, ClassVar, ForwardRef, Literal, TypeVar

import pytest

import magic_marker
import magic_marker.dataclasses
import magic_marker.pydantic
from magic_marker import (
    AnnotationTooComplexError,
    Marker,
    UnknownMarkerError,
    find_fields,
    find_in_mapping,
    get_field_annotations,
    get_field_metadata,
    get_metadata,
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
def test_builtins_come_last(
    monkeypatch: pytest.MonkeyPatch, base: type
) -> None:
    """They are found as in live code, whatever the class inherits from."""

    class Sub(base):  # type: ignore[misc, valid-type]
        pass

    assert has_metadata("Annotated[int, str]", str, Sub)
    monkeypatch.setitem(globals(), "str", body)
    assert not has_metadata("Annotated[int, str]", builtins.str, Sub)
    assert has_metadata("Annotated[int, str]", body, Sub)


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
        ("Annotated[int, body._hidden]", "body._hidden"),
        ("Annotated[int, body.helper]", "body.helper"),
        ("Annotated[int, body.exists]", "body.exists"),
        ("Annotated[int, Field.body.exists]", "body.exists"),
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
            found(f"Annotated[int, never_parsed_{error.__name__}]")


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
    # Markers are immutable, so this takes the way around.
    object.__setattr__(target, "extra", 1)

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


@pytest.mark.parametrize("path", ["name", "body.name", "body.name.more"])
def test_name_is_an_ordinary_path_segment(path: str) -> None:
    """Live access and strings agree that ``name`` makes a child marker."""
    live = Field(path)

    assert has_metadata(f"Annotated[int, Field.{path}]", live, Model)
    assert get_metadata(f"Annotated[int, Field.{path}]", Model) == (live,)


class Limited(Marker):
    """A marker class with a field to configure."""

    max_len: int = 0


limited = Limited("title")


@pytest.mark.parametrize(
    "source",
    [
        "Annotated[str, Limited.title(max_len=5)]",
        "Annotated[str, limited(max_len=5)]",
        "Annotated[str, limited(max_len=boom())]",
    ],
)
def test_configured_marker_in_a_string_is_found(source: str) -> None:
    """A search needs the class and path, so the call is not evaluated."""
    assert has_metadata(source, limited, Model)
    assert not has_metadata(source, Limited("other"), Model)
    # Without the value of ``boom()`` there is no object to return.
    known = () if "boom" in source else (limited(max_len=5),)
    assert get_metadata(source, Model) == known


@pytest.mark.parametrize(
    "source",
    [
        "Annotated[int, Limited.title.exists(1)]",
        "Annotated[int, print('x')]",
        "Annotated[int, (lambda: 1)()]",
        "Annotated[int, boom().title()]",
    ],
)
def test_other_calls_in_a_string_match_nothing(source: str) -> None:
    """Only a call of a marker makes a marker."""
    assert not has_metadata(source, limited, Model)
    assert not has_metadata(source, print, Model)
    assert not has_metadata(source, Limited, Model)


class Secret(Marker):
    """A class used as a marker itself."""


class Strong(Secret):
    """A subclass of a class that is used as a marker."""


@pytest.mark.parametrize(
    "annotation",
    [
        Annotated[int, Secret],
        Annotated[int, Secret()],
        list[Annotated[int, Secret]],
        "Annotated[int, Secret]",
        "Annotated[int, Secret()]",
    ],
)
def test_class_finds_only_itself(annotation: object) -> None:
    """Its name says nothing, neither to its parent nor to its subclass."""
    for target in (Secret, Secret()):
        assert has_metadata(annotation, target, Model)
        assert get_metadata(annotation, Model) == (target,)
    for other in (Strong, Marker, Marker("Secret"), Secret("Secret")):
        assert not has_metadata(annotation, other, Model)


@pytest.mark.parametrize(
    "annotation",
    [
        Annotated[int, Marker("Secret")],
        "Annotated[int, Marker.Secret]",
        "Annotated[int, Marker('Secret')]",
        Annotated[int, Secret.a],
        "Annotated[int, Secret.a]",
        Annotated[int, Strong],
    ],
)
def test_class_is_not_found_by_other_markers(annotation: object) -> None:
    """``Secret`` is one marker, not every marker of the class or name."""
    assert not has_metadata(annotation, Secret, Model)


def test_classes_of_the_same_name_do_not_match() -> None:
    """A search tells classes from different modules apart."""
    other = type(Marker)("Secret", (Marker,), {})

    assert not has_metadata(Annotated[int, other], Secret, Model)
    assert has_metadata(Annotated[int, other], other, Model)


def test_marker_itself_matches_by_identity() -> None:
    """``Marker`` may be metadata like any other class."""
    assert has_metadata(Annotated[int, Marker], Marker, Model)
    assert not has_metadata(Annotated[int, Marker], Marker("Marker"), Model)


class Labelled(Marker):
    """A marker class that renames the first parameter."""

    def __init__(self, label: str | None = None, size: int = 0) -> None:
        """Take a field next to the name."""
        super().__init__(label)
        self.size = size


configured_class = Limited(max_len=5)


@pytest.mark.parametrize(
    ("annotation", "target"),
    [
        (Annotated[int, configured_class], Limited),
        ("Annotated[int, configured_class]", Limited),
        ("Annotated[int, Limited(max_len=5)]", Limited),
        ("Annotated[int, Limited(max_len=boom())]", Limited),
        ("Annotated[int, Limited()]", Limited),
        ("Annotated[int, Labelled(size=1)]", Labelled),
    ],
)
def test_configured_class_is_found(annotation: object, target: type) -> None:
    """``Limited(max_len=5)`` is the marker ``Limited`` in every form."""
    assert has_metadata(annotation, target, Model)
    assert not has_metadata(annotation, Marker(target.__name__), Model)
    assert has_metadata(annotation, target(), Model)
    assert not has_metadata(annotation, target("title"), Model)
    assert not has_metadata(annotation, Secret, Model)


@pytest.mark.parametrize(
    "source",
    [
        "Annotated[int, Limited('title')]",
        "Annotated[int, Limited(marker_name='title')]",
        "Annotated[int, Limited(**options)]",
        "Annotated[int, Limited(*options)]",
        "Annotated[int, Limited(NAME)]",
        "Annotated[int, Limited('ti' + 'tle')]",
        "Annotated[int, Labelled(label='title')]",
    ],
)
def test_call_that_may_name_a_marker_is_not_the_class(source: str) -> None:
    """Such a call makes some other marker, and it is not evaluated."""
    for target in (Limited, Labelled, Marker, Marker("Limited")):
        assert not has_metadata(source, target, Model)


def test_configured_class_is_a_target_and_a_root() -> None:
    """It finds its class, and its children are those of the class."""
    assert has_metadata(Annotated[int, Limited], configured_class, Model)
    assert configured_class.title == Limited.title
    source = "Annotated[int, configured_class.title]"
    assert has_metadata(source, Limited.title, Model)
    assert get_metadata(source, Model) == (Limited.title,)


def test_configured_classes_of_the_same_name_do_not_match() -> None:
    """As with the classes themselves."""
    other = type(Marker)("Limited", (Marker,), {"max_len": 0})

    assert not has_metadata(Annotated[int, other()], Limited, Model)
    assert not has_metadata(Annotated[int, other()], Limited(), Model)
    assert other() != Limited()
    assert other() != Limited


class Bare(Marker):
    """A marker class whose constructor names no parameter."""

    def __init__(*args: object, **fields: object) -> None:
        """Pass everything on."""
        Marker.__init__(*args, **fields)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("Limited('title')", Limited.title),
        ("Limited('title', max_len=boom())", Limited.title),
        ("Limited(marker_name='title')", Limited.title),
        ("Limited(max_len=1, marker_name='title')", Limited.title),
        ("Limited('title')(max_len=5)", Limited.title),
        ("Limited('a.b')", Limited.a.b),
        ("Labelled(label='title')", Labelled.title),
        ("Labelled('title', 5)", Labelled.title),
        ("Bare('title')", Bare.title),
        ("Marker('Limited')", Marker.Limited),
        ("Limited(None)", Limited),
        ("Limited(max_len=1)(max_len=2)", Limited),
    ],
)
def test_name_in_a_string_call_is_read(source: str, target: object) -> None:
    """A name written as a plain string needs no evaluation."""
    annotation = f"Annotated[int, {source}]"

    assert has_metadata(annotation, target, Model)
    assert not has_metadata(annotation, Limited.other, Model)
    assert not has_metadata(annotation, Secret, Model)


def test_misspelled_name_in_a_string_call_raises() -> None:
    """A closed class checks the name as it does for a live call."""
    with pytest.raises(UnknownMarkerError, match="does not declare 'typo'"):
        has_metadata("Annotated[int, Closed('typo')]", Closed.body, Model)
    assert has_metadata("Annotated[int, Closed('body')]", Closed.body, Model)


@pytest.mark.parametrize(
    "module", [magic_marker, magic_marker.dataclasses, magic_marker.pydantic]
)
@pytest.mark.parametrize("cls", [Parent(), None, list[int]])
def test_what_is_not_a_class_is_rejected(
    module: ModuleType, cls: object
) -> None:
    """All three modules report it in the same way."""
    with pytest.raises(TypeError, match="expected a class"):
        module.find_fields(cls, required)
    with pytest.raises(TypeError, match="expected a class"):
        module.get_field_metadata(cls)
    with pytest.raises(TypeError, match="expected a class"):
        module.get_field_annotations(cls)
    with pytest.raises(TypeError, match="expected a class"):
        module.find_unresolved(cls)


def test_field_annotations_are_those_that_are_searched() -> None:
    """They come in the same order, and the latest declaration wins."""
    annotations = get_field_annotations(Derived)

    assert list(annotations) == list(get_field_metadata(Derived))
    assert find_in_mapping(annotations, required, Derived) == find_fields(
        Derived, required
    )


def test_class_attribute_with_a_string_is_not_classvar() -> None:
    """A plain value in a class body is a default and not an annotation."""

    class Owner:
        hint = "ClassVar[int]"

    assert not is_classvar("hint", Owner)
    assert not is_classvar("hint[int]", Owner)


def test_self_referring_string_is_not_classvar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Following names ends."""
    monkeypatch.setitem(globals(), "LOOP", "LOOP")
    assert not is_classvar("LOOP", Model)


@pytest.mark.parametrize(
    "annotation",
    [
        "make(Annotated[int, required])",
        "make(item=Annotated[int, required])[int]",
        "Annotated[int, required] if flag else int",
    ],
)
def test_deep_search_enters_any_expression(annotation: str) -> None:
    """What a call makes of its arguments is unknown, and they are read."""
    assert found(annotation)
    assert not has_metadata(annotation, required, Model, shallow=True)


_T = TypeVar("_T")
LOOP_ALIAS = dict[_T, "LOOP_ALIAS[Annotated[_T, required]]"]  # type: ignore


@pytest.mark.parametrize("shallow", [False, True])
def test_recursive_alias_without_type_statement_ends(shallow: bool) -> None:
    """A generic alias may lead back to itself through a string."""
    for annotation in (LOOP_ALIAS, LOOP_ALIAS[int], "LOOP_ALIAS[int]"):
        assert has_metadata(annotation, required, Model, shallow=shallow) is (
            not shallow
        )


def make_reference(source: str, **names: object) -> ForwardRef:
    """Create a reference with names, as Python 3.14 does for lazy ones."""
    reference = ForwardRef(source)
    vars(ForwardRef)["__extra_names__"].__set__(reference, names)
    return reference


@needs_lazy_annotations
def test_forward_reference_to_itself_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A reference with its own names is visited once."""
    reference = make_reference("LOOP | Annotated[int, name]", name=required)
    monkeypatch.setitem(globals(), "LOOP", reference)
    assert get_metadata(reference, Model) == (required,)


class Proxy:
    """Answers every attribute, as the proxies of some libraries do."""

    def __getattr__(self, name: str) -> object:
        """Fail, because reading it would run foreign code."""
        raise AssertionError(f"read {name!r} of a foreign object")


proxy = Proxy()


def test_foreign_object_is_not_asked_for_attributes() -> None:
    """Inspection reads no attribute of an object that it does not know."""

    class Model:
        pass

    for annotation in ("proxy", proxy):
        assert not is_classvar(annotation, Model)
        assert not has_metadata(annotation, Marker("a"), Model)
        assert get_metadata(annotation, Model) == ()


def make_modules(
    monkeypatch: pytest.MonkeyPatch, first: str, second: str
) -> ModuleType:
    """Run two modules, where the second one may import the first."""
    for name, source in (("fake_first", first), ("fake_second", second)):
        module = ModuleType(name)
        monkeypatch.setitem(sys.modules, name, module)
        exec(source, module.__dict__)
    return module


def test_each_field_uses_the_names_of_its_own_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same name may mean different markers in a base and a subclass."""
    module = make_modules(
        monkeypatch,
        "tag = object()\nclass Base:\n    a: 'Annotated[int, tag]'\n",
        "from fake_first import Base\ntag = object()\n"
        "class Child(Base):\n    b: 'Annotated[int, tag]'\n",
    )
    base_tag = vars(sys.modules["fake_first"])["tag"]

    assert find_fields(module.Child, base_tag) == ["a"]
    assert find_fields(module.Child, module.tag) == ["b"]


def test_string_alias_in_the_module_of_a_base_is_followed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A string is a type there, as in the module of the owner."""
    module = make_modules(
        monkeypatch,
        "tag = object()\nAlias = 'Annotated[int, tag]'\n"
        "class Base:\n    a: int\n",
        "from fake_first import Base, tag\nclass Child(Base):\n    pass\n",
    )

    assert has_metadata("Alias", module.tag, module.Child)


def test_class_attribute_wins_over_module_name() -> None:
    """A class body sees its own names before those of the module."""

    class Model:
        required = Field("local")

    assert has_metadata("Annotated[int, required]", Model.required, Model)
    assert not has_metadata("Annotated[int, required]", required, Model)


@needs_lazy_annotations
def test_names_of_a_reference_are_its_own() -> None:
    """Equal texts may stand for different objects."""
    one, two = object(), object()
    references = [
        make_reference("Annotated[int, name]", name=one),
        make_reference("Annotated[int, name]", name=two),
    ]

    assert get_metadata(references, Model) == (one, two)


@needs_lazy_annotations
def test_classvar_is_found_by_the_name_of_a_reference() -> None:
    """``is_classvar`` uses these names too."""
    assert is_classvar(make_reference("name[int]", name=ClassVar), Model)
    assert not is_classvar(make_reference("name[int]"), Model)


@pytest.mark.parametrize("shallow", [False, True])
def test_annotated_without_arguments_is_no_annotation(shallow: bool) -> None:
    """Live code rejects it, and a string says nothing."""
    source = "Annotated[()]"

    assert not has_metadata(source, Field, Model, shallow=shallow)
    assert get_metadata(source, Model, shallow=shallow) == ()
    assert not is_classvar(source, Model)


@pytest.fixture
def typed_dict(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Return a ``TypedDict`` whose module has names of its own."""
    module = ModuleType("fake_typed_dict")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    exec(
        "from typing import Annotated, TypedDict\n"
        "from magic_marker import Marker\n"
        "hidden = Marker('hidden')\n"
        "shadowed = Marker('theirs')\n"
        "class Base(TypedDict):\n"
        "    a: 'Annotated[int, hidden]'\n"
        "    b: list['Annotated[int, hidden]']\n"
        "    c: 'Annotated[int, shadowed]'\n"
        "    d: 'Annotated[int, absent]'\n"
        "    e: 'ClassVar[int]'\n",
        vars(module),
    )
    return module


shadowed = Marker("ours")
absent = Marker("absent")


def test_inherited_typed_dict_keeps_its_names(typed_dict: Any) -> None:
    """Its bases are not in the MRO, but its annotations come from them."""

    class Child(typed_dict.Base):  # type: ignore[misc]
        f: "Annotated[int, shadowed]"  # noqa: UP037

    class Grandchild(Child):
        g: int

    for cls in (Child, Grandchild):
        assert find_fields(cls, typed_dict.hidden) == ["a", "b"]
        assert find_fields(cls, Marker("theirs")) == ["c"]
        assert find_fields(cls, shadowed) == ["f"]
        # The module of the base has no such name, and ours is not meant.
        assert find_fields(cls, absent) == []


def test_forward_reference_names_its_module(typed_dict: Any) -> None:
    """The module that a reference records comes before the owner."""
    reference = typed_dict.Base.__annotations__["c"]

    assert has_metadata(reference, Marker("theirs"), Model)
    assert not has_metadata(reference, shadowed, Model)
    assert is_classvar(typed_dict.Base.__annotations__["e"], Model)


def test_forward_reference_to_an_unloaded_module() -> None:
    """Without the module, the owner is the best guess."""
    reference = ForwardRef("Annotated[int, shadowed]", module="not.loaded")

    assert has_metadata(reference, shadowed, Model)


def test_quotes_in_an_alias_use_the_names_of_its_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The owner may use the same name for another marker."""
    module = make_modules(
        monkeypatch,
        "from typing import Annotated\ntag = object()\n"
        "type Quoted = list['Annotated[int, tag]']\n"
        "type Loop = list['Loop'] | Quoted\n"
        "type Default[X = 'Annotated[int, tag]'] = list[X]\n"
        "type Generic[X] = X | 'Annotated[int, tag]'\n"
        "type Partial = Missing | 'Annotated[int, tag]'\n",
        "from fake_first import *\ntag = object()\n"
        "class Child:\n    a: Quoted\n    b: 'Quoted'\n    c: 'Loop'\n"
        "    d: 'Default[()]'\n    e: 'Generic[int]'\n",
    )
    first_tag = vars(sys.modules["fake_first"])["tag"]

    assert find_fields(module.Child, first_tag) == [*"abcde"]
    assert find_fields(module.Child, module.tag) == []
    assert find_fields(module.Child, first_tag, shallow=True) == ["e"]


@pytest.mark.parametrize(
    "owner",
    [None, 5, sys, test_quotes_in_an_alias_use_the_names_of_its_module],
)
def test_owner_that_is_no_class_is_rejected(owner: Any) -> None:
    """The message says what is wrong instead of naming an attribute."""
    with pytest.raises(TypeError, match="expected a class"):
        has_metadata("Annotated[int, tag]", Marker("a"), owner)
    with pytest.raises(TypeError, match="expected a class"):
        is_classvar("ClassVar[int]", owner)


def test_unpacked_annotation_is_read() -> None:
    """``*args: *tuple[...]`` is no expression without its star."""
    source = "*tuple[Annotated[int, Secret.a], ...]"

    assert has_metadata(source, Secret.a, Model, strict=True)


def test_aliases_of_two_modules_that_quote_each_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Visiting ends, although the names change with each step."""
    module = make_modules(
        monkeypatch,
        "type One = list['Two']\n",
        "from typing import Annotated\nfrom fake_first import One\n"
        "tag = object()\ntype Two = list['One'] | Annotated[int, tag]\n",
    )
    vars(sys.modules["fake_first"])["Two"] = module.Two

    assert has_metadata(module.One, module.tag, Model)
    assert not has_metadata(module.One, Marker("absent"), Model)
