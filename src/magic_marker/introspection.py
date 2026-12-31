"""Non-evaluating string introspection and Python 3.15 annotation access."""

from __future__ import annotations

import ast
import sys
from annotationlib import (
    Format,
    get_annotate_from_class_namespace,
    get_annotations,
)
from collections.abc import Iterator, Mapping
from functools import lru_cache
from types import ModuleType
from typing import (
    Annotated,
    Any,
    ClassVar,
    ForwardRef,
    Literal,
    TypeAliasType,
    cast,
    get_args,
    get_origin,
)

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


class AnnotationTooComplexError(ValueError):
    """Raised when a string annotation is too deeply nested to parse."""


def _matches(item: object, target: object) -> bool:
    """Compare metadata without invoking arbitrary ``__eq__`` methods."""
    return item is target or (
        isinstance(target, Marker)
        and isinstance(item, Marker)
        and type(item) is type(target)
        and item.name == target.name
    )


def _is_child_path(
    tail: list[str], target: Marker, root: list[Mapping[str, object]]
) -> bool:
    """Check that ``tail`` would only create child markers on a live marker.

    A private name or an existing attribute ends the chain of child markers.
    """
    child = [vars(target), *(vars(c) for c in type(target).__mro__)]
    for index, part in enumerate(tail):
        namespaces = child if index else root
        if part.startswith("_") or any(part in n for n in namespaces):
            return False
    return True


def _matches_path(name: str, target: Marker, owner: type) -> bool:
    """Match a dotted marker path without creating any marker."""
    parts = name.split(".")
    for index in range(1, len(parts)):
        head, tail = parts[:index], parts[index:]
        root = resolve_qualified_name(head, owner)
        if root is MISSING:
            root = Marker.__registry__.resolve(".".join(head), owner)
        namespaces: list[Mapping[str, object]]
        if root is type(target):
            namespaces = [vars(c) for c in root.__mro__]
            path = ".".join(tail)
        elif isinstance(root, Marker) and type(root) is type(target):
            namespaces = [vars(root), *(vars(c) for c in type(root).__mro__)]
            path = ".".join([cast("str", vars(root)["name"]), *tail])
        else:
            continue
        if path == target.name and _is_child_path(tail, target, namespaces):
            return True
    return False


def _expand_string(  # noqa: C901
    source: str, target: object, owner: type, pending: list[object]
) -> bool:
    """Search an unresolved string annotation for target metadata."""
    registry = Marker.__registry__
    for name, value, metadata in iter_annotation_refs(source, owner):
        if not metadata:
            if value is MISSING:
                value = registry.resolve(name, owner)
                if value is None:
                    continue
            elif isinstance(value, (str, list, tuple)):
                # Class attribute values are field defaults, not annotations.
                if not _resolve(name.split("."), owner)[1]:
                    continue
            pending.append(value)
        elif value is not MISSING:
            if _matches(value, target):
                return True
        elif isinstance(target, Marker) and _matches_path(name, target, owner):
            return True
    return False


def meta_annotation_exists(  # noqa: C901
    annotation: object, meta_annotation: object, owner: type
) -> bool:
    """Find metadata or a PEP 695 alias at any annotation nesting depth.

    Alias targets match by identity, including through specializations.
    Dynamic markers match by exact class and path. Other metadata is matched
    by identity. Strings use a non-evaluating name resolver.

    Args:
        annotation: Annotation object or string to inspect.
        meta_annotation: Metadata or alias to find.
        owner: Class whose namespace is used for string name resolution.

    Returns:
        Whether the target metadata was found.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
    """
    pending: list[object] = [annotation]
    seen: dict[int, object] = {}

    while pending:
        current = pending.pop()
        if isinstance(current, type):
            continue

        key = id(current)
        if key in seen:
            continue
        seen[key] = current

        origin = get_origin(current)
        if origin is Annotated:
            args = get_args(current)
            for index in range(1, len(args)):
                if _matches(args[index], meta_annotation):
                    return True
            pending.append(args[0])
        elif origin is not None:
            if origin is Literal:
                continue
            pending.extend(get_args(current))
            if isinstance(origin, TypeAliasType):
                pending.append(origin)
        elif isinstance(current, (list, tuple)):
            pending.extend(cast("list[object] | tuple[object, ...]", current))
        elif isinstance(current, str):
            if _expand_string(current, meta_annotation, owner, pending):
                return True
        elif isinstance(current, ForwardRef):
            pending.append(current.__forward_arg__)
            extra = getattr(current, "__extra_names__", None)
            if isinstance(extra, dict):
                pending.extend(cast("dict[str, object]", extra).values())
        elif isinstance(current, TypeAliasType):
            if current is meta_annotation:
                return True
            pending.append(current.__value__)

    return False


