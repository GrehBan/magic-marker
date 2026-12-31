"""Marker classes and registration helpers."""

from dataclasses import dataclass, field
from typing import ClassVar, Self, TypeAliasType, cast

type _MarkerType = TypeAliasType | type[Marker]
type _Marker = Marker | _MarkerType


def marker_qualname(marker: _Marker) -> str:
    """Return the registry-qualified name for a marker value or alias."""
    if isinstance(marker, TypeAliasType):
        return f"{marker.__module__}.{marker.__name__}"
    if isinstance(marker, Marker):
        cls = type(marker)
        return f"{cls.__module__}.{cls.__qualname__}.{marker.name}"
    return f"{marker.__module__}.{marker.__qualname__}"


@dataclass(slots=True)
class MarkerRegistry:
    """Store marker classes and their qualified names."""

    types: dict[str, _MarkerType] = field(default_factory=dict, init=False)

    def register(self, marker: _Marker) -> None:
        """Register a marker class or instance in the registry."""
        name = marker_qualname(marker)
        cls = type(marker) if isinstance(marker, Marker) else marker
        self.types[name] = cls

    def resolve(self, name: str, owner: type) -> _MarkerType | None:
        """Resolve a marker name absent from the owner's namespace."""
        if "." not in name:
            name = f"{owner.__module__}.{name}"
        return self.types.get(name)


class MarkerMeta(type):
    """Create dynamic marker attributes for missing class attributes."""

    def __getattr__(cls, name: str) -> Marker:
        """Create a marker for an unknown public class attribute."""
        if name.startswith("_"):
            raise AttributeError(name)
        return cast(type[Marker], cls)(name)


class Marker(metaclass=MarkerMeta):
    """Represent a named, chainable annotation marker."""

    __registry__: ClassVar[MarkerRegistry] = MarkerRegistry()

    def __init__(self, name: str) -> None:
        """Initialize a marker with a dotted name."""
        self.name = name

    def __init_subclass__(cls) -> None:
        """Register a marker subclass when it is defined."""
        super().__init_subclass__()
        Marker.__registry__.register(cls)

    def __getattr__(self, name: str) -> Self:
        """Create a child marker for an unknown public attribute."""
        if name.startswith("_"):
            raise AttributeError(name)
        return type(self)(f"{self.name}.{name}")

    def __call__(self, instance: _Marker) -> Self:
        """Register an instance or alias and return this marker."""
        self.__registry__.register(instance)
        return self

    def __repr__(self) -> str:
        """Return a readable representation of the marker."""
        return f"{type(self).__name__}({self.name!r})"
