#!/usr/bin/env python3
"""Model path: write an article from tidied subtitle text with the user's own model.

The model is any OpenAI-compatible /chat/completions endpoint. Its settings live
in llm.json in the native host's state folder (see docs/adr/0001), and the
environment variables VIDEO_DOWNLOADER_LLM_BASE_URL / _API_KEY / _MODEL override
them. The system prompt is references/article.md, the same spec the agent path
follows.

usage:
  llm_article.py write [--lang zh|en] [--source-url URL] [--json] <subtitle text file>
      Write <video folder>/<title>.article.md from a file made by subtitle-text.sh.
      Prints the article path last (with --json: a JSON line with the path, token
      usage and warnings). Warnings start with "警告：" on stderr.
  llm_article.py test              Send one tiny request with the current settings.
  llm_article.py models            List the models the endpoint offers.
  llm_article.py config [--base-url URL] [--model NAME] [--api-key-stdin]
                        [--max-tokens N] [--max-chars N]
      Save settings; with no options, print them (the key only as its last 4 characters).
"""
# Keep annotations lazy so `int | None` works on macOS's built-in Python 3.9.
from __future__ import annotations

import argparse
import json
import math
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from subtitle_text import read_subtitle_text  # noqa: E402

SPEC_FILE = SCRIPT_DIR.parent / "references" / "article.md"

if sys.platform == "darwin":
    _default_state = Path.home() / "Library" / "Application Support" / "video-downloader"
else:
    _default_state = Path.home() / ".local" / "state" / "video-downloader"
# VD_STATE_DIR exists for tests and matches native-host/host.py.
STATE_DIR = Path(os.environ.get("VD_STATE_DIR", _default_state))
SETTINGS_FILE = STATE_DIR / "llm.json"

DEFAULTS = {"base_url": "", "model": "", "api_key": "", "max_tokens": 8192, "max_chars": 100_000}
ENV_NAMES = {
    "base_url": "VIDEO_DOWNLOADER_LLM_BASE_URL",
    "api_key": "VIDEO_DOWNLOADER_LLM_API_KEY",
    "model": "VIDEO_DOWNLOADER_LLM_MODEL",
}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/@+\-]{1,200}$")
KEY_RE = re.compile(r"^[\x21-\x7e]{1,512}$")
REQUEST_TIMEOUT = 600  # seconds; a long article from a slow model can take minutes
NOTES_MAX_TOKENS = 4096
# A reply cut off by max_tokens is sent back for the model to continue, at most this
# many times. Reasoning models count their thinking toward max_tokens too, so a long
# input can leave too little room for the article in one reply.
MAX_CONTINUATIONS = 3
# A reply that used max_tokens up thinking, before writing anything, is asked again
# with 4x the limit, up to this. Larger than most models' output cap; a service that
# refuses the raised limit gets its message shown.
THINKING_MAX_TOKENS = 65536
CONTINUE_PROMPT = (
    "上面的回复因为长度上限在这里断开了。请从断开的地方原样接着写：不要重复已经写过的内容，"
    "不要加任何说明，也不要重新开头；断在半句话中间时，就从那半句接着写。"
)
LANG_NAMES = {"zh": "简体中文", "en": "英文"}
HEADINGS = {
    "zh": ["全文总结", "关键要点", "重点摘录", "深度分析"],
    "en": ["Summary", "Key Points", "Key Quotes", "In-Depth Analysis"],
}
NOTES_PROMPT = """你在为一篇文章做笔记。输入是一个视频字幕的其中一部分，每段以 [mm:ss] 或 [h:mm:ss] 开头。
只输出笔记，用{lang}写，包括：
1. 这部分的要点，按出现顺序，每条带它所在段落开头的时间戳（原样照抄，不要估算）；
2. 出现的具体数字、例子、人名、公司名；
3. 3～6 句值得引用的原话，从输入里一字不改地照抄，用英文直引号括起来，后面写时间戳。"""

CONFIG_HELP = (
    "请在浏览器插件的设置页填写接口地址、模型和密钥，"
    "或设置环境变量 VIDEO_DOWNLOADER_LLM_BASE_URL、VIDEO_DOWNLOADER_LLM_API_KEY、VIDEO_DOWNLOADER_LLM_MODEL。"
)


class LlmError(Exception):
    """A failure to report to the user, in Chinese."""


# ---------- settings ----------

def is_local(base_url: str) -> bool:
    host = urllib.parse.urlsplit(base_url).hostname or ""
    return host in LOCAL_HOSTS


