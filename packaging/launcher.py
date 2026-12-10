"""PyInstaller entry point (keeps the package importable as 'nirodash')."""
import sys

from nirodash.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
