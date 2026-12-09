"""Textual TUI application for searching YouTube and playing audio."""

from __future__ import annotations

from collections.abc import Callable

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import DataTable, Footer, Header, Input, Static
from textual.worker import get_current_worker

from youtui.player import AudioPlayer
from youtui.youtube import (
    AudioStream,
    VideoResult,
    extract_audio_stream,
    format_duration,
    search_videos,
)

SearchFn = Callable[[str], list[VideoResult]]
ExtractFn = Callable[[str], AudioStream]


class YouTuiApp(App[None]):
    """Minimal YouTube audio TUI."""

    TITLE = "youtui"
    SUB_TITLE = "YouTube Audio TUI"

    CSS = """
    Screen {
        layout: vertical;
    }

    #search-input {
        margin: 1 1 0 1;
    }

    #results {
        height: 1fr;
        margin: 1 1 0 1;
    }

    #status {
        height: auto;
        padding: 0 2;
        margin: 1 1 0 1;
        background: $panel;
        color: $text;
    }
    """

    BINDINGS = [
        Binding("/", "focus_search", "Search"),
        Binding("escape", "focus_results", "Results", show=False),
        Binding("s", "stop_audio", "Stop"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(
        self,
        *,
        player: AudioPlayer | None = None,
        search_fn: SearchFn = search_videos,
        extract_fn: ExtractFn = extract_audio_stream,
    ) -> None:
        super().__init__()
        self.player = player or AudioPlayer()
        self._search_fn = search_fn
        self._extract_fn = extract_fn
        self._results: list[VideoResult] = []
        self._play_request_id = 0

    def compose(self) -> ComposeResult:
        yield Header()
        yield Input(placeholder="Search YouTube...", id="search-input")
        yield DataTable(id="results", cursor_type="row")
        yield Static("Ready — type a search query and press Enter", id="status")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#results", DataTable)
        table.add_columns("Title", "Channel", "Duration")
        self.query_one("#search-input", Input).focus()
        self.set_interval(0.5, self._check_playback)

    def on_unmount(self) -> None:
        self._play_request_id += 1
        self.player.stop()

    def action_focus_search(self) -> None:
        self.query_one("#search-input", Input).focus()

    def action_focus_results(self) -> None:
        self.query_one("#results", DataTable).focus()

    def action_stop_audio(self) -> None:
        self._play_request_id += 1
        was_playing = self.player.is_playing
        self.player.stop()
        self._set_status("Stopped" if was_playing else "Nothing is playing")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "search-input":
            return
        query = event.value.strip()
        if not query:
            self._set_status("Enter a search query first")
            return
        self._set_status(f"Searching for '{query}'...")
        self._run_search(query)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.data_table.id != "results":
            return
        index = event.cursor_row
        if index < 0 or index >= len(self._results):
            return
        video = self._results[index]
        self._play_request_id += 1
        request_id = self._play_request_id
        self.player.stop()
        self._set_status(f"Loading audio: {video.title}...")
        self._run_play(video, request_id)

    @work(thread=True, exclusive=True, group="search")
    def _run_search(self, query: str) -> None:
        worker = get_current_worker()
        try:
            results = self._search_fn(query)
        except Exception as exc:
            if not worker.is_cancelled:
                self.call_from_thread(self._set_status, f"Search error: {exc}")
            return

        if not worker.is_cancelled:
            self.call_from_thread(self._apply_search_results, query, results)

    @work(thread=True, exclusive=True, group="play")
    def _run_play(self, video: VideoResult, request_id: int) -> None:
        worker = get_current_worker()
        try:
            stream = self._extract_fn(video.url)
            if worker.is_cancelled or request_id != self._play_request_id:
                return
            self.player.play(stream)
        except Exception as exc:
            if not worker.is_cancelled and request_id == self._play_request_id:
                self.call_from_thread(self._set_status, f"Playback error: {exc}")
            return

        if not worker.is_cancelled and request_id == self._play_request_id:
            self.call_from_thread(self._set_status, f"Playing: {stream.title}")

    def _apply_search_results(self, query: str, results: list[VideoResult]) -> None:
        self._results = results
        table = self.query_one("#results", DataTable)
        table.clear()
        for idx, video in enumerate(results):
            table.add_row(
                video.title,
                video.channel,
                format_duration(video.duration),
                key=str(idx),
            )

        if results:
            self._set_status(
                f"Found {len(results)} results for '{query}' — press Enter to play"
            )
            table.focus()
        else:
            self._set_status(f"No results found for '{query}'")

    def _check_playback(self) -> None:
        finished = self.player.poll_finished()
        if finished is None:
            return
        title, error = finished
        if error:
            self._set_status(f"Playback error: {error}")
        else:
            self._set_status(f"Finished: {title}")

    def _set_status(self, message: str) -> None:
        self.query_one("#status", Static).update(message)


def main() -> None:
    """CLI entrypoint for youtui."""
    YouTuiApp().run()


if __name__ == "__main__":
    main()
