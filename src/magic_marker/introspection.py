"""Non-evaluating string introspection and Python 3.14 annotation access."""

from __future__ import annotations

import ast
import sys
from annotationlib import Format, get_annotations
from collections.abc import Iterator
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


def _matches(item: object, target: object) -> bool:
    """Compare metadata without invoking arbitrary ``__eq__`` methods."""
    return item is target or (
        isinstance(target, Marker)
        and isinstance(item, Marker)
        and type(item) is type(target)
        and item.name == target.name
    )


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
            pending.append(value)
        elif value is not MISSING:
            if _matches(value, target):
                return True
        elif isinstance(target, Marker):
            suffix = f".{target.name}"
            if name.endswith(suffix):
                root = name[: -len(suffix)]
                cls = resolve_qualified_name(root.split("."), owner)
                if cls is MISSING:
                    cls = registry.resolve(root, owner)
                if cls is type(target):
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
    """Read class annotations, retaining unresolved forward references."""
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
    except SyntaxError, ValueError, RecursionError:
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


def resolve_qualified_name(parts: list[str], owner: type) -> object:
    """Read a dotted name only from class and module dictionaries."""
    if not parts:
        return MISSING
    value = vars(owner).get(parts[0], MISSING)
    if value is MISSING:
        module = sys.modules.get(owner.__module__)
        if module is not None:
            value = vars(module).get(parts[0], MISSING)
    if len(parts) == 1:
        return value
    for part in parts[1:]:
        if not isinstance(value, (ModuleType, type)):
            return MISSING
        value = vars(value).get(part, MISSING)
    return value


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
