"""Check the keywords of a marker call in mypy.

mypy cannot derive them from the constructor as Pyright does, see
``Marker.__call__``. Enable the plugin in the configuration of mypy::

    [tool.mypy]
    plugins = ["magic_marker.mypy_plugin"]

Only mypy imports this module: the package does not depend on mypy. The plugin
uses internal API of mypy, so it works with the versions of the ``mypy`` extra
only, and CI runs it on each minor version.
"""

from collections.abc import Callable

from mypy.expandtype import expand_type_by_instance
from mypy.nodes import ARG_NAMED_OPT, ARG_STAR, ARG_STAR2
from mypy.plugin import MethodSigContext, Plugin
from mypy.typeops import type_object_type
from mypy.types import CallableType, FunctionLike, Instance, get_proper_type
from mypy.version import __version__

_MARKER = "magic_marker.marker.Marker"

# The major version of mypy. The ``mypy`` extra in ``pyproject.toml`` says the
# same.
_MAJOR = "2"


def _check_version(version: str) -> None:
    """Raise ``ImportError`` for a mypy with another internal API."""
    if version.partition(".")[0] != _MAJOR:
        raise ImportError(
            f"it needs mypy {_MAJOR}.x and this is {version}, "
            f"install magic-marker[mypy]"
        )


# At import, because mypy reports such an error in one line.
_check_version(__version__)


def _call_signature(ctx: MethodSigContext) -> FunctionLike:
    """Give a marker call the optional keywords of the constructor.

    The signature stays as it is for other classes, for a subclass with its
    own ``__call__`` and for a constructor that is not a plain function.
    """
    signature = ctx.default_signature
    marker = get_proper_type(ctx.type)
    if not isinstance(marker, Instance):
        return signature
    definer = marker.type.get_containing_type_info("__call__")
    if definer is None or definer.fullname != _MARKER:
        return signature
    constructor = type_object_type(marker.type)
    if not isinstance(constructor, CallableType):
        return signature
    constructor = expand_type_by_instance(constructor, marker)

    kinds, names, types = [], [], []
    parameters = zip(
        constructor.arg_kinds,
        constructor.arg_names,
        constructor.arg_types,
        strict=True,
    )
    # The first parameter is the name of the marker, however it is called.
    for kind, name, annotation in list(parameters)[1:]:
        if kind == ARG_STAR2:
            if marker.type.fullname == _MARKER:
                # ``Marker`` takes the fields of subclasses and has none.
                continue
            kinds.append(ARG_STAR2)
        elif kind == ARG_STAR or name is None or name.startswith("_"):
            continue
        else:
            # A call changes some fields and keeps the others.
            kinds.append(ARG_NAMED_OPT)
        names.append(name)
        types.append(annotation)
    return signature.copy_modified(
        arg_kinds=kinds, arg_names=names, arg_types=types
    )


class MarkerPlugin(Plugin):
    """Replace the signature of ``Marker.__call__``."""

    def get_method_signature_hook(
        self, fullname: str
    ) -> Callable[[MethodSigContext], FunctionLike] | None:
        """Hook into every ``__call__``; the hook checks the class."""
        if fullname.endswith(".__call__"):
            return _call_signature
        return None


def plugin(version: str) -> type[Plugin]:
    """Return the plugin class; mypy calls this by name."""
    return MarkerPlugin
