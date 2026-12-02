#!/usr/bin/env python3
"""Tidy an .srt file into timestamped plain text, the input for writing an article.

Cues are joined into paragraphs of roughly a minute, each prefixed with its
start time ([mm:ss] or [h:mm:ss]) so an article can cite where a point was made.
Sound tags such as "[音乐]" / "[Music]" are dropped, and a ">>" speaker marker
starts a new paragraph.

A bilingual .srt from merge_srt_bilingual.py has a Chinese line followed by an
English line in each cue. --lang picks which side to keep:
  auto  English for a bilingual file (the original; the Chinese is YouTube's
        machine translation), otherwise every line
  en    only lines without Chinese characters
  zh    only lines with Chinese characters
  all   every line

The output starts with a header of "- 名称：值" lines (视频目录, 字幕来源,
字幕语言, 时长) under a "# <title>" line; read_subtitle_text() parses it back.

usage: subtitle_text.py [--lang auto|en|zh|all] [--title TITLE] [--folder DIR] [--source-name NAME] <input.srt> <output.txt>
"""
# Keep annotations lazy so `int | None` works on macOS's built-in Python 3.9.
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from merge_srt_bilingual import parse_srt  # noqa: E402

# Chinese characters, plus CJK and full-width punctuation: a Chinese line can be
# just "？" or "，" when a translated sentence ends one cue late.
CJK = re.compile(r"[\u3000-\u303f\u3400-\u9fff\uf900-\ufaff\uff00-\uffef]")
SOUND_TAG = re.compile(r"^\s*[\[(（【][^\])）】]{1,20}[\])）】]\s*$")
SENTENCE_END = re.compile(r"[.!?。！？…\"”』」]$")

# A paragraph ends at a sentence end once it is this long, or anywhere once it
# reaches the hard limit.
SOFT_PARAGRAPH_MS = 45_000
HARD_PARAGRAPH_MS = 90_000


def has_cjk(text: str) -> bool:
    return bool(CJK.search(text))


def is_bilingual(entries: list[dict]) -> bool:
    """True when most cues pair a Chinese line with a non-Chinese line."""
    paired = 0
    for entry in entries:
        lines = entry["text"].split("\n")
        if any(has_cjk(line) for line in lines) and any(not has_cjk(line) for line in lines):
            paired += 1
    return paired >= max(1, len(entries) // 2)


def pick_lines(text: str, lang: str) -> list[str]:
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if lang == "en":
        lines = [line for line in lines if not has_cjk(line)]
    elif lang == "zh":
        lines = [line for line in lines if has_cjk(line)]
    return [line for line in lines if not SOUND_TAG.match(line.lstrip(">").strip())]


def join_fragment(paragraph: str, fragment: str) -> str:
    if not paragraph:
        return fragment
    # Chinese text needs no space between fragments; everything else does.
    if has_cjk(paragraph[-1]) and has_cjk(fragment[0]):
        return paragraph + fragment
    return paragraph + " " + fragment


def format_time(ms: int, with_hours: bool) -> str:
    seconds = ms // 1000
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    if with_hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def build_paragraphs(entries: list[dict], lang: str) -> list[tuple[int, str]]:
    paragraphs: list[tuple[int, str]] = []
    start = 0
    text = ""

    def flush() -> None:
        nonlocal text
        if text.strip():
            paragraphs.append((start, re.sub(r"\s+", " ", text).strip()))
        text = ""

    for entry in entries:
        for line in pick_lines(entry["text"], lang):
            speaker_change = line.startswith(">>")
            line = line.lstrip(">").strip()
            if not line:
                continue
            if text:
                elapsed = entry["start"] - start
                if (
                    speaker_change
                    or elapsed >= HARD_PARAGRAPH_MS
                    or (elapsed >= SOFT_PARAGRAPH_MS and SENTENCE_END.search(text))
                ):
                    flush()
            if not text:
                start = entry["start"]
            text = join_fragment(text, line)
    flush()
    return paragraphs


def language_of(paragraphs: list[tuple[int, str]]) -> str:
    text = "".join(body for _, body in paragraphs)
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return "未知"
    if sum(1 for ch in letters if has_cjk(ch)) * 2 > len(letters):
        return "中文"
    if sum(1 for ch in letters if ch.isascii()) * 2 > len(letters):
        return "英文"
    return "其他"


PARAGRAPH_RE = re.compile(r"^\[(\d{1,2}:\d{2}(?::\d{2})?)\] (.*)$")
HEADER_RE = re.compile(r"^- ([^：]+)：(.*)$")


def read_subtitle_text(path: Path) -> tuple[dict, list[tuple[str, str]]]:
    """Parse a file written by main(): header fields (plus "标题") and (timestamp, text) paragraphs."""
    meta: dict = {}
    paragraphs = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# ") and "标题" not in meta:
            meta["标题"] = line[2:].strip()
            continue
        match = PARAGRAPH_RE.match(line)
        if match:
            paragraphs.append((match.group(1), match.group(2)))
            continue
        match = HEADER_RE.match(line)
        if match and not paragraphs:
            meta[match.group(1)] = match.group(2).strip()
    return meta, paragraphs


def main() -> int:
    parser = argparse.ArgumentParser(description="Tidy an .srt file into timestamped plain text.")
    parser.add_argument("--lang", choices=["auto", "en", "zh", "all"], default="auto")
    parser.add_argument("--title", help="heading (default: the .srt file name)")
    parser.add_argument("--folder", help="the video's folder, where the article is saved")
    parser.add_argument("--source-name", help="subtitle source shown in the header (default: the .srt file name)")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    entries = parse_srt(args.input)
    if not entries:
        print(f"no subtitles found in {args.input}", file=sys.stderr)
        return 1

    lang = args.lang
    if lang == "auto":
        lang = "en" if is_bilingual(entries) else "all"

    paragraphs = build_paragraphs(entries, lang)
    if not paragraphs:
        print(f"no subtitle text left in {args.input} with --lang {lang}", file=sys.stderr)
        return 1

    duration = max(entry["end"] for entry in entries)
    with_hours = duration >= 3600 * 1000
    header = [f"# {args.title or args.input.name}", ""]
    if args.folder:
        header.append(f"- 视频目录：{args.folder}")
    header += [
        f"- 字幕来源：{args.source_name or args.input.name}",
        f"- 字幕语言：{language_of(paragraphs)}",
        f"- 时长：{format_time(duration, True)}",
        "",
    ]
    body = [f"[{format_time(start, with_hours)}] {text}\n" for start, text in paragraphs]
    args.output.write_text("\n".join(header) + "\n" + "\n".join(body), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
