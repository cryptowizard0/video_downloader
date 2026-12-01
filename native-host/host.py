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
   "keep_subs": true | false}           # optional; full mode keeps the .srt files
  {"type": "status"}
  {"type": "cancel", "id": JOB_ID}
  {"type": "reveal", "id": JOB_ID}      # show the result in Finder
  {"type": "open_folder"}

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
        return time.time() - job.get("created", 0) > 15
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

    job_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True)
    job = {
        "id": job_id,
        "url": url,
        "mode": mode,
        # Only the full flow deletes the .srt files, so only it can keep them.
        "keep_subs": keep_subs and mode == "full",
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

    with open(job_dir / "worker.err", "ab") as worker_err:
        worker = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--run-job", str(job_dir)],
            cwd=str(job_dir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=worker_err,
            start_new_session=True,  # own process group: survives this host exiting
            close_fds=True,
        )
    (job_dir / "pid").write_text(str(worker.pid))
    prune_jobs()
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


def run_job(job_dir):
    job_dir = Path(job_dir)
    job = read_job(job_dir)
    try:
        download(job_dir, job)
    except Exception as exc:  # record crashes so the job doesn't sit at "running"
        job.update(status="failed", stage="失败", error=short_error(f"下载程序出错：{exc}"), finished=time.time())
        write_job(job_dir, job)
        raise


def download(job_dir, job):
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


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--run-job":
        run_job(sys.argv[2])
    else:
        serve()
