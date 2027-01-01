"""Search annotations and extract their metadata.

These are the public functions. ``_walk`` visits an annotation, and
``_expression`` reads the metadata that a string describes.
"""

import ast
import builtins
from collections.abc import Iterable, Iterator, Mapping
from typing import (
    Annotated,
    Any,
    ClassVar,
    ForwardRef,
    Literal,
    get_origin,
)

from magic_marker._compat import class_annotations
from magic_marker._expression import (
    is_same_metadata,
    make_metadata,
    type_source,
    unread_source,
)
from magic_marker._names import (
    MISSING,
    AnnotationTooComplexError,
    Namespace,
    UnresolvedAnnotationError,
    check_class,
    name_parts,
    parse,
)
from magic_marker._shortcut import read_live, read_text, starts_with_class
from magic_marker._walk import (
    ALIAS,
    ANNOTATED,
    FORM,
    META,
    NO_NAMES,
    UNREAD,
    AnyNamespace,
    forward_names,
    forward_namespace,
    is_type_value,
    resolve_type,
    subscript_arguments,
    walk,
)
from magic_marker.marker import Exists

__all__ = [
    "AnnotationTooComplexError",
    "UnresolvedAnnotationError",
    "find_fields",
    "find_in_mapping",
    "find_unresolved",
    "get_field_annotations",
    "get_field_metadata",
    "get_metadata",
    "has_metadata",
    "is_classvar",
]

# A name, its annotation and the class whose names the annotation uses.
type AnnotatedField = tuple[str, object, type]


def has_metadata(
    annotation: object,
    target: object,
    owner: type,
    *,
    shallow: bool = False,
    strict: bool = False,
) -> bool:
    """Find metadata or a PEP 695 alias in an annotation.

    Alias targets match by identity, including through specializations.
    Markers match by exact class and path, constants by type and value, and
    other metadata by identity. Strings are parsed and their names looked up,
    never evaluated.

    Args:
        annotation: Annotation object or string to inspect.
        target: Metadata or alias to find.
        owner: Class whose namespace is used for string name resolution.
        shallow: Stay out of containers such as ``list``, ``dict`` and
            ``Callable``.
        strict: Raise an error if the target was not found and a part of the
            annotation could not be read: an unknown name, text that is not an
            expression, or code that may make a marker.

    Returns:
        Whether the target metadata was found.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: A string calls a marker with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
        UnresolvedAnnotationError: See ``strict``.
    """
    if isinstance(annotation, type):
        return False
    return _find(annotation, target, owner, shallow, strict)


def _exists(
    marker: object,
    annotation: object,
    owner: type,
    *,
    shallow: bool = False,
    strict: bool = False,
) -> bool:
    """Search like ``has_metadata``, with the target first."""
    if isinstance(annotation, type):
        return False
    return _find(annotation, marker, owner, shallow, strict)


Exists.search = _exists


def get_metadata(
    annotation: object,
    owner: type,
    *,
    shallow: bool = False,
    strict: bool = False,
) -> tuple[object, ...]:
    """Return the ``Annotated`` metadata found in an annotation.

    Objects are returned as they are. A marker written in a string, such as
    ``Field.title(size=5)``, is built as the live expression would build it.
    Names and literals in a string are returned too. What only evaluating the
    string would tell is left out.

    Args:
        annotation: Annotation object or string to inspect.
        owner: Class whose namespace is used for string name resolution.
        shallow: Stay out of containers such as ``list``, ``dict`` and
            ``Callable``.
        strict: Raise an error for what could not be read and would be left
            out: an unknown name, text that is not an expression, or code.

    Returns:
        Metadata from left to right, the inner ``Annotated`` first. Items may
        repeat.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: A string calls a marker with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
        UnresolvedAnnotationError: See ``strict``.
    """
    if isinstance(annotation, type):
        return ()
    return _read(annotation, owner, shallow, strict)


