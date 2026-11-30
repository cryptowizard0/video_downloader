# video_downloader

基于 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 的视频下载工具。一键下载并嵌入中、英字幕。
三种用法：Chrome 插件一键下载，让 Claude Code、Codex 等 agent 通过 skill 下载，或者直接运行脚本。

- 支持 YouTube、Bilibili、Twitter/X 等 1700+ 网站。
- YouTube 默认下载视频和中英双语字幕，内嵌成 QuickTime 能播的 `<标题>[subbed].mp4`，只留这一个文件
- 依赖不用手动装：Mac 安装包自带全部依赖；从源码安装时，安装脚本会用 Homebrew 装好 ffmpeg 和 deno

## 依赖

不用手动安装。Mac 安装包已经自带下面全部依赖（ffmpeg 由官方源码编译）。从源码安装时，每种安装方式都会先检查 ffmpeg 和 deno，缺的用 Homebrew 装上，再把 yt-dlp 下载到 skill 的 `bin/`。只装依赖用 `./install.sh --deps`，不想让安装脚本动依赖就加 `--no-deps`。

| 依赖 | 用途 |
|------|------|
| `ffmpeg` | 合并音视频、内嵌字幕 |
| `deno` | yt-dlp 用它通过 YouTube 的 JS 校验 |
| `yt-dlp` | 下载视频，装在 skill 自己的 `bin/` 里 |
| `python3` | 合成双语字幕，系统自带的即可 |

