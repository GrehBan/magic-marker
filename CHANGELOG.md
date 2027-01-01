# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Before 1.0 a minor version may break the API.

## [Unreleased]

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

[Unreleased]: https://github.com/GrehBan/magic-marker/commits/master
[0.1.0]: https://github.com/GrehBan/magic-marker/commit/4fff6c8
