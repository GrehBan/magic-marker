"""Search the fields of pydantic models, without depending on pydantic."""

from collections.abc import Iterator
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

from magic_marker._compat import class_annotations
from magic_marker._expression import is_same_metadata
from magic_marker._names import check_class
from magic_marker._walk import Parts
from magic_marker.introspection import (
    AnnotatedField,
    get_metadata,
    has_unbound_names,
    read_fields,
    search_fields,
    unread_fields,
)
from magic_marker.marker import Marker, MarkerMeta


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
    """Return the annotations that ``find_fields`` searches.

    Args:
        cls: Model class whose fields are read.

    Returns:
        Annotations by field name, in the same order.

    Raises:
        TypeError: ``cls`` is not a pydantic model.
    """
    found = _fields(cls, rebuild=True)
    return {name: annotation for name, annotation, _ in found}


def find_fields(
    cls: type[PydanticModel],
    target: object,
    *,
    shallow: bool = False,
    strict: bool = False,
) -> list[str]:
    """Find the fields of a pydantic model that carry metadata.

    Each annotation is searched with the class that declares the field as the
    owner. A field that its declaring class could not resolve keeps the
    meaning it has there, even if pydantic resolved it for a subclass.

    Args:
        cls: Model class whose fields are searched.
        target: Metadata or alias to find.
        shallow: Stay out of containers, as in ``has_metadata``.
        strict: Report what was not read, as in ``has_metadata``.

    Returns:
        Field names in the order of ``model_fields``.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: ``cls`` is not a pydantic model, or a string calls a marker
            with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
        UnresolvedAnnotationError: See ``strict``.
    """
    return search_fields(_fields(cls), target, shallow, strict)


def find_unresolved(
    cls: type[PydanticModel], *, shallow: bool = False
) -> dict[str, tuple[str, ...]]:
    """Find what a search cannot read in the fields of a pydantic model.

    Args:
        cls: Model class whose fields are read.
        shallow: Stay out of containers, as in ``has_metadata``.

    Returns:
        The source of the unread parts by field name, without the fields that
        were read completely.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: ``cls`` is not a pydantic model, or a string calls a marker
            with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return unread_fields(_fields(cls), shallow)


def get_field_metadata(
    cls: type[PydanticModel],
    *,
    shallow: bool = False,
    strict: bool = False,
) -> dict[str, tuple[object, ...]]:
    """Return the metadata of every field of a pydantic model.

    It includes the constraints that pydantic itself puts in ``Annotated``.

    Args:
        cls: Model class whose fields are read.
        shallow: Stay out of containers, as in ``has_metadata``.
        strict: Report what was not read, as in ``get_metadata``.

    Returns:
        Metadata by field name, as ``get_metadata`` returns it.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: ``cls`` is not a pydantic model, or a string calls a marker
            with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
        UnresolvedAnnotationError: See ``strict``.
    """
    return read_fields(_fields(cls), shallow, strict)


def _fields(
    cls: type[PydanticModel], *, rebuild: bool = False
) -> Iterator[AnnotatedField]:
    """Yield each field with its annotation and the class declaring it.

    Pydantic keeps the metadata of a field apart. A search reads both parts,
    and only with ``rebuild`` they are put together again.
    """
    check_class(cls)
    fields: dict[str, PydanticField] | None = getattr(
        cls, "__pydantic_fields__", None
    )
    if fields is None:
        raise TypeError(f"{cls.__name__} is not a pydantic model")
    inherited = fields.keys() - class_annotations(cls).keys()
    declared = _find_declared(cls, inherited) if inherited else {}
    for name, field in fields.items():
        annotation: object = field.annotation
        if field.metadata:
            annotation = (
                field.rebuild_annotation()
                if rebuild
                else Parts(annotation, field.metadata)
            )
        owner: type = cls
        if name in declared:
            raw, owner = declared[name]
            annotation = _as_declared(name, raw, owner, field, annotation)
        yield name, annotation, owner


def _find_declared(
    cls: type, names: set[str]
) -> dict[str, tuple[object, type]]:
    """Return the annotations of inherited fields and their classes."""
    declared: dict[str, tuple[object, type]] = {}
    missing = set(names)
    for base in cls.__mro__[1:-1]:
        if not missing:
            break
        annotations = class_annotations(base)
        for name in missing & annotations.keys():
            declared[name] = annotations[name], base
        missing -= annotations.keys()
    return declared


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
        if own.annotation is field.annotation:
            return annotation
        # ``owner`` is a model, so it knows what it could not resolve.
        unresolved = bool(_forward_texts(own.annotation))
        return own.rebuild_annotation() if unresolved else annotation
    if not any(has_unbound_names(s, owner) for s in _forward_texts(raw)):
        return annotation
    # A mixin outside pydantic: keep the constraints pydantic collected.
    # Markers may be those of the subclass, and ``raw`` tells the rest.
    read = get_metadata(raw, owner, shallow=True)
    kept = [
        item
        for item in field.metadata
        if not isinstance(item, (Marker, MarkerMeta))
        and not any(is_same_metadata(item, known) for known in read)
    ]
    return Annotated[raw, *kept] if kept else raw


def _forward_texts(annotation: object) -> list[str]:
    """List the strings that stand for types in an annotation."""
    texts: list[str] = []
    stack = [annotation]
    # Equal parts are one object, which nesting would multiply.
    seen: set[int] = set()
    while stack:
        part = stack.pop()
        if isinstance(part, str):
            texts.append(part)
        elif isinstance(part, ForwardRef):
            texts.append(part.__forward_arg__)
        elif isinstance(part, list):
            # The parameters of a ``Callable``.
            stack += part
        elif (origin := get_origin(part)) not in (None, Literal):
            if id(part) not in seen:
                seen.add(id(part))
                arguments = get_args(part)
                stack += arguments[:1] if origin is Annotated else arguments
    return texts
