# Design decisions

Each decision has a reason and a price. The table is the short form, and the
sections below explain the ones that are asked about.

| Decision | Reason | Price |
| --- | --- | --- |
| Strings are never evaluated | An annotation may refer to what does not exist yet, and inspecting a class should not run its text | Calls such as `Gt(0)` in a string stay unknown |
| A string means what the live annotation means | One rule to remember; `tests/test_parity.py` compares the two | A mistake in a string raises, instead of matching nothing |
| Unknown names match nothing by default | `Tree` in `"Annotated[Tree, key]"` may be imported for type checkers only | A misspelled *class* name is silent without `strict=True` |
| `strict` covers the whole annotation, not only its metadata | An unknown type may be an alias that carries the marker | Types imported for checkers only are errors too, if nothing was found |
| Names come from `owner`, there is no registry | No global state, and two modules may use the same name | The marker class must be visible from `owner` |
| `vars()` instead of `getattr` for names | `getattr` would run descriptors, and on a marker it would create a child | Attributes that only `getattr` can see are missed |
| Metadata is compared by identity | A foreign `__eq__` may do anything, and some return arrays | An equal but different object is not found |
| A search ignores the fields of a marker | The usual question is "is there a `MaxLen`", with any value | To ask for a value, read the metadata |
| Declared paths are optional | Free paths are handy in a prototype, declared ones catch misspellings | Without `paths` a misspelling is a new marker |
| A call returns a copy | A marker is shared by many annotations | A new object for each call |
| Markers and their classes are immutable | They are keys, and a changed key cannot be found | Making a marker takes about 0.2 µs longer |
| A marker class cannot be a dataclass | The constructor that `@dataclass` writes would take the name away | `TypeError` from the decorator |
| A field without a value is an error | It used to become a child marker silently | The names of fields are not paths |
| `shallow` is off by default | A marker at any depth is found unless you ask otherwise | `list[Annotated[...]]` counts for the whole field |
| pydantic is not imported | No dependencies, no import time | The adapter reads `__pydantic_fields__` through a protocol |
| Common annotations have a shortcut past the walk | They are most of all annotations, and the walk takes 2 to 4 times as long | Two ways to read them, which the tests compare |
| Results are not cached | A module may be changed or a model rebuilt, and an old answer would be wrong | Every call does the work again |

## Strings are never evaluated

Evaluating is what `typing.get_type_hints` does, and it is simpler: Python does
the work. There are two problems.

- **It fails as a whole.** One name that exists for type checkers only, and the
  class gives nothing but a `NameError`, although the marker is on another field.
- **It runs code.** `"Annotated[int, register(...)]"` registers again each time
  the class is inspected.

So a string is parsed and its names are looked up. What is lost is everything
that only running would tell: `Gt(0)`, `LIMITS[0]`, `A + B`. Markers would be lost
too, and they are the point, so their paths and calls are read by hand. The
[comparison](performance.md#against-other-ways) shows both sides.

## A string means what the live annotation means

Quoting an annotation must not change the answer. The rule decides many small
questions without a debate: in which order metadata comes, that equal members of
a union are merged, that `Field.size` is a value and no marker, that a wrong
keyword is an error. Where the rule cannot be kept, a strict extraction says so.

The price is that a mistake in a string is an exception during a search, and
not a silent miss. That is wanted: the same mistake without quotes would have
failed when the class was defined.

## Unknown names are silent, unless you ask

An unknown name is not a mistake by itself, because this is how
`TYPE_CHECKING` is meant to be used. A search that raised for each of them would
be useless for ordinary classes. But it may also be a misspelled `Secret`, and
nobody can tell the two apart. So there is a choice, and it is made by the
caller, who knows what a miss would cost:

- by default the name matches nothing;
- with `strict=True` it is an error if the answer depends on it;
- `find_unresolved` lists all of them.

A strict search also suspects unknown *types*, since `Tree` may be
`type Tree = Annotated[int, Secret]`. It suspects `Required` too, if it was not
imported at runtime: your module for type checkers may have an alias of that name.

## Names come from the owner

Version 0.1.0 had a global registry of marker classes. It found a class from any
module, and that was the trouble: two classes of one name got in each other's
way, and the answer depended on what had been imported before. Now a name means
what it means where it was written. The price is that `owner` has to be passed.

## What is compared

A search asks *which* marker is there, so class and name decide, and fields do
not. `==` between markers also compares the fields, because equal markers have to
be interchangeable in sets and dictionaries.

Any other object is compared by identity. `==` of a foreign class may do anything:
an array returns an array, a query builder returns a condition, and a slow one
takes its time. Numbers, strings and bytes are safe, so they are compared by
type and value. `1` and `True` are equal for Python and different as metadata.

## A class is a marker

`Annotated[str, Secret]` is the shortest way to say it, and the name of a class
is checked by every editor. `Secret` equals `Secret()` and nothing else.

An earlier version made `class Secret(Marker)` equal `Marker("Secret")`. Then two
classes named `Secret` were both equal to it and not to each other, and the size
of a set depended on the order of its items. A marker is now its class and its
path, and classes are compared by identity.

## Markers do not change

A marker is shared by every annotation that uses it, and it is a key in the
caches of `typing`. If one could be changed, all of these would change, and the
key could not be found again. So a call makes a copy, and both markers and their
classes reject assignment.

The values of the fields are yours. A list in a field can still be changed, and
then the promise is broken by the list.

## Children do not inherit fields

`Field.a(size=3).b` has the default size. A child is another marker that only
shares a prefix, as `query.page` and `query` are two things. Copying the values
would make `Field.a(size=3).b` and `Field.a.b` different, although they spell one
path.

## Two options instead of one setting

`shallow` and `strict` are arguments of each call and not a global setting. Two
libraries in one program may want different answers, and a reader of the call sees
what it does. Both are off by default: the default search finds a marker wherever
it is and accepts ordinary classes.

## Three adapters with the same functions

`magic_marker.dataclasses.find_fields` and the others have the same names on
purpose. What is a field differs, and the question does not. Guessing the kind of
class instead would make the answer depend on a decorator that the reader of the
call cannot see.

## Two ways to read an annotation

The walk answers everything. The shortcut answers the common cases two
to four times as fast and gives up on the rest. Two implementations can disagree, and this is
held in check in three ways:

- the shortcut may always return `None`, so it never has to guess;
- the walk is the reference, and a change starts there;
- [property tests](testing.md#the-shortcuts-against-the-walk) compare the two.

## What was left out

| Idea | Why not |
| --- | --- |
| A cache of results | The library cannot know when a module or a model changes. [Keeping the answer](recipes.md#keep-the-answer) takes two lines |
| `marker.annotate(str)`, which returns `Annotated[str, marker]` | A call is no type for checkers, and it is not run in a string. A [`type` alias](recipes.md#give-a-marked-type-a-name) does the same |
| A wildcard such as `Field.any` | The metadata tells it: `isinstance(item, Field)` |
| Inheritance between markers, so that `Base` finds `Child` | One class means one marker. Ask with `isinstance` after an extraction |
| A function or a module as `owner` | Names are looked up as a class body sees them. Any class of the module does |
| Filling in the type arguments of a base class | `typing.get_type_hints` does not do it either, see [limits](limits.md) |
