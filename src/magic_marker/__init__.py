"""Public package for magic-marker annotation introspection."""

from magic_marker._sentinel import MISSING
from magic_marker.introspection import (
    AnnotationTooComplexError,
    annotation_names,
    declared_annotations,
    is_classvar,
    iter_annotation_refs,
    meta_annotation_exists,
    resolve_qualified_name,
    string_annotation_head,
)
from magic_marker.marker import (
    Marker,
    MarkerMeta,
    MarkerRegistry,
    marker_qualname,
)

__all__ = [
    "MISSING",
    "AnnotationTooComplexError",
    "Marker",
    "MarkerMeta",
    "MarkerRegistry",
    "annotation_names",
    "declared_annotations",
    "is_classvar",
    "iter_annotation_refs",
    "marker_qualname",
    "meta_annotation_exists",
    "resolve_qualified_name",
    "string_annotation_head",
]
