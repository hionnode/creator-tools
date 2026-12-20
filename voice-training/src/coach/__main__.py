"""`python -m coach <command>`: the same CLI as `./coach` (or `./coach` in the standalone export)."""
import sys

from coach.cli import main

sys.exit(main())
