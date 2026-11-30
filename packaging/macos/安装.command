#!/bin/bash
# Double-click installer in the macOS release package (see packaging/build-macos.sh).
# Copies the package to ~/Applications/Video Downloader, clears the "downloaded from
# the internet" flag, and registers the native host with Chrome. Needs no Homebrew,
# git, or system Python: everything comes from the package.
# Test overrides: VD_INSTALL_DIR (where to install), VD_SKIP_OPEN (don't open Chrome/Finder).

# Everything runs inside main so bash has read the whole file before anything changes.
main() {
  set -euo pipefail
  trap 'echo; echo "安装失败。请把这个窗口的内容截图发给作者。"' ERR

  local src dest
  src="$(cd "$(dirname "$0")" && pwd -P)"
  dest="${VD_INSTALL_DIR:-${HOME}/Applications/Video Downloader}"

  echo "正在安装 Video Downloader……"
  if [[ "${src}" != "${dest}" ]]; then
    mkdir -p "$(dirname "${dest}")"
    rm -rf "${dest}.new"
    ditto "${src}" "${dest}.new"
    if [[ -e "${dest}" && ! -x "${dest}/install.sh" ]]; then
      echo "${dest} 已存在，但不是 Video Downloader，请先移走它再安装。" >&2
      rm -rf "${dest}.new"
      return 1
    fi
    rm -rf "${dest}"
    mv "${dest}.new" "${dest}"
  fi

  # Unzipped downloads are flagged com.apple.quarantine, and macOS refuses to run
  # the bundled tools from Chrome while the flag is there.
  xattr -dr com.apple.quarantine "${dest}" 2>/dev/null || true

  # Register with Chrome using the bundled python3; a fresh Mac may not have one.
  PATH="${dest}/skills/video-downloader/runtime/bin:${PATH}" "${dest}/install.sh" --browser --no-deps >/dev/null

  cat <<EOF

安装完成，程序在：${dest}

最后一步，在 Chrome 里加载插件：
  1. 在 Chrome 的扩展程序页面（chrome://extensions），打开右上角的“开发者模式”
  2. 把访达里选中的 browser-extension 文件夹拖进这个页面
  3. 点地址栏右边的拼图图标，把 Video Downloader 固定到工具栏

视频会下载到：~/Downloads/video-downloader
第一次下载 YouTube 时如果弹出钥匙串窗口，点“始终允许”。
EOF

  if [[ -z "${VD_SKIP_OPEN:-}" ]]; then
    open -R "${dest}/browser-extension"
    open -a "Google Chrome" "chrome://extensions" 2>/dev/null ||
      echo "（没能自动打开 Chrome，请自己在地址栏输入 chrome://extensions）"
  fi
}

main "$@"
