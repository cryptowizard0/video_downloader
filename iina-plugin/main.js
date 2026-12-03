// IINA plugin: show the current video's subtitles like lyrics, in a window of
// its own docked beside the player so it never covers the picture.
//
// The plugin reads the whole subtitle track once per file: an external subtitle
// file directly, a track inside the video (like the bilingual track in
// "[subbed].mp4") through ffmpeg. It then tells the window's page which cue is
// playing, and seeks when the page asks.

const { core, event, menu, mpv, standaloneWindow: lyrics, utils, file, console } = iina;
const { parseSubtitles, findCue } = require("./srt.js");

// IINA starts with a bare PATH, so look where Homebrew and the Video Downloader
// release package put ffmpeg before trying PATH.
const FFMPEG_CANDIDATES = [
  "/opt/homebrew/bin/ffmpeg",
  "/usr/local/bin/ffmpeg",
  "~/Applications/Video Downloader/skills/video-downloader/runtime/bin/ffmpeg",
];

let cues = [];
let state = { status: "empty", message: "打开有字幕的视频后，这里会像歌词一样显示字幕。" };
let shown = { index: -2, active: false };
let loadedKey = "";
let loadId = 0;

// The window opens by itself when a video with subtitles loads. Once the user
// closes it, it stays closed for this player until they pick the menu item.
const WINDOW_WIDTH = 360;
const WINDOW_GAP = 8;
let windowOpened = false;
let userClosed = false;
let parked = false; // closed by us while the player is in the Dock

function postState() {
  lyrics.postMessage("cues", Object.assign({ cues }, state));
  shown = { index: -2, active: false };
  postPosition();
}

// Tell the page which cue is playing; only when it changes, since time-pos
// changes many times a second.
function postPosition() {
  if (cues.length === 0) {
    return;
  }
  const time = (mpv.getNumber("time-pos") || 0) - (mpv.getNumber("sub-delay") || 0);
  // A seek lands on a cue's start, which can read back a hair earlier.
  const index = findCue(cues, time + 0.05);
  const active = index >= 0 && time < cues[index].end;
  if (index !== shown.index || active !== shown.active) {
    shown = { index, active };
    lyrics.postMessage("position", shown);
  }
}

// The subtitle track shown on screen, or the first one when subtitles are off,
// so the window still works with on-screen subtitles hidden.
function subtitleTrack() {
  const tracks = mpv.getNative("track-list") || [];
  const subtitles = tracks.filter((track) => track.type === "sub");
  return subtitles.find((track) => track.selected) || subtitles[0] || null;
}

function findFfmpeg() {
  for (const candidate of FFMPEG_CANDIDATES) {
    const path = utils.resolvePath(candidate);
    if (utils.fileInPath(path)) {
      return path;
    }
  }
  return utils.fileInPath("ffmpeg") ? "ffmpeg" : null;
}

// ffmpeg writes the track to a file in the plugin's temp folder rather than to
// stdout: IINA's exec decodes stdout piece by piece and drops any piece that
// splits a multi-byte character, which loses whole blocks of Chinese subtitles.
async function readTrack(track, videoPath, id) {
  if (track.external) {
    return file.read(track["external-filename"], {});
  }
  const ffmpeg = findFfmpeg();
  if (!ffmpeg) {
    throw new Error("找不到 ffmpeg，读不了视频里内嵌的字幕。可以用 Homebrew 安装：brew install ffmpeg");
  }
  const output = `@tmp/track-${id}.srt`;
  const args = ["-v", "error", "-nostdin", "-y", "-i", videoPath, "-map", `0:${track["ff-index"]}`, "-f", "srt", utils.resolvePath(output)];
  const result = await utils.exec(ffmpeg, args);
  if (result.status !== 0) {
    const detail = (result.stderr || "").trim().split("\n").pop() || `退出码 ${result.status}`;
    throw new Error(`ffmpeg 读取字幕失败：${detail}`);
  }
  try {
    return file.read(output, {});
  } finally {
    file.delete(output);
  }
}

