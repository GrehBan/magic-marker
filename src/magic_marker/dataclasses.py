"""Search the fields of dataclasses."""

from __future__ import annotations

from dataclasses import Field, fields
from typing import TYPE_CHECKING, Any

from magic_marker.introspection import get_metadata, has_metadata

if TYPE_CHECKING:
    from _typeshed import DataclassInstance


def get_field_annotations(
    cls: type[DataclassInstance],
) -> dict[str, object]:
    """Return the annotations that a dataclass collected for its fields."""
    return {field.name: field.type for field in fields(cls)}


def find_fields(
    cls: type[DataclassInstance], target: object, *, shallow: bool = False
) -> list[str]:
    """Find the fields of a dataclass that carry metadata.

    ``ClassVar`` and ``InitVar`` attributes are not fields. Each annotation
    is searched with the class that declares the field as the owner. String
    annotations are not evaluated.

    Args:
        cls: Dataclass whose fields are searched.
        target: Metadata or alias to find.
        shallow: Stay out of containers, as in ``has_metadata``.

    Returns:
        Field names in the order of ``dataclasses.fields``.

    Raises:
        TypeError: ``cls`` is not a dataclass.
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return [
        field.name
        for field in fields(cls)
        if has_metadata(
            field.type,
            target,
            _declaring_class(cls, field),
            shallow=shallow,
        )
    ]


def get_field_metadata(
    cls: type[DataclassInstance], *, shallow: bool = False
) -> dict[str, tuple[object, ...]]:
    """Return the metadata of every field of a dataclass.

    Args:
        cls: Dataclass whose fields are read.
        shallow: Stay out of containers, as in ``has_metadata``.

    Returns:
        Metadata by field name, as ``get_metadata`` returns it.

    Raises:
        TypeError: ``cls`` is not a dataclass.
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return {
        field.name: get_metadata(
            field.type, _declaring_class(cls, field), shallow=shallow
        )
        for field in fields(cls)
    }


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
