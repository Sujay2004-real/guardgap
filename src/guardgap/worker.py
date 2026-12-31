"""Run many suite variations in one process, so the agent SDK is imported only once.

Before every run, all modules from the user's project are forgotten and re-imported, and
sys.path, the working directory and environment variables are restored. Installed packages
stay loaded. `audit` re-checks the unmodified suite at the end to notice any leftovers.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import subprocess
import sys
import sysconfig
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue

STARTUP_TIMEOUT = 180


@dataclass(frozen=True)
class SuiteRun:
    code: int  # pytest's exit code, or -1 when the run did not finish
    output: str
    reached: bool = False
    asserted: bool = False
    spawned: bool = False  # the tests started another Python process


class Worker:
    """A child process that runs pytest on request."""

    def __init__(self, target: str, *, timeout: float = 120, isolate: bool = False) -> None:
        self.target, self.timeout, self.isolate = target, timeout, isolate
        self._process: subprocess.Popen[str] | None = None
        self._lines: Queue[str | None] = Queue()
        self.spawned = False  # has any run started another Python process?

    def __enter__(self) -> Worker:
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.stop()

    def start(self) -> None:
        if self._process is not None:
            return
        self._process = subprocess.Popen(
            [sys.executable, "-m", "guardgap.worker"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8",
        )
        lines: Queue[str | None] = Queue()
        self._lines = lines
        stream = self._process.stdout

        def pump() -> None:
            for line in stream or ():
                lines.put(line)
            lines.put(None)

        threading.Thread(target=pump, daemon=True).start()
        self._ready = False

    def stop(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.wait()
            for stream in (self._process.stdin, self._process.stdout):
                if stream:
                    with contextlib.suppress(OSError):
                        stream.close()
            self._process = None

    def _read(self, timeout: float) -> dict[str, object] | str:
        try:
            line = self._lines.get(timeout=timeout)
        except Empty:
            return f"timed out after {timeout:g}s"
        return "the test process exited unexpectedly" if line is None else json.loads(line)

    def run(
        self, tests: Sequence[str], rule_id: str | None = None, rootdir: str | None = None
    ) -> SuiteRun:
        if self.isolate:
            self.stop()
        self.start()
        if not self._ready:
            reply = self._read(STARTUP_TIMEOUT)
            if isinstance(reply, str):
                self.stop()
                return SuiteRun(-1, f"worker did not start: {reply}")
            self._ready = True
        assert self._process and self._process.stdin
        job = {"target": self.target, "tests": list(tests), "rule_id": rule_id, "rootdir": rootdir}
        self._process.stdin.write(json.dumps(job) + "\n")
        self._process.stdin.flush()
        reply = self._read(self.timeout)
        if isinstance(reply, str):
            self.stop()  # the next run starts a clean process
            return SuiteRun(-1, reply)
        run = SuiteRun(**reply)  # type: ignore[arg-type]
        self.spawned = self.spawned or run.spawned
        return run


def _normal(path: str) -> str:
    # Plain text comparison: resolving every module's path on disk takes seconds on Windows.
    return os.path.normcase(os.path.abspath(path)) + os.sep


def _forget_project() -> None:
    """Forget every module that is not part of Python, an installed package or guardgap."""
    installed = tuple(
        {_normal(p) for p in sysconfig.get_paths().values()}
        | {_normal(os.path.dirname(__file__)), _normal(os.path.join(sys.base_prefix, "DLLs"))}
    )
    for name, module in list(sys.modules.items()):
        paths = [getattr(module, "__file__", None) or ""]
        with contextlib.suppress(Exception):
            paths += list(getattr(module, "__path__", []))
        for path in map(_normal, filter(None, paths)):
            if not path.startswith(installed):
                sys.modules.pop(name, None)
                break
    importlib.invalidate_caches()


_spawned = False


def _watch_processes(event: str, details: tuple[object, ...]) -> None:
    global _spawned
    if event == "subprocess.Popen" and "python" in f"{details[0]} {details[1]}".lower():
        _spawned = True


def _run_once(
    target: str, tests: list[str], rule_id: str | None = None, rootdir: str | None = None
) -> dict[str, object]:
    global _spawned
    import pytest

    from .plugin import RuleRemover

    root, path, env = Path.cwd(), list(sys.path), dict(os.environ)
    _forget_project()
    _spawned = False
    plugin = RuleRemover(target, rule_id)
    output = io.StringIO()
    # Only a failing baseline needs a traceback; a caught rule needs just the test's name.
    options = ["-q", "-p", "no:cacheprovider", f"--tb={'no' if rule_id else 'short'}"]
    if rootdir:  # otherwise pytest scans the parents of a temporary folder, which is slow
        options += ["--rootdir", rootdir, "--confcutdir", rootdir]
    try:
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = int(pytest.main([*options, *tests], [plugin]))
    except BaseException as error:  # a broken target must be reported, not kill the worker
        code = -1
        output.write(f"\n{type(error).__name__}: {error}")
    finally:
        plugin.restore()
        os.chdir(root)
        sys.path[:] = path
        os.environ.clear()
        os.environ.update(env)
    return {"code": code, "output": output.getvalue()[-6000:],
            "reached": plugin.reached, "asserted": plugin.asserted, "spawned": _spawned}


def main() -> None:
    # Keep private copies of the pipes: tests may print to, or read from, the standard ones.
    requests = os.fdopen(os.dup(0), encoding="utf-8")
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
    null = os.open(os.devnull, os.O_RDWR)
    os.dup2(null, 0)
    os.dup2(null, 1)
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())

    import agents  # noqa: F401  # the slow import, done once
    import pytest  # noqa: F401

    sys.addaudithook(_watch_processes)
    print(json.dumps({"ready": True}), file=replies, flush=True)
    for line in requests:
        job = json.loads(line)
        print(json.dumps(_run_once(**job)), file=replies, flush=True)


if __name__ == "__main__":
    main()
