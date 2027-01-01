"""Read the metadata expressions of string annotations.

This module alone says what an expression in a metadata position means. Names,
attributes, literals, displays and calls of markers are read as live code would
evaluate them. Everything else is ``MISSING``.
"""

import ast
from collections.abc import Callable, Iterable, Iterator, Mapping
from functools import partial
from types import FunctionType
from typing import Any, Final, ForwardRef, cast

from magic_marker._names import (
    MISSING,
    AnnotationTooComplexError,
    class_member,
    member,
    name_parts,
)
from magic_marker.marker import Marker, MarkerMeta

type Lookup = Callable[[str], object]

# Types whose ``==`` is known to be harmless.
_CONSTANTS = (str, int, bool, float, bytes, complex)

# Tells that live access to an attribute would create a child marker.
_CHILD: Final = object()

_NO_FIELDS: Mapping[str | None, object] = {}


class _Written:
    """A marker that a string describes and that was not created."""

    __slots__ = ("cls", "fields", "make", "name", "node")

    def __init__(
        self,
        cls: type[Marker],
        name: str | None,
        make: "Callable[[_Written], object] | None",
        fields: Mapping[str | None, object] = _NO_FIELDS,
    ) -> None:
        """Take ``make`` to create it, if the string leaves nothing unknown.

        ``make`` is called with this object. ``fields`` are those that calls
        set, ``None`` if there are unknown ones.
        """
        self.cls = cls
        self.name = name
        self.make = make
        self.fields = fields
        self.node: ast.expr | None = None


class _Display:
    """A list, tuple, set or dictionary written in a string."""

    __slots__ = ("build", "items", "node")

    def __init__(
        self, build: Callable[[list[object]], object], items: list[object]
    ) -> None:
        """Take what makes the object from its items."""
        self.build = build
        self.items = items
        self.node: ast.expr | None = None


class _Unread:
    """An expression whose value only evaluating the string would tell."""

    __slots__ = ("lookup", "node")

    def __init__(self, node: ast.expr, lookup: Lookup) -> None:
        """Keep what is needed to say what it may be."""
        self.node = node
        self.lookup = lookup


# What stands in for an object that a string describes or that is unknown.
_STAND_INS = (_Written, _Display, _Unread)


def read_metadata(nodes: Iterable[ast.expr], lookup: Lookup) -> list[object]:
    """Read metadata expressions.

    Returns:
        Live objects, and stand-ins for what the string would create or what
        is unknown. Compare them with ``is_same_metadata``, create them with
        ``make_metadata`` and ask about the unknown with ``unread_source``.

    Raises:
        AnnotationTooComplexError: An expression is nested too deeply.
        TypeError: A marker does not accept the arguments of a call.
        UnknownMarkerError: A marker class does not declare a path.
    """
    found: list[object] = []
    try:
        for node in nodes:
            if type(node) is ast.Name:
                value = lookup(node.id)
            elif type(node) is ast.Starred:
                found += _unpack(node, lookup)
                continue
            else:
                value = _read(node, lookup)
            if value is MISSING:
                value = _Unread(node, lookup)
            elif isinstance(value, (_Written, _Display)):
                value.node = node
            found.append(value)
    except RecursionError as error:
        raise AnnotationTooComplexError(str(error)) from error
    return found


def _unpack(node: ast.Starred, lookup: Lookup) -> Iterator[object]:
    """Read the items of ``*metadata``, like ``read_metadata``."""
    for value in _items((node,), lookup):
        if value is MISSING:
            yield _Unread(node, lookup)
            continue
        if isinstance(value, (_Written, _Display)):
            value.node = node
        yield value


def unread_source(value: object, *, extract: bool) -> str | None:
    """Return the source of a value if it leaves the answer open.

    A search needs to know only which marker is there, and the instances that
    other classes make are none. An extraction needs the object itself.
    """
    if isinstance(value, ForwardRef):
        # Python 3.14 puts it in place of a name that does not exist.
        return value.__forward_arg__
    if isinstance(value, _Unread):
        if not extract and _makes_no_marker(value):
            return None
    elif (
        not extract
        or not isinstance(value, (_Written, _Display))
        or is_known(value)
    ):
        return None
    return _unparse(cast("ast.expr", value.node))


def type_source(value: object) -> str:
    """Return the text of a type that a walk could not read."""
    if isinstance(value, str):
        return value
    return _unparse(cast("ast.expr", value))


def source_key(node: ast.expr) -> str:
    """Return a text that is equal for expressions written alike."""
    try:
        return ast.dump(node)
    except RecursionError as error:
        raise AnnotationTooComplexError(str(error)) from error


def _unparse(node: ast.expr) -> str:
    """Return the source of a syntax tree."""
    try:
        return ast.unparse(node)
    except RecursionError as error:
        raise AnnotationTooComplexError(str(error)) from error


def _makes_no_marker(value: _Unread) -> bool:
    """Check for a call of a class that has nothing to do with markers."""
    if not isinstance(value.node, ast.Call):
        return False
    cls = _read(value.node.func, value.lookup)
    return isinstance(cls, type) and not issubclass(cls, Marker)


