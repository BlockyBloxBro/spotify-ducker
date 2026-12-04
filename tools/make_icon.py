"""Regenerates assets/app.ico from ducker/icons.py. Run: python tools/make_icon.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ducker.icons import save_ico  # noqa: E402

save_ico(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "app.ico"))
