# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Before 1.0 a minor version may break the API.

## [Unreleased]

## [0.3.0] - 2027-01-01

### Added

- The documentation has pages of its own in `docs`: a guide, an API reference, more
  recipes, the inner workings, and reports on speed and quality. The tests run all
  examples and follow all links.
- `find_unresolved(cls)`, also in both adapters, lists everything that a search
  cannot read in a class. A strict search stops at the first such field.

### Changed

- **A strict search no longer trusts an unknown name because `typing` has it.**
  `Required[str]` with `Required` imported for type checkers only is an error
  now, as it may be an alias that carries the marker. `typing.Required` is not.
- `InitVar` is a type qualifier, so a shallow search looks through it.
- The name of a marker has to be a string: `MaxLen(80)` raises `TypeError` and
  says to use a keyword. Before, it made a marker that no search found.
- An `owner` that is not a class raises `TypeError` instead of an
  `AttributeError` about `__mro__`.
- Searches are two to five times as fast as in 0.2.0, and so is the first one in a
  class with string annotations. A string is not parsed if it only names classes,
  or if it is `Annotated[...]` with nothing but names and paths inside.
- `@dataclass` on a marker class raises `TypeError` at once. Before, making a
  marker failed with a misleading message.

### Fixed

- A search took exponential time for nested aliases that use a parameter twice,
  such as `Pair = tuple[T, T]`: 4.6 s for 20 levels. So did an extraction that
  found nothing.
- So did a shallow search of `type` aliases that each use the previous one several
  times with the same argument: 2 s for a chain of 18. With different arguments
  it still does, see `docs/limits.md`.
- An inherited field of a pydantic model took exponential time in the same way, and
  a string among the parameters of its `Callable` was overlooked.
- Aliases with `*Ts` or `**P`, such as `Row = tuple[*Ts]`, lost the metadata of
  their arguments in a string.
- The default of a type parameter was not read.
- `get_metadata` returned the metadata of `"A | A"` twice, where Python merges equal
  members.
- A quoted name inside a `type` alias from another module was looked up in the
  class that uses the alias, where it may be another marker.
- A string that starts with a star, as in `*args: "*tuple[...]"`, was not read.
- Metadata in an unquoted `InitVar[...]` was not found, even with `strict=True`.
- A `type` alias that raises something else than `NameError`, such as
  `type Bad = module.Missing`, broke the whole search.
- Reading a `functools.cached_property` of a marker changed its `repr` and
  equality, and a configured copy kept the old value.
- Markers that differ only in their fields had the same hash, and `typing` keeps
  annotations in a cache. With 130 different `Column(name=...)`, each
  `Annotated[...]` took 150 µs and the first search in a pydantic model 160 µs.
  Now it is 4 µs and 10 µs. A constructor that puts the marker into a set or a
  dictionary has to do so after the last field is set.
- `repr` and `==` of a marker with an empty slot never ended, unless the slot was
  annotated. Neither did `deepcopy` and `pickle` if the slot came from a base
  that is no marker class.
- A class that gives the slot of its base a value was not equal to its own marker.
- Inside its constructor a marker was equal to no other one, and its `repr` showed
  `_frozen`.

## [0.2.0] - 2027-01-01

Almost the whole API is new. Code written for 0.1.0 needs the changes listed
under *Changed* and *Removed*.

### Added

- **Searches.** `find_fields(cls, target)` lists the annotated attributes of a
  class that carry a marker, inherited ones included. `find_in_mapping` does the
  same for a dictionary of annotations.
- **Extraction.** `get_metadata` and `get_field_metadata` return the metadata
  itself, so one pass answers questions about several markers.
  `get_field_annotations` returns the annotations that the searches read.
- **Adapters.** `magic_marker.dataclasses` and `magic_marker.pydantic` offer the
  same functions for the fields of dataclasses and pydantic models. Pydantic is
  not a dependency.
- **Options of every search and extraction.** `shallow=True` stays out of
  containers such as `list`, `dict` and `Callable`. `strict=True` raises
  `UnresolvedAnnotationError` for a part that could not be read, instead of
  silently finding nothing.
