#!/usr/bin/env python3
"""Native messaging host for the Video Downloader Chrome extension.

Chrome starts this program on demand (through host.sh) for each request, and it
exits as soon as the request is answered; nothing stays resident. A download
runs in a detached worker (`host.py --run-job JOB_DIR`) that calls the skill
scripts and records progress in JOB_DIR/job.json, so it keeps going after the
popup closes, the extension sleeps, or Chrome quits.

Requests (JSON, via Chrome's length-prefixed stdio protocol):
  {"type": "ping"}
  {"type": "start", "url": "https://...", "mode": "full" | "video" | "subs",
   "keep_subs": true | false,           # optional; full mode keeps the .srt files
   "summarize": true | false,           # optional; full/subs mode then writes an article
   "article_lang": "zh" | "en"}         # optional; the article's language (default zh)
  {"type": "status"}
  {"type": "cancel", "id": JOB_ID}
  {"type": "reveal", "id": JOB_ID,      # show the result in Finder,
   "target": "article"}                 # or open the job's article
  {"type": "summarize", "id": JOB_ID, "article_lang": "zh" | "en"}
                                        # (re)write the article of a finished job
  {"type": "open_folder"}
  {"type": "get_llm_config"}            # model settings; the key only as its last 4 characters
  {"type": "set_llm_config", "base_url": ..., "model": ..., "api_key": ...,
   "max_tokens": N, "max_chars": N}     # every field optional; a missing api_key keeps the saved one
  {"type": "test_llm"}                  # one tiny request with the saved settings
  {"type": "list_models"}               # the models the endpoint offers

Articles go through the skill's summarize.sh, which calls the model the user
configured (llm.json in STATE_DIR, written only through set_llm_config). The key
is never sent back to the extension or written to job files.

Optional settings in STATE_DIR/config.json:
  {"output_dir": "~/Downloads/video-downloader", "cookies_browser": "chrome"}
"""

import json
import os
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import time
import uuid
from collections import deque
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
# VD_SCRIPTS_DIR / VD_STATE_DIR exist for tests; Chrome never sets them.
SCRIPTS_DIR = Path(os.environ.get("VD_SCRIPTS_DIR", REPO_ROOT / "skills" / "video-downloader" / "scripts"))
if sys.platform == "darwin":
    _default_state = Path.home() / "Library" / "Application Support" / "video-downloader"
else:
    _default_state = Path.home() / ".local" / "state" / "video-downloader"
STATE_DIR = Path(os.environ.get("VD_STATE_DIR", _default_state))
JOBS_DIR = STATE_DIR / "jobs"
CONFIG_FILE = STATE_DIR / "config.json"

DEFAULT_CONFIG = {
    "output_dir": str(Path.home() / "Downloads" / "video-downloader"),
    "cookies_browser": "chrome",
}
MODES = {
    "full": "download-youtube-with-subs.sh",  # video + bilingual subtitles + [subbed].mp4
    "video": "download-video.sh",
    "subs": "download-youtube-subs.sh",
}
# Modes whose downloads have subtitles, so an article can be written from them.
ARTICLE_MODES = {"full", "subs"}
ARTICLE_LANGS = {"zh", "en"}
NOT_CONFIGURED = "还没有配置模型，请先在插件的设置页填写接口地址、模型和密钥"
# The scripts exit with this when the link is a playlist or channel (list_link_exit in common.sh).
LIST_LINK_EXIT = 3
FINISHED = {"done", "failed", "cancelled"}
MAX_JOBS_KEPT = 50
MAX_URL_LENGTH = 4096
MAX_ERROR_LENGTH = 300
URL_RE = re.compile(r"^https?://\S+$")
JOB_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")
PROGRESS_RE = re.compile(r"\[download\]\s+([0-9.]+)%")
DESTINATION_RE = re.compile(r"(?:Destination: |Merging formats into \")(.+?)\"?$")


# ---------- Chrome native messaging protocol ----------

def read_message():
    header = sys.stdin.buffer.read(4)
    if len(header) < 4:
        return None
    (length,) = struct.unpack("<I", header)
    return json.loads(sys.stdin.buffer.read(length).decode("utf-8"))


def send_message(message):
    data = json.dumps(message, ensure_ascii=False).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(data)) + data)
    sys.stdout.buffer.flush()


# ---------- config and job files ----------

