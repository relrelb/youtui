"""Headless audio playback wrapper around ffplay."""

from __future__ import annotations

import shutil
import subprocess
import threading

from youtui.youtube import AudioStream


class AudioPlayer:
    """Manages a single background ffplay subprocess for audio playback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None
        self._current_title: str | None = None

    @staticmethod
    def build_command(stream: AudioStream) -> list[str]:
        """Build the ffplay command for an extracted audio stream."""
        cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "error"]
        if not stream.is_hls:
            cmd.extend(
                [
                    "-reconnect",
                    "1",
                    "-reconnect_streamed",
                    "1",
                    "-reconnect_delay_max",
                    "5",
                ]
            )
        if stream.http_headers:
            headers = "".join(f"{k}: {v}\r\n" for k, v in stream.http_headers.items())
            cmd.extend(["-headers", headers])
        cmd.append(stream.url)
        return cmd

    @property
    def is_playing(self) -> bool:
        """Return True if an ffplay subprocess is currently active."""
        with self._lock:
            return self._process is not None and self._process.poll() is None

    @property
    def current_title(self) -> str | None:
        """Title of the currently playing track, if any."""
        with self._lock:
            return self._current_title

    def play(self, stream: AudioStream) -> None:
        """Stop any current track and start playing the provided stream."""
        if shutil.which("ffplay") is None:
            raise RuntimeError(
                "ffplay was not found on PATH. Install ffmpeg to enable audio playback."
            )

        cmd = self.build_command(stream)
        with self._lock:
            self._stop_locked()
            self._process = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            self._current_title = stream.title

    def stop(self) -> None:
        """Stop any currently playing ffplay process."""
        with self._lock:
            self._stop_locked()

    def poll_finished(self) -> tuple[str, str | None] | None:
        """Check whether playback has ended since the last poll.

        Returns None if idle or still playing, otherwise (title, error_or_none).
        """
        with self._lock:
            if self._process is None:
                return None

            returncode = self._process.poll()
            if returncode is None:
                return None

            title = self._current_title or "Audio"
            error_message: str | None = None
            if returncode != 0:
                stderr_text = ""
                if self._process.stderr is not None:
                    try:
                        stderr_text = self._process.stderr.read().decode(
                            "utf-8", errors="replace"
                        ).strip()
                    except OSError:
                        stderr_text = ""
                error_message = stderr_text or f"ffplay exited with code {returncode}"

            self._cleanup_process_locked()
            return title, error_message

    def _stop_locked(self) -> None:
        proc = self._process
        if proc is None:
            self._current_title = None
            return

        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2.0)

        self._cleanup_process_locked()

    def _cleanup_process_locked(self) -> None:
        if self._process is not None and self._process.stderr is not None:
            try:
                self._process.stderr.close()
            except OSError:
                pass
        self._process = None
        self._current_title = None
