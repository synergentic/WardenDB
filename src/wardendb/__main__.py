"""Allow `python -m wardendb` invocation."""

from wardendb.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
