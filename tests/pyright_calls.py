# pyright: strict, reportUnnecessaryTypeIgnoreComment=true
"""Calls of markers as Pyright sees them.

Pyright checks this file and nothing runs it. Every ``ignore`` is an expected
error: if Pyright stops reporting it, the comment becomes an error itself.
"""

from typing import assert_type

from magic_marker import Marker


class Field(Marker, paths=("a.b",)):
    """A marker class whose field has a default."""

    max_len: int = 0


class Sized(Marker):
    """A marker class with a field that every call has to give."""

    size: int
    unit: str = ""


class Init(Marker):
    """A marker class with its own constructor."""

    def __init__(self, label: str, size: int = 0) -> None:
        """Rename the first parameter."""
        super().__init__(label)
        self.size = size


assert_type(Field.a, Field)
assert_type(Field.a.b(max_len=1), Field)
assert_type(Field(max_len=1), Field)
assert_type(Field("a", max_len=1)(), Field)
Field.a(maxlen=1)  # pyright: ignore[reportCallIssue]
Field.a(max_len="x")  # pyright: ignore[reportArgumentType]
Field.a(1)  # pyright: ignore[reportCallIssue]

assert_type(Sized.a(size=1), Sized)
assert_type(Sized.a(size=1).size, int)
Sized.a(unit="m")  # pyright: ignore[reportCallIssue]

Init.a(size=1)
Init.a(sise=1)  # pyright: ignore[reportCallIssue]

assert_type(Field.exists(int, Field, strict=True), bool)
assert_type(Field.a.exists(int, Field, shallow=True), bool)
