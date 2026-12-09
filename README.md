# youtui

Minimal terminal UI for searching YouTube and playing audio directly from the terminal using [Textual](https://textual.textualize.io/), [`yt-dlp`](https://github.com/yt-dlp/yt-dlp), and `ffplay`.

## Prerequisites

- [uv](https://docs.astral.sh/uv/)
- `ffplay` (bundled with `ffmpeg`)

## Run

```bash
uv run youtui
```

## Keybindings

| Key | Action |
| --- | --- |
| `/` | Focus search input |
| `Enter` (search) | Search YouTube |
| `Enter` (results) | Play selected audio stream |
| `s` | Stop playback |
| `q` | Quit |

## Development

```bash
uv run pytest -v
```
