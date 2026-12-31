"""Find metadata in annotations without evaluating annotation strings."""

from magic_marker.introspection import (
    AnnotationTooComplexError,
    find_meta_annotation_in_class_attributes,
    is_classvar,
    meta_annotation_exists,
)
from magic_marker.marker import Marker, UnknownMarkerError

__all__ = [
    "AnnotationTooComplexError",
    "Marker",
    "UnknownMarkerError",
    "find_meta_annotation_in_class_attributes",
    "is_classvar",
    "meta_annotation_exists",
]
