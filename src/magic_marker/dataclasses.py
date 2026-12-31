"""Search the fields of dataclasses."""

from dataclasses import Field, fields
from typing import TYPE_CHECKING, Any

from magic_marker.introspection import meta_annotation_exists

if TYPE_CHECKING:
    from _typeshed import DataclassInstance


def get_field_annotations(
    cls: type[DataclassInstance],
) -> dict[str, object]:
    """Return the annotations that a dataclass collected for its fields."""
    return {field.name: field.type for field in fields(cls)}


def find_meta_annotation_in_dataclass_attributes(
    meta_annotation: object, owner: type[DataclassInstance]
) -> list[str]:
    """Find the fields of a dataclass that carry metadata.

    ``ClassVar`` and ``InitVar`` attributes are not fields. Each annotation
    is searched with the class that declares the field as the owner. String
    annotations are not evaluated.

    Args:
        meta_annotation: Metadata or alias to find.
        owner: Dataclass whose fields are searched.

    Returns:
        Field names in the order of ``dataclasses.fields``.

    Raises:
        TypeError: ``owner`` is not a dataclass.
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return [
        field.name
        for field in fields(owner)
        if meta_annotation_exists(
            field.type, meta_annotation, _declaring_class(owner, field)
        )
    ]


def _declaring_class(cls: type, field: Field[Any]) -> type:
    """Find the class that declared a field.

    Subclasses share the ``Field`` object of their base, so the first class in
    reverse MRO order that holds this very object declared it.
    """
    return next(
        base
        for base in reversed(cls.__mro__)
        if vars(base).get("__dataclass_fields__", {}).get(field.name) is field
    )