def check_base_url(value) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise LlmError("接口地址不能为空")
    value = value.strip().rstrip("/")
    parts = urllib.parse.urlsplit(value)
    if parts.username or parts.password or parts.query or parts.fragment or not parts.hostname:
        raise LlmError("接口地址格式不对，应该像 https://api.example.com/v1")
    if parts.scheme == "https":
        return value
    if parts.scheme == "http" and parts.hostname in LOCAL_HOSTS:
        return value
    raise LlmError("接口地址必须以 https:// 开头（只有本机地址如 http://localhost 可以用 http）")


def check_model(value) -> str:
    if not isinstance(value, str) or not MODEL_RE.match(value.strip()):
        raise LlmError("模型名只能包含字母、数字和 . _ : / @ + -")
    return value.strip()


def check_api_key(value) -> str:
    if not isinstance(value, str) or not KEY_RE.match(value.strip()):
        raise LlmError("密钥格式不对：不能有空格或中文，最长 512 个字符")
    return value.strip()


def check_int(value, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise LlmError(f"{name} 必须是 {low} 到 {high} 之间的整数")
    return value


def read_settings_file() -> dict:
    try:
        stored = json.loads(SETTINGS_FILE.read_text("utf-8"))
    except FileNotFoundError:
        stored = {}
    except (OSError, ValueError) as exc:
        raise LlmError(f"读不了模型设置文件 {SETTINGS_FILE}：{exc}") from exc
    settings = dict(DEFAULTS)
    settings.update({key: stored[key] for key in DEFAULTS if key in stored})
    return settings


def load_settings() -> dict:
    """Saved settings with environment overrides applied, not yet validated."""
    settings = read_settings_file()
    for key, env in ENV_NAMES.items():
        if os.environ.get(env):
            settings[key] = os.environ[env]
    return settings


def usable_settings() -> dict:
    """Settings ready for a request, or an LlmError saying what is missing."""
    settings = load_settings()
    if not settings["base_url"] or not settings["model"]:
        raise LlmError("还没有配置模型。" + CONFIG_HELP)
    settings["base_url"] = check_base_url(settings["base_url"])
    settings["model"] = check_model(settings["model"])
    if settings["api_key"]:
        settings["api_key"] = check_api_key(settings["api_key"])
    elif not is_local(settings["base_url"]):
        raise LlmError("还没有填写密钥。" + CONFIG_HELP)
    settings["max_tokens"] = check_int(settings["max_tokens"], "max_tokens", 256, 1_000_000)
    settings["max_chars"] = check_int(settings["max_chars"], "单次字幕长度上限", 5_000, 10_000_000)
    return settings


def save_settings(**changes) -> dict:
    """Validate and store the given settings; api_key=None keeps the saved key."""
    settings = read_settings_file()
    if changes.get("base_url") is not None:
        settings["base_url"] = check_base_url(changes["base_url"])
    if changes.get("model") is not None:
        settings["model"] = check_model(changes["model"])
    if changes.get("api_key") is not None:
        settings["api_key"] = check_api_key(changes["api_key"]) if changes["api_key"] else ""
    if changes.get("max_tokens") is not None:
        settings["max_tokens"] = check_int(changes["max_tokens"], "max_tokens", 256, 1_000_000)
    if changes.get("max_chars") is not None:
        settings["max_chars"] = check_int(changes["max_chars"], "单次字幕长度上限", 5_000, 10_000_000)

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    temp = SETTINGS_FILE.with_suffix(".tmp")
    # Owner-only from the moment it exists: it holds the API key.
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(settings, handle, ensure_ascii=False, indent=2)
    os.chmod(temp, 0o600)
    os.replace(temp, SETTINGS_FILE)
    return public_settings(settings)


def public_settings(settings: dict | None = None) -> dict:
    """Settings safe to show: the key only as whether it is set and its last 4 characters."""
    settings = settings if settings is not None else load_settings()
    key = settings.get("api_key") or ""
    return {
        "base_url": settings.get("base_url") or "",
        "model": settings.get("model") or "",
        "key_set": bool(key),
        "key_hint": key[-4:] if len(key) >= 8 else "",
        "max_tokens": settings.get("max_tokens"),
        "max_chars": settings.get("max_chars"),
        "configured": bool(settings.get("base_url") and settings.get("model")
                           and (key or is_local(settings.get("base_url") or ""))),
    }


# ---------- HTTP ----------

def ssl_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    # python.org's macOS installer ships no CA certificates until its "Install
    # Certificates" step runs; fall back to the system's bundle.
    if not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations("/etc/ssl/cert.pem")
    return context


def scrub(text: str, settings: dict) -> str:
    key = settings.get("api_key") or ""
    return text.replace(key, "***") if key else text


def http_json(settings: dict, method: str, path: str, payload: dict | None = None, timeout: float = REQUEST_TIMEOUT) -> dict:
    url = settings["base_url"] + path
    headers = {"Accept": "application/json", "User-Agent": "video-downloader"}
    if settings.get("api_key"):
        headers["Authorization"] = f"Bearer {settings['api_key']}"
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=ssl_context()) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise LlmError(scrub(explain_http_error(exc), settings)) from None
    except urllib.error.URLError as exc:
        raise LlmError(scrub(explain_network_error(exc.reason, settings), settings)) from None
    except TimeoutError:
        raise LlmError(f"模型 {timeout:.0f} 秒内没有回应，请稍后重试或换一个更快的模型") from None
    except OSError as exc:
        raise LlmError(scrub(f"连接 {settings['base_url']} 失败：{exc}", settings)) from None
    try:
        return json.loads(body)
    except ValueError:
        raise LlmError("接口返回的不是 JSON，请检查接口地址（通常以 /v1 结尾）") from None


