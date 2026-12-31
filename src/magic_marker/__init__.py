"""Find metadata in annotations without evaluating annotation strings."""

from magic_marker.introspection import (
    AnnotationTooComplexError,
    is_classvar,
    meta_annotation_exists,
)
from magic_marker.marker import Marker, UnknownMarkerError

__all__ = [
    "AnnotationTooComplexError",
    "Marker",
    "UnknownMarkerError",
    "is_classvar",
    "meta_annotation_exists",
]