// IINA pastes a message's JSON into a JavaScript template literal in the page
// (String.raw`...`), so a backtick or "${" in the text would break the message.
function safeText(line) {
  return line.replace(/`/g, "'").replace(/\$\{/g, "$ {");
}

async function loadCues() {
  const videoPath = mpv.getString("path") || "";
  const track = subtitleTrack();
  const key = track ? `${videoPath}\n${track.id}` : videoPath;
  if (key === loadedKey) {
    return; // e.g. subtitles switched off and on again
  }
  loadedKey = key;
  const id = ++loadId;
  cues = [];

  if (!track) {
    state = { status: "empty", message: "这个视频没有字幕轨。" };
  } else if (!track.external && !videoPath.startsWith("/")) {
    state = { status: "empty", message: "只能读取本机视频文件里的内嵌字幕。" };
  } else {
    state = { status: "loading", message: "正在读取字幕…" };
    postState();
    try {
      const parsed = parseSubtitles(await readTrack(track, videoPath, id));
      for (const cue of parsed) {
        cue.lines = cue.lines.map(safeText);
      }
      if (id !== loadId) {
        return; // another file or track was picked meanwhile
      }
      cues = parsed;
      state = parsed.length
        ? { status: "ready", title: safeText(track.title || track.lang || "字幕") }
        : { status: "empty", message: "这条字幕轨里没有文字（可能是图片字幕）。" };
    } catch (error) {
      if (id !== loadId) {
        return;
      }
      console.error(String(error));
      loadedKey = ""; // let a later file load or track change try again
      state = { status: "error", message: safeText(String((error && error.message) || error)) };
    }
  }
  postState();
  if (state.status === "ready" && !userClosed) {
    showWindow();
  }
}

// Put the window against the player's right edge, same top and height; on the
// left when the screen has no room on the right. With no room on either side,
// slide the player over so both fit; only a player too wide for that gets
// covered. Cocoa frames: origin at the bottom left of the main screen.
function dock() {
  if (!windowOpened || !core.window.loaded || core.window.fullscreen) {
    return;
  }
  const frame = core.window.frame;
  if (!frame || !frame.width) {
    return;
  }
  const screens = core.window.screens || [];
  const screen = (screens.find((item) => item.current) || screens[0] || {}).frame;
  const room = WINDOW_WIDTH + WINDOW_GAP;
  let x = frame.x + frame.width + WINDOW_GAP;
  if (screen && x + WINDOW_WIDTH > screen.x + screen.width) {
    const right = screen.x + screen.width;
    if (frame.x - room >= screen.x) {
      x = frame.x - room;
    } else if (frame.width + room <= screen.width) {
      core.window.frame = { x: right - room - frame.width, y: frame.y, width: frame.width, height: frame.height };
      x = right - WINDOW_WIDTH;
    } else {
      x = right - WINDOW_WIDTH;
    }
  }
  lyrics.setFrame(WINDOW_WIDTH, frame.height, x, frame.y);
}

function showWindow() {
  windowOpened = true;
  dock();
  lyrics.open();
}

// Notices a window the user closed (there is no close event).
function checkClosed() {
  if (windowOpened && !parked && !lyrics.isOpen()) {
    windowOpened = false;
    userClosed = true;
  }
}

// Load the page once; onMessage must come after loadFile, which clears listeners.
lyrics.loadFile("window.html");
lyrics.setProperty({ title: "字幕", resizable: false, hideTitleBar: true, fullSizeContentView: true });
lyrics.onMessage("ready", postState);
lyrics.onMessage("seek", (data) => {
  if (data && typeof data.time === "number" && isFinite(data.time)) {
    mpv.command("seek", [String(data.time), "absolute+exact"]);
  }
});
// Opening the window moves keyboard focus to it, so its page passes on the
// playback keys.
lyrics.onMessage("key", (data) => {
  const key = data && data.key;
  if (key === "space") {
    mpv.command("cycle", ["pause"]);
  } else if (key === "left" || key === "right") {
    mpv.command("seek", [key === "left" ? "-5" : "5", "relative"]);
  }
});

menu.addItem(
  menu.item("显示字幕窗口", () => {
    userClosed = false;
    showWindow();
  }),
);

event.on("iina.file-loaded", () => {
  checkClosed();
  loadedKey = "";
  loadCues();
});
event.on("iina.window-moved", dock);
event.on("iina.window-resized", dock);
event.on("iina.window-fs.changed", dock);
event.on("iina.window-miniaturized", () => {
  checkClosed();
  if (windowOpened) {
    parked = true;
    lyrics.close();
  }
});
event.on("iina.window-deminiaturized", () => {
  if (parked) {
    parked = false;
    showWindow();
  }
});
event.on("iina.window-will-close", () => lyrics.close());
event.on("mpv.sid.changed", () => loadCues());
event.on("mpv.time-pos.changed", postPosition);
event.on("mpv.sub-delay.changed", postPosition);
