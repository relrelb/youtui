"""YouTube search and audio stream extraction using yt-dlp."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import yt_dlp


@dataclass(frozen=True)
class VideoResult:
    """A single YouTube search result."""

    video_id: str
    title: str
    channel: str
    duration: int | None
    url: str


@dataclass(frozen=True)
class AudioStream:
    """Resolved playable audio stream returned by yt-dlp."""

    url: str
    title: str
    http_headers: dict[str, str] = field(default_factory=dict)
    is_hls: bool = False


def format_duration(seconds: int | float | None) -> str:
    """Format a duration in seconds as MM:SS or H:MM:SS."""
    if seconds is None or seconds < 0:
        return "--"
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def search_videos(query: str, limit: int = 10) -> list[VideoResult]:
    """Search YouTube via yt-dlp without requiring an API key."""
    cleaned = query.strip()
    if not cleaned:
        return []

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
    }

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{cleaned}", download=False)

    if not info:
        return []

    results: list[VideoResult] = []
    for entry in info.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        video_id = str(entry.get("id") or "")
        raw_url = str(entry.get("url") or "")
        if raw_url.startswith(("http://", "https://")):
            url = raw_url
        elif video_id:
            url = f"https://www.youtube.com/watch?v={video_id}"
        else:
            continue

        raw_duration = entry.get("duration")
        duration = int(raw_duration) if isinstance(raw_duration, (int, float)) else None
        channel = str(entry.get("channel") or entry.get("uploader") or "Unknown")
        title = str(entry.get("title") or "Untitled")

        results.append(
            VideoResult(
                video_id=video_id,
                title=title,
                channel=channel,
                duration=duration,
                url=url,
            )
        )

    return results


def extract_audio_stream(video_url: str) -> AudioStream:
    """Resolve the best audio-only stream URL and HTTP headers for a video."""
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "format": "bestaudio/best",
        "noplaylist": True,
    }

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(video_url, download=False)

    if not info:
        raise RuntimeError("Could not extract metadata for the selected video.")

    source = info
    stream_url = info.get("url")
    if not stream_url:
        requested = info.get("requested_formats") or []
        if requested and isinstance(requested[0], dict):
            source = requested[0]
            stream_url = source.get("url")

    if not stream_url:
        raise RuntimeError("No playable audio stream URL was found.")

    raw_headers = source.get("http_headers") or info.get("http_headers") or {}
    http_headers = {str(k): str(v) for k, v in raw_headers.items()}
    protocol = str(source.get("protocol") or info.get("protocol") or "").lower()
    is_hls = "m3u8" in protocol or str(stream_url).lower().endswith(".m3u8")

    return AudioStream(
        url=str(stream_url),
        title=str(info.get("title") or "Untitled"),
        http_headers=http_headers,
        is_hls=is_hls,
    )
