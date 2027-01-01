# Known limits

What the library does not do, why, and what to do instead.

## Expressions that only running would tell

Five expressions are not read in a string as in live code, all of them rare:

| Expression | Why |
| --- | --- |
| a marker of a class with its own `__call__`, when it is called | The result may be anything |
| `Field.exists`, `Field.a.exists` | A bound method is made on access |
| `Field.mro` | A method of the metaclass |
| `Field.a.times`, assigned by a constructor only | The constructor has not run |

They are left out. So is everything that is no marker and has to be computed:
`Gt(0)`, `MARKS[0]`, `1 + 1`. If a *marker* hides behind such an expression, a
search does not find it, and a strict search says so.

## Silent without `strict=True`

A marker that cannot be resolved is not reported by default. See
[Strict search](strict.md).

## Repeats in a union

Python reduces `A | A` to `A`, and so does `get_metadata` in a string if both are
written alike. Equal members that are written differently, or are in a nested
`Union[...]`, are returned twice. A search is not affected.

## Type arguments of a base class

With `class Child(Base[Annotated[int, secret]])` a field `x: T` of `Base` stays
`T`, as in `typing.get_type_hints`, and **`strict=True` does not report it**.
Pydantic does apply the arguments, so its models are not affected.

## Chains of generic aliases

With `shallow=True`, a chain of generic aliases takes exponential time if each one
uses the one before it twice with *different* arguments:

```python
type A1[T] = T | None
type A2[T] = A1[T] | A1[list[T]]
type A3[T] = A2[T] | A2[list[T]]
```

Ten such levels take 12 ms, 14 take 0.14 s and 18 take 2.7 s, about three times
as long as in 0.2.0. With equal
arguments, without parameters, or without `shallow` there is no such growth.

## The owner is a class

For a function or a module a `TypeError` is raised as soon as a name has to be
looked up. Pass any class of the same module, as in
[Inject the arguments of a function](recipes.md#inject-the-arguments-of-a-function).
Names that are local to a function cannot be seen from outside by anyone.

## Code that Python runs itself

- **Unquoted annotations** run when the class is defined on Python 3.13, and when
  they are read on later versions.
- **`type` aliases** run their definition when they are followed.
- **Pydantic** evaluates the strings of its models.

The library adds nothing to this, and cannot prevent it.

## Equal hashes

Markers without a name have equal hashes if their class has a constructor that
needs no argument, even if their fields differ. Many of them make `Annotated[...]`
slow. Use [annotated fields](markers.md#a-constructor-of-your-own) instead of a
constructor, or make an argument required.

## Versions

- Python 3.13 or newer. On 3.13 a `type` alias with an unknown name matches
  itself only, where later versions read the rest of it.
- The mypy plugin needs mypy 2.x.
- The name `magic-marker` on PyPI belongs to another project.
