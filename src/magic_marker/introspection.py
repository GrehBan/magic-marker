"""Search annotations without evaluating annotation strings."""

from __future__ import annotations

import ast
import builtins
import sys
from collections.abc import Iterator, Mapping
from functools import lru_cache
from types import ModuleType, UnionType
from typing import (
    Annotated,
    ClassVar,
    Final,
    ForwardRef,
    Literal,
    NamedTuple,
    NotRequired,
    Optional,
    ReadOnly,
    Required,
    TypeAliasType,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
)

from magic_marker._compat import class_annotations, has_lazy_annotations
from magic_marker._sentinel import MISSING
from magic_marker.marker import Marker

_CLASSVAR_NAMES = frozenset(
    {"ClassVar", "typing.ClassVar", "typing_extensions.ClassVar"}
)
_ANNOTATED_NAMES = frozenset(
    {"Annotated", "typing.Annotated", "typing_extensions.Annotated"}
)
_LITERAL_NAMES = frozenset(
    {"Literal", "typing.Literal", "typing_extensions.Literal"}
)

# Forms that wrap a type without containing it. A shallow search passes
# through them and stops at everything else.
_WRAPPERS: tuple[object, ...] = (
    Union,
    UnionType,
    Optional,
    ClassVar,
    Final,
    Required,
    NotRequired,
    ReadOnly,
)
_WRAPPER_NAMES = frozenset(
    f"{module}{name}"
    for module in ("", "typing.", "typing_extensions.")
    for name in (
        "Union",
        "Optional",
        "ClassVar",
        "Final",
        "Required",
        "NotRequired",
        "ReadOnly",
    )
)


class AnnotationTooComplexError(ValueError):
    """Raised when a string annotation is too deeply nested to parse."""


class _Hit(NamedTuple):
    """Something a walk over an annotation came across.

    ``kind`` is ``"meta"`` for a metadata object, ``"literal"`` for a constant
    written in a string, ``"path"`` for a name that resolves to nothing and
    may be a marker path, and ``"alias"`` for a PEP 695 alias.
    """

    kind: str
    value: object


class _Scope:
    """What a part of an annotation is read with."""

    def __init__(
        self,
        bindings: Mapping[object, tuple[object, _Scope]] | None = None,
        expanding: frozenset[int] = frozenset(),
        names: Mapping[str, object] | None = None,
    ) -> None:
        """Hold type arguments, open aliases and forward reference names."""
        self.bindings = bindings or {}
        self.expanding = expanding
        self.names = names or {}


