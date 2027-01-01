"""Visit what an annotation contains, without evaluating strings."""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterable, Iterator, Mapping, Sequence
from functools import partial
from types import GenericAlias, ModuleType, UnionType
from typing import (
    Annotated,
    Any,
    ClassVar,
    Final,
    ForwardRef,
    Literal,
    NoDefault,
    NotRequired,
    Optional,
    ParamSpec,
    ReadOnly,
    Required,
    TypeAliasType,
    TypeVar,
    TypeVarTuple,
    Union,
    cast,
    get_args,
    get_origin,
)

from magic_marker._compat import partial_alias_value
from magic_marker._expression import is_known, read_metadata, source_key
from magic_marker._names import (
    BUILTINS,
    MISSING,
    ModuleNamespace,
    Namespace,
    member,
    name_parts,
    parse,
)

type AnyNamespace = Namespace | ModuleNamespace

# Forms of ``typing`` that wrap a type without containing it.
_WRAPPERS: dict[str, object] = {
    "Union": Union,
    "Optional": Optional,
    "ClassVar": ClassVar,
    "Final": Final,
    "Required": Required,
    "NotRequired": NotRequired,
    "ReadOnly": ReadOnly,
}
# A shallow walk passes through these and stops at everything else. They live
# as long as the program, so their ids tell them.
_PASSED = frozenset(map(id, (UnionType, *_WRAPPERS.values())))
# What an unresolved name is taken for: it may be imported for type checkers
# only. A strict search does not rely on it.
_FORMS = _WRAPPERS | {"Annotated": Annotated, "Literal": Literal}
_FORM_MODULES = (["typing"], ["typing_extensions"])

# What an entry of the stack is. Only the last three are yielded.
_OBJECT: Final = "object"
_NODE: Final = "node"
_END: Final = "end"
META: Final = "meta"
ALIAS: Final = "alias"
UNREAD: Final = "unread"

# The types of ``Annotated[...]``, and of ``ClassVar[...]`` and the like.
ANNOTATED: Final[Any] = type(Annotated[int, 0])
FORM: Final[Any] = type(ClassVar[int])
# An extraction looks ahead only in aliases that are nested so deeply. Few are,
# and looking takes as long as reading.
_NESTED = 3
_PARAMETERS = (TypeVar, TypeVarTuple, ParamSpec)
# Expressions that may be a part of a type and are not one themselves.
_PARTS = (ast.Constant, ast.List, ast.Tuple, ast.Starred)

NO_NAMES: Mapping[str, object] = {}


class Parts:
    """``Annotated[origin, *metadata]``, without the work of making one."""

    __slots__ = ("__metadata__", "__origin__")

    def __init__(self, origin: object, metadata: Iterable[object]) -> None:
        """Keep both under the names that ``Annotated`` uses."""
        self.__origin__ = origin
        self.__metadata__ = metadata


class _Scope:
    """What a part of an annotation is read with."""

    __slots__ = ("bindings", "expanding", "names", "namespace", "text")

    def __init__(
        self,
        names: Mapping[str, object] = NO_NAMES,
        namespace: AnyNamespace | None = None,
    ) -> None:
        """Hold the names of a forward reference.

        ``namespace`` replaces that of the owner, for a text that belongs to
        another module.
        """
        self.names = names
        self.namespace = namespace
        # Type arguments, and the aliases that are being expanded.
        self.bindings: Mapping[object, _Binding | _Slot] = {}
        self.expanding: frozenset[int] = frozenset()
        # The scope of strings and ``type`` aliases inside. Python puts no
        # type arguments into them, so they mean the same wherever the alias
        # around them is used.
        self.text = self

    def bind(
        self,
        bindings: Mapping[object, _Binding | _Slot],
        expanding: frozenset[int],
    ) -> _Scope:
        """Return this scope with other type arguments."""
        bound = _Scope(self.names, self.namespace)
        bound.bindings = bindings
        bound.expanding = expanding
        bound.text = self.text
        return bound


# What a type parameter stands for: entries of the stack with one scope.
type _Binding = tuple[str, Sequence[object], _Scope]


