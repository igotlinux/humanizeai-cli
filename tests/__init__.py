"""Test package bootstrap so ``python3 -m unittest`` works without editable install."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

if importlib.util.find_spec("humanizeai_cli") is None:
    _SRC = str(Path(__file__).resolve().parent.parent / "src")
    if _SRC not in sys.path:
        sys.path.insert(0, _SRC)