class _Walk:
    """Visit an annotation from left to right without evaluating strings.

    A shallow walk enters only ``Annotated``, unions, type qualifiers, type
    aliases and forward references. Otherwise every argument is entered.
    """

    def __init__(self, owner: type, shallow: bool) -> None:
        """Read string names as ``owner`` sees them."""
        self.owner = owner
        self.shallow = shallow
        self._stack: list[tuple[object, _Scope]] = []
        # Holds the visited objects too, so that their ids stay unique.
        self._seen: dict[tuple[object, int], tuple[object, _Scope]] = {}

    def __call__(self, annotation: object) -> Iterator[_Hit]:
        """Yield what ``annotation`` contains."""
        self._push(_Scope(), annotation)
        while self._stack:
            item, scope = self._stack.pop()
            if isinstance(item, _Hit):
                yield item
            elif isinstance(item, ast.AST):
                self._node(item, scope)
            else:
                self._object(item, scope)

    def _push(self, scope: _Scope, *items: object) -> None:
        """Schedule items so that they are visited in the given order."""
        self._stack.extend((item, scope) for item in reversed(items))

    def _visited(self, key: object, item: object, scope: _Scope) -> bool:
        """Record an item and report whether it was seen before."""
        full = (key, id(scope))
        if full in self._seen:
            return True
        self._seen[full] = (item, scope)
        return False

    def _object(self, current: object, scope: _Scope) -> None:
        """Visit a live annotation object."""
        if isinstance(current, type) or self._visited(
            id(current), current, scope
        ):
            return
        origin = get_origin(current)
        if origin is Annotated:
            base, *metadata = get_args(current)
            self._push(scope, base, *[_Hit("meta", m) for m in metadata])
        elif origin is not None:
            self._generic(current, origin, scope)
        elif isinstance(current, TypeAliasType):
            self._push(scope, _Hit("alias", current), current.__value__)
        elif isinstance(current, str):
            self._source(current, scope)
        elif isinstance(current, ForwardRef):
            self._forward_ref(current, scope)
        elif isinstance(current, TypeVar):
            if current in scope.bindings:
                argument, outer = scope.bindings[current]
                self._push(outer, argument)
        elif isinstance(current, (list, tuple)) and not self.shallow:
            self._push(scope, *current)

    def _generic(self, current: object, origin: object, scope: _Scope) -> None:
        """Visit a subscripted form other than ``Annotated``."""
        if origin is Literal:
            return
        alias = isinstance(origin, TypeAliasType)
        if not self.shallow:
            self._push(scope, *get_args(current), *([origin] if alias else []))
        elif isinstance(origin, TypeAliasType):
            self._push(scope, _Hit("alias", origin))
            self._expand(
                origin,
                origin.__value__,
                origin.__type_params__,
                get_args(current),
                scope,
            )
        elif any(origin is wrapper for wrapper in _WRAPPERS):
            self._push(scope, *get_args(current))

    def _expand(
        self,
        alias: object,
        body: object,
        parameters: tuple[object, ...],
        arguments: tuple[object, ...],
        scope: _Scope,
    ) -> None:
        """Visit a generic alias with its parameters bound to arguments."""
        if id(alias) in scope.expanding:
            return
        bindings = {
            parameter: (argument, scope)
            for parameter, argument in zip(parameters, arguments, strict=False)
        }
        inner = _Scope(bindings, scope.expanding | {id(alias)}, scope.names)
        self._push(inner, body)

    def _forward_ref(self, current: ForwardRef, scope: _Scope) -> None:
        """Visit a forward reference and the objects its text refers to."""
        extra = getattr(current, "__extra_names__", None)
        if not isinstance(extra, dict):
            self._push(scope, current.__forward_arg__)
            return
        names = cast("dict[str, object]", extra)
        inner = _Scope(scope.bindings, scope.expanding, names)
        extras = () if self.shallow else tuple(names.values())
        self._push(inner, current.__forward_arg__, *extras)

    def _source(self, source: str, scope: _Scope) -> None:
        """Visit the syntax tree of a string annotation."""
        source = source.strip()
        if self._visited(source, source, scope):
            return
        root = _parse(source)
        if root is not None:
            self._push(scope, root)

    def _resolve(self, name: str, scope: _Scope) -> tuple[object, bool]:
        """Resolve a dotted name, forward reference names first."""
        first, *rest = name.split(".")
        value = scope.names.get(first, MISSING)
        if value is MISSING:
            return _resolve([first, *rest], self.owner)
        in_module = True
        for part in rest:
            value, in_module = _member(value, part)
        return value, in_module

    def _reference(self, name: str, scope: _Scope) -> None:
        """Visit the value of a name used in a type position."""
        value, in_module = self._resolve(name, scope)
        # Class attribute values are field defaults, not annotations.
        if value is MISSING or (
            isinstance(value, (str, list, tuple)) and not in_module
        ):
            return
        self._push(scope, value)

    def _node(self, node: ast.AST, scope: _Scope) -> None:
        """Visit a node of a string annotation."""
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                self._source(node.value, scope)
        elif isinstance(node, ast.Subscript):
            self._subscript(node, scope)
        elif (name := _dotted_name(node)) is not None:
            self._reference(name, scope)
        elif not self.shallow:
            self._push(scope, *ast.iter_child_nodes(node))
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            self._push(scope, node.left, node.right)

    def _subscript(self, node: ast.Subscript, scope: _Scope) -> None:
        """Visit ``head[...]``. ``Literal`` values are skipped."""
        head = _dotted_name(node.value)
        if head is None:
            if not self.shallow:
                self._push(scope, node.value, node.slice)
            return
        value = self._resolve(head, scope)[0]
        unresolved = value is MISSING
        if value is Literal or (unresolved and head in _LITERAL_NAMES):
            return
        annotated = value is Annotated or (
            unresolved and head in _ANNOTATED_NAMES
        )
        arguments = (
            node.slice.elts
            if isinstance(node.slice, ast.Tuple)
            else [node.slice]
        )
        if annotated and len(arguments) >= 2:
            base, *metadata = arguments
            hits = [self._metadata(item, scope) for item in metadata]
            self._push(scope, base, *[hit for hit in hits if hit])
        elif not self.shallow:
            self._push(scope, node.slice)
            self._reference(head, scope)
        else:
            self._shallow_subscript(head, value, arguments, scope)

    def _shallow_subscript(
        self,
        head: str,
        value: object,
        arguments: list[ast.expr],
        scope: _Scope,
    ) -> None:
        """Enter a subscript only if its head wraps or stands for a type."""
        if value is MISSING:
            if head in _WRAPPER_NAMES:
                self._push(scope, *arguments)
        elif any(value is wrapper for wrapper in _WRAPPERS):
            self._push(scope, *arguments)
        elif isinstance(value, TypeAliasType):
            self._push(scope, _Hit("alias", value))
            self._expand(
                value,
                value.__value__,
                value.__type_params__,
                tuple(arguments),
                scope,
            )
        elif get_origin(value) is not None:
            # A generic alias written without the ``type`` statement.
            parameters = getattr(value, "__parameters__", ())
            self._expand(value, value, parameters, tuple(arguments), scope)

    def _metadata(self, node: ast.expr, scope: _Scope) -> _Hit | None:
        """Read one metadata item. Calls and expressions stay opaque."""
        if isinstance(node, ast.Constant):
            return _Hit("literal", node.value)
        name = _dotted_name(node)
        if name is None:
            return None
        value = self._resolve(name, scope)[0]
        return _Hit("path", name) if value is MISSING else _Hit("meta", value)


