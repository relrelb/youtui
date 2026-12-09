"""Tests for YouTube search and audio stream extraction."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from youtui.youtube import (
    AudioStream,
    VideoResult,
    extract_audio_stream,
    format_duration,
    search_videos,
)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (None, "--"),
        (-5, "--"),
        (0, "00:00"),
        (9, "00:09"),
        (125, "02:05"),
        (3661, "1:01:01"),
        (65.9, "01:05"),
    ],
)
def test_format_duration(seconds: int | float | None, expected: str) -> None:
    assert format_duration(seconds) == expected


def test_search_videos_blank_query_skips_ytdlp() -> None:
    with patch("youtui.youtube.yt_dlp.YoutubeDL") as mock_ydl:
        assert search_videos("   ") == []
        mock_ydl.assert_not_called()


def test_search_videos_parses_entries() -> None:
    fake_info = {
        "entries": [
            {
                "id": "abc123",
                "title": "Lofi Beats",
                "channel": "Chillhop",
                "duration": 215,
                "url": "abc123",
            },
            {
                "id": "xyz789",
                "title": "Full URL Video",
                "uploader": "FallbackUploader",
                "duration": None,
                "url": "https://www.youtube.com/watch?v=xyz789",
            },
            {"title": "Missing ID and URL"},
        ]
    }
    ydl_instance = MagicMock()
    ydl_instance.extract_info.return_value = fake_info
    ydl_cm = MagicMock()
    ydl_cm.__enter__.return_value = ydl_instance

    with patch("youtui.youtube.yt_dlp.YoutubeDL", return_value=ydl_cm):
        results = search_videos("lofi", limit=5)

    ydl_instance.extract_info.assert_called_once_with("ytsearch5:lofi", download=False)
    assert results == [
        VideoResult(
            video_id="abc123",
            title="Lofi Beats",
            channel="Chillhop",
            duration=215,
            url="https://www.youtube.com/watch?v=abc123",
        ),
        VideoResult(
            video_id="xyz789",
            title="Full URL Video",
            channel="FallbackUploader",
            duration=None,
            url="https://www.youtube.com/watch?v=xyz789",
        ),
    ]


def test_extract_audio_stream_http() -> None:
    fake_info = {
        "title": "Sample Track",
        "url": "https://audio.example/stream.webm",
        "http_headers": {"User-Agent": "TestAgent"},
        "protocol": "https",
    }
    ydl_instance = MagicMock()
    ydl_instance.extract_info.return_value = fake_info
    ydl_cm = MagicMock()
    ydl_cm.__enter__.return_value = ydl_instance

    with patch("youtui.youtube.yt_dlp.YoutubeDL", return_value=ydl_cm):
        stream = extract_audio_stream("https://www.youtube.com/watch?v=abc123")

    assert stream == AudioStream(
        url="https://audio.example/stream.webm",
        title="Sample Track",
        http_headers={"User-Agent": "TestAgent"},
        is_hls=False,
    )


def test_extract_audio_stream_hls_and_missing_url() -> None:
    hls_info = {
        "title": "Live Radio",
        "url": "https://audio.example/playlist.m3u8",
        "protocol": "m3u8_native",
    }
    ydl_instance = MagicMock()
    ydl_instance.extract_info.return_value = hls_info
    ydl_cm = MagicMock()
    ydl_cm.__enter__.return_value = ydl_instance

    with patch("youtui.youtube.yt_dlp.YoutubeDL", return_value=ydl_cm):
        stream = extract_audio_stream("https://www.youtube.com/watch?v=live1")
    assert stream.is_hls is True

    ydl_instance.extract_info.return_value = {"title": "No Stream"}
    with patch("youtui.youtube.yt_dlp.YoutubeDL", return_value=ydl_cm):
        with pytest.raises(RuntimeError, match="No playable audio stream"):
            extract_audio_stream("https://www.youtube.com/watch?v=empty")
