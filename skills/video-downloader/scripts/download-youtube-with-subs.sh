#!/usr/bin/env bash
# Default YouTube flow: download the video, fetch bilingual subtitles, and mux them
# into <downloads>/<title>/<title>[subbed].mp4. Only [subbed].mp4 is kept: the
# original video and the .srt files are deleted once they are muxed.
#   --keep-original  keep the video without subtitles
#   --keep-subs      keep the .srt files
# Only the linked video is handled: a video opened inside a playlist gets just
# that video, and a playlist or channel link is refused.
# usage: download-youtube-with-subs.sh [--keep-original] [--keep-subs] [extra yt-dlp args...] <youtube-url>
# Prints the [subbed].mp4 path as its last line.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
download_video="${script_dir}/download-video.sh"
download_subs="${script_dir}/download-youtube-subs.sh"
mux_subs="${script_dir}/mux-video-subs.sh"

if [[ $# -lt 1 ]]; then
  echo "usage: download-youtube-with-subs.sh [--keep-original] [--keep-subs] [extra yt-dlp args...] <youtube-url>" >&2
  exit 1
fi

url="${!#}"
args=()
keep_original=0
keep_subs=0
if [[ $# -gt 1 ]]; then
  for arg in "${@:1:$#-1}"; do
    case "${arg}" in
      --keep-original)
        keep_original=1
        ;;
      --keep-subs)
        keep_subs=1
        ;;
      -o|--output|--output=*)
        echo "download-youtube-with-subs.sh does not support custom -o/--output; the one-step flow relies on deterministic paths in the downloads folder" >&2
        exit 1
        ;;
      --yes-playlist)
        echo "download-youtube-with-subs.sh handles one video at a time and does not support --yes-playlist; to download every video in a list, run download-video.sh --yes-playlist" >&2
        exit 1
        ;;
      *)
        args+=("${arg}")
        ;;
    esac
  done
fi

download_video_args=()
download_subs_args=()
if [[ ${#args[@]} -gt 0 ]]; then
  download_video_args=("${args[@]}")
  download_subs_args=("${args[@]}")
fi
download_video_args+=("${url}")
download_subs_args+=("${url}")

"${download_video}" "${download_video_args[@]}"

subs_output="$("${download_subs}" "${download_subs_args[@]}")"
subtitle_path="$(tail -n 1 <<<"${subs_output}")"
original_lang="$(sed -n 's/^original language: //p' <<<"${subs_output}" | tail -n 1)"
if [[ -z "${subtitle_path}" || ! -f "${subtitle_path}" ]]; then
  echo "bilingual subtitle not found for ${url}" >&2
  exit 1
fi

subdir="$(dirname "${subtitle_path}")"
base_name="$(basename "${subtitle_path%.bilingual.zh-en.srt}")"

video_path=""
for candidate in \
  "${subdir}/${base_name}.mp4" \
  "${subdir}/${base_name}.mkv" \
  "${subdir}/${base_name}.webm" \
  "${subdir}/${base_name}.mov"; do
  if [[ -f "${candidate}" ]]; then
    video_path="${candidate}"
    break
  fi
done

if [[ -z "${video_path}" ]]; then
  echo "downloaded video not found in ${subdir}" >&2
  exit 1
fi

subbed_path="$("${mux_subs}" --original "${original_lang:-en}" "${video_path}" "${subtitle_path}" | tail -n 1)"

# Check [subbed].mp4 really has video and subtitle tracks. A download cut short
# (e.g. by a dropped connection) can leave a video with no readable frames, and
# ffmpeg then writes a subtitle-only file; report that as a failure, not success.
stream_types="$(ffprobe -v error -show_entries stream=codec_type -of csv=p=0 "${subbed_path}" 2>/dev/null || true)"
if ! grep -qx video <<<"${stream_types}" || ! grep -qx subtitle <<<"${stream_types}"; then
  echo "couldn't confirm video and subtitle tracks in ${subbed_path}; the download is probably incomplete. Kept the original video and .srt files; delete the folder and download again" >&2
  exit 1
fi

# [subbed].mp4 now holds the video, audio and subtitles, so the sources are
# duplicates.
if [[ "${keep_subs}" -eq 0 ]]; then
  # Patterns that match nothing stay literal, and rm -f ignores them.
  rm -f -- "${subdir}/${base_name}".*.srt "${subdir}/${base_name}".*.vtt
fi
if [[ "${keep_original}" -eq 0 ]]; then
  rm -f -- "${video_path}"
fi

echo "${subbed_path}"
