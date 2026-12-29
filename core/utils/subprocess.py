from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass, field


class CancelledError(RuntimeError):
    """Raised when a cancellable operation was cancelled."""


class CancellationToken:
    """Thread-safe cancellation signal wrapper."""

    def __init__(self, event: threading.Event | None = None):
        self._event = event or threading.Event()
        self._stop_event = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    @property
    def stop_requested(self) -> bool:
        return self._stop_event.is_set()

    def cancel(self) -> None:
        self._event.set()

    def stop(self) -> None:
        """Request a graceful stop of in-progress capture without cancelling analysis."""
        self._stop_event.set()

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise CancelledError("Operation cancelled")

    def child(self) -> CancellationToken:
        return _ChildToken(self)


class _ChildToken(CancellationToken):
    def __init__(self, parent: CancellationToken):
        super().__init__()
        self._parent = parent

    @property
    def cancelled(self) -> bool:
        return self._event.is_set() or self._parent.cancelled

    @property
    def stop_requested(self) -> bool:
        return self._stop_event.is_set() or self._parent.stop_requested

    def cancel(self) -> None:
        self._event.set()

    def stop(self) -> None:
        self._stop_event.set()

    def wait(self, timeout: float | None = None) -> bool:
        if self.cancelled:
            return True
        end = time.monotonic() + timeout if timeout is not None else None
        while not self.cancelled:
            remaining = None if end is None else max(0.0, end - time.monotonic())
            self._event.wait(0.05 if remaining is None or remaining > 0.05 else remaining)
            if end is not None and time.monotonic() >= end:
                break
        return self.cancelled


@dataclass
class CommandResult:
    args: list[str]
    returncode: int | None
    stdout: bytes = b""
    stderr: bytes = b""
    timed_out: bool = False
    cancelled: bool = False
    duration: float = 0.0

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out and not self.cancelled

    @property
    def stderr_text(self) -> str:
        return self.stderr.decode("utf-8", errors="replace")

    @property
    def stdout_text(self) -> str:
        return self.stdout.decode("utf-8", errors="replace")


@dataclass
class CommandSpec:
    args: list[str]
    timeout: float | None = None
    cwd: str | None = None
    env: dict[str, str] | None = None
    max_output_bytes: int = 8 * 1024 * 1024
    stdin_data: bytes | None = None


def run_command(spec: CommandSpec, cancel: CancellationToken | None = None) -> CommandResult:
    """Run a subprocess with an argument array (never a shell)."""
    if not spec.args or not isinstance(spec.args, list):
        raise ValueError("Command args must be a non-empty argument list")
    if any(not isinstance(a, str) for a in spec.args):
        raise ValueError("All command arguments must be strings")
    start = time.monotonic()
    proc = subprocess.Popen(
        spec.args,
        shell=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.PIPE if spec.stdin_data is not None else subprocess.DEVNULL,
        cwd=spec.cwd,
        env=spec.env,
    )
    timed_out = False
    cancelled = False
    assert proc.stdout is not None and proc.stderr is not None
    try:
        deadline = start + spec.timeout if spec.timeout is not None else None
        if spec.stdin_data is not None and proc.stdin is not None:
            try:
                proc.stdin.write(spec.stdin_data)
                proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass
        stdout_chunks: list[bytes] = []
        stderr_chunks: list[bytes] = []
        total_stdout = 0
        total_stderr = 0

        def _drain(pipe, sink: list[bytes], limit: int) -> None:
            nonlocal total_stdout, total_stderr
            while True:
                chunk = pipe.read(65536)
                if not chunk:
                    break
                # Preserve bounded memory: drop excess beyond limit.
                if sink is stdout_chunks:
                    if total_stdout < spec.max_output_bytes:
                        keep = chunk[: spec.max_output_bytes - total_stdout]
                        sink.append(keep)
                        total_stdout += len(keep)
                else:
                    if total_stderr < spec.max_output_bytes:
                        keep = chunk[: spec.max_output_bytes - total_stderr]
                        sink.append(keep)
                        total_stderr += len(keep)

        t_out = threading.Thread(target=_drain, args=(proc.stdout, stdout_chunks, spec.max_output_bytes), daemon=True)
        t_err = threading.Thread(target=_drain, args=(proc.stderr, stderr_chunks, spec.max_output_bytes), daemon=True)
        t_out.start()
        t_err.start()

        while proc.poll() is None:
            if cancel is not None and cancel.cancelled:
                cancelled = True
                proc.kill()
                break
            if deadline is not None and time.monotonic() > deadline:
                timed_out = True
                proc.kill()
                break
            time.sleep(0.02)
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)
        t_out.join(timeout=1.0)
        t_err.join(timeout=1.0)
        return CommandResult(
            args=list(spec.args),
            returncode=proc.returncode,
            stdout=b"".join(stdout_chunks),
            stderr=b"".join(stderr_chunks),
            timed_out=timed_out,
            cancelled=cancelled,
            duration=time.monotonic() - start,
        )
    finally:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=1.0)
            except Exception:
                pass


@dataclass
class StreamProcess:
    """A long-running subprocess whose stdout is consumed incrementally."""

    args: list[str]
    proc: subprocess.Popen
    stderr_chunks: list[bytes] = field(default_factory=list)
    _stderr_thread: threading.Thread | None = None
    _max_stderr: int = 128 * 1024

    @classmethod
    def start(cls, args: list[str], *, env: dict[str, str] | None = None, cwd: str | None = None, stdin_data: bytes | None = None) -> StreamProcess:
        if not args or any(not isinstance(a, str) for a in args):
            raise ValueError("Command args must be a non-empty list of strings")
        proc = subprocess.Popen(
            args,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
            cwd=cwd,
            env=env,
            bufsize=0,
        )
        sp = cls(args=list(args), proc=proc)
        if stdin_data is not None and proc.stdin is not None:
            try:
                proc.stdin.write(stdin_data)
                proc.stdin.close()
            except OSError:
                pass
        assert proc.stderr is not None
        sp._stderr_thread = threading.Thread(target=sp._drain_stderr, args=(proc.stderr,), daemon=True)
        sp._stderr_thread.start()
        return sp

    def _drain_stderr(self, pipe) -> None:
        total = 0
        while True:
            chunk = pipe.read(4096)
            if not chunk:
                break
            if total < self._max_stderr:
                keep = chunk[: self._max_stderr - total]
                self.stderr_chunks.append(keep)
                total += len(keep)

    def iter_stdout(self, chunk_size: int = 32768, timeout: float | None = None, cancel: CancellationToken | None = None) -> Iterable[bytes]:
        assert self.proc.stdout is not None
        deadline = time.monotonic() + timeout if timeout is not None else None
        while True:
            if cancel is not None:
                cancel.raise_if_cancelled()
            if deadline is not None and time.monotonic() > deadline:
                self.kill()
                raise TimeoutError("Subprocess read timed out")
            chunk = self.proc.stdout.read(chunk_size)
            if not chunk:
                break
            yield chunk

    @property
    def stderr_text(self) -> str:
        return b"".join(self.stderr_chunks).decode("utf-8", errors="replace")

    def poll(self) -> int | None:
        return self.proc.poll()

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
        try:
            self.proc.wait(timeout=2.0)
        except Exception:
            pass

    def close(self) -> int | None:
        try:
            if self.proc.stdout is not None:
                self.proc.stdout.close()
        except Exception:
            pass
        try:
            if self._stderr_thread is not None:
                self._stderr_thread.join(timeout=1.0)
        except Exception:
            pass
        try:
            return self.proc.wait(timeout=2.0)
        except Exception:
            self.kill()
            return self.proc.returncode
