"""Minimal tests for youtui."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

from textual.widgets import DataTable, Static

from youtui.app import YouTuiApp, format_duration, get_audio_stream, search_youtube


def test_format_duration() -> None:
    assert format_duration(None) == "--"
    assert format_duration(0) == "00:00"
    assert format_duration(125) == "02:05"
    assert format_duration(3661) == "1:01:01"


def test_search_and_audio_extraction() -> None:
    ydl = MagicMock()
    ydl.__enter__.return_value = ydl
    ydl.extract_info.return_value = {
        "entries": [
            {"id": "abc", "title": "Song", "channel": "Artist", "duration": 90},
            {"title": "Missing ID"},
        ]
    }
    with patch("youtui.app.yt_dlp.YoutubeDL", return_value=ydl):
        results = search_youtube("lofi", limit=5)

    assert results == [
        {
            "title": "Song",
            "channel": "Artist",
            "duration": 90,
            "url": "https://www.youtube.com/watch?v=abc",
        }
    ]

    ydl.extract_info.return_value = {
        "url": "https://audio.example/stream.opus",
        "http_headers": {"User-Agent": "Test"},
    }
    with patch("youtui.app.yt_dlp.YoutubeDL", return_value=ydl):
        assert get_audio_stream("https://www.youtube.com/watch?v=abc") == (
            "https://audio.example/stream.opus",
            {"User-Agent": "Test"},
        )


def test_tui_search_play_and_stop() -> None:
    fake_proc = MagicMock()
    fake_proc.poll.return_value = None
    sample = [
        {
            "title": "Synthwave",
            "channel": "RetroFM",
            "duration": 180,
            "url": "https://www.youtube.com/watch?v=vid1",
        }
    ]

    async def scenario() -> None:
        with (
            patch("youtui.app.search_youtube", return_value=sample),
            patch(
                "youtui.app.get_audio_stream",
                return_value=("https://audio.example/vid1.opus", {}),
            ),
            patch("youtui.app.subprocess.Popen", return_value=fake_proc) as popen,
        ):
            app = YouTuiApp()
            async with app.run_test() as pilot:
                await pilot.press(*"synth", "enter")
                await app.workers.wait_for_complete()
                await pilot.pause()

                table = app.query_one("#results", DataTable)
                assert table.get_row_at(0) == ["Synthwave", "RetroFM", "03:00"]

                await pilot.press("enter")
                await app.workers.wait_for_complete()
                await pilot.pause()

                popen.assert_called_once()
                assert "Playing: Synthwave" in str(
                    app.query_one("#status", Static).render()
                )

                await pilot.press("s")
                await pilot.pause()

                fake_proc.terminate.assert_called_once()
                assert "Stopped" in str(app.query_one("#status", Static).render())

    asyncio.run(scenario())
