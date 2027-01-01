"""Marker objects used as annotation metadata."""

from collections.abc import Callable, Iterable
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

from magic_marker._names import MISSING, class_member

# mypy takes this name for true, and nothing else does.
MYPY = False


class UnknownMarkerError(AttributeError):
    """Raised for a marker path that its class does not declare."""


def _positional_field(*, default: str | None, kw_only: bool) -> Any:
    """Mark a field for static checkers; never called at runtime."""


@dataclass_transform(
    kw_only_default=True,
    field_specifiers=(_positional_field,),
)
class MarkerMeta(type):
    """Create marker attributes for missing class attributes."""

    def __getattr__[T](cls: type[T], name: str) -> T:
        """Create a marker for an unknown public class attribute."""
        if name.startswith("_"):
            raise AttributeError(
                f"type object {cls.__name__!r} has no attribute {name!r}"
            )
        # Only ``Marker`` and its subclasses have this metaclass.
        return cls(name)  # type: ignore[call-arg]

    def __eq__(cls, other: object) -> bool:
        """Compare a subclass with the marker that it stands for.

        ``class M(Marker)`` equals ``Marker("M")``. Two classes are equal only
        if they are the same one.
        """
        if not isinstance(other, Marker):
            return NotImplemented
        if not same_marker(cls, other):
            return False
        if type(other).__init__ is Marker.__init__:
            # Such a constructor sets no fields by itself.
            return not other._fields()
        name = None if other._marker_name is None else cls.__name__
        try:
            return other == type(other)(name)
        except TypeError:
            # The constructor needs more than a name.
            return False

    def __hash__(cls) -> int:
        """Hash like the marker that the class stands for."""
        key = _class_key(cls)
        return type.__hash__(cls) if key is None else _hash_key(key)


def marker_key(value: object) -> tuple[type, str] | None:
    """Return the class and name that identify a marker.

    A subclass of a marker class stands for the marker of its parent that has
    the name of the subclass, and so does an instance without a name.
    ``Marker`` itself stands for nothing.
    """
    if isinstance(value, Marker) and value._marker_name is not None:
        return type(value), value._marker_name
    cls = _class_marker(value)
    return None if cls is None else _class_key(cls)


def _class_key(cls: type) -> tuple[type, str] | None:
    """Return the key of the marker that a marker class stands for."""
    for base in cls.__bases__:
        if isinstance(base, MarkerMeta):
            return base, cls.__name__
    return None


def same_marker(one: object, other: object) -> bool:
    """Compare markers by class and name, without calling ``==``."""
    if isinstance(one, Marker) and isinstance(other, Marker):
        name = one._marker_name
        if name is not None and other._marker_name is not None:
            return type(one) is type(other) and name == other._marker_name
    classes = _class_marker(one), _class_marker(other)
    if None not in classes:
        # Classes of the same name may come from different modules.
        return classes[0] is classes[1]
    return same_key(marker_key(one), marker_key(other))


def same_key(
    one: tuple[type, str] | None, other: tuple[type, str] | None
) -> bool:
    """Compare what ``marker_key`` returns, classes by identity."""
    if one is None or other is None:
        return False
    return one[0] is other[0] and one[1] == other[1]


def _hash_key(key: tuple[type, str]) -> int:
    """Hash a key as ``same_key`` compares it, without hashing the class."""
    return hash((id(key[0]), key[1]))


def _class_marker(value: object) -> type | None:
    """Return the class that the value stands for, if it is such a marker."""
    if isinstance(value, MarkerMeta):
        return value
    if isinstance(value, Marker) and value._marker_name is None:
        return type(value)
    return None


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
            configured._set_fields(kwargs)
            return configured

        return configure


