"""Search the fields of pydantic models, without depending on pydantic."""

from collections.abc import Iterator, Mapping
from typing import (
    Annotated,
    Any,
    ClassVar,
    ForwardRef,
    Literal,
    Protocol,
    get_args,
    get_origin,
    runtime_checkable,
)

from magic_marker.introspection import (
    declarations,
    get_metadata,
    has_metadata,
    has_unbound_names,
)
from magic_marker.marker import Marker


@runtime_checkable
class PydanticModel(Protocol):
    """The part of a pydantic model class that the search reads.

    ``__pydantic_fields__`` is the dictionary behind ``model_fields``. Type
    checkers see ``model_fields`` as a read-only descriptor, which a protocol
    member cannot match.
    """

    __pydantic_fields__: ClassVar[dict[str, Any]]


@runtime_checkable
class PydanticField(Protocol):
    """The part of a pydantic field that the search reads."""

    annotation: Any
    metadata: list[Any]

    def rebuild_annotation(self) -> Any:
        """Return the annotation together with its metadata."""
        ...


def get_field_annotations(
    cls: type[PydanticModel],
) -> dict[str, object]:
    """Return the annotations that pydantic collected for a model.

    Raises:
        TypeError: ``cls`` is not a pydantic model.
    """
    fields: Mapping[str, PydanticField] | None = getattr(
        cls, "__pydantic_fields__", None
    )
    if fields is None:
        raise TypeError(f"{cls.__name__} is not a pydantic model")
    return {name: field.rebuild_annotation() for name, field in fields.items()}


def find_fields(
    cls: type[PydanticModel], target: object, *, shallow: bool = False
) -> list[str]:
    """Find the fields of a pydantic model that carry metadata.

    Each annotation is searched with the class that declares the field as the
    owner. A field that its declaring class could not resolve keeps the
    meaning it has there, even if pydantic resolved it for a subclass.

    Args:
        cls: Model class whose fields are searched.
        target: Metadata or alias to find.
        shallow: Stay out of containers, as in ``has_metadata``.

    Returns:
        Field names in the order of ``model_fields``.

    Raises:
        TypeError: ``cls`` is not a pydantic model.
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return [
        name
        for name, annotation, owner in _fields(cls)
        if has_metadata(annotation, target, owner, shallow=shallow)
    ]


def get_field_metadata(
    cls: type[PydanticModel], *, shallow: bool = False
) -> dict[str, tuple[object, ...]]:
    """Return the metadata of every field of a pydantic model.

    It includes the constraints that pydantic itself puts in ``Annotated``.

    Args:
        cls: Model class whose fields are read.
        shallow: Stay out of containers, as in ``has_metadata``.

    Returns:
        Metadata by field name, as ``get_metadata`` returns it.

    Raises:
        TypeError: ``cls`` is not a pydantic model.
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return {
        name: get_metadata(annotation, owner, shallow=shallow)
        for name, annotation, owner in _fields(cls)
    }


def _fields(
    cls: type[PydanticModel],
) -> Iterator[tuple[str, object, type]]:
    """Yield each field with its annotation and the class declaring it."""
    annotations = get_field_annotations(cls)
    declared = declarations(cls)
    for name, annotation in annotations.items():
        raw, owner = declared.get(name, (None, cls))
        if owner is not cls:
            field: PydanticField = cls.__pydantic_fields__[name]
            annotation = _as_declared(name, raw, owner, field, annotation)
        yield name, annotation, owner


def _as_declared(
    name: str,
    raw: object,
    owner: type,
    field: PydanticField,
    annotation: object,
) -> object:
    """Return the annotation of an inherited field as ``owner`` means it.

    Pydantic evaluates a name that ``owner`` lacks with the names of the
    subclass, which would bring in the metadata of the subclass too.
    """
    own = vars(owner).get("__pydantic_fields__", {}).get(name)
    if own is not None:
        # ``owner`` is a model, so it knows what it could not resolve.
        unresolved = any(True for _ in _forward_texts(own.annotation))
        return own.rebuild_annotation() if unresolved else annotation
    if not any(has_unbound_names(s, owner) for s in _forward_texts(raw)):
        return annotation
    # A mixin outside pydantic: keep the constraints pydantic collected.
    kept = [m for m in field.metadata if not isinstance(m, Marker)]
    return Annotated[raw, *kept] if kept else raw


def _forward_texts(annotation: object) -> Iterator[str]:
    """Yield the strings that stand for types in an annotation."""
    if isinstance(annotation, str):
        yield annotation
    elif isinstance(annotation, ForwardRef):
        yield annotation.__forward_arg__
    elif (origin := get_origin(annotation)) is not Literal:
        args = get_args(annotation)
        for arg in args[:1] if origin is Annotated else args:
            yield from _forward_texts(arg)
