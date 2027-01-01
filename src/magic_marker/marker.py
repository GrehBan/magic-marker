"""Marker objects used as annotation metadata."""

from collections.abc import Callable, Iterable, Mapping, Set
from functools import cached_property
from types import FunctionType, MemberDescriptorType, MethodType
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Concatenate,
    Never,
    Protocol,
    Self,
    cast,
    dataclass_transform,
    overload,
)

from magic_marker._compat import class_annotations
from magic_marker._names import MISSING, class_member

# mypy takes this name for true, and nothing else does.
MYPY = False


class UnknownMarkerError(AttributeError):
    """Raised for a marker path that its class does not declare.

    A field without a value is not a path either.
    """


def _positional_field(*, default: str | None, kw_only: bool) -> Any:
    """Mark a field for static checkers; never called at runtime."""


# ``Marker`` and its metaclass block assignment, and these go around it.
_new = object.__new__
_set = object.__setattr__
_delete = object.__delattr__
_set_class = type.__setattr__
# Methods that decide what runs when a class or a marker is called.
_HOOKS = frozenset(("__init__", "__new__", "__call__"))

# Values of these types may equal one that cannot be hashed:
# ``frozenset({1}) == {1}`` and ``b"a" == bytearray(b"a")``.
_LOOSE = (bytes, memoryview, Set, Mapping)


def _to_hash(value: object) -> object:
    """Return what is hashed for the value of a field.

    Any marker can be hashed, so a value that cannot be counts as ``None``. So
    does a value that may equal such a one: equal markers need equal hashes.
    """
    if isinstance(value, tuple):
        return tuple(map(_to_hash, value))
    if isinstance(value, Marker):
        # Without its fields, or nested markers would take long.
        name = value._marker_name
        return type(value) if name is None else (type(value), name)
    if isinstance(value, _LOOSE):
        return None
    try:
        hash(value)
    except TypeError:
        return None
    return value


def _needs_argument(function: object) -> bool:
    """Check for a parameter without a default, apart from ``self``."""
    if not isinstance(function, FunctionType):
        return False
    code = function.__code__
    optional = len(function.__defaults__ or ())
    named = len(function.__kwdefaults__ or ())
    return code.co_argcount - optional > 1 or code.co_kwonlyargcount > named


def _make_child[T: Marker](
    source: type[T] | T, cls: type[T], name: str, path: str
) -> T:
    """Make a marker from its path alone, as ``cls(path)`` does.

    Every access to an unknown attribute gets here. ``source`` is the class or
    its marker. Python reads an attribute of a marker ten times as fast as one
    of a class whose metaclass has ``__getattr__``.
    """
    if not source._is_simple:
        source._check_has_value(name)
        return cls(path)
    made = _new(cls)
    if name in made._bare:
        made._check_has_value(name)
    if made._paths is not None:
        made._check_path(path)
    _set(made, "_marker_name", path)
    return made


