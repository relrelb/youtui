"""Tests for youtui."""

from __future__ import annotations

import asyncio
import signal
import threading
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest
from textual.widgets import Button, DataTable, Input, ProgressBar, Static

from youtui.app import YouTuiApp, main
from youtui.player import AudioPlayer
from youtui.youtube import (
    format_duration,
    get_audio_stream,
    is_youtube_url,
    search_youtube,
)


def _tracks(count: int = 3) -> list[dict]:
    return [
        {
            "title": f"Track {i}",
            "channel": f"Artist {i}",
            "duration": 120 + 60 * i,
            "url": f"https://www.youtube.com/watch?v=v{i}",
        }
        for i in range(1, count + 1)
    ]


@contextmanager
def _mock_runtime(
    results: list[dict],
    *,
    stream_title: str | None = None,
    stream_duration: float | None = None,
    clock: list[float] | None = None,
):
    procs: list[MagicMock] = []
    commands: list[list[str]] = []

    def spawn(cmd: list[str], **_kwargs: object) -> MagicMock:
        commands.append(cmd)
        proc = MagicMock()
        proc.poll.return_value = None
        procs.append(proc)
        return proc

    now = clock if clock is not None else [100.0]
    with (
        patch("youtui.app.search_youtube", return_value=results) as search_mock,
        patch(
            "youtui.app.get_audio_stream",
            return_value={
                "url": "https://audio.example/stream.opus",
                "headers": {},
                "title": stream_title,
                "duration": stream_duration,
            },
        ) as stream_mock,
        patch("youtui.player.subprocess.Popen", side_effect=spawn),
        patch("youtui.player.monotonic", side_effect=lambda: now[0]),
    ):
        yield procs, commands, search_mock, stream_mock


def _playlist_titles(table: DataTable) -> list[str]:
    return [table.get_row_at(i)[1] for i in range(table.row_count)]


def _status(app: YouTuiApp) -> str:
    return str(app.query_one("#status", Static).render())


# --- Pure unit tests ---


def test_format_duration() -> None:
    assert format_duration(None) == "--"
    assert format_duration(-5) == "--"
    assert format_duration(0) == "00:00"
    assert format_duration(125) == "02:05"
    assert format_duration(3661) == "1:01:01"


def test_is_youtube_url() -> None:
    for url in (
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ",
        "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://m.youtube.com/watch?v=dQw4w9WgXcQ&t=10",
        "https://www.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube.com/live/dQw4w9WgXcQ",
    ):
        assert is_youtube_url(url)

    for text in (
        "lofi hip hop",
        "https://example.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/",
        "https://www.youtube.com/results?search_query=lofi",
    ):
        assert not is_youtube_url(text)


def test_search_and_audio_extraction() -> None:
    ydl = MagicMock()
    ydl.__enter__.return_value = ydl
    ydl.extract_info.return_value = {
        "entries": [
            {"id": "abc", "title": "Song", "channel": "Artist", "duration": 90},
            {"title": "Missing ID"},
        ]
    }
    with patch("youtui.youtube.yt_dlp.YoutubeDL", return_value=ydl):
        assert search_youtube("lofi", limit=5) == [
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
        "title": "Song",
        "duration": 90,
    }
    with patch("youtui.youtube.yt_dlp.YoutubeDL", return_value=ydl):
        assert get_audio_stream("https://www.youtube.com/watch?v=abc") == {
            "url": "https://audio.example/stream.opus",
            "headers": {"User-Agent": "Test"},
            "title": "Song",
            "duration": 90,
        }


