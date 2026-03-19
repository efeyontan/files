#!/usr/bin/env python3
"""
Compatibility launcher for the packaged Redline Index app.
"""

from pathlib import Path
import runpy
import sys


def main() -> None:
    project_dir = Path(__file__).resolve().parent / "google_in_a_day"
    sys.path.insert(0, str(project_dir))
    runpy.run_path(str(project_dir / "main.py"), run_name="__main__")


if __name__ == "__main__":
    main()