class _Slot:
    """What a type parameter stands for in all uses of its alias."""

    __slots__ = ("arguments", "is_read")

    def __init__(self) -> None:
        """Start without a use."""
        self.arguments: list[_Binding] = []
        # Whether the parameter was found where its arguments are visited.
        self.is_read = False


_ROOT = _Scope()


class _Walk:
    """Visit an annotation from left to right.

    A live object and a syntax tree of the same annotation take the same way:
    both end up in ``_form``, which says what is entered. ``type`` statements
    and equal strings are read once, which also ends recursive aliases.
    """

    # How much metadata was yielded that an extraction returns.
    _count = 0

    def __init__(
        self, namespace: Namespace, shallow: bool, repeats: bool
    ) -> None:
        """Read string names from ``namespace``."""
        self.namespace = namespace
        self.shallow = shallow
        self.repeats = repeats
        self._stack: list[tuple[str, Any, _Scope]] = []
        # The values keep the objects alive, so that their ids stay unique.
        self._seen: dict[tuple[object, _Scope], object] = {}
        # One scope for each module, or a recursive alias would never end.
        self._modules: dict[str, _Scope] = {}
        # One scope for each use of an alias that means the same.
        self._uses: dict[
            tuple[int, tuple[int, ...], _Scope],
            tuple[Sequence[object], _Scope],
        ] = {}
        # For a search, one scope for all uses of an alias.
        self._bodies: dict[tuple[int, _Scope], _Scope] = {}

    def __call__(self, annotation: object) -> Iterator[tuple[str, object]]:
        """Yield ``META`` and ``ALIAS`` entries that ``annotation`` has."""
        self._stack.append((_OBJECT, annotation, _ROOT))
        return self._visit()

    def _visit(self) -> Iterator[tuple[str, object]]:
        """Visit what is scheduled."""
        stack = self._stack
        while stack:
            kind, item, scope = stack.pop()
            if kind is _OBJECT:
                # Classes are the most common leaves.
                if not isinstance(item, type):
                    self._object(item, scope)
            elif kind is _NODE:
                self._node(item, scope)
            elif kind is _END:
                part, count = item
                if count == self._count:
                    self._is_new(id(part), part, scope)
            else:
                if self.repeats and kind is META and is_known(item):
                    self._count += 1
                yield kind, item

    def _push(self, kind: str, items: Iterable[object], scope: _Scope) -> None:
        """Schedule items before all others, in the given order."""
        entries = [(kind, item, scope) for item in items]
        entries.reverse()
        self._stack += entries

    def _is_new(self, key: object, item: object, scope: _Scope) -> bool:
        """Record an item and report whether it was not seen before."""
        if (key, scope) in self._seen:
            return False
        self._seen[key, scope] = item
        return True

    def _enter(self, item: object, scope: _Scope) -> bool:
        """Report whether to visit a part that several others may share.

        ``P = tuple[T, T]`` nested n times reaches its argument in 2**n ways.
        One visit is enough for a search. An extraction repeats the metadata,
        and leaves out a part only if the last visit gave none.
        """
        if not self.repeats:
            return self._is_new(id(item), item, scope)
        if (id(item), scope) in self._seen:
            return False
        self._stack.append((_END, (item, self._count), scope))
        return True

    def _object(self, item: Any, scope: _Scope) -> None:
        """Visit a live object other than a class."""
        # The exact type tells the most common forms faster than ``typing``.
        kind = type(item)
        if kind is GenericAlias or kind is FORM:
            self._generic(item, item.__origin__, item.__args__, scope)
        elif isinstance(item, str):
            self._source(item, scope)
        elif kind is ANNOTATED or kind is Parts:
            self._push(META, item.__metadata__, scope)
            if not isinstance(item.__origin__, type):
                self._stack.append((_OBJECT, item.__origin__, scope))
        elif (origin := get_origin(item)) is None:
            self._single(item, scope)
        else:
            self._generic(item, origin, get_args(item), scope)

    def _generic(
        self,
        item: object,
        origin: object,
        arguments: Sequence[object],
        scope: _Scope,
    ) -> None:
        """Visit a live ``origin[...]``."""
        if not isinstance(origin, TypeAliasType):
            # Classes carry nothing. They are the most common arguments.
            arguments = [a for a in arguments if not isinstance(a, type)]
            if not arguments:
                return
        # Only several arguments multiply the ways to what is inside.
        if len(arguments) < 2 or self._enter(item, scope):
            self._form(origin, _OBJECT, arguments, scope)

    def _single(self, item: Any, scope: _Scope) -> None:
        """Visit a live object that is not ``form[...]``."""
        if isinstance(item, TypeAliasType):
            body = self._alias_body(item, scope.text)
            if self._is_new(id(item), item, body[2]):
                self._stack += (body, (ALIAS, item, scope))
        elif isinstance(item, ForwardRef):
            self._forward_ref(item, scope)
        elif isinstance(item, _PARAMETERS):
            self._variable(item, scope)
        elif is_init_var(type(item)):
            # It has an argument, but is no generic alias.
            self._form(type(item), _OBJECT, (item.type,), scope)
        elif (
            isinstance(item, (list, tuple))
            and not self.shallow
            and self._is_new(id(item), item, scope)
        ):
            self._push(_OBJECT, item, scope)

    def _variable(self, variable: object, scope: _Scope) -> None:
        """Visit the arguments that a type parameter stands for, if any."""
        bound = scope.bindings.get(variable)
        if isinstance(bound, _Slot):
            if not bound.is_read:
                bound.is_read = True
                for argument in reversed(bound.arguments):
                    self._push(*argument)
        elif bound and self._enter(bound, scope):
            self._push(*bound)

    def _alias_body(
        self, alias: TypeAliasType, scope: _Scope
    ) -> tuple[str, object, _Scope]:
        """Return an entry for what an alias stands for.

        This runs the code of the alias, which may raise anything.
        """
        try:
            value = alias.__value__
        except Exception:
            # The names were looked up in the scope of the alias. Those of
            # the owner are not what its author meant.
            scope = self._module_scope(alias.__module__, scope)
            try:
                value = partial_alias_value(alias)
            except Exception:
                return UNREAD, alias.__name__, scope
        else:
            scope = self._home_scope(alias, scope)
        return _OBJECT, value, scope

    def _home_scope(self, alias: object, scope: _Scope) -> _Scope:
        """Return ``scope`` with the names that quotes in an alias mean."""
        module = cast("Any", alias).__module__
        namespace = scope.namespace or self.namespace
        if module == namespace.module:
            return scope
        return self._module_scope(module, scope)

    def _module_scope(self, module: str | None, scope: _Scope) -> _Scope:
        """Return ``scope`` with the names of a module, and no others."""
        name = module or ""
        if name not in self._modules:
            self._modules[name] = _Scope(namespace=ModuleNamespace(module))
        plain = self._modules[name]
        if scope.text is scope:
            return plain
        return plain.bind(scope.bindings, scope.expanding)

    def _node(self, node: Any, scope: _Scope) -> None:
        """Visit a node of a string annotation."""
        # No node has a subclass, and this is the fastest check.
        kind = type(node)
        if kind is ast.Name:
            self._reference(*self._resolve(node, [node.id], scope), scope)
        elif kind is ast.Subscript:
            self._subscript(node, scope)
        elif kind is ast.Constant:
            if isinstance(node.value, str):
                self._source(node.value, scope)
        elif kind is ast.BinOp and type(node.op) is ast.BitOr:
            members = union_members((node,), merge=self.repeats)
            self._push(_NODE, members, scope)
        elif kind is ast.Attribute and (parts := name_parts(node)):
            self._reference(*self._resolve(node, parts, scope), scope)
        else:
            if not self.shallow:
                self._push(_NODE, ast.iter_child_nodes(node), scope)
            if isinstance(node, ast.expr) and not isinstance(node, _PARTS):
                self._unread(node, scope)

    def _subscript(self, node: ast.Subscript, scope: _Scope) -> None:
        """Visit ``head[...]``."""
        arguments = subscript_arguments(node)
        parts = name_parts(node.value)
        if parts is None:
            if not self.shallow:
                self._push(_NODE, (node.value, *arguments), scope)
            self._unread(node, scope)
            return
        head, in_module = self._resolve(node.value, parts, scope)
        if head is Annotated:
            if not arguments:
                self._unread(node, scope)
                return
            if len(arguments) > 1:
                find = partial(self._name, scope=scope)
                metadata = read_metadata(arguments[1:], find)
                self._push(META, metadata, scope)
            self._stack.append((_NODE, arguments[0], scope))
        elif (parameters := _alias_parameters(head)) is not None:
            self._expand(head, parameters, arguments, scope)
        else:
            self._form(head, _NODE, arguments, scope, in_module)

    def _form(
        self,
        form: object,
        kind: str,
        arguments: Sequence[object],
        scope: _Scope,
        in_module: bool = True,
    ) -> None:
        """Visit ``form[...]``, live or written. ``Literal`` has no types."""
        if form is Literal:
            return
        if form is Union and kind is _NODE:
            nodes = cast("Sequence[ast.expr]", arguments)
            arguments = union_members(nodes, merge=self.repeats)
        if not self.shallow:
            # An alias follows its arguments.
            self._reference(form, in_module, scope)
            if (
                isinstance(form, TypeAliasType)
                and id(form) not in scope.expanding
            ):
                missing = form.__type_params__[len(arguments) :]
                for parameter in reversed(missing):
                    self._push(*self._default(form, parameter, {}, scope))
            self._push(kind, arguments, scope)
        elif isinstance(form, TypeAliasType):
            self._expand(form, form.__type_params__, arguments, scope, kind)
            self._stack.append((ALIAS, form, scope))
        elif is_passed(form) or is_init_var(form):
            self._push(kind, arguments, scope)

    def _expand(
        self,
        alias: object,
        parameters: Sequence[object],
        arguments: Sequence[object],
        scope: _Scope,
        kind: str = _NODE,
    ) -> None:
        """Visit a generic alias with its parameters bound to arguments."""
        if id(alias) in scope.expanding:
            return
        if not self.repeats:
            self._expand_once(alias, parameters, arguments, scope, kind)
            return
        if len(scope.expanding) >= _NESTED:
            # Aliases that use each other twice multiply, so nothing is
            # repeated that has no metadata.
            search = _Walk(self.namespace, self.shallow, repeats=False)
            search._expand_once(alias, parameters, arguments, scope, kind)
            found = list(search._visit())
            if not any(k is META and is_known(item) for k, item in found):
                # Only a strict extraction looks at these.
                for entry in reversed(found):
                    self._stack.append((*entry, scope))
                return
        use = id(alias), tuple(map(id, arguments)), scope
        if use not in self._uses:
            bindings = self._bind(alias, parameters, arguments, scope, kind)
            inner = scope.bind(bindings, scope.expanding | {id(alias)})
            # The arguments are kept so that their ids stay unique.
            self._uses[use] = arguments, inner
        inner = self._uses[use][1]
        if self._enter(inner, inner):
            self._push_body(alias, inner)

    def _push_body(self, alias: object, inner: _Scope) -> None:
        """Schedule what a generic alias stands for."""
        if isinstance(alias, TypeAliasType):
            self._stack.append(self._alias_body(alias, inner))
        else:
            self._stack.append((_OBJECT, alias, inner))

    def _expand_once(
        self,
        alias: object,
        parameters: Sequence[object],
        arguments: Sequence[object],
        scope: _Scope,
        kind: str,
    ) -> None:
        """Visit a generic alias for a search, its body only the first time.

        Aliases that use each other twice, with other arguments each time,
        have 2**n different uses. But which parameters are read depends on the
        body alone. So the arguments of all uses are collected, and those of a
        parameter that is read are visited.
        """
        use = id(alias), tuple(map(id, arguments))
        if not self._is_new(use, arguments, scope):
            return
        body = id(alias), scope.text
        inner = self._bodies.get(body)
        if inner is None:
            slots = {parameter: _Slot() for parameter in parameters}
            inner = scope.text.bind(slots, frozenset((id(alias),)))
            self._bodies[body] = inner
            self._push_body(alias, inner)
        bindings = self._bind(alias, parameters, arguments, scope, kind)
        for parameter, bound in bindings.items():
            slot = cast("_Slot", inner.bindings[parameter])
            slot.arguments.append(bound)
            if slot.is_read:
                self._push(*bound)

    def _bind(
        self,
        alias: object,
        parameters: Sequence[object],
        arguments: Sequence[object],
        scope: _Scope,
        kind: str,
    ) -> dict[object, _Binding]:
        """Tell what each parameter of an alias stands for."""
        if len(parameters) == 1 and not isinstance(parameters[0], TypeVar):
            # ``*Ts`` takes all, and so does ``**P`` without the brackets.
            return {parameters[0]: (kind, arguments, scope)}
        bindings: dict[object, _Binding] = {}
        # What a ``TypeVarTuple`` takes beyond one argument.
        extra = len(arguments) - len(parameters)
        start = 0
        for parameter in parameters:
            end = start + 1
            if isinstance(parameter, TypeVarTuple):
                end = max(start, end + extra)
            if start < len(arguments):
                bound = kind, arguments[start:end], scope
            else:
                bound = self._default(alias, parameter, bindings, scope)
            bindings[parameter] = bound
            start = end
        return bindings

    def _default(
        self,
        alias: object,
        parameter: object,
        bindings: Mapping[object, _Binding],
        scope: _Scope,
    ) -> _Binding:
        """Return what a parameter without an argument stands for.

        It may be one of the parameters before it, which ``bindings`` has, or
        use the alias itself, which would never end.
        """
        source = alias if isinstance(alias, TypeAliasType) else parameter
        expanding = scope.expanding | {id(alias)}
        scope = self._home_scope(source, scope.text)
        scope = scope.bind(dict(bindings), expanding)
        try:
            default = cast("Any", parameter).__default__
        except Exception:
            return UNREAD, (str(parameter),), scope
        return _OBJECT, () if default is NoDefault else (default,), scope

    def _forward_ref(self, item: ForwardRef, scope: _Scope) -> None:
        """Visit the text of a forward reference with its own names."""
        names = forward_names(item)
        namespace = forward_namespace(item)
        if names or namespace:
            if not self._is_new(id(item), item, _ROOT):
                return
            scope = _Scope(names, namespace or scope.namespace)
        self._source(item.__forward_arg__, scope)

    def _source(self, source: str, scope: _Scope) -> None:
        """Visit the syntax tree of a string annotation."""
        scope = scope.text
        if self._is_new(source, source, scope):
            root = parse(source)
            if root is not None:
                self._stack.append((_NODE, root, scope))
            else:
                self._stack.append((UNREAD, source, scope))

    def _reference(
        self, value: object, in_module: bool, scope: _Scope
    ) -> None:
        """Visit the value of a name used in a type position."""
        if value is MISSING or isinstance(value, type):
            return
        if is_type_value(value, in_module):
            self._stack.append((_OBJECT, value, scope))

    def _resolve(
        self, node: ast.expr, parts: list[str], scope: _Scope
    ) -> tuple[object, bool]:
        """Resolve a dotted name in a type position."""
        namespace = scope.namespace or self.namespace
        found = look_up(parts, namespace, scope.names)
        if found[0] is not MISSING or parts[0] in BUILTINS:
            return found
        form = _assumed_form(parts)
        # A name alone may as well be that of an alias with a marker.
        if form is MISSING or len(parts) == 1:
            self._unread(node, scope)
        return form, True

    def _unread(self, node: ast.expr, scope: _Scope) -> None:
        """Tell that a part of a string says nothing to this walk."""
        self._stack.append((UNREAD, node, scope))

    def _name(self, name: str, scope: _Scope) -> object:
        """Look up a name used in a metadata position."""
        if name in scope.names:
            return scope.names[name]
        return (scope.namespace or self.namespace).find(name)


