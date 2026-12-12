"""YouTube URL parsing, search, and audio stream extraction via yt-dlp."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import yt_dlp

YDL_OPTS = {"quiet": True, "no_warnings": True}


def format_duration(seconds: int | float | None) -> str:
    if seconds is None or seconds < 0:
        return "--"
    mins, secs = divmod(int(seconds), 60)
    hours, mins = divmod(mins, 60)
    return f"{hours}:{mins:02d}:{secs:02d}" if hours else f"{mins:02d}:{secs:02d}"


def is_youtube_url(text: str) -> bool:
    parsed = urlparse(text.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    path = parsed.path.strip("/")
    if host == "youtu.be":
        return bool(path)
    if host == "youtube.com" or host.endswith(".youtube.com"):
        if path == "watch":
            return bool(parse_qs(parsed.query).get("v"))
        parts = path.split("/")
        return (
            len(parts) >= 2
            and parts[0] in {"shorts", "live", "embed"}
            and bool(parts[1])
        )
    return False


def search_youtube(query: str, limit: int = 10) -> list[dict]:
    opts = {**YDL_OPTS, "extract_flat": "in_playlist"}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False) or {}
    return [
        {
            "title": entry.get("title") or "Untitled",
            "channel": entry.get("channel") or entry.get("uploader") or "Unknown",
            "duration": entry.get("duration"),
            "url": f"https://www.youtube.com/watch?v={entry['id']}",
        }
        for entry in info.get("entries") or []
        if entry and entry.get("id")
    ]


def get_audio_stream(url: str) -> dict:
    opts = {**YDL_OPTS, "format": "bestaudio/best", "noplaylist": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}
    stream_url = info.get("url") or (info.get("requested_formats") or [{}])[0].get(
        "url"
    )
    if not stream_url:
        raise RuntimeError("No playable audio stream found")
    return {
        "url": stream_url,
        "headers": info.get("http_headers") or {},
        "title": info.get("title"),
        "duration": info.get("duration"),
    }
