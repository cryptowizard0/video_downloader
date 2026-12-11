---
name: video-downloader
description: 使用 yt-dlp 下载在线视频（YouTube、Bilibili、Twitter/X、TikTok、Vimeo 等 1700+ 网站）。YouTube 默认同时下载英文和简体中文字幕、合成中英双语 .srt，并内嵌成 QuickTime 可播放的 MP4。用户要下载视频、下载字幕、双语字幕、把字幕内嵌进视频，或总结视频内容、把字幕写成文章时使用。
---

# Video Downloader

用 yt-dlp 下载在线视频。每个视频保存在下载目录下以标题命名的独立子目录里。

## 路径约定

- 下文的 `$SKILL_DIR` 指本 `SKILL.md` 所在的目录（在本仓库里就是 `skills/video-downloader`）。所有脚本都在 `$SKILL_DIR/scripts/` 下。
- 下载目录默认是 `~/Downloads/video-downloader/`，在哪个目录运行脚本都一样，Chrome 插件也存到这里。设置了环境变量 `VIDEO_DOWNLOADER_OUTPUT` 就用它。不要把视频下载到当前项目里。
- 不要直接调用裸 `yt-dlp`，一律用下面的包装脚本。脚本会自动找 yt-dlp：环境变量 `YT_DLP` → 系统 PATH 里的 `yt-dlp` → `$SKILL_DIR/bin/yt-dlp`。都没有时，首次运行会从 yt-dlp 官方 GitHub Release 下载并校验 SHA-256。

```
~/Downloads/video-downloader/
├── Video Title A/                         # YouTube 默认流程的结果
│   └── Video Title A[subbed].mp4          # 内嵌中英字幕版（原视频和 .srt 内嵌后删掉了）
└── Video Title B/
    └── Video Title B.mp4
```

标题里的 `:`、`/`、`?` 等字符会被 yt-dlp 换成全角字符（如 `：`、`⧸`），这是正常的。

## 一次只下载一个视频

所有脚本默认只下载链接指向的那一个视频：
- 在播放列表或合辑（Mix）里打开的视频，链接形如 `watch?v=X&list=Y`，只下载视频 X，不会下载整个列表。页面上的推荐视频本来就不会下载。
- 播放列表、频道等视频列表的链接（如 `youtube.com/playlist?list=...`、`youtube.com/@name`）会被拒绝，什么都不下载，脚本报错并以退出码 3 结束。

只有用户明确说要下载整个列表或频道时，才用 `download-video.sh --yes-playlist "URL"`；拿不准就先问用户。字幕相关的两个脚本一次只处理一个视频，不支持 `--yes-playlist`。

## 选哪个脚本

| 用户要什么 | 用这个 |
|------------|--------|
| 下载 YouTube 视频（没说"不要字幕"或"只要原视频"） | `download-youtube-with-subs.sh` |
| 下载其他网站的视频，或 YouTube 只要原视频 | `download-video.sh` |
| 只要 YouTube 的英文/中文/双语字幕 | `download-youtube-subs.sh` |
| 把已有的 `.srt` 内嵌进 MP4 | `mux-video-subs.sh` |
| 总结视频、把字幕写成文章 | 按下面的"字幕写成文章"，你自己写 |
| 用用户配置的模型写文章 | `summarize.sh` |

### YouTube 默认流程：视频 + 双语字幕 + 内嵌

```bash
"$SKILL_DIR/scripts/download-youtube-with-subs.sh" --cookies-from-browser chrome "https://www.youtube.com/watch?v=VIDEO_ID"
```

依次完成：
1. 下载视频到 `<下载目录>/<title>/`
2. 下载英文字幕和对应的简体中文字幕（详见下面的"只下载 YouTube 字幕"）
3. 合成 `<title>.bilingual.zh-en.srt`
4. 生成内嵌字幕的 `<title>[subbed].mp4`
5. 确认 `[subbed].mp4` 里有视频轨和字幕轨后，删掉原视频和这个视频的 `.srt` 文件，只留 `[subbed].mp4`。用户要保留无字幕的原视频时加 `--keep-original`，要保留字幕文件时加 `--keep-subs`（都放在网址前面）

输出的最后一行是 `[subbed].mp4` 的路径。

### 通用视频下载

