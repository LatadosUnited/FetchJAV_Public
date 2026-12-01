"""Locate bundled resources (img/, logo files) in dev checkouts and PyInstaller builds."""

import os
import sys

# Project root = parent of this package (where gui_modern.py and img/ live).
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resolve_resource_path(rel_path: str) -> str:
    """Find a resource path across development repo and PyInstaller bundle locations."""
    candidates = []
    if getattr(sys, '_MEIPASS', None):
        candidates.append(os.path.join(sys._MEIPASS, rel_path))
    candidates.append(os.path.join(_PROJECT_ROOT, rel_path))
    if getattr(sys, 'frozen', False):
        app_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        candidates.append(os.path.join(app_dir, rel_path))
    for p in candidates:
        if os.path.exists(p):
            return p
    return candidates[0]