def has_metadata(
    annotation: object, target: object, owner: type, *, shallow: bool = False
) -> bool:
    """Find metadata or a PEP 695 alias in an annotation.

    Alias targets match by identity, including through specializations.
    Markers match by exact class and path. Other metadata is matched by
    identity. Strings are parsed and their names looked up, never evaluated.

    Args:
        annotation: Annotation object or string to inspect.
        target: Metadata or alias to find.
        owner: Class whose namespace is used for string name resolution.
        shallow: Stay out of containers such as ``list``, ``dict`` and
            ``Callable``.

    Returns:
        Whether the target metadata was found.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    for kind, value in _Walk(owner, shallow)(annotation):
        if kind == "meta" and _matches(value, target):
            return True
        if kind == "alias" and value is target:
            return True
        if kind == "path" and _matches_path(cast("str", value), target, owner):
            return True
    return False


def get_metadata(
    annotation: object, owner: type, *, shallow: bool = False
) -> tuple[object, ...]:
    """Return the ``Annotated`` metadata found in an annotation.

    Objects are returned as they are. For a marker path written in a string,
    such as ``Field.required``, the marker is built as ``cls(path)``, which is
    what the live expression does. Constants written in a string are returned,
    but calls and other expressions there are left out.

    Args:
        annotation: Annotation object or string to inspect.
        owner: Class whose namespace is used for string name resolution.
        shallow: Stay out of containers such as ``list``, ``dict`` and
            ``Callable``.

    Returns:
        Metadata from left to right, the inner ``Annotated`` first. Items may
        repeat.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    found: list[object] = []
    for kind, value in _Walk(owner, shallow)(annotation):
        if kind in ("meta", "literal"):
            found.append(value)
        elif kind == "path":
            for cls, path in _marker_paths(cast("str", value), owner):
                found.append(cls(path))
                break
    return tuple(found)


def has_unbound_names(source: str, owner: type) -> bool:
    """Check for a name in a string that ``owner`` cannot see.

    Such an annotation could not have been evaluated where it was declared.
    """
    sources = [source]
    while sources:
        root = _parse(sources.pop().strip())
        if root is None:
            continue
        sources.extend(_type_strings(root))
        if any(
            isinstance(node, ast.Name)
            and node.id not in vars(builtins)
            and _lookup(node.id, owner)[0] is MISSING
            for node in ast.walk(root)
        ):
            return True
    return False


