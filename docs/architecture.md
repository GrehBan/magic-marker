# How it works

This page follows an annotation through the library, and then goes through the
modules one by one. [Design decisions](design.md) says why it is done this way,
and [Optimizations](optimizations.md) what makes it fast.

## Layers

Each module imports only what is below it, and `import-linter` checks this.
`Marker.exists` needs the search, which is above it, so `introspection` puts it
there.

| Layer | Lines | Responsibility |
| --- | ---: | --- |
| `dataclasses`, `pydantic` | 136, 258 | List the fields of one kind of class as `(name, annotation, owner)` |
| `introspection` | 624 | The public functions, the fields of any class, `is_classvar` |
| `_shortcut` | 510 | Reads common annotations without a walk |
| `_walk` | 724 | Reads any annotation, live or written |
| `_expression` | 612 | The only reader of a metadata expression in a string, the only comparison |
| `marker` | 741 | Markers: identity, paths, fields, calls, immutability |
| `_names` | 236 | Parse strings, look names up without running descriptors |
| `_compat` | 47 | The difference between Python 3.13 and later versions |

`mypy_plugin` stands apart. Only mypy imports it, and the package does not
depend on mypy.

## The way of an annotation

```text
find_fields(cls, target)
  └─ class_fields            one (name, annotation, owner) per attribute
       └─ Namespace(owner)   names that this owner can see, read when needed
            ├─ read_live     common annotations, the walk does the others
            ├─ read_text
            └─ walk          ┌ live object ─┐
                             │              ├─ _form ─> metadata and aliases
                             └ syntax tree ─┘
                 └─ is_same_metadata(item, target)
```

1. **Fields.** The classes of the MRO are read from the base down. A redeclared
   attribute replaces the earlier one and keeps its position. The class that
   declared it becomes the `owner`. The bases of a `TypedDict` are not in its
   MRO, so they are found separately.
2. **Shortcut.** Most annotations are simple: `list[int]`, `str | None`,
   `Annotated[int, Field.key]`. They are read in one loop, without what a walk
   has to remember. For anything else, and for a string with a mistake, the
   shortcut returns `None`, and the walk starts from the beginning. So the walk
   alone says what an annotation means, and tests compare the two.
3. **Walk.** An explicit stack is used instead of recursion, so the depth of a
   live annotation does not matter. Live objects and syntax trees end up in the
   same function, `_form`, which decides what is entered. This is why `shallow`
   and `Literal` behave alike in both.
4. **Metadata.** Live metadata is yielded as it is. In a string, an expression
   is read step by step: a name, then its attributes and calls. A marker that
   the string would create becomes a stand-in with a class, a name and a way to
   make it.
5. **Answer.** A search compares stand-ins by class and name and creates
   nothing. Only `get_metadata` and `get_field_metadata` make the markers.
6. **What is left.** The walk also yields what it could not read, with its
   source. Nothing looks at it, unless the search is strict and the answer
   depends on it.

## The identity of a marker

| Value | Stands for |
| --- | --- |
| `Field.user.id` | class `Field`, name `user.id` |
| `Field`, a subclass of `Marker` | class `Field`, no name |
| `Field(size=1)`, without a name | the same as `Field`, but configured |

The class and the name are all there is to it for a search. `==` and `hash`
also look at the fields.

## Recursion

A `type` alias, an equal string and a list are visited once. Python puts no type
arguments into a string or a `type` alias, so they mean the same wherever the
generic alias around them is used. Only a reference with names of its own, such
as that of a `TypedDict` from another module, is read separately. All this ends
recursive aliases such as `type Tree = list[Tree]`.

A `type` alias from another module keeps its meaning: quoted names inside it
are looked up in that module, not in the class that uses the alias.

Type parameters take their arguments by position, `*Ts` and `**P` take the
rest, and a parameter without an argument stands for its default.

Other parts may be shared: `Pair = tuple[T, T]` nested 20 times reaches its
argument in a million ways. A search visits a shared part once, as a second
visit cannot change the answer. An extraction has to repeat the metadata that
is written twice, so it skips a part only after a visit that found none. If
there is metadata inside, the result itself is that long.

## The modules

### `_compat`: versions of Python

Two things changed in Python 3.14. Annotations are evaluated when they are read,
and `annotationlib` can read them with a `ForwardRef` in place of each unknown
name. The module has three functions, each with a version for 3.13 and one for
later: `class_annotations`, `has_lazy_annotations` and `partial_alias_value`.
Nothing else in the package asks for the version.

### `_names`: text and names

- `parse` turns a text into a syntax tree, or `None` if it is no expression. A
  text that is too deep raises `AnnotationTooComplexError`, whatever way Python
  reports it: as `RecursionError`, `MemoryError` or a `SyntaxError` about nested
  parentheses.
- `Namespace` finds names as the body of its owner would. It lists dictionaries
  and never uses `getattr`, so no property and no `__getattr__` runs. It lives for
  one call of a public function.
- `find` gives what evaluating a name would give, builtins included. `lookup`
  leaves the builtins out, and tells whether a module holds the value. A string in
  a class body is the default of a field, and a string in a module may be an alias.
