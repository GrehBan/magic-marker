"""Read the metadata expressions of string annotations.

This module alone says what an expression in a metadata position means. Names,
attributes, literals, displays and calls of markers are read as live code would
evaluate them. Everything else is ``MISSING``.
"""

import ast
from collections.abc import Callable, Iterable, Iterator
from functools import partial
from types import FunctionType
from typing import Final, cast

from magic_marker._names import (
    MISSING,
    AnnotationTooComplexError,
    class_member,
    member,
)
from magic_marker.marker import Marker, marker_key, same_key, same_marker

type Lookup = Callable[[str], object]

# Types whose ``==`` is known to be harmless.
_CONSTANTS = frozenset((str, bytes, int, float, complex, bool))

# Tells that live access to an attribute would create a child marker.
_CHILD: Final = object()


class _Written:
    """A marker that a string describes and that was not created."""

    __slots__ = ("cls", "make", "name")

    def __init__(
        self,
        cls: type[Marker],
        name: str | None,
        make: Callable[[], object] | None,
    ) -> None:
        """Take ``make`` to create it, if the string leaves nothing unknown."""
        self.cls = cls
        self.name = name
        self.make = make


class _Display:
    """A list, tuple, set or dictionary written in a string."""

    __slots__ = ("build", "items")

    def __init__(
        self, build: Callable[[list[object]], object], items: list[object]
    ) -> None:
        """Take what makes the object from its items."""
        self.build = build
        self.items = items


def read_metadata(nodes: Iterable[ast.expr], lookup: Lookup) -> list[object]:
    """Read metadata expressions, leaving out what is unknown.

    Returns:
        Live objects, and stand-ins for what the string would create. Compare
        them with ``is_same_metadata`` and create them with ``make_metadata``.

    Raises:
        AnnotationTooComplexError: An expression is nested too deeply.
        TypeError: A marker does not accept the arguments of a call.
        UnknownMarkerError: A marker class does not declare a path.
    """
    try:
        return [v for v in _items(nodes, lookup) if v is not MISSING]
    except RecursionError as error:
        raise AnnotationTooComplexError(str(error)) from error


def make_metadata(values: Iterable[object]) -> tuple[object, ...]:
    """Create what ``read_metadata`` described, if all of it is known.

    Raises:
        AnnotationTooComplexError: An expression is nested too deeply.
    """
    try:
        return tuple(_make(value) for value in values if _is_known(value))
    except RecursionError as error:
        raise AnnotationTooComplexError(str(error)) from error


def is_same_metadata(item: object, target: object) -> bool:
    """Compare metadata without invoking arbitrary ``__eq__`` methods."""
    if item is target:
        return True
    if isinstance(item, _Written):
        if item.name is None:
            return same_marker(item.cls, target)
        return same_key((item.cls, item.name), marker_key(target))
    if type(item) in _CONSTANTS:
        # Equal constants need not be one object.
        return type(item) is type(target) and item == target
    return same_marker(item, target)


def _items(nodes: Iterable[ast.expr], lookup: Lookup) -> Iterator[object]:
    """Read expressions in a row, unpacking the starred ones."""
    for node in nodes:
        if not isinstance(node, ast.Starred):
            yield _read(node, lookup)
            continue
        value = _read(node.value, lookup)
        if isinstance(value, _Display) and value.build in (list, tuple):
            yield from value.items
        elif type(value) in (list, tuple):
            yield from cast("Iterable[object]", value)
        else:
            yield MISSING


