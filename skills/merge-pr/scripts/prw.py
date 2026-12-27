#!/usr/bin/env python3
"""Helper program of prep-pr, document-pr, merge-pr and prep-and-merge-pr. See `prw.py --help`."""
import os
import signal
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True  # leave no __pycache__ in the skill folder
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from prw_lib.cli import main
    from prw_lib.util import stop

    for number in (signal.SIGTERM, signal.SIGINT, getattr(signal, "SIGHUP", None)):  # Windows has no SIGHUP
        if number and signal.getsignal(number) != signal.SIG_IGN:  # as after nohup
            signal.signal(number, stop)
    sys.exit(main(sys.argv[1:]))
