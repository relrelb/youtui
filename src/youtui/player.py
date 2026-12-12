"""ffplay audio playback controller with pause/resume and seeking."""

from __future__ import annotations

import signal
import subprocess
from time import monotonic


class AudioPlayer:
    def __init__(self) -> None:
        self._process: subprocess.Popen[bytes] | None = None
        self._reset_state()

    def _reset_state(self) -> None:
        self.stream_url: str | None = None
        self.headers: dict[str, str] = {}
        self.title = ""
        self.duration: float | None = None
        self.elapsed = 0.0
        self.started_at: float | None = None
        self.paused = False

    def _active_process(self) -> subprocess.Popen[bytes] | None:
        if self._process is not None and self._process.poll() is None:
            return self._process
        return None

    @property
    def has_process(self) -> bool:
        return self._process is not None

    @property
    def is_running(self) -> bool:
        return self._active_process() is not None

    @property
    def is_finished(self) -> bool:
        return self._process is not None and self._process.poll() is not None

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
        try:
            self._spawn(0.0)
        except Exception:
            self._reset_state()
            raise
        self.started_at = monotonic()

    def pause(self) -> bool:
        process = self._active_process()
        if process is None or self.paused:
            return False
        process.send_signal(signal.SIGSTOP)
        self.elapsed = self.current_elapsed()
        self.started_at = None
        self.paused = True
        return True

    def resume(self) -> bool:
        if not self.paused:
            return False
        if process := self._active_process():
            process.send_signal(signal.SIGCONT)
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
        was_playing = self.is_running and not self.paused
        was_paused = self.paused
        if not was_playing and not was_paused:
            return None

        target = self._clamp(self.current_elapsed() + delta)
        self._terminate()
        self.elapsed = target
        if was_playing:
            self.paused = False
            self._spawn(target)
            self.started_at = monotonic()
        else:
            self.started_at = None
            self.paused = True
        return target

    def finish(self) -> float:
        self.elapsed = float(self.duration) if self.duration else self.current_elapsed()
        self._process = None
        self.started_at = None
        self.paused = False
        return self.elapsed

    def stop(self) -> None:
        self._terminate()
        self._reset_state()

    def current_elapsed(self) -> float:
        elapsed = self.elapsed
        if self.started_at is not None:
            elapsed += max(0.0, monotonic() - self.started_at)
        return self._clamp(elapsed)

    def _clamp(self, seconds: float) -> float:
        clamped = max(0.0, seconds)
        if self.duration is not None and self.duration >= 0:
            return min(clamped, float(self.duration))
        return clamped

    def _spawn(self, start: float) -> None:
        if not self.stream_url:
            return
        cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]
        if start > 0:
            cmd += ["-ss", f"{start:.2f}"]
        if self.headers:
            header_str = "".join(f"{k}: {v}\r\n" for k, v in self.headers.items())
            cmd += ["-headers", header_str]
        self._process = subprocess.Popen(
            [*cmd, self.stream_url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def _terminate(self) -> None:
        if process := self._active_process():
            if self.paused:
                process.send_signal(signal.SIGCONT)
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
        self._process = None
