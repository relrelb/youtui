"""Minimal YouTube audio TUI."""

from __future__ import annotations

import argparse
import asyncio
from typing import ClassVar

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.events import Key
from textual.theme import Theme
from textual.widgets import Button, DataTable, Footer, Input, ProgressBar, Static

from youtui.player import AudioPlayer
from youtui.youtube import (
    format_duration,
    get_audio_stream,
    is_youtube_url,
    search_youtube,
)

SEEK_STEP = 5.0

YOUTUBE_THEME = Theme(
    name="youtube",
    primary="#ff0033",
    secondary="#aaaaaa",
    accent="#ff0033",
    foreground="#f1f1f1",
    background="#0f0f0f",
    surface="#181818",
    panel="#272727",
    boost="#3f3f3f",
    warning="#ffb300",
    error="#ff4e45",
    success="#2ba640",
    dark=True,
    variables={
        "block-cursor-background": "#272727",
        "block-cursor-foreground": "#f1f1f1",
        "block-cursor-blurred-background": "#1f1f1f",
        "block-cursor-blurred-foreground": "#aaaaaa",
        "footer-key-foreground": "#ff0033",
        "footer-description-foreground": "#aaaaaa",
        "footer-background": "#181818",
        "input-selection-background": "#ff0033 35%",
    },
)


class SearchIcon(Static):
    IDLE = "🔍"
    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

    def on_mount(self) -> None:
        self._frame = 0
        self.update(self.IDLE)
        self.set_interval(0.1, self._tick)

    def set_searching(self, active: bool) -> None:
        self.set_class(active, "searching")
        if active:
            self._frame = 0
            self.update(self.FRAMES[0])
        else:
            self.update(self.IDLE)

    def on_click(self) -> None:
        self.app.query_one(Input).focus()

    def _tick(self) -> None:
        if self.has_class("searching"):
            self._frame = (self._frame + 1) % len(self.FRAMES)
            self.update(self.FRAMES[self._frame])


