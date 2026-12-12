"""Minimal YouTube audio TUI."""

from __future__ import annotations

import subprocess

import yt_dlp
from textual import work
from textual.app import App, ComposeResult
from textual.widgets import DataTable, Footer, Input, Static
from textual.worker import get_current_worker


def format_duration(seconds: int | float | None) -> str:
    if seconds is None or seconds < 0:
        return "--"
    mins, secs = divmod(int(seconds), 60)
    hours, mins = divmod(mins, 60)
    return f"{hours}:{mins:02d}:{secs:02d}" if hours else f"{mins:02d}:{secs:02d}"


def search_youtube(query: str, limit: int = 10) -> list[dict]:
    opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist"}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False) or {}

    results = []
    for entry in info.get("entries") or []:
        if not entry or not entry.get("id"):
            continue
        results.append(
            {
                "title": entry.get("title") or "Untitled",
                "channel": entry.get("channel") or entry.get("uploader") or "Unknown",
                "duration": entry.get("duration"),
                "url": f"https://www.youtube.com/watch?v={entry['id']}",
            }
        )
    return results


def get_audio_stream(url: str) -> tuple[str, dict[str, str]]:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "format": "bestaudio/best",
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}

    stream_url = info.get("url") or (info.get("requested_formats") or [{}])[0].get("url")
    if not stream_url:
        raise RuntimeError("No playable audio stream found")
    return stream_url, info.get("http_headers") or {}


class YouTuiApp(App[None]):
    CSS = """
    #results { height: 1fr; }
    #status { height: 1; padding: 0 1; }
    """
    BINDINGS = [
        ("/", "focus_search", "Search"),
        ("s", "stop", "Stop"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict] = []
        self.player: subprocess.Popen[bytes] | None = None

    def compose(self) -> ComposeResult:
        yield Input(placeholder="Search YouTube...", id="search")
        yield DataTable(id="results", cursor_type="row")
        yield Static("Type a search and press Enter", id="status")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#results", DataTable)
        table.add_columns("Title", "Channel", "Duration")
        self.query_one("#search", Input).focus()

    def on_unmount(self) -> None:
        self.workers.cancel_group(self, "play")
        self._stop_player()

    def action_focus_search(self) -> None:
        search = self.query_one("#search", Input)
        search.focus()
        search.action_select_all()

    def action_stop(self) -> None:
        self.workers.cancel_group(self, "play")
        self._stop_player()
        self._set_status("Stopped")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        query = event.value.strip()
        if not query:
            return
        self._set_status(f"Searching: {query}...")
        self._run_search(query)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        video = self.results[event.cursor_row]
        self._stop_player()
        self._set_status(f"Loading: {video['title']}...")
        self._run_play(video)

    @work(thread=True, exclusive=True, group="search")
    def _run_search(self, query: str) -> None:
        worker = get_current_worker()
        try:
            results = search_youtube(query)
        except Exception as err:
            if not worker.is_cancelled:
                self.call_from_thread(self._set_status, f"Error: {err}")
            return
        if not worker.is_cancelled:
            self.call_from_thread(self._show_results, results)

    @work(thread=True, exclusive=True, group="play")
    def _run_play(self, video: dict) -> None:
        worker = get_current_worker()
        try:
            stream_url, headers = get_audio_stream(video["url"])
        except Exception as err:
            if not worker.is_cancelled:
                self.call_from_thread(self._set_status, f"Error: {err}")
            return
        if not worker.is_cancelled:
            self.call_from_thread(
                self._start_player, stream_url, headers, video["title"]
            )

    def _show_results(self, results: list[dict]) -> None:
        self.results = results
        table = self.query_one("#results", DataTable)
        table.clear()
        for video in results:
            table.add_row(
                video["title"],
                video["channel"],
                format_duration(video["duration"]),
            )
        if results:
            table.focus()
            self._set_status(f"{len(results)} results — Enter to play")
        else:
            self._set_status("No results")

    def _start_player(
        self, stream_url: str, headers: dict[str, str], title: str
    ) -> None:
        self._stop_player()
        cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]
        if headers:
            header_str = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
            cmd += ["-headers", header_str]
        cmd.append(stream_url)
        try:
            self.player = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as err:
            self._set_status(f"Error: {err}")
            return
        self._set_status(f"Playing: {title}")

    def _stop_player(self) -> None:
        if self.player and self.player.poll() is None:
            self.player.terminate()
            try:
                self.player.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.player.kill()
        self.player = None

    def _set_status(self, text: str) -> None:
        self.query_one("#status", Static).update(text)


def main() -> None:
    YouTuiApp().run()


if __name__ == "__main__":
    main()