def _read(node: ast.expr, lookup: Lookup) -> object:
    """Follow attributes and calls from the name they start with."""
    if isinstance(node, ast.Name):
        return lookup(node.id)
    if isinstance(node, ast.Constant):
        return node.value
    steps: list[ast.Call | list[str]] = []
    while isinstance(node, (ast.Attribute, ast.Call)):
        if isinstance(node, ast.Call):
            steps.append(node)
            node = node.func
            continue
        # Long paths are common, so their names are joined only once.
        names: list[str] = []
        while isinstance(node, ast.Attribute):
            names.append(node.attr)
            node = node.value
        names.reverse()
        steps.append(names)
    if isinstance(node, ast.Name):
        value = lookup(node.id)
    else:
        # Nothing is known about the attributes of a literal.
        value = MISSING if steps else _literal(node, lookup)
    for step in reversed(steps):
        if value is MISSING:
            break
        if isinstance(step, ast.Call):
            value = _call(value, step, lookup)
        else:
            value = _attributes(value, step)
    return value


def _literal(node: ast.expr, lookup: Lookup) -> object:
    """Read a number or a display, whose items may be any metadata."""
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        build = {ast.List: list, ast.Tuple: tuple, ast.Set: set}[type(node)]
        return _Display(build, list(_items(node.elts, lookup)))
    if isinstance(node, ast.Dict):
        pairs = zip(node.keys, node.values, strict=True)
        # A missing key stands for ``**other``.
        items = [
            MISSING if part is None else _read(part, lookup)
            for pair in pairs
            for part in pair
        ]
        return _Display(_build_dict, items)
    try:
        # Signed and complex numbers.
        return cast("object", ast.literal_eval(node))
    except (ValueError, TypeError, MemoryError):
        return MISSING


def _build_dict(items: list[object]) -> object:
    """Build a dictionary from its keys and values in turn."""
    return dict(zip(items[::2], items[1::2], strict=True))


def _is_known(value: object) -> bool:
    """Check that nothing about a value is left unknown."""
    if isinstance(value, _Written):
        return value.make is not None
    if isinstance(value, _Display):
        return all(map(_is_known, value.items))
    return value is not MISSING


def _make(value: object) -> object:
    """Create what is only written. Live objects are returned."""
    if isinstance(value, _Written) and value.make is not None:
        return value.make()
    if isinstance(value, _Display):
        return value.build([_make(item) for item in value.items])
    return value


def _marker_class(value: object) -> type[Marker] | None:
    """Return the class of a marker, or a marker class itself."""
    if isinstance(value, _Written):
        return value.cls
    if isinstance(value, Marker):
        return type(value)
    if isinstance(value, type) and issubclass(value, Marker):
        return value
    return None


def _marker_name(value: object) -> str | None:
    """Return the name of a marker. A class has none."""
    if isinstance(value, _Written):
        return value.name
    return value._marker_name if isinstance(value, Marker) else None


def _call(value: object, call: ast.Call, lookup: Lookup) -> object:
    """Read a call of a marker or of a marker class."""
    cls = _marker_class(value)
    if cls is None:
        return MISSING
    arguments = list(_items(call.args, lookup))
    # ``None`` stands for ``**options``.
    keywords = {k.arg: _read(k.value, lookup) for k in call.keywords}
    make = None
    parts = [value, *arguments, *keywords.values()]
    if None not in keywords and all(map(_is_known, parts)):
        named = cast("dict[str, object]", keywords)
        make = partial(_make_call, value, arguments, named)
    if value is cls:
        return _construct(cls, arguments, keywords, make)
    if class_member(cls, "__call__") is not vars(Marker)["__call__"]:
        return MISSING
    # An unknown argument may be ``*options`` without any options.
    if any(argument is not MISSING for argument in arguments):
        raise TypeError("Only keyword arguments are allowed")
    _check_fields(value, cls, keywords)
    return _Written(cls, _marker_name(value), make)


def _make_call(
    value: object, arguments: list[object], keywords: dict[str, object]
) -> object:
    """Make a call whose arguments are all known."""
    function = cast("Callable[..., object]", _make(value))
    return function(
        *map(_make, arguments),
        **{key: _make(item) for key, item in keywords.items()},
    )


