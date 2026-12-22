#!/usr/bin/env python3
"""Run all tests in parallel: tests/run.py [part of a test name, or a test file …]

Every test has its own folder and passes its environment explicitly, so that they do not disturb each other.
"""
import concurrent.futures
import os
import sys
import time
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def run(test):
    result = unittest.TestResult()
    started = time.time()
    test.run(result)
    return test, result, time.time() - started


def main(filters):
    filters = [os.path.basename(name)[:-3] + "." if name.endswith(".py") else name for name in filters]
    everything = list(flatten(unittest.defaultTestLoader.discover(HERE)))
    unknown = [part for part in filters if not any(part in test.id() + "." for test in everything)]
    if unknown or not everything:
        sys.exit(f"No test has such a name: {', '.join(unknown)}")
    # A test file that cannot be imported becomes a failing test, which no filter may hide.
    tests = [test for test in everything if not filters or type(test).__name__ == "_FailedTest" or any(part in test.id() + "." for part in filters)]
    started, failed, skipped, slowest = time.time(), 0, 0, []
    with concurrent.futures.ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as pool:
        for test, result, seconds in pool.map(run, tests):
            slowest.append((seconds, test.id()))
            skipped += len(result.skipped)
            for _, text in result.failures + result.errors:
                failed += 1
                print(f"FAILED {test.id()}\n{text}")
            for _, reason in result.skipped:
                print(f"skipped {test.id()}: {reason}")
    print(f"Slowest: {max(slowest)[1]} ({max(slowest)[0]:.1f} s)")
    # The same summary as unittest, so that other tools can read it.
    print(f"Ran {len(tests)} tests in {time.time() - started:.3f}s\n")
    print(f"FAILED (failures={failed})" if failed else f"OK (skipped={skipped})" if skipped else "OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
