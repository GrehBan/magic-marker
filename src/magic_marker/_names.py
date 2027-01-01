"""Parse annotation strings and look up the names in them.

Nothing here evaluates a string or runs a descriptor: names are read only from
the dictionaries of classes and modules.
"""

import ast
import builtins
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
BUILTINS: Mapping[str, object] = vars(builtins)


class AnnotationTooComplexError(ValueError):
    """Raised when a string annotation is too deeply nested to read."""


class UnresolvedAnnotationError(LookupError):
    """Raised by a strict search that could not read a part of an annotation.

    Attributes:
        parts: The source of each part that was not read.
        field: The class and the attribute, if the search knows them.
    """

    def __init__(self, parts: tuple[str, ...], field: str = "") -> None:
        """Name the parts and the field in the message."""
        super().__init__(parts, field)
        self.parts = parts
        self.field = field

    def __str__(self) -> str:
        """Return a message for people."""
        place = f"{self.field}: " if self.field else ""
        return f"{place}cannot resolve {', '.join(map(repr, self.parts))}"


@lru_cache(maxsize=512)
def parse(source: str) -> ast.expr | None:
    """Parse an annotation, ``None`` if it is not an expression.

    The trees are shared and read-only. Never cache owners, resolved names or
    matches with them.
    """
    # ``*args: *Ts`` has an annotation that is no expression by itself.
    source = source.strip().removeprefix("*").lstrip()
    try:
        return ast.parse(source, mode="eval").body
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


def check_class(cls: object) -> None:
    """Raise ``TypeError`` for an instance, whose class may be meant."""
    if not isinstance(cls, type):
        raise TypeError(f"expected a class, got {cls!r}")


_EMPTY: Mapping[str, object] = {}


class Namespace:
    """Find names as the body of a class sees them.

    The namespace of the class, its type parameters and its module come first,
    then inherited attributes. The module of a base class is used only if that
    base has annotations.
    """

    __slots__ = ("_bases", "_module", "_names", "_parameters", "owner")

    def __init__(self, owner: type) -> None:
        """Look at ``owner`` and its bases only when names need it."""
        self.owner = owner
        self._names: Mapping[str, object] | None = None
        self._bases: list[tuple[Mapping[str, object], bool]] | None = None

    @property
    def module(self) -> str | None:
        """Return the name of the module that the owner is defined in."""
        return getattr(self.owner, "__module__", None)

    def find(self, name: str) -> object:
        """Return what evaluating the name would give, or ``MISSING``."""
        names = self._names
        if names is None:
            names = self._read_owner()
        if name in names:
            return names[name]
        if name in self._parameters:
            return self._parameters[name]
        if name in self._module:
            return self._module[name]
        if self._bases is None:
            self._bases = self._read_bases()
        for names, _ in self._bases:
            if name in names:
                return names[name]
        return BUILTINS.get(name, MISSING)

    def lookup(self, name: str) -> tuple[object, bool]:
        """Return a value or ``MISSING``, and whether a module holds it.

        This is ``find`` without the builtins. Both are called for each name.
        """
        names = self._names
        if names is None:
            names = self._read_owner()
        if name in names:
            return names[name], False
        if name in self._parameters:
            return self._parameters[name], True
        if name in self._module:
            return self._module[name], True
        if self._bases is None:
            self._bases = self._read_bases()
        for names, in_module in self._bases:
            if name in names:
                return names[name], in_module
        return MISSING, False

    def _read_owner(self) -> Mapping[str, object]:
        """Read the dictionaries of the owner and of its module."""
        owner = self.owner
        if not isinstance(owner, type):
            check_class(owner)
        names = self._names = owner.__dict__
        self._parameters = _EMPTY
        if "__type_params__" in names:
            parameters = names["__type_params__"]
            if isinstance(parameters, tuple):
                self._parameters = {p.__name__: p for p in parameters}
        module = sys.modules.get(owner.__module__)
        self._module = _EMPTY if module is None else module.__dict__
        return names

    def _read_bases(self) -> list[tuple[Mapping[str, object], bool]]:
        """List the dictionaries of the base classes, each module once.

        Each comes with whether it is that of a module.
        """
        found: list[tuple[Mapping[str, object], bool]] = []
        modules = {self.owner.__module__}
        # ``object`` is skipped so that builtins are never found through it.
        for cls in self.owner.__mro__[1:-1]:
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


class ModuleNamespace:
    """Find names in one module only, where a text says it belongs."""

    __slots__ = ("_names", "module")

    def __init__(self, module: str | None) -> None:
        """Read nothing from a module that is not loaded."""
        self.module = module
        loaded = sys.modules.get(module) if module else None
        self._names = _EMPTY if loaded is None else vars(loaded)

    def lookup(self, name: str) -> tuple[object, bool]:
        """Return a value or ``MISSING``, and whether a module holds it."""
        return self._names.get(name, MISSING), True

    def find(self, name: str) -> object:
        """Return what evaluating the name would give, or ``MISSING``."""
        if name in self._names:
            return self._names[name]
        return BUILTINS.get(name, MISSING)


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
