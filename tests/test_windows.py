"""How programs are ended on Windows, with real programs on a simulated system. This shows the order of the calls, not that Windows accepts them."""
import ctypes
import json
import os
import shlex
import shutil
import subprocess
import sys
import time

from helpers import SCRIPTS, RepositoryTest
from prw_lib import windows

# Tests run as threads of one process, so each simulation needs its own process. The last line prints its answer.
# A process group plays the job, and the process ID the handle.
SIMULATION = '''
import ctypes, json, os, signal, subprocess, sys, types
sys.path.insert(0, sys.argv[1])
from prw_lib import reviewers, util
calls, killpg, allowed = [], os.killpg, sys.argv[2] == "allowed"

class Create:
    def __call__(self, *_):
        return 2 ** 40 if allowed else None

class System:
    def __init__(self):
        self.CreateJobObjectW = Create()
    def SetInformationJobObject(self, job, kind, limits, size):
        calls.append(["limit", kind, limits._obj.flags, size])
    def AssignProcessToJobObject(self, job, process):
        self.group = process.value
        calls.append(["assign", job.value])
    def TerminateJobObject(self, job, code):
        calls.append(["end", job.value])
        try:
            if allowed:
                killpg(self.group, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    def CloseHandle(self, job):
        calls.append(["close", job.value])

util.WINDOWS, ctypes.WinDLL = True, lambda name: System()
subprocess.Popen._handle = property(lambda process: process.pid)
os.killpg = util.signal = None  # Windows has neither process groups nor SIGKILL
'''
# Starts another program that would write a file later, as a writer could.
CHILD = """import subprocess, sys; child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(1.5); open("late.md", "w")'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"""


class Windows(RepositoryTest):
    def setUp(self):
        super().setUp()
        self.program("git.exe", f"#!/bin/sh\nexec {shlex.quote(shutil.which('git'))} \"$@\"\n")

    def simulate(self, code, *arguments, job="allowed"):
        process = subprocess.run([sys.executable, "-B", "-c", SIMULATION + code, SCRIPTS, job, *arguments], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        return json.loads(process.stdout)

    def late(self):
        time.sleep(2)
        return os.path.exists(os.path.join(self.root, "late.md"))

    def test_a_program_is_only_found_in_path(self):
        # Windows looks for a plain name in the current folder first, which a PR can fill.
        for folder, answer in ((self.root, "from the PR"), (os.path.join(self.temporary, "installed"), "installed")):
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, "coderabbit.exe")
            with open(path, "w", encoding="utf-8") as file:
                file.write(f"#!/bin/sh\necho {answer}\n")
            os.chmod(path, 0o755)
        code = "found = util.run_outside(['coderabbit'], os.getcwd(), None, {'PATH': sys.argv[3]}, 60); print(json.dumps([found.out, found.missing]))"
        for path, answer in ((".:" + folder, ["installed\n", False]), (".:/nowhere", ["", True])):
            with self.subTest(path):
                self.assertEqual(self.simulate(code, path), answer)

    def test_the_limits_have_the_form_that_windows_expects(self):
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            limits = windows.Limits
            self.assertEqual((ctypes.sizeof(limits), limits.flags.offset, limits.affinity.offset, limits.io.offset), (144, 16, 48, 64))

    def test_a_timeout_ends_everything_that_was_started(self):
        code = "print(json.dumps([util.run([sys.executable, '-c', sys.argv[3]], timeout=0.7).timed_out, calls]))"
        timed_out, calls = self.simulate(code, CHILD + "; child.wait()")
        self.assertTrue(timed_out)
        self.assertEqual(calls[:3], [["limit", 9, 0x2000, ctypes.sizeof(windows.Limits)], ["assign", 2 ** 40], ["end", 2 ** 40]])
        self.assertFalse(self.late())

    def test_what_a_finished_command_started_goes_on(self):
        calls = self.simulate("assert util.run([sys.executable, '-c', sys.argv[3]]).ok; print(json.dumps(calls))", CHILD)
        self.assertEqual([call[0] for call in calls], ["limit", "assign", "limit", "close"])
        self.assertEqual(calls[2][2], 0)  # else closing the job would end it
        self.assertTrue(self.late())

    def test_nothing_goes_on_after_a_reviewer_or_writer_has_ended(self):
        code = "print(json.dumps(reviewers._stream([sys.executable, '-c', sys.argv[3]], None, '.', 20, '', lambda message: None)))"
        self.assertEqual(self.simulate(code, CHILD), [0, None, ""])
        self.assertFalse(self.late())
        self.program("codex", f"#!/usr/bin/env python3\n{CHILD}\nopen(sys.argv[sys.argv.index('-o') + 1], 'w').write('fine')\n")
        self.assertEqual(self.simulate("print(json.dumps(reviewers.codex(os.getcwd(), 'x', edit=True)))")["result"], "fine")
        self.assertFalse(self.late())

    def test_a_program_that_cannot_be_put_into_a_job_is_ended_alone(self):
        code = "print(json.dumps(util.run([sys.executable, '-c', 'import time; time.sleep(20)'], timeout=0.5).timed_out))"
        started = time.monotonic()
        self.assertTrue(self.simulate(code, job="refused"))
        self.assertLess(time.monotonic() - started, 9)  # it waits 10 seconds for a program that does not end

    def test_configuration_is_found_with_the_separator_of_windows(self):
        self.write("vendor/.agents/hooks.json", "{}")
        code = """
relpath = os.path.relpath
os.path.relpath = lambda *names: relpath(*names).replace("/", "\\\\")
os.sep = "\\\\"
print(json.dumps(reviewers.repository_configuration(".", reviewers.ANTIGRAVITY_CONFIGURATION)))
"""
        self.assertEqual(self.simulate(code), ["vendor/.agents/hooks.json"])
