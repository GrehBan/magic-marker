"""Settings of the property tests."""

import os

from hypothesis import settings

# A deadline would measure the machine. On CI hypothesis loads its own
# profile, whose examples are always the same.
settings.register_profile("local", deadline=None)
# ``pytest --hypothesis-profile=thorough`` looks for new examples. It has no
# effect on a test that sets ``max_examples`` itself.
settings.register_profile(
    "thorough", deadline=None, max_examples=5000, print_blob=True
)
if "CI" not in os.environ:
    settings.load_profile("local")
