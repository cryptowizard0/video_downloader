#!/usr/bin/env bash
# Install video-downloader's tools, then the skill for every project or the Chrome extension's host.
# usage: ./install.sh [--uninstall] [--target DIR]...   # link the skill into user-level agent skill folders
#        ./install.sh --browser [--uninstall]           # register the Chrome extension's native host
#        ./install.sh --iina [--uninstall]              # link the lyrics-style subtitle plugin into IINA
#        ./install.sh --deps                            # only install the tools
# Installs first check for ffmpeg and deno, install missing ones with Homebrew, and
# fetch yt-dlp into the skill's bin/. Add --no-deps to skip that step.
# Default skill targets, used only when the agent's folder exists: ~/.agents/skills ~/.claude/skills ~/.codex/skills
# Re-run after moving this repo; the links and the native host point at its absolute path.
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
skill_name="video-downloader"
skill_src="${repo_dir}/skills/${skill_name}"

host_name="com.video_downloader.host"
host_launcher="${repo_dir}/native-host/host.sh"
extension_dir="${repo_dir}/browser-extension"

uninstall=0
browser=0
iina=0
deps_only=0
no_deps=0
targets=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --uninstall)
      uninstall=1
      ;;
    --browser)
      browser=1
      ;;
    --iina)
      iina=1
      ;;
    --deps)
      deps_only=1
      ;;
    --no-deps)
      no_deps=1
      ;;
    --target)
      if [[ $# -lt 2 ]]; then
        echo "--target needs a directory" >&2
        exit 1
      fi
      targets+=("$2")
      shift
      ;;
    -h|--help)
      sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "unknown option: $1 (see --help)" >&2
      exit 1
      ;;
  esac
  shift
done

# The folders Chrome's native host adds to PATH (native-host/host.sh), so a tool
# found here is one the extension can run too.
tool_dirs=(/opt/homebrew/bin /usr/local/bin "${HOME}/.deno/bin")

has_tool() {
  local dir
  command -v "$1" >/dev/null 2>&1 && return 0
  for dir in "${tool_dirs[@]}"; do
    [[ -x "${dir}/$1" ]] && return 0
  done
  return 1
}

find_brew() {
  local dir
  if command -v brew >/dev/null 2>&1; then
    command -v brew
    return 0
  fi
  for dir in /opt/homebrew/bin /usr/local/bin; do
    if [[ -x "${dir}/brew" ]]; then
      echo "${dir}/brew"
      return 0
    fi
  done
  return 1
}

# ffmpeg merges audio and video and embeds subtitles; deno lets yt-dlp pass
# YouTube's JS checks; python3 builds the bilingual subtitles.
install_deps() {
  local missing=() brew
  has_tool ffmpeg && has_tool ffprobe || missing+=(ffmpeg)
  has_tool deno || missing+=(deno)

  if [[ ${#missing[@]} -eq 0 ]]; then
    echo "ffmpeg and deno are installed"
  elif brew="$(find_brew)"; then
    echo "installing with Homebrew: ${missing[*]}"
    if ! "${brew}" install "${missing[@]}"; then
      echo "warning: brew install ${missing[*]} failed; downloads may not work until they are installed" >&2
    fi
  else
    echo "warning: ${missing[*]} not found, and Homebrew isn't installed to fetch them." >&2
    echo "  macOS: install Homebrew (https://brew.sh), then run: brew install ${missing[*]}" >&2
    echo "  Linux: install ${missing[*]} with your package manager (deno: https://deno.com)" >&2
  fi

  if ! python3 --version >/dev/null 2>&1; then
    echo "warning: python3 not found; bilingual subtitles need it (macOS: xcode-select --install)" >&2
  fi

  if (source "${skill_src}/scripts/common.sh" && resolve_yt_dlp >/dev/null); then
    echo "yt-dlp is ready"
  else
    echo "warning: couldn't install yt-dlp now; the first download will try again" >&2
  fi
}

chrome_hosts_dir() {
  case "$(uname -s)" in
    Darwin) echo "${HOME}/Library/Application Support/Google/Chrome/NativeMessagingHosts" ;;
    Linux) echo "${HOME}/.config/google-chrome/NativeMessagingHosts" ;;
    *)
      echo "--browser supports macOS and Linux only" >&2
      return 1
      ;;
  esac
}

# The extension ID is derived from the public key in manifest.json, so it never changes.
extension_id() {
  python3 - "${extension_dir}/manifest.json" <<'PY'
import base64, hashlib, json, sys
key = json.load(open(sys.argv[1], encoding="utf-8"))["key"]
digest = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
print("".join(chr(ord("a") + int(c, 16)) for c in digest))
PY
}

install_browser_host() {
  local hosts_dir manifest id
  hosts_dir="$(chrome_hosts_dir)"
  manifest="${hosts_dir}/${host_name}.json"

  if [[ "${uninstall}" -eq 1 ]]; then
    rm -f "${manifest}"
    echo "removed ${manifest}"
    echo "Also remove the extension in chrome://extensions if you no longer need it."
    return
  fi

  if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 is required for the browser extension (brew install python)" >&2
    exit 1
  fi

  id="$(extension_id)"
  chmod +x "${host_launcher}" "${repo_dir}/native-host/host.py"
  mkdir -p "${hosts_dir}"
  # Only this extension (allowed_origins) may start the host.
  python3 - "${manifest}" "${host_name}" "${host_launcher}" "${id}" <<'PY'
import json, sys
path, name, launcher, extension_id = sys.argv[1:]
manifest = {
    "name": name,
    "description": "Video Downloader native host (runs the yt-dlp skill scripts)",
    "path": launcher,
    "type": "stdio",
    "allowed_origins": [f"chrome-extension://{extension_id}/"],
}
with open(path, "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
PY
  echo "registered native host: ${manifest}"
  echo "extension id: ${id}"
  cat <<EOF

Next, in Chrome:
  1. Open chrome://extensions
  2. Turn on "Developer mode" (top right)
  3. Click "Load unpacked" and choose: ${extension_dir}
EOF
}

# IINA loads a plugin folder named *.iinaplugin-dev as a development plugin, so a
# link to iina-plugin/ picks up edits after IINA restarts.
iina_plugin_src="${repo_dir}/iina-plugin"
iina_plugin_id="com.video-downloader.subtitle-lyrics"
iina_plugin_link="${HOME}/Library/Application Support/com.colliderli.iina/plugins/${iina_plugin_id}.iinaplugin-dev"

install_iina_plugin() {
  if [[ "$(uname -s)" != Darwin ]]; then
    echo "--iina is for macOS only (IINA is a macOS player)" >&2
    exit 1
  fi
  # Only a link to this copy's plugin: uninstalling the release package must not
  # remove a link to a source checkout, or the other way round.
  if [[ "${uninstall}" -eq 1 ]]; then
    if [[ -L "${iina_plugin_link}" && "$(readlink "${iina_plugin_link}")" == "${iina_plugin_src}" ]]; then
      rm "${iina_plugin_link}"
      defaults delete com.colliderli.iina "PluginEnabled.${iina_plugin_id}" 2>/dev/null || true
      echo "removed ${iina_plugin_link}"
      echo "Restart IINA to unload the plugin."
    else
      echo "skipped ${iina_plugin_link} (not a link to this copy)"
    fi
    return
  fi
  if [[ -e "${iina_plugin_link}" && ! -L "${iina_plugin_link}" ]]; then
    echo "skipped ${iina_plugin_link}: a real folder is already there; move it away and re-run" >&2
    exit 1
  fi
  mkdir -p "$(dirname "${iina_plugin_link}")"
  ln -sfn "${iina_plugin_src}" "${iina_plugin_link}"
  echo "linked ${iina_plugin_link} -> ${iina_plugin_src}"
  # IINA loads a new plugin switched off; this is the switch in its Plugins settings.
  defaults write com.colliderli.iina "PluginEnabled.${iina_plugin_id}" -bool true
  echo "enabled the plugin in IINA's settings"
  cat <<EOF

Next, in IINA:
  1. Quit and reopen IINA (it loads plugins at startup)
  2. Open a video with subtitles; the "字幕" window opens beside the player
Embedded subtitle tracks are read with ffmpeg (brew install ffmpeg).
EOF
}

# The plugin needs no yt-dlp or deno, so it skips the tools step.
if [[ "${iina}" -eq 1 ]]; then
  install_iina_plugin
  exit 0
fi

# Tools first, so the first download (from an agent or from Chrome) doesn't stall on them.
if [[ "${uninstall}" -eq 0 && "${no_deps}" -eq 0 ]]; then
  install_deps
fi
if [[ "${deps_only}" -eq 1 ]]; then
  exit 0
fi

if [[ "${browser}" -eq 1 ]]; then
  install_browser_host
  exit 0
fi

if [[ ${#targets[@]} -eq 0 ]]; then
  for agent_dir in "${HOME}/.agents" "${HOME}/.claude" "${HOME}/.codex"; do
    if [[ -d "${agent_dir}" ]]; then
      targets+=("${agent_dir}/skills")
    fi
  done
fi

if [[ ${#targets[@]} -eq 0 ]]; then
  echo "no agent folders found (~/.agents, ~/.claude, ~/.codex); pass --target DIR" >&2
  exit 1
fi

for dir in "${targets[@]}"; do
  link="${dir}/${skill_name}"

  if [[ "${uninstall}" -eq 1 ]]; then
    if [[ -L "${link}" && "$(readlink "${link}")" == "${skill_src}" ]]; then
      rm "${link}"
      echo "removed ${link}"
    else
      echo "skipped ${link} (not a link to this repo)"
    fi
    continue
  fi

  if [[ -e "${link}" && ! -L "${link}" ]]; then
    echo "skipped ${link}: a real folder is already there; move it away and re-run" >&2
    continue
  fi

  mkdir -p "${dir}"
  ln -sfn "${skill_src}" "${link}"
  echo "linked ${link} -> ${skill_src}"
done