def _type_strings(root: ast.AST) -> Iterator[str]:
    """Yield the string constants that stand for types.

    Strings in calls, ``Literal`` values and metadata are only values.
    """
    stack = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                yield node.value
        elif isinstance(node, ast.Subscript):
            head = _dotted_name(node.value)
            if head in _ANNOTATED_NAMES and isinstance(node.slice, ast.Tuple):
                stack.extend(node.slice.elts[:1])
            elif head not in _LITERAL_NAMES:
                stack.append(node.slice)
        elif isinstance(node, (ast.Tuple, ast.List)):
            stack.extend(node.elts)
        elif isinstance(node, ast.BinOp):
            stack.extend((node.left, node.right))


def find_in_mapping(
    annotations: Mapping[str, object],
    target: object,
    owner: type,
    *,
    shallow: bool = False,
) -> list[str]:
    """Find the names in a mapping whose annotations carry metadata.

    Args:
        annotations: Annotations by name.
        target: Metadata or alias to find.
        owner: Class whose namespace is used for string name resolution.
        shallow: Stay out of containers, as in ``has_metadata``.

    Returns:
        Matching names in the order of the mapping.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return [
        name
        for name, annotation in annotations.items()
        if has_metadata(annotation, target, owner, shallow=shallow)
    ]


def declarations(cls: type) -> dict[str, tuple[object, type]]:
    """Map each annotated name to its latest annotation and declaring class.

    Base class names come first, in declaration order.
    """
    # A subclass replaces the entry of its base and keeps the position.
    declared: dict[str, tuple[object, type]] = {}
    for base in reversed(cls.__mro__):
        annotations = class_annotations(base)
        for name, annotation in annotations.items():
            declared[name] = (annotation, base)
    return declared


def find_fields(
    cls: type, target: object, *, shallow: bool = False
) -> list[str]:
    """Find the annotated attributes of a class that carry metadata.

    Inherited annotations are included, and a redeclared attribute is judged
    only by its latest annotation. Each annotation is searched with the class
    that declares it as the owner. String annotations are not evaluated, but
    reading unquoted annotations runs their code.

    Args:
        cls: Class whose annotations are searched.
        target: Metadata or alias to find.
        shallow: Stay out of containers, as in ``has_metadata``.

    Returns:
        Attribute names, base class attributes first, in declaration order.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return [
        name
        for name, (annotation, base) in declarations(cls).items()
        if has_metadata(annotation, target, base, shallow=shallow)
    ]


