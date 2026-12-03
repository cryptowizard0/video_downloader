#!/usr/bin/env bash
# Tidy a video's subtitles into timestamped plain text, the input for writing an
# article (see ../references/article.md). The text is not kept in the video's
# folder: it goes to a new temporary folder unless -o names a file, and the
# caller deletes it once the article is written.
#
# usage: subtitle-text.sh [--lang auto|en|zh|all] [-o FILE] <video folder | .srt | .vtt | video file>
#        subtitle-text.sh [--lang ...] [-o FILE] [extra yt-dlp args...] <youtube-url>
#
# Subtitles are looked up in this order:
#   a folder:     the single-language .srt for --lang (the spoken language
#                 for auto, English for en, Chinese for zh), then <title>.bilingual.zh-en.srt, any other
#                 .srt, .vtt files, then the subtitle track embedded in a video
#                 file. The single-language files come first because they
#                 keep each language's own timing; a bilingual file follows the
#                 Chinese cues' timing.
#   a video file: its embedded subtitle track
#   a URL:        download-youtube-subs.sh fetches the subtitles first (extra
#                 arguments such as --cookies-from-browser chrome go to it)
# --lang auto keeps the English side of a bilingual file (the original; the
# Chinese side is YouTube's machine translation), except for an embedded track
# named (handler_name) "... (Chinese original)", where it keeps the Chinese side. The header records the video's
# folder, where the article goes. Prints the text file's path as its last line.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${script_dir}/common.sh"
converter="${script_dir}/subtitle_text.py"
download_subs="${script_dir}/download-youtube-subs.sh"

usage="usage: subtitle-text.sh [--lang auto|en|zh|all] [-o FILE] [extra yt-dlp args...] <video folder | subtitle file | video file | youtube-url>"
if [[ $# -lt 1 ]]; then
  echo "${usage}" >&2
  exit 1
fi

lang="auto"
output=""
target="${!#}"
extra_args=()
rest=("${@:1:$#-1}")
i=0
while [[ ${i} -lt ${#rest[@]} ]]; do
  case "${rest[${i}]}" in
    --lang)
      i=$((i + 1))
      lang="${rest[${i}]:-}"
      ;;
    --lang=*)
      lang="${rest[${i}]#--lang=}"
      ;;
    -o)
      i=$((i + 1))
      output="${rest[${i}]:-}"
      ;;
    *)
      extra_args+=("${rest[${i}]}")
      ;;
  esac
  i=$((i + 1))
done
case "${lang}" in
  auto | en | zh | all) ;;
  *)
    echo "--lang must be auto, en, zh, or all" >&2
    exit 1
    ;;
esac

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found. Install Python 3 to tidy the subtitles." >&2
  exit 1
fi