def union_members(
    nodes: Sequence[ast.expr], *, merge: bool
) -> Sequence[ast.expr]:
    """Return the members of a union in a string.

    Python merges equal members, so an extraction leaves out those that are
    written alike. A search does not care.
    """
    members: list[ast.expr] = []
    stack = list(reversed(nodes))
    while stack:
        node = stack.pop()
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            stack += (node.right, node.left)
        else:
            members.append(node)
    # Comparing them takes time, and members of different kinds differ.
    if not merge or len(members) == len(set(map(type, members))):
        return members
    return list({source_key(node): node for node in members}.values())


def walk(
    annotation: object, namespace: Namespace, shallow: bool, *, repeats: bool
) -> Iterator[tuple[str, object]]:
    """Yield the metadata and the ``type`` aliases of an annotation.

    A shallow walk enters only ``Annotated``, unions, type qualifiers, type
    aliases and forward references. Otherwise every argument is entered.
    Without ``repeats`` what several parts share may be yielded only once.

    Yields:
        ``META`` or ``ALIAS``, and the object. Metadata read from a string may
        be a stand-in, see ``read_metadata``. ``UNREAD`` comes with the text or
        the syntax tree of a type that could not be read.
    """
    return _Walk(namespace, shallow, repeats)(annotation)


def resolve_type(
    parts: list[str], namespace: AnyNamespace, names: Mapping[str, object]
) -> tuple[object, bool]:
    """Resolve a dotted name in a type position, ``names`` first.

    An unknown name that ``typing`` has is taken for the form of ``typing``.

    Returns:
        The value or ``MISSING``, and whether a module holds it.
    """
    value, in_module = look_up(parts, namespace, names)
    if value is MISSING:
        return _assumed_form(parts), True
    return value, in_module