class YouTuiApp(App[None], inherit_bindings=False):
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { background: $background; color: $foreground; }
    #search-bar { height: 3; background: #121212; border: tall #303030; }
    #search-bar:focus-within { border: tall $primary; }
    #search-icon {
        width: 3;
        height: 1;
        padding: 0 0 0 1;
        background: #121212;
        color: $secondary;
    }
    #search-icon.searching { color: $primary; }
    #search-bar Input {
        width: 1fr;
        height: 1;
        border: none;
        padding: 0 1;
        background: #121212;
        color: $foreground;
    }
    #search-bar Input:focus { background-tint: #000000 0%; }
    Input > .input--placeholder { color: #717171; }
    Input > .input--cursor { background: $foreground; color: $background; }
    Input > .input--selection { background: $primary 35%; color: $foreground; }
    #main { height: 1fr; }
    #results { width: 2fr; height: 1fr; background: $background; }
    DataTable > .datatable--header {
        background: $surface;
        color: $secondary;
        text-style: bold;
    }
    #playlist-panel {
        width: 1fr;
        height: 1fr;
        display: none;
        background: $surface;
        border-left: solid #303030;
    }
    #playlist-panel.visible { display: block; }
    #playlist-title {
        height: 1;
        padding: 0 1;
        background: #212121;
        color: $foreground;
        text-style: bold;
    }
    #playlist { height: 1fr; background: $surface; }
    #status { height: 1; padding: 0 1; color: $foreground; }
    #progress-row { height: 1; padding: 0 1; }
    #progress { width: 1fr; }
    #progress Bar { width: 1fr; }
    #progress Bar > .bar--bar,
    #progress Bar > .bar--complete,
    #progress Bar > .bar--indeterminate { color: $primary; background: $boost; }
    #progress:focus { background: $panel; }
    #progress:focus Bar > .bar--bar,
    #progress:focus Bar > .bar--complete { color: $error; background: #555555; }
    #time { width: auto; margin-left: 1; color: $secondary; }
    #controls { height: 1; align: center middle; }
    #controls Button {
        min-width: 5;
        margin: 0 1;
        background: $panel;
        color: $foreground;
    }
    #controls Button:hover { background: $boost; }
    #controls Button:focus {
        background: $primary;
        color: $foreground;
        text-style: bold;
    }
    """
    BINDINGS: ClassVar[list[Binding | tuple[str, str, str]]] = [
        ("/", "focus_search", "Search"),
        ("space", "toggle_pause", "Play/Pause"),
        ("a", "queue_end", "Queue"),
        ("n", "queue_next", "Play next"),
        Binding("ctrl+c", "quit", "Quit", priority=True),
    ]

    def __init__(self, initial: str | None = None) -> None:
        super().__init__()
        self.initial = initial
        self.results: list[dict] = []
        self.results_index: int | None = None
        self.playlist: list[dict] = []
        self.playlist_index: int | None = None
        self.current_video: dict | None = None
        self.player = AudioPlayer()

    def compose(self) -> ComposeResult:
        with Horizontal(id="search-bar"):
            yield SearchIcon(id="search-icon")
            yield Input(placeholder="Search YouTube...")
        with Horizontal(id="main"):
            yield DataTable(id="results", cursor_type="row")
            with Vertical(id="playlist-panel"):
                yield Static("Playlist", id="playlist-title")
                yield DataTable(id="playlist", cursor_type="row")
        yield Static(id="status")
        with Horizontal(id="progress-row"):
            yield ProgressBar(
                total=100, show_eta=False, show_percentage=False, id="progress"
            )
            yield Static("00:00 / --", id="time")
        with Horizontal(id="controls"):
            yield Button("⏮", id="prev", compact=True)
            yield Button("▶", id="pause", compact=True)
            yield Button("⏭", id="next", compact=True)
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(YOUTUBE_THEME)
        self.theme = "youtube"
        self.query_one("#results", DataTable).add_columns(
            "Title", "Channel", "Duration"
        )
        self.query_one("#playlist", DataTable).add_columns("", "Title", "Duration")
        self.query_one("#progress", ProgressBar).can_focus = True
        search = self.query_one(Input)
        search.focus()
        self.set_interval(0.5, self._update_progress)
        if not self.initial:
            return
        if is_youtube_url(self.initial):
            self._play({"url": self.initial})
        else:
            search.value = self.initial
            self._search(self.initial)

    def on_unmount(self) -> None:
        self.workers.cancel_all()
        self.player.stop()

    def action_focus_search(self) -> None:
        search = self.query_one(Input)
        search.focus()
        search.action_select_all()

    def action_queue_end(self) -> None:
        if not (video := self._selected_result()):
            return
        if self._find_in_playlist(video["url"]) is not None:
            self._set_status(f"Already in playlist: {video['title']}")
            return
        self.playlist.append(video)
        self._refresh_playlist()
        self._set_status(f"Queued: {video['title']}")

    def action_queue_next(self) -> None:
        if not (video := self._selected_result()):
            return
        existing = self._find_in_playlist(video["url"])
        if existing is not None:
            if existing == self.playlist_index:
                self._set_status(f"Already playing: {video['title']}")
                return
            self.playlist.pop(existing)
            if self.playlist_index is not None and existing < self.playlist_index:
                self.playlist_index -= 1
        insert_at = 0 if self.playlist_index is None else self.playlist_index + 1
        self.playlist.insert(insert_at, video)
        self._refresh_playlist()
        self._set_status(f"Playing next: {video['title']}")

    def action_toggle_pause(self) -> None:
        if self.player.paused:
            try:
                resumed = self.player.resume()
            except Exception as err:
                self._set_status(f"Error: {err}")
                return
            if resumed:
                self._set_play_state(playing=True)
            return

        if self.player.pause():
            self._set_play_state(playing=False)
            return

        self._replay_current()

    def on_key(self, event: Key) -> None:
        if event.key in {"up", "down", "left", "right", "delete"} and self._handle_key(
            event.key
        ):
            event.prevent_default()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if query := event.value.strip():
            self._search(query)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.data_table.id == "playlist":
            self._play_playlist(event.cursor_row)
        else:
            self._play_result(event.cursor_row)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "pause":
                self.action_toggle_pause()
            case "prev":
                self._step_track(-1)
            case "next":
                self._step_track(1)

    def _handle_key(self, key: str) -> bool:
        search = self.query_one(Input)
        results = self.query_one("#results", DataTable)
        playlist = self.query_one("#playlist", DataTable)
        progress = self.query_one("#progress", ProgressBar)
        buttons = [
            self.query_one("#prev", Button),
            self.query_one("#pause", Button),
            self.query_one("#next", Button),
        ]
        focused = self.focused

        if focused is search and key == "down":
            (self._first_list() or progress).focus()
            return True

        if isinstance(focused, DataTable):
            if key == "up" and focused.cursor_row == 0:
                search.focus()
                return True
            if key == "down" and focused.cursor_row >= focused.row_count - 1:
                progress.focus()
                return True
            if key == "right" and focused is results and playlist.row_count:
                playlist.focus()
                return True
            if key == "left" and focused is playlist and results.row_count:
                results.focus()
                return True
            if key == "delete" and focused is playlist and playlist.row_count:
                self._remove_playlist_item(playlist.cursor_row)
                return True
            return False

        if focused is progress:
            if key == "up":
                (self._first_list() or search).focus()
                return True
            if key == "down":
                buttons[1].focus()
                return True
            if key in {"left", "right"}:
                self._seek(-SEEK_STEP if key == "left" else SEEK_STEP)
                return True
            return False

        if focused in buttons:
            idx = buttons.index(focused)
            if key == "up":
                progress.focus()
                return True
            if key == "left" and idx > 0:
                buttons[idx - 1].focus()
                return True
            if key == "right" and idx < len(buttons) - 1:
                buttons[idx + 1].focus()
                return True

        return False

    def _first_list(self) -> DataTable | None:
        results = self.query_one("#results", DataTable)
        if results.row_count:
            return results
        playlist = self.query_one("#playlist", DataTable)
        return playlist if playlist.row_count else None

    def _selected_result(self) -> dict | None:
        table = self.query_one("#results", DataTable)
        if self.focused is table and 0 <= table.cursor_row < len(self.results):
            return self.results[table.cursor_row]
        return None

    def _find_in_playlist(self, url: str) -> int | None:
        return next(
            (i for i, item in enumerate(self.playlist) if item["url"] == url),
            None,
        )

    def _remove_playlist_item(self, index: int) -> None:
        if not (0 <= index < len(self.playlist)):
            return
        self.playlist.pop(index)
        if self.playlist_index is not None:
            if index < self.playlist_index:
                self.playlist_index -= 1
            elif index == self.playlist_index:
                self.playlist_index = None
        self._refresh_playlist()
        if self.playlist:
            self.query_one("#playlist", DataTable).move_cursor(
                row=min(index, len(self.playlist) - 1)
            )
        else:
            results = self.query_one("#results", DataTable)
            (results if results.row_count else self.query_one(Input)).focus()

    def _refresh_playlist(self) -> None:
        self.query_one("#playlist-panel").set_class(bool(self.playlist), "visible")
        table = self.query_one("#playlist", DataTable)
        table.clear()
        for idx, video in enumerate(self.playlist):
            marker = ">" if idx == self.playlist_index else ""
            table.add_row(marker, video["title"], format_duration(video["duration"]))

    def _step_track(self, delta: int) -> None:
        if self.playlist:
            items, current, play = (
                self.playlist,
                self.playlist_index,
                self._play_playlist,
            )
        else:
            items, current, play = self.results, self.results_index, self._play_result
        if not items:
            return
        if current is None:
            if delta > 0:
                play(0)
            return
        target = current + delta
        if 0 <= target < len(items):
            play(target)

    def _replay_current(self) -> None:
        if self.playlist:
            index = self.playlist_index if self.playlist_index is not None else 0
            if 0 <= index < len(self.playlist):
                self._play_playlist(index)
        elif self.results:
            index = (
                self.results_index
                if self.results_index is not None
                else self.query_one("#results", DataTable).cursor_row
            )
            if 0 <= index < len(self.results):
                self._play_result(index)
        elif self.current_video:
            self._play(self.current_video)

    def _play_result(self, index: int) -> None:
        self.results_index = index
        self.playlist_index = None
        self.query_one("#results", DataTable).move_cursor(row=index)
        self._refresh_playlist()
        self._play(self.results[index])

    def _play_playlist(self, index: int) -> None:
        self.playlist_index = index
        self._refresh_playlist()
        self.query_one("#playlist", DataTable).move_cursor(row=index)
        self._play(self.playlist[index])

    @work(exclusive=True, group="search")
    async def _search(self, query: str) -> None:
        icon = self.query_one("#search-icon", SearchIcon)
        icon.set_searching(True)
        try:
            results = await asyncio.to_thread(search_youtube, query)
        except Exception as err:
            icon.set_searching(False)
            self._set_status(f"Error: {err}")
            return

        icon.set_searching(False)
        table = self.query_one("#results", DataTable)
        self.results = results
        self.results_index = None
        table.clear()
        for video in results:
            table.add_row(
                video["title"],
                video["channel"],
                format_duration(video["duration"]),
            )
        if results:
            table.focus()

    @work(exclusive=True, group="play")
    async def _play(self, video: dict) -> None:
        self.current_video = video
        initial_title = video.get("title") or video["url"]
        initial_duration = video.get("duration")
        self.player.stop()
        self.query_one("#pause", Button).label = "⏸"
        self._render_progress(0.0, initial_duration)
        self._set_status(f"Loading: {initial_title}...")
        try:
            stream = await asyncio.to_thread(get_audio_stream, video["url"])
            title = video.get("title") or stream.get("title") or video["url"]
            duration = (
                initial_duration
                if initial_duration is not None
                else stream.get("duration")
            )
            self.player.play(
                stream["url"],
                headers=stream["headers"],
                title=title,
                duration=duration,
            )
        except Exception as err:
            self._set_status(f"Error: {err}")
            return

        self._render_progress(0.0, duration)
        self._set_play_state(playing=True)

    def _seek(self, delta: float) -> None:
        try:
            target = self.player.seek(delta)
        except Exception as err:
            self._set_status(f"Error: {err}")
            return
        if target is not None:
            self._render_progress(target, self.player.duration)

    def _update_progress(self) -> None:
        if self.player.process is None:
            return
        if self.player.is_finished:
            next_index = 0 if self.playlist_index is None else self.playlist_index + 1
            if self.playlist and next_index < len(self.playlist):
                self._play_playlist(next_index)
                return
            elapsed = self.player.finish()
            self._render_progress(elapsed, self.player.duration)
            self.query_one("#pause", Button).label = "▶"
            self._set_status(f"Finished: {self.player.title}")
            return
        self._render_progress(self.player.current_elapsed(), self.player.duration)

    def _render_progress(self, elapsed: float, total: float | None) -> None:
        self.query_one("#progress", ProgressBar).update(total=total, progress=elapsed)
        self.query_one("#time", Static).update(
            f"{format_duration(elapsed)} / {format_duration(total)}"
        )

    def _set_play_state(self, *, playing: bool) -> None:
        self.query_one("#pause", Button).label = "⏸" if playing else "▶"
        prefix = "Playing" if playing else "Paused"
        self._set_status(f"{prefix}: {self.player.title}")

    def _set_status(self, text: str) -> None:
        self.query_one("#status", Static).update(text)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="youtui",
        description="Minimal YouTube audio TUI.",
    )
    parser.add_argument("query", nargs="?", help="Search term or YouTube video URL")
    args = parser.parse_args(argv)
    initial = args.query.strip() or None if args.query else None
    YouTuiApp(initial).run()


if __name__ == "__main__":
    main()