def load_config():
    config = dict(DEFAULT_CONFIG)
    try:
        config.update(json.loads(CONFIG_FILE.read_text("utf-8")))
    except FileNotFoundError:
        pass
    config["output_dir"] = str(Path(config["output_dir"]).expanduser())
    return config


def read_job(job_dir):
    return json.loads((job_dir / "job.json").read_text("utf-8"))


def write_job(job_dir, job):
    job["updated"] = time.time()
    tmp = job_dir / "job.json.tmp"
    tmp.write_text(json.dumps(job, ensure_ascii=False), "utf-8")
    os.replace(tmp, job_dir / "job.json")


def job_dir_for(job_id):
    if not isinstance(job_id, str) or not JOB_ID_RE.match(job_id):
        raise ValueError("invalid job id")
    job_dir = JOBS_DIR / job_id
    if not (job_dir / "job.json").is_file():
        raise ValueError("job not found")
    return job_dir


def worker_pid(job_dir):
    """The worker's pid lives in its own file so the host never rewrites job.json mid-run."""
    try:
        return int((job_dir / "pid").read_text().strip())
    except (OSError, ValueError):
        return None


def pid_alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def worker_gone(job_dir, job):
    pid = worker_pid(job_dir)
    if pid is None:
        # Just created; the host writes the pid file right after spawning the worker.
        return time.time() - job.get("started", job.get("created", 0)) > 15
    return not pid_alive(pid)


def list_jobs():
    jobs = []
    if not JOBS_DIR.is_dir():
        return jobs
    for job_dir in sorted(JOBS_DIR.iterdir(), reverse=True):
        try:
            job = read_job(job_dir)
        except (OSError, ValueError):
            continue
        if job.get("status") not in FINISHED and worker_gone(job_dir, job):
            # Re-read in case the worker finished between the two reads.
            job = read_job(job_dir)
            if job.get("status") not in FINISHED:
                if (job.get("article") or {}).get("status") == "running":
                    # The video was already downloaded; only the article was lost.
                    job.update(status="done", stage="完成", finished=time.time(),
                               article={"status": "failed", "error": "生成文章的进程意外退出"})
                else:
                    job.update(status="failed", stage="失败", error="下载进程意外退出", finished=time.time())
                write_job(job_dir, job)
        jobs.append(job)
    return jobs


def prune_jobs():
    if not JOBS_DIR.is_dir():
        return
    job_dirs = sorted(JOBS_DIR.iterdir(), reverse=True)
    for job_dir in job_dirs[MAX_JOBS_KEPT:]:
        try:
            if read_job(job_dir).get("status") in FINISHED:
                shutil.rmtree(job_dir)
        except (OSError, ValueError):
            pass


def open_in_finder(path, reveal):
    if os.environ.get("VD_NO_OPEN"):
        return
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", path] if reveal else ["open", path], check=False)
    else:
        subprocess.run(["xdg-open", str(Path(path).parent) if reveal else path], check=False)


def llm():
    """The model path's module in the skill scripts: settings, connection test, model list."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import llm_article

    return llm_article


def video_folder(job):
    """The folder a finished job's files are in, where its article goes."""
    if job.get("result_path"):
        return Path(job["result_path"]).parent
    if job.get("title"):
        return Path(load_config()["output_dir"]) / job["title"]
    return None


def spawn_worker(job_dir, flag):
    with open(job_dir / "worker.err", "ab") as worker_err:
        worker = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), flag, str(job_dir)],
            cwd=str(job_dir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=worker_err,
            start_new_session=True,  # own process group: survives this host exiting
            close_fds=True,
        )
    (job_dir / "pid").write_text(str(worker.pid))


def check_article_lang(value):
    if value not in ARTICLE_LANGS:
        raise ValueError("article_lang must be zh or en")
    return value


# ---------- request handlers ----------

