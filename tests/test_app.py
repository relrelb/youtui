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
from youtui.playlist import Playlist
from youtui.youtube import (
    AudioStream,
    Video,
    format_duration,
    get_audio_stream,
    is_youtube_url,
    search_youtube,
)


def _tracks(count: int = 3) -> list[Video]:
    return [
        Video(
            url=f"https://www.youtube.com/watch?v=v{i}",
            title=f"Track {i}",
            channel=f"Artist {i}",
            duration=120 + 60 * i,
        )
        for i in range(1, count + 1)
    ]


@contextmanager
def _mock_runtime(
    results: list[Video],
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
    stream = AudioStream(
        url="https://audio.example/stream.opus",
        title=stream_title,
        duration=stream_duration,
    )
    with (
        patch("youtui.app.search_youtube", return_value=results) as search_mock,
        patch("youtui.app.get_audio_stream", return_value=stream) as stream_mock,
        patch("youtui.player.subprocess.Popen", side_effect=spawn),
        patch("youtui.player.monotonic", side_effect=lambda: now[0]),
    ):
        yield procs, commands, search_mock, stream_mock


async def _press(pilot, *keys: str) -> None:
    await pilot.press(*keys)
    await pilot.pause()


async def _press_and_wait(pilot, *keys: str) -> None:
    await pilot.press(*keys)
    await pilot.app.workers.wait_for_complete()
    await pilot.pause()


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
            Video(
                url="https://www.youtube.com/watch?v=abc",
                title="Song",
                channel="Artist",
                duration=90,
            )
        ]

    ydl.extract_info.return_value = {
        "url": "https://audio.example/stream.opus",
        "http_headers": {"User-Agent": "Test"},
        "title": "Song",
        "duration": 90,
    }
    with patch("youtui.youtube.yt_dlp.YoutubeDL", return_value=ydl):
        assert get_audio_stream("https://www.youtube.com/watch?v=abc") == AudioStream(
            url="https://audio.example/stream.opus",
            headers={"User-Agent": "Test"},
            title="Song",
            duration=90,
        )


