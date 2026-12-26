"""Allow ``python -m harnessdeck`` to behave like ``hd``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
