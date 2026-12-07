"""Environment for programs the app starts (another copy of itself, xdg-open, a sound player)."""
from __future__ import annotations

import os
import sys


def system_library_path(env: dict) -> dict:
    """The packaged Linux app points LD_LIBRARY_PATH at its own bundled libraries, and keeps the
    original in LD_LIBRARY_PATH_ORIG. Programs we start must get the original back, or they can load
    the wrong library versions and fail (a new copy of the app sets its own path again anyway)."""
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        orig = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if orig is not None:
            env["LD_LIBRARY_PATH"] = orig
        else:
            env.pop("LD_LIBRARY_PATH", None)
    return env


def child_env() -> dict:
    return system_library_path(dict(os.environ))
