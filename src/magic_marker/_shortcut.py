"""Read the most common annotations without a walk.

``_walk`` reads any annotation. These functions give the same answer for the
simple ones, which consist of classes, ``Annotated``, unions, generic types and
``type`` aliases. For anything else they return ``None``, and the caller takes
the walk. They have to agree with it, and ``test_properties_shortcut.py``
compares both.
"""

import ast
import typing
from collections.abc import Callable, Sequence
from functools import lru_cache
from itertools import chain
from keyword import iskeyword
from types import GenericAlias
from typing import (
    Annotated,
    Any,
    ForwardRef,
    Literal,
    Optional,
    TypeAliasType,
    TypeVar,
    Union,
    cast,
)

from magic_marker._expression import (
    make_metadata,
    read_metadata,
    read_path,
    unread_source,
)
from magic_marker._names import (
    MISSING,
    AnnotationTooComplexError,
    Namespace,
    name_parts,
    parse,
)
from magic_marker._walk import (
    ANNOTATED,
    FORM,
    NO_NAMES,
    AnyNamespace,
    Parts,
    forward_names,
    forward_namespace,
    is_init_var,
    is_passed,
    look_up,
    union_members,
)

# Where names are looked up, and the options ``shallow``, ``strict`` and
# ``extract`` of ``read_live``.
type _Options = tuple[Namespace | type, bool, bool, bool]

# The types of live forms. Some of them are one type since Python 3.14.
_UNION: Any = type(int | str)
_OLD_UNION: Any = type(Union[int, str])  # noqa: UP007
_LITERAL: Any = type(Literal[0])
_CALLABLE: Any = type(Callable[[int], str])
_OLD_CALLABLE: Any = type(typing.Callable[[int], str])  # noqa: UP006
# ``typing.List`` and the like, without arguments.
_OLD_GENERIC: Any = type(typing.List)  # noqa: UP006
# How many parts a live annotation may have. They may be shared, and then the
# ways to them multiply.
_STEPS = range(100)
# A longer string might be nested too deeply for the parser.
_LONG = 200
_SEPARATORS = str.maketrans("[],|'\"", " " * 6)


class _Later(tuple[object, ...]):
    """Metadata that comes after what its ``Annotated`` contains."""

    __slots__ = ()


def read_live(
    annotation: object,
    namespace: Namespace | type,
    shallow: bool,
    strict: bool,
    extract: bool,
) -> Sequence[object] | None:
    """Return the metadata of a live annotation, ``None`` if it takes a walk.

    Args:
        annotation: Annotation that is neither a class nor a string.
        namespace: Where a name in quotes is looked up. Few annotations have
            one, so this may be the owner alone.
        shallow: Stay out of containers.
        strict: Leave it to the walk to report what was not read.
        extract: Return metadata only. A search may also look for an alias,
            so each ``type`` alias is listed for it as well.
    """
    item: Any = annotation
    kind = type(item)
    found: list[object] | None = None
    if kind is ANNOTATED or kind is Parts:
        if isinstance(item.__origin__, type):
            found = item.__metadata__
    elif (
        kind is _UNION
        or kind is _OLD_UNION
        or (kind is GenericAlias and type(item.__origin__) is type)
    ):
        for part in item.__args__:
            if not isinstance(part, type):
                break
        else:
            # Such as ``list[int]`` and ``str | None``.
            return ()
    if found is None:
        found = []
        seen = [] if extract else found
        options = namespace, shallow, strict, extract
        if not _add_live(item, found, seen, options):
            return None
    if strict and any(isinstance(value, ForwardRef) for value in found):
        return None
    return found


def read_text(
    annotation: Any,
    namespace: Namespace | type,
    shallow: bool,
    strict: bool,
    extract: bool,
) -> Sequence[object] | None:
    """Return the metadata of a string, ``None`` if it takes a walk.

    If the string has a mistake, it takes one as well: a walk may find the
    target of a search before it gets there. The arguments are those of
    ``read_live``, and ``annotation`` is a string or a ``ForwardRef``.
    """
    text: str = annotation
    if type(annotation) is ForwardRef:
        if forward_names(annotation) or forward_namespace(annotation):
            return None
        text = annotation.__forward_arg__
    if not isinstance(namespace, Namespace):
        namespace = Namespace(namespace)
    if "Annotated" not in text and names_classes(text, namespace, strict):
        # Most strings do. These have no metadata, and are not parsed.
        return ()
    found: list[object] = []
    options = namespace, shallow, strict, extract
    try:
        if not (
            _add_paths(text, namespace, found)
            or _add_nodes(parse(text), namespace, found, options)
        ):
            return None
    except (AttributeError, TypeError, AnnotationTooComplexError):
        return None
    if strict and any(
        unread_source(value, extract=extract) is not None for value in found
    ):
        return None
    return make_metadata(found) if extract else found