- `ModuleNamespace` has the names of one module only. It is for a text that says
  where it belongs.
- `MISSING` stands for "not found", as `None` may be a value.

### `marker`: markers

A marker keeps its dotted name in `_marker_name` and its fields next to it. An
unknown public attribute ends in `__getattr__`, of the class or of the instance,
and makes a child.

```text
Field.user.id
  ├─ type.__getattribute__(Field, "user")      not found
  ├─ MarkerMeta.__getattr__(Field, "user")     Field('user')
  ├─ object.__getattribute__(…, "id")          not found
  └─ Marker.__getattr__(…, "id")               Field('user.id')
```

When a marker class is created, `__init_subclass__` works out once what each of
its markers needs to know:

| Attribute | What it holds |
| --- | --- |
| `_paths` | The declared paths with their prefixes, `None` for an open class |
| `_bare` | Fields without a value |
| `_plain_fields` | Fields that a call may set without running a property or a hook |
| `_taken` | Public names that are no children |
| `_field_slots`, `_internal_names`, `_is_flat` | Where the fields of an instance are stored |
| `_is_simple`, `_has_own_call`, `_sets_fields` | Whether a subclass brings its own constructor or call |

A class with one base starts from what the base knows. Then the class is sealed:
the metaclass rejects any other change.

An instance is frozen by a class attribute, `_frozen = True`. Only while a
constructor of a subclass or a property runs, the instance has one of its own that
says false.

`Exists` is a descriptor, so `Secret.exists` and `Field.key.exists` both know
what they were read from.

### `_expression`: metadata in a string

This module alone says what an expression in a metadata position means. The
result is one of:

| Result | For |
| --- | --- |
| a live object | a name, a constant, an attribute of a class or a module |
| `_Written` | a marker that the text describes: its class, its name, its fields and how to make it |
| `_Display` | a list, tuple, set or dictionary |
| `_Unread` | everything else, with its source |

`Field("user").name(size=LIMIT)` is read step by step: the name `Field`, a call,
an attribute, a call. Each step checks what live code would check, so a wrong
path or keyword raises the same error. No marker is made until `make_metadata`
is asked for it.

`is_same_metadata` is the only comparison in the package.

### `_walk`: any annotation

The reference. It keeps a stack of entries, each of a kind, an item and a scope:

- **Kinds.** `object` and `node` are visited. `meta`, `alias` and `unread` are
  yielded. `end` remembers that a part has been left.
- **Scopes.** A scope holds what a text is read with: the names of a forward
  reference, a module of its own, and the arguments of the type parameters. There
  is one scope for each module, or aliases that refer to each other would never
  end. A search has one scope for all uses of a generic alias and keeps the
  arguments of each use in it. An extraction has one for each different use, as it
  has to repeat what it finds.

`_object` and `_node` take a live object or a syntax tree apart, and both hand
`head[arguments]` to `_form`. So one function decides what `shallow` stops at and
that `Literal` has no types inside.

### `_shortcut`: common annotations

`read_live` and `read_text` give the same answer as the walk, or `None` if they
are not sure. There are three ways out early:

1. A live `list[int]` or `str | None` whose arguments are all classes has nothing.
2. A string whose every name is a class has nothing either, and is not parsed.
3. `Annotated[name, path, ...]` is split at its commas instead of parsed.

Otherwise one loop takes the annotation apart. It gives up on anything that
needs a memory: more than 100 parts, type parameters to fill in, names with a
module of their own, quotes inside an alias, and any mistake in a string. A
mistake is left to the walk, because a search may find its target before it gets
there, and then it is no error.

### `introspection`: the public functions

- `class_fields` lists `(name, annotation, owner)` for each attribute of any
  class.
- `search_fields`, `read_fields` and `unread_fields` take such a list. All three
  kinds of class use them, so they cannot differ in anything but the list.
- `_find` and `_read` ask the shortcut first and then the walk.
- `_check_read` turns what was not read into the error of a strict search.

### `dataclasses` and `pydantic`: adapters

An adapter only has to list the fields of its kind of class.

- **dataclasses.** Subclasses share the `Field` objects of their bases. The class
  that is last in the MRO and has the same object is the one that declared it.
- **pydantic.** A model keeps the type and the metadata of a field apart. `Parts`
  carries both to the readers without putting `Annotated[...]` together. An
  inherited field that its class could not resolve is read from what that class
  wrote, because pydantic resolved it with the names of the subclass.

### `mypy_plugin`

Gives mypy the keywords of a marker call. See
[Type checkers](type-checkers.md#the-mypy-plugin).

## What a string may not do

These rules hold for every module that looks at strings:

- Nothing is evaluated: no `eval`, no `typing.get_type_hints`.
- Names come from the dictionaries of classes and modules only.
- No `==` is called on objects whose class is unknown.
- No marker is made during a search.
- Only what depends on the text alone is cached.

`CLAUDE.md` in the repository has the complete list with the details for anyone
who changes the code.
