"""Marker objects used as annotation metadata."""

from collections.abc import Callable, Iterable
from types import MemberDescriptorType
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Concatenate,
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


# ``Marker`` blocks assignment, and these go around it.
_set = object.__setattr__
_delete = object.__delattr__


def _make_child[T: Marker](cls: type[T], path: str) -> T:
    """Make a marker from its name alone, as ``cls(path)`` does.

    Every access to an unknown attribute gets here.
    """
    if not cls._is_simple:
        return cls(path)
    if cls._paths is not None:
        cls._check_path(path)
    made = object.__new__(cls)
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
            # Whether nothing but ``Marker.__init__`` runs when it is called.
            base = Marker if cls.__bases__ != (object,) else cls
            simple = (
                class_member(cls, "__init__") is vars(base)["__init__"]
                and class_member(cls, "__new__") is MISSING
            )
            type.__setattr__(cls, "_is_simple", simple)
            type.__setattr__(cls, "_sealed", True)

        def __call__(cls, *args: Any, **kwargs: Any) -> Any:
            """Make a marker that only its constructor can change."""
            if cls._is_simple and not kwargs:
                return super().__call__(*args)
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
            """Raise ``AttributeError`` once the class is complete."""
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
        if name in cls._bare:  # type: ignore[attr-defined]
            cls._check_has_value(name)  # type: ignore[attr-defined]
        return _make_child(cls, name)  # type: ignore[type-var]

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

    def __hash__(cls) -> int:
        """Hash like the marker without a name."""
        return hash((id(cls), None))


def marker_key(value: object) -> tuple[type, str | None] | None:
    """Return the class and name that identify a marker.

    A class is its own marker without a name.
    """
    if isinstance(value, Marker):
        return type(value), value._marker_name
    return (value, None) if isinstance(value, MarkerMeta) else None


def same_key(
    one: tuple[type, str | None] | None, other: tuple[type, str | None] | None
) -> bool:
    """Compare what ``marker_key`` returns, classes by identity."""
    if one is None or other is None:
        return False
    return one[0] is other[0] and one[1] == other[1]


class MarkerCall:
    """Give calling a marker the keywords of its class's constructor.

    The overloads are for static checkers: ``P`` is what the constructor
    takes after the name, so a call is checked against the fields.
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
        if instance is None:
            return owner

        def configure(*args: object, **kwargs: object) -> T:
            if args:
                raise TypeError("Only keyword arguments are allowed")
            if "marker_name" in kwargs:
                raise TypeError("marker_name is reserved")
            configured = instance.__copy__()
            _set(configured, "_frozen", False)
            configured._set_fields(kwargs)
            _delete(configured, "_frozen")
            return configured

        return configure


if TYPE_CHECKING:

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

    def __get__(
        self, instance: "Marker | None", marker_class: "type[Marker]"
    ) -> "IExists":
        """Return the search for what the attribute was read from."""
        target = marker_class if instance is None else instance

        def exists(
            annotation: object,
            owner: type,
            *,
            shallow: bool = False,
            strict: bool = False,
        ) -> bool:
            # Imported here because ``introspection`` imports this module.
            from magic_marker.introspection import has_metadata

            return has_metadata(
                annotation, target, owner, shallow=shallow, strict=strict
            )

        return exists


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
    # Annotated fields without a default.
    _bare: ClassVar[frozenset[str]] = frozenset()
    # Whether attributes may change; an instance has its own only while it is
    # being made.
    _frozen: ClassVar[bool] = True
    _is_simple: ClassVar[bool]
    if MYPY:
        # mypy 2.5 recurses without end on a generic ``__get__`` behind
        # ``__call__``, so it gets a signature that accepts any keyword.
        def __call__(self, **fields: Any) -> Self:  # pyright: ignore
            """Return a copy of the marker with these fields replaced."""

    else:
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
        cls._bare = cls._find_bare()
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
        cls._paths = frozenset(declared)

    @classmethod
    def _find_bare(cls) -> frozenset[str]:
        """Return the annotated fields that the class gives no value."""
        names = {n for n in class_annotations(cls) if not n.startswith("_")}
        return frozenset(
            name
            for name in names | cls._bare
            # A slot is a member of the class, but holds no value.
            if (found := class_member(cls, name)) is MISSING
            or isinstance(found, MemberDescriptorType)
        )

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
            TypeError: ``Marker`` itself has no name, or a keyword names no
                field.
            UnknownMarkerError: The class does not declare this name.
        """
        if marker_name is not None:
            if self._paths is not None:
                self._check_path(marker_name)
        elif type(self) is Marker:
            raise TypeError("Marker needs a name")
        _set(self, "_marker_name", marker_name)
        if fields:
            self._set_fields(fields)

    def __getattr__(self, name: str) -> Self:
        """Create a child marker for an unknown public attribute."""
        if name.startswith("_"):
            raise AttributeError(
                f"{type(self).__name__!r} object has no attribute {name!r}"
            )
        cls = type(self)
        if name in cls._bare:
            cls._check_has_value(name)
        if self._marker_name is not None:
            name = f"{self._marker_name}.{name}"
        return _make_child(cls, name)

    if not TYPE_CHECKING:

        def __setattr__(self, name: str, value: object) -> None:
            """Set a field while the marker is being made."""
            self._check_thawed(name)
            super().__setattr__(name, value)

        def __delattr__(self, name: str) -> None:
            """Delete a field while the marker is being made."""
            self._check_thawed(name)
            super().__delattr__(name)

        def _check_thawed(self, name: str) -> None:
            """Raise ``AttributeError`` once the marker is complete."""
            if self._frozen:
                raise AttributeError(
                    f"cannot change {name!r}: markers are immutable, "
                    f"call the marker to get a changed copy"
                )

    def _set_fields(self, fields: dict[str, object]) -> None:
        """Replace fields, rejecting what is not one."""
        for key, value in fields.items():
            if not self._is_field(key):
                raise TypeError(f"unexpected keyword {key!r}")
            setattr(self, key, value)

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
        if not isinstance(other, Marker):
            return NotImplemented
        # The state includes the name.
        return type(self) is type(other) and self._state() == other._state()

    def __copy__(self) -> Self:
        """Return an equal marker, without calling its constructor."""
        made = object.__new__(type(self))
        for name, value in self._state().items():
            _set(made, name, value)
        return made

    def __setstate__(self, state: object) -> None:
        """Restore a pickled or deeply copied marker, slots included."""
        parts = state if isinstance(state, tuple) else (state,)
        for part in cast("tuple[dict[str, object] | None, ...]", parts):
            for name, value in (part or {}).items():
                _set(self, name, value)

    def _fields(self) -> dict[str, object]:
        """Return the attributes that were set, except for the name."""
        state = self._state()
        return {k: v for k, v in state.items() if k != "_marker_name"}

    def _state(self) -> dict[str, object]:
        """Return all attributes of the instance, not to be changed."""
        # Unlike ``vars``, this also covers ``__slots__``.
        state: Any = object.__getstate__(self)
        if not isinstance(state, tuple):
            return cast("dict[str, object]", state)
        return {k: v for part in state if part for k, v in part.items()}

    def __hash__(self) -> int:
        """Hash by marker class and name."""
        return hash((id(type(self)), self._marker_name))

    def __repr__(self) -> str:
        """Return the name and the fields that were set."""
        name = self._marker_name
        parts = [] if name is None else [repr(name)]
        parts += [f"{key}={value!r}" for key, value in self._fields().items()]
        return f"{type(self).__name__}({', '.join(parts)})"
