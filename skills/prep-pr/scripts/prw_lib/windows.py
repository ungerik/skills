"""Windows cannot signal a program together with everything it started. A job object holds them all, and can end them."""
import ctypes

EXTENDED_LIMITS = 9  # JobObjectExtendedLimitInformation
KILL_ON_JOB_CLOSE = 0x2000


class Limits(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION"""
    _fields_ = [("times", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32), ("working_set", ctypes.c_size_t * 2), ("processes", ctypes.c_uint32),
                ("affinity", ctypes.c_size_t), ("priority", ctypes.c_uint32 * 2), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


class Job:
    """Without the right to create one, all calls do nothing, and only the program itself can be ended."""

    def __init__(self, process):
        self.system = ctypes.WinDLL("kernel32")
        self.system.CreateJobObjectW.restype = ctypes.c_void_p  # else a handle would be cut to 32 bits
        self.handle = ctypes.c_void_p(self.system.CreateJobObjectW(None, None))
        # Windows closes the job when prw ends, also if prw was ended by force and cannot clean up.
        self._limit(KILL_ON_JOB_CLOSE)
        self.system.AssignProcessToJobObject(self.handle, ctypes.c_void_p(int(process._handle)))

    def _limit(self, flags):
        limits = Limits(flags=flags)
        self.system.SetInformationJobObject(self.handle, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))

    def end(self):
        self.system.TerminateJobObject(self.handle, 1)

    def release(self):
        """Let what the program started go on, such as the maintenance of Git in the background."""
        self._limit(0)
        self.system.CloseHandle(self.handle)
