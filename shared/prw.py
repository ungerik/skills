#!/usr/bin/env python3
"""Helper program of prepare-pr, document-pr and merge-pr. See `prw.py --help`."""
import os
import signal
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True  # leave no __pycache__ in the skill folder
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from prw_lib.cli import main

    for number in (signal.SIGTERM, getattr(signal, "SIGHUP", None)):  # Windows has no SIGHUP
        if number and signal.getsignal(number) != signal.SIG_IGN:  # as after nohup
            # As an exception, so that a started reviewer or writer is stopped, too, instead of continuing alone.
            signal.signal(number, lambda received, _: sys.exit(128 + received))
    sys.exit(main(sys.argv[1:]))
