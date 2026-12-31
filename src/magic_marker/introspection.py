"""Search annotations without evaluating annotation strings."""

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


def meta_annotation_exists(  # noqa: C901
    annotation: object, meta_annotation: object, owner: type
) -> bool:
    """Find metadata or a PEP 695 alias at any annotation nesting depth.

    Alias targets match by identity, including through specializations.
    Markers match by exact class and path. Other metadata is matched by
    identity. Strings are parsed and their names looked up, never evaluated.

    Args:
        annotation: Annotation object or string to inspect.
        meta_annotation: Metadata or alias to find.
        owner: Class whose namespace is used for string name resolution.

    Returns:
        Whether the target metadata was found.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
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


def find_meta_annotation_in_mapping(
    meta_annotation: object,
    mapping: Mapping[str, object],
    owner: type,
) -> list[str]:
    """Find the names whose annotations carry metadata.

    Args:
        meta_annotation: Metadata or alias to find.
        mapping: Annotations by name.
        owner: Class whose namespace is used for string name resolution.

    Returns:
        Matching names in the order of the mapping.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    matches: dict[str, bool] = {}

    for name, annotation in mapping.items():
        matches[name] = meta_annotation_exists(
            annotation, meta_annotation, owner
        )

    return [name for name, matched in matches.items() if matched]


def find_meta_annotation_in_class_attributes(
    meta_annotation: object, owner: type
) -> list[str]:
    """Find the annotated attributes of a class that carry metadata.

    Inherited annotations are included, and a redeclared attribute is judged
    by its latest annotation. Each annotation is searched with the class that
    declares it as the owner. String annotations are not evaluated, but
    reading unquoted annotations runs their code.

    Args:
        meta_annotation: Metadata or alias to find.
        owner: Class whose annotations are searched.

    Returns:
        Attribute names, base class attributes first, in declaration order.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    # A subclass overwrites the answer of its base and keeps the position.
    matches: dict[str, bool] = {}
    for cls in reversed(owner.__mro__):
        annotations = get_annotations(cls, format=Format.FORWARDREF)
        found = find_meta_annotation_in_mapping(
            meta_annotation, annotations, cls
        )
        matches.update({name: name in found for name in annotations})
    return [name for name, matched in matches.items() if matched]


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


def _expand_string(
    source: str, target: object, owner: type, pending: list[object]
) -> bool:
    """Search an unresolved string annotation for target metadata."""
    for name, value, metadata in _iter_refs(source, owner):
        if metadata:
            if value is MISSING:
                if _matches_path(name, target, owner):
                    return True
            elif _matches(value, target):
                return True
        elif value is not MISSING:
            # Class attribute values are field defaults, not annotations.
            if isinstance(value, (str, list, tuple)):
                if not _resolve(name.split("."), owner)[1]:
                    continue
            pending.append(value)
    return False


def _matches_path(name: str, target: object, owner: type) -> bool:
    """Match a dotted marker path without creating any marker.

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
            prefix = [cast("str", vars(root)["name"])]
            namespaces.append(vars(root))
        elif isinstance(root, type) and issubclass(root, Marker):
            cls, prefix = root, []
        else:
            continue
        namespaces.extend(vars(c) for c in cls.__mro__)
        if not _is_child_path(tail, cls, target, namespaces):
            continue
        path = ".".join([*prefix, *tail])
        cls._check_path(path)
        if isinstance(target, Marker) and type(target) is cls:
            if path == target.name:
                return True
    return False


def _is_child_path(
    tail: list[str],
    cls: type[Marker],
    target: object,
    root: list[Mapping[str, object]],
) -> bool:
    """Check that ``tail`` would only create child markers on a live marker.

    A private name or an existing attribute ends the chain of child markers.
    """
    child: list[Mapping[str, object]] = [{"name": None}]
    child.extend(vars(c) for c in cls.__mro__)
    if type(target) is cls:
        child.append(vars(target))
    for index, part in enumerate(tail):
        namespaces = child if index else root
        if part.startswith("_") or any(part in n for n in namespaces):
            return False
    return True


def _iter_refs(  # noqa: C901
    annotation: str, owner: type
) -> Iterator[tuple[str, object, bool]]:
    """Yield (name, resolved value or MISSING, is_metadata) without eval.

    Only direct named metadata of ``Annotated`` is reported as metadata.
    Calls, strings and arbitrary expressions there are opaque, and ``Literal``
    values are skipped.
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
                    yield name, _resolve(name.split("."), owner)[0], False
                continue

            head = _dotted_name(node.value)
            if head is None:
                stack.extend((node.value, node.slice))
                continue

            value = _resolve(head.split("."), owner)[0]
            if value is Literal or (
                value is MISSING and head in _LITERAL_NAMES
            ):
                continue

            is_annotated = value is Annotated or (
                value is MISSING and head in _ANNOTATED_NAMES
            )
            if (
                is_annotated
                and isinstance(node.slice, ast.Tuple)
                and len(node.slice.elts) >= 2
            ):
                base, *metadata = node.slice.elts
                for item in metadata:
                    name = _dotted_name(item)
                    if name is not None:
                        resolved = _resolve(name.split("."), owner)[0]
                        yield name, resolved, True
                stack.append(base)
            else:
                # Preserve argument-before-head order without resolving twice.
                stack.append((head, value))
                stack.append(node.slice)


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
