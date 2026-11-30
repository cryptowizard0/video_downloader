#!/usr/bin/env bash
# Shared helpers for the video-downloader skill scripts.
# Source this file from a sibling script; it is not meant to be run directly.
#
# Environment overrides:
#   VIDEO_DOWNLOADER_OUTPUT  Where downloads go (default: ~/Downloads/video-downloader)
#   YT_DLP                   yt-dlp executable to use instead of auto-detection

if [[ -z "${BASH_VERSION:-}" || -z "${BASH_SOURCE[0]:-}" ]]; then
  echo "common.sh must be sourced from a bash script" >&2
  return 1 2>/dev/null || exit 1
fi

# Physical path of the skill folder. Resolving symlinks means every agent link
# (.claude/skills, .agents/skills, ~/.claude/skills, ...) shares one bin/ folder.
skill_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
yt_dlp_release_url="https://github.com/yt-dlp/yt-dlp/releases/latest/download"

# The release package bundles ffmpeg, ffprobe, deno, and python3 in runtime/bin
# (not in git). Prefer them so the package never needs Homebrew.
if [[ -d "${skill_root}/runtime/bin" && ":${PATH}:" != *":${skill_root}/runtime/bin:"* ]]; then
  export PATH="${skill_root}/runtime/bin:${PATH}"
fi

# Print the absolute downloads directory, creating it if needed. The default is
# the same folder the Chrome extension uses, wherever the scripts run from, so
# agents working in other projects never drop videos into those repos.
resolve_downloads_dir() {
  local dir="${VIDEO_DOWNLOADER_OUTPUT:-${HOME}/Downloads/video-downloader}"
  mkdir -p "${dir}"
  (cd "${dir}" && pwd)
}

# yt-dlp options that limit a run to the one video a link points to.
# --no-playlist: a video opened inside a playlist or Mix (watch?v=X&list=Y) gets
#   just video X, not the whole list.
# The rest: a link to a playlist, a channel, or another list of videos stops at
#   the list's first entry, before anything downloads, and yt-dlp exits with 101.
#   --flat-playlist leaves each entry as a link to its video page (_type "url"),
#   the filter rejects that, and --lazy-playlist stops before fetching the rest.
single_video_args=(--no-playlist --flat-playlist --lazy-playlist --break-match-filters "_type!=?url")

# Exit code of the scripts when they refuse a list link, so callers such as the
# native host can tell it apart from a failed download.
list_link_exit=3

# True when yt-dlp exit status $1 means single_video_args stopped at a list.
# yt-dlp also exits with 101 for --max-downloads and the --break-* options, so it
# doesn't count when the caller's own yt-dlp arguments ($2...) include those.
stopped_at_list() {
  [[ "$1" -eq 101 ]] || return 1
  shift
  local arg
  for arg in "$@"; do
    case "${arg}" in
      --max-downloads* | --break-*) return 1 ;;
    esac
  done
  return 0
}

explain_list_link() {
  echo "$1 is a playlist, a channel, or another list of videos, so nothing was downloaded. Pass the link of a single video; to download every video in the list, run download-video.sh --yes-playlist." >&2
}