def server_message(exc: urllib.error.HTTPError) -> str:
    try:
        body = exc.read().decode("utf-8", "replace")
    except OSError:
        return ""
    try:
        error = json.loads(body).get("error")
        if isinstance(error, dict):
            return str(error.get("message") or "")[:300]
        if error:
            return str(error)[:300]
    except (ValueError, AttributeError):
        pass
    return " ".join(body.split())[:300]


def explain_http_error(exc: urllib.error.HTTPError) -> str:
    detail = server_message(exc)
    suffix = f"（服务返回：{detail}）" if detail else ""
    if exc.code in (401, 403):
        return "密钥无效或没有权限，请检查设置页里的密钥" + suffix
    if exc.code == 404:
        return "接口地址或模型名不对（404），接口地址通常以 /v1 结尾" + suffix
    if exc.code == 429:
        return "请求太频繁或额度已用完（429），请稍后再试或检查账户余额" + suffix
    if exc.code >= 500:
        return f"模型服务出错（{exc.code}），请稍后重试" + suffix
    return f"模型服务拒绝了请求（{exc.code}）" + suffix


def explain_network_error(reason, settings: dict) -> str:
    if isinstance(reason, ssl.SSLCertVerificationError):
        return f"无法验证 {settings['base_url']} 的 HTTPS 证书：{reason.verify_message}"
    if isinstance(reason, TimeoutError):
        return "连接模型服务超时，请检查网络或代理"
    if isinstance(reason, ConnectionRefusedError):
        return f"连不上 {settings['base_url']}：对方拒绝连接（本机模型请确认服务已启动）"
    return f"连不上 {settings['base_url']}：{reason}"


def message_text(message: dict, strip: bool = True) -> str:
    content = message.get("content") or ""
    if isinstance(content, list):  # some providers return content parts
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    # Reasoning models served through some gateways put their thinking inline; a
    # reply cut off while thinking has no closing tag.
    content = re.sub(r"<think>.*?(?:</think>|$)", "", str(content), flags=re.S)
    return content.strip() if strip else content


def chat(
    settings: dict, messages: list[dict], max_tokens: int, timeout: float = REQUEST_TIMEOUT, strip: bool = True
) -> tuple[str, dict, str]:
    """One /chat/completions call: (text, usage, finish_reason). strip=False keeps the
    text's edges as sent, so a reply cut off mid-line can be joined to its continuation."""
    payload = {"model": settings["model"], "messages": messages, "max_tokens": max_tokens}
    try:
        reply = http_json(settings, "POST", "/chat/completions", payload, timeout)
    except LlmError as exc:
        # Newer OpenAI models reject max_tokens and want max_completion_tokens.
        if "max_completion_tokens" not in str(exc):
            raise
        payload["max_completion_tokens"] = payload.pop("max_tokens")
        reply = http_json(settings, "POST", "/chat/completions", payload, timeout)
    choices = reply.get("choices") if isinstance(reply, dict) else None
    if not choices or not isinstance(choices[0], dict):
        raise LlmError("模型没有返回内容：" + scrub(json.dumps(reply, ensure_ascii=False)[:200], settings))
    usage = reply.get("usage") or {}
    tokens = {
        "input": int(usage.get("prompt_tokens") or 0),
        "output": int(usage.get("completion_tokens") or 0),
    }
    message = choices[0].get("message") or {}
    return message_text(message, strip), tokens, str(choices[0].get("finish_reason") or "")