def _construct(
    cls: type[Marker],
    arguments: list[object],
    keywords: dict[str | None, object],
    make: Callable[[], object] | None,
) -> object:
    """Read a call of a marker class."""
    init = class_member(cls, "__init__")
    parameter = _first_parameter(init)
    if arguments:
        name = arguments[0]
        # An unknown argument may be ``*options`` without any options.
        if name is not MISSING and parameter and parameter in keywords:
            raise TypeError(f"multiple values for {parameter!r}")
    elif parameter is not None and parameter in keywords:
        name = keywords[parameter]
    else:
        # ``**options`` may contain the name.
        name = MISSING if None in keywords else None
    if init is vars(Marker)["__init__"]:
        if any(argument is not MISSING for argument in arguments[1:]):
            raise TypeError("only the name of a marker is positional")
        _check_fields(cls, cls, (k for k in keywords if k != parameter))
    if name is None:
        if cls is Marker:
            raise TypeError("Marker needs a name")
        return _Written(cls, None, make)
    if not isinstance(name, str):
        return MISSING
    cls._check_path(name)
    return _Written(cls, name, make)


def _first_parameter(init: object) -> str | None:
    """Return what a constructor calls the parameter after ``self``."""
    code = getattr(init, "__code__", None)
    if code is None:
        return None
    count = code.co_argcount + code.co_kwonlyargcount
    return next(iter(code.co_varnames[1:count]), None)


def _check_fields(
    value: object, cls: type[Marker], keywords: Iterable[str | None]
) -> None:
    """Reject the keywords that a live marker would reject."""
    for key in keywords:
        if key is None:
            continue
        known = cls._declares_field(key)
        if known is None and value is not cls:
            known = _assigns(cls, key) or (
                isinstance(value, Marker) and key in vars(value)
            )
        if not known:
            raise TypeError(f"unexpected keyword {key!r}")


def _assigns(cls: type, name: str) -> bool:
    """Check whether the methods of a class assign an instance attribute."""
    return any(
        name in vars(base).get("__static_attributes__", ())
        for base in cls.__mro__
    )


def _attributes(value: object, names: list[str]) -> object:
    """Read attributes as live access would, creating no marker.

    Raises:
        UnknownMarkerError: A marker class does not declare the path.
    """
    child: list[str] = []
    cls = _marker_class(value)
    for name in names:
        if cls is None:
            found = _plain(*member(value, name))
        elif name.startswith("_"):
            return MISSING
        elif child:
            found = _unmade_attribute(cls, name)
        else:
            found = _marker_attribute(value, cls, name)
        if found is MISSING:
            return MISSING
        if found is _CHILD:
            child.append(name)
        else:
            value, child = found, []
            cls = _marker_class(value)
    if cls is None or not child:
        return value
    prefix = _marker_name(value)
    path = ".".join(child if prefix is None else [prefix, *child])
    cls._check_path(path)
    return _Written(cls, path, partial(cls, path))


def _marker_attribute(value: object, cls: type[Marker], name: str) -> object:
    """Read an attribute of a marker or of a marker class."""
    if isinstance(value, _Written):
        return _unmade_attribute(cls, name)
    if isinstance(value, Marker) and name in vars(value):
        return vars(value)[name]
    found = class_member(cls, name)
    if found is not MISSING:
        return _plain(found, False, bound=value is not cls)
    if value is cls and class_member(type(cls), name) is not MISSING:
        # Class access also finds what the metaclass defines.
        return MISSING
    return _CHILD


def _unmade_attribute(cls: type[Marker], name: str) -> object:
    """Read an attribute of a marker whose constructor has not run."""
    if _assigns(cls, name):
        return MISSING
    found = class_member(cls, name)
    return _CHILD if found is MISSING else _plain(found, False, bound=True)


def _plain(value: object, in_module: bool, *, bound: bool = False) -> object:
    """Leave out a class member that live access would transform."""
    if in_module or (isinstance(value, FunctionType) and not bound):
        return value
    return MISSING if hasattr(type(value), "__get__") else value