def names_classes(text: str, namespace: AnyNamespace, strict: bool) -> bool:
    """Check that a string consists of names that carry no metadata.

    These are classes, ``None``, ``Optional``, and for a search that is not
    strict also unknown names. Only the parser tells whether the rest of a
    longer string is right, so with ``strict`` it has to be a single name.
    """
    if len(text) >= _LONG or (strict and not text.isidentifier()):
        return False
    for name in _split_names(text):
        value = namespace.find(name)
        if isinstance(value, type) or value is None or value is Optional:
            continue
        if value is not MISSING or strict or not name.isidentifier():
            return False
    return True


def starts_with_class(text: str, namespace: AnyNamespace) -> bool:
    """Check that the outermost type of a string is a class or a union.

    The first name of the string tells, if nothing else comes before it. In
    ``Annotated[...]`` it is the second one.
    """
    if "ClassVar" in text or len(text) >= _LONG:
        return False
    for name in _split_names(text):
        value = namespace.find(name)
        if value is not Annotated:
            return isinstance(value, type) or value is Optional
    return False


@lru_cache(maxsize=512)
def _split_names(text: str) -> tuple[str, ...]:
    """Return what is between brackets, commas, quotes and ``|`` in a string.

    If it is not a plain name, looking it up finds nothing.
    """
    parts = dict.fromkeys(text.translate(_SEPARATORS).split())
    parts.pop("...", None)
    return tuple(parts)


@lru_cache(maxsize=512)
def _split_annotated(text: str) -> tuple[str, list[list[str]]] | None:
    """Split ``Annotated[name, path, ...]``, ``None`` for any other text.

    This is how markers are written most of the time, and the parser would take
    six times as long.
    """
    text = text.removesuffix(" | None")
    if not (text.startswith("Annotated[") and text.endswith("]")):
        return None
    first, *rest = text[len("Annotated[") : -1].split(", ")
    paths = [path.split(".") for path in rest]
    for name in (first, *chain.from_iterable(paths)):
        # The parser normalizes names with other letters.
        if not name.isidentifier() or iskeyword(name) or not name.isascii():
            return None
    return (first, paths) if paths else None


def _add_paths(text: str, namespace: Namespace, found: list[object]) -> bool:
    """Put the metadata of ``Annotated[name, path, ...]`` into an empty list.

    For any other text, and if a name is unknown, the list stays empty.
    """
    split = None if "(" in text else _split_annotated(text)
    if split is None:
        return False
    first, paths = split
    find = namespace.find
    if find("Annotated") is not Annotated or not isinstance(find(first), type):
        return False
    for path in paths:
        value = read_path(path, find)
        if value is MISSING:
            found.clear()
            return False
        found.append(value)
    return True


def _add_live(
    annotation: object,
    found: list[object],
    seen: list[object],
    options: _Options,
) -> bool:
    """Add the metadata of a live annotation, and tell whether that was all.

    Each ``type`` alias is added to ``seen`` and read once. For a search this
    is the same list as ``found``.
    """
    shallow = options[1]
    stack: list[Any] = [annotation]
    for _ in _STEPS:
        if not stack:
            return True
        item = stack.pop()
        if isinstance(item, type):
            continue
        kind: type = type(item)
        if kind is ANNOTATED or kind is Parts:
            if isinstance(item.__origin__, type):
                found += item.__metadata__
            else:
                stack += (_Later(item.__metadata__), item.__origin__)
        elif kind is _Later:
            found += item
        elif kind is _UNION or kind is _OLD_UNION:
            stack += item.__args__[::-1]
        elif (
            kind is GenericAlias
            and type(item.__origin__) is type
            and not shallow
        ):
            stack += item.__args__[::-1]
        else:
            parts = _live_parts(item, kind, seen, options)
            if parts is None:
                return False
            stack += parts
    return False


def _live_parts(
    item: Any, kind: type, seen: list[object], options: _Options
) -> Sequence[object] | None:
    """Return the parts of any other live form from right to left."""
    if (
        kind is GenericAlias
        or kind is FORM
        or kind is _CALLABLE
        or kind is _OLD_CALLABLE
    ):
        return _generic_parts(item.__origin__, item.__args__, seen, options)
    if kind is TypeAliasType:
        if any(item is alias for alias in seen):
            return ()
        seen.append(item)
        try:
            return (item.__value__,)
        except Exception:
            # The walk reads what it can.
            return None
    if item is None or item is ... or kind is TypeVar or kind is _LITERAL:
        return ()
    if is_init_var(kind):
        return (item.type,)
    return () if _is_quoted_class(item, seen, options) else None


def _generic_parts(
    origin: object,
    arguments: Sequence[object],
    seen: list[object],
    options: _Options,
) -> Sequence[object] | None:
    """Return the parts of ``origin[...]`` from right to left."""
    _, shallow, _, _ = options
    if not isinstance(origin, TypeAliasType):
        return arguments[::-1] if not shallow or is_passed(origin) else ()
    if shallow:
        try:
            parts = _wrapped_parts(origin.__value__, arguments)
        except Exception:
            # The walk reads what it can.
            return None
        if parts is not None:
            seen.append(origin)
        return parts
    if len(arguments) < len(origin.__type_params__):
        # A parameter without an argument stands for its default.
        return None
    # An alias follows its arguments.
    return (origin, *arguments[::-1])