def make_metadata(values: Iterable[object]) -> tuple[object, ...]:
    """Create what ``read_metadata`` described, if all of it is known.

    Raises:
        AnnotationTooComplexError: An expression is nested too deeply.
    """
    made: list[object] = []
    try:
        for value in values:
            if isinstance(value, _STAND_INS):
                if not is_known(value):
                    continue
                value = _make(value)
            made.append(value)
    except RecursionError as error:
        raise AnnotationTooComplexError(str(error)) from error
    return tuple(made)


def is_same_metadata(item: object, target: object) -> bool:
    """Compare metadata without invoking arbitrary ``__eq__`` methods."""
    if item is target:
        return True
    kind = type(item)
    if kind is type(target):
        if isinstance(item, Marker):
            other: Any = target
            return bool(item._marker_name == other._marker_name)
        # Equal constants need not be one object.
        return any(kind is constant for constant in _CONSTANTS) and (
            item == target
        )
    cls: object
    if isinstance(item, _Written):
        cls, name = item.cls, item.name
    elif isinstance(item, Marker):
        cls, name = kind, item._marker_name
    else:
        # A class is its own marker without a name.
        cls, name = item, None
    if cls is target:
        return name is None and isinstance(target, MarkerMeta)
    return (
        cls is type(target)
        and isinstance(target, Marker)
        and target._marker_name == name
    )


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


def _read(node: Any, lookup: Lookup) -> object:
    """Read one expression. No node has a subclass, so types are compared."""
    kind = type(node)
    if kind is ast.Name:
        return lookup(node.id)
    if kind is ast.Constant:
        return cast("object", node.value)
    if kind is ast.Attribute and (parts := name_parts(node)):
        return read_path(parts, lookup)
    if kind is ast.Call and type(node.func) is not ast.Call:
        value = _read(node.func, lookup)
        return value if value is MISSING else _call(value, node, lookup)
    return _read_steps(node, lookup)


def read_path(names: list[str], lookup: Lookup) -> object:
    """Read a name and the attributes after it, like ``read_metadata``."""
    value = lookup(names[0])
    if value is MISSING or len(names) == 1:
        return value
    return _attributes(value, names[1:])


def _read_steps(node: ast.expr, lookup: Lookup) -> object:
    """Follow attributes and calls from the name they start with."""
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


def is_known(value: object) -> bool:
    """Check that nothing about a value is left unknown."""
    if isinstance(value, _Written):
        return value.make is not None
    if isinstance(value, _Display):
        return all(map(is_known, value.items))
    return value is not MISSING and not isinstance(value, _Unread)


def _make(value: object) -> object:
    """Create what is only written. Live objects are returned."""
    if isinstance(value, _Written) and value.make is not None:
        return value.make(value)
    if isinstance(value, _Display):
        return value.build([_make(item) for item in value.items])
    return value


def _marker_class(value: object) -> type[Marker] | None:
    """Return the class of a marker, or a marker class itself."""
    if isinstance(value, MarkerMeta):
        return cast("type[Marker]", value)
    if isinstance(value, Marker):
        return type(value)
    return value.cls if isinstance(value, _Written) else None


def _marker_name(value: object) -> str | None:
    """Return the name of a marker. A class has none."""
    if isinstance(value, MarkerMeta):
        return None
    if isinstance(value, _Written):
        return value.name
    return value._marker_name if isinstance(value, Marker) else None


def _call(value: object, call: ast.Call, lookup: Lookup) -> object:
    """Read a call of a marker or of a marker class."""
    cls = _marker_class(value)
    if cls is None:
        return MISSING
    arguments = list(_items(call.args, lookup)) if call.args else []
    # ``None`` stands for ``**options``.
    keywords = {k.arg: _read(k.value, lookup) for k in call.keywords}
    make = None
    if (
        None not in keywords
        and is_known(value)
        and (_are_known(arguments) and _are_known(keywords.values()))
    ):
        named = cast("dict[str, object]", keywords)
        make = partial(_make_call, value, arguments, named)
    if value is cls:
        return _construct(cls, arguments, keywords, make)
    if cls._has_own_call:
        return MISSING
    # An unknown argument may be ``*options`` without any options.
    if arguments and any(item is not MISSING for item in arguments):
        raise TypeError("Only keyword arguments are allowed")
    _check_fields(value, cls, keywords)
    if isinstance(value, _Written):
        return _Written(cls, value.name, make, {**value.fields, **keywords})
    marker = cast("Marker", value)
    fields = cast("dict[str | None, object]", marker._fields())
    return _Written(cls, marker._marker_name, make, fields | keywords)


def _are_known(values: Iterable[object]) -> bool:
    """Check that nothing about some values is left unknown."""
    for value in values:
        if value is MISSING or isinstance(value, _STAND_INS):
            if not is_known(value):
                return False
    return True


