---
title: 把 Codex CLI 打包成 zip 带进内网（免 Node 便携版 + npm 覆盖包）
tags: [codex, 内网, 打包, 分发, windows, npm, zip]
owner: EYU
updated: 2026-11-16
status: verified
applies_to: codex-cli 0.168.0 / win32-x64 / Windows 10-11 / 目标机不能出网
---

# 把 Codex CLI 打包成 zip 带进内网

## 一句话结论

npm 装出来的 `codex` 只有两层：**几十行的 JS 入口壳 + 平台包里的 Rust exe**。
要打的是 `node_modules\@openai\codex\` **整个目录**（含它肚子里的 `@openai/codex-win32-x64`），
本机实测 481.7 MB → zip **169.1 MB**（exe 压不动，别指望小很多）。

两条铁律：

1. **`vendor\x86_64-pc-windows-msvc\` 这个相对层级不能改。** `codex.exe` 靠「自己在哪个目录」去找旁边的
   `codex-resources\`、`rg.exe`，把 exe 单独拎出来放桌面会缺资源。
2. **`~\.codex` 整棵树不要打。** 会话、日志、sqlite、缓存都在里面，又大又敏感。

## 组成（0.168.0 实测）

```
%APPDATA%\npm\
├─ codex.cmd / codex.ps1 / codex                 ← npm 生成的入口壳，只是调 node bin\codex.js
└─ node_modules\@openai\codex\
   ├─ package.json
   ├─ bin\codex.js                    9 KB      启动器（找 exe → spawn）
   └─ node_modules\@openai\codex-win32-x64\
      └─ vendor\x86_64-pc-windows-msvc\
         ├─ bin\codex.exe             355 MB    主程序
         ├─ bin\codex-code-mode-host.exe 77 MB
         ├─ codex-path\rg.exe           4 MB    自带 ripgrep
         ├─ codex-resources\codex-command-runner.exe        8.5 MB
         ├─ codex-resources\codex-windows-sandbox-setup.exe 18.7 MB
         └─ codex-resources\voice\...  15 MB     语音，用不到可以删
```

## 两种打包形态

| 形态 | 适用 | 目标机要求 |
| --- | --- | --- |
| 便携版 `codex-<ver>-win-x64-portable.zip` | 内网机没有 Node / 不能 npm install | 解压到短路径，跑 `codex.cmd` |
| npm 覆盖包 `codex-<ver>-win-x64-npm-overlay.zip` | 内网机本来就用 `npm i -g` 装过 codex | 合并覆盖到 `%APPDATA%\npm` |

便携版内部结构（**`codex.cmd` 必须直接调 exe，不要经过 node**）：

```
codex-<ver>-win-x64-portable\
├─ codex.cmd          @echo off
│                     set "CODEX_EXE=%~dp0vendor\x86_64-pc-windows-msvc\bin\codex.exe"
│                     "%CODEX_EXE%" %*
├─ codex.ps1          同上的 PowerShell 壳
├─ add-to-path.ps1    把当前目录写进「当前用户」PATH（HKCU，免管理员）
├─ README.txt / VERSION.txt
└─ vendor\x86_64-pc-windows-msvc\...
```

npm 覆盖包的内部结构就是全局前缀的镜像：`node_modules\@openai\codex\...` + `codex.cmd` / `codex.ps1` / `codex`。

## 生成方式

脚本 `pack-codex-lan.ps1`（放在 workspace 的 `codex-lan\` 下）。核心就三步：

```powershell
# 1. vendor 整棵树拷贝（保持相对层级）
robocopy $vendorSrc "$stage\vendor" /E /NFL /NDL /NJH /NJS

# 2. 打 zip：用系统自带 tar（bsdtar），比 Compress-Archive 快很多
$items = Get-ChildItem -LiteralPath $stage -Force -Name
tar.exe -a -cf $portableZip --format zip -C $stage @items

# 3. npm 覆盖包直接从安装目录打包，不落中间副本
tar.exe -a -cf $overlayZip --format zip -C $NpmPrefix node_modules/@openai/codex codex.cmd codex.ps1 codex
```

## 内网机上怎么用

**便携版**

```cmd
:: 解压到 C:\Tools\codex（短英文路径）
cd /d C:\Tools\codex
codex.cmd --version
:: 想让任意目录都能敲 codex：
powershell -ExecutionPolicy Bypass -File .\add-to-path.ps1   :: 改 HKCU PATH，重开终端生效
```

**npm 覆盖包**：关掉所有 codex 进程 → 把 zip 内容合并覆盖到 `%APPDATA%\npm\` → 新开终端 `codex --version`。

## 部署后必做的三件事

1. **认证**。纯内网 ChatGPT token 会刷新失败。要么把有网机器的 `%USERPROFILE%\.codex\auth.json`
   拷过去，要么用 key：`echo %OPENAI_API_KEY% | codex login --with-api-key`。查状态：`codex login status`。
2. **配置**。`%USERPROFILE%\.codex\config.toml`，内网网关在 `model_provider` / `base_url` 那里改；
   多人共用一台机器就设 `CODEX_HOME` 指到独立目录。
3. **杀软白名单**。355 MB 未签名 exe 在内网 EDR 下最常被静默隔离，或首次启动扫描卡几分钟。解压目录先加排除。

## 验证

```cmd
codex --version                 :: 必须是同一个版本号，如 codex-cli 0.168.0
codex login status              :: Not logged in 说明认证子系统正常，只是没登录
```

打包脚本自己也做了一次自检：先解压到临时目录、设独立 `CODEX_HOME`、跑 `codex.cmd --version` 看输出里有没有 `codex-cli`。

## 踩过的坑

- **只拷 codex.exe** → 缺 `codex-resources`、`rg.exe`，启动报错或功能残缺。要拷 `vendor\<triple>\` 整棵树。
- **版本错配** → 只覆盖主包或只覆盖平台包，会报 `Missing optional dependency @openai/codex-win32-x64`。
  主包和平台包必须同版本、成套替换。
- **中文/超长路径** → 解压到 `C:\Tools\codex` 这类短路径，别放「桌面\新建文件夹」。
- **ARM 版 Windows** → 要 `codex-win32-arm64` 平台包，x64 包在 ARM 上不能直接用。
- **打包脚本自身**（Windows PowerShell 5.1 环境）：
  - 脚本存成 **UTF-8 无 BOM** 会被按 GBK 解析，中文字符串直接把语法搞崩（报 `Unexpected token`）。**必须带 BOM**。
  - `$PSScriptRoot` 在 `param(...)` 的默认值里是空的，`Join-Path $PSScriptRoot 'dist'` 会报
    `Cannot bind argument to parameter 'Path' because it is an empty string`。改为在脚本体里判断赋值。
  - 字符串里别写 `"($mb MB)"`，PS 5.1 解析不了；用 `"   -> {0} ({1} MB)" -f $path, $mb`。
  - `tar -a -cf x.zip .` 打出来的条目带 `./` 前缀（Explorer 能解，但不好看），改成显式传顶层文件名。
- **`~\.codex` 无写权限**（受限账号/漫游配置）→ 报 `os error 5`，设 `CODEX_HOME` 到有权限的目录。
- **`config.toml` 里 `windows.sandbox = "elevated"`** → 需要管理员/沙箱组件，内网普通账号可能起不来。

## 相关

- 同目录另一篇：`notes/ops/codex-proxy-1081.md`（codex 走本地代理，涉及 0.168 的 WebSocket 与常驻 daemon）