- **Markers with fields.** `Field.title(max_len=80)` returns a configured copy.
  Pyright checks the keywords, and mypy does with the plugin
  `magic_marker.mypy_plugin`, which needs mypy 2.x (the `mypy` extra).
- **Classes as markers.** `class Secret(Marker)` can be used as metadata and as a
  target, and `Secret(size=1)` configures it.
- **Declared paths.** `class Request(Marker, paths=("body", "query.page"))`
  rejects any other path with `UnknownMarkerError`, also inside a string.
- `exists` on a marker and on a marker class, a shortcut for `has_metadata`.
- `M`, a short alias of `Marker`.
- Support for Python 3.13 and 3.14. Version 0.1.0 needed 3.15.
- The MIT license and the metadata of the package.

### Changed

- **Breaking:** `meta_annotation_exists` is now `has_metadata`, with the same
  order of arguments.
- **Breaking:** calling a marker configures it. In 0.1.0 a call registered its
  argument.
- **Breaking:** `marker.name` is a child marker like any other attribute. The
  path is shown by `repr`. `exists` and the names of fields cannot be used as
  paths.
- **Breaking:** markers and marker classes are immutable.
- **Breaking:** markers are compared by class, path and fields, not by identity.
  Two classes with the same name are different markers, and a class is not equal
  to `Marker` with its name.
- A metadata expression in a string means what the same live expression means,
  including calls of markers, literals, lists and dictionaries. A call that the
  live marker would reject raises `TypeError`. Nothing else in a string is run.
- `is_classvar` looks through `Annotated`, alias names and `ForwardRef`.
- `repr` of a marker shows the fields that were set.

### Removed

- **Breaking:** the marker registry: `MarkerRegistry`, `marker_qualname` and the
  registration of marker classes. A class in a string has to be visible from the
  owner.
- **Breaking:** `declared_annotations`. Use `get_field_annotations`.
- **Breaking:** `annotation_names`, `iter_annotation_refs`,
  `resolve_qualified_name`, `string_annotation_head` and the export of
  `MarkerMeta`. They were internal helpers.

### Fixed

In 0.1.0:

- Strings in class attributes were parsed as annotations, although they are
  default values.
- Inherited markers, and paths that start from a variable that holds a marker,
  were not found in a string.
- A string too deep for the parser silently matched nothing. It raises
  `AnnotationTooComplexError` now.
- The source distribution did not contain the package.

In code that was on GitHub before this release:

- The answer for a string depended on the attributes of the search target.
- A declared path could name an attribute of the metaclass, such as `mro`.
- A search inspected annotations that a subclass had replaced, and failed on a
  mistake in them.
- An inherited pydantic field was read with the names of the subclass, and an
  inherited key of a `TypedDict` from another module lost its markers.
- `Annotated[()]` in a string and a `type` alias that cannot be evaluated broke
  the whole search.
- A field without a default could not be set by a call, and reading it returned a
  child marker.
- Equality was not transitive, so the size of a set could depend on the order of
  its items.
- `get_metadata` repeated what a string inside a generic alias contains for each
  use of the alias. Found by the new property tests.

## [0.1.0] - 2026-12-31

The first version, never published as a package. It needed Python 3.15.

### Added

- `Marker` and its subclasses, with child markers made by attribute access.
- `meta_annotation_exists`, a search for a marker in an annotation, a string or a
  forward reference, without evaluating the string.
- `is_classvar` and `declared_annotations`.
- `MarkerRegistry`, and helpers that list and resolve the names in a string.

[Unreleased]: https://github.com/GrehBan/magic-marker/compare/8e6cb52...master
[0.3.0]: https://github.com/GrehBan/magic-marker/compare/a772fc3...8e6cb52
[0.2.0]: https://github.com/GrehBan/magic-marker/compare/4fff6c8...a772fc3
[0.1.0]: https://github.com/GrehBan/magic-marker/commit/4fff6c8
