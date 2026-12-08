"""WardenDB — Agentic database access gateway with human-in-the-loop permissions."""

from wardendb.version import get_version_info

VERSION_INFO = get_version_info()
__version__ = VERSION_INFO.pep440
DISPLAY_VERSION = VERSION_INFO.display

__all__ = ["DISPLAY_VERSION", "VERSION_INFO", "__version__", "get_version_info"]
