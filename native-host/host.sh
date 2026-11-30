#!/bin/bash
# Launcher that Chrome runs for the Video Downloader native messaging host.
# Chrome starts it with a bare PATH (/usr/bin:/bin:...), so add the tools the
# scripts need: python3, ffmpeg, and deno (yt-dlp needs deno to pass YouTube's
# JS checks). The release package bundles them in the skill's runtime/bin, which
# comes first; a git checkout uses Homebrew's.
here="$(cd "$(dirname "$0")" && pwd)"
export PATH="${here}/../skills/video-downloader/runtime/bin:/opt/homebrew/bin:/usr/local/bin:${HOME}/.deno/bin:${PATH}"
exec python3 "${here}/host.py" "$@"
