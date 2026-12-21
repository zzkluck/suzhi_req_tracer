"""Allow ``python3 -m tw_doxygen_bridge ...`` when bridges/doxygen_xml is on PYTHONPATH."""

from . import main

if __name__ == "__main__":
    raise SystemExit(main())