@dataclass_transform(
    kw_only_default=True,
    field_specifiers=(_positional_field,),
)
class MarkerMeta(type):
    """Create marker attributes for missing class attributes.

    Markers and their classes are keys and are shared by annotations, so they
    do not change once they are made.
    """

    # Hidden, because checkers would take these for the signature of every
    # constructor and accept any assignment.
    if not TYPE_CHECKING:

        def __init__(cls, *args: Any, **kwargs: Any) -> None:
            """Seal the class after its ``__init_subclass__`` has run."""
            super().__init__(*args)
            if len(cls.__bases__) > 1 or not _HOOKS.isdisjoint(vars(cls)):
                cls._read_hooks()
            _set_class(cls, "_sealed", True)

        def _read_hooks(cls) -> None:
            """Tell what runs when the class or its markers are called."""
            base = Marker if cls.__bases__ != (object,) else cls
            init = class_member(cls, "__init__")
            # Whether nothing but ``Marker.__init__`` runs for a new marker.
            simple = (
                init is vars(base)["__init__"]
                and class_member(cls, "__new__") is MISSING
            )
            sets_fields = not simple and not _needs_argument(init)
            own_call = (
                class_member(cls, "__call__") is not vars(base)["__call__"]
            )
            _set_class(cls, "_is_simple", simple)
            _set_class(cls, "_has_own_call", own_call)
            _set_class(cls, "_sets_fields", sets_fields)

        def __call__(cls, *args: Any, **kwargs: Any) -> Any:
            """Make a marker that only its constructor can change."""
            if cls._is_simple:
                return super().__call__(*args, **kwargs)
            made = cls.__new__(cls, *args, **kwargs)
            if isinstance(made, cls):
                _set(made, "_frozen", False)
                made.__init__(*args, **kwargs)
                _delete(made, "_frozen")
            return made

        def __setattr__(cls, name: str, value: object) -> None:
            """Reject a change, except for what Python itself stores."""
            cls._check_sealed(name)
            super().__setattr__(name, value)

        def __delattr__(cls, name: str) -> None:
            """Reject a change, except for what Python itself stores."""
            cls._check_sealed(name)
            super().__delattr__(name)

        def _check_sealed(cls, name: str) -> None:
            """Raise ``AttributeError`` once the class is complete.

            Raise ``TypeError`` for the decorator ``dataclass``, whose
            constructor would leave out the name and assign the fields.
            """
            if name.startswith("__dataclass_"):
                raise TypeError(
                    f"{cls.__name__} cannot be a dataclass: the annotations "
                    f"of a marker class are its fields already"
                )
            dunder = name.startswith("__") and name.endswith("__")
            if "_sealed" in vars(cls) and not dunder:
                raise AttributeError(
                    f"cannot change {name!r}: marker classes are immutable"
                )

    def __getattr__[T](cls: type[T], name: str) -> T:
        """Create a marker for an unknown public class attribute."""
        if name.startswith("_"):
            raise AttributeError(
                f"type object {cls.__name__!r} has no attribute {name!r}"
            )
        # Only ``Marker`` and its subclasses have this metaclass.
        return _make_child(cls, cls, name, name)  # type: ignore[type-var]

    def __eq__(cls, other: object) -> bool:
        """Compare a class with a marker of its own that has no name.

        ``Secret`` equals ``Secret()`` if the constructor is given no fields.
        Two classes are equal only if they are the same one.
        """
        if not isinstance(other, Marker):
            return NotImplemented
        if type(other) is not cls or other._marker_name is not None:
            return False
        if cls._is_simple:
            return not other._fields()
        try:
            return other == cls()
        except TypeError:
            # The constructor needs an argument.
            return False

    # Python looks up classes all the time, so this stays the one in C.
    __hash__ = type.__hash__


# Bases of a marker class and of its metaclass that cannot change.
_BUILT_IN = (object, type, MarkerMeta)


if TYPE_CHECKING:

    class MarkerCall:
        """Give calling a marker the keywords of its class's constructor.

        The overloads are for static checkers: ``P`` is what the constructor
        takes after the name, so a call is checked against the fields. At
        runtime this is the method ``Marker.__call__``.
        """

        @overload
        def __get__[T: Marker, **P](
            self,
            instance: T,
            owner: Callable[Concatenate[str, P], T],
        ) -> Callable[P, T]: ...

        @overload
        def __get__[T: Marker, **P](
            self,
            instance: T | None,
            owner: Callable[P, T],
        ) -> Callable[P, T]: ...

        def __get__[T: Marker](
            self,
            instance: T | None,
            owner: Callable[..., T],
        ) -> Callable[..., T]:
            """Return the function that configures a copy of ``instance``."""
            ...

    class IExists(Protocol):
        """The signature of ``Marker.exists``."""

        def __call__(
            self,
            annotation: object,
            owner: type,
            *,
            shallow: bool = False,
            strict: bool = False,
        ) -> bool:
            """Check whether ``annotation`` contains the marker.

            A shortcut for ``has_metadata`` with the marker as the target.

            Args:
                annotation: Annotation object or string to inspect.
                owner: Class whose namespace is used for string name
                    resolution.
                shallow: Stay out of containers, as in ``has_metadata``.
                strict: Report what cannot be resolved, as in
                    ``has_metadata``.

            Returns:
                Whether the marker was found.

            Raises:
                AnnotationTooComplexError: A string annotation is nested too
                    deeply.
                TypeError: A string calls a marker with arguments that it
                    rejects.
                UnknownMarkerError: A string names a path that its marker class
                    does not declare.
                UnresolvedAnnotationError: With ``strict``, the marker was not
                    found and a part of a string was not read.
            """
            ...


