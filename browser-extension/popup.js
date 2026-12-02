// Toolbar popup: start a download for the current tab and show recent jobs.

import {
  ARTICLE_MODES,
  MODE_LABELS,
  callHost,
  explainHostError,
  getArticlePrefs,
  getKeepSubs,
  isDownloadable,
  isYouTubeVideo,
  openSettings,
  setArticlePrefs,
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
let modes = [];
let selectedMode = "";
let hostReady = false;
let modelConfigured = false;
let summarizeChoice = false;

init();

async function init() {
  // activeTab lets us read the URL, title, and icon of the tab the popup was opened on.
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  currentUrl = tab?.url || "";
  $("keep-subs").checked = await getKeepSubs();
  $("keep-subs").addEventListener("change", (event) => setKeepSubs(event.target.checked));
  const prefs = await getArticlePrefs();
  summarizeChoice = prefs.summarize;
  $("article-lang").value = prefs.articleLang;
  $("summarize").addEventListener("change", (event) => {
    summarizeChoice = event.target.checked;
    setArticlePrefs({ summarize: summarizeChoice });
  });
  $("article-lang").addEventListener("change", (event) => setArticlePrefs({ articleLang: event.target.value }));
  $("open-settings").addEventListener("click", () => openSettings().catch(showHostError));
  $("download").addEventListener("click", () =>
    start(currentUrl, selectedMode, downloadOptions(), $("download")),
  );
  $("open-folder").addEventListener("click", () => {
    callHost({ type: "open_folder" }).catch(showHostError);
  });
  renderPage(tab);

  try {
    await callHost({ type: "ping" });
  } catch (error) {
    showHostError(error);
    return;
  }
  hostReady = true;
  try {
    const { config } = await callHost({ type: "get_llm_config" });
    modelConfigured = config.configured === true;
  } catch {
    modelConfigured = false;
  }
  renderOptions();
  await refresh();
  setInterval(refresh, 1000);
}

function renderPage(tab) {
  const youtube = isYouTubeVideo(currentUrl);
  let host = "";
  try {
    host = new URL(currentUrl).hostname.replace(/^www\./, "");
  } catch {
    // Not a URL we can read; the title line says so below.
  }
  const title = (tab?.title || "").replace(/ - YouTube$/, "");
  $("page-title").textContent = title || host || "读不到当前页面";
  $("page-title").title = title;
  $("page-url").textContent = currentUrl ? currentUrl.replace(/^https?:\/\/(www\.)?/, "") : "";
  $("page-url").title = currentUrl;
  if (isDownloadable(currentUrl) && tab?.favIconUrl?.startsWith("https://")) {
    const icon = document.createElement("img");
    icon.src = tab.favIconUrl;
    icon.alt = "";
    icon.addEventListener("error", () => icon.remove());
    $("page-icon").replaceChildren(icon);
  }

  if (!isDownloadable(currentUrl)) {
    modes = [];
    $("page-hint").textContent = "当前页面不是网页，打开视频页面后再点。";
  } else if (youtube) {
    modes = ["full", "video", "subs"];
    $("page-hint").textContent = "";
  } else {
    modes = ["video"];
    $("page-hint").textContent = "支持 Bilibili、Twitter/X、Vimeo 等 1700+ 网站。";
  }
  selectedMode = modes[0] || "";

  // One mode needs no choice, so the segmented control only shows on YouTube.
  const segmented = $("modes");
  segmented.replaceChildren(
    ...modes.map((mode) => {
      const button = document.createElement("button");
      button.type = "button";
      button.role = "radio";
      button.dataset.mode = mode;
      button.textContent = MODE_LABELS[mode];
      button.addEventListener("click", () => {
        selectedMode = mode;
        renderOptions();
      });
      return button;
    }),
  );
  segmented.hidden = modes.length < 2;
  renderOptions();
}

// The download button and the options follow the selected mode: only the full flow
// deletes the .srt files, and only the modes with subtitles can become an article.
function renderOptions() {
  for (const button of $("modes").children) {
    button.setAttribute("aria-checked", String(button.dataset.mode === selectedMode));
    button.disabled = !hostReady;
  }
  $("download").disabled = !hostReady || !selectedMode;
  $("download").querySelector("span").textContent = modes.length === 1 ? "下载视频" : "下载";
  $("keep-subs-option").hidden = selectedMode !== "full";
  $("article-option").hidden = !ARTICLE_MODES.includes(selectedMode);
  // Without a model the switch can't do anything, so it shows off and disabled with
  // a hint; the saved choice is kept for when a model is configured.
  $("summarize").checked = modelConfigured && summarizeChoice;
  $("summarize").disabled = !modelConfigured;
  $("article-lang").disabled = !modelConfigured;
  $("article-hint").hidden = modelConfigured || !hostReady;
}

function downloadOptions() {
  return {
    keepSubs: $("keep-subs").checked,
    summarize: modelConfigured && $("summarize").checked,
    articleLang: $("article-lang").value,
  };
}

async function start(url, mode, options, button) {
  if (button) {
    button.disabled = true;
  }
  try {
    const { job } = await callHost(startMessage(url, mode, options));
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

  const dot = document.createElement("span");
  dot.className = "job-dot";
  dot.title = STATUS_TEXT[job.status] || job.status;

  const main = document.createElement("div");
  main.className = "job-main";
  const title = document.createElement("div");
  title.className = "job-title";
  title.textContent = job.title || job.url;
  title.title = job.url;
  main.append(title);

  const mode = `${MODE_LABELS[job.mode] || job.mode}${job.keep_subs ? "（保留字幕）" : ""}${job.summarize ? " + 文章" : ""}`;
  if (job.status === "failed" && job.error) {
    const error = document.createElement("div");
    error.className = "job-error";
    error.textContent = job.error;
    error.title = job.error;
    main.append(error);
  } else {
    const meta = document.createElement("div");
    meta.className = "job-meta";
    meta.title = mode;
    meta.textContent = running ? runningText(job) : `${mode} · ${STATUS_TEXT[job.status]}`;
    main.append(meta);
  }
  if (running && job.percent != null) {
    const bar = document.createElement("div");
    bar.className = "bar";
    const fill = document.createElement("div");
    fill.style.width = `${Math.min(100, Math.max(0, job.percent))}%`;
    bar.append(fill);
    main.append(bar);
  }
  if (job.status === "done" && job.article) {
    main.append(...renderArticle(job.article));
  }

  const actions = document.createElement("div");
  actions.className = "job-actions";
  if (running) {
    actions.append(iconButton("i-x", "取消", () => callHost({ type: "cancel", id: job.id }).then(refresh)));
  }
  if (job.status === "done") {
    const article = job.article?.status;
    if (article === "done") {
      actions.append(iconButton("i-doc", "打开文章", () => callHost({ type: "reveal", id: job.id, target: "article" })));
    } else if (ARTICLE_MODES.includes(job.mode) && modelConfigured) {
      actions.append(iconButton("i-sparkle", article ? "重试总结" : "生成文章", () => summarize(job.id)));
    }
    actions.append(iconButton("i-find", "在访达中显示", () => callHost({ type: "reveal", id: job.id })));
  }
  if (job.status === "failed" || job.status === "cancelled") {
    const options = {
      keepSubs: job.keep_subs === true,
      summarize: modelConfigured && job.summarize === true,
      articleLang: job.article_lang,
    };
    actions.append(iconButton("i-retry", "重试", () => start(job.url, job.mode, options)));
  }

  item.append(dot, main, actions);
  return item;
}

function runningText(job) {
  let text = job.stage || STATUS_TEXT[job.status];
  if (job.percent != null) {
    text += ` · ${job.percent.toFixed(1)}%`;
  }
  return text;
}

function renderArticle(article) {
  const line = document.createElement("div");
  line.className = `job-article ${article.status}`;
  const nodes = [line];
  if (article.status === "done") {
    const input = Number(article.input_tokens || 0);
    const output = Number(article.output_tokens || 0);
    line.textContent = `文章已生成 · ${(input + output).toLocaleString()} tokens`;
    line.title = `输入 ${input.toLocaleString()} / 输出 ${output.toLocaleString()} tokens`;
    line.classList.add("job-meta");
    for (const warning of article.warnings || []) {
      const node = document.createElement("div");
      node.className = "job-warning";
      node.textContent = `⚠ ${warning}`;
      node.title = warning; // the line is clamped to two lines
      nodes.push(node);
    }
  } else if (article.status === "failed") {
    line.textContent = `文章生成失败：${article.error || "未知错误"}`;
    line.title = article.error || "";
  } else if (article.status === "cancelled") {
    line.textContent = "文章已取消";
    line.classList.add("job-meta");
  }
  return nodes;
}

// Write (or rewrite) a finished job's article in the language picked above.
async function summarize(id) {
  await callHost({ type: "summarize", id, article_lang: $("article-lang").value });
  await chrome.runtime.sendMessage({ type: "watch", id });
  await refresh();
}

function iconButton(icon, label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "icon";
  button.title = label;
  button.setAttribute("aria-label", label);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#${icon}`);
  svg.append(use);
  button.append(svg);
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