def declared_annotations(cls: type) -> dict[str, Any]:
    """Read class annotations, retaining unresolved forward references.

    This uses ``Format.FORWARDREF``, which runs the annotation code of the
    class: calls in unquoted annotations are executed. Quoted annotations,
    and all annotations under ``from __future__ import annotations``, are
    returned as strings without being executed.
    """
    return get_annotations(cls, format=Format.FORWARDREF)


def is_classvar(annotation: object, owner: type) -> bool:
    """Check whether an annotation represents ``ClassVar``."""
    if annotation is ClassVar or get_origin(annotation) is ClassVar:
        return True
    if not isinstance(annotation, str):
        return False
    head = string_annotation_head(annotation)
    if head is None:
        return False
    value = resolve_qualified_name(head.split("."), owner)
    return value is ClassVar or (value is MISSING and head in _CLASSVAR_NAMES)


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


def string_annotation_head(annotation: str) -> str | None:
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
            or get_annotate_from_class_namespace(namespace) is not None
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


def _resolve(parts: list[str], owner: type) -> tuple[object, bool]:
    """Resolve a dotted name and report whether a module holds the value."""
    if not parts:
        return MISSING, False
    value, in_module = _lookup(parts[0], owner)
    for part in parts[1:]:
        value, in_module = _member(value, part)
    return value, in_module


def resolve_qualified_name(parts: list[str], owner: type) -> object:
    """Read a dotted name only from class and module dictionaries."""
    return _resolve(parts, owner)[0]


def annotation_names(annotation: str, owner: type) -> list[tuple[str, object]]:
    """Collect names and resolved values, excluding ``Literal`` values."""
    return [
        (name, value)
        for name, value, _ in iter_annotation_refs(
            annotation, owner, split_metadata=False
        )
    ]


def iter_annotation_refs(  # noqa: C901
    annotation: str, owner: type, *, split_metadata: bool = True
) -> Iterator[tuple[str, object, bool]]:
    """Yield (name, resolved value or MISSING, is_metadata) without eval.

    In split mode only direct named metadata is considered. Calls, strings
    and arbitrary expressions in metadata positions are opaque. The public
    annotation_names() API retains the flat walk for other consumers.
    """
    sources = [annotation]
    seen: set[str] = set()
    while sources:
        source = sources.pop().strip()
        if source in seen:
            continue
        seen.add(source)
        root = _parse(source)
        if root is None:
            continue

        stack: list[ast.AST | tuple[str, object]] = [root]
        while stack:
            node = stack.pop()
            if isinstance(node, tuple):
                yield node[0], node[1], False
                continue
            if isinstance(node, ast.Constant):
                if isinstance(node.value, str):
                    sources.append(node.value)
                continue
            if not isinstance(node, ast.Subscript):
                name = _dotted_name(node)
                if name is None:
                    stack.extend(ast.iter_child_nodes(node))
                else:
                    yield (
                        name,
                        resolve_qualified_name(name.split("."), owner),
                        False,
                    )
                continue

            head = _dotted_name(node.value)
            if head is None:
                stack.extend((node.value, node.slice))
                continue

            value = resolve_qualified_name(head.split("."), owner)
            if value is Literal or (
                value is MISSING and head in _LITERAL_NAMES
            ):
                continue

            is_annotated = value is Annotated or (
                value is MISSING and head in _ANNOTATED_NAMES
            )
            if (
                split_metadata
                and is_annotated
                and isinstance(node.slice, ast.Tuple)
                and len(node.slice.elts) >= 2
            ):
                base, *metadata = node.slice.elts
                for item in metadata:
                    name = _dotted_name(item)
                    if name is not None:
                        resolved = resolve_qualified_name(
                            name.split("."), owner
                        )
                        yield name, resolved, True
                stack.append(base)
            else:
                # Preserve argument-before-head order without resolving twice.
                stack.append((head, value))
                stack.append(node.slice)