def _wrapped_parts(
    alias: Any, arguments: Sequence[object]
) -> Sequence[object] | None:
    """Return the parts of ``alias[argument]`` for ``Annotated[T, ...]``.

    In any other alias it takes a walk to find the place of an argument.
    """
    if (
        type(alias) is ANNOTATED
        and type(alias.__origin__) is TypeVar
        and len(arguments) == 1
    ):
        return _Later(alias.__metadata__), arguments[0]
    return None


def _is_quoted_class(
    item: object, seen: list[object], options: _Options
) -> bool:
    """Check for a name in quotes that carries no metadata."""
    namespace, _, strict, _ = options
    if isinstance(item, ForwardRef):
        if forward_names(item) or forward_namespace(item):
            return False
        item = item.__forward_arg__
    if not isinstance(item, str) or any(
        # Inside an alias, quotes belong to its module.
        isinstance(value, TypeAliasType)
        for value in seen
    ):
        return False
    if not isinstance(namespace, Namespace):
        namespace = Namespace(namespace)
    return names_classes(item, namespace, strict)


def _add_nodes(
    root: object, namespace: Namespace, found: list[object], options: _Options
) -> bool:
    """Add the metadata of a syntax tree, and tell whether that was all."""
    _, _, strict, extract = options
    seen = [] if extract else found
    stack: list[Any] = [root]
    while stack:
        node = stack.pop()
        kind = type(node)
        if kind is ast.Name:
            value = namespace.find(node.id)
            if isinstance(value, type) or value is None:
                continue
            if value is MISSING and not strict:
                continue
            if not _add_live(value, found, seen, options):
                return False
        elif kind is _Later:
            found += node
        else:
            if kind is ast.Subscript:
                parts = _subscript_parts(node, namespace, found, seen, options)
            else:
                parts = _node_parts(node, namespace, found, seen, options)
            if parts is None:
                return False
            stack += parts
    return True


def _subscript_parts(
    node: ast.Subscript,
    namespace: Namespace,
    found: list[object],
    seen: list[object],
    options: _Options,
) -> Sequence[object] | None:
    """Return the parts of ``head[...]`` from right to left."""
    shallow = options[1]
    value, inner = node.value, node.slice
    arguments = inner.elts if type(inner) is ast.Tuple else [inner]
    if type(value) is ast.Name:
        head = namespace.find(value.id)
    else:
        head = _resolve(value, namespace)
    if head is Annotated:
        return _annotated_parts(arguments, namespace, found)
    if type(head) is type and not shallow and head is not Union:
        return arguments[::-1]
    return _head_parts(head, arguments, seen, options)


def _node_parts(
    node: Any,
    namespace: Namespace,
    found: list[object],
    seen: list[object],
    options: _Options,
) -> Sequence[object] | None:
    """Return the parts of any other node from right to left."""
    _, shallow, strict, extract = options
    kind = type(node)
    if kind is ast.Constant:
        text = node.value
        if isinstance(text, str) and not (
            names_classes(text, namespace, strict)
        ):
            return None
        return ()
    if kind is ast.BinOp and type(node.op) is ast.BitOr:
        if extract:
            return union_members((node,), merge=True)[::-1]
        return node.right, node.left
    if kind is ast.List and not shallow:
        # The parameters of a ``Callable``.
        return cast("Sequence[object]", node.elts[::-1])
    if kind is ast.Attribute:
        value = _resolve(node, namespace)
        return () if value is None or isinstance(value, type) else None
    if kind is TypeAliasType and _add_live(node, found, seen, options):
        # The alias of ``alias[...]``, which comes after the arguments.
        return ()
    return None


def _annotated_parts(
    arguments: list[ast.expr], namespace: Namespace, found: list[object]
) -> Sequence[object] | None:
    """Return the parts of ``Annotated[...]`` from right to left."""
    if not arguments:
        return None
    metadata = read_metadata(arguments[1:], namespace.find)
    first = arguments[0]
    if type(first) is ast.Name and isinstance(namespace.find(first.id), type):
        # A class has nothing that comes before.
        found += metadata
        return ()
    return _Later(metadata), first


def _head_parts(
    head: object,
    arguments: list[ast.expr],
    seen: list[object],
    options: _Options,
) -> Sequence[object] | None:
    """Return the parts of ``head[...]`` from right to left."""
    _, shallow, _, extract = options
    if head is Union or head is Optional:
        return union_members(arguments, merge=extract)[::-1]
    if isinstance(head, TypeAliasType):
        return _generic_parts(head, arguments, seen, options)
    is_class = isinstance(head, type) or type(head) is _OLD_GENERIC
    if (is_class and not shallow) or is_passed(head) or is_init_var(head):
        return arguments[::-1]
    if is_class or head is Literal:
        return ()
    return _wrapped_parts(head, arguments)


def _resolve(node: ast.expr, namespace: Namespace) -> object:
    """Return what a name stands for, ``MISSING`` if it is no name."""
    if type(node) is ast.Name:
        return namespace.find(node.id)
    parts = name_parts(node)
    return look_up(parts, namespace, NO_NAMES)[0] if parts else MISSING
