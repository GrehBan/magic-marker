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
    cast,
    get_origin,
)

from magic_marker._compat import class_annotations
from magic_marker._expression import is_same_metadata, make_metadata
from magic_marker._names import (
    MISSING,
    AnnotationTooComplexError,
    Namespace,
    name_parts,
    parse,
)
from magic_marker._walk import (
    META,
    NO_NAMES,
    forward_names,
    is_type_value,
    resolve_type,
    subscript_arguments,
    walk,
)

__all__ = [
    "AnnotationTooComplexError",
    "find_fields",
    "find_in_mapping",
    "get_field_annotations",
    "get_field_metadata",
    "get_metadata",
    "has_metadata",
    "is_classvar",
]

# A name, its annotation and the class whose names the annotation uses.
type AnnotatedField = tuple[str, object, type]


def has_metadata(
    annotation: object, target: object, owner: type, *, shallow: bool = False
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

    Returns:
        Whether the target metadata was found.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: A string calls a marker with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return _contains(annotation, target, Namespace(owner), shallow)


def get_metadata(
    annotation: object, owner: type, *, shallow: bool = False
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

    Returns:
        Metadata from left to right, the inner ``Annotated`` first. Items may
        repeat.

    Raises:
        AnnotationTooComplexError: A string annotation is nested too deeply.
        TypeError: A string calls a marker with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return _extract(annotation, Namespace(owner), shallow)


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
        TypeError: A string calls a marker with arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    fields = ((name, value, owner) for name, value in annotations.items())
    return search_fields(fields, target, shallow)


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
        TypeError: ``cls`` is not a class, or a string calls a marker with
            arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return search_fields(class_fields(cls), target, shallow)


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
        TypeError: ``cls`` is not a class, or a string calls a marker with
            arguments that it rejects.
        UnknownMarkerError: A string names a path that its marker class does
            not declare.
    """
    return read_fields(class_fields(cls), shallow)


def get_field_annotations(cls: type) -> dict[str, object]:
    """Return the annotations that ``find_fields`` searches.

    Args:
        cls: Class whose annotations are read.

    Returns:
        Annotations by attribute name, in the same order.

    Raises:
        TypeError: ``cls`` is not a class.
    """
    return {name: value for name, value, _ in class_fields(cls)}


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
    namespace: Namespace | None = None
    names = NO_NAMES
    seen: tuple[str, ...] = ()
    while annotation is not ClassVar:
        # Most annotations are classes.
        if annotation is None or isinstance(annotation, type):
            return False
        if isinstance(annotation, str):
            # A name may lead back to the same string.
            if annotation in seen:
                return False
            seen += (annotation,)
            namespace = namespace or Namespace(owner)
            annotation = _outer_type(parse(annotation), namespace, names)
        elif isinstance(annotation, ForwardRef):
            names = forward_names(annotation)
            annotation = annotation.__forward_arg__
        else:
            # Unlike ``getattr``, this runs no code of a foreign object.
            origin = get_origin(annotation)
            if origin is not Annotated:
                return origin is ClassVar
            annotation = cast("Any", annotation).__origin__
    return True


def _outer_type(
    node: ast.expr | None,
    namespace: Namespace,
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
            node = subscript_arguments(subscript)[0]
            continue
        return value if is_type_value(value, in_module) else MISSING
    return MISSING


def search_fields(
    fields: Iterable[AnnotatedField], target: object, shallow: bool
) -> list[str]:
    """Return the names of the fields that carry ``target``."""
    return [
        name
        for name, annotation, namespace in _with_namespaces(fields)
        if _contains(annotation, target, namespace, shallow)
    ]


def read_fields(
    fields: Iterable[AnnotatedField], shallow: bool
) -> dict[str, tuple[object, ...]]:
    """Return the metadata of each field."""
    return {
        name: _extract(annotation, namespace, shallow)
        for name, annotation, namespace in _with_namespaces(fields)
    }


def _with_namespaces(
    fields: Iterable[AnnotatedField],
) -> Iterator[tuple[str, object, Namespace]]:
    """Replace the owner of each field, sharing what its fields look up."""
    namespaces: dict[int, Namespace] = {}
    for name, annotation, owner in fields:
        namespace = namespaces.get(id(owner))
        if namespace is None:
            namespace = namespaces[id(owner)] = Namespace(owner)
        yield name, annotation, namespace


def _contains(
    annotation: object, target: object, namespace: Namespace, shallow: bool
) -> bool:
    """Search one annotation."""
    # Most annotations are classes, which carry nothing.
    return not isinstance(annotation, type) and any(
        is_same_metadata(value, target) if kind is META else value is target
        for kind, value in walk(annotation, namespace, shallow)
    )


def _extract(
    annotation: object, namespace: Namespace, shallow: bool
) -> tuple[object, ...]:
    """Read the metadata of one annotation."""
    if isinstance(annotation, type):
        return ()
    return make_metadata(
        value
        for kind, value in walk(annotation, namespace, shallow)
        if kind is META
    )


def class_fields(cls: type) -> list[AnnotatedField]:
    """List each annotated name with its latest annotation and its class.

    Base class names come first, in declaration order.

    Raises:
        TypeError: ``cls`` is not a class.
    """
    check_class(cls)
    # A subclass replaces the entry of its base and keeps the position.
    # ``object``, the last class, has no annotations.
    declared = {
        name: (name, annotation, base)
        for base in cls.__mro__[-2::-1]
        for name, annotation in class_annotations(base).items()
    }
    return list(declared.values())


def check_class(cls: object) -> None:
    """Raise ``TypeError`` for an instance, whose class may be meant."""
    if not isinstance(cls, type):
        raise TypeError(f"expected a class, got {cls!r}")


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
