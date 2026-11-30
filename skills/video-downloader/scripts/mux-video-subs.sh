#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "usage: mux-video-subs.sh <video.mp4> <subtitle.srt> [output.mp4]" >&2
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "ffmpeg not found. Install ffmpeg before muxing subtitles." >&2
  exit 1
fi

video_path="$1"
subtitle_path="$2"
output_path="${3:-}"

if [[ ! -f "${video_path}" ]]; then
  echo "video file not found: ${video_path}" >&2
  exit 1
fi

if [[ ! -f "${subtitle_path}" ]]; then
  echo "subtitle file not found: ${subtitle_path}" >&2
  exit 1
fi

if [[ -z "${output_path}" ]]; then
  output_path="${video_path%.mp4}[subbed].mp4"
fi

audio_codec="$(ffprobe -v error -select_streams a:0 -show_entries stream=codec_name -of default=nw=1:nk=1 "${video_path}" 2>/dev/null || true)"
audio_args=(-c:a copy)
case "${audio_codec}" in
  ""|aac|alac|ac3|eac3)
    ;;
  *)
    # QuickTime support is more reliable with AAC in MP4 than with copied web codecs like Opus.
    audio_args=(-c:a aac -b:a 192k)
    ;;
esac

ffmpeg -y \
  -i "${video_path}" \
  -i "${subtitle_path}" \
  -map 0:v:0 \
  -map 0:a:0? \
  -map 1:0 \
  -c:v copy \
  "${audio_args[@]}" \
  -c:s mov_text \
  -metadata:s:s:0 language=zho \
  -metadata:s:s:0 title="Chinese-English" \
  -movflags +faststart \
  "${output_path}"

echo "${output_path}"
