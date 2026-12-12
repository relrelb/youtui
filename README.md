# youtui

Listen to YouTube from your terminal. No browser, no video overhead—just search, queue, and play audio.

## Demo

![youtui demo](docs/demo.svg)

## Features

- Search YouTube and stream audio straight to your speakers
- Launch directly into a search or a video URL from the command line
- Build a queue on the fly—append tracks or play one next, with auto-advance
- Navigate everything from the keyboard, including seeking along the progress bar

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- `ffplay` (comes with `ffmpeg`)
- Linux or macOS

```bash
# Install ffmpeg
sudo pacman -S ffmpeg    # Arch
sudo apt install ffmpeg  # Debian / Ubuntu
brew install ffmpeg      # macOS
```

## Install

Install `youtui` as a standalone command:

```bash
uv tool install .
```

Then run it from anywhere:

```bash
youtui
youtui "lofi hip hop"
youtui "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
```

Or try it from a local checkout without installing:

```bash
uv run youtui
```

## Troubleshooting

- **`ffplay` not found** — Make sure `ffmpeg` is installed and `ffplay` is on your `PATH`.
- **Playback fails or YouTube rejects a video** — YouTube frequently tweaks its stream format. Updating `yt-dlp` usually fixes it:
  ```bash
  uv lock --upgrade-package yt-dlp && uv sync
  ```
- **Windows** — Not supported right now; pausing relies on Unix process signals.

## Development

```bash
git config core.hooksPath .githooks  # enable pre-commit Ruff checks
uv run ruff check .
uv run pytest
```