class Exists:
    """Search for a marker, or for a class that is used as one.

    The name is taken from the paths, so ``marker.exists`` is never a child.
    """

    # ``introspection`` imports this module, and puts its search here.
    search: ClassVar[Callable[..., bool]]

    def __get__(
        self, instance: "Marker | None", marker_class: "type[Marker]"
    ) -> "IExists":
        """Return the search for what the attribute was read from."""
        target = marker_class if instance is None else instance
        return cast("IExists", MethodType(Exists.search, target))


class Marker(metaclass=MarkerMeta):
    """Represent a named, chainable annotation marker.

    By default every public attribute names a child marker. A subclass can
    declare its paths, and then any other path is an error::

        class Request(Marker, paths=("body", "query.page")):
            pass

    Calling a marker returns a configured copy of it. Keywords name the
    attributes that the class or the instance already has::

        class Field(Marker):
            max_len: int = 0

        Field.title(max_len=80)

    A subclass is a marker too, and a search for ``Field`` finds it. Calling
    the class without a name configures this marker: ``Field(max_len=80)``.
    """

    # ``None`` means that any path is allowed.
    _paths: ClassVar[frozenset[str] | None] = None
    # Annotated fields and slots without a default.
    _bare: ClassVar[frozenset[str]] = frozenset()
    # Whether attributes may change; an instance has its own only while it is
    # being made.
    _frozen: ClassVar[bool] = True
    _is_simple: ClassVar[bool]
    # Whether a marker does something else when it is called.
    _has_own_call: ClassVar[bool]
    # Whether a call without arguments may give a marker with fields, which
    # then equals the class.
    _sets_fields: ClassVar[bool]
    # The slots in use, also those of a base that is no marker class.
    _field_slots: ClassVar[dict[str, MemberDescriptorType]] = {}
    # What an instance may keep besides its name and fields: ``_frozen``, and
    # the value of each ``cached_property`` that was read.
    _internal_names: ClassVar[frozenset[str]] = frozenset(("_frozen",))
    # Whether ``vars`` shows the name, the fields and nothing else.
    _is_flat: ClassVar[bool] = True
    # Fields that a call may set without running code of a subclass.
    _plain_fields: ClassVar[frozenset[str]] = frozenset()
    # Names that are no paths, ``None`` if other bases may still add some.
    _taken: ClassVar[frozenset[str] | None] = None
    if MYPY:
        # mypy 2.5 recurses without end on a generic ``__get__`` behind
        # ``__call__``, so it gets a signature that accepts any keyword.
        def __call__(self, **fields: Any) -> Self:  # pyright: ignore
            """Return a copy of the marker with these fields replaced."""

    elif TYPE_CHECKING:
        __call__: ClassVar[MarkerCall] = MarkerCall()

    if TYPE_CHECKING:
        # Keeps the name positional in the constructors that checkers
        # build for subclasses without their own ``__init__``.
        _marker_name: str | None = _positional_field(
            default=None, kw_only=False
        )

    exists: ClassVar[Exists] = Exists()

    def __init_subclass__(cls, *, paths: Iterable[str] | None = None) -> None:
        """Record the paths declared by a marker subclass.

        Args:
            paths: Dotted names to allow, added to those of the parent. A
                path also allows its prefixes.

        Raises:
            TypeError: ``paths`` is a single string.
            ValueError: A path cannot be reached by attribute access.
        """
        super().__init_subclass__()
        slots, cached = cls._find_stores()
        if slots or cached or not cls._is_flat:
            _set_class(cls, "_field_slots", slots)
            _set_class(cls, "_internal_names", frozenset(("_frozen", *cached)))
            _set_class(cls, "_is_flat", not slots and not cached)
        bare = cls._find_bare()
        if bare or cls._bare:
            _set_class(cls, "_bare", bare)
        _set_class(cls, "_plain_fields", cls._find_plain_fields())
        _set_class(cls, "_taken", cls._find_taken())
        if paths is None:
            return
        if isinstance(paths, str):
            raise TypeError("paths must be a collection of names, not a str")
        declared = set(cls._paths or ())
        for path in paths:
            parts = cls._split_declaration(path)
            declared.update(
                ".".join(parts[:end]) for end in range(1, len(parts) + 1)
            )
        _set_class(cls, "_paths", frozenset(declared))

    @classmethod
    def _find_stores(cls) -> tuple[dict[str, MemberDescriptorType], set[str]]:
        """Return the slots and the names of cached properties in use."""
        bases: Iterable[type] = reversed(cls.__mro__)
        slots: dict[str, MemberDescriptorType] = {}
        cached: set[str] = set()
        if len(cls.__bases__) == 1:
            # The only base knows its own, and no other class adds any.
            bases = (cls,)
            if not cls._is_flat:
                slots = dict(cls._field_slots)
                cached = set(cls._internal_names) - {"_frozen"}
        for base in bases:
            members = vars(base)
            if slots or cached:
                # A class hides what its bases have under the same name.
                for name in members.keys() & (slots.keys() | cached):
                    slots.pop(name, None)
                    cached.discard(name)
            for name, value in members.items():
                if isinstance(value, cached_property):
                    cached.add(name)
                # Builtin types have such members too, which are no slots.
                elif (
                    isinstance(value, MemberDescriptorType)
                    and "__slots__" in members
                ):
                    slots[name] = value
        return slots, cached

    @classmethod
    def _find_bare(cls) -> frozenset[str]:
        """Return the fields that the class gives no value.

        These are annotations and slots.
        """
        names = {
            name
            for name in (*cls._field_slots, *class_annotations(cls))
            if not name.startswith("_")
        }
        return frozenset(
            name
            for name in names | cls._bare
            # A slot is a member of the class, but holds no value.
            if name in cls._field_slots or class_member(cls, name) is MISSING
        )

    @classmethod
    def _find_plain_fields(cls) -> frozenset[str]:
        """Return the fields that are set without a property or a hook."""
        for base in cls.__mro__:
            if base is Marker or base is object:
                continue
            if "__setattr__" in vars(base):
                return frozenset()
        bases, plain = cls.__mro__[::-1], set[str]()
        if len(cls.__bases__) == 1:
            # The only base knows its own.
            bases, plain = (cls,), set(cls._plain_fields)
        for base in bases:
            # Other bases may still change, so their fields are not listed.
            is_sealed = isinstance(base, MarkerMeta) and base is not Marker
            for name, value in vars(base).items():
                if name[0] == "_":
                    continue
                if is_sealed and not hasattr(type(value), "__get__"):
                    plain.add(name)
                else:
                    plain.discard(name)
        # A call does not take these for fields.
        return frozenset((plain | cls._bare) - {"marker_name", "exists"})

    @classmethod
    def _find_taken(cls) -> frozenset[str] | None:
        """Return the public names that attribute access does not turn down.

        These are the attributes of the class and of its metaclass, and what
        the methods assign to an instance.
        """
        metaclass: type = type(cls)
        bases: tuple[type, ...] = (*cls.__mro__, *metaclass.__mro__)
        taken = set(cls._bare)
        if (
            len(cls.__bases__) == 1
            and type(cls) is MarkerMeta
            and cls._taken is not None
        ):
            # The only base knows its own.
            bases = (cls,)
        for base in bases:
            if not isinstance(base, MarkerMeta) and base not in _BUILT_IN:
                return None
            members = vars(base)
            assigned = members.get("__static_attributes__", ())
            for name in (*members, *assigned):
                if name[0] != "_":
                    taken.add(name)
        return (cls._taken or frozenset()) | taken

    @classmethod
    def _check_has_value(cls, name: str) -> None:
        """Raise ``UnknownMarkerError`` for a field without a value."""
        if name in cls._bare:
            raise UnknownMarkerError(
                f"{name!r} is a field of {cls.__name__} without a value"
            )

    @classmethod
    def _split_declaration(cls, path: str) -> list[str]:
        """Split a declared path, rejecting parts that are not markers."""
        parts = path.split(".")
        for index, part in enumerate(parts):
            if not part.isidentifier() or part.startswith("_"):
                raise ValueError(f"invalid marker path: {path!r}")
            # Class access also finds what the metaclass defines.
            owners = (cls,) if index else (cls, type(cls))
            if part in cls._bare or any(
                class_member(o, part) is not MISSING for o in owners
            ):
                raise ValueError(f"{part!r} in {path!r} is already in use")
        return parts

    @classmethod
    def _check_path(cls, path: str) -> None:
        """Raise ``UnknownMarkerError`` for a path that is not declared."""
        if cls._paths is not None and path not in cls._paths:
            raise UnknownMarkerError(
                f"{cls.__name__} does not declare {path!r}"
            )

    def __init__(
        self, marker_name: str | None = None, **fields: object
    ) -> None:
        """Initialize a marker with a dotted name and the given fields.

        Without a name it is the marker that the class itself is.

        Raises:
            TypeError: ``Marker`` itself has no name, the name is no string,
                or a keyword names no field.
            UnknownMarkerError: The class does not declare this name.
        """
        if marker_name is not None:
            if not isinstance(marker_name, str):
                raise TypeError(
                    f"a marker name is a string, not {marker_name!r}: fields "
                    f"are given by keyword"
                )
            if self._paths is not None:
                self._check_path(marker_name)
        elif type(self) is Marker:
            raise TypeError("Marker needs a name")
        _set(self, "_marker_name", marker_name)
        if fields:
            self._set_fields(fields)

    if not TYPE_CHECKING:

        def __call__(self, *args: Any, **fields: Any) -> Self:
            """Return a copy of the marker with these fields replaced."""
            if args:
                raise TypeError("Only keyword arguments are allowed")
            if "marker_name" in fields:
                raise TypeError("marker_name is reserved")
            made = self.__copy__()
            made._set_fields(fields)
            return made

    def __getattr__(self, name: str) -> Self:
        """Create a child marker for an unknown public attribute."""
        if name.startswith("_"):
            raise AttributeError(
                f"{type(self).__name__!r} object has no attribute {name!r}"
            )
        parent = self._marker_name
        path = name if parent is None else f"{parent}.{name}"
        return _make_child(self, type(self), name, path)

    if not TYPE_CHECKING:

        def __setattr__(self, name: str, value: object) -> None:
            """Set a field while the marker is being made."""
            if self._frozen:
                self._reject_change(name)
            super().__setattr__(name, value)

        def __delattr__(self, name: str) -> None:
            """Delete a field while the marker is being made."""
            if self._frozen:
                self._reject_change(name)
            super().__delattr__(name)

        def _reject_change(self, name: str) -> Never:
            """Raise ``AttributeError``, as the marker is complete."""
            raise AttributeError(
                f"cannot change {name!r}: markers are immutable, "
                f"call the marker to get a changed copy"
            )

    def _set_fields(self, fields: dict[str, object]) -> None:
        """Replace fields, rejecting what is not one."""
        if fields.keys() <= self._plain_fields:
            if self._is_flat:
                marker: Any = self
                marker.__dict__.update(fields)
                return
            for name, value in fields.items():
                _set(self, name, value)
            return
        # A property or a hook of a subclass may assign other attributes.
        was_frozen = self._frozen
        if was_frozen:
            _set(self, "_frozen", False)
        for name, value in fields.items():
            if not self._is_field(name):
                raise TypeError(f"unexpected keyword {name!r}")
            setattr(self, name, value)
        if was_frozen:
            _delete(self, "_frozen")

    def _is_field(self, name: str) -> bool:
        """Check that ``name`` is data that a call may replace."""
        declared = self._declares_field(name)
        return name in vars(self) if declared is None else declared

    @classmethod
    def _declares_field(cls, name: str) -> bool | None:
        """Check for a field of the class, ``None`` if it has no such name."""
        if name.startswith("_") or name in vars(Marker):
            return False
        found = class_member(cls, name)
        if found is MISSING:
            return True if name in cls._bare else None
        # A method has ``__get__`` only; slots and properties set too.
        kind = type(found)
        return not hasattr(kind, "__get__") or hasattr(kind, "__set__")

    def __eq__(self, other: object) -> bool:
        """Compare markers by class, name and extra attributes."""
        if type(self) is type(other):
            if self._is_flat and self.__dict__ == other.__dict__:
                return True
            # The state includes the name.
            return self._state() == cast("Self", other)._state()
        return False if isinstance(other, Marker) else NotImplemented

    def __copy__(self) -> Self:
        """Return an equal marker, without calling its constructor."""
        made = _new(type(self))
        if self._is_flat:
            marker: Any = made
            marker.__dict__.update(self._state())
            return made
        for name, value in self._state().items():
            _set(made, name, value)
        return made

    def __deepcopy__(self, memo: dict[int, Any]) -> Self:
        """Return an equal marker with copies of the values of its fields."""
        # Whoever calls this has loaded the module.
        from copy import deepcopy

        made = memo[id(self)] = self.__copy__()
        for name, value in self._fields().items():
            kind = type(value)
            if kind is not str and kind is not int:
                _set(made, name, deepcopy(value, memo))
        return made

    def __getstate__(self) -> dict[str, object]:
        """Return what ``__setstate__`` needs to make an equal marker."""
        return dict(self._state())

    def __setstate__(self, state: object) -> None:
        """Restore a pickled or deeply copied marker.

        Version 0.2.0 wrote the slots apart from the other fields.
        """
        parts = state if isinstance(state, tuple) else (state,)
        for part in cast("tuple[dict[str, object] | None, ...]", parts):
            for name, value in (part or {}).items():
                _set(self, name, value)

    def _fields(self) -> dict[str, object]:
        """Return the attributes that were set, except for the name."""
        state = self._state()
        return {k: v for k, v in state.items() if k != "_marker_name"}

    def _state(self) -> dict[str, object]:
        """Return the name and the fields that were set, not to be changed."""
        marker: Any = self
        state: dict[str, object] = marker.__dict__
        if self._is_flat and "_frozen" not in state:
            return state
        internal = self._internal_names
        state = {k: v for k, v in state.items() if k not in internal}
        for name, slot in self._field_slots.items():
            try:
                # Unlike plain access, this never ends in ``__getattr__``.
                state[name] = slot.__get__(self)
            except AttributeError:
                continue
        return state

    def __hash__(self) -> int:
        """Hash the class, the name and the fields, as ``==`` compares them.

        ``typing`` keeps annotations in a cache, where markers with one hash
        are compared one by one. Those that differ in a field are common.
        """
        cls = type(self)
        name = self._marker_name
        # A marker without a name may be equal to its class.
        mixed = hash(cls) if name is None else hash((cls, name))
        if self._is_flat and len(self.__dict__) == 1:
            return mixed
        if name is None and self._sets_fields:
            # The class cannot tell which fields its constructor sets.
            return mixed
        for key, value in self._state().items():
            if key != "_marker_name":
                kind = type(value)
                if kind is not str and kind is not int:
                    value = _to_hash(value)
                # Combined in this way, their order does not matter.
                mixed ^= hash((key, value))
        return mixed

    def __repr__(self) -> str:
        """Return the name and the fields that were set."""
        name = self._marker_name
        parts = [] if name is None else [repr(name)]
        parts += [
            f"{key}={value!r}"
            for key, value in self._state().items()
            if key != "_marker_name"
        ]
        return f"{type(self).__name__}({', '.join(parts)})"


# ``__init_subclass__`` does not run for the class itself.
_set_class(Marker, "_taken", Marker._find_taken())
