"""Types that a static checker sees. CI runs mypy on this file."""

from typing import assert_type

from magic_marker import Marker


class Request(Marker):
    """A marker class with a method of its own."""

    def helper(self) -> str:
        """Be reachable from a child marker."""
        return self._marker_name or ""


def test_child_markers_keep_their_class() -> None:
    """A child has the type of the class it was made from."""
    assert_type(Request.body, Request)
    assert_type(Request("body").query, Request)
    assert Request.body.helper() == "body"


class Limited(Marker):
    """A marker class with a field."""

    max_len: int = 0


def limit(marker: Limited) -> int:
    """Expect a marker of one class."""
    return marker.max_len


def test_configured_marker_keeps_its_class() -> None:
    """A call in a typed context used to crash mypy."""
    assert_type(Limited.title(max_len=5), Limited)
    assert_type(Limited("title"), Limited)
    assert limit(Limited.title(max_len=5)) == 5
    assert limit(Limited.title.short(max_len=5)()) == 5


def test_class_compares_with_a_marker() -> None:
    """Strict equality of mypy accepts the comparison."""
    assert Limited == Marker("Limited")
    assert Marker("Limited") == Limited


def test_exists_is_a_search_on_instances_and_classes() -> None:
    """Checkers see a method and not a child marker."""
    assert_type(Limited.exists(int, Limited), bool)
    assert_type(Limited.title.exists(int, Limited, shallow=True), bool)


def test_class_takes_its_fields() -> None:
    """The name is optional for checkers as well."""
    assert_type(Limited(max_len=5), Limited)
    assert Limited(max_len=5).max_len == 5
    assert Limited("title", max_len=5).max_len == 5
