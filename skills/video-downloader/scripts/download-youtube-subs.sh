#!/usr/bin/env bash
# Download YouTube English + Simplified Chinese subtitles and build a bilingual
# .srt in <downloads>/<title>/. Works for English videos (en + zh-Hans) and
# Chinese videos (zh in Simplified + its English translation en-zh).
# usage: download-youtube-subs.sh [extra yt-dlp args...] <youtube-url>
# Prints "original language: en|zh" (the spoken language the pair follows),
# then the bilingual subtitle path as the last line of output.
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
# A Chinese-language video's human-made track is "zh" (or zh-TW, zh-Hant...),
# and its translations are named after it: "zh-Hans-zh" is that track in
# Simplified Chinese, "en-zh" its English translation. --sub-langs takes regexes.
yt_dlp_args=(
  "${single_video_args[@]}"
  --skip-download
  --write-subs
  --write-auto-subs
  --sub-langs "en-orig,en,zh-Hans,zh-Hans-en,zh-Hans-zh.*,en-zh.*"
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

# Pair tracks that share a timeline. For an English video: zh-Hans-en is
# translated from the human-made "en" track, while plain zh-Hans follows the
# automatic en-orig captions.
pair_english_original() {
  zh_file="$(first_existing "${temp_dir}"/*.zh-Hans-en.srt)"
  en_file="$(first_existing "${temp_dir}"/*.en.srt)"
  if [[ -z "${zh_file}" || -z "${en_file}" ]]; then
    zh_file="$(first_existing "${temp_dir}"/*.zh-Hans.srt "${temp_dir}"/*.zh-CN.srt "${temp_dir}"/*.zh-Hans-en.srt)"
    en_file="$(first_existing "${temp_dir}"/*.en-orig.srt "${temp_dir}"/*.en.srt)"
  fi
}

# For a Chinese video: the human-made Chinese track <code> (zh, zh-TW, ...) in
# Simplified Chinese (zh-Hans-<code>, or the track itself when it already is
# zh-Hans/zh-CN), paired with its English translation en-<code>.
pair_chinese_original() {
  local en_candidate code
  zh_file=""
  en_file=""
  for en_candidate in "${temp_dir}"/*.en-zh*.srt; do
    code="${en_candidate%.srt}"
    code="${code##*.en-}"
    zh_file="$(first_existing "${temp_dir}/"*".zh-Hans-${code}.srt")"
    if [[ -z "${zh_file}" && ( "${code}" == "zh-Hans" || "${code}" == "zh-CN" ) ]]; then
      zh_file="$(first_existing "${temp_dir}/"*".${code}.srt")"
    fi
    if [[ -n "${zh_file}" ]]; then
      en_file="${en_candidate}"
      return 0
    fi
  done
}

# en-orig (YouTube's speech recognition in English) means the video is spoken
# in English. Without it, a human-made Chinese track is the original, so prefer
# it over a Chinese machine translation of an English track.
en_orig="$(first_existing "${temp_dir}"/*.en-orig.srt)"
if [[ -n "${en_orig}" ]]; then
  pair_english_original
else
  pair_chinese_original
  if [[ -z "${zh_file}" || -z "${en_file}" ]]; then
    pair_english_original
  fi
fi

if [[ -z "${zh_file}" ]]; then
  echo "no Simplified Chinese subtitle track (zh-Hans, zh-Hans-en, or zh-Hans-zh for a Chinese video) found for ${url}; run '${yt_dlp} --list-subs ${url}' to see what is available" >&2
  exit 1
fi

if [[ -z "${en_file}" ]]; then
  echo "no English subtitle track (en-orig, en, or en-zh for a Chinese video) found as .srt for ${url}; if YouTube only offers .vtt, install ffmpeg so it can be converted" >&2
  exit 1
fi

for subtitle_file in "${temp_dir}"/*.srt; do
  mv -f "${subtitle_file}" "${video_subdir}/"
done

# en-zh* is translated from a human-made Chinese track: the video is Chinese.
original_lang="en"
if [[ "$(basename "${en_file}")" == *.en-zh*.srt ]]; then
  original_lang="zh"
fi

python3 "${merge_script}" "${video_subdir}/$(basename "${zh_file}")" "${video_subdir}/$(basename "${en_file}")" "${video_subdir}/${title}.bilingual.zh-en.srt"
echo "original language: ${original_lang}"
echo "${video_subdir}/${title}.bilingual.zh-en.srt"
