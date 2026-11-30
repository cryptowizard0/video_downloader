#!/usr/bin/env bash
# Build static ffmpeg and ffprobe for macOS from the official ffmpeg source.
#
# LGPL only (no --enable-gpl or --enable-nonfree) and no external libraries. The
# package only copies video streams, encodes AAC audio with ffmpeg's built-in
# encoder, and converts subtitles, all of which ffmpeg's built-ins cover.
#
# usage: packaging/build-ffmpeg.sh <arm64|x86_64> <output-dir>
# Writes ffmpeg, ffprobe, COPYING.LGPLv2.1, and VERSION to <output-dir>, and skips
# the build when <output-dir> already holds this version.
set -euo pipefail

FFMPEG_VERSION="9.1"
# sha256 of ffmpeg-9.1.tar.xz; its signature was checked against the FFmpeg
# release key FCF986EA15E6E293A5644F10B4322F04D67658D8 when pinning.
FFMPEG_SHA256="1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433"
MACOS_MIN="11.0"

if [[ $# -ne 2 || ( "$1" != arm64 && "$1" != x86_64 ) ]]; then
  echo "usage: build-ffmpeg.sh <arm64|x86_64> <output-dir>" >&2
  exit 1
fi
arch="$1"
mkdir -p "$2"
out="$(cd "$2" && pwd)"

if [[ -x "${out}/ffmpeg" && "$(cat "${out}/VERSION" 2>/dev/null)" == "${FFMPEG_VERSION}" ]]; then
  echo "ffmpeg ${FFMPEG_VERSION} (${arch}) already built in ${out}" >&2
  exit 0
fi

cache="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/dist/cache"
mkdir -p "${cache}"
tarball="${cache}/ffmpeg-${FFMPEG_VERSION}.tar.xz"
if [[ ! -f "${tarball}" ]]; then
  curl -fL --progress-bar -o "${tarball}.tmp" "https://ffmpeg.org/releases/ffmpeg-${FFMPEG_VERSION}.tar.xz"
  mv "${tarball}.tmp" "${tarball}"
fi
if [[ "$(shasum -a 256 "${tarball}" | cut -d' ' -f1)" != "${FFMPEG_SHA256}" ]]; then
  echo "checksum mismatch for ${tarball}; delete it and retry" >&2
  exit 1
fi

work="$(mktemp -d "${TMPDIR:-/tmp}/ffmpeg-build.XXXXXX")"
trap 'rm -rf "${work}"' EXIT
tar -xJf "${tarball}" -C "${work}"
cd "${work}/ffmpeg-${FFMPEG_VERSION}"

flags=(
  --prefix="${work}/install"
  --arch="${arch}"
  --target-os=darwin
  --cc="clang -arch ${arch}"
  --extra-cflags="-mmacosx-version-min=${MACOS_MIN}"
  --extra-ldflags="-mmacosx-version-min=${MACOS_MIN}"
  --enable-static
  --disable-shared
  --disable-doc
  --disable-ffplay
  --disable-debug
  # Autodetection would link whatever the build machine has, Homebrew libraries
  # included, so turn it off and enable only libraries every Mac ships with.
  --disable-autodetect
  --enable-zlib
  --enable-bzlib
  --enable-iconv
  # macOS keeps iconv in its own library (/usr/lib/libiconv), not in libc.
  --extra-libs=-liconv
)
if [[ "${arch}" != "$(uname -m)" ]]; then
  flags+=(--enable-cross-compile)
fi
if [[ "${arch}" == x86_64 ]] && ! command -v nasm >/dev/null 2>&1; then
  echo "nasm not found; building x86_64 without assembly optimizations (brew install nasm to enable them)" >&2
  flags+=(--disable-x86asm)
fi

echo "configuring ffmpeg ${FFMPEG_VERSION} for ${arch}..." >&2
# Keep pkg-config from finding Homebrew's .pc files.
PKG_CONFIG_LIBDIR="" ./configure "${flags[@]}" >"${work}/configure.log" 2>&1 || {
  tail -n 30 "${work}/configure.log" >&2
  exit 1
}
echo "building ffmpeg ${FFMPEG_VERSION} for ${arch}..." >&2
make -j"$(sysctl -n hw.ncpu)" >"${work}/make.log" 2>&1 || {
  tail -n 30 "${work}/make.log" >&2
  exit 1
}
make install >/dev/null

for tool in ffmpeg ffprobe; do
  binary="${work}/install/bin/${tool}"
  if [[ "$(lipo -archs "${binary}")" != "${arch}" ]]; then
    echo "${tool} was built for $(lipo -archs "${binary}"), not ${arch}" >&2
    exit 1
  fi
  # Every linked library must ship with macOS, or the package breaks on other Macs.
  if otool -L "${binary}" | tail -n +2 | grep -v -E '^\s+(/usr/lib/|/System/Library/)'; then
    echo "${tool} links a library outside macOS (listed above)" >&2
    exit 1
  fi
  cp "${binary}" "${out}/${tool}"
done
cp COPYING.LGPLv2.1 "${out}/"
echo "${FFMPEG_VERSION}" >"${out}/VERSION"
echo "built ffmpeg ${FFMPEG_VERSION} (${arch}) in ${out}" >&2
