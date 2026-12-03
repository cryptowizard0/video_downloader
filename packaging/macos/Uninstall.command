#!/bin/bash
# Double-click uninstaller in the macOS release package. Removes the installed
# program, its Chrome registration, its IINA plugin link, and its job records.
# Downloaded videos stay.
# Test override: VD_INSTALL_DIR.

# Everything runs inside main: this file deletes itself, so bash must have read it all first.
main() {
  set -euo pipefail
  local dest state
  dest="${VD_INSTALL_DIR:-${HOME}/Applications/Video Downloader}"
  state="${HOME}/Library/Application Support/video-downloader"

  if [[ ! -x "${dest}/install.sh" ]]; then
    echo "没有找到已安装的 Video Downloader（${dest}）。"
    return 0
  fi

  echo "正在卸载 Video Downloader……"
  "${dest}/install.sh" --browser --uninstall >/dev/null
  # The IINA subtitle window, if it was installed from this copy.
  local iina_note=""
  if "${dest}/install.sh" --iina --uninstall | grep '^removed' >/dev/null; then
    iina_note="IINA 字幕窗口也已移除，重新打开 IINA 后生效。"
  fi
  rm -rf "${dest}" "${state}"

  cat <<EOF
已卸载。下载的视频还在 ~/Downloads/video-downloader，没有删除。${iina_note:+
${iina_note}}
最后请在 Chrome 的扩展程序页面（chrome://extensions）里移除 Video Downloader。
EOF
}

main "$@"
