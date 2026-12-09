"""Tests for the ffplay AudioPlayer wrapper."""

from __future__ import annotations

import io
from unittest.mock import MagicMock, patch

import pytest

from youtui.player import AudioPlayer
from youtui.youtube import AudioStream


def test_build_command_http_with_headers() -> None:
    stream = AudioStream(
        url="https://audio.example/track.opus",
        title="Track",
        http_headers={"User-Agent": "CustomUA", "Referer": "https://youtube.com/"},
        is_hls=False,
    )
    cmd = AudioPlayer.build_command(stream)

    assert cmd[:5] == ["ffplay", "-nodisp", "-autoexit", "-loglevel", "error"]
    assert "-reconnect" in cmd
    assert "-reconnect_streamed" in cmd
    assert "-headers" in cmd
    headers_idx = cmd.index("-headers") + 1
    assert cmd[headers_idx] == "User-Agent: CustomUA\r\nReferer: https://youtube.com/\r\n"
    assert cmd[-1] == stream.url


def test_build_command_hls_omits_reconnect() -> None:
    stream = AudioStream(
        url="https://audio.example/live.m3u8",
        title="Live",
        http_headers={},
        is_hls=True,
    )
    cmd = AudioPlayer.build_command(stream)

    assert "-reconnect" not in cmd
    assert "-headers" not in cmd
    assert cmd[-1] == stream.url


def test_play_raises_when_ffplay_missing() -> None:
    player = AudioPlayer()
    stream = AudioStream(url="https://audio.example/a.opus", title="Track")

    with patch("youtui.player.shutil.which", return_value=None):
        with pytest.raises(RuntimeError, match="ffplay was not found"):
            player.play(stream)


def test_play_stop_and_poll_finished() -> None:
    proc = MagicMock()
    proc.poll.return_value = None
    proc.stderr = io.BytesIO(b"")

    player = AudioPlayer()
    stream = AudioStream(url="https://audio.example/a.opus", title="Track 1")

    with (
        patch("youtui.player.shutil.which", return_value="/usr/bin/ffplay"),
        patch("youtui.player.subprocess.Popen", return_value=proc) as mock_popen,
    ):
        player.play(stream)
        mock_popen.assert_called_once()
        assert player.is_playing is True
        assert player.current_title == "Track 1"
        assert player.poll_finished() is None

        player.stop()
        proc.terminate.assert_called_once()
        assert player.is_playing is False
        assert player.current_title is None


def test_poll_finished_reports_error_output() -> None:
    proc = MagicMock()
    proc.poll.return_value = 1
    proc.stderr = io.BytesIO(b"403 Forbidden\n")

    player = AudioPlayer()
    stream = AudioStream(url="https://audio.example/a.opus", title="Track 1")

    with (
        patch("youtui.player.shutil.which", return_value="/usr/bin/ffplay"),
        patch("youtui.player.subprocess.Popen", return_value=proc),
    ):
        player.play(stream)
        result = player.poll_finished()

    assert result == ("Track 1", "403 Forbidden")
    assert player.is_playing is False
