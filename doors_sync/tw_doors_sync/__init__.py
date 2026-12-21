"""TraceWeave DOORS snapshot automation prototype.

Python 3 standard library only.  The package contains:

* an offline Sync Coordinator (request queue, verification, activation, audit);
* a SYNTHETIC export agent simulator used only to exercise the file protocol;
* no connection to DOORS, no real DXL execution and no real Windows code path.
"""

from .constants import PACKAGE_VERSION

__all__ = ["PACKAGE_VERSION"]
__version__ = PACKAGE_VERSION
