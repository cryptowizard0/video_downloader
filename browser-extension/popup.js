// Toolbar popup: start a download for the current tab and show recent jobs.

import {
  MODE_LABELS,
  callHost,
  explainHostError,
  getKeepSubs,
  isDownloadable,
  isYouTubeVideo,
  setKeepSubs,
  startMessage,
} from "./native.js";

const STATUS_TEXT = {
  queued: "排队中",
  running: "进行中",
  done: "完成",
  failed: "失败",
  cancelled: "已取消",
};

const $ = (id) => document.getElementById(id);
let currentUrl = "";

init();

async function init() {
  // activeTab lets us read the URL of the tab the popup was opened on.
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  currentUrl = tab?.url || "";
  $("keep-subs").checked = await getKeepSubs();
  $("keep-subs").addEventListener("change", (event) => setKeepSubs(event.target.checked));
  renderPage();

  $("open-folder").addEventListener("click", () => {
    callHost({ type: "open_folder" }).catch(showHostError);
  });

  try {
    await callHost({ type: "ping" });
  } catch (error) {
    showHostError(error);
    $("actions").querySelectorAll("button").forEach((button) => (button.disabled = true));
    return;
  }
  await refresh();
  setInterval(refresh, 1000);
}

function renderPage() {
  $("page-url").textContent = currentUrl || "（读不到当前页面地址）";
  $("page-url").title = currentUrl;
  const actions = $("actions");
  actions.replaceChildren();

  if (!isDownloadable(currentUrl)) {
    $("page-hint").textContent = "当前页面不是网页，打开视频页面后再点。";
    return;
  }
  const youtube = isYouTubeVideo(currentUrl);
  const modes = youtube ? ["full", "video", "subs"] : ["video"];
  modes.forEach((mode, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = MODE_LABELS[mode];
    button.className = index === 0 ? "primary" : "";
    button.addEventListener("click", () => start(currentUrl, mode, $("keep-subs").checked, button));
    actions.append(button);
  });
  // Only the full flow deletes the .srt files, so only it needs the choice.
  $("keep-subs-option").hidden = !youtube;
  $("page-hint").textContent = youtube
    ? "默认下载视频，并内嵌中英双语字幕。"
    : "支持 Bilibili、Twitter/X、Vimeo 等 1700+ 网站。";
}

async function start(url, mode, keepSubs, button) {
  if (button) {
    button.disabled = true;
  }
  try {
    const { job } = await callHost(startMessage(url, mode, keepSubs));
    await chrome.runtime.sendMessage({ type: "watch", id: job.id });
    await refresh();
  } catch (error) {
    showHostError(error);
  } finally {
    if (button) {
      button.disabled = false;
    }
  }
}

async function refresh() {
  let jobs;
  try {
    ({ jobs } = await callHost({ type: "status" }));
  } catch (error) {
    showHostError(error);
    return;
  }
  $("host-error").hidden = true;
  $("jobs").replaceChildren(...jobs.slice(0, 10).map(renderJob));
  $("no-jobs").hidden = jobs.length > 0;
}

function renderJob(job) {
  const running = job.status === "queued" || job.status === "running";
  const item = document.createElement("li");
  item.className = `job ${job.status}`;

  const title = document.createElement("div");
  title.className = "job-title";
  title.textContent = job.title || job.url;
  title.title = job.url;

  const meta = document.createElement("div");
  meta.className = "job-meta";
  const mode = `${MODE_LABELS[job.mode] || job.mode}${job.keep_subs ? "（保留字幕）" : ""}`;
  let text = `${mode} · ${running ? job.stage || STATUS_TEXT[job.status] : STATUS_TEXT[job.status]}`;
  if (running && job.percent != null) {
    text += ` ${job.percent.toFixed(1)}%`;
  }
  meta.textContent = text;
  item.append(title, meta);

  if (running && job.percent != null) {
    const bar = document.createElement("progress");
    bar.max = 100;
    bar.value = job.percent;
    item.append(bar);
  }
  if (job.status === "failed" && job.error) {
    const error = document.createElement("div");
    error.className = "job-error";
    error.textContent = job.error;
    error.title = job.error;
    item.append(error);
  }

  const actions = document.createElement("div");
  actions.className = "job-actions";
  if (job.status === "done") {
    actions.append(linkButton("在访达中显示", () => callHost({ type: "reveal", id: job.id })));
  }
  if (running) {
    actions.append(linkButton("取消", () => callHost({ type: "cancel", id: job.id }).then(refresh)));
  }
  if (job.status === "failed" || job.status === "cancelled") {
    actions.append(linkButton("重试", () => start(job.url, job.mode, job.keep_subs === true)));
  }
  item.append(actions);
  return item;
}

function linkButton(label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "link";
  button.textContent = label;
  button.addEventListener("click", () => {
    Promise.resolve(onClick()).catch(showHostError);
  });
  return button;
}

function showHostError(error) {
  const box = $("host-error");
  box.textContent = explainHostError(error);
  box.hidden = false;
}
