"""Marker objects used as annotation metadata."""

from collections.abc import Iterable
from typing import ClassVar, Self, cast


class UnknownMarkerError(AttributeError):
    """Raised for a marker path that its class does not declare."""


class MarkerMeta(type):
    """Create marker attributes for missing class attributes."""

    def __getattr__[T](cls: type[T], name: str) -> T:
        """Create a marker for an unknown public class attribute."""
        if name.startswith("_"):
            raise AttributeError(name)
        # Only ``Marker`` and its subclasses have this metaclass.
        return cast("T", cast("type[Marker]", cls)(name))


class Marker(metaclass=MarkerMeta):
    """Represent a named, chainable annotation marker.

    By default every public attribute names a child marker. A subclass can
    declare its paths, and then any other path is an error::

        class Request(Marker, paths=("body", "query.page")):
            pass
    """

    # ``None`` means that any path is allowed.
    _paths: ClassVar[frozenset[str] | None] = None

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
            # ``name`` is an instance attribute, so it cannot be a child.
            owners = list(cls.__mro__)
            if not index:
                # Class access also finds what the metaclass defines.
                owners.extend(type(cls).__mro__)
            taken = any(part in vars(owner) for owner in owners)
            if taken or (index and part == "name"):
                raise ValueError(f"{part!r} in {path!r} is already in use")
        return parts

    @classmethod
    def _check_path(cls, path: str) -> None:
        """Raise ``UnknownMarkerError`` for a path that is not declared."""
        if cls._paths is not None and path not in cls._paths:
            raise UnknownMarkerError(
                f"{cls.__name__} does not declare {path!r}"
            )

    def __init__(self, name: str) -> None:
        """Initialize a marker with a dotted name.

        Raises:
            UnknownMarkerError: The class does not declare ``name``.
        """
        self._check_path(name)
        self.name = name

    def __getattr__(self, name: str) -> Self:
        """Create a child marker for an unknown public attribute."""
        if name.startswith("_"):
            raise AttributeError(name)
        return type(self)(f"{self.name}.{name}")

    def __eq__(self, other: object) -> bool:
        """Compare markers of the same class by name and extra attributes."""
        if not isinstance(other, Marker) or type(other) is not type(self):
            return NotImplemented
        # Unlike ``vars``, the state also covers ``__slots__``.
        return object.__getstate__(self) == object.__getstate__(other)

    def __hash__(self) -> int:
        """Hash by marker class and name."""
        return hash((type(self), self.name))

    def __repr__(self) -> str:
        """Return a readable representation of the marker."""
        return f"{type(self).__name__}({self.name!r})"

    def exists(
        self, annotation: object, owner: type, *, shallow: bool = False
    ) -> bool:
        """Check whether ``annotation`` contains this marker.

        A shortcut for ``has_metadata`` with this marker as the target.
        The method takes its name from the paths, so ``marker.exists`` is
        never a child marker.

        Args:
            annotation: Annotation object or string to inspect.
            owner: Class whose namespace is used for string name resolution.
            shallow: Stay out of containers, as in ``has_metadata``.

        Returns:
            Whether the marker was found.

        Raises:
            AnnotationTooComplexError: A string annotation is nested too
                deeply.
            UnknownMarkerError: A string names a path that its marker class
                does not declare.
        """
        # Imported here because ``introspection`` imports this module.
        from magic_marker.introspection import has_metadata

        return has_metadata(annotation, self, owner, shallow=shallow)
