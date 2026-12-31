"""Search the fields of pydantic models, without depending on pydantic."""

from collections.abc import Mapping
from typing import Any, ClassVar, Protocol, runtime_checkable

from magic_marker.introspection import declarations, has_metadata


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


def find_fields(cls: type[PydanticModel], target: object) -> list[str]:
    """Find the fields of a pydantic model that carry metadata.

    Each annotation is searched with the class that declares the field as the
    owner, which matters for an annotation that pydantic left unresolved.

    Args:
        cls: Model class whose fields are searched.
        target: Metadata or alias to find.

    Returns:
        Field names in the order of ``model_fields``.

    Raises:
        TypeError: ``cls`` is not a pydantic model.
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    annotations = get_field_annotations(cls)
    declared = declarations(cls)
    return [
        name
        for name, annotation in annotations.items()
        if has_metadata(annotation, target, declared.get(name, (None, cls))[1])
    ]
