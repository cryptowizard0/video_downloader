#!/usr/bin/env bash
# Model path: write <video folder>/<title>.article.md with the user's own model
# (an OpenAI-compatible API set in the browser extension's settings page, in
# llm.json, or in VIDEO_DOWNLOADER_LLM_* environment variables).
#
# usage: summarize.sh [--lang zh|en] [--subtitle-lang auto|en|zh|all] [--source-url URL] [--json]
#                     [extra yt-dlp args...] <video folder | subtitle file | video file | youtube-url>
#   --lang           the article's language (default zh: Simplified Chinese)
#   --subtitle-lang  which subtitles to read, passed to subtitle-text.sh as --lang
#   --source-url     the video's link, shown in the article (a URL target sets it)
#   --json           print a JSON line (article path, token usage, warnings) last
# The tidied subtitles live in a temporary folder and are deleted at the end,
# so the video's folder only gains the article. Progress lines start with
# "进度：" and warnings with "警告：" on stderr. Prints the article path last.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${script_dir}/common.sh"

usage="usage: summarize.sh [--lang zh|en] [--subtitle-lang auto|en|zh|all] [--source-url URL] [--json] [extra yt-dlp args...] <video folder | subtitle file | video file | youtube-url>"
if [[ $# -lt 1 ]]; then
  echo "${usage}" >&2
  exit 1
fi

lang="zh"
subtitle_lang="auto"
source_url=""
json=()
target="${!#}"
passthrough=()
rest=("${@:1:$#-1}")
i=0
while [[ ${i} -lt ${#rest[@]} ]]; do
  case "${rest[${i}]}" in
    --lang)
      i=$((i + 1))
      lang="${rest[${i}]:-}"
      ;;
    --subtitle-lang)
      i=$((i + 1))
      subtitle_lang="${rest[${i}]:-}"
      ;;
    --source-url)
      i=$((i + 1))
      source_url="${rest[${i}]:-}"
      ;;
    --json)
      json=(--json)
      ;;
    *)
      passthrough+=("${rest[${i}]}")
      ;;
  esac
  i=$((i + 1))
done
case "${lang}" in
  zh | en) ;;
  *)
    echo "--lang must be zh or en" >&2
    exit 1
    ;;
esac

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found. Install Python 3 to write the article." >&2
  exit 1
fi

if [[ -z "${source_url}" && "${target}" =~ ^https?:// ]]; then
  source_url="${target}"
fi

work_dir="$(mktemp -d "${TMPDIR:-/tmp}/video-downloader-summarize.XXXXXX")"
trap 'rm -rf "${work_dir}"' EXIT

echo "进度：整理字幕" >&2
"${script_dir}/subtitle-text.sh" --lang "${subtitle_lang}" -o "${work_dir}/subtitles.txt" \
  ${passthrough[@]+"${passthrough[@]}"} "${target}" >/dev/null

article_args=(write --lang "${lang}" ${json[@]+"${json[@]}"})
if [[ -n "${source_url}" ]]; then
  article_args+=(--source-url "${source_url}")
fi
python3 "${script_dir}/llm_article.py" "${article_args[@]}" "${work_dir}/subtitles.txt"
