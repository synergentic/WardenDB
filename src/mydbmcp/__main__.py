"""Allow `python -m mydbmcp` invocation."""

from mydbmcp.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
