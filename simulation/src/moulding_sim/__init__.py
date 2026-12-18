"""Simulation and AI scheduling of a medical injection-moulding line."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("moulding-sim")
except PackageNotFoundError:  # imported from a source tree without installation
    __version__ = "unknown"