if [[ "${target}" =~ ^https?:// ]]; then
  target="$("${download_subs}" ${extra_args[@]+"${extra_args[@]}"} "${target}" | tail -n 1)"
  if [[ -z "${target}" || ! -f "${target}" ]]; then
    echo "subtitles were not downloaded" >&2
    exit 1
  fi
elif [[ ${#extra_args[@]} -gt 0 ]]; then
  echo "extra arguments are only used with a URL: ${extra_args[*]}" >&2
  echo "${usage}" >&2
  exit 1
fi

if [[ ! -e "${target}" ]]; then
  echo "not found: ${target}" >&2
  exit 1
fi

temp_dir="$(mktemp -d "${TMPDIR:-/tmp}/video-downloader-subtitle-work.XXXXXX")"
trap 'rm -rf "${temp_dir}"' EXIT
shopt -s nullglob

video_extensions=(mp4 m4v mov mkv webm)

# Print the first argument that is an existing file.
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

# Write video $1's first subtitle track to $2 as .srt; fail when it has none.
extract_embedded() {
  if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "ffmpeg not found; it is needed to read the subtitles embedded in $1" >&2
    return 1
  fi
  ffmpeg -v error -y -i "$1" -map 0:s:0 -f srt "$2" 2>/dev/null && [[ -s "$2" ]]
}

# Convert subtitle file $1 to .srt at $2.
convert_to_srt() {
  if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "ffmpeg not found; it is needed to convert $1 to .srt" >&2
    return 1
  fi
  ffmpeg -v error -y -i "$1" -f srt "$2"
}

if [[ -d "${target}" ]]; then
  folder="$(cd "${target}" && pwd)"
  title="$(basename "${folder}")"
  case "${lang}" in
    # auto wants the spoken language: en-orig marks an English video, and
    # zh-Hans-zh* (a human-made Chinese track) a Chinese one.
    auto) preferred=("${folder}"/*.en-orig.srt "${folder}"/*.zh-Hans-zh*.srt "${folder}"/*.en.srt "${folder}"/*.en-*.srt) ;;
    en) preferred=("${folder}"/*.en-orig.srt "${folder}"/*.en.srt "${folder}"/*.en-*.srt) ;;
    zh) preferred=("${folder}"/*.zh-Hans-en.srt "${folder}"/*.zh-Hans.srt "${folder}"/*.zh-Hans-zh*.srt "${folder}"/*.zh*.srt) ;;
    all) preferred=() ;;
  esac
  source_file="$(first_existing \
    ${preferred[@]+"${preferred[@]}"} \
    "${folder}/${title}.bilingual.zh-en.srt" \
    "${folder}"/*.bilingual.*.srt \
    "${folder}"/*.srt \
    "${folder}"/*.vtt)"
  if [[ -z "${source_file}" ]]; then
    # No subtitle files: try the track embedded in a video, [subbed] first.
    videos=()
    for ext in "${video_extensions[@]}"; do
      videos+=("${folder}"/*"[subbed].${ext}")
    done
    for ext in "${video_extensions[@]}"; do
      videos+=("${folder}"/*."${ext}")
    done
    for video in ${videos[@]+"${videos[@]}"}; do
      if extract_embedded "${video}" "${temp_dir}/embedded.srt"; then
        source_file="${video}"
        break
      fi
    done
    if [[ -z "${source_file}" ]]; then
      echo "no subtitles found in ${folder}: no .srt/.vtt file and no video with a subtitle track" >&2
      exit 1
    fi
  fi
else
  source_file="$(cd "$(dirname "${target}")" && pwd)/$(basename "${target}")"
  folder="$(dirname "${source_file}")"
  title="$(basename "${folder}")"
fi

case "${source_file}" in
  *.srt)
    srt="${source_file}"
    ;;
  *.vtt | *.ass | *.ssa)
    srt="${temp_dir}/converted.srt"
    convert_to_srt "${source_file}" "${srt}"
    ;;
  *)
    srt="${temp_dir}/embedded.srt"
    if [[ ! -s "${srt}" ]] && ! extract_embedded "${source_file}" "${srt}"; then
      echo "no subtitle track in ${source_file}" >&2
      exit 1
    fi
    ;;
esac

# A Chinese video's [subbed].mp4 names its track (handler_name) "... (Chinese
# original)": there the English side is YouTube's translation, so auto keeps
# the Chinese side.
if [[ "${lang}" == "auto" && "${srt}" == "${temp_dir}/embedded.srt" ]] && command -v ffprobe >/dev/null 2>&1; then
  track_name="$(ffprobe -v error -select_streams s:0 -show_entries stream_tags=handler_name -of default=nw=1:nk=1 "${source_file}" 2>/dev/null || true)"
  if [[ "${track_name}" == *"(Chinese original)"* ]]; then
    lang="zh"
  fi
fi

if [[ -z "${output}" ]]; then
  output="$(mktemp -d "${TMPDIR:-/tmp}/video-downloader-text.XXXXXX")/${title}.txt"
fi
python3 "${converter}" --lang "${lang}" --title "${title}" --folder "${folder}" --source-name "$(basename "${source_file}")" "${srt}" "${output}"
echo "${output}"
