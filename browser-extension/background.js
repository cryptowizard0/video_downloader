// Background service worker: right-click menu, and completion notifications.
// Chrome suspends this worker when idle, so finished downloads are found by
// polling the native host on an alarm (every 30 s) while any job is watched.

import {
  ARTICLE_MODES,
  MODE_LABELS,
  callHost,
  defaultMode,
  explainHostError,
  getArticlePrefs,
  getKeepSubs,
  isDownloadable,
  openSettings,
  startMessage,
} from "./native.js";

const POLL_ALARM = "vd-poll";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "vd-link",
      title: "用 Video Downloader 下载这个链接",
      contexts: ["link"],
    });
    chrome.contextMenus.create({
      id: "vd-page",
      title: "用 Video Downloader 下载本页视频",
      contexts: ["page", "video"],
    });
  });
});

chrome.runtime.onStartup.addListener(async () => {
  const { watching = [] } = await chrome.storage.local.get("watching");
  if (watching.length) {
    await chrome.alarms.create(POLL_ALARM, { periodInMinutes: 0.5 });
    await checkWatched();
  }
});

chrome.contextMenus.onClicked.addListener(async (info) => {
  const url = info.menuItemId === "vd-link" ? info.linkUrl : info.pageUrl;
  if (!isDownloadable(url)) {
    notify("vd-error", "无法下载", "只支持 http/https 网址");
    return;
  }
  try {
    // Follow the popup's "keep subtitle files" and article choices.
    const mode = defaultMode(url);
    const prefs = await getArticlePrefs();
    let summarize = prefs.summarize && ARTICLE_MODES.includes(mode);
    if (summarize && !(await modelConfigured())) {
      summarize = false;
      notify("vd-no-model", "不生成文章", "还没有配置模型，这次只下载。请在插件的设置页配置模型。");
    }
    const options = { keepSubs: await getKeepSubs(), summarize, articleLang: prefs.articleLang };
    const { job } = await callHost(startMessage(url, mode, options));
    await watchJob(job.id);
    notify(`vd-start-${job.id}`, "开始下载", `${MODE_LABELS[job.mode]}${summarize ? " + 文章" : ""}：${url}`);
  } catch (error) {
    notify("vd-error", "无法开始下载", explainHostError(error));
  }
});

// The popup asks us to watch jobs it starts, so they get a notification too.
chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "watch" && message.id) {
    watchJob(message.id).then(() => sendResponse({ ok: true }));
    return true;
  }
  return false;
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === POLL_ALARM) {
    checkWatched();
  }
});

chrome.notifications.onClicked.addListener(async (notificationId) => {
  const match = notificationId.match(/^vd-(done|article)-(.+)$/);
  if (match) {
    const request = { type: "reveal", id: match[2] };
    if (match[1] === "article") {
      request.target = "article";
    }
    try {
      await callHost(request);
    } catch {
      // The file may have been moved; nothing useful to show.
    }
  }
  if (notificationId === "vd-no-model") {
    await openSettings();
  }
  chrome.notifications.clear(notificationId);
});

async function modelConfigured() {
  try {
    const { config } = await callHost({ type: "get_llm_config" });
    return config.configured === true;
  } catch {
    return false;
  }
}

async function watchJob(id) {
  const { watching = [] } = await chrome.storage.local.get("watching");
  if (!watching.includes(id)) {
    watching.push(id);
  }
  await chrome.storage.local.set({ watching });
  await chrome.alarms.create(POLL_ALARM, { periodInMinutes: 0.5 });
}

async function checkWatched() {
  const { watching = [] } = await chrome.storage.local.get("watching");
  if (!watching.length) {
    await chrome.alarms.clear(POLL_ALARM);
    return;
  }
  let jobs;
  try {
    ({ jobs } = await callHost({ type: "status" }));
  } catch {
    return; // Try again on the next alarm.
  }
  const byId = new Map(jobs.map((job) => [job.id, job]));
  const stillRunning = [];
  for (const id of watching) {
    const job = byId.get(id);
    if (!job) {
      continue;
    }
    if (job.status === "done") {
      notifyDone(job);
    } else if (job.status === "failed") {
      notify(`vd-failed-${id}`, "下载失败", `${job.title || job.url}\n${job.error || ""}`);
    } else if (job.status !== "cancelled") {
      stillRunning.push(id);
    }
  }
  await chrome.storage.local.set({ watching: stillRunning });
  if (!stillRunning.length) {
    await chrome.alarms.clear(POLL_ALARM);
  }
}

function notifyDone(job) {
  const name = job.title || job.url;
  const article = job.article || {};
  if (article.status === "done") {
    notify(`vd-article-${job.id}`, "文章已生成（点击打开文章）", name);
  } else if (article.status === "failed") {
    notify(`vd-done-${job.id}`, "下载完成，文章生成失败", `${name}\n${article.error || ""}`);
  } else {
    notify(`vd-done-${job.id}`, "下载完成（点击在访达中显示）", name);
  }
}

function notify(id, title, message) {
  chrome.notifications.create(id, {
    type: "basic",
    iconUrl: "icons/icon128.png",
    title,
    message: String(message).slice(0, 300),
  });
}