```bash
"$SKILL_DIR/scripts/download-video.sh" "https://www.bilibili.com/video/BV..."
```

- 没传 `-o` 时，输出到 `<下载目录>/<title>/<title>.<ext>`
- 没传 `-f` 时：有 `ffmpeg` 就下载最佳音视频并合并成 MP4；没有 `ffmpeg` 就只选单文件、非 m3u8 的格式
- 没传 `-S` 时：优先选分辨率最高的格式；同分辨率下优先 QuickTime 在所有 Mac 上都能播的 H.264 视频 + AAC 音频，没有才依次退回 H.265、VP9、AV1。YouTube 上 1080p 以上一般只有 VP9/AV1，较老的 Mac 上 QuickTime 可能播不了（可以用 IINA）；想要 QuickTime 稳定能播，可以传 `-S "+vcodec:avc,res"`，H.264 一般最高 1080p
- 没传 `--yes-playlist` 时只下载一个视频，见上面的"一次只下载一个视频"
- 其余参数原样传给 yt-dlp

### 只下载 YouTube 字幕

```bash
"$SKILL_DIR/scripts/download-youtube-subs.sh" --cookies-from-browser chrome "https://www.youtube.com/watch?v=VIDEO_ID"
```

在 `<下载目录>/<title>/` 下生成英文、中文两个 `.srt` 和 `*.bilingual.zh-en.srt`。输出的最后一行是双语字幕的路径。不支持 `-o`。

脚本会成对选择时间线一致的两条轨：
- 视频有人工英文字幕时：用人工的 `en`，配 YouTube 从它翻译的 `zh-Hans-en`（文件名 `*.en.srt` + `*.zh-Hans-en.srt`）
- 只有自动字幕时：用自动识别的 `en-orig`（没有就用 `en`），配平台翻译的 `zh-Hans`
- 中文视频（有人工中文字幕 `zh`、`zh-TW` 等，没有 `en-orig`）：用这条中文字幕的简体版 `zh-Hans-zh`，配 YouTube 从它翻译的英文 `en-zh`（文件名 `*.zh-Hans-zh.srt` + `*.en-zh.srt`）。默认流程会把内嵌字幕轨的名字（`handler_name`）设为 `Chinese-English (Chinese original)`，写文章时据此取中文原文
- 只有 `.vtt` 格式的轨会用 `ffmpeg` 转成 `.srt`，所以没装 `ffmpeg` 时可能找不到英文字幕
- 视频没有任何简体中文轨时脚本会报错，并提示用 `--list-subs` 查看可用字幕。这时再考虑接外部翻译，不要默认引入翻译依赖

### 内嵌字幕（适合 QuickTime）

```bash
d="$HOME/Downloads/video-downloader/Video Title"
"$SKILL_DIR/scripts/mux-video-subs.sh" "$d/Video Title.mp4" "$d/Video Title.bilingual.zh-en.srt"
```

需要 `ffmpeg`。视频流直接复制、不重新编码；音频不是 AAC/ALAC/AC3 时转成 AAC；`.srt` 转成 `mov_text` 字幕轨。默认输出到同目录的 `*[subbed].mp4`，也可以传第三个参数指定输出路径。

### 字幕写成文章

用户要总结视频、或把字幕写成文章时，由你自己写，按顺序做：

1. 整理字幕。参数可以是已下载视频的目录、`.srt`/`.vtt` 文件、视频文件，或 YouTube 链接：

   ```bash
   "$SKILL_DIR/scripts/subtitle-text.sh" "$HOME/Downloads/video-downloader/Video Title"
   "$SKILL_DIR/scripts/subtitle-text.sh" --cookies-from-browser chrome "https://www.youtube.com/watch?v=VIDEO_ID"
   ```

   - 输出写在一个新的临时目录里，最后一行是它的路径。开头几行记着视频目录、字幕语言和时长，之后每段以 `[mm:ss]` 开头。
   - 目录里依次找单语 `.srt`（英文优先）、双语 `.srt`、其他 `.srt`、`.vtt`，都没有就读视频（`[subbed].mp4` 优先）里内嵌的字幕轨，所以默认流程删掉 `.srt` 后也能用。
   - 传 YouTube 链接时先调 `download-youtube-subs.sh` 下载字幕（字幕文件留在视频目录里），链接前的其他参数传给它。
   - `--lang auto`（默认）遇到中英双语字幕只取英文，因为英文是原文、中文是 YouTube 机翻；原视频是中文时传 `--lang zh`。
   - 其他网站的视频先用 `download-video.sh --write-subs --write-auto-subs --sub-langs "all,-live_chat" --convert-subs srt "URL"` 把字幕下到视频目录（加 `--skip-download` 只要字幕），再传那个目录。视频没有字幕时告诉用户，不要凭标题或简介编写文章。