def handle_start(message):
    url = message.get("url")
    mode = message.get("mode")
    if not isinstance(url, str) or len(url) > MAX_URL_LENGTH or not URL_RE.match(url):
        raise ValueError("只支持 http/https 网址")
    if mode not in MODES:
        raise ValueError("unknown mode")
    keep_subs = message.get("keep_subs", False)
    if not isinstance(keep_subs, bool):
        raise ValueError("keep_subs must be true or false")
    summarize = message.get("summarize", False)
    if not isinstance(summarize, bool):
        raise ValueError("summarize must be true or false")
    article_lang = check_article_lang(message.get("article_lang", "zh"))
    summarize = summarize and mode in ARTICLE_MODES
    if summarize and not llm().public_settings()["configured"]:
        raise ValueError(NOT_CONFIGURED)

    job_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True)
    job = {
        "id": job_id,
        "url": url,
        "mode": mode,
        # Only the full flow deletes the .srt files, so only it can keep them.
        "keep_subs": keep_subs and mode == "full",
        "summarize": summarize,
        "article_lang": article_lang,
        "article": None,  # {"status": "running" | "done" | "failed" | "cancelled", ...}
        "status": "queued",
        "stage": "准备中",
        "percent": None,
        "title": None,
        "result_path": None,
        "error": None,
        "created": time.time(),
        "finished": None,
    }
    write_job(job_dir, job)  # Written before the worker exists; from here on only the worker writes it.
    spawn_worker(job_dir, "--run-job")
    prune_jobs()
    return {"ok": True, "job": job}


def handle_summarize(message):
    job_dir = job_dir_for(message.get("id"))
    job = read_job(job_dir)
    article_lang = check_article_lang(message.get("article_lang", job.get("article_lang") or "zh"))
    if job.get("status") != "done":
        raise ValueError("只能给已完成的任务生成文章")
    if job.get("mode") not in ARTICLE_MODES:
        raise ValueError("「只要视频」的任务没有字幕，不能生成文章")
    folder = video_folder(job)
    if folder is None or not folder.is_dir():
        raise ValueError("找不到这个视频的文件夹，可能已被移动或删除")
    if pid_alive(worker_pid(job_dir)):
        raise ValueError("这个任务还在运行")
    if not llm().public_settings()["configured"]:
        raise ValueError(NOT_CONFIGURED)
    job.update(status="running", stage="生成文章", percent=None, summarize=True, article_lang=article_lang,
               article={"status": "running"}, error=None, finished=None, started=time.time())
    write_job(job_dir, job)  # As in handle_start: the worker writes it from here on.
    spawn_worker(job_dir, "--run-article")
    return {"ok": True, "job": job}


def handle_cancel(message):
    job_dir = job_dir_for(message.get("id"))
    job = read_job(job_dir)
    if job.get("status") in FINISHED:
        return {"ok": True, "job": job}
    pid = worker_pid(job_dir)
    if pid_alive(pid):
        try:
            os.killpg(pid, signal.SIGTERM)  # worker, script, yt-dlp and ffmpeg share this group
        except ProcessLookupError:
            pass
    return {"ok": True}


def handle_reveal(message):
    job = read_job(job_dir_for(message.get("id")))
    if message.get("target") == "article":
        path = (job.get("article") or {}).get("path")
        if not path or not Path(path).is_file():
            raise ValueError("找不到这篇文章，可能已被移动或删除")
        open_in_finder(path, reveal=False)  # opens it in the default Markdown app
        return {"ok": True, "path": path}
    result = job.get("result_path")
    if result and Path(result).exists():
        open_in_finder(result, reveal=True)
        return {"ok": True, "path": result}
    folder = load_config()["output_dir"]
    if job.get("title") and (Path(folder) / job["title"]).is_dir():
        folder = str(Path(folder) / job["title"])
    open_in_finder(folder, reveal=False)
    return {"ok": True, "path": folder}


def handle(message):
    kind = message.get("type") if isinstance(message, dict) else None
    if kind == "ping":
        config = load_config()
        return {
            "ok": True,
            "output_dir": config["output_dir"],
            "scripts_found": (SCRIPTS_DIR / MODES["video"]).is_file(),
        }
    if kind == "start":
        return handle_start(message)
    if kind == "status":
        return {"ok": True, "jobs": list_jobs()[:20], "output_dir": load_config()["output_dir"]}
    if kind == "cancel":
        return handle_cancel(message)
    if kind == "reveal":
        return handle_reveal(message)
    if kind == "summarize":
        return handle_summarize(message)
    if kind == "get_llm_config":
        return {"ok": True, "config": llm().public_settings()}
    if kind == "set_llm_config":
        fields = {name: message.get(name) for name in ("base_url", "model", "api_key", "max_tokens", "max_chars")}
        return {"ok": True, "config": llm().save_settings(**fields)}
    if kind == "test_llm":
        return {"ok": True, **llm().test_connection()}
    if kind == "list_models":
        return {"ok": True, "models": llm().list_models()}
    if kind == "open_folder":
        folder = load_config()["output_dir"]
        Path(folder).mkdir(parents=True, exist_ok=True)
        open_in_finder(folder, reveal=False)
        return {"ok": True, "path": folder}
    raise ValueError(f"unknown request type: {kind!r}")


