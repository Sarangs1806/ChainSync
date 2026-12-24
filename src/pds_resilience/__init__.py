"""Capacity-aware clustering and disruption planning for PDS depot networks."""

from pathlib import Path

__version__ = "1.4.1"


def source_stamp() -> str:
    """Identify the source files on disk by name, size and time of change."""
    package = Path(__file__).resolve().parent
    states = [(path, path.stat()) for path in sorted(package.rglob("*.py"))]
    return str(hash(tuple((str(path), s.st_size, s.st_mtime_ns) for path, s in states)))


SOURCE_STAMP = source_stamp()
"""The files this process has loaded. ``app.py`` loads the package again when they change."""
