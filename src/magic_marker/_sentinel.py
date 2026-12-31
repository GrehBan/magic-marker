"""Internal sentinel values used by magic-marker."""

from typing import Final


class _Missing:
    """The type of ``MISSING``."""

    def __repr__(self) -> str:
        """Return the sentinel name."""
        return "MISSING"


# A plain object, because the ``sentinel`` builtin needs Python 3.15.
MISSING: Final = _Missing()