没有 Homebrew 时，安装脚本会提示你先装 [Homebrew](https://brew.sh)，或者自己装好 ffmpeg 和 deno。

## 使用方法

### 1. 使用浏览器插件

**用安装包安装（推荐，不需要任何技术基础）**

1. 从 [Releases](https://github.com/cryptowizard0/video_downloader/releases/latest) 下载安装包：Apple 芯片（M1 及以后）选 `macos-arm64.zip`，Intel 芯片选 `macos-x86_64.zip`。不确定的话，点屏幕左上角苹果菜单 →"关于本机"，看"芯片"一栏
2. 双击解压，打开 `Video Downloader` 文件夹，双击 `Install.command`
3. 第一次会提示无法验证开发者，点"完成"。打开"系统设置 → 隐私与安全性"，在下方找到"已阻止'Install.command'"，点"仍要打开"并输入密码。macOS 14 及更早版本：右键点 `Install.command` →"打开"
4. 安装完成后，Chrome 会打开扩展程序页面，访达里会选中 `browser-extension` 文件夹。打开页面右上角的"开发者模式"，把这个文件夹拖进页面
5. 点地址栏右边的拼图图标，把 Video Downloader 固定到工具栏

程序装在 `~/Applications/Video Downloader/`，自带 yt-dlp、ffmpeg、deno 和 Python，不需要 Homebrew。卸载：双击那个文件夹里的 `Uninstall.command`，再在扩展页移除插件。

**从源码安装（开发者）**

1. 在仓库目录运行 `./install.sh --browser`，装好依赖，并把本机程序注册到 Chrome
2. Chrome 打开 `chrome://extensions`，打开右上角"开发者模式"，点"加载已解压的扩展程序"，选择 `browser-extension/` 文件夹

仓库挪了位置，重新运行 `./install.sh --browser`；改了插件代码，在扩展页点卡片上的 ↻。卸载用 `./install.sh --browser --uninstall`。

使用：在视频页面点工具栏按钮，或在链接、页面上右键 →"用 Video Downloader 下载"。

| 按钮 | 得到 |
|------|------|
| 视频 + 双语字幕（YouTube 默认） | `<标题>[subbed].mp4` |
| 只要视频 | `<标题>.mp4` |
| 只要字幕（仅 YouTube） | 英文、中文、双语 `.srt` |

下载完弹系统通知。下载在后台独立运行，关掉弹窗或 Chrome 都不影响。

- 第一次下载 YouTube 时，macOS 可能询问能否读取"Chrome Safe Storage"（为了读 YouTube 的登录 cookies），点"始终允许"

### 2. 使用 skill（Claude Code、Codex 等 agent）

`skills/video-downloader/` 是一个标准的 agent skill（`SKILL.md` + 脚本），支持 `SKILL.md` 的 agent 都能用。

安装：

- **只在本仓库用**：运行一次 `./install.sh --deps` 装好依赖，然后用 Claude Code 或 Codex 打开本仓库就能用，`.claude/skills/` 和 `.agents/skills/` 里已经链接好了
- **在所有项目里用**：运行一次 `./install.sh`

使用：直接用自然语言说，agent 会按 `SKILL.md` 选脚本。在 Claude Code 里也可以输入 `/video-downloader` 直接调用。

| 你说 | 得到 |
|------|------|
| 下载这个视频 `https://www.youtube.com/watch?v=...` | `<标题>[subbed].mp4`（视频 + 中英字幕） |
| 下载这个视频，只要原视频，不要字幕 | `<标题>.mp4` |
| 下载这个 B 站视频 `https://www.bilibili.com/video/BV...` | `<标题>.mp4` |
| 只下载这个视频的中英字幕 | 英文、中文、双语 `.srt` |
| 下载这个视频，字幕文件也保留 | `[subbed].mp4` 加上 `.srt` |
| 只要这个视频的音频，转成 mp3 | `<标题>.mp3` |

下载完 agent 会按 `SKILL.md` 检查文件能不能播、字幕轨在不在。下载 YouTube 时会带上 Chrome 的登录 cookies，第一次可能弹出同样的钥匙串询问。

### 3. 直接调用脚本

在哪个目录运行都行，结果在 `~/Downloads/video-downloader/<标题>/`：

```bash
skills/video-downloader/scripts/download-youtube-with-subs.sh --cookies-from-browser chrome "https://www.youtube.com/watch?v=VIDEO_ID"
skills/video-downloader/scripts/download-video.sh "https://www.bilibili.com/video/BV..."
```

| 脚本（在 `skills/video-downloader/scripts/`） | 用途 |
|------|------|
| `download-youtube-with-subs.sh` | YouTube 默认流程：视频 + 双语字幕内嵌，只留 `[subbed].mp4`。加 `--keep-original` 保留原视频，加 `--keep-subs` 保留 `.srt` |
| `download-video.sh` | 只下载视频，任何网站 |
| `download-youtube-subs.sh` | 只下载 YouTube 字幕（英文、中文、双语 `.srt`） |
| `mux-video-subs.sh` | 把 `.srt` 内嵌进 MP4 |
| `update-yt-dlp.sh` | 把自带的 yt-dlp 更新到最新版 |

其余参数原样传给 yt-dlp。环境变量 `VIDEO_DOWNLOADER_OUTPUT` 改下载目录，`YT_DLP` 指定要用的 yt-dlp。

## 常见问题

| 现象 | 处理 |
|------|------|
| YouTube 下载报错，或 yt-dlp 提示版本太旧 | 安装包用户：双击 `~/Applications/Video Downloader/Update yt-dlp.command`。源码用户：运行 `skills/video-downloader/scripts/update-yt-dlp.sh`，用的是 Homebrew 装的 yt-dlp 就运行 `brew upgrade yt-dlp` |
| "Sign in to confirm you're not a bot" | 加 `--cookies-from-browser chrome`（插件默认带了，agent 按 `SKILL.md` 下载 YouTube 时也会加） |
| 插件提示"找不到本机程序"或"没有授权给这个扩展" | 安装包用户：重新双击 `Install.command`。源码用户：在仓库目录运行 `./install.sh --browser`。然后重新打开弹窗 |
| agent 不知道有这个 skill | 在本仓库外使用要先运行 `./install.sh`，再新开一个会话 |

yt-dlp 按这个顺序找：`$YT_DLP` → PATH 里的 `yt-dlp` → `skills/video-downloader/bin/yt-dlp`。都没有时从官方 GitHub Release 下载并校验 SHA-256。macOS 上用的是解压版（`bin/yt-dlp_macos/`），因为单文件版在 Chrome 启动的程序里会被 macOS 拒绝加载。

## 目录结构

```
skills/video-downloader/   # skill 本体：SKILL.md、scripts/、bin/（yt-dlp，不进 git）
.claude/skills/, .agents/skills/   # 指向上面的链接，分别给 Claude Code 和 Codex 用
browser-extension/         # Chrome 插件
native-host/               # 插件调用的本机程序，负责运行脚本
install.sh                 # 安装 skill；--browser 注册 Chrome 本机程序
packaging/                 # 构建 Mac 安装包；macos/ 里是安装包中的安装、卸载、更新脚本
.github/workflows/         # 发布 release 时自动构建安装包
AGENTS.md                  # agent 在本仓库工作的规则
```

## 发布安装包

在 GitHub 上发布 release 后，GitHub Actions（`.github/workflows/release.yml`）会自动构建 Apple 芯片和 Intel 两个安装包，附到这个 release 上。也可以在本地构建：

```bash
packaging/build-macos.sh arm64 v0.0.1   # 输出 dist/video-downloader-v0.0.1-macos-arm64.zip
```

ffmpeg 由 `packaging/build-ffmpeg.sh` 从官方源码编译（LGPL，不带外部库）；deno 和 Python 用官方构建，并校验固定的 SHA-256；yt-dlp 用构建时的最新版。

## 许可证

MIT，见 [LICENSE](LICENSE)。安装包里的第三方软件和它们的许可证见包内的 `THIRD_PARTY_NOTICES.md`。
