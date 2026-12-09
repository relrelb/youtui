"""End-to-end Textual UI tests for YouTuiApp."""

from __future__ import annotations

import asyncio

from textual.widgets import DataTable, Static

from youtui.app import YouTuiApp
from youtui.youtube import AudioStream, VideoResult


class FakePlayer:
    """In-memory stand-in for AudioPlayer."""

    def __init__(self) -> None:
        self.played: list[AudioStream] = []
        self.stop_calls = 0
        self._playing = False
        self._title: str | None = None

    @property
    def is_playing(self) -> bool:
        return self._playing

    @property
    def current_title(self) -> str | None:
        return self._title

    def play(self, stream: AudioStream) -> None:
        self.played.append(stream)
        self._playing = True
        self._title = stream.title

    def stop(self) -> None:
        self.stop_calls += 1
        self._playing = False
        self._title = None

    def poll_finished(self) -> tuple[str, str | None] | None:
        return None


def test_search_select_play_and_stop_flow() -> None:
    sample_results = [
        VideoResult(
            video_id="vid1",
            title="Synthwave Mix",
            channel="RetroFM",
            duration=180,
            url="https://www.youtube.com/watch?v=vid1",
        ),
        VideoResult(
            video_id="vid2",
            title="Ambient Study",
            channel="QuietSpace",
            duration=3660,
            url="https://www.youtube.com/watch?v=vid2",
        ),
    ]
    fake_player = FakePlayer()

    def fake_search(query: str) -> list[VideoResult]:
        assert query == "synthwave"
        return sample_results

    def fake_extract(url: str) -> AudioStream:
        assert url == "https://www.youtube.com/watch?v=vid1"
        return AudioStream(url="https://audio.example/vid1.opus", title="Synthwave Mix")

    async def scenario() -> None:
        app = YouTuiApp(
            player=fake_player,  # type: ignore[arg-type]
            search_fn=fake_search,
            extract_fn=fake_extract,
        )
        async with app.run_test() as pilot:
            # Type search query and submit
            await pilot.press(*"synthwave", "enter")
            await app.workers.wait_for_complete()
            await pilot.pause()

            table = app.query_one("#results", DataTable)
            assert table.row_count == 2
            assert table.get_row_at(0) == ["Synthwave Mix", "RetroFM", "03:00"]
            assert table.get_row_at(1) == ["Ambient Study", "QuietSpace", "1:01:00"]

            # Press Enter on the highlighted first result to play audio
            await pilot.press("enter")
            await app.workers.wait_for_complete()
            await pilot.pause()

            assert len(fake_player.played) == 1
            assert fake_player.played[0].title == "Synthwave Mix"
            status_text = str(app.query_one("#status", Static).render())
            assert "Playing: Synthwave Mix" in status_text

            # Press 's' to stop playback
            await pilot.press("s")
            await pilot.pause()

            assert fake_player.is_playing is False
            status_text = str(app.query_one("#status", Static).render())
            assert "Stopped" in status_text

    asyncio.run(scenario())
