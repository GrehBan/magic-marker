"""Parse annotation strings and look up the names in them.

Nothing here evaluates a string or runs a descriptor: names are read only from
the dictionaries of classes and modules.
"""

import ast
import sys
from collections.abc import Mapping
from functools import lru_cache
from types import ModuleType
from typing import Final

from magic_marker._compat import has_lazy_annotations


class _Missing:
    """The type of ``MISSING``."""

    def __repr__(self) -> str:
        """Return the sentinel name."""
        return "MISSING"


# A plain object, because the ``sentinel`` builtin needs Python 3.15.
MISSING: Final = _Missing()


class AnnotationTooComplexError(ValueError):
    """Raised when a string annotation is too deeply nested to read."""


@lru_cache(maxsize=512)
def parse(source: str) -> ast.expr | None:
    """Parse an annotation, ``None`` if it is not an expression.

    The trees are shared and read-only. Never cache owners, resolved names or
    matches with them.
    """
    try:
        return ast.parse(source.strip(), mode="eval").body
    except (RecursionError, MemoryError) as error:
        raise AnnotationTooComplexError(str(error)) from error
    except SyntaxError as error:
        # The tokenizer reports excessive bracket depth as a syntax error.
        if str(error.msg).startswith("too many nested"):
            raise AnnotationTooComplexError(error.msg) from error
        return None
    except ValueError:
        return None


def name_parts(node: ast.AST) -> list[str] | None:
    """Split a dotted name, ``None`` for any other expression."""
    if isinstance(node, ast.Name):
        return [node.id]
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    parts.reverse()
    return parts


_EMPTY: Mapping[str, object] = {}


class Namespace:
    """Find names as the body of a class sees them.

    The namespace of the class and its module come first, then inherited
    attributes. The module of a base class is used only if that base has
    annotations.
    """

    __slots__ = ("_bases", "_module", "_names", "_owner")

    def __init__(self, owner: type) -> None:
        """Look at ``owner`` and its bases only when names need it."""
        self._owner = owner
        self._names: Mapping[str, object] | None = None
        self._module = _EMPTY
        self._bases: list[tuple[Mapping[str, object], bool]] | None = None

    def lookup(self, name: str) -> tuple[object, bool]:
        """Return a value or ``MISSING``, and whether a module holds it."""
        if self._names is None:
            owner = self._owner
            self._names = vars(owner)
            module = sys.modules.get(owner.__module__)
            self._module = _EMPTY if module is None else vars(module)
        if name in self._names:
            return self._names[name], False
        if name in self._module:
            return self._module[name], True
        if self._bases is None:
            self._bases = self._read_bases()
        for names, in_module in self._bases:
            if name in names:
                return names[name], in_module
        return MISSING, False

    def _read_bases(self) -> list[tuple[Mapping[str, object], bool]]:
        """List the dictionaries of the base classes, each module once.

        Each comes with whether it is that of a module.
        """
        found: list[tuple[Mapping[str, object], bool]] = []
        modules = {self._owner.__module__}
        # ``object`` is skipped so that builtins are never found through it.
        for cls in self._owner.__mro__[1:-1]:
            names = vars(cls)
            found.append((names, False))
            if cls.__module__ not in modules and (
                "__annotations__" in names or has_lazy_annotations(names)
            ):
                modules.add(cls.__module__)
                module = sys.modules.get(cls.__module__)
                if module is not None:
                    found.append((vars(module), True))
        return found


def member(container: object, name: str) -> tuple[object, bool]:
    """Read an attribute of a module or a class, like ``Namespace.lookup``."""
    if isinstance(container, ModuleType):
        return vars(container).get(name, MISSING), True
    if isinstance(container, type):
        return class_member(container, name), False
    return MISSING, False


def class_member(cls: type, name: str) -> object:
    """Read an attribute of a class without running descriptors."""
    for base in cls.__mro__:
        if name in base.__dict__:
            # Every class has the attributes of ``object``: they say nothing.
            if base is object and cls is not object:
                break
            return base.__dict__[name]
    return MISSING
