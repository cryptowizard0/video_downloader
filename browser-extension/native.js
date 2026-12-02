// Shared helpers for talking to the native host (native-host/host.py).

export const HOST_NAME = "com.video_downloader.host";

export const MODE_LABELS = {
  full: "视频 + 双语字幕",
  video: "只要视频",
  subs: "只要字幕",
};

// Send one request to the native host; Chrome starts it, gets the reply, and it exits.
export function callHost(message) {
  return new Promise((resolve, reject) => {
    chrome.runtime.sendNativeMessage(HOST_NAME, message, (reply) => {
      if (chrome.runtime.lastError) {
        reject(new Error(chrome.runtime.lastError.message));
      } else if (!reply || !reply.ok) {
        reject(new Error(reply?.error || "本机程序没有返回结果"));
      } else {
        resolve(reply);
      }
    });
  });
}

export function isDownloadable(url) {
  return /^https?:\/\//.test(url || "");
}

export function isYouTubeVideo(url) {
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  const host = parsed.hostname.replace(/^(www|m)\./, "");
  if (host === "youtu.be") {
    return parsed.pathname.length > 1;
  }
  if (host !== "youtube.com" && host !== "music.youtube.com") {
    return false;
  }
  return (
    (parsed.pathname === "/watch" && parsed.searchParams.has("v")) ||
    parsed.pathname.startsWith("/shorts/") ||
    parsed.pathname.startsWith("/live/")
  );
}

// YouTube gets the full video + bilingual subtitles flow by default, like the skill.
export function defaultMode(url) {
  return isYouTubeVideo(url) ? "full" : "video";
}

// Whether the full flow keeps the .srt files next to [subbed].mp4 (it deletes them
// by default). The popup's checkbox sets it, and the right-click menu follows it.
export async function getKeepSubs() {
  const { keepSubs = false } = await chrome.storage.local.get("keepSubs");
  return keepSubs === true;
}

export function setKeepSubs(value) {
  return chrome.storage.local.set({ keepSubs: value === true });
}

// Modes whose downloads have subtitles, so the host can write an article from them.
export const ARTICLE_MODES = ["full", "subs"];

export const ARTICLE_LANG_LABELS = { zh: "中文", en: "English" };

// Whether downloads also get an article, and in which language. The popup sets
// them, and the right-click menu follows them.
export async function getArticlePrefs() {
  const { summarize = false, articleLang = "zh" } = await chrome.storage.local.get(["summarize", "articleLang"]);
  return { summarize: summarize === true, articleLang: articleLang === "en" ? "en" : "zh" };
}

export function setArticlePrefs(prefs) {
  const values = {};
  if (typeof prefs.summarize === "boolean") {
    values.summarize = prefs.summarize;
  }
  if (prefs.articleLang === "zh" || prefs.articleLang === "en") {
    values.articleLang = prefs.articleLang;
  }
  return chrome.storage.local.set(values);
}

// The start request for the native host. keep_subs only applies to the full
// flow; an article only to the modes that download subtitles.
export function startMessage(url, mode, { keepSubs = false, summarize = false, articleLang = "zh" } = {}) {
  const message = { type: "start", url, mode };
  if (mode === "full" && keepSubs === true) {
    message.keep_subs = true;
  }
  if (ARTICLE_MODES.includes(mode) && summarize === true) {
    message.summarize = true;
    message.article_lang = articleLang === "en" ? "en" : "zh";
  }
  return message;
}

// Open the model settings page. openOptionsPage() only knows the page once Chrome
// has reloaded manifest.json, so an extension updated in place without a reload
// would do nothing; fall back to opening the page's own URL in a tab.
export async function openSettings() {
  try {
    await chrome.runtime.openOptionsPage();
  } catch {
    await chrome.tabs.create({ url: chrome.runtime.getURL("options.html") });
  }
}

// Turn Chrome's native messaging errors into something actionable.
export function explainHostError(error) {
  const text = String(error?.message || error);
  if (text.includes("native messaging host not found")) {
    return "找不到本机程序。请在仓库目录运行 ./install.sh --browser，然后重新打开这个窗口。";
  }
  if (text.includes("forbidden")) {
    return "本机程序没有授权给这个扩展。请重新运行 ./install.sh --browser。";
  }
  if (text.includes("Native host has exited") || text.includes("Error when communicating")) {
    return "本机程序启动失败。请确认已安装 python3（brew install python）。";
  }
  return text;
}