def serve():
    while True:
        message = read_message()
        if message is None:
            return
        try:
            reply = handle(message)
        except Exception as exc:  # report every failure to the extension instead of dying silently
            reply = {"ok": False, "error": str(exc)}
        send_message(reply)


# ---------- download worker ----------

def stage_for(line):
    if "Extracting cookies" in line:
        return "读取 Chrome cookies"
    if line.startswith("[download] Destination:"):
        return "下载中"
    if line.startswith("[Merger]"):
        return "合并音视频"
    if "subtitles" in line and line.startswith("[info]"):
        return "下载字幕"
    if line.startswith("[SubtitlesConvertor]"):
        return "转换字幕"
    if line.startswith("ffmpeg version"):
        return "内嵌字幕"
    if line.startswith("[youtube]") or line.startswith("[info]"):
        return "解析视频信息"
    return None


def title_from_path(path, output_dir):
    try:
        relative = Path(path).resolve().relative_to(Path(output_dir).resolve())
    except ValueError:
        return None
    return relative.parts[0] if len(relative.parts) > 1 else Path(path).stem


def is_file(text):
    """True if an output line names an existing file. Lines can be any text, even
    longer than the OS allows for a path, which makes Path.is_file() raise."""
    try:
        return Path(text).is_file()
    except (OSError, ValueError):
        return False


def short_error(text):
    """The popup shows errors inline; the full output stays in log.txt."""
    text = " ".join(text.split())
    return text if len(text) <= MAX_ERROR_LENGTH else text[: MAX_ERROR_LENGTH - 1] + "…"


def run_job(job_dir, article_only=False):
    job_dir = Path(job_dir)
    job = read_job(job_dir)
    try:
        if article_only or download(job_dir, job):
            write_article(job_dir, job)
    except Exception as exc:  # record crashes so the job doesn't sit at "running"
        if (job.get("article") or {}).get("status") == "running":
            job.update(status="done", stage="完成", finished=time.time(),
                       article={"status": "failed", "error": short_error(f"生成文章出错：{exc}")})
        else:
            job.update(status="failed", stage="失败", error=short_error(f"下载程序出错：{exc}"), finished=time.time())
        write_job(job_dir, job)
        raise


