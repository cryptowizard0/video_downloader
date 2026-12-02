# video_downloader

基于 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 的视频下载工具，支持 YouTube、Bilibili、Twitter/X 等 1700+ 网站。提供 Chrome 插件、Agent Skill（Claude Code / Codex 等）和命令行脚本三种使用方式；下载 YouTube 时默认同时获取中英双语字幕并内嵌为 QuickTime 可播的 `<标题>[subbed].mp4`，还能让 Agent 把视频字幕总结成一篇文章（全文总结、关键要点、重点摘录、深度分析）。所有文件默认保存至 `~/Downloads/video-downloader/`。

## 使用方法

### 1. 使用 Release 安装包（推荐，macOS）

安装包内置 `yt-dlp`、`ffmpeg`、`deno` 和 `Python`，开箱即用，无需配置环境。

1. 前往 [Releases](https://github.com/cryptowizard0/video_downloader/releases/latest) 下载安装包：Apple 芯片（M1 及以后）选 `macos-arm64.zip`，Intel 芯片选 `macos-x86_64.zip`。
2. 双击解压并运行 `Install.command`（若系统提示无法验证开发者，在「系统设置 → 隐私与安全性」中点「仍要打开」；macOS 14 及更早版本右键点「打开」）。
3. 在自动打开的 Chrome 扩展程序页（`chrome://extensions`）开启右上角「开发者模式」，将访达中选中的 `browser-extension` 文件夹拖入页面，固定图标到工具栏即可。

在视频页面点击插件图标，或右键选择「用 Video Downloader 下载」（支持「视频 + 双语字幕」「只要视频」「只要字幕」）。勾选弹窗里的「保留字幕文件」后，「视频 + 双语字幕」会在 `[subbed].mp4` 旁保留英文、中文和双语 `.srt`，方便做自动总结；这个选择会被记住，右键菜单也按它来。首次下载 YouTube 时如弹出钥匙串提示访问「Chrome Safe Storage」，点击「始终允许」。

- **更新 yt-dlp**：双击 `~/Applications/Video Downloader/Update yt-dlp.command`
- **卸载**：双击 `~/Applications/Video Downloader/Uninstall.command`，并在 Chrome 扩展页移除插件

### 2. 从源码安装

克隆仓库后，运行安装脚本会自动通过 Homebrew 补齐 `ffmpeg`、`deno` 并下载 `yt-dlp`（仅装依赖用 `./install.sh --deps`，跳过依赖检查加 `--no-deps`）。

**Chrome 插件**

```bash
./install.sh --browser          # 注册本机程序（卸载加 --uninstall）
```

然后在 Chrome 打开 `chrome://extensions`，开启「开发者模式」→「加载已解压的扩展程序」→ 选择 `browser-extension/`。

**Agent Skill（Claude Code / Codex 等）**

```bash
./install.sh                    # 链接到全局 skill 目录，在任意项目可用（仅在本仓库用只需 ./install.sh --deps）
```

安装后直接用自然语言跟 agent 说即可（Claude Code 也可输入 `/video-downloader` 显式调用），例如：

- 「下载这个视频 `https://www.youtube.com/watch?v=...`」→ 下载视频并内嵌中英双语字幕（`<标题>[subbed].mp4`）
- 「下载这个视频，只要原视频，不要字幕」→ 仅下载视频（`<标题>.mp4`）
- 「只下载这个视频的中英字幕」→ 仅下载英文、中文及双语 `.srt`
- 「下载这个视频，字幕文件也保留」→ 输出 `[subbed].mp4` 并保留 `.srt`
- 「总结这个视频，写成一篇文章」→ 把字幕整理成带时间戳的文字稿（`<标题>.transcript.md`），再生成包含全文总结、关键要点、重点摘录和深度分析的 `<标题>.article.md`
- 「只要这个视频的音频，转成 mp3」→ 仅提取音频（`<标题>.mp3`）

**字幕总结成文章**

文章由你正在用的 Agent 自己写，不需要另配大模型 API Key，Chrome 插件里没有这个功能。对已下载的视频说「总结一下 `<标题>` 这个视频」，或直接给 YouTube 链接，Agent 会在视频目录里生成两个文件：

- `<标题>.transcript.md`：带 `[mm:ss]` 时间戳的文字稿。默认流程删掉 `.srt` 后，会从 `[subbed].mp4` 的内嵌字幕轨里读；中英双语字幕默认取英文原文（中文是 YouTube 机翻），中文视频让 Agent 用中文字幕即可
- `<标题>.article.md`：中文文章，依次是全文总结、关键要点（每条带时间戳）、重点摘录（原话 + 译文）、深度分析（核心逻辑、背景、局限与反方观点、可行动的启发）。结构定义在 [`skills/video-downloader/references/article.md`](skills/video-downloader/references/article.md)

**命令行脚本**

```bash
# YouTube：视频 + 内嵌中英双语字幕（默认只留 [subbed].mp4，可加 --keep-original / --keep-subs）
skills/video-downloader/scripts/download-youtube-with-subs.sh --cookies-from-browser chrome "https://www.youtube.com/watch?v=VIDEO_ID"

# 仅下载视频（任意支持站点）
skills/video-downloader/scripts/download-video.sh "https://www.bilibili.com/video/BV..."

# 下载整个播放列表或频道（默认只下载链接指向的那一个视频，列表链接会被拒绝）
skills/video-downloader/scripts/download-video.sh --yes-playlist "https://www.youtube.com/playlist?list=PLAYLIST_ID"

# 仅下载 YouTube 字幕 / 手动内嵌字幕 / 更新 yt-dlp
skills/video-downloader/scripts/download-youtube-subs.sh --cookies-from-browser chrome "https://www.youtube.com/watch?v=VIDEO_ID"
skills/video-downloader/scripts/mux-video-subs.sh "<视频.mp4>" "<字幕.srt>"
skills/video-downloader/scripts/update-yt-dlp.sh

# 把字幕整理成带时间戳的文字稿（参数可以是视频目录、字幕文件、视频文件或 YouTube 链接），交给 Agent 写成文章
skills/video-downloader/scripts/extract-transcript.sh "$HOME/Downloads/video-downloader/<标题>"
```

可通过环境变量 `VIDEO_DOWNLOADER_OUTPUT` 修改下载目录，`YT_DLP` 指定 `yt-dlp` 路径。

## 常见问题

| 现象 | 处理 |
|------|------|
| YouTube 下载报错或提示版本过旧 | Release 用户双击 `Update yt-dlp.command`；源码用户运行 `skills/video-downloader/scripts/update-yt-dlp.sh` |
| 提示 "Sign in to confirm you're not a bot" | 命令行加上 `--cookies-from-browser chrome`（插件和 Skill 默认已带） |
| 插件提示「找不到本机程序」 | Release 用户重新运行 `Install.command`；源码用户重新运行 `./install.sh --browser` |
| 总结视频时提示没有字幕 | 视频本身没有字幕（包括自动字幕）时无法总结；YouTube 视频可先用「只下载字幕」确认有哪些字幕轨 |
| Agent 找不到该 skill | 跨项目使用需先运行 `./install.sh`，并新开会话 |

## 许可证

MIT，见 [LICENSE](LICENSE)。