def look_up(
    parts: list[str], namespace: AnyNamespace, names: Mapping[str, object]
) -> tuple[object, bool]:
    """Resolve a dotted name without assuming anything."""
    first = parts[0]
    if first in names:
        value, in_module = names[first], True
    else:
        value, in_module = namespace.lookup(first)
    for part in parts[1:]:
        value, in_module = member(value, part)
    return value, in_module


def _assumed_form(parts: list[str]) -> object:
    """Return the form of ``typing`` that an unknown name probably means."""
    if len(parts) == 1 or parts[:-1] in _FORM_MODULES:
        return _FORMS.get(parts[-1], MISSING)
    return MISSING


def is_passed(form: object) -> bool:
    """Check for a form that a shallow walk looks through."""
    return id(form) in _PASSED


def is_init_var(form: object) -> bool:
    """Check for ``dataclasses.InitVar``, without importing its module.

    Nobody can have one before the module is loaded.
    """
    module = sys.modules.get("dataclasses")
    return module is not None and form is module.InitVar


def is_type_value(value: object, in_module: bool) -> bool:
    """Check that a name stands for a type.

    Plain values in a class body are field defaults, not annotations.
    """
    return in_module or not isinstance(value, (str, list, tuple))


def forward_names(reference: ForwardRef) -> Mapping[str, object]:
    """Return the objects that Python 3.14 stores with a reference."""
    names = getattr(reference, "__extra_names__", None)
    return names if isinstance(names, dict) else NO_NAMES


def forward_namespace(reference: ForwardRef) -> ModuleNamespace | None:
    """Return the names of the module that a reference says it belongs to.

    A ``TypedDict`` records it, because its subclasses do not inherit from it.
    """
    module = reference.__forward_module__
    if isinstance(module, ModuleType):
        module = module.__name__
    return ModuleNamespace(module) if module in sys.modules else None


def subscript_arguments(node: ast.Subscript) -> list[ast.expr]:
    """Return the expressions between the brackets."""
    inner = node.slice
    return inner.elts if isinstance(inner, ast.Tuple) else [inner]


def _alias_parameters(head: object) -> tuple[object, ...] | None:
    """Return the parameters of an alias made without a ``type`` statement.

    ``typing.List`` and ``typing.Callable`` have an origin too, but nothing to
    bind.
    """
    if isinstance(head, type) or get_origin(head) is None:
        return None
    return getattr(head, "__parameters__", None) or None
