"""Allow running `python -m tex2skill`."""

from __future__ import annotations

import sys

from tex2skill.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