def test_audio_player_lifecycle_and_seeking() -> None:
    procs: list[MagicMock] = []
    commands: list[list[str]] = []
    clock = [100.0]

    def spawn(cmd: list[str], **_kwargs: object) -> MagicMock:
        commands.append(cmd)
        proc = MagicMock()
        proc.poll.return_value = None
        procs.append(proc)
        return proc

    with (
        patch("youtui.player.subprocess.Popen", side_effect=spawn),
        patch("youtui.player.monotonic", side_effect=lambda: clock[0]),
    ):
        player = AudioPlayer()
        player.play("https://audio.example/a.opus", title="Song", duration=180)
        assert player.is_running
        assert player.current_elapsed() == 0.0

        # Advance time, pause freezes elapsed, resume continues
        clock[0] = 160.0
        assert player.pause()
        procs[0].send_signal.assert_called_with(signal.SIGSTOP)
        clock[0] = 200.0
        assert player.current_elapsed() == 60.0

        assert player.resume()
        procs[0].send_signal.assert_called_with(signal.SIGCONT)
        clock[0] = 210.0
        assert player.current_elapsed() == 70.0

        # Seek while playing respawns ffplay at offset
        assert player.seek(5.0) == 75.0
        assert "-ss" in commands[-1] and "75.00" in commands[-1]

        # Seek while paused updates elapsed without spawning until resume
        assert player.pause()
        before = len(commands)
        assert player.seek(-10.0) == 65.0
        assert len(commands) == before
        assert player.resume()
        assert "-ss" in commands[-1] and "65.00" in commands[-1]

        # Stopping while paused sends SIGCONT before terminate
        assert player.pause()
        player.stop()
        procs[-1].send_signal.assert_called_with(signal.SIGCONT)
        procs[-1].terminate.assert_called_once()


def test_main_parses_cli_args() -> None:
    with patch("youtui.app.YouTuiApp") as app_cls:
        main([])
        app_cls.assert_called_with(None)
        app_cls.return_value.run.assert_called_once()

        main(["lofi hip hop"])
        app_cls.assert_called_with("lofi hip hop")

        main(["https://youtu.be/vid1"])
        app_cls.assert_called_with("https://youtu.be/vid1")

        with pytest.raises(SystemExit):
            main(["lofi", "hip", "hop"])


# --- TUI integration tests ---


def test_search_box_icon_spinner_and_theme() -> None:
    started = threading.Event()
    release = threading.Event()

    def slow_search(_query: str) -> list[dict]:
        started.set()
        release.wait(timeout=5)
        return _tracks(1)

    async def scenario() -> None:
        with patch("youtui.app.search_youtube", side_effect=slow_search):
            app = YouTuiApp()
            async with app.run_test() as pilot:
                bar = app.query_one("#search-bar")
                icon = app.query_one("#search-icon", Static)
                search = app.query_one(Input)
                results = app.query_one("#results", DataTable)

                # YouTube theme and unified search box with icon inside border
                assert app.theme == "youtube"
                assert app.current_theme.background == "#0f0f0f"
                assert app.current_theme.primary == "#ff0033"
                assert (
                    bar.styles.border_top[1].hex.lower()
                    == app.theme_variables["primary"].lower()
                )
                assert bar.content_region.contains_region(icon.region)
                assert bar.content_region.contains_region(search.region)
                assert icon.region.right == search.region.x
                assert not search.styles.border_top[0]
                assert str(icon.render()) == "🔍"

                # Searching swaps icon for spinner without status noise
                await pilot.press(*"ambient", "enter")
                assert await asyncio.to_thread(started.wait, 2)
                await pilot.pause()
                assert icon.has_class("searching")
                assert str(icon.render()) in "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
                assert "Searching" not in _status(app)

                release.set()
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert not icon.has_class("searching")
                assert str(icon.render()) == "🔍"
                assert "results" not in _status(app)
                assert results.row_count == 1

        # Empty search does not emit "No results"
        with patch("youtui.app.search_youtube", return_value=[]):
            app = YouTuiApp()
            async with app.run_test() as pilot:
                await pilot.press(*"nothing", "enter")
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert "No results" not in _status(app)

    asyncio.run(scenario())


