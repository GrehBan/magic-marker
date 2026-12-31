"""Find metadata in annotations without evaluating annotation strings."""

from magic_marker.introspection import (
    AnnotationTooComplexError,
    find_fields,
    find_in_mapping,
    get_field_metadata,
    get_metadata,
    has_metadata,
    is_classvar,
)
from magic_marker.marker import Marker, UnknownMarkerError

__all__ = [
    # Markers
    "Marker",
    # Search: one annotation, a mapping of them, a class
    "has_metadata",
    "find_in_mapping",
    "find_fields",
    "is_classvar",
    # Extraction: one annotation, a class
    "get_metadata",
    "get_field_metadata",
    # Errors
    "UnknownMarkerError",
    "AnnotationTooComplexError",
]