def test_playlist_operations() -> None:
    v1, v2, v3 = _tracks(3)
    pl = Playlist()
    assert not pl
    assert pl.next_index() is None

    # Append prevents duplicates
    assert pl.append(v3)
    assert not pl.append(v3)
    assert pl.insert_next(v2)
    assert [v.title for v in pl] == ["Track 2", "Track 3"]

    # Insert next while playing moves existing items and ignores currently playing
    pl.current_index = 0
    assert pl.insert_next(v1)
    assert pl.insert_next(v3)
    assert [v.title for v in pl] == ["Track 2", "Track 3", "Track 1"]
    assert not pl.insert_next(v2)

    # Stepping and next_index
    assert pl.step(-1) is None
    assert pl.step(1) == 1
    pl.current_index = 1
    assert pl.next_index() == 2

    # Remove before playing shifts current_index; removing current clears it
    assert pl.remove(0)
    assert [v.title for v in pl] == ["Track 3", "Track 1"]
    assert pl.current_index == 0
    assert pl.remove(0)
    assert pl.current_index is None
    assert pl.remove(0)
    assert not pl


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
        assert player.seek(5.0) is None
        player.play("https://audio.example/a.opus", title="Song", duration=180)
        assert player.is_running
        assert player.current_elapsed() == 0.0

        # Pause freezes elapsed; resume continues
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

        # Stopping while paused sends SIGCONT before terminate and clears state
        assert player.pause()
        player.stop()
        procs[-1].send_signal.assert_called_with(signal.SIGCONT)
        procs[-1].terminate.assert_called_once()
        assert player.title == ""
        assert player.stream_url is None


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

    def slow_search(_query: str) -> list[Video]:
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

        with patch("youtui.app.search_youtube", return_value=[]):
            app = YouTuiApp()
            async with app.run_test() as pilot:
                await _press_and_wait(pilot, *"nothing", "enter")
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

                await _press_and_wait(pilot, *"lofi hip", "ctrl+q", "enter")
                assert app.is_running
                assert search.value == "lofi hip"

                # Play Track 1 and verify centered icon controls
                await _press_and_wait(pilot, "enter")
                assert str(prev_btn.label) == "⏮"
                assert str(pause_btn.label) == "⏸"
                assert str(next_btn.label) == "⏭"
                left_gap = prev_btn.region.x - controls.region.x
                right_gap = controls.region.right - next_btn.region.right
                assert abs(left_gap - right_gap) <= 1

                # Removed keys do not stop or exit
                await _press(pilot, "s", "q", "ctrl+q")
                assert app.is_running
                procs[0].terminate.assert_not_called()

                # Progress display, Spacebar toggle, and progress-bar seeking
                clock[0] = 160.0
                app._update_progress()
                await pilot.pause()
                assert bar.progress == 60.0
                assert str(time_label.render()) == "01:00 / 03:00"

                await _press(pilot, "space")
                assert str(pause_btn.label) == "▶"
                assert "Paused: Track 1" in _status(app)

                await _press(pilot, "space")
                assert str(pause_btn.label) == "⏸"

                await _press(pilot, "down", "down", "right")
                assert app.focused is bar
                assert bar.progress == 65.0
                assert "-ss" in cmds[-1] and "65.00" in cmds[-1]

                await _press(pilot, "left")
                assert bar.progress == 60.0

                # Next / Prev step across results
                await pilot.click("#next")
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert "Playing: Track 2" in _status(app)

                await pilot.click("#prev")
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert "Playing: Track 1" in _status(app)

                # Spacebar in search input stays text; Ctrl+C exits cleanly
                await _press(pilot, "up", "up", "up", "end", "space")
                assert app.focused is search
                assert not app.player.paused
                assert search.value == "lofi hip "

                await _press(pilot, "ctrl+c")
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
                await _press(pilot, "down")
                assert app.focused is progress
                await _press(pilot, "up")
                assert app.focused is search

                # Populate results and switch between results and playlist
                await _press_and_wait(pilot, *"jazz", "enter")
                assert app.focused is results
                await _press(pilot, "right")
                assert app.focused is results  # empty playlist
                await _press(pilot, "a", "right")
                assert app.focused is playlist
                await _press(pilot, "left")
                assert app.focused is results

                # Vertical traversal through progress and controls buttons
                await _press(pilot, "down", "down")
                assert app.focused is progress
                await _press(pilot, "down")
                assert app.focused is pause_btn
                await _press(pilot, "left")
                assert app.focused is prev_btn
                await _press(pilot, "right", "right")
                assert app.focused is next_btn
                await _press(pilot, "up")
                assert app.focused is progress
                await _press(pilot, "up")
                assert app.focused is results
                await _press(pilot, "up", "up")
                assert app.focused is search

    asyncio.run(scenario())


def test_playlist_ui_and_auto_advance() -> None:
    async def scenario() -> None:
        with _mock_runtime(_tracks(3)) as (procs, _cmds, _s, _st):
            app = YouTuiApp()
            async with app.run_test() as pilot:
                results = app.query_one("#results", DataTable)
                playlist = app.query_one("#playlist", DataTable)
                panel = app.query_one("#playlist-panel")

                # Typing 'piano' stays in search input; 'p' does not toggle panel
                await _press_and_wait(pilot, *"piano", "enter")
                await _press(pilot, "p")
                assert not panel.has_class("visible")

                # Play Track 1, queue Track 3 ('a'), play Track 2 next ('n')
                await _press_and_wait(pilot, "enter")
                await _press(pilot, "down", "down", "a", "a")
                assert panel.has_class("visible")
                assert _playlist_titles(playlist) == ["Track 3"]

                await _press(pilot, "up", "n")
                assert _playlist_titles(playlist) == ["Track 2", "Track 3"]

                # Track 1 finishes -> auto-advances to Track 2
                procs[0].poll.return_value = 0
                app._update_progress()
                await app.workers.wait_for_complete()
                await pilot.pause()
                assert "Playing: Track 2" in _status(app)
                assert playlist.get_row_at(0)[0] == ">"

                # Delete items in playlist -> hides panel and focuses results
                playlist.focus()
                await _press(pilot, "delete", "delete")
                assert playlist.row_count == 0
                assert not panel.has_class("visible")
                assert app.focused is results

    asyncio.run(scenario())
