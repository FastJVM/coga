"""Kernel-backed locks and descendant ownership on each native platform."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from coga import oscompat


def test_nonblocking_lock_reports_contention_and_unlocks(tmp_path: Path) -> None:
    path = tmp_path / "lock"
    first = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    second = os.open(path, os.O_RDWR)
    try:
        oscompat.lock_fd(first, blocking=True)
        with pytest.raises(BlockingIOError):
            oscompat.lock_fd(second, blocking=False)
        oscompat.unlock_fd(first)
        oscompat.lock_fd(second, blocking=False)
        oscompat.unlock_fd(second)
    finally:
        os.close(second)
        os.close(first)


def test_process_probe_does_not_terminate_a_live_owner() -> None:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        assert oscompat.process_is_running(child.pid)
        assert child.poll() is None
    finally:
        child.terminate()
        child.wait(timeout=10)
    assert not oscompat.process_is_running(child.pid)


def test_process_tree_stops_a_grandchild(tmp_path: Path) -> None:
    script = """
import subprocess, sys, time
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
print(child.pid, flush=True)
time.sleep(60)
"""
    with oscompat.ProcessTree(
        [sys.executable, "-c", script], cwd=tmp_path,
        stdout=subprocess.PIPE, text=True, encoding="utf-8",
    ) as tree:
        grandchild = int(tree.process.stdout.readline())
        assert oscompat.process_is_running(grandchild)
        assert tree.exists()
        tree.kill()
        tree.process.wait(timeout=10)
        # Querying a Windows process handle waits for termination without
        # sending a signal. POSIX may retain a zombie until init reaps it.
        if os.name == "nt":
            assert tree.wait_empty(timeout=10)
            assert not oscompat.process_is_running(grandchild)


def test_lock_directory_is_per_user() -> None:
    root = oscompat.lock_dir("coga-test-lock")
    assert root.parent == Path(__import__("tempfile").gettempdir())
    assert root.name.startswith("coga-test-lock-")
    assert "/" not in root.name and "\\" not in root.name


def test_process_tree_keeps_descendant_owned_after_parent_exits(tmp_path: Path) -> None:
    script = """
import subprocess, sys
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
print(child.pid, flush=True)
"""
    with oscompat.ProcessTree(
        [sys.executable, "-c", script], cwd=tmp_path,
        stdout=subprocess.PIPE, text=True, encoding="utf-8",
    ) as tree:
        grandchild = int(tree.process.stdout.readline())
        try:
            assert tree.process.wait(timeout=10) == 0
            assert tree.exists()
            assert oscompat.process_is_running(grandchild)
        finally:
            tree.kill()
        if os.name == "nt":
            assert tree.wait_empty(timeout=10)
            # Job accounting reaches zero before all terminated process
            # handles are signaled; wait for the observed grandchild too.
            deadline = time.monotonic() + 10
            while oscompat.process_is_running(grandchild) and time.monotonic() < deadline:
                time.sleep(0.01)
            assert not oscompat.process_is_running(grandchild)


def test_process_tree_probe_by_identity_does_not_stop_the_tree() -> None:
    with oscompat.ProcessTree(
        [sys.executable, "-c", "import time; time.sleep(60)"],
    ) as tree:
        try:
            assert oscompat.process_tree_is_running(tree.identity)
            assert tree.process.poll() is None
        finally:
            tree.kill()
            tree.process.wait(timeout=10)
        assert tree.wait_empty(timeout=10)
        assert not oscompat.process_tree_is_running(tree.identity)


@pytest.mark.skipif(
    os.name != "nt", reason="only a Windows Job Object dies with its supervisor",
)
def test_windows_supervisor_death_stops_a_grandchild() -> None:
    script = """
import json, os, subprocess, sys, time
sys.path.insert(0, sys.argv[1])
from coga import oscompat
child = '''
import subprocess, sys, time
p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(p.pid, flush=True)
time.sleep(60)
'''
with oscompat.ProcessTree(
    [sys.executable, '-c', child], stdout=subprocess.PIPE, text=True,
) as tree:
    grandchild = int(tree.process.stdout.readline())
    print(json.dumps({
        'supervisor': os.getpid(), 'grandchild': grandchild, 'tree': tree.identity,
    }), flush=True)
    time.sleep(60)
