#!/usr/bin/env bash
# Build the double-click release package for macOS:
#   dist/video-downloader-<version>-macos-<arch>.zip
#
# The zip holds the project files plus every tool a download needs, so users need
# no git, Homebrew, or Python:
#   skills/video-downloader/bin/      yt-dlp (latest release, unpacked build)
#   skills/video-downloader/runtime/  ffmpeg + ffprobe (built from source), deno, python3
# Users unzip it and double-click Install.command (packaging/macos/).
#
# usage: packaging/build-macos.sh <arm64|x86_64> [version]
set -euo pipefail

DENO_VERSION="v2.9.8"
DENO_SHA256_aarch64="9f0bf660393da2eaff044cdc7444cb08c73f235849b61d224d825a194ce7c98e"
DENO_SHA256_x86_64="4b2f5edd2639b7470f034238b321d7002d8dfb4726d8558f52c17afac370eb2c"

PYTHON_RELEASE="20261124" # astral-sh/python-build-standalone
PYTHON_VERSION="3.12.16"
PYTHON_SHA256_aarch64="9d6d9d0d85feda3f9cb4eb3e048f0fed21ed280feda087927eaa4fbc7124826f"
PYTHON_SHA256_x86_64="6d7ef4efa1adf65f312e6e865040ce03ef8a4bd7e1b45415193295c9ffc0dbdd"

case "${1:-}" in
  arm64) arch=arm64 target=aarch64 ;;
  x86_64) arch=x86_64 target=x86_64 ;;
  *)
    echo "usage: build-macos.sh <arm64|x86_64> [version]" >&2
    exit 1
    ;;
esac
version="${2:-dev}"

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
dist="${repo}/dist"
cache="${dist}/cache"
stage="${dist}/stage-${arch}"
pkg="${stage}/Video Downloader"
skill="${pkg}/skills/video-downloader"
runtime="${skill}/runtime"
zip="${dist}/video-downloader-${version}-macos-${arch}.zip"

sha256() { shasum -a 256 "$1" | cut -d' ' -f1; }

# Download $1 to $3 unless a copy with sha256 $2 is already cached.
fetch() {
  local url="$1" expected="$2" dest="$3"
  if [[ ! -f "${dest}" || "$(sha256 "${dest}")" != "${expected}" ]]; then
    curl -fL --progress-bar -o "${dest}.tmp" "${url}"
    mv "${dest}.tmp" "${dest}"
  fi
  if [[ "$(sha256 "${dest}")" != "${expected}" ]]; then
    echo "checksum mismatch for ${url}" >&2
    exit 1
  fi
}

rm -rf "${stage}"
mkdir -p "${pkg}" "${cache}"

echo "== project files" >&2
# Files git tracks or would track (not ignored), so local downloads and build
# output never ship.
(
  cd "${repo}"
  git ls-files -z --cached --others --exclude-standard -- \
    install.sh LICENSE README.md browser-extension iina-plugin native-host skills/video-downloader |
    tar --null -cf - -T -
) | tar -xf - -C "${pkg}"
cp "${repo}/packaging/macos/"*.command "${pkg}/"

echo "== yt-dlp" >&2
(source "${skill}/scripts/common.sh" && install_yt_dlp "${skill}/bin/yt-dlp")
yt_dlp_version="$("${skill}/bin/yt-dlp" --version)"

echo "== ffmpeg" >&2
mkdir -p "${runtime}/bin" "${runtime}/licenses"
"${repo}/packaging/build-ffmpeg.sh" "${arch}" "${cache}/ffmpeg-${arch}"
cp "${cache}/ffmpeg-${arch}/ffmpeg" "${cache}/ffmpeg-${arch}/ffprobe" "${runtime}/bin/"
cp "${cache}/ffmpeg-${arch}/COPYING.LGPLv2.1" "${runtime}/licenses/ffmpeg-COPYING.LGPLv2.1"
ffmpeg_version="$(cat "${cache}/ffmpeg-${arch}/VERSION")"

echo "== deno" >&2
deno_sha="DENO_SHA256_${target}"
deno_zip="${cache}/deno-${DENO_VERSION}-${target}-apple-darwin.zip"
fetch "https://github.com/denoland/deno/releases/download/${DENO_VERSION}/deno-${target}-apple-darwin.zip" \
  "${!deno_sha}" "${deno_zip}"
ditto -x -k "${deno_zip}" "${runtime}/bin"
curl -fsSL -o "${runtime}/licenses/deno-LICENSE.md" \
  "https://raw.githubusercontent.com/denoland/deno/${DENO_VERSION}/LICENSE.md"

echo "== python" >&2
python_sha="PYTHON_SHA256_${target}"
python_name="cpython-${PYTHON_VERSION}+${PYTHON_RELEASE}-${target}-apple-darwin-install_only_stripped.tar.gz"
python_tgz="${cache}/${python_name}"
fetch "https://github.com/astral-sh/python-build-standalone/releases/download/${PYTHON_RELEASE}/${python_name//+/%2B}" \
  "${!python_sha}" "${python_tgz}"
tar -xzf "${python_tgz}" -C "${runtime}" # creates runtime/python
# The scripts only need the standard library; drop the GUI toolkit, IDE and pip.
python_lib="${runtime}/python/lib/python${PYTHON_VERSION%.*}"
rm -rf "${python_lib}/"{idlelib,tkinter,turtledemo,ensurepip} "${python_lib}/lib-dynload/"_tkinter* \
  "${runtime}/python/lib/"{tcl,tk,itcl,thread}* "${runtime}/python/share"
ln -s ../python/bin/python3 "${runtime}/bin/python3"
cp "${python_lib}/LICENSE.txt" "${runtime}/licenses/python-LICENSE.txt"

cat >"${pkg}/THIRD_PARTY_NOTICES.md" <<EOF
# Third-party software in this package

Video Downloader itself is MIT licensed (LICENSE). This package also contains:

| Software | Version | License | Where | Source |
|----------|---------|---------|-------|--------|
| yt-dlp | ${yt_dlp_version} | Unlicense; bundled components in \`_internal/THIRD_PARTY_LICENSES.txt\` | \`skills/video-downloader/bin/yt-dlp_macos/\` | https://github.com/yt-dlp/yt-dlp |
| FFmpeg (ffmpeg, ffprobe) | ${ffmpeg_version} | LGPL 2.1 or later, \`runtime/licenses/ffmpeg-COPYING.LGPLv2.1\` | \`skills/video-downloader/runtime/bin/\` | https://ffmpeg.org/releases/ffmpeg-${ffmpeg_version}.tar.xz, built unmodified by \`packaging/build-ffmpeg.sh\` in https://github.com/cryptowizard0/video_downloader |
| Deno | ${DENO_VERSION#v} | MIT, \`runtime/licenses/deno-LICENSE.md\` | \`skills/video-downloader/runtime/bin/deno\` | https://github.com/denoland/deno |
| Python (python-build-standalone) | ${PYTHON_VERSION} | PSF License and bundled licenses, \`runtime/licenses/python-LICENSE.txt\` | \`skills/video-downloader/runtime/python/\` | https://github.com/astral-sh/python-build-standalone |
EOF

echo "== zip" >&2
rm -f "${zip}"
ditto -c -k --keepParent "${pkg}" "${zip}"
echo "built ${zip} ($(du -h "${zip}" | cut -f1 | tr -d ' '))" >&2
