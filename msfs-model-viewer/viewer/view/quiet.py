"""Browsers that draw on the CPU must not take the PC from the simulator.

Every browser that this tool starts without the card gets a priority below normal and four cores, with all its
child processes, and only one of them works at a time (a lock file in the cache, across programs).
"""
import os
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

CORES = 4
LOCK_NAME = "cpu-browser.lock"


def _cache():
    from . import pack
    return pack.CACHE


_JOBS = []      # job handles stay open as long as this program lives; a closed handle would end the limit


def _job(process_handle, cores):
    """Windows: put the process into a job that limits the priority. Every child that starts later is in the
    job too and cannot leave it or raise itself (browsers set the priority of their own children)."""
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        return False
    limits = BasicLimits()
    # Only the priority is a limit of the job. A core limit in the job stops Chrome at its start (measured
    # its page never answers), so the cores are set process by process in the sweep.
    limits.LimitFlags = 0x20                             # JOB_OBJECT_LIMIT_PRIORITY_CLASS
    limits.PriorityClass = 0x4000                        # BELOW_NORMAL_PRIORITY_CLASS
    ok = kernel.SetInformationJobObject(job, 2, ctypes.byref(limits), ctypes.sizeof(limits)) and kernel.AssignProcessToJobObject(job, int(process_handle))
    _JOBS.append(job)
    return bool(ok)


def tame(process):
    """Below normal priority and the last four cores for a browser and all its children, as long as it lives.
    A job holds the children that start later; a sweep catches the ones that started before the job stood."""
    try:
        import psutil
    except ImportError:
        psutil = None
    count = (psutil.cpu_count() if psutil else os.cpu_count()) or CORES
    cores = list(range(max(0, count - CORES), count))
    in_job = False
    if os.name == "nt":
        try:
            in_job = _job(process._handle, cores)
        except (OSError, AttributeError, ValueError):
            in_job = False

    def once():
        if psutil is None:
            return
        try:
            parent = psutil.Process(process.pid)
            for one in [parent, *parent.children(recursive=True)]:
                try:
                    if one.nice() != (psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10):
                        one.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
                    if one.cpu_affinity() != cores:
                        one.cpu_affinity(cores)
                except (psutil.Error, OSError, AttributeError):
                    pass
        except psutil.Error:
            pass

    def sweep():
        while process.poll() is None:
            once()
            time.sleep(0.5)

    once()
    threading.Thread(target=sweep, daemon=True).start()
    return in_job


@contextmanager
def one_at_a_time(wait=1800.0):
    """Hold the lock of the CPU browsers. A second program waits here until the first one is done."""
    path = Path(_cache()) / LOCK_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+b")
    end = time.time() + wait
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > end:
                    raise TimeoutError(f"another browser draws on the CPU for more than {wait:.0f} s ({path})")
                time.sleep(0.5)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        handle.close()


def start(flags, on_cpu):
    """Start a browser. On the CPU it is born below normal priority and tamed with its children."""
    if not on_cpu:
        return subprocess.Popen(flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    extra = {"creationflags": 0x00004000} if os.name == "nt" else {}      # BELOW_NORMAL_PRIORITY_CLASS
    process = subprocess.Popen(flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)
    tame(process)
    return process


@contextmanager
def nothing():
    yield
