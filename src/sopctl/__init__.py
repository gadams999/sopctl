"""sopctl — control plane for self-deployed Soperator clusters."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("sopctl")
except PackageNotFoundError:  # running from a source tree without installation
    __version__ = "0.0.0.dev0"

__all__ = ["__version__"]