if TYPE_CHECKING:

    class IExists(Protocol):
        """The signature of ``Marker.exists``."""

        def __call__(
            self, annotation: object, owner: type, *, shallow: bool = False
        ) -> bool:
            """Check whether ``annotation`` contains the marker.

            A shortcut for ``has_metadata`` with the marker as the target.

            Args:
                annotation: Annotation object or string to inspect.
                owner: Class whose namespace is used for string name
                    resolution.
                shallow: Stay out of containers, as in ``has_metadata``.

            Returns:
                Whether the marker was found.

            Raises:
                AnnotationTooComplexError: A string annotation is nested too
                    deeply.
                TypeError: A string calls a marker with arguments that it
                    rejects.
                UnknownMarkerError: A string names a path that its marker class
                    does not declare.
            """
            ...


class Exists:
    """Search for a marker, or for the class that stands for one.

    The name is taken from the paths, so ``marker.exists`` is never a child.
    """

    def __get__(
        self, instance: "Marker | None", marker_class: "type[Marker]"
    ) -> "IExists":
        """Return the search for what the attribute was read from."""
        target = marker_class if instance is None else instance

        def exists(
            annotation: object, owner: type, *, shallow: bool = False
        ) -> bool:
            # Imported here because ``introspection`` imports this module.
            from magic_marker.introspection import has_metadata

            return has_metadata(annotation, target, owner, shallow=shallow)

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

    A subclass is a marker too, with its own name: ``Field`` equals
    ``Marker("Field")``, and a search for one finds the other. Calling the
    class without a name configures this marker: ``Field(max_len=80)``.
    """

    # ``None`` means that any path is allowed.
    _paths: ClassVar[frozenset[str] | None] = None
    if MYPY:
        # mypy 2.5 recurses without end on a generic ``__get__`` behind
        # ``__call__``, so it gets a signature that accepts any keyword.
        def __call__(self, **fields: Any) -> Self:  # pyright: ignore
            """Return a copy of the marker with these fields replaced."""

    else:
        __call__: ClassVar[MarkerCall] = MarkerCall()

    exists: ClassVar[Exists] = Exists()

    if TYPE_CHECKING:
        # Keeps the name positional in the constructors that checkers
        # build for subclasses without their own ``__init__``.
        _marker_name: str | None = _positional_field(
            default=None, kw_only=False
        )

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
    def _split_declaration(cls, path: str) -> list[str]:
        """Split a declared path, rejecting parts that are not markers."""
        parts = path.split(".")
        for index, part in enumerate(parts):
            if not part.isidentifier() or part.startswith("_"):
                raise ValueError(f"invalid marker path: {path!r}")
            # Class access also finds what the metaclass defines.
            owners = (cls,) if index else (cls, type(cls))
            if any(class_member(o, part) is not MISSING for o in owners):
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

        Without a name it stands for its class, as the class itself does.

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
        self._marker_name = marker_name
        if fields:
            self._set_fields(fields)

    def __getattr__(self, name: str) -> Self:
        """Create a child marker for an unknown public attribute."""
        if name.startswith("_"):
            raise AttributeError(
                f"{type(self).__name__!r} object has no attribute {name!r}"
            )
        if self._marker_name is not None:
            name = f"{self._marker_name}.{name}"
        return type(self)(name)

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
            return None
        # A method has ``__get__`` only; slots and properties set too.
        kind = type(found)
        return not hasattr(kind, "__get__") or hasattr(kind, "__set__")

    def __eq__(self, other: object) -> bool:
        """Compare markers by class, name and extra attributes."""
        if not isinstance(other, Marker):
            return NotImplemented
        if not same_marker(self, other):
            return False
        if self._marker_name == other._marker_name:
            return self._state() == other._state()
        return self._fields() == other._fields()

    def __copy__(self) -> Self:
        """Return an equal marker, without calling its constructor."""
        made = object.__new__(type(self))
        for name, value in self._state().items():
            object.__setattr__(made, name, value)
        return made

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
        name = self._marker_name
        cls = type(self)
        key = _class_key(cls) if name is None else (cls, name)
        return object.__hash__(self) if key is None else _hash_key(key)

    def __repr__(self) -> str:
        """Return a readable representation of the marker."""
        name = "" if self._marker_name is None else repr(self._marker_name)
        return f"{type(self).__name__}({name})"
