#!/usr/bin/env python3
"""Helper program of prepare-pr, document-pr and merge-pr. See `prw.py --help`."""
import os
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True  # leave no __pycache__ in the skill folder
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from prw_lib.cli import main

    sys.exit(main(sys.argv[1:]))
