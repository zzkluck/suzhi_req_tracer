"""Allow ``python3 -m traceweave_engine`` to behave like ``python3 -m traceweave_engine.cli``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
