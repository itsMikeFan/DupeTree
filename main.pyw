#!/usr/bin/env python3
"""DupeTree 2 — find duplicate files on all your drives and free up space safely.

Run: double-click (needs Python 3.9+ and `pip install PySide6`), or build DupeTree.exe
with build_exe.bat.
"""

import sys

from dupetree.app import main

if __name__ == "__main__":
    sys.exit(main())
