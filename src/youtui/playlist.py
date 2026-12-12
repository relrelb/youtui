"""In-memory playback queue with deduplication and current-track tracking."""

from __future__ import annotations

from collections.abc import Iterator

from youtui.youtube import Video


class Playlist:
    def __init__(self) -> None:
        self.items: list[Video] = []
        self.current_index: int | None = None

    def __bool__(self) -> bool:
        return bool(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, index: int) -> Video:
        return self.items[index]

    def __iter__(self) -> Iterator[Video]:
        return iter(self.items)

    def index_of(self, url: str) -> int | None:
        return next(
            (i for i, item in enumerate(self.items) if item.url == url),
            None,
        )

    def append(self, video: Video) -> bool:
        if self.index_of(video.url) is not None:
            return False
        self.items.append(video)
        return True

    def insert_next(self, video: Video) -> bool:
        existing = self.index_of(video.url)
        if existing is not None:
            if existing == self.current_index:
                return False
            self.items.pop(existing)
            if self.current_index is not None and existing < self.current_index:
                self.current_index -= 1
        insert_at = 0 if self.current_index is None else self.current_index + 1
        self.items.insert(insert_at, video)
        return True

    def remove(self, index: int) -> bool:
        if not (0 <= index < len(self.items)):
            return False
        self.items.pop(index)
        if self.current_index is not None:
            if index < self.current_index:
                self.current_index -= 1
            elif index == self.current_index:
                self.current_index = None
        return True

    def next_index(self) -> int | None:
        if not self.items:
            return None
        target = 0 if self.current_index is None else self.current_index + 1
        return target if target < len(self.items) else None

    def step(self, delta: int) -> int | None:
        if not self.items:
            return None
        if self.current_index is None:
            return 0 if delta > 0 else None
        target = self.current_index + delta
        return target if 0 <= target < len(self.items) else None