def download(job_dir, job):
    """Run the download script; True when an article should be written next."""
    config = load_config()
    output_dir = config["output_dir"]
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    files_list = job_dir / "files.txt"

    command = [str(SCRIPTS_DIR / MODES[job["mode"]]), "--newline"]
    if config.get("cookies_browser"):
        command += ["--cookies-from-browser", config["cookies_browser"]]
    if job["mode"] in ("full", "video"):
        command += ["--print-to-file", "after_move:filepath", str(files_list)]
    if job["mode"] == "full" and job.get("keep_subs") is True:
        command.append("--keep-subs")  # a flag of the script, not of yt-dlp
    command.append(job["url"])

    env = dict(os.environ, VIDEO_DOWNLOADER_OUTPUT=output_dir)
    cancelled = False

    def on_sigterm(_signum, _frame):
        nonlocal cancelled
        cancelled = True

    signal.signal(signal.SIGTERM, on_sigterm)

    job.update(status="running", stage="准备中")
    write_job(job_dir, job)

    process = subprocess.Popen(
        command,
        cwd=output_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    recent = deque(maxlen=30)
    pending = b""
    last_save = 0.0
    dirty = False
    output = process.stdout.fileno()
    with open(job_dir / "log.txt", "ab") as log:
        while True:
            # Wake up at least every 0.5 s so the latest state is saved even
            # when the script goes quiet (cookie extraction, merging, muxing).
            ready, _, _ = select.select([output], [], [], 0.5)
            if not ready:
                if dirty:
                    write_job(job_dir, job)
                    last_save, dirty = time.time(), False
                continue
            chunk = os.read(output, 65536)
            if not chunk:
                break
            dirty = True
            log.write(chunk)
            pending += chunk
            *lines, pending = re.split(rb"[\r\n]", pending)
            for raw in lines:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                recent.append(line)
                match = PROGRESS_RE.search(line)
                if match:
                    job["percent"] = float(match.group(1))
                stage = stage_for(line)
                if stage:
                    job["stage"] = stage
                    if stage != "下载中":
                        job["percent"] = None  # percentages only mean something while downloading
                destination = DESTINATION_RE.search(line)
                if destination:
                    title = title_from_path(destination.group(1), output_dir)
                    if title:
                        job["title"] = title
            if time.time() - last_save > 0.5:
                write_job(job_dir, job)
                last_save, dirty = time.time(), False
    if pending.strip():
        recent.append(pending.decode("utf-8", "replace").strip())
    return_code = process.wait()

    result = None
    if recent and is_file(recent[-1]):
        result = recent[-1]  # the subtitle scripts print their result path last
    elif files_list.is_file():
        paths = [p for p in files_list.read_text("utf-8").splitlines() if p.strip()]
        if paths and is_file(paths[-1]):
            result = paths[-1]
    if result:
        job["result_path"] = result
        job["title"] = title_from_path(result, output_dir) or job.get("title")

    if cancelled:
        job.update(status="cancelled", stage="已取消")
    elif return_code == 0 and job.get("summarize"):
        # Still running: write_article() finishes the job.
        job.update(stage="生成文章", percent=None, article={"status": "running"})
        write_job(job_dir, job)
        return True
    elif return_code == 0:
        job.update(status="done", stage="完成", percent=100.0)
    elif return_code == LIST_LINK_EXIT:
        error = "这是播放列表或频道的链接，一次只能下载一个视频。请打开其中一个视频再下载。"
        job.update(status="failed", stage="失败", error=error)
    else:
        # yt-dlp errors start with "ERROR:"; the skill scripts print their own message last.
        errors = [line for line in recent if line.startswith("ERROR")] or list(recent) or ["未知错误"]
        job.update(status="failed", stage="失败", error=short_error(errors[-1]))
    job["finished"] = time.time()
    write_job(job_dir, job)
    return False


def write_article(job_dir, job):
    """Write the job's article with summarize.sh, then finish the job as done.
    The video is already downloaded, so a failed or cancelled article only shows
    up in job["article"]; the job itself still counts as done."""
    config = load_config()
    cancelled = False

    def on_sigterm(_signum, _frame):
        nonlocal cancelled
        cancelled = True

    signal.signal(signal.SIGTERM, on_sigterm)
    job.update(status="running", stage="生成文章", percent=None, article={"status": "running"})
    write_job(job_dir, job)

    folder = video_folder(job)
    if folder is None or not folder.is_dir():
        job.update(status="done", stage="完成", finished=time.time(),
                   article={"status": "failed", "error": "找不到视频文件夹"})
        write_job(job_dir, job)
        return

    command = [
        str(SCRIPTS_DIR / "summarize.sh"),
        "--lang", job.get("article_lang") or "zh",
        "--json",
        "--source-url", job["url"],
        str(folder),
    ]
    process = subprocess.Popen(
        command,
        cwd=str(folder),
        env=dict(os.environ, VIDEO_DOWNLOADER_OUTPUT=config["output_dir"]),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    result = None
    errors = []
    last = ""
    with open(job_dir / "log.txt", "ab") as log:
        for raw in process.stdout:
            log.write(raw)
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            last = line
            if line.startswith("进度："):
                job["stage"] = "生成文章：" + line[len("进度："):]
                write_job(job_dir, job)
            elif line.startswith("错误："):
                errors.append(line[len("错误："):])
            elif line.startswith("{"):
                try:
                    result = json.loads(line)
                except ValueError:
                    pass
    return_code = process.wait()

    if cancelled:
        article = {"status": "cancelled"}
    elif return_code == 0 and isinstance(result, dict) and result.get("article"):
        article = {
            "status": "done",
            "path": result["article"],
            "warnings": [short_error(w) for w in result.get("warnings") or []],
            "input_tokens": result.get("input_tokens", 0),
            "output_tokens": result.get("output_tokens", 0),
        }
    else:
        article = {"status": "failed", "error": short_error(errors[-1] if errors else last or "未知错误")}
    job.update(status="done", stage="完成", percent=100.0, article=article, finished=time.time())
    write_job(job_dir, job)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("--run-job", "--run-article"):
        run_job(sys.argv[2], article_only=sys.argv[1] == "--run-article")
    else:
        serve()