def _make_call(
    value: object,
    arguments: list[object],
    keywords: dict[str, object],
    _written: _Written,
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
    make: Callable[[_Written], object] | None,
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
    given = {k: v for k, v in keywords.items() if k != parameter}
    if init is vars(Marker)["__init__"]:
        if any(argument is not MISSING for argument in arguments[1:]):
            raise TypeError("only the name of a marker is positional")
        _check_fields(cls, cls, given)
    fields = _construct_fields(init, given)
    if name is None:
        if cls is Marker:
            raise TypeError("Marker needs a name")
        return _Written(cls, None, make, fields)
    if not isinstance(name, str):
        if name is not MISSING and init is vars(Marker)["__init__"]:
            raise TypeError("the name of a marker is a string")
        return MISSING
    cls._check_path(name)
    return _Written(cls, name, make, fields)


def _construct_fields(
    init: object, keywords: dict[str | None, object]
) -> Mapping[str | None, object]:
    """Return the fields that a constructor sets.

    What another constructor does with its arguments is unknown.
    """
    if init is vars(Marker)["__init__"]:
        return keywords
    return {None: MISSING}


def _first_parameter(init: object) -> str | None:
    """Return what a constructor calls the parameter after ``self``."""
    code = getattr(init, "__code__", None)
    if code is None:
        return None
    count = code.co_argcount + code.co_kwonlyargcount
    return next(iter(code.co_varnames[1:count]), None)


def _check_fields(
    value: object, cls: type[Marker], keywords: Mapping[str | None, object]
) -> None:
    """Reject the keywords that a live marker would reject."""
    if keywords.keys() <= cls._plain_fields:
        return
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
    prefix = own = None
    if isinstance(value, MarkerMeta):
        cls = cast("type[Marker]", value)
    elif isinstance(value, Marker):
        cls, prefix, own = type(value), value._marker_name, value.__dict__
    elif isinstance(value, _Written):
        cls, prefix = value.cls, value.name
    else:
        return _follow(value, names)
    path = ".".join(names)
    taken = cls._taken
    if (
        taken is not None
        and taken.isdisjoint(names)
        and path[0] != "_"
        and "._" not in path
        # An attribute that this marker has and its class has not.
        and (own is None or names[0] not in own)
    ):
        # The usual case: each name makes a child of the one before.
        return _written_child(cls, prefix, path)
    return _follow(value, names)


def _follow(value: object, names: list[str]) -> object:
    """Read attributes one by one."""
    child: list[str] = []
    cls = _marker_class(value)
    for name in names:
        if cls is None:
            found = _plain(*member(value, name))
        elif name.startswith("_"):
            return MISSING
        elif child:
            found = _unmade_attribute(cls, name, _child_fields(cls))
        else:
            found = _marker_attribute(value, cls, name)
        if found is MISSING:
            return MISSING
        if found is _CHILD:
            cls._check_has_value(name)  # type: ignore[union-attr]
            child.append(name)
        else:
            value, child = found, []
            cls = _marker_class(value)
    if cls is None or not child:
        return value
    return _written_child(cls, _marker_name(value), ".".join(child))


def _written_child(
    cls: type[Marker], prefix: str | None, path: str
) -> _Written:
    """Describe the marker that a path leads to."""
    if prefix is not None:
        path = f"{prefix}.{path}"
    if cls._paths is not None:
        cls._check_path(path)
    return _Written(cls, path, _make_child)


def _make_child(written: _Written) -> object:
    """Create a marker that the string only names."""
    return written.cls(written.name)


def _marker_attribute(value: object, cls: type[Marker], name: str) -> object:
    """Read an attribute of a marker or of a marker class."""
    if isinstance(value, _Written):
        return _unmade_attribute(cls, name, value.fields)
    if isinstance(value, Marker) and name in vars(value):
        return vars(value)[name]
    found = class_member(cls, name)
    if found is not MISSING:
        return _plain(found, False, bound=value is not cls)
    if value is cls and class_member(type(cls), name) is not MISSING:
        # Class access also finds what the metaclass defines.
        return MISSING
    return _CHILD


def _child_fields(cls: type[Marker]) -> Mapping[str | None, object]:
    """Return the fields of a child marker, which is made from its name."""
    return _construct_fields(class_member(cls, "__init__"), {})


def _unmade_attribute(
    cls: type[Marker], name: str, fields: Mapping[str | None, object]
) -> object:
    """Read an attribute of a marker whose constructor has not run."""
    if name in fields:
        value = fields[name]
        # A stand-in would be a new object each time it is read.
        return MISSING if isinstance(value, _Display) else value
    if _assigns(cls, name):
        return MISSING
    if None in fields and cls._declares_field(name):
        return MISSING
    found = class_member(cls, name)
    return _CHILD if found is MISSING else _plain(found, False, bound=True)


def _plain(value: object, in_module: bool, *, bound: bool = False) -> object:
    """Leave out a class member that live access would transform."""
    if in_module or (isinstance(value, FunctionType) and not bound):
        return value
    return MISSING if hasattr(type(value), "__get__") else value