2. 读 [`references/article.md`](references/article.md) 和整理好的字幕全文，按规范写文章。文章语言跟用户和你对话的语言：中文对话写简体中文，英文对话写英文，用户指定了就按指定的。字幕太长、一次读不完时，按时间分段读，每段先记下要点、时间戳和原话，再基于笔记写。
3. 保存为 `<视频目录>/<视频标题>.article.md`（两者都在整理结果的开头），已有同名文章就覆盖。然后删掉第 1 步的临时目录，视频目录里只留视频和文章。
4. 把文章路径告诉用户，并在回复里附上全文总结和关键要点。

用户明确要"用我配置的模型"写时，改用模型路径，它会调用用户在浏览器插件设置页或环境变量里配置的远程模型，自己完成整理、生成和核对：

```bash
"$SKILL_DIR/scripts/summarize.sh" --lang zh "$HOME/Downloads/video-downloader/Video Title"   # 英文文章用 --lang en
```

最后一行是文章路径；核对出的问题（时间戳或原话在字幕里找不到）会以"警告："开头打印出来，转告用户。没配置模型时脚本会报错并说明怎么配置。

## 更多示例

```bash
# 使用浏览器 cookies（登录、年龄限制、会员内容）
"$SKILL_DIR/scripts/download-video.sh" --cookies-from-browser chrome "URL"

# 只要音频，转成 MP3（需要 ffmpeg）
"$SKILL_DIR/scripts/download-video.sh" -f ba -x --audio-format mp3 "URL"

# 限制 1080p（分离的音视频需要 ffmpeg 合并）
"$SKILL_DIR/scripts/download-video.sh" -f "bv*[height<=1080]+ba/b[height<=1080]" --merge-output-format mp4 "URL"

# 断点续传
"$SKILL_DIR/scripts/download-video.sh" -c "URL"
```

## 为什么不能直接用 `yt-dlp -o ...`

YouTube 可能返回 HLS/m3u8 流。如果系统没有 `ffmpeg`，下载结果可能是扩展名为 `.mp4`、实际内容却是 MPEG-TS 的文件，很多播放器会报"无法打开"。包装脚本在没有 `ffmpeg` 时会避开这类格式。

## 下载后校验

```bash
d="$HOME/Downloads/video-downloader/Video Title"   # 脚本输出的最后一行就是结果路径
ls -lh "$d"
file "$d/Video Title.mp4"   # 不应显示 MPEG transport stream（YouTube 默认流程只剩 [subbed].mp4，就检查它）
ffprobe -v error -show_entries stream=index,codec_type,codec_name "$d/Video Title[subbed].mp4"   # 内嵌版应有 subtitle 流
ffmpeg -v quiet -i "$d/Video Title[subbed].mp4" -map 0:s:0 -f srt - | head -n 12   # 时间轴正常、中英成对
```

## 常见问题

- **yt-dlp 提示版本超过 90 天，或 YouTube 下载报错**：先更新 yt-dlp。用的是 `$SKILL_DIR/bin/yt-dlp` 时运行 `"$SKILL_DIR/scripts/update-yt-dlp.sh"`（macOS 上那是解压版，`yt-dlp -U` 更新不了它）；用的是 Homebrew 装的就运行 `brew upgrade yt-dlp`。
- **"Sign in to confirm you're not a bot"、年龄限制、会员视频**：加 `--cookies-from-browser chrome`。
- **地区限制**：报告给用户，不要自行配置代理。
- **依赖**：`ffmpeg`（合并音视频、内嵌字幕，强烈建议安装）、`deno`（yt-dlp 用它通过 YouTube 的 JS 校验）、`python3`（合成双语字幕）、`curl`（首次自动下载 yt-dlp）。
