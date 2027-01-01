# Optimizations

What makes the library fast, why each trick is safe, and what was tried and
given up. The results are in the [performance report](performance.md).

## The ideas in short

What makes the common cases fast:

- **Classes leave first.** Most annotations are plain classes and carry
  nothing, so they are answered at once.
- **Common annotations take a shortcut.** See
  [the way of an annotation](architecture.md#the-way-of-an-annotation).
- **Most strings are not parsed.** If every name in `dict[str, list[User]]` is a
  class, there is no metadata in it, and `Annotated[str, Field.key]` can be
  taken apart at its commas. The parser would take 5 to 10 times as long.
- **Texts are kept.** The last 512 syntax trees are cached, and so are the texts
  that were taken apart. They depend on the text alone, so they can never be out
  of date.
- **Names are read on demand.** The module of the owner and its bases are
  looked at only when a string needs them. All fields of one owner share this.
- **No markers during a search.** Names are compared instead. This is also what
  keeps a search free of side effects.
- **Shared parts are visited once.** The time depends on the length of an
  annotation, and not on the number of ways through it.
- **A marker class knows its names.** When it is created, it notes which names
  are taken and which fields are plain values. One comparison then tells that
  each name in `Field.a.b.c` is a child, or that a call may set its fields
  without looking for properties.
- **Classes are asked through their markers.** Python reads an attribute of a
  class ten times as slowly if its metaclass has `__getattr__`.
- **Classes hash in C.** Python looks up classes all the time, in its own caches
  too, so marker classes keep the hash of `type`.
- **Cheap copies.** A call copies a marker without its constructor or the `copy`
  module.
- **Different markers have different hashes.** `typing` keeps annotations in a
  cache. If the hash left out the fields, each `Annotated[...]` would compare
  its marker with every other `Column(name=...)` in there. Two things are left
  out, because equal markers need equal hashes. One is a value that cannot be
  hashed or may equal such a one, as `frozenset({1}) == {1}`. The other is the
  fields of a marker without a name, if its class has a constructor that needs no
  arguments: the class may be equal to the marker, and only running the
  constructor would tell.
- **Less to do for pydantic.** Base classes are read only until every field has
  its owner. Pydantic keeps the metadata of a field apart from its type, and
  the search looks at both without putting `Annotated[...]` together again.

## Where the time goes

Some costs of Python 3.15 that decide what is worth the trouble, in
microseconds:

| Operation | Time |
| --- | ---: |
| A call of a Python function with arguments | 0.05 |
| Reading an attribute of a marker | 0.004 |
| Reading the same attribute of its class | 0.04 |
| `ast.parse("int")` | 1.6 |
| `ast.parse("Annotated[int, Field.a(size=1)]")` | 6.9 |
| `has_metadata(int, ...)`, all of it | 0.05 |

So a search for one annotation has room for a handful of calls, and a single
parsed string costs as much as a live class with eight attributes.

## The shortcut and the walk

| Annotation | Walk | Shortcut | |
| --- | ---: | ---: | ---: |
| `list[int]` | 0.68 | 0.27 | 2.5× |
| `Annotated[int, a]` | 0.84 | 0.21 | 3.9× |
| `Annotated[int, a] \| None` | 1.74 | 0.76 | 2.3× |
| `dict[str, list[Annotated[int, a]]]` | 1.95 | 1.07 | 1.8× |
| `"int"` | 1.68 | 0.69 | 2.4× |
| `"dict[str, list[int]]"` | 4.57 | 1.06 | 4.3× |
| `"Annotated[int, a]"` | 3.25 | 1.06 | 3.1× |
| `"Annotated[int, Field.a]"` | 4.16 | 1.54 | 2.7× |
| `"list[Annotated[int, b]]"` | 4.37 | 2.20 | 2.0× |

Microseconds, with the syntax trees and the split texts already in the cache.

## Strings without the parser

The first time a string is seen, parsing it is the largest part of the work.
Most strings do not need it:

| Text | `ast.parse` | Split by hand | |
| --- | ---: | ---: | ---: |
| `int` | 1.57 | 0.32 | 5× |
| `dict[str, list[int]]` | 5.64 | 0.57 | 10× |
| `Annotated[int, a]` | 3.92 | 0.60 | 7× |
| `Annotated[int, Field.a]` | 4.45 | 0.71 | 6× |

Is that safe? The text is not understood, only ruled out. If every name between
the brackets, commas and bars is a class, no metadata can be in it, whatever
the order. If a single piece is anything but a name, the parser decides.
`Annotated[...]` is split only if each part is a plain dotted name in ASCII,
since the parser normalizes other letters. With `strict=True` a text without
metadata is parsed, as only the parser knows whether it is a valid expression.

## Exponential time

`Pair = tuple[T, T]` nested 20 times has a million ways to its argument, and
version 0.2.0 went all of them in 4.6 s. Each shared part is now visited once:

| Annotation | 0.2.0 | Now |
| --- | ---: | ---: |
| `Pair[Pair[...]]` in a string, 20 levels | 4.6 s | 0.09 ms |
| A chain of 18 `type` aliases with `shallow=True`, each using the last one three times with the same argument | 1.8 s | 0.13 ms |
| The same, using it twice with different arguments | 0.9 s | 0.12 ms |

Generic aliases need more than that. In the last row no two uses are alike, as
each has another argument. But which parameters of an alias are read depends on
its body alone. So a search reads the body once, collects the arguments of all
uses, and visits those of a parameter that it has met.

An extraction cannot simply skip what it has seen, as
`tuple[Annotated[int, a], Annotated[int, a]]` has to give `a` twice, and Python
shares the two equal parts. It skips a part only if the visit before found
nothing in it. In aliases that are nested three deep it looks ahead with a search,
and leaves out a use without metadata.

## Different markers have different hashes

`typing` keeps every `Annotated[...]` in a dictionary. If all markers with one
name had one hash, `Column(name="id")` would be compared with each other
`Column(...)` in there. With 130 of them one `Annotated[...]` took 144 µs, and
with the fields in the hash it takes 3.5.

A hash has to agree with `==`, and this is where a simple solution goes wrong:

- `{1}` cannot be hashed and equals `frozenset({1})`, which can. Such values, and
  bytes for the same reason, count as `None`.
- The order of fields does not matter for `==`, so their hashes are combined
  with an operation that has no order.
- A nested marker counts with its class and name only, or a long chain of them
  would take long.
- A class equals the marker that it makes without arguments. If a constructor
  sets fields by itself, only running it would tell which ones. The fields are
  left out then, and such markers are compared one by one.

## Tried and given up

| Attempt | Result |
| --- | --- |
| A cache of results | Wrong answers after a module or a model has changed |
| `getattr(item, "__origin__")` for the form of a type | Faster, but it ran the code of foreign objects and never returned for some proxies. A test guards against it |
| `compile` instead of `ast.parse` | 3% |
| `attrgetter` for the fields of a dataclass | Slower: 1.16 µs instead of 0.81 |
| Creating the dictionaries of a walk only when needed | 1 to 2%, for more code |
| A class for the state of the shortcut | Slower than functions that pass a tuple |
| [mypyc](https://mypyc.readthedocs.io) for the search | About twice as fast before the shortcuts, which gave more. It would need a wheel for each platform and version, and `marker.py` cannot be compiled, as its metaclass is not supported |
| One large function instead of several small ones | It would save about 0.05 µs for each call, and no part could be tested or read alone |