def test_cli_auto_search_and_auto_play() -> None:
    async def scenario() -> None:
        with _mock_runtime(_tracks(1)) as (_procs, _cmds, search, _stream):
            app = YouTuiApp("lofi beats")
            async with app.run_test() as pilot:
                await app.workers.wait_for_complete()
                await pilot.pause()
                search.assert_called_once_with("lofi beats")
                assert app.query_one(Input).value == "lofi beats"
                assert app.query_one("#results", DataTable).get_row_at(0) == [
                    "Track 1",
                    "Artist 1",
                    "03:00",
                ]

        url = "https://youtu.be/dQw4w9WgXcQ"
        with _mock_runtime([], stream_title="Direct Track", stream_duration=180) as (
            procs,
            _cmds,
            search,
            stream,
        ):
            app = YouTuiApp(url)
            async with app.run_test() as pilot:
                await app.workers.wait_for_complete()
                await pilot.pause()
                search.assert_not_called()
                stream.assert_called_once_with(url)
                assert len(procs) == 1
                assert "Playing: Direct Track" in _status(app)
                assert app.query_one("#progress", ProgressBar).total == 180
                assert str(app.query_one("#time", Static).render()) == "00:00 / 03:00"

    asyncio.run(scenario())


def test_playback_controls_spacebar_seeking_and_exit() -> None:
    clock = [100.0]

    async def scenario() -> None:
        with _mock_runtime(_tracks(2), clock=clock) as (procs, cmds, _s, _st):
            app = YouTuiApp()
            async with app.run_test() as pilot:
                search = app.query_one(Input)
                bar = app.query_one("#progress", ProgressBar)
                time_label = app.query_one("#time", Static)
                prev_btn = app.query_one("#prev", Button)
                pause_btn = app.query_one("#pause", Button)
                next_btn = app.query_one("#next", Button)
                controls = app.query_one("#controls")

                # Typing spaces in Input inserts spaces and Ctrl+Q does not exit
                await pilot.press(*"lofi hip", "ctrl+q", "enter")
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert app.is_running
                assert search.value == "lofi hip"

                # Play Track 1 and verify centered icon controls
                await pilot.press("enter")
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert str(prev_btn.label) == "⏮"
                assert str(pause_btn.label) == "⏸"
                assert str(next_btn.label) == "⏭"
                left_gap = prev_btn.region.x - controls.region.x
                right_gap = controls.region.right - next_btn.region.right
                assert abs(left_gap - right_gap) <= 1

                # 's', 'q', 'ctrl+q' do not stop or exit
                await pilot.press("s", "q", "ctrl+q")
                await pilot.pause()
                assert app.is_running
                procs[0].terminate.assert_not_called()

                # Progress updates and Spacebar toggles pause/resume
                clock[0] = 160.0
                app._update_progress()
                await pilot.pause()
                assert bar.progress == 60.0
                assert str(time_label.render()) == "01:00 / 03:00"

                await pilot.press("space")
                await pilot.pause()
                assert str(pause_btn.label) == "▶"
                assert "Paused: Track 1" in _status(app)

                await pilot.press("space")
                await pilot.pause()
                assert str(pause_btn.label) == "⏸"

                # Seek on progress bar with left/right arrows
                await pilot.press("down", "down", "right")
                await pilot.pause()
                assert app.focused is bar
                assert bar.progress == 65.0
                assert "-ss" in cmds[-1] and "65.00" in cmds[-1]

                await pilot.press("left")
                await pilot.pause()
                assert bar.progress == 60.0

                # Next and Prev step across results
                await pilot.click("#next")
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert "Playing: Track 2" in _status(app)
                assert app.query_one("#results", DataTable).cursor_row == 1

                await pilot.click("#prev")
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert "Playing: Track 1" in _status(app)

                # Spacebar in search input stays text; Ctrl+C exits from input
                await pilot.press("up", "up", "up", "end", "space")
                await pilot.pause()
                assert app.focused is search
                assert not app.player.paused
                assert search.value == "lofi hip "

                await pilot.press("ctrl+c")
                await pilot.pause()
                assert not app.is_running

            procs[-1].terminate.assert_called_once()

    asyncio.run(scenario())


