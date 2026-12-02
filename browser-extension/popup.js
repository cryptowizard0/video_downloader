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
let modelConfigured = false;

init();

async function init() {
  // activeTab lets us read the URL of the tab the popup was opened on.
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  currentUrl = tab?.url || "";
  $("keep-subs").checked = await getKeepSubs();
  $("keep-subs").addEventListener("change", (event) => setKeepSubs(event.target.checked));
  const prefs = await getArticlePrefs();
  $("summarize").checked = prefs.summarize;
  $("article-lang").value = prefs.articleLang;
  $("summarize").addEventListener("change", (event) => setArticlePrefs({ summarize: event.target.checked }));
  $("article-lang").addEventListener("change", (event) => setArticlePrefs({ articleLang: event.target.value }));
  $("open-settings").addEventListener("click", () => openSettings().catch(showHostError));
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
  try {
    const { config } = await callHost({ type: "get_llm_config" });
    modelConfigured = config.configured === true;
  } catch {
    modelConfigured = false;
  }
  renderArticleOption();
  await refresh();
  setInterval(refresh, 1000);
}

// Without a model the checkbox can't do anything, so it is disabled with a hint;
// the saved choice is kept for when a model is configured.
function renderArticleOption() {
  $("summarize").disabled = !modelConfigured;
  $("article-lang").disabled = !modelConfigured;
  $("article-hint").hidden = modelConfigured || $("article-option").hidden;
}

function articleOptions() {
  return {
    keepSubs: $("keep-subs").checked,
    summarize: modelConfigured && $("summarize").checked,
    articleLang: $("article-lang").value,
  };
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
    button.addEventListener("click", () => start(currentUrl, mode, articleOptions(), button));
    actions.append(button);
  });
  // Only the full flow deletes the .srt files, so only it needs the choice.
  $("keep-subs-option").hidden = !youtube;
  // Only the YouTube modes download subtitles to write an article from.
  $("article-option").hidden = !youtube;
  renderArticleOption();
  $("page-hint").textContent = youtube
    ? "默认下载视频，并内嵌中英双语字幕。"
    : "支持 Bilibili、Twitter/X、Vimeo 等 1700+ 网站。";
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

  const title = document.createElement("div");
  title.className = "job-title";
  title.textContent = job.title || job.url;
  title.title = job.url;

  const meta = document.createElement("div");
  meta.className = "job-meta";
  const mode = `${MODE_LABELS[job.mode] || job.mode}${job.keep_subs ? "（保留字幕）" : ""}${job.summarize ? " + 文章" : ""}`;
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
  if (job.status === "done" && job.article) {
    item.append(...renderArticle(job.article));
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
    const article = job.article?.status;
    if (article === "done") {
      actions.append(linkButton("打开文章", () => callHost({ type: "reveal", id: job.id, target: "article" })));
    }
    if (ARTICLE_MODES.includes(job.mode) && modelConfigured && article !== "done") {
      actions.append(linkButton(article ? "重试总结" : "生成文章", () => summarize(job.id)));
    }
  }
  if (running) {
    actions.append(linkButton("取消", () => callHost({ type: "cancel", id: job.id }).then(refresh)));
  }
  if (job.status === "failed" || job.status === "cancelled") {
    const options = {
      keepSubs: job.keep_subs === true,
      summarize: modelConfigured && job.summarize === true,
      articleLang: job.article_lang,
    };
    actions.append(linkButton("重试", () => start(job.url, job.mode, options)));
  }
  item.append(actions);
  return item;
}

function renderArticle(article) {
  const line = document.createElement("div");
  line.className = `job-article ${article.status}`;
  const nodes = [line];
  if (article.status === "done") {
    const tokens = (n) => Number(n || 0).toLocaleString();
    line.textContent = `文章已生成 · 用量：输入 ${tokens(article.input_tokens)} / 输出 ${tokens(article.output_tokens)} tokens`;
    for (const warning of article.warnings || []) {
      const node = document.createElement("div");
      node.className = "job-warning";
      node.textContent = `⚠ ${warning}`;
      nodes.push(node);
    }
  } else if (article.status === "failed") {
    line.textContent = `文章生成失败：${article.error || "未知错误"}`;
    line.title = article.error || "";
  } else if (article.status === "cancelled") {
    line.textContent = "文章已取消";
  }
  return nodes;
}

// Write (or rewrite) a finished job's article in the language picked above.
async function summarize(id) {
  await callHost({ type: "summarize", id, article_lang: $("article-lang").value });
  await chrome.runtime.sendMessage({ type: "watch", id });
  await refresh();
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