# Print the yt-dlp release asset that runs on this OS/CPU.
# macOS gets the unpacked build (yt-dlp_macos.zip), not the single-file yt-dlp_macos:
# the single-file build unpacks its own Python into a temp folder on every run, and
# macOS refuses to load those files when the caller is quarantined. Everything Chrome
# starts is quarantined, including the browser extension's native host.
yt_dlp_asset_name() {
  case "$(uname -s)/$(uname -m)" in
    Darwin/*) echo "yt-dlp_macos.zip" ;;
    Linux/x86_64) echo "yt-dlp_linux" ;;
    Linux/aarch64 | Linux/arm64) echo "yt-dlp_linux_aarch64" ;;
    *) echo "yt-dlp" ;; # Platform-independent zipapp; needs python3.
  esac
}

sha256_of() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    sha256sum "$1" | awk '{print $1}'
  fi
}

# Download the latest official yt-dlp release, verify its SHA-256 checksum, and
# install it so that $1 (bin/yt-dlp) runs it. A zip release is unpacked next to
# $1 and $1 becomes a link to the executable inside.
install_yt_dlp() {
  local target="$1" asset bin_dir tmp expected actual
  asset="$(yt_dlp_asset_name)"
  bin_dir="$(dirname "${target}")"

  if ! command -v curl >/dev/null 2>&1; then
    echo "curl is unavailable, so yt-dlp can't be downloaded. Install yt-dlp (e.g. 'brew install yt-dlp') or set YT_DLP." >&2
    return 1
  fi

  echo "downloading ${asset} from the official yt-dlp GitHub release..." >&2
  mkdir -p "${bin_dir}"
  tmp="$(mktemp "${bin_dir}/.download.XXXXXX")"

  if ! curl -fL --progress-bar -o "${tmp}" "${yt_dlp_release_url}/${asset}"; then
    rm -f "${tmp}"
    echo "failed to download yt-dlp from ${yt_dlp_release_url}/${asset}" >&2
    return 1
  fi

  expected="$(curl -fsSL "${yt_dlp_release_url}/SHA2-256SUMS" | awk -v f="${asset}" '$2 == f {print $1}' || true)"
  actual="$(sha256_of "${tmp}")"
  if [[ -z "${expected}" || "${expected}" != "${actual}" ]]; then
    rm -f "${tmp}"
    echo "yt-dlp checksum verification failed; not installing it" >&2
    return 1
  fi

  if [[ "${asset}" == *.zip ]]; then
    if ! install_yt_dlp_zip "${tmp}" "${target}" "${asset%.zip}"; then
      rm -f "${tmp}"
      return 1
    fi
    rm -f "${tmp}"
  else
    chmod 755 "${tmp}"
    mv -f "${tmp}" "${target}"
  fi
  echo "installed yt-dlp $("${target}" --version 2>/dev/null) to ${target}" >&2
}

# Unpack zip $1 into bin/$3/ and point link $2 at bin/$3/$3.
install_yt_dlp_zip() {
  local zip="$1" target="$2" name="$3" bin_dir staging
  bin_dir="$(dirname "${target}")"
  staging="$(mktemp -d "${bin_dir}/.unpack.XXXXXX")"

  if ! ditto -x -k "${zip}" "${staging}" || [[ ! -x "${staging}/${name}" ]]; then
    rm -rf "${staging}"
    echo "failed to unpack ${name}.zip" >&2
    return 1
  fi
  # When this runs under Chrome, every file it writes is quarantined and macOS
  # would refuse to load the unpacked libraries. The checksum above already
  # verified the download, so clear the flag.
  xattr -dr com.apple.quarantine "${staging}" 2>/dev/null || true
  chmod 755 "${staging}" # mktemp -d makes it private

  rm -rf "${bin_dir:?}/${name}"
  mv "${staging}" "${bin_dir}/${name}"
  ln -sfn "${name}/${name}" "${target}"
}

# True when bin/yt-dlp is missing, or (on macOS) is the old single-file build.
yt_dlp_needs_install() {
  local bundled="$1"
  [[ ! -x "${bundled}" ]] && return 0
  [[ "$(yt_dlp_asset_name)" == *.zip && ! -L "${bundled}" ]] && return 0
  return 1
}

# Print the yt-dlp executable to use: $YT_DLP, then yt-dlp on PATH,
# then this skill's bin/yt-dlp (downloaded on first use).
resolve_yt_dlp() {
  local found
  if [[ -n "${YT_DLP:-}" ]]; then
    if ! found="$(command -v "${YT_DLP}")"; then
      echo "YT_DLP is set but not executable: ${YT_DLP}" >&2
      return 1
    fi
    echo "${found}"
    return 0
  fi

  if found="$(command -v yt-dlp)"; then
    echo "${found}"
    return 0
  fi

  local bundled="${skill_root}/bin/yt-dlp"
  if yt_dlp_needs_install "${bundled}"; then
    install_yt_dlp "${bundled}" || return 1
  fi
  echo "${bundled}"
}
