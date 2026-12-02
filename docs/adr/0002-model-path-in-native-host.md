# 模型路径放在本机程序里，只支持 OpenAI 兼容格式

**模型路径**由本机程序的后台任务在视频下载完后调用远程模型，不在插件里调用。整理好的字幕本来就在本机；弹窗关掉、插件休眠、Chrome 退出，后台任务都照样跑完；插件也不用为任意模型地址申请访问所有网站的权限。

只支持 OpenAI 兼容的 `/chat/completions` 格式：OpenAI、DeepSeek、通义千问、Kimi、OpenRouter、Ollama 都支持它，Anthropic 也提供兼容地址，所以一套调用代码就能覆盖主流服务商。

## 考虑过的方案

- **在插件里用 `fetch` 调用**：要申请 `<all_urls>` 之类的权限，弹窗关闭或 service worker 休眠后长请求会中断。
- **同时支持 Anthropic 原生 Messages 格式**：多一套请求和返回格式要维护，而兼容地址已经能用。
- **用系统 `/usr/bin/curl` 发请求**：原本担心安装包自带的 python-build-standalone 在 macOS 上找不到根证书。实测它默认读 `/etc/ssl/cert.pem`，HTTPS 正常，所以直接用 Python 标准库；只在 Python 自己没有任何根证书时（如 python.org 安装版没运行过证书安装脚本）才补读这个文件。
