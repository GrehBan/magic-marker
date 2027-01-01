# Documentation

`magic-marker` finds metadata in annotations without evaluating annotation
strings.

## Use it

| Page | What it answers |
| --- | --- |
| [Getting started](getting-started.md) | How do I install it, and which function do I need? |
| [Markers](markers.md) | How do I define, configure and compare markers? |
| [Searching annotations](searching.md) | What matches, and where does a search look? |
| [Fields of a class](classes.md) | Classes, dataclasses, pydantic models, `TypedDict`, inheritance |
| [Reading metadata](metadata.md) | How do I get the metadata itself? |
| [Strict search](strict.md) | How do I make sure that no marker is missed? |
| [Strings](strings.md) | What does a quoted annotation mean, and where are its names found? |
| [Recipes](recipes.md) | Complete examples to copy |
| [Type checkers](type-checkers.md) | What do Pyright and mypy check? |
| [API reference](api.md) | Every function, argument and error |
| [Known limits](limits.md) | What does not work, and why? |

## Understand it

| Page | What it answers |
| --- | --- |
| [How it works](architecture.md) | The layers, the way of an annotation, each module |
| [Design decisions](design.md) | Why is it like this, and what was the price? |
| [Optimizations](optimizations.md) | What makes it fast, and what was tried and given up? |
| [Performance report](performance.md) | How fast is it, also against other ways? |
| [Code quality report](quality.md) | Tests, coverage, types, size |

## Change it

| Page | What it answers |
| --- | --- |
| [Testing](testing.md) | How is it tested, and how do I test my own rules? |
| [Development](development.md) | Setup, checks, CI, releases |
| [Changelog](../CHANGELOG.md) | What did each version change? |

## Where to begin

- **New here:** [Getting started](getting-started.md), then
  [Recipes](recipes.md).
- **Writing a framework:** [Fields of a class](classes.md),
  [Strict search](strict.md) and [Strings](strings.md).
- **Wondering whether you need it:** [the comparison with other
  ways](performance.md#against-other-ways) and [Known limits](limits.md).
- **Changing the code:** [How it works](architecture.md), then
  [Development](development.md).
