# The standalone export keeps the package in src/coach (see coach/config.py); put it on the path for the tests.
import sys
from pathlib import Path

_src = Path(__file__).resolve().parent.parent / "src"
if (_src / "coach").is_dir() and str(_src) not in sys.path:
    sys.path.insert(0, str(_src))