def get_field_metadata(
    cls: type, *, shallow: bool = False
) -> dict[str, tuple[object, ...]]:
    """Return the metadata of every annotated attribute of a class.

    One pass over the class answers questions about any number of targets.
    Attributes are chosen and read as ``find_fields`` does it.

    Args:
        cls: Class whose annotations are read.
        shallow: Stay out of containers, as in ``has_metadata``.

    Returns:
        Metadata by attribute name, empty for an attribute without any.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return {
        name: get_metadata(annotation, base, shallow=shallow)
        for name, (annotation, base) in declarations(cls).items()
    }


def is_classvar(annotation: object, owner: type) -> bool:
    """Check whether an annotation represents ``ClassVar``.

    Args:
        annotation: Annotation object, string or ``ForwardRef`` to inspect.
        owner: Class whose namespace is used for string name resolution.

    Returns:
        Whether the outermost type is ``ClassVar``.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
    """
    if isinstance(annotation, ForwardRef):
        annotation = annotation.__forward_arg__
    if annotation is ClassVar or get_origin(annotation) is ClassVar:
        return True
    if not isinstance(annotation, str):
        return False
    head = _head(annotation)
    if head is None:
        return False
    value = _resolve(head.split("."), owner)[0]
    return value is ClassVar or (value is MISSING and head in _CLASSVAR_NAMES)


def _matches(item: object, target: object) -> bool:
    """Compare metadata without invoking arbitrary ``__eq__`` methods."""
    return item is target or (
        isinstance(target, Marker)
        and isinstance(item, Marker)
        and type(item) is type(target)
        and item.name == target.name
    )


def _marker_paths(
    name: str, owner: type
) -> Iterator[tuple[type[Marker], str]]:
    """Read a dotted name as marker attribute access, creating nothing.

    Yields:
        The class and path of each marker that the name could stand for.

    Raises:
        UnknownMarkerError: The path is not declared by its marker class.
    """
    parts = name.split(".")
    for index in range(1, len(parts)):
        tail = parts[index:]
        root = _resolve(parts[:index], owner)[0]
        namespaces: list[Mapping[str, object]] = []
        if isinstance(root, Marker):
            cls = type(root)
            prefix = [root.name]
            namespaces.append(vars(root))
        elif isinstance(root, type) and issubclass(root, Marker):
            cls, prefix = root, []
            # Class access also finds what the metaclass defines.
            namespaces.extend(vars(m) for m in type(cls).__mro__)
        else:
            continue
        namespaces.extend(vars(c) for c in cls.__mro__)
        if not _is_child_path(tail, cls, namespaces):
            continue
        path = ".".join([*prefix, *tail])
        cls._check_path(path)
        yield cls, path


def _matches_path(name: str, target: object, owner: type) -> bool:
    """Match a dotted marker path without creating any marker.

    Raises:
        UnknownMarkerError: The path is not declared by its marker class.
    """
    for cls, path in _marker_paths(name, owner):
        if isinstance(target, Marker) and type(target) is cls:
            if path == target.name:
                return True
    return False


def _is_child_path(
    tail: list[str],
    cls: type[Marker],
    root: list[Mapping[str, object]],
) -> bool:
    """Check that ``tail`` would only create child markers on a live marker.

    A private name or an existing attribute ends the chain of child markers.
    """
    child: list[Mapping[str, object]] = [{"name": None}]
    for base in cls.__mro__:
        namespace = vars(base)
        child.append(namespace)
        # The instance attributes its methods assign, without making one.
        assigned = namespace.get("__static_attributes__", ())
        child.append(dict.fromkeys(assigned))
    for index, part in enumerate(tail):
        namespaces = child if index else root
        if part.startswith("_") or any(part in n for n in namespaces):
            return False
    return True


@lru_cache(maxsize=512)
def _parse(source: str) -> ast.expr | None:
    """Parse an annotation expression without retaining owner state."""
    # ASTs are shared read-only. Never cache owners, resolved names or matches.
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


def _head(annotation: str) -> str | None:
    """Return the dotted-name or subscript head of an annotation."""
    node = _parse(annotation.strip())
    while isinstance(node, ast.Constant) and isinstance(node.value, str):
        node = _parse(node.value.strip())
    if isinstance(node, ast.Subscript):
        node = node.value
    return _dotted_name(node)


def _dotted_name(node: ast.AST | None) -> str | None:
    """Convert a name or attribute AST node to a dotted name."""
    if isinstance(node, ast.Name):
        return node.id
    if not isinstance(node, ast.Attribute):
        return None
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _resolve(parts: list[str], owner: type) -> tuple[object, bool]:
    """Read a dotted name only from class and module dictionaries.

    Returns:
        The value or ``MISSING``, and whether a module holds it.
    """
    value, in_module = _lookup(parts[0], owner)
    for part in parts[1:]:
        value, in_module = _member(value, part)
    return value, in_module


def _lookup(name: str, owner: type) -> tuple[object, bool]:
    """Find a name for ``owner`` and report whether a module provided it.

    The owner's namespace and module come first, then inherited attributes.
    The module of a base class is used only if that base has annotations.
    """
    # ``object`` is skipped so that builtins are never resolved through it.
    for cls in owner.__mro__[:-1] or owner.__mro__:
        namespace = vars(cls)
        value = namespace.get(name, MISSING)
        if value is not MISSING:
            return value, False
        if cls is not owner and not (
            "__annotations__" in namespace
            or has_lazy_annotations(dict(namespace))
        ):
            continue
        module = sys.modules.get(cls.__module__)
        if module is not None:
            value = vars(module).get(name, MISSING)
            if value is not MISSING:
                return value, True
    return MISSING, False


def _member(container: object, name: str) -> tuple[object, bool]:
    """Read one dotted-name part from a module or class dictionary."""
    if isinstance(container, ModuleType):
        return vars(container).get(name, MISSING), True
    if isinstance(container, type):
        for cls in (container, *container.__mro__[1:-1]):
            value = vars(cls).get(name, MISSING)
            if value is not MISSING:
                return value, False
    return MISSING, False
