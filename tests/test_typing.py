"""Types that a static checker sees. CI runs mypy on this file."""

from typing import assert_type

from magic_marker import Marker


class Request(Marker):
    """A marker class with a method of its own."""

    def helper(self) -> str:
        """Be reachable from a child marker."""
        return self.name


def test_child_markers_keep_their_class() -> None:
    """A child has the type of the class it was made from."""
    assert_type(Request.body, Request)
    assert_type(Request("body").query, Request)
    assert Request.body.helper() == "body"