# ---------- writing the article ----------

def progress(text: str) -> None:
    print(f"进度：{text}", file=sys.stderr, flush=True)


def input_header(meta: dict, lang: str, source_url: str | None) -> list[str]:
    # The video's folder stays local: it can contain the user's name.
    lines = [f"# {meta.get('标题', '')}", ""]
    for name in ("时长", "字幕语言"):
        if meta.get(name):
            lines.append(f"- {name}：{meta[name]}")
    lines.append(f"- 文章语言：{LANG_NAMES[lang]}")
    if source_url:
        lines.append(f"- 视频链接：{source_url}")
    lines.append("")
    return lines


def paragraph_lines(paragraphs: list[tuple[str, str]]) -> list[str]:
    return [f"[{stamp}] {text}\n" for stamp, text in paragraphs]


def split_evenly(paragraphs: list[tuple[str, str]], max_chars: int) -> list[list[tuple[str, str]]]:
    sizes = [len(stamp) + len(text) + 4 for stamp, text in paragraphs]
    total = sum(sizes)
    if total <= max_chars:
        return [paragraphs]
    target = total / math.ceil(total / max_chars)
    chunks: list[list[tuple[str, str]]] = [[]]
    filled = 0
    for paragraph, size in zip(paragraphs, sizes):
        # Close a chunk once it reaches its share, or before it would pass the limit.
        if chunks[-1] and (filled >= target or filled + size > max_chars):
            chunks.append([])
            filled = 0
        chunks[-1].append(paragraph)
        filled += size
    return chunks


def join_continuation(text: str, piece: str) -> str:
    """Append a continuation to a reply that was cut off, without doubling the seam."""
    if not text:
        return piece
    piece = re.sub(r"^\s*```(?:markdown|md)?[ \t]*\n", "", piece)  # it may reopen a code block
    head = piece.lstrip()
    # Models sometimes start by repeating the last words they wrote.
    for size in range(min(300, len(text), len(head)), 3, -1):
        if text.endswith(head[:size]):
            return text + head[size:]
    # A new heading, list item, quote, or table row needs its own line.
    if not text.endswith("\n") and not piece.startswith("\n") and re.match(r"(#{1,6} |> |\d+\. |[-*] |\|)", head):
        return text + ("\n\n" if head.startswith("#") else "\n") + head
    return text + piece


