"""ffplay audio playback controller with pause/resume and seeking."""

from __future__ import annotations

import signal
import subprocess
from time import monotonic


class AudioPlayer:
    def __init__(self) -> None:
        self.process: subprocess.Popen[bytes] | None = None
        self.stream_url: str | None = None
        self.headers: dict[str, str] = {}
        self.title = ""
        self.duration: float | None = None
        self.elapsed = 0.0
        self.started_at: float | None = None
        self.paused = False

    @property
    def is_running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    @property
    def is_finished(self) -> bool:
        return self.process is not None and self.process.poll() is not None

    def play(
        self,
        stream_url: str,
        *,
        headers: dict[str, str] | None = None,
        title: str = "",
        duration: float | None = None,
    ) -> None:
        self.stop()
        self.stream_url = stream_url
        self.headers = headers or {}
        self.title = title
        self.duration = duration
        self.elapsed = 0.0
        self.paused = False
        self._spawn(0.0)
        self.started_at = monotonic()

    def pause(self) -> bool:
        if not self.is_running or self.paused:
            return False
        assert self.process is not None
        self.process.send_signal(signal.SIGSTOP)
        self.elapsed = self.current_elapsed()
        self.started_at = None
        self.paused = True
        return True

    def resume(self) -> bool:
        if not self.paused:
            return False
        if self.is_running:
            assert self.process is not None
            self.process.send_signal(signal.SIGCONT)
        elif self.stream_url:
            self._spawn(self.elapsed)
        else:
            return False
        self.paused = False
        self.started_at = monotonic()
        return True

    def seek(self, delta: float) -> float | None:
        if not self.stream_url:
            return None
        target = max(0.0, self.current_elapsed() + delta)
        if self.duration is not None and self.duration >= 0:
            target = min(target, float(self.duration))

        was_playing = self.is_running and not self.paused
        was_paused = self.paused

        self._terminate()
        self.elapsed = target
        if was_playing:
            self.started_at = monotonic()
            self.paused = False
            self._spawn(target)
        elif was_paused:
            self.started_at = None
            self.paused = True
        return target

    def finish(self) -> float:
        self.elapsed = (
            float(self.duration) if self.duration else self.current_elapsed()
        )
        self.process = None
        self.started_at = None
        self.paused = False
        return self.elapsed

    def stop(self) -> None:
        self._terminate()
        self.stream_url = None
        self.headers = {}
        self.duration = None
        self.elapsed = 0.0
        self.started_at = None
        self.paused = False

    def current_elapsed(self) -> float:
        elapsed = self.elapsed
        if self.started_at is not None:
            elapsed += max(0.0, monotonic() - self.started_at)
        if self.duration is not None and self.duration >= 0:
            return min(elapsed, float(self.duration))
        return elapsed

    def _spawn(self, start: float) -> None:
        if not self.stream_url:
            return
        cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]
        if start > 0:
            cmd += ["-ss", f"{start:.2f}"]
        if self.headers:
            header_str = "".join(f"{k}: {v}\r\n" for k, v in self.headers.items())
            cmd += ["-headers", header_str]
        self.process = subprocess.Popen(
            [*cmd, self.stream_url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def _terminate(self) -> None:
        if self.is_running:
            assert self.process is not None
            if self.paused:
                self.process.send_signal(signal.SIGCONT)
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None
