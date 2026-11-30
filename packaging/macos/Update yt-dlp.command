#!/bin/bash
# Double-click in the installed package to update its yt-dlp to the latest release.
# YouTube changes often; when downloads start failing, this is the first fix.
main() {
  set -euo pipefail
  trap 'echo; echo "更新失败。请把这个窗口的内容截图发给作者。"' ERR
  local dir
  dir="$(cd "$(dirname "$0")" && pwd -P)"
  echo "正在更新 yt-dlp……"
  "${dir}/skills/video-downloader/scripts/update-yt-dlp.sh"
  echo
  echo "完成，可以关掉这个窗口了。"
}

main "$@"
