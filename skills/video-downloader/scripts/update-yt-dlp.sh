#!/usr/bin/env bash
# Update this skill's bundled yt-dlp (bin/yt-dlp) to the latest official release.
# Run it when YouTube downloads start failing or yt-dlp warns that it is outdated.
# usage: update-yt-dlp.sh
#
# Use this instead of `bin/yt-dlp -U`: on macOS bin/yt-dlp is the unpacked build,
# which yt-dlp can't update by itself.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

bundled="${skill_root}/bin/yt-dlp"

# Tell the user when the scripts actually run another copy.
if [[ -n "${YT_DLP:-}" ]]; then
  echo "note: YT_DLP=${YT_DLP} takes precedence over ${bundled}; update that copy yourself" >&2
elif other="$(command -v yt-dlp)"; then
  echo "note: ${other} (on PATH) takes precedence over ${bundled}; update it yourself (Homebrew: brew upgrade yt-dlp)" >&2
fi

# The latest release URL redirects to .../releases/tag/<version>.
latest_url="$(curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/yt-dlp/yt-dlp/releases/latest")"
latest="${latest_url##*/}"

if ! yt_dlp_needs_install "${bundled}"; then
  current="$("${bundled}" --version 2>/dev/null || true)"
  if [[ -n "${latest}" && "${current}" == "${latest}" ]]; then
    echo "yt-dlp ${current} is already the latest (${bundled})"
    exit 0
  fi
  echo "updating yt-dlp ${current:-unknown} -> ${latest:-latest}" >&2
fi

install_yt_dlp "${bundled}"