def find_in_mapping(
    annotations: Mapping[str, object],
    target: object,
    owner: type,
    *,
    shallow: bool = False,
    strict: bool = False,
) -> list[str]:
    """Find the names in a mapping whose annotations carry metadata.

    Args:
        annotations: Annotations by name.
        target: Metadata or alias to find.
        owner: Class whose namespace is used for string name resolution.
        shallow: Stay out of containers, as in ``has_metadata``.
        strict: Raise an error if the target was not found and a part of the
            annotation could not be read: an unknown name, text that is not an
            expression, or code that may make a marker.

    Returns:
        Matching names in the order of the mapping.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: A string calls a marker with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
        UnresolvedAnnotationError: See ``strict``.
    """
    fields = ((name, value, owner) for name, value in annotations.items())
    return search_fields(fields, target, shallow, strict)


def find_fields(
    cls: type,
    target: object,
    *,
    shallow: bool = False,
    strict: bool = False,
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
        strict: Raise an error if the target was not found and a part of the
            annotation could not be read: an unknown name, text that is not an
            expression, or code that may make a marker.

    Returns:
        Attribute names, base class attributes first, in declaration order.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: ``cls`` is not a class, or a string calls a marker with
            arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
        UnresolvedAnnotationError: See ``strict``.
    """
    return search_fields(class_fields(cls), target, shallow, strict)


def find_unresolved(
    cls: type, *, shallow: bool = False
) -> dict[str, tuple[str, ...]]:
    """Find what a search cannot read in the annotations of a class.

    ``find_fields`` with ``strict=True`` stops at the first field that it is
    not sure about. This lists all of them, so that the caller can decide
    which names do not matter. If nothing is returned, no strict search of the
    class raises ``UnresolvedAnnotationError``.

    Args:
        cls: Class whose annotations are read.
        shallow: Stay out of containers, as in ``has_metadata``.

    Returns:
        The source of the unread parts by attribute name, without the
        attributes that were read completely.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: ``cls`` is not a class, or a string calls a marker with
            arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return unread_fields(class_fields(cls), shallow)


def get_field_metadata(
    cls: type, *, shallow: bool = False, strict: bool = False
) -> dict[str, tuple[object, ...]]:
    """Return the metadata of every annotated attribute of a class.

    One pass over the class answers questions about any number of targets.
    Attributes are chosen and read as ``find_fields`` does it.

    Args:
        cls: Class whose annotations are read.
        shallow: Stay out of containers, as in ``has_metadata``.
        strict: Raise an error for what could not be read and would be left
            out: an unknown name, text that is not an expression, or code.

    Returns:
        Metadata by attribute name, empty for an attribute without any.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: ``cls`` is not a class, or a string calls a marker with
            arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
        UnresolvedAnnotationError: See ``strict``.
    """
    return read_fields(class_fields(cls), shallow, strict)


def get_field_annotations(cls: type) -> dict[str, object]:
    """Return the annotations that ``find_fields`` searches.

    Args:
        cls: Class whose annotations are read.

    Returns:
        Annotations by attribute name, in the same order.

    Raises:
        TypeError: ``cls`` is not a class.
    """
    check_class(cls)
    found: dict[str, object] = {}
    # ``object``, the last class, has no annotations.
    for base in cls.__mro__[-2::-1]:
        found.update(class_annotations(base))
    return found


def is_classvar(annotation: object, owner: type) -> bool:
    """Check whether an annotation represents ``ClassVar``.

    Args:
        annotation: Annotation object, string or ``ForwardRef`` to inspect.
        owner: Class whose namespace is used for string name resolution.

    Returns:
        Whether the outermost type is ``ClassVar``. ``Annotated`` only adds
        metadata to a type, so it is looked through.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
    """
    namespace: AnyNamespace | None = None
    names = NO_NAMES
    seen: tuple[str, ...] = ()
    while annotation is not ClassVar:
        # Most annotations are classes.
        if annotation is None or isinstance(annotation, type):
            return False
        item: Any = annotation
        # The exact types, as ``get_origin`` checks for much more.
        if type(item) is FORM:
            return item.__origin__ is ClassVar
        if type(item) is ANNOTATED:
            annotation = item.__origin__
        elif isinstance(item, str):
            # A name may lead back to the same string.
            if item in seen:
                return False
            seen += (item,)
            namespace = namespace or Namespace(owner)
            if names is NO_NAMES and starts_with_class(item, namespace):
                return False
            annotation = _outer_type(parse(item), namespace, names)
        elif isinstance(item, ForwardRef):
            names = forward_names(item)
            namespace = forward_namespace(item) or namespace
            annotation = item.__forward_arg__
        else:
            return False
    return True


def _outer_type(
    node: ast.expr | None,
    namespace: AnyNamespace,
    names: Mapping[str, object],
) -> object:
    """Return what the outermost part of a string annotation stands for."""
    while node is not None:
        if isinstance(node, ast.Constant):
            return node.value
        subscript = node if isinstance(node, ast.Subscript) else None
        parts = name_parts(subscript.value if subscript else node)
        if parts is None:
            break
        value, in_module = resolve_type(parts, namespace, names)
        if value is Annotated and subscript:
            node = next(iter(subscript_arguments(subscript)), None)
            continue
        return value if is_type_value(value, in_module) else MISSING
    return MISSING


def search_fields(
    fields: Iterable[AnnotatedField],
    target: object,
    shallow: bool,
    strict: bool,
) -> list[str]:
    """Return the names of the fields that carry ``target``."""
    found: list[str] = []
    namespace: Namespace | None = None
    for name, annotation, owner in fields:
        # Most annotations are classes, which carry nothing.
        if isinstance(annotation, type):
            continue
        # Fields of one class come in a row and share what they look up.
        if namespace is None or namespace.owner is not owner:
            namespace = Namespace(owner)
        try:
            if _find(annotation, target, namespace, shallow, strict):
                found.append(name)
        except UnresolvedAnnotationError as error:
            raise _in_field(error, name, owner) from None
    return found


def read_fields(
    fields: Iterable[AnnotatedField], shallow: bool, strict: bool
) -> dict[str, tuple[object, ...]]:
    """Return the metadata of each field."""
    found: dict[str, tuple[object, ...]] = {}
    namespace: Namespace | None = None
    for name, annotation, owner in fields:
        if isinstance(annotation, type):
            found[name] = ()
            continue
        if namespace is None or namespace.owner is not owner:
            namespace = Namespace(owner)
        try:
            found[name] = _read(annotation, namespace, shallow, strict)
        except UnresolvedAnnotationError as error:
            raise _in_field(error, name, owner) from None
    return found


def unread_fields(
    fields: Iterable[AnnotatedField], shallow: bool
) -> dict[str, tuple[str, ...]]:
    """Return what a search cannot read in each field that has such parts."""
    found: dict[str, tuple[str, ...]] = {}
    for name, annotation, owner in fields:
        if isinstance(annotation, type):
            continue
        namespace = Namespace(owner)
        kind = type(annotation)
        read = read_text if kind is str or kind is ForwardRef else read_live
        if read(annotation, namespace, shallow, True, False) is None:
            visited = walk(annotation, namespace, shallow, repeats=False)
            if parts := _unread_parts(visited, extract=False):
                found[name] = parts
    return found


def _in_field(
    error: UnresolvedAnnotationError, name: str, owner: type
) -> UnresolvedAnnotationError:
    """Return the same error with the place where it happened."""
    return UnresolvedAnnotationError(
        error.parts, f"{owner.__qualname__}.{name}"
    )


def _find(
    annotation: object,
    target: object,
    namespace: Namespace | type,
    shallow: bool,
    strict: bool,
) -> bool:
    """Search an annotation that is no class.

    ``namespace`` may be the owner alone, for an annotation by itself.
    """
    kind = type(annotation)
    read = read_text if kind is str or kind is ForwardRef else read_live
    metadata = read(annotation, namespace, shallow, strict, False)
    if metadata is None:
        return _find_by_walk(annotation, target, namespace, shallow, strict)
    for value in metadata:
        if is_same_metadata(value, target):
            return True
    return False


def _find_by_walk(
    annotation: object,
    target: object,
    namespace: Namespace | type,
    shallow: bool,
    strict: bool,
) -> bool:
    """Search any annotation."""
    if not isinstance(namespace, Namespace):
        namespace = Namespace(namespace)
    unread: list[tuple[str, object]] = []
    for kind, value in walk(annotation, namespace, shallow, repeats=False):
        if kind is META:
            if is_same_metadata(value, target):
                return True
        elif value is target and kind is ALIAS:
            return True
        if strict:
            unread.append((kind, value))
    _check_read(unread, extract=False)
    return False


def _read(
    annotation: object,
    namespace: Namespace | type,
    shallow: bool,
    strict: bool,
) -> tuple[object, ...]:
    """Read the metadata of an annotation that is no class."""
    kind = type(annotation)
    read = read_text if kind is str or kind is ForwardRef else read_live
    metadata = read(annotation, namespace, shallow, strict, True)
    if metadata is not None:
        return tuple(metadata)
    if not isinstance(namespace, Namespace):
        namespace = Namespace(namespace)
    found = list(walk(annotation, namespace, shallow, repeats=True))
    if strict:
        _check_read(found, extract=True)
    return make_metadata(value for kind, value in found if kind is META)


def _check_read(found: Iterable[tuple[str, object]], *, extract: bool) -> None:
    """Raise ``UnresolvedAnnotationError`` for what a walk did not read."""
    if parts := _unread_parts(found, extract=extract):
        raise UnresolvedAnnotationError(parts)


def _unread_parts(
    found: Iterable[tuple[str, object]], *, extract: bool
) -> tuple[str, ...]:
    """Return the text of what a walk did not read, each once."""
    parts: dict[str, None] = {}
    for kind, value in found:
        text = None
        if kind is META:
            text = unread_source(value, extract=extract)
        elif kind is UNREAD:
            text = type_source(value)
        if text is not None:
            parts[text] = None
    return tuple(parts)


def class_fields(cls: type) -> list[AnnotatedField]:
    """List each annotated name with its latest annotation and its class.

    Base class names come first, in declaration order.

    Raises:
        TypeError: ``cls`` is not a class.
    """
    check_class(cls)
    mro = cls.__mro__
    # ``object``, the last class, has no annotations.
    if len(mro) == 2:
        found = class_annotations(cls).items()
        return [(name, annotation, cls) for name, annotation in found]
    # A subclass replaces the entry of its base and keeps the position.
    declared = {
        name: (name, annotation, base)
        for base in mro[-2::-1]
        for name, annotation in class_annotations(base).items()
    }
    if "__required_keys__" in vars(cls):
        for name, base in _typed_dict_owners(cls).items():
            if name in declared:
                declared[name] = (name, declared[name][1], base)
    return list(declared.values())


def _typed_dict_owners(cls: type) -> dict[str, type]:
    """Tell where a ``TypedDict`` got its inherited keys from.

    Its bases are not in the MRO, and it has a copy of their annotations.
    """
    owners: dict[str, type] = {}
    if "__required_keys__" not in vars(cls):
        return owners
    for base in vars(cls).get("__orig_bases__", ()):
        origin = get_origin(base) or base
        if isinstance(origin, type) and "__required_keys__" in vars(origin):
            owners |= dict.fromkeys(class_annotations(origin), origin)
            owners |= _typed_dict_owners(origin)
    return owners


def has_unbound_names(source: str, owner: type) -> bool:
    """Check for a name in a string that ``owner`` cannot see.

    Such an annotation could not have been evaluated where it was declared.
    """
    namespace = Namespace(owner)
    sources = [source]
    while sources:
        root = parse(sources.pop())
        if root is None:
            continue
        sources.extend(_type_strings(root, namespace))
        if any(
            isinstance(node, ast.Name)
            and node.id not in vars(builtins)
            and namespace.lookup(node.id)[0] is MISSING
            for node in ast.walk(root)
        ):
            return True
    return False


def _type_strings(root: ast.expr, namespace: Namespace) -> Iterator[str]:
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
            parts = name_parts(node.value)
            head = (
                resolve_type(parts, namespace, NO_NAMES)[0]
                if parts
                else MISSING
            )
            arguments = subscript_arguments(node)
            if head is Annotated:
                stack += arguments[:1]
            elif head is not Literal:
                stack += arguments
        elif isinstance(node, (ast.Tuple, ast.List)):
            stack += node.elts
        elif isinstance(node, ast.BinOp):
            stack += (node.left, node.right)