def clean_article(text: str) -> str:
    text = text.strip()
    fenced = re.match(r"^```(?:markdown|md)?\s*\n(.*)\n```$", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    start = re.search(r"^# ", text, re.M)
    if start:
        text = text[start.start():]  # drop any preamble before the title
    return text + "\n"


def normalize(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip()


WORD_RE = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]")


FILLERS = {"um", "umm", "uh", "er", "erm", "ah", "hmm", "mm"}


def words(text: str) -> list[str]:
    """Lowercase words without punctuation or spoken fillers (um, uh, "you know");
    each Chinese character counts as a word."""
    found = [word for word in WORD_RE.findall(normalize(text).lower().replace("'", "")) if word not in FILLERS]
    kept: list[str] = []
    for word in found:
        if word == "know" and kept and kept[-1] == "you":
            kept.pop()
        else:
            kept.append(word)
    return kept


def quote_in_source(quote: list[str], source: list[str], positions: dict[str, list[int]]) -> bool:
    """Whether the quote's words appear in order in the subtitles. A few subtitle words
    may be missing from the quote, because models drop fillers (um, like), stutters,
    and false starts: up to a fifth of the quote's length, at least 2."""
    if not quote:
        return True
    budget = max(2, len(quote) // 5)
    for start in positions.get(quote[0], ()):
        pos, skipped, matched = start + 1, 0, True
        for word in quote[1:]:
            while pos < len(source) and source[pos] != word and skipped <= budget:
                pos += 1
                skipped += 1
            if pos >= len(source) or skipped > budget:
                matched = False
                break
            pos += 1
        if matched:
            return True
    return False


def check_article(article: str, lang: str, paragraphs: list[tuple[str, str]]) -> list[str]:
    warnings = []
    headings = set(re.findall(r"^##\s+(.+?)\s*$", article, re.M))
    missing = [name for name in HEADINGS[lang] if name not in headings]
    if missing:
        warnings.append("文章缺少这些小节：" + "、".join(missing))

    stamps = {stamp for stamp, _ in paragraphs}
    cited = set(re.findall(r"\[(\d{1,2}:\d{2}(?::\d{2})?)\]", article))
    unknown = sorted(cited - stamps)
    if unknown:
        warnings.append("这些时间戳在字幕里找不到：" + "、".join(unknown))

    source = words(" ".join(text for _, text in paragraphs))
    positions: dict[str, list[int]] = {}
    for index, word in enumerate(source):
        positions.setdefault(word, []).append(index)
    bad_quotes = []
    for line in article.splitlines():
        # Originals are in straight quotes; translations are not checked.
        match = re.match(r'^>\s*"(.+)"', line)
        if not match:
            continue
        quote = match.group(1)
        parts = [part for part in re.split(r"\.\.\.|…", quote) if part.strip()]
        if not all(quote_in_source(words(part), source, positions) for part in parts):
            bad_quotes.append(quote if len(quote) <= 40 else quote[:39] + "…")
    if bad_quotes:
        warnings.append("这些摘录和字幕原文对不上：" + "；".join(bad_quotes))
    return warnings


def write_article(text_file: Path, lang: str, source_url: str | None, output: Path | None = None) -> dict:
    settings = usable_settings()
    meta, paragraphs = read_subtitle_text(text_file)
    if not paragraphs:
        raise LlmError(f"{text_file} 里没有字幕内容")
    if output is None:
        if not meta.get("视频目录") or not meta.get("标题"):
            raise LlmError(f"{text_file} 开头没有视频目录和标题，不知道文章存到哪里")
        output = Path(meta["视频目录"]) / f"{meta['标题']}.article.md"

    spec = SPEC_FILE.read_text("utf-8")
    header = input_header(meta, lang, source_url)
    usage = {"input": 0, "output": 0, "calls": 0}

    def reply(messages: list[dict], limit: int, what: str) -> tuple[str, str, int]:
        """One chat call: (text, finish_reason, limit used). A reply that spent the
        whole limit thinking and wrote nothing is asked again with a higher limit:
        continuing cannot help there, since the thinking itself is not sent back."""
        first = limit
        while True:
            try:
                piece, tokens, finish = chat(settings, messages, limit, strip=False)
            except LlmError as exc:
                if limit == first:
                    raise
                # Often the service refusing a limit above the model's own output cap.
                raise LlmError(
                    f"模型的思考过程就用完了输出上限 {first} tokens，{what}还没开始写；"
                    f"把上限调到 {limit} 重试时失败：{exc}。请换一个不带思考的模型。"
                ) from None
            usage["input"] += tokens["input"]
            usage["output"] += tokens["output"]
            usage["calls"] += 1
            if finish != "length" or piece.strip():
                return piece, finish, limit
            if limit >= THINKING_MAX_TOKENS:
                raised_note = f"（已从 {first} 自动调大）" if limit != first else ""
                raise LlmError(
                    f"模型的思考过程就用完了输出上限 {limit} tokens{raised_note}，{what}还没开始写。"
                    "请换一个不带思考的模型，或在设置页的高级选项里把 max_tokens 调得更大。"
                )
            raised = min(limit * 4, THINKING_MAX_TOKENS)
            progress(f"模型思考用完了 {limit} tokens 还没开始写{what}，上限调到 {raised} 重试")
            limit = raised

    def call(system: str, user: str, max_tokens: int, what: str) -> str:
        """One reply, written in batches: a reply cut off by max_tokens is continued."""
        prompt = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        messages = prompt
        text = ""
        for batch in range(1, MAX_CONTINUATIONS + 2):
            if batch > 1:
                progress(f"{what}较长，接着写第 {batch} 批")
            piece, finish, max_tokens = reply(messages, max_tokens, what)
            text = join_continuation(text, piece)
            if finish != "length":
                break
            # The prompt stays the same, so providers with prompt caching reuse it.
            messages = prompt + [
                {"role": "assistant", "content": text},
                {"role": "user", "content": CONTINUE_PROMPT},
            ]
        else:
            raise LlmError(
                f"{what}太长，分 {MAX_CONTINUATIONS + 1} 批（每批上限 {max_tokens} tokens）还没写完。"
                "请在设置页的高级选项里调大 max_tokens，或换一个输出上限更高的模型。"
            )
        text = text.strip()
        if not text:
            raise LlmError(f"模型在{what}时返回了空内容")
        return text

    chunks = split_evenly(paragraphs, settings["max_chars"])
    if len(chunks) == 1:
        progress(f"生成文章（字幕 {sum(len(t) for _, t in paragraphs)} 字符，一次生成）")
        body = paragraph_lines(paragraphs)
    else:
        notes = []
        notes_prompt = NOTES_PROMPT.format(lang=LANG_NAMES[lang])
        for index, chunk in enumerate(chunks, start=1):
            progress(f"做笔记 {index}/{len(chunks)}")
            user = "\n".join(header + paragraph_lines(chunk))
            note = call(notes_prompt, user, min(settings["max_tokens"], NOTES_MAX_TOKENS), f"第 {index} 段笔记")
            notes.append(f"### 第 {index} 段（[{chunk[0][0]}] 起）\n\n{note}\n")
        progress("用笔记生成文章")
        body = ["视频较长，以下是按时间顺序的分段笔记，时间戳和原话都照抄自字幕：", ""] + notes
    article = clean_article(call(spec, "\n".join(header + body), settings["max_tokens"], "文章"))

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(article, encoding="utf-8")
    return {
        "article": str(output),
        "input_tokens": usage["input"],
        "output_tokens": usage["output"],
        "calls": usage["calls"],
        "warnings": check_article(article, lang, paragraphs),
    }


def test_connection() -> dict:
    settings = usable_settings()
    text, tokens, _ = chat(settings, [{"role": "user", "content": "Reply with OK."}], 64, timeout=60)
    return {"model": settings["model"], "reply": text[:80], "input_tokens": tokens["input"], "output_tokens": tokens["output"]}


def list_models() -> list[str]:
    settings = load_settings()
    if not settings["base_url"]:
        raise LlmError("请先填写接口地址")
    settings["base_url"] = check_base_url(settings["base_url"])
    reply = http_json(settings, "GET", "/models", timeout=30)
    data = reply.get("data") if isinstance(reply, dict) else None
    if not isinstance(data, list):
        raise LlmError("这个接口不提供模型列表，请手动填写模型名")
    return sorted({str(item["id"]) for item in data if isinstance(item, dict) and item.get("id")})


# ---------- command line ----------

def main() -> int:
    parser = argparse.ArgumentParser(description="Write an article from subtitles with your own model.")
    commands = parser.add_subparsers(dest="command", required=True)
    write = commands.add_parser("write")
    write.add_argument("--lang", choices=sorted(LANG_NAMES), default="zh")
    write.add_argument("--source-url")
    write.add_argument("--output", type=Path, help="article path (default: <video folder>/<title>.article.md)")
    write.add_argument("--json", action="store_true", help="print a JSON line with the path, usage and warnings last")
    write.add_argument("text_file", type=Path)
    commands.add_parser("test")
    commands.add_parser("models")
    config = commands.add_parser("config")
    config.add_argument("--base-url")
    config.add_argument("--model")
    config.add_argument("--api-key-stdin", action="store_true", help="read the API key from standard input")
    config.add_argument("--max-tokens", type=int)
    config.add_argument("--max-chars", type=int)
    args = parser.parse_args()

    try:
        if args.command == "write":
            result = write_article(args.text_file, args.lang, args.source_url, args.output)
            for warning in result["warnings"]:
                print(f"警告：{warning}", file=sys.stderr)
            print(
                f"用量：输入 {result['input_tokens']} tokens，输出 {result['output_tokens']} tokens，"
                f"调用 {result['calls']} 次",
                file=sys.stderr,
            )
            print(json.dumps(result, ensure_ascii=False) if args.json else result["article"])
        elif args.command == "test":
            result = test_connection()
            print(f"连接正常：{result['model']} 回复 {result['reply']!r}")
        elif args.command == "models":
            print("\n".join(list_models()))
        else:
            api_key = sys.stdin.readline().strip() if args.api_key_stdin else None
            if any(value is not None for value in (args.base_url, args.model, api_key, args.max_tokens, args.max_chars)):
                shown = save_settings(
                    base_url=args.base_url, model=args.model, api_key=api_key,
                    max_tokens=args.max_tokens, max_chars=args.max_chars,
                )
            else:
                shown = public_settings()
            print(json.dumps(shown, ensure_ascii=False, indent=2))
    except LlmError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
