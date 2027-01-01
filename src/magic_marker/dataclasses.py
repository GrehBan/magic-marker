"""Search the fields of dataclasses."""

from __future__ import annotations

from dataclasses import fields
from typing import TYPE_CHECKING

from magic_marker.introspection import (
    AnnotatedField,
    check_class,
    read_fields,
    search_fields,
)

if TYPE_CHECKING:
    from _typeshed import DataclassInstance


def get_field_annotations(
    cls: type[DataclassInstance],
) -> dict[str, object]:
    """Return the annotations that ``find_fields`` searches.

    Args:
        cls: Dataclass whose fields are read.

    Returns:
        Annotations by field name, in the same order.

    Raises:
        TypeError: ``cls`` is not a dataclass.
    """
    check_class(cls)
    return {field.name: field.type for field in fields(cls)}


def find_fields(
    cls: type[DataclassInstance],
    target: object,
    *,
    shallow: bool = False,
    strict: bool = False,
) -> list[str]:
    """Find the fields of a dataclass that carry metadata.

    ``ClassVar`` and ``InitVar`` attributes are not fields. Each annotation
    is searched with the class that declares the field as the owner. String
    annotations are not evaluated.

    Args:
        cls: Dataclass whose fields are searched.
        target: Metadata or alias to find.
        shallow: Stay out of containers, as in ``has_metadata``.
        strict: Report what was not read, as in ``has_metadata``.

    Returns:
        Field names in the order of ``dataclasses.fields``.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: ``cls`` is not a dataclass, or a string calls a marker
            with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
        UnresolvedAnnotationError: See ``strict``.
    """
    return search_fields(_fields(cls), target, shallow, strict)


def get_field_metadata(
    cls: type[DataclassInstance],
    *,
    shallow: bool = False,
    strict: bool = False,
) -> dict[str, tuple[object, ...]]:
    """Return the metadata of every field of a dataclass.

    Args:
        cls: Dataclass whose fields are read.
        shallow: Stay out of containers, as in ``has_metadata``.
        strict: Report what was not read, as in ``get_metadata``.

    Returns:
        Metadata by field name, as ``get_metadata`` returns it.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: ``cls`` is not a dataclass, or a string calls a marker
            with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
        UnresolvedAnnotationError: See ``strict``.
    """
    return read_fields(_fields(cls), shallow, strict)


def _fields(cls: type[DataclassInstance]) -> list[AnnotatedField]:
    """List each field with its annotation and the class declaring it."""
    check_class(cls)
    # Subclasses share the ``Field`` objects of their bases, so the first
    # class in reverse MRO order that holds an object declared the field.
    owners: dict[int, type] = {}
    for base in reversed(cls.__mro__):
        for field in vars(base).get("__dataclass_fields__", {}).values():
            owners.setdefault(id(field), base)
    return [(f.name, f.type, owners[id(f)]) for f in fields(cls)]
