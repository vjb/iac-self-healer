"""Start worker.py as a separate, limited process and read back its answer.

What the child gets: a temporary folder, an environment built from nothing, a time limit, a memory
limit, and no right to start other programs. worker.py explains how far the network and file locks go.
"""

import contextlib
import json
import os
import signal
import site
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from healer.tools import clean_env

WORKER = Path(__file__).with_name("worker.py")
MEMORY_MB = 1536


class SandboxError(Exception):
    """The sandbox can't run anything on this machine, so no score would mean anything."""


@dataclass(frozen=True)
class SandboxResult:
    status: str  # "ok", "timeout" or "crashed"
    answer: dict[str, Any]
    log: str  # Private. May quote the hidden tests.


def run_job(job: dict[str, Any], timeout: int = 120, memory_mb: int = MEMORY_MB) -> SandboxResult:
    return run_script(WORKER, job, timeout, memory_mb)


def run_script(script: Path, job: dict[str, Any], timeout: int, memory_mb: int) -> SandboxResult:
    # A folder that a dying child still holds open must not turn a finished result into an error.
    with tempfile.TemporaryDirectory(prefix="healer-", ignore_cleanup_errors=True) as work:
        packages = [path for path in site.getsitepackages() if os.path.isdir(path)]
        Path(work, "job.json").write_text(json.dumps({**job, "packages": packages}), encoding="utf-8")
        # On Windows a venv's python.exe starts a second process, which would escape the limits.
        # Start the real interpreter instead and hand it the package folders.
        python = getattr(sys, "_base_executable", None) or sys.executable
        env = clean_env(work) | {
            "AWS_ACCESS_KEY_ID": "testing",
            "AWS_SECRET_ACCESS_KEY": "testing",
            "AWS_DEFAULT_REGION": "us-east-1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        }
        with open(Path(work, "log.txt"), "wb") as log:
            child = subprocess.Popen(
                [python, "-I", "-S", "-B", str(script)],
                cwd=work,
                env=env,
                stdin=subprocess.PIPE,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=os.name != "nt",
            )
            stop = _limit_windows(child, memory_mb) if os.name == "nt" else _limit_posix(child, memory_mb, timeout)
            timed_out = False
            try:
                child.communicate(b"go", timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                stop()
                child.wait()
        text = Path(work, "log.txt").read_text(encoding="utf-8", errors="replace")[-4000:]
        if timed_out:
            return SandboxResult("timeout", {}, text)
        try:
            answer = json.loads(Path(work, "result.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return SandboxResult("crashed", {}, text)
        return SandboxResult("ok" if child.returncode == 0 else "crashed", answer, text)


def _limit_posix(child: subprocess.Popen[bytes], memory_mb: int, timeout: int) -> Callable[[], None]:
    if sys.platform == "linux":
        import resource

        size = memory_mb * 1024 * 1024
        for kind, limit in (
            (resource.RLIMIT_AS, size),
            (resource.RLIMIT_CPU, timeout),
            (resource.RLIMIT_FSIZE, 20 * 1024 * 1024),
            (resource.RLIMIT_CORE, 0),
        ):
            resource.prlimit(child.pid, kind, (limit, limit))

    def stop() -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(child.pid, signal.SIGKILL)

    return stop


def _limit_windows(child: subprocess.Popen[bytes], memory_mb: int) -> Callable[[], None]:
    """Put the child in a job object: capped memory, one process, killed when the job closes."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("Basic", Basic),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)

    limits = Extended()
    limits.Basic.LimitFlags = 0x100 | 0x8 | 0x2000  # process memory, process count, kill on close
    limits.Basic.ActiveProcessLimit = 1
    limits.ProcessMemoryLimit = memory_mb * 1024 * 1024
    job = kernel.CreateJobObjectW(None, None)
    handle = int(child._handle)  # type: ignore[attr-defined]
    if not (
        job
        and kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
        and kernel.AssignProcessToJobObject(job, handle)
    ):
        child.kill()
        raise OSError(ctypes.get_last_error(), "could not set limits")  # type: ignore[attr-defined]
    return lambda: kernel.CloseHandle(job) and None
