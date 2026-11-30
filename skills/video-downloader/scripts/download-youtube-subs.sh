#!/usr/bin/env bash
# Download YouTube en + zh-Hans subtitles and build a bilingual .srt in <downloads>/<title>/.
# usage: download-youtube-subs.sh [extra yt-dlp args...] <youtube-url>
# Prints the bilingual subtitle path as the last line of output.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${script_dir}/common.sh"
merge_script="${script_dir}/merge_srt_bilingual.py"

if [[ $# -lt 1 ]]; then
  echo "usage: download-youtube-subs.sh [extra yt-dlp args...] <youtube-url>" >&2
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found. Install Python 3 to merge bilingual subtitles." >&2
  exit 1
fi

yt_dlp="$(resolve_yt_dlp)"
downloads_dir="$(resolve_downloads_dir)"
shopt -s nullglob
temp_dir="$(mktemp -d "${TMPDIR:-/tmp}/video-downloader-subs.XXXXXX")"
trap 'rm -rf "${temp_dir}"' EXIT

url="${!#}"
args=()
if [[ $# -gt 1 ]]; then
  args=("${@:1:$#-1}")
fi

if [[ ${#args[@]} -gt 0 ]]; then
  for arg in "${args[@]}"; do
    case "${arg}" in
      -o|--output|--output=*)
        echo "download-youtube-subs.sh does not support custom -o/--output; subtitles go to the downloads folder deterministically" >&2
        exit 1
        ;;
      --yes-playlist)
        echo "download-youtube-subs.sh fetches subtitles for one video at a time and does not support --yes-playlist" >&2
        exit 1
        ;;
    esac
  done
fi

# Ask yt-dlp for the filename-safe title (e.g. ":" -> "：", "/" -> "⧸") so this
# folder matches the one download-video.sh creates with the same template.
# single_video_args keeps this to the linked video and refuses playlist links.
title_args=("${single_video_args[@]}" --skip-download --no-warnings -o "%(title)s" --print filename)
if [[ ${#args[@]} -gt 0 ]]; then
  title_args+=("${args[@]}")
fi
title_status=0
title="$("${yt_dlp}" "${title_args[@]}" -- "${url}" 2>/dev/null)" || title_status=$?
if stopped_at_list "${title_status}" ${args[@]+"${args[@]}"}; then
  explain_list_link "${url}"
  exit "${list_link_exit}"
fi
if [[ -z "${title}" ]]; then
  echo "failed to extract video title for ${url}" >&2
  exit 1
fi

video_subdir="${downloads_dir}/${title}"
mkdir -p "${video_subdir}"

output_template="${temp_dir}/%(title)s.%(ext)s"

# Request both human-made and automatic tracks; when a language has both,
# yt-dlp keeps the human-made one. YouTube names the Chinese translation of a
# human-made English track "zh-Hans-en" ("Chinese (Simplified) from English").
yt_dlp_args=(
  "${single_video_args[@]}"
  --skip-download
  --write-subs
  --write-auto-subs
  --sub-langs "en-orig,en,zh-Hans,zh-Hans-en"
  --sub-format "srt/best"
  -o "${output_template}"
)
if command -v ffmpeg >/dev/null 2>&1; then
  # YouTube often serves automatic captions only as .vtt; convert every track to .srt.
  yt_dlp_args+=(--convert-subs srt)
else
  echo "warning: ffmpeg not found; tracks YouTube only offers as .vtt cannot be converted to .srt" >&2
fi
if [[ ${#args[@]} -gt 0 ]]; then
  yt_dlp_args+=("${args[@]}")
fi
yt_dlp_args+=("${url}")

"${yt_dlp}" "${yt_dlp_args[@]}"

# Print the first argument that is an existing file (globs that match nothing vanish under nullglob).
first_existing() {
  local candidate
  for candidate in "$@"; do
    if [[ -f "${candidate}" ]]; then
      echo "${candidate}"
      return 0
    fi
  done
  return 0
}

# Pair tracks that share a timeline: zh-Hans-en is translated from the
# human-made "en" track, while plain zh-Hans follows the automatic en-orig captions.
zh_file="$(first_existing "${temp_dir}"/*.zh-Hans-en.srt)"
en_file="$(first_existing "${temp_dir}"/*.en.srt)"
if [[ -z "${zh_file}" || -z "${en_file}" ]]; then
  zh_file="$(first_existing "${temp_dir}"/*.zh-Hans.srt "${temp_dir}"/*.zh-CN.srt "${temp_dir}"/*.zh-Hans-en.srt)"
  en_file="$(first_existing "${temp_dir}"/*.en-orig.srt "${temp_dir}"/*.en.srt)"
fi

if [[ -z "${zh_file}" ]]; then
  echo "no Simplified Chinese subtitle track (zh-Hans or zh-Hans-en) found for ${url}; run '${yt_dlp} --list-subs ${url}' to see what is available" >&2
  exit 1
fi

if [[ -z "${en_file}" ]]; then
  echo "no English subtitle track (en-orig or en) found as .srt for ${url}; if YouTube only offers .vtt, install ffmpeg so it can be converted" >&2
  exit 1
fi

for subtitle_file in "${temp_dir}"/*.srt; do
  mv -f "${subtitle_file}" "${video_subdir}/"
done

python3 "${merge_script}" "${video_subdir}/$(basename "${zh_file}")" "${video_subdir}/$(basename "${en_file}")" "${video_subdir}/${title}.bilingual.zh-en.srt"
echo "${video_subdir}/${title}.bilingual.zh-en.srt"
