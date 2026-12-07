# video_downloader

基于 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 的视频下载工具，支持 YouTube、Bilibili、Twitter/X 等 1700+ 网站。提供 Chrome 插件、Agent Skill（Claude Code / Codex 等）和命令行脚本三种使用方式；下载 YouTube 时默认同时获取中英双语字幕并内嵌为 QuickTime 可播的 `<标题>[subbed].mp4`，还能把视频字幕写成一篇文章（全文总结、关键要点、重点摘录、深度分析），可以用 Agent 写，也可以在插件里用你自己配置的大模型写。用 [IINA](https://iina.io) 播放时，可以装一个插件，在播放器旁边单独开一个窗口，像歌词一样滚动显示字幕，不挡画面。所有文件默认保存至 `~/Downloads/video-downloader/`。

## 使用方法

### 1. 使用 Release 安装包（推荐，macOS）

安装包内置 `yt-dlp`、`ffmpeg`、`deno` 和 `Python`，开箱即用，无需配置环境。

1. 前往 [Releases](https://github.com/cryptowizard0/video_downloader/releases/latest) 下载安装包：Apple 芯片（M1 及以后）选 `macos-arm64.zip`，Intel 芯片选 `macos-x86_64.zip`。
2. 双击解压并运行 `Install.command`（若系统提示无法验证开发者，在「系统设置 → 隐私与安全性」中点「仍要打开」；macOS 14 及更早版本右键点「打开」）。
3. 在自动打开的 Chrome 扩展程序页（`chrome://extensions`）开启右上角「开发者模式」，将访达中选中的 `browser-extension` 文件夹拖入页面，固定图标到工具栏即可。

在视频页面点击插件图标，选好「视频 + 双语字幕」「只要视频」或「只要字幕」后点「下载」；也可以右键选择「用 Video Downloader 下载」。打开弹窗里的「保留字幕文件」开关后，「视频 + 双语字幕」会在 `[subbed].mp4` 旁保留英文、中文和双语 `.srt`；打开「生成总结文章」开关（需先配置模型，见下文[字幕写成文章](#字幕写成文章)），下载完会接着生成文章。这些选择都会被记住，右键菜单也按它们来。首次下载 YouTube 时如弹出钥匙串提示访问「Chrome Safe Storage」，点击「始终允许」。

- **IINA 字幕窗口**：在终端运行 `"$HOME/Applications/Video Downloader/install.sh" --iina`，见下文[IINA 字幕窗口](#iina-字幕窗口)
- **更新 yt-dlp**：双击 `~/Applications/Video Downloader/Update yt-dlp.command`
- **卸载**：双击 `~/Applications/Video Downloader/Uninstall.command`（装过 IINA 字幕窗口的话会一起移除），并在 Chrome 扩展页移除插件

### 2. 从源码安装

克隆仓库后，运行安装脚本会自动通过 Homebrew 补齐 `ffmpeg`、`deno` 并下载 `yt-dlp`（仅装依赖用 `./install.sh --deps`，跳过依赖检查加 `--no-deps`）。

**Chrome 插件**

```bash
./install.sh --browser          # 注册本机程序（卸载加 --uninstall）
```

然后在 Chrome 打开 `chrome://extensions`，开启「开发者模式」→「加载已解压的扩展程序」→ 选择 `browser-extension/`。

**IINA 字幕窗口**

```bash
./install.sh --iina             # 把 iina-plugin/ 链接到 IINA 的插件目录（卸载加 --uninstall）
```

**Agent Skill（Claude Code / Codex 等）**

```bash
./install.sh                    # 链接到全局 skill 目录，在任意项目可用（仅在本仓库用只需 ./install.sh --deps）
```

安装后直接用自然语言跟 agent 说即可（Claude Code 也可输入 `/video-downloader` 显式调用），例如：

- 「下载这个视频 `https://www.youtube.com/watch?v=...`」→ 下载视频并内嵌中英双语字幕（`<标题>[subbed].mp4`）
- 「下载这个视频，只要原视频，不要字幕」→ 仅下载视频（`<标题>.mp4`）
- 「只下载这个视频的中英字幕」→ 仅下载英文、中文及双语 `.srt`
- 「下载这个视频，字幕文件也保留」→ 输出 `[subbed].mp4` 并保留 `.srt`
- 「总结这个视频，写成一篇文章」→ Agent 读字幕后自己写，生成 `<标题>.article.md`（见下文[字幕写成文章](#字幕写成文章)）
- 「只要这个视频的音频，转成 mp3」→ 仅提取音频（`<标题>.mp3`）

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

# 用你配置的模型把字幕写成文章（参数可以是视频目录、字幕文件、视频文件或 YouTube 链接；--lang en 写英文）
skills/video-downloader/scripts/summarize.sh "$HOME/Downloads/video-downloader/<标题>"
```

可通过环境变量 `VIDEO_DOWNLOADER_OUTPUT` 修改下载目录，`YT_DLP` 指定 `yt-dlp` 路径。

## 字幕写成文章

把一个视频的字幕写成一篇文章，存为视频目录里的 `<标题>.article.md`，依次是：全文总结、关键要点（每条带时间戳）、重点摘录（原话，语言不同时附译文）、深度分析（核心逻辑、背景、局限与反方观点、可行动的启发）。文章可以写简体中文或英文。结构定义在 [`skills/video-downloader/references/article.md`](skills/video-downloader/references/article.md)，两种写法共用它。

视频目录里最终只多一篇文章：字幕会先整理成带 `[mm:ss]` 时间戳的文字（中英双语字幕默认取英文原文，因为中文是 YouTube 机翻；中文视频反过来，取中文原文），用完即删。默认流程删掉 `.srt` 后，会从 `[subbed].mp4` 的内嵌字幕轨里读。

**用 Agent 写**：对 Agent 说「总结一下 `<标题>` 这个视频」或直接给 YouTube 链接，Agent 自己读字幕、写文章，不需要配置模型。英文对话写英文文章，中文对话写中文。

**用自己配置的模型写（插件 / 命令行）**：支持任何 OpenAI 兼容接口（OpenAI、DeepSeek、通义千问、Kimi、OpenRouter、Anthropic 兼容接口、本地 Ollama 等）。

1. 右键插件图标 →「选项」（或点弹窗右上角的齿轮），选服务商，填密钥，点「获取模型列表」选模型，再点「测试连接」。字幕内容会发送到你填写的服务。
2. 在 YouTube 视频页选「视频 + 双语字幕」或「只要字幕」，打开「生成总结文章」开关并选语言，然后点「下载」。下载完会接着生成文章，任务里显示用了多少 tokens；点任务右边的文章图标查看。生成失败或取消时视频照常保留，可以点星形图标重试总结。
3. 本机程序会核对文章：时间戳或引用的原话在字幕里找不到时，任务里会显示警告。

文章一次写不完（超过 max_tokens）时，本机程序会把已写的部分发回模型接着写，最多分 4 批，再拼成一篇。DeepSeek 等推理模型的思考也算在 max_tokens 里，长视频容易一次写不完。如果模型光思考就用完了 max_tokens、一个字还没写，本机程序会把上限调大到 4 倍重问一次（最高 65536）。

设置存在 `~/Library/Application Support/video-downloader/llm.json`，只有你自己能读写，插件只能看到密钥末 4 位。命令行也可以用环境变量 `VIDEO_DOWNLOADER_LLM_BASE_URL`、`VIDEO_DOWNLOADER_LLM_API_KEY`、`VIDEO_DOWNLOADER_LLM_MODEL` 临时覆盖。以前下载的视频用 `summarize.sh <视频目录>` 生成文章。「只要视频」和其他网站的下载不带字幕，暂不支持生成文章。

## IINA 字幕窗口

`iina-plugin/` 是一个 [IINA](https://iina.io) 插件（需要 IINA 1.4 及以上）：在播放器右边单独开一个「字幕」窗口，把整条字幕按时间列出来，像歌词一样滚动，当前这句高亮并保持在中间，不挡视频画面。

- 窗口贴着播放器右边，和播放器一样高；播放器移动、缩放时跟着走。右边放不下就放左边，两边都放不下就把播放器往左挪一点。
- 点任意一句跳到那里播放；用滚轮往前翻时暂停跟随 5 秒，点「回到当前」立即回来。
- 窗口打开后键盘焦点在它上面，空格、←、→ 照样控制暂停和快退快进。
- 打开有字幕的视频时窗口自动弹出；关掉后这个播放器里不再自动弹，要再打开就选菜单「Plugin → 显示字幕窗口」。

安装：运行 `./install.sh --iina`（Release 用户见上文），然后用 ⌘Q 完全退出 IINA 再重新打开。脚本会顺便在 IINA 设置里启用插件（IINA 新装的插件默认是关的）。

插件读的是当前选中的字幕轨（字幕关着时读第一条）：外挂的 `.srt` / `.vtt` 直接读，视频里内嵌的字幕轨（比如 `[subbed].mp4` 里的中英双语轨）用 `ffmpeg` 导出，找的是 Homebrew 和 Release 安装包里的 `ffmpeg`。字幕延迟（`sub-delay`）会算进去。

## 常见问题

| 现象 | 处理 |
|------|------|
| YouTube 下载报错或提示版本过旧 | Release 用户双击 `Update yt-dlp.command`；源码用户运行 `skills/video-downloader/scripts/update-yt-dlp.sh` |
| 提示 "Sign in to confirm you're not a bot" | 命令行加上 `--cookies-from-browser chrome`（插件和 Skill 默认已带） |
| 插件提示「找不到本机程序」 | Release 用户重新运行 `Install.command`；源码用户重新运行 `./install.sh --browser` |
| 生成文章时提示没有字幕 | 视频本身没有字幕（包括自动字幕）时写不了文章；YouTube 视频可先用「只下载字幕」确认有哪些字幕轨 |
| 文章生成失败：密钥无效（401/403） | 在模型设置里重新填密钥，点「测试连接」确认 |
| 文章生成失败：接口地址或模型名不对（404） | 接口地址通常以 `/v1` 结尾；点「获取模型列表」选一个存在的模型 |
| 文章生成失败：请求太频繁或额度用完（429） | 稍后点「重试总结」，或检查服务商账户余额 |
| 文章生成失败：思考过程就用完了输出上限 | 推理模型（如 DeepSeek）的思考也算在 max_tokens 里，本机程序已经自动把上限调到 65536 重试过，或服务不接受更高的上限；换不带思考的模型 |
| 文章生成失败：分 4 批还没写完 | 在模型设置的「高级选项」里调大 max_tokens，或换输出上限更高的模型 |
| 视频很长，模型报上下文超长 | 在「高级选项」里调小「单次字幕长度上限」，长字幕会先分段做笔记再合成文章 |
| 任务里显示「时间戳 / 摘录对不上」 | 模型编造或改写了内容，打开文章核对，或点「重试总结」重新生成 |
| IINA 里没有弹出「字幕」窗口 | 确认运行过 `./install.sh --iina`，并完全退出 IINA（⌘Q）后重新打开；「设置 → 插件」里应能看到「字幕滚动」并且已勾选；关掉过窗口的话选「Plugin → 显示字幕窗口」 |
| IINA 字幕窗口提示「找不到 ffmpeg」 | 运行 `brew install ffmpeg`，或安装 Release 安装包（自带 `ffmpeg`） |
| Agent 找不到该 skill | 跨项目使用需先运行 `./install.sh`，并新开会话 |

## 许可证

MIT，见 [LICENSE](LICENSE)。
