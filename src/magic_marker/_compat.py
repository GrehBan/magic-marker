"""Read class annotations on Python 3.13 and on later versions.

Python 3.14 evaluates annotations lazily and can return unknown names as
forward references. Before that, annotations are evaluated when the class is
defined, so reading them needs no special format.
"""

import sys
from collections.abc import Mapping
from typing import TypeAliasType

if sys.version_info >= (3, 14):
    from annotationlib import (
        Format,
        call_evaluate_function,
        get_annotate_from_class_namespace,
        get_annotations,
    )

    def class_annotations(cls: type) -> Mapping[str, object]:
        """Return the annotations that one class declares."""
        return get_annotations(cls, format=Format.FORWARDREF)

    def has_lazy_annotations(namespace: Mapping[str, object]) -> bool:
        """Check a class dictionary for not yet evaluated annotations."""
        return get_annotate_from_class_namespace(namespace) is not None

    def partial_alias_value(alias: TypeAliasType) -> object:
        """Evaluate an alias with forward references for unknown names."""
        return call_evaluate_function(
            alias.evaluate_value, Format.FORWARDREF, owner=alias
        )

else:
    from inspect import get_annotations

    def class_annotations(cls: type) -> Mapping[str, object]:
        """Return the annotations that one class declares."""
        return get_annotations(cls)

    def has_lazy_annotations(namespace: Mapping[str, object]) -> bool:
        """Report that annotations are never lazy on this version."""
        return False

    def partial_alias_value(alias: TypeAliasType) -> object:
        """Raise ``NameError``: there is no partial value here."""
        return alias.__value__
