"""Find metadata in annotations without evaluating annotation strings."""

from magic_marker.introspection import (
    AnnotationTooComplexError,
    UnresolvedAnnotationError,
    find_fields,
    find_in_mapping,
    find_unresolved,
    get_field_annotations,
    get_field_metadata,
    get_metadata,
    has_metadata,
    is_classvar,
)
from magic_marker.marker import Marker, UnknownMarkerError

M = Marker

__all__ = [
    # Markers
    "Marker",
    "M",
    # Search: one annotation, a mapping of them, a class
    "has_metadata",
    "find_in_mapping",
    "find_fields",
    "find_unresolved",
    "is_classvar",
    # Extraction: one annotation, a class
    "get_metadata",
    "get_field_metadata",
    "get_field_annotations",
    # Errors
    "UnknownMarkerError",
    "AnnotationTooComplexError",
    "UnresolvedAnnotationError",
]
