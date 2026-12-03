# AGENTS.md - Project Orchestration & Guidelines

This document serves as the primary guidance for AI agents (Build, Plan, Sisyphus, etc.) operating within the `video_downloader` repository. 

## Project Overview
A lightweight video downloading utility built around `yt-dlp`, packaged as one agent skill (`skills/video-downloader/`) that Claude Code, Codex, and other `SKILL.md`-aware agents can use to download videos from platforms like YouTube, Bilibili, and Twitter into `~/Downloads/video-downloader/`.

## 1. Development Workflow & Commands

### Infrastructure
- **Core Tool**: `yt-dlp`, resolved by `skills/video-downloader/scripts/common.sh` in this order: `$YT_DLP` → `yt-dlp` on `PATH` → `skills/video-downloader/bin/yt-dlp` (downloaded from the official GitHub release and SHA-256 verified on first use; not committed). On macOS it is the unpacked build (`bin/yt-dlp_macos/`, with `bin/yt-dlp` linking to it), never the single-file `yt-dlp_macos`: that one unpacks Python into a temp folder on every run, and macOS refuses to load those files in processes Chrome starts (they inherit Chrome's quarantine), which breaks the browser extension.
- **Storage**: Downloads go to `~/Downloads/video-downloader/` by default, wherever the scripts run from; the Chrome extension uses the same folder. Override with `VIDEO_DOWNLOADER_OUTPUT`. Never download into a project directory: when the skill is installed globally, that would drop videos into other repos.
- **One video per link**: the scripts pass `single_video_args` from `common.sh` to yt-dlp, so a video opened inside a playlist or Mix (`watch?v=X&list=Y`) downloads only video X, and a playlist or channel link is refused (exit code 3, which the native host turns into a message in the popup). Only `download-video.sh --yes-playlist` downloads a whole list; the subtitle scripts handle one video at a time.
- **Layout**: each video gets its own folder, `~/Downloads/video-downloader/<title>/<title>.<ext>`. After the default YouTube flow it holds only `[subbed].mp4`: the original video and the `.srt` files are deleted once muxed, unless `--keep-original` / `--keep-subs` is passed.

### Common Commands
Since this project does not use a traditional task runner (like npm or make), agents should use direct shell commands:

- **Download Video**: 
  ```bash
  skills/video-downloader/scripts/download-video.sh "[URL]"
  ```
- **Download YouTube Video With Embedded Bilingual Subtitles (Default for YouTube)**:
  ```bash
  skills/video-downloader/scripts/download-youtube-with-subs.sh --cookies-from-browser chrome "[URL]"
  ```
- **Download YouTube Subtitles (EN + ZH + bilingual)**:
  ```bash
  skills/video-downloader/scripts/download-youtube-subs.sh --cookies-from-browser chrome "[URL]"
  ```
- **Mux Subtitles Into MP4 (QuickTime-friendly)**:
  ```bash
  skills/video-downloader/scripts/mux-video-subs.sh "$HOME/Downloads/video-downloader/<title>/<title>.mp4" "$HOME/Downloads/video-downloader/<title>/<title>.bilingual.zh-en.srt"
  ```
- **Tidy Subtitles for an Article** (agent path: timestamped text in a new temp folder, its path printed last; the agent writes `<video folder>/<title>.article.md` following `skills/video-downloader/references/article.md`, then deletes the temp folder):
  ```bash
  skills/video-downloader/scripts/subtitle-text.sh "$HOME/Downloads/video-downloader/<title>"
  ```
- **Write an Article With the User's Model** (model path: tidies the subtitles, calls the OpenAI-compatible model configured in `llm.json` or `VIDEO_DOWNLOADER_LLM_*`, checks timestamps and quotes, prints the article path last; `--lang en` for English):
  ```bash
  skills/video-downloader/scripts/summarize.sh "$HOME/Downloads/video-downloader/<title>"
  ```
- **Check Downloads**:
  ```bash
  ls -lh ~/Downloads/video-downloader/
  ```
- **Update yt-dlp** (when YouTube downloads start failing or yt-dlp warns it is outdated):
  ```bash
  skills/video-downloader/scripts/update-yt-dlp.sh
  ```
  (`bin/yt-dlp -U` can't update the macOS unpacked build.)
- **Install the skill for all projects** (installs ffmpeg and deno with Homebrew if missing and fetches yt-dlp, then links into `~/.agents/skills`, `~/.claude/skills`, `~/.codex/skills`):
  ```bash
  ./install.sh
  ```
- **Install the IINA subtitle window plugin** (links `iina-plugin/` into IINA's plugin folder as a dev plugin; restart IINA afterwards; `--uninstall` removes it):
  ```bash
  ./install.sh --iina
  ```
- **Install only the dependencies** (ffmpeg, deno, yt-dlp; every install mode does this first unless `--no-deps` is passed):
  ```bash
  ./install.sh --deps
  ```

## 2. Code & Tooling Guidelines

### File Structure
- `skills/video-downloader/`: The only real copy of the skill: `SKILL.md`, `scripts/`, `references/` (docs `SKILL.md` points to; `article.md` is the article spec, written as a self-contained prompt because the model path sends it verbatim as the system prompt, so keep tool or file instructions out of it), and the git-ignored `bin/` holding yt-dlp.
- `GLOSSARY.md`: The project's terms (字幕, 文章, 智能体路径, 模型路径). Use them in code and docs. `docs/adr/`: Why the model path is built the way it is (key storage, where the model is called).
- `.claude/skills/video-downloader`, `.agents/skills/video-downloader`: Symlinks to `skills/video-downloader/`. Edit the real folder, never replace these links with copies.
- `install.sh`: Installs missing ffmpeg/deno with Homebrew and fetches yt-dlp, then links the skill into user-level agent skill folders; `--browser` registers the Chrome native messaging host instead; `--iina` links the IINA plugin instead; `--deps` stops after the dependencies.
- `packaging/`: Builds the double-click macOS release zip. `build-macos.sh <arm64|x86_64> [version]` bundles the project files with yt-dlp, ffmpeg/ffprobe (compiled from the official source by `build-ffmpeg.sh`: LGPL, no external libraries, only macOS system libraries linked), deno, and python-build-standalone, all pinned by SHA-256. `macos/*.command` are the install, uninstall, and update-yt-dlp scripts shipped in the zip. `.github/workflows/release.yml` builds both zips and attaches them when a release is published. When bumping a pinned tool, update its version and SHA-256 together.
- `skills/video-downloader/runtime/`: Git-ignored; exists only in the release package and holds the bundled tools. `common.sh` and `native-host/host.sh` put `runtime/bin` first on PATH, so a package never needs Homebrew or the system Python.
- `browser-extension/`: Chrome MV3 extension (popup, right-click menu, notifications, and the model settings page `options.html`). It never downloads or calls a model itself; it sends requests to the native host.
- `iina-plugin/`: IINA plugin (`Info.json`, `main.js`, `srt.js`, `window.html`) that lists the current subtitle track like lyrics in a window of its own (`iina.standaloneWindow`), docked to the right of the player at the same height so it never covers the picture: it follows `iina.window-moved` / `iina.window-resized`, goes on the left or slides the player over when the screen has no room, opens by itself when a video with subtitles loads, and stays closed once the user closes it (menu item 「显示字幕窗口」 reopens it). The playing cue stays highlighted in the middle, clicking a cue seeks there, and the page passes space and ←/→ to the player because the window takes keyboard focus. It reads an external track with `iina.file.read` and an embedded one (the bilingual track in `[subbed].mp4`) by exporting it with ffmpeg (Homebrew's, or the release package's `runtime/bin`), so it needs the `file-system` permission. `srt.js` is plain CommonJS with no IINA calls, so it can be tested with Node. `install.sh --iina` links the folder to `~/Library/Application Support/com.colliderli.iina/plugins/com.video-downloader.subtitle-lyrics.iinaplugin-dev` and sets IINA's `PluginEnabled.<id>` default (IINA loads new plugins switched off); the release package ships it too. Two IINA 1.4.1 quirks shape `main.js`: `utils.exec` drops stdout chunks that split a UTF-8 character, so ffmpeg writes the track to `@tmp/` instead; and `postMessage` to a plugin page pastes JSON into a JS template literal, so backticks and `${` are replaced in cue text.
- `native-host/`: `host.sh` (sets PATH for Homebrew tools, Chrome gives a bare one) runs `host.py`, which starts each download as a detached worker calling the skill scripts with `VIDEO_DOWNLOADER_OUTPUT` set to its configured folder (default `~/Downloads/video-downloader`, the same as the scripts' default). Job state lives in `~/Library/Application Support/video-downloader/jobs/`. Keep the host's request types and URL validation strict; never pass extension-supplied options through to yt-dlp. The only option a start request carries is `keep_subs` (must be a JSON boolean; honored only in full mode), which the host turns into the script's own `--keep-subs` flag. The popup's "保留字幕文件" switch (shown for the full mode) sets it and remembers it in `chrome.storage.local` (`keepSubs`), and the right-click menu follows it. A start request may also carry `summarize` (JSON boolean; honored only in full and subs mode) and `article_lang` (`zh` or `en`), set by the popup's "生成总结文章" switch and language menu (shown for the full and subs modes) (`summarize`, `articleLang`); the worker then runs `summarize.sh` after the download, keeps the job `running` with stage "生成文章", and records the outcome in `job.article`. A failed or cancelled article leaves the job `done`, because the video is fine; `{type: "summarize", id}` rewrites it.
- Model settings (`base_url`, `model`, `api_key`, `max_tokens`, `max_chars`) live in `llm.json` in the host's state folder, mode 600, owned by `scripts/llm_article.py` (docs/adr/0001). The extension writes them through `set_llm_config` and reads them back only through `get_llm_config`, which shows the key's last 4 characters. The key is sent only to the configured `base_url`, which must be https (http only for localhost), and never goes into job files, logs, or error messages. The video's folder path stays local too: the model only receives the title, length, languages, link, and subtitle text.

### Style & Conventions
1. **Shell Scripting**:
   - Use absolute paths or project-root relative paths (avoiding `cd` where possible).
   - Shared logic (yt-dlp lookup, downloads folder) lives in `scripts/common.sh`; source it instead of re-deriving paths from the script's location.
   - Ensure downloads land in the shared downloads folder from `resolve_downloads_dir` in `common.sh`; never hard-code a path inside the repo.
   - Prefer the skill wrapper script for default video downloads. It avoids HLS/m3u8 formats that can produce an unreadable TS stream with a `.mp4` extension when `ffmpeg` is unavailable.
   - For YouTube requests, default to the full wrapper flow that downloads the video, fetches bilingual subtitles, and muxes them into a QuickTime-friendly MP4 unless the user explicitly asks for video-only output.
2. **Error Handling**:
   - The scripts create the downloads folder when it is missing; don't create one inside the project.
   - Capture and report `yt-dlp` exit codes. If a download fails, analyze the stderr for common issues (e.g., age restriction, geo-blocking, or outdated binary).
   - If `ffmpeg` is not installed, do not default to formats that require merging or remuxing.
   - For YouTube subtitle requests, prefer downloading `en-orig/en` and `zh-Hans` timed subtitles from YouTube first; for a Chinese-language video (a human-made `zh*` track and no `en-orig`), pair that track in Simplified Chinese (`zh-Hans-zh`) with its English translation (`en-zh`), and mux with `--original zh` so the track's `handler_name` says the Chinese side is the original (MP4 drops a stream's `title`). Only introduce external translation if no Chinese subtitle track is available.
   - For subtitle muxing requests, prefer MP4 + `mov_text` when the user targets QuickTime. Fail early with a clear message if `ffmpeg` is unavailable.
3. **Naming Conventions**:
   - Downloads should preserve original video titles where possible using `yt-dlp` templates.
   - Script modifications should follow clean, documented bash/python standards if applicable.

## 3. Agent Orchestration Rules

### The Orchestrator Contract
- **Delegate First**: For complex research on `yt-dlp` flags, delegate to the `librarian` agent. For file system exploration, use `explore`.
- **Validation**: After every download attempt, run `ls -lh "$HOME/Downloads/video-downloader/<title>/"` and `file <downloaded-file>` to verify both existence and container type. If an `.mp4` reports as MPEG transport stream, the download is not safely playable and should be retried with a safer format strategy.
- **Validation**: After subtitle download, verify that `.srt` files were created and inspect a short excerpt to confirm timestamps and language pairing.
- **Validation**: After subtitle muxing, verify the output file exists and inspect streams with `ffprobe` to confirm a subtitle track is present.
- **Validation**: For the default YouTube flow, only `*[subbed].mp4` remains (the original video and `.srt` files are deleted after muxing). Run `file` and `ffprobe` on it, and check the subtitle pairing from the embedded track: `ffmpeg -v quiet -i "<title>[subbed].mp4" -map 0:s:0 -f srt - | head -n 12`.
- **Validation**: For an article on the agent path (the default when a user asks an agent for a summary), check `<title>.article.md` against the "写完检查" list in `references/article.md`: every key point and quote carries a timestamp found in the tidied subtitles. The video's folder should then hold only the video (or subtitles) and the article. On the model path, `summarize.sh` runs the same checks and prints failures as lines starting with "警告：".

### Subagent Selection
- **Librarian**: Use for looking up `yt-dlp` documentation, supported sites, or specific extractor arguments.
- **Explore**: Use for finding specific videos in `~/Downloads/video-downloader/` or checking skill directory structure.
- **Sisyphus**: Use for multi-step batch download tasks or complex re-encoding workflows.

## 4. Environment Context
- **Date**: 2026-01-26
- **System**: Darwin (macOS)
- **Pathing**: Scripts can run from any directory; downloads go to `~/Downloads/video-downloader/` unless `VIDEO_DOWNLOADER_OUTPUT` is set. If yt-dlp cannot be found or downloaded, set `YT_DLP` or install it with `brew install yt-dlp`.

---
*Note: This file is a living document. Agents are encouraged to propose updates to this file if they discover new patterns or requirements.*
