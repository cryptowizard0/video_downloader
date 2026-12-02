#!/usr/bin/env python3
# Keep annotations lazy so `int | None` works on macOS's built-in Python 3.9.
from __future__ import annotations

import html
import re
import sys
from pathlib import Path


def parse_timestamp(value: str) -> int:
    hours, minutes, seconds_ms = value.split(":")
    seconds, millis = seconds_ms.split(",")
    return (
        int(hours) * 3600 * 1000
        + int(minutes) * 60 * 1000
        + int(seconds) * 1000
        + int(millis)
    )


def format_timestamp(value: int) -> str:
    hours, remainder = divmod(value, 3600 * 1000)
    minutes, remainder = divmod(remainder, 60 * 1000)
    seconds, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def clean_text(value: str) -> str:
    text = html.unescape(value).replace("\r\n", "\n").replace("\r", "\n").strip()
    lines = []
    for raw_line in text.split("\n"):
        line = re.sub(r"<[^>]+>", "", raw_line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def parse_srt(path: Path) -> list[dict]:
    content = path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n").strip()
    entries = []
    for block in re.split(r"\n{2,}", content):
        lines = [line for line in block.split("\n") if line.strip()]
        if len(lines) < 2:
            continue
        if "-->" in lines[0]:
            time_line = lines[0]
            text_lines = lines[1:]
        else:
            if len(lines) < 3 or "-->" not in lines[1]:
                continue
            time_line = lines[1]
            text_lines = lines[2:]
        start_raw, end_raw = [part.strip() for part in time_line.split("-->")]
        entries.append(
            {
                "start": parse_timestamp(start_raw),
                "end": parse_timestamp(end_raw),
                "text": clean_text("\n".join(text_lines)),
            }
        )
    return entries


def find_best_match(source: dict, candidates: list[dict], used: set[int]) -> int | None:
    best_index = None
    best_score = None
    for index, candidate in enumerate(candidates):
        if index in used:
            continue
        overlap = min(source["end"], candidate["end"]) - max(source["start"], candidate["start"])
        if overlap < 0:
            overlap = 0
        distance = abs(source["start"] - candidate["start"]) + abs(source["end"] - candidate["end"])
        score = (-overlap, distance)
        if best_score is None or score < best_score:
            best_score = score
            best_index = index
    return best_index


def overlap_ms(a: dict, b: dict) -> int:
    return max(0, min(a["end"], b["end"]) - max(a["start"], b["start"]))


def merge_tracks(chinese_entries: list[dict], english_entries: list[dict]) -> list[dict]:
    # First pair each Chinese cue with its best English cue, one to one.
    english_for = [[] for _ in chinese_entries]
    used_english = set()
    for chinese_index, chinese in enumerate(chinese_entries):
        english_index = find_best_match(chinese, english_entries, used_english)
        if english_index is not None:
            english = english_entries[english_index]
            if abs(chinese["start"] - english["start"]) <= 2500:
                used_english.add(english_index)
                english_for[chinese_index].append(english_index)

    # YouTube segments the translated track on its own, so two English cues can
    # fall under one Chinese cue and the pass above leaves one unpaired. Attach
    # each leftover to the Chinese cue it overlaps most; one that overlaps none
    # becomes its own English-only cue, so no English text is lost.
    english_only = []
    for english_index, english in enumerate(english_entries):
        if english_index in used_english or not english["text"]:
            continue
        best_index = None
        best_overlap = 0
        for chinese_index, chinese in enumerate(chinese_entries):
            overlap = overlap_ms(english, chinese)
            if overlap > best_overlap:
                best_index = chinese_index
                best_overlap = overlap
        if best_index is None:
            english_only.append(english)
        else:
            english_for[best_index].append(english_index)

    merged = []
    for chinese, english_indexes in zip(chinese_entries, english_for):
        english_text = " ".join(
            english_entries[index]["text"].replace("\n", " ")
            for index in sorted(english_indexes, key=lambda index: english_entries[index]["start"])
        )
        text_parts = [part for part in [chinese["text"], english_text] if part]
        merged.append(
            {
                "start": chinese["start"],
                "end": chinese["end"],
                "text": "\n".join(text_parts),
            }
        )
    merged.extend(dict(entry) for entry in english_only)
    merged.sort(key=lambda entry: entry["start"])
    return merged


def write_srt(path: Path, entries: list[dict]) -> None:
    blocks = []
    for index, entry in enumerate(entries, start=1):
        blocks.append(
            "\n".join(
                [
                    str(index),
                    f"{format_timestamp(entry['start'])} --> {format_timestamp(entry['end'])}",
                    entry["text"],
                ]
            )
        )
    path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def main() -> int:
    if len(sys.argv) != 4:
        print("usage: merge_srt_bilingual.py <zh_srt> <en_srt> <output_srt>", file=sys.stderr)
        return 1
    zh_path = Path(sys.argv[1])
    en_path = Path(sys.argv[2])
    out_path = Path(sys.argv[3])
    zh_entries = parse_srt(zh_path)
    en_entries = parse_srt(en_path)
    if not zh_entries:
        print(f"no subtitles found in {zh_path}", file=sys.stderr)
        return 1
    merged_entries = merge_tracks(zh_entries, en_entries)
    write_srt(out_path, merged_entries)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
