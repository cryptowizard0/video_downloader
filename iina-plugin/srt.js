// Parse SRT or WebVTT text into cues sorted by start time:
// [{ start: seconds, end: seconds, lines: ["第一行", "second line"] }]
// Shared by the plugin (through IINA's require) and plain Node for testing.

const TIME_RE = /(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})/;

function parseTime(text) {
  const match = TIME_RE.exec(text || "");
  if (!match) {
    return null;
  }
  const [, hours = "0", minutes, seconds, millis] = match;
  return Number(hours) * 3600 + Number(minutes) * 60 + Number(seconds) + Number(millis.padEnd(3, "0")) / 1000;
}

// Drop formatting the window can't show: <i>, <font …>, {\an8}, &nbsp;.
function cleanLine(line) {
  return line
    .replace(/<[^>]*>/g, "")
    .replace(/\{\\[^}]*\}/g, "")
    .replace(/&nbsp;/g, " ")
    .trim();
}

function parseSubtitles(text) {
  const blocks = String(text || "")
    .replace(/^\uFEFF/, "")
    .replace(/\r\n?/g, "\n")
    .split(/\n\s*\n/);
  const cues = [];
  for (const block of blocks) {
    const lines = block.split("\n");
    const timing = lines.findIndex((line) => line.includes("-->"));
    if (timing < 0) {
      continue;
    }
    const [from, to] = lines[timing].split("-->");
    const start = parseTime(from);
    const end = parseTime(to);
    const textLines = lines.slice(timing + 1).map(cleanLine).filter(Boolean);
    if (start === null || end === null || textLines.length === 0) {
      continue;
    }
    cues.push({ start, end, lines: textLines });
  }
  return cues.sort((a, b) => a.start - b.start);
}

// The last cue that has started by `time`, or -1 before the first one. Cues from
// YouTube overlap, so "the last one started" is the line being spoken.
function findCue(cues, time) {
  let low = 0;
  let high = cues.length - 1;
  let found = -1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    if (cues[middle].start <= time) {
      found = middle;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }
  return found;
}

module.exports = { parseSubtitles, findCue };
