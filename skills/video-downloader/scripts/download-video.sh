#!/usr/bin/env bash
# Download a video to <downloads>/<title>/<title>.<ext>, preferring a directly playable format.
# Only the video the link points to downloads: a video opened inside a playlist
# gets just that video, and a playlist or channel link is refused. Pass
# --yes-playlist to download every video in the list.
# usage: download-video.sh [--yes-playlist] [extra yt-dlp args...] <url>
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${script_dir}/common.sh"

yt_dlp="$(resolve_yt_dlp)"
downloads_dir="$(resolve_downloads_dir)"

has_output=0
has_format=0
has_sort=0
whole_list=0

for arg in "$@"; do
  case "${arg}" in
    --yes-playlist)
      whole_list=1
      ;;
    -o|--output|--output=*)
      has_output=1
      ;;
    -f|--format|--format=*)
      has_format=1
      ;;
    -S|--format-sort|--format-sort=*)
      has_sort=1
      ;;
  esac
done

args=("$@")

if [[ "${has_output}" -eq 0 ]]; then
  # One folder per video: downloads/<title>/<title>.ext
  args+=(-o "${downloads_dir}/%(title)s/%(title)s.%(ext)s")
fi

if [[ "${has_format}" -eq 0 ]]; then
  if command -v ffmpeg >/dev/null 2>&1; then
    args+=(
      -f "bv*+ba/b"
      --merge-output-format mp4
    )
  else
    # Prefer directly playable progressive files when ffmpeg is unavailable.
    args+=(
      -f "best[ext=mp4][acodec!=none][vcodec!=none][protocol!=m3u8][protocol!=m3u8_native]/best[acodec!=none][vcodec!=none][protocol!=m3u8][protocol!=m3u8_native]/best[protocol!=m3u8][protocol!=m3u8_native]"
    )
  fi
fi

if [[ "${has_sort}" -eq 0 ]]; then
  # Highest resolution first. Among formats of the same resolution prefer avc
  # (then h265 > vp9 > av1) and m4a audio, which QuickTime plays on every Mac.
  # Above 1080p YouTube usually offers only VP9/AV1, which older Macs' QuickTime
  # may not play; pass -S "+vcodec:avc,res" to cap at what H.264 offers.
  # res must come before acodec: "bv*" also matches muxed formats, and ranking
  # audio first makes 360p format 18 (video + m4a) beat 1080p video-only streams.
  args+=(-S "res,+vcodec:avc,+acodec:m4a")
fi

if [[ "${whole_list}" -eq 1 ]]; then
  exec "${yt_dlp}" "${args[@]}"
fi

status=0
"${yt_dlp}" "${single_video_args[@]}" "${args[@]}" || status=$?
if stopped_at_list "${status}" "$@"; then
  explain_list_link "${!#}"
  exit "${list_link_exit}"
fi
exit "${status}"
