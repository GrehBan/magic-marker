"""Visit what an annotation contains, without evaluating strings."""

from __future__ import annotations

import ast
import builtins
import sys
from collections.abc import Iterable, Iterator, Mapping
from functools import partial
from types import ModuleType, UnionType
from typing import (
    Annotated,
    Any,
    ClassVar,
    Final,
    ForwardRef,
    Literal,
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

from magic_marker._compat import partial_alias_value
from magic_marker._expression import read_metadata
from magic_marker._names import (
    MISSING,
    ModuleNamespace,
    Namespace,
    member,
    name_parts,
    parse,
)

type AnyNamespace = Namespace | ModuleNamespace

# Forms that wrap a type without containing it. A shallow walk passes through
# them and stops at everything else.
_WRAPPERS: dict[str, object] = {
    "Union": Union,
    "Optional": Optional,
    "ClassVar": ClassVar,
    "Final": Final,
    "Required": Required,
    "NotRequired": NotRequired,
    "ReadOnly": ReadOnly,
}
# What an unresolved name means: it may be imported for type checkers only.
_FORMS = _WRAPPERS | {"Annotated": Annotated, "Literal": Literal}
_FORM_MODULES = (["typing"], ["typing_extensions"])
_BUILTINS = vars(builtins)

# What an entry of the stack is. Only the last three are yielded.
_OBJECT: Final = "object"
_NODE: Final = "node"
META: Final = "meta"
ALIAS: Final = "alias"
UNREAD: Final = "unread"

# Expressions that may be a part of a type and are not one themselves.
_PARTS = (ast.Constant, ast.List, ast.Tuple, ast.Starred)


class _Scope:
    """What a part of an annotation is read with."""

    __slots__ = ("bindings", "expanding", "names", "namespace", "text")

    def __init__(
        self,
        bindings: Mapping[object, tuple[str, object, _Scope]],
        expanding: frozenset[int],
        names: Mapping[str, object],
        namespace: AnyNamespace | None = None,
        text: _Scope | None = None,
    ) -> None:
        """Hold type arguments, open aliases and forward reference names.

        ``namespace`` replaces that of the owner, for a text that belongs to
        another module. ``text`` is the scope of strings and ``type`` aliases
        inside: Python puts no type arguments into them, so they mean the same
        wherever the alias around them is used.
        """
        self.bindings = bindings
        self.expanding = expanding
        self.names = names
        self.namespace = namespace
        if text is None:
            plain = not bindings and not expanding
            text = self if plain else _Scope({}, frozenset(), names, namespace)
        self.text: _Scope = text

    def inside(
        self, names: Mapping[str, object], namespace: AnyNamespace | None
    ) -> _Scope:
        """Return the scope of a text with names of its own."""
        return _Scope(
            self.bindings, self.expanding, names, namespace or self.namespace
        )


NO_NAMES: Mapping[str, object] = {}
_ROOT = _Scope({}, frozenset(), NO_NAMES)


class _Walk:
    """Visit an annotation from left to right.

    A live object and a syntax tree of the same annotation take the same way:
    both end up in ``_form``, which says what is entered. ``type`` statements
    and equal strings are read once, which also ends recursive aliases.
    """

    def __init__(self, namespace: Namespace, shallow: bool) -> None:
        """Read string names from ``namespace``."""
        self.namespace = namespace
        self.shallow = shallow
        self._stack: list[tuple[str, object, _Scope]] = []
        # The values keep the objects alive, so that their ids stay unique.
        self._seen: dict[tuple[object, _Scope], object] = {}

    def __call__(self, annotation: object) -> Iterator[tuple[str, object]]:
        """Yield ``META`` and ``ALIAS`` entries that ``annotation`` has."""
        stack = self._stack
        stack.append((_OBJECT, annotation, _ROOT))
        while stack:
            kind, item, scope = stack.pop()
            if kind is _OBJECT:
                # Classes are the most common leaves.
                if not isinstance(item, type):
                    self._object(item, scope)
            elif kind is _NODE:
                self._node(cast("ast.AST", item), scope)
            else:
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

    def _object(self, item: object, scope: _Scope) -> None:
        """Visit a live object other than a class."""
        if isinstance(item, str):
            self._source(item, scope)
        elif (origin := get_origin(item)) is not None:
            if origin is Annotated:
                annotated = cast("Any", item)
                self._push(META, annotated.__metadata__, scope)
                self._stack.append((_OBJECT, annotated.__origin__, scope))
            else:
                self._form(origin, _OBJECT, get_args(item), scope)
        elif isinstance(item, TypeAliasType):
            scope = scope.text
            if self._is_new(id(item), item, scope):
                self._alias_body(item, scope)
                self._stack.append((ALIAS, item, scope))
        elif isinstance(item, ForwardRef):
            self._forward_ref(item, scope)
        elif isinstance(item, TypeVar):
            if item in scope.bindings:
                self._stack.append(scope.bindings[item])
        elif (
            isinstance(item, (list, tuple))
            and not self.shallow
            and self._is_new(id(item), item, scope)
        ):
            self._push(_OBJECT, item, scope)

    def _alias_body(self, alias: TypeAliasType, scope: _Scope) -> None:
        """Visit what an alias stands for, as far as it can be evaluated."""
        try:
            value = alias.__value__
        except NameError:
            # The names were looked up in the scope of the alias. Those of
            # the owner are not what its author meant.
            scope = scope.inside(NO_NAMES, ModuleNamespace(alias.__module__))
            try:
                value = partial_alias_value(alias)
            except NameError:
                self._stack.append((UNREAD, alias.__name__, scope))
                return
        self._stack.append((_OBJECT, value, scope))

    def _node(self, node: ast.AST, scope: _Scope) -> None:
        """Visit a node of a string annotation."""
        if isinstance(node, ast.Subscript):
            self._subscript(node, scope)
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                self._source(node.value, scope)
        elif (parts := name_parts(node)) is not None:
            found = self._resolve(cast("ast.expr", node), parts, scope)
            self._reference(*found, scope)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            self._push(_NODE, (node.left, node.right), scope)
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
        arguments: Iterable[object],
        scope: _Scope,
        in_module: bool = True,
    ) -> None:
        """Visit ``form[...]``, live or written. ``Literal`` has no types."""
        if form is Literal:
            return
        if not self.shallow:
            # An alias follows its arguments.
            self._reference(form, in_module, scope)
            self._push(kind, arguments, scope)
        elif isinstance(form, TypeAliasType):
            self._expand(form, form.__type_params__, arguments, scope, kind)
            self._stack.append((ALIAS, form, scope))
        elif form is UnionType or any(form is w for w in _WRAPPERS.values()):
            self._push(kind, arguments, scope)

    def _expand(
        self,
        alias: object,
        parameters: Iterable[object],
        arguments: Iterable[object],
        scope: _Scope,
        kind: str = _NODE,
    ) -> None:
        """Visit a generic alias with its parameters bound to arguments."""
        if id(alias) in scope.expanding:
            if not self.shallow:
                self._push(kind, arguments, scope)
            return
        bindings = {
            parameter: (kind, argument, scope)
            for parameter, argument in zip(parameters, arguments, strict=False)
        }
        inner = _Scope(
            bindings,
            scope.expanding | {id(alias)},
            scope.names,
            scope.namespace,
            scope.text,
        )
        if isinstance(alias, TypeAliasType):
            self._alias_body(alias, inner)
        else:
            self._stack.append((_OBJECT, alias, inner))

    def _forward_ref(self, item: ForwardRef, scope: _Scope) -> None:
        """Visit the text of a forward reference with its own names."""
        names = forward_names(item)
        namespace = forward_namespace(item)
        if names or namespace:
            if not self._is_new(id(item), item, _ROOT):
                return
            scope = scope.inside(names, namespace)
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
        if not isinstance(value, type) and is_type_value(value, in_module):
            self._stack.append((_OBJECT, value, scope))

    def _resolve(
        self, node: ast.expr, parts: list[str], scope: _Scope
    ) -> tuple[object, bool]:
        """Resolve a dotted name in a type position."""
        namespace = scope.namespace or self.namespace
        found = resolve_type(parts, namespace, scope.names)
        if found[0] is MISSING and parts[0] not in _BUILTINS:
            self._unread(node, scope)
        return found

    def _unread(self, node: ast.expr, scope: _Scope) -> None:
        """Tell that a part of a string says nothing to this walk."""
        self._stack.append((UNREAD, node, scope))

    def _name(self, name: str, scope: _Scope) -> object:
        """Look up a name used in a metadata position."""
        if name in scope.names:
            return scope.names[name]
        value = (scope.namespace or self.namespace).lookup(name)[0]
        return _BUILTINS.get(name, MISSING) if value is MISSING else value


