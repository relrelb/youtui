# youtui

Minimal terminal UI for searching YouTube and playing audio with `yt-dlp` and `ffplay`.

## Run

```bash
uv run youtui
uv run youtui lofi hip hop
uv run youtui "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
```

## Controls

- `Enter` — search / play selected video
- `↑` / `↓` — navigate between search, results/playlist, progress bar, and playback buttons
- `←` / `→` — switch results/playlist, seek on progress bar, or switch playback buttons
- `/` — focus search
- `Space` — play / pause
- `a` — add selected video to end of playlist
- `n` — play selected video next
- `Delete` — remove selected item from playlist
- `⏮` / `▶` `⏸` / `⏭` — control playback and view progress in the bottom bar
- `Ctrl+C` — quit
