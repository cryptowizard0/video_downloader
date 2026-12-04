#!/usr/bin/env bash
# Mux a bilingual .srt into an MP4 as a mov_text track (QuickTime-friendly).
# --original zh names a Chinese video's track "Chinese-English (Chinese original)",
# so subtitle-text.sh keeps the Chinese side instead of the English translation.
# The name goes into handler_name: MP4 keeps that, but drops a stream's title.
# usage: mux-video-subs.sh [--original en|zh] <video.mp4> <subtitle.srt> [output.mp4]
set -euo pipefail

usage="usage: mux-video-subs.sh [--original en|zh] <video.mp4> <subtitle.srt> [output.mp4]"
track_title="Chinese-English"
if [[ "${1:-}" == "--original" ]]; then
  case "${2:-}" in
    en) ;;
    zh) track_title="Chinese-English (Chinese original)" ;;
    *)
      echo "${usage}" >&2
      exit 1
      ;;
  esac
  shift 2
fi

if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "${usage}" >&2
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
  -metadata:s:s:0 title="${track_title}" \
  -metadata:s:s:0 handler_name="${track_title}" \
  -movflags +faststart \
  "${output_path}"

echo "${output_path}"