def walk(
    annotation: object, namespace: Namespace, shallow: bool
) -> Iterator[tuple[str, object]]:
    """Yield the metadata and the ``type`` aliases of an annotation.

    A shallow walk enters only ``Annotated``, unions, type qualifiers, type
    aliases and forward references. Otherwise every argument is entered.

    Yields:
        ``META`` or ``ALIAS``, and the object. Metadata read from a string may
        be a stand-in, see ``read_metadata``. ``UNREAD`` comes with the text or
        the syntax tree of a type that could not be read.
    """
    return _Walk(namespace, shallow)(annotation)


def resolve_type(
    parts: list[str], namespace: AnyNamespace, names: Mapping[str, object]
) -> tuple[object, bool]:
    """Resolve a dotted name in a type position, ``names`` first.

    Returns:
        The value or ``MISSING``, and whether a module holds it.
    """
    first = parts[0]
    if first in names:
        value, in_module = names[first], True
    else:
        value, in_module = namespace.lookup(first)
    for part in parts[1:]:
        value, in_module = member(value, part)
    if value is MISSING and (len(parts) == 1 or parts[:-1] in _FORM_MODULES):
        return _FORMS.get(parts[-1], MISSING), True
    return value, in_module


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
    if get_origin(head) is None:
        return None
    return getattr(head, "__parameters__", None) or None
