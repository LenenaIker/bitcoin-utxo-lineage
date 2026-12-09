"""TheGreyCow: UTXO lineage engine for a read-only Bitcoin wallet."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("thegreycow")
    """The installed version; pyproject.toml is its only source."""
except PackageNotFoundError:  # run from a source tree that is not installed
    __version__ = "0+unknown"
