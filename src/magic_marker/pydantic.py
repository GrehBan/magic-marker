"""Search the fields of pydantic models, without depending on pydantic."""

from collections.abc import Mapping
from typing import Any, ClassVar, Protocol, runtime_checkable

from magic_marker.introspection import find_meta_annotation_in_mapping


@runtime_checkable
class IPydanticModel(Protocol):
    """The part of a pydantic model class that the search reads.

    ``__pydantic_fields__`` is the dictionary behind ``model_fields``. Type
    checkers see ``model_fields`` as a read-only descriptor, which a protocol
    member cannot match.
    """

    __pydantic_fields__: ClassVar[dict[str, Any]]


@runtime_checkable
class IField(Protocol):
    """The part of a pydantic field that the search reads."""

    def rebuild_annotation(self) -> Any:
        """Return the annotation together with its metadata."""
        ...


def get_field_annotations(
    cls: type[IPydanticModel],
) -> dict[str, object]:
    """Return the annotations that pydantic collected for a model."""
    fields: Mapping[str, IField] = cls.__pydantic_fields__
    return {name: field.rebuild_annotation() for name, field in fields.items()}


def find_meta_annotation_in_pydantic_attributes(
    meta_annotation: object, owner: type[IPydanticModel]
) -> list[str]:
    """Find the fields of a pydantic model that carry metadata.

    Args:
        meta_annotation: Metadata or alias to find.
        owner: Model class whose fields are searched.

    Returns:
        Field names in the order of ``model_fields``.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return find_meta_annotation_in_mapping(
        meta_annotation,
        get_field_annotations(owner),
        owner,
    )
