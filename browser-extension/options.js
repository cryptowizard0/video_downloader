// Settings page for the model that writes articles. Everything is stored by the
// native host (llm.json); the key can be written but is never read back, only
// its last 4 characters.

import { callHost, explainHostError } from "./native.js";

// Presets only fill in the address; pick the model from the endpoint's list or type it.
const PROVIDERS = [
  { id: "openai", label: "OpenAI", url: "https://api.openai.com/v1" },
  { id: "deepseek", label: "DeepSeek", url: "https://api.deepseek.com/v1" },
  { id: "qwen", label: "通义千问（阿里云百炼）", url: "https://dashscope.aliyuncs.com/compatible-mode/v1" },
  { id: "kimi", label: "Kimi（月之暗面）", url: "https://api.moonshot.cn/v1" },
  { id: "openrouter", label: "OpenRouter", url: "https://openrouter.ai/api/v1" },
  { id: "anthropic", label: "Anthropic（OpenAI 兼容接口）", url: "https://api.anthropic.com/v1" },
  { id: "ollama", label: "本地 Ollama", url: "http://localhost:11434/v1" },
  { id: "custom", label: "自定义", url: "" },
];

const $ = (id) => document.getElementById(id);

init();

async function init() {
  for (const provider of PROVIDERS) {
    $("provider").append(new Option(provider.label, provider.id));
  }
  $("provider").addEventListener("change", () => {
    const provider = PROVIDERS.find((item) => item.id === $("provider").value);
    if (provider?.url) {
      $("base-url").value = provider.url;
    }
  });
  $("base-url").addEventListener("input", syncProvider);
  $("form").addEventListener("submit", (event) => {
    event.preventDefault();
    run("正在保存…", async () => {
      await save();
      return "已保存";
    });
  });
  $("test").addEventListener("click", () =>
    run("正在测试…", async () => {
      await save();
      const reply = await callHost({ type: "test_llm" });
      return `连接正常：${reply.model} 回复了 “${reply.reply}”`;
    }),
  );
  $("fetch-models").addEventListener("click", () =>
    run("正在获取模型列表…", async () => {
      await save({ allowNoModel: true });
      const { models } = await callHost({ type: "list_models" });
      $("models").replaceChildren(...models.map((id) => new Option(id, id)));
      return models.length ? `共 ${models.length} 个模型，点模型输入框选择` : "这个接口没有返回模型，请手动填写";
    }),
  );

  try {
    const { config } = await callHost({ type: "get_llm_config" });
    show(config);
  } catch (error) {
    setStatus(explainHostError(error), true);
  }
}

function show(config) {
  $("base-url").value = config.base_url || PROVIDERS[0].url;
  $("model").value = config.model || "";
  $("max-tokens").value = config.max_tokens;
  $("max-chars").value = config.max_chars;
  $("api-key").value = "";
  $("api-key").placeholder = config.key_set ? `已保存（…${config.key_hint}），留空则不修改` : "sk-…";
  $("key-state").textContent = config.key_set ? "" : "本机 Ollama 不需要密钥。";
  syncProvider();
}

function syncProvider() {
  const url = $("base-url").value.trim().replace(/\/+$/, "");
  const match = PROVIDERS.find((item) => item.url && item.url === url);
  $("provider").value = match ? match.id : "custom";
}

// Save what the form shows. A blank key field keeps the saved key.
async function save({ allowNoModel = false } = {}) {
  const message = { type: "set_llm_config", base_url: $("base-url").value.trim() };
  const model = $("model").value.trim();
  if (model) {
    message.model = model;
  } else if (!allowNoModel) {
    throw new Error("请填写模型名，或点「获取模型列表」选择");
  }
  const key = $("api-key").value.trim();
  if (key) {
    message.api_key = key;
  }
  for (const [field, id] of [
    ["max_tokens", "max-tokens"],
    ["max_chars", "max-chars"],
  ]) {
    const value = Number.parseInt($(id).value, 10);
    if (Number.isFinite(value)) {
      message[field] = value;
    }
  }
  const { config } = await callHost(message);
  show(config);
}

async function run(pending, action) {
  const buttons = document.querySelectorAll("button");
  buttons.forEach((button) => (button.disabled = true));
  setStatus(pending, false);
  try {
    setStatus(await action(), false);
  } catch (error) {
    setStatus(explainHostError(error), true);
  } finally {
    buttons.forEach((button) => (button.disabled = false));
  }
}

function setStatus(text, isError) {
  $("status").textContent = text;
  $("status").classList.toggle("error", isError);
}