def test_arrow_navigation() -> None:
    async def scenario() -> None:
        with _mock_runtime(_tracks(2)):
            app = YouTuiApp()
            async with app.run_test() as pilot:
                search = app.query_one(Input)
                results = app.query_one("#results", DataTable)
                playlist = app.query_one("#playlist", DataTable)
                progress = app.query_one("#progress", ProgressBar)
                prev_btn = app.query_one("#prev", Button)
                pause_btn = app.query_one("#pause", Button)
                next_btn = app.query_one("#next", Button)

                # Empty results: Input <-> progress
                await pilot.press("down")
                await pilot.pause()
                assert app.focused is progress
                await pilot.press("up")
                await pilot.pause()
                assert app.focused is search

                # Populate results and queue one item
                await pilot.press(*"jazz", "enter")
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert app.focused is results

                await pilot.press("right")
                await pilot.pause()
                assert app.focused is results  # empty playlist

                await pilot.press("a", "right")
                await pilot.pause()
                assert app.focused is playlist

                await pilot.press("left")
                await pilot.pause()
                assert app.focused is results

                # Vertical traversal: results -> progress -> buttons -> input
                await pilot.press("down", "down")
                await pilot.pause()
                assert app.focused is progress

                await pilot.press("down")
                await pilot.pause()
                assert app.focused is pause_btn

                await pilot.press("left")
                await pilot.pause()
                assert app.focused is prev_btn

                await pilot.press("right", "right")
                await pilot.pause()
                assert app.focused is next_btn

                await pilot.press("up")
                await pilot.pause()
                assert app.focused is progress

                await pilot.press("up")
                await pilot.pause()
                assert app.focused is results

                await pilot.press("up", "up")
                await pilot.pause()
                assert app.focused is search

    asyncio.run(scenario())


def test_playlist_queue_play_next_dedup_delete_and_auto_advance() -> None:
    async def scenario() -> None:
        with _mock_runtime(_tracks(3)) as (procs, _cmds, _s, _st):
            app = YouTuiApp()
            async with app.run_test() as pilot:
                results = app.query_one("#results", DataTable)
                playlist = app.query_one("#playlist", DataTable)
                panel = app.query_one("#playlist-panel")

                # Typing 'piano' stays in search input; 'p' does not toggle playlist
                await pilot.press(*"piano", "enter")
                await app.workers.wait_for_complete()
                await pilot.pause()
                await pilot.press("p")
                await pilot.pause()
                assert not panel.has_class("visible")

                # Play Track 1, queue Track 3 ('a'), play Track 2 next ('n')
                await pilot.press("enter")
                await app.workers.wait_for_complete()
                await pilot.pause()

                await pilot.press("down", "down", "a", "a")  # duplicate ignored
                await pilot.pause()
                assert panel.has_class("visible")
                assert _playlist_titles(playlist) == ["Track 3"]

                await pilot.press("up", "n")
                await pilot.pause()
                assert _playlist_titles(playlist) == ["Track 2", "Track 3"]

                # Track 1 finishes -> auto-advances to Track 2
                procs[0].poll.return_value = 0
                app._update_progress()
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert "Playing: Track 2" in _status(app)
                assert playlist.get_row_at(0)[0] == ">"

                # Play-next inserts Track 1 after Track 2, then moves Track 3 next
                await pilot.press("up", "n", "down", "down", "n")
                await pilot.pause()
                assert _playlist_titles(playlist) == ["Track 2", "Track 3", "Track 1"]

                # Play-next on currently playing Track 2 does not duplicate it
                await pilot.press("up", "n")
                await pilot.pause()
                assert _playlist_titles(playlist) == ["Track 2", "Track 3", "Track 1"]

                # Next / Prev step through playlist
                await pilot.click("#next")
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert "Playing: Track 3" in _status(app)
                assert playlist.get_row_at(1)[0] == ">"

                # Delete Track 2 (before playing Track 3) shifts marker to row 0
                playlist.focus()
                await pilot.press("up", "delete")
                await pilot.pause()
                assert _playlist_titles(playlist) == ["Track 3", "Track 1"]
                assert playlist.get_row_at(0)[0] == ">"

                # Delete remaining items hides panel and returns focus to results
                await pilot.press("delete", "delete")
                await pilot.pause()
                assert playlist.row_count == 0
                assert not panel.has_class("visible")
                assert app.focused is results

    asyncio.run(scenario())