"""
    # Killing a venv launcher can stop its entire job even if Coga's job
    # leaks. Target the interpreter that owns the handle directly.
    src = Path(oscompat.__file__).resolve().parents[1]
    with subprocess.Popen(
        [oscompat._wrapper_python(), "-I", "-c", script, str(src)],
        stdout=subprocess.PIPE, text=True, encoding="utf-8",
    ) as supervisor:
        try:
            evidence = json.loads(supervisor.stdout.readline())
            assert evidence["supervisor"] == supervisor.pid
            # Probing from outside must harm neither the owner nor its tree.
            assert oscompat.process_tree_is_running(evidence["tree"])
            assert oscompat.process_is_running(evidence["grandchild"])
            assert supervisor.poll() is None
        finally:
            supervisor.kill()
            supervisor.wait(timeout=10)
    # Closing the supervisor's last Job handle stops the tree asynchronously.
    deadline = time.monotonic() + 10
    while (
        oscompat.process_is_running(evidence["grandchild"])
        or oscompat.process_tree_is_running(evidence["tree"])
    ) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not oscompat.process_is_running(evidence["grandchild"])
    assert not oscompat.process_tree_is_running(evidence["tree"])


@pytest.fixture
def windows_kernel(monkeypatch: pytest.MonkeyPatch) -> Mock:
    import ctypes

    kernel = Mock()
    for name in ("SetInformationJobObject", "TerminateJobObject", "CloseHandle",
                 "AssignProcessToJobObject"):
        getattr(kernel, name).return_value = 1
    kernel.CreateJobObjectW.return_value = 123
    kernel.OpenJobObjectW.return_value = 456
    kernel.GetCurrentProcess.return_value = -1
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **kw: kernel, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)
    monkeypatch.setattr(ctypes, "WinError", lambda code: OSError(code, "Windows error"), raising=False)
    return kernel


def test_windows_job_owns_descendants_after_direct_child_exits(windows_kernel: Mock) -> None:
    child = Mock()
    child.poll.return_value = 0
    with oscompat._WindowsJob() as job:
        info = windows_kernel.SetInformationJobObject.call_args.args
        assert info[1] == 9  # JobObjectExtendedLimitInformation
        assert info[2]._obj.BasicLimitInformation.LimitFlags == 0x2000
        job.terminate()
        child.wait()
        windows_kernel.TerminateJobObject.assert_called_once_with(123, 124)
        child.wait.assert_called_once()
    windows_kernel.CloseHandle.assert_called_once_with(123)


def test_windows_job_closes_when_process_start_fails(windows_kernel: Mock) -> None:
    with pytest.raises(OSError, match="spawn failed"):
        with oscompat._WindowsJob():
            raise OSError("spawn failed")
    windows_kernel.CloseHandle.assert_called_once_with(123)


def test_windows_job_configuration_failure_releases_handle(windows_kernel: Mock) -> None:
    windows_kernel.SetInformationJobObject.return_value = 0
    with pytest.raises(OSError, match="Windows error"):
        oscompat._WindowsJob()
    windows_kernel.CloseHandle.assert_called_once_with(123)


def test_windows_job_termination_error_is_reported_and_closes_handle(windows_kernel: Mock) -> None:
    windows_kernel.TerminateJobObject.return_value = 0
    with pytest.raises(OSError, match="Windows error"):
        with oscompat._WindowsJob() as job:
            job.terminate()
    windows_kernel.CloseHandle.assert_called_once_with(123)


@pytest.mark.parametrize("failure", [
    None, "OpenJobObjectW", "AssignProcessToJobObject", "CloseHandle",
])
def test_windows_wrapper_joins_job_before_starting_script(
    monkeypatch: pytest.MonkeyPatch, windows_kernel: Mock, failure: str | None,
) -> None:
    argv = [sys.executable, "script with spaces.py", "argument with spaces"]
    monkeypatch.setattr(sys, "argv", ["-c", "job-name", *argv])

    def run(command: list[str]) -> int:
        windows_kernel.AssignProcessToJobObject.assert_called_once_with(456, -1)
        windows_kernel.CloseHandle.assert_called_once_with(456)
        assert command == argv
        return 17

    spawn = Mock(side_effect=run)
    monkeypatch.setattr(subprocess, "call", spawn)
    if failure:
        getattr(windows_kernel, failure).return_value = 0
        with pytest.raises(OSError, match="Windows error"):
            exec(oscompat._WINDOWS_JOB_WRAPPER, {})
        spawn.assert_not_called()
    else:
        with pytest.raises(SystemExit) as caught:
            exec(oscompat._WINDOWS_JOB_WRAPPER, {})
        assert caught.value.code == 17
        spawn.assert_called_once()
    if failure != "OpenJobObjectW":
        windows_kernel.CloseHandle.assert_called_once_with(456)
