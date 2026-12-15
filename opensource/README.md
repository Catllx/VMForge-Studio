# 开源发布指南 / Publishing Guide

> **简体中文 / English 双语对照** · 面向把本项目放到 GitHub 的维护者。
> Bilingual guide for maintainers publishing this project to GitHub.

本文件夹是与「开源发布」相关的物料，不属于程序运行所需文件；删掉它不影响 VMForge Studio 启动。  
This folder holds publishing materials; it is **not required at runtime** — deleting it does not affect VMForge Studio.

| 文件 / File | 简体中文 | English |
|---|---|---|
| `FEATURES.md` | 功能介绍（中英对照、含截图） | Feature tour (bilingual, with screenshots) |
| `DEVELOPMENT.md` | 二开说明（架构 / 模块 / 扩展步骤） | Developer guide (architecture / modules / extension steps) |
| `README.md` | 本文件：发布到 GitHub 的完整步骤 | This file: full steps to publish on GitHub |
| `screenshots/` | 展示用 PNG（GitHub 可直接渲染） | Showcase PNGs (rendered directly by GitHub) |
| `COMPATIBILITY.md` | 通用性、开发环境、10 个已适配 ISO、需交互环节与 `example` 示例约定（中英对照） | Portability, dev environment, 10 verified ISOs, manual steps and `example` conventions (bilingual) |
| `../index.html` | 可视化展示页，可用 GitHub Pages 发布 | Visual landing page, publishable via GitHub Pages |
| `../LICENSE` | PolyForm Noncommercial 1.0.0 全文 | Full PolyForm Noncommercial 1.0.0 text |
| `../NOTICE.md` | 版权署名 + 通俗许可说明 | Copyright notice + plain-language license summary |

---

## 1. 发布前检查清单 / Pre-publish Checklist

| # | 简体中文 | English |
|---|---|---|
| 1 | **已完成**：`NOTICE.md` 版权署名为 `Catllx`，商业授权联系入口为 GitHub 主页；如需公开邮箱可自行补充。 | **Done**: `NOTICE.md` names `Catllx` as copyright holder and links the GitHub profile for commercial licensing; add a public email if you wish. |
| 2 | **必做**：确认采用「可任意修改、禁止商用」的 PolyForm Noncommercial 1.0.0；若改主意，替换 `LICENSE` 并同步改主 README 第 13 节与此处说明。 | **Required**: confirm the PolyForm Noncommercial 1.0.0 ("modify freely, no commercial use"). If you change your mind, replace `LICENSE` and update README section 13 plus this note. |
| 3 | 建议：首次登录后修改默认管理密码 `admin / qwe123R!`（README 里公开了它，属本地实验默认值）。 | Recommended: change the default admin password `admin / qwe123R!` after first login (it is public in the README as a local-lab default). |
| 4 | 建议：检查 `screenshots/` 里的内网 IP、主机名、桌面截图是否含你不愿公开的信息，必要时替换或裁剪。 | Recommended: check `screenshots/` for internal IPs, hostnames or desktop contents you would rather not publish; replace or crop if needed. |
| 5 | 建议：给仓库写一句 description、加 topics（`vmware` `python` `noVNC` `virtualization` `homelab`），并在 Settings 里开启 Issues。 | Recommended: add a repo description, topics (`vmware` `python` `noVNC` `virtualization` `homelab`) and enable Issues. |
| 6 | 内部验收报告与测试记录属于开发过程产物，**不要放进开源仓库**；面向使用者的实测摘要已写入 `COMPATIBILITY.md`。 | Internal acceptance reports and test records are development artifacts — **do not put them in the public repo**; the user-facing test summary is already in `COMPATIBILITY.md`. |

---

## 2. 仓库里应该有什么 / What Goes Into the Repo

| 目录 / Path | 提交？ / Commit? | 原因 / Why |
|---|---|---|
| `server.py`、`core/`、`web/`（含 `novnc/`） |  是 / Yes | 程序主体 / the application itself |
| `runtime/`（约 40 MB） | **是** / **Yes** | 内置绿色 Python 3.13.14，clone 后免安装 / bundled portable Python, no install after clone |
| `run.bat`、`setup.bat`、`stop.bat`、`tools/init_check.py` | 是 / Yes | 启动脚本与首次部署自检 / launchers and preflight |
| `README.md`、`LICENSE`、`NOTICE.md`、`opensource/` |  是 / Yes | 文档、协议与展示物料 / docs, license and showcase kit |
| `.gitignore`、`.gitattributes` |  是 / Yes | 排除运行数据 + 保护二进制 / ignore runtime data + protect binaries |
| `index.html` |  是 / Yes | GitHub Pages 首页 / landing page |
| `data/`、`logs/`、`vms/`、`seeds/`、`临时/`、`.workbuddy/` |  否 / **No** | 运行数据、账号、会话、虚拟机磁盘；已由 `.gitignore` 排除，且**首次启动会自动重建** / runtime data, accounts, sessions, VM disks; ignored and recreated on first launch |
| `__pycache__/`、`*.pyc`、`*.vmdk`、`*.iso`、`*.log` |  否 / **No** | 缓存与用户生成物 / caches and user-generated artifacts |

> **中文**：`.gitattributes` 把 `.exe / .dll / .pyd / .png / .iso` 标为 `binary`，并强制 `.bat / .cmd` 使用 CRLF —— 否则 Windows 检出时内置解释器可能被换行转换损坏。  
> **EN**: `.gitattributes` marks `.exe / .dll / .pyd / .png / .iso` as `binary` and forces CRLF for `.bat / .cmd`; without it, Windows checkouts could corrupt the bundled interpreter through line-ending conversion.

---

## 3. 为什么要提交 `runtime/` / Why `runtime/` Is Committed

| 简体中文 | English |
|---|---|
| 用户从 GitHub clone 后**不需要安装 Python**：`run.bat` 优先使用 `runtime\python.exe` / `runtime\pythonw.exe`，找不到才回退到系统 `python` / `py`。 | After cloning, users **do not need to install Python**: `run.bat` prefers `runtime\python.exe` / `runtime\pythonw.exe` and only falls back to system `python` / `py` if missing. |
| 版本 Python **3.13.14**，纯官方 CPython 发行文件 + 标准库，约 **40 MB / 1065 个文件**，`__pycache__` 与 `.pyc` 已清理。 | Python **3.13.14**, official CPython binaries + stdlib, ~**40 MB / 1065 files**; `__pycache__` and `.pyc` were removed. |
| 随包保留 `runtime/LICENSE.txt`（PSF License）；`web/novnc/LICENSE.txt`（MPL 2.0）同理。**发布时必须保留这两个文件**。 | `runtime/LICENSE.txt` (PSF License) and `web/novnc/LICENSE.txt` (MPL 2.0) are bundled. **Keep both when publishing.** |
| 40 MB 远低于 GitHub 单文件 100 MB 限制与仓库 1 GB 建议值，**不需要 Git LFS**。 | 40 MB is well under GitHub's 100 MB per-file limit and 1 GB recommended repo size — **Git LFS is not needed**. |
| 想瘦身：删掉整个 `runtime/` 即可，程序仍可用系统 Python 3.9+ 运行；但那样 clone 后就必须先装 Python。 | To slim down: delete `runtime/` entirely; the app still runs on a system Python 3.9+, but cloning then requires installing Python first. |
| 更新内置解释器：用同版本 CPython 的 embeddable / 安装目录覆盖 `runtime/`，保留 `LICENSE.txt`，删掉 `__pycache__`，再跑一次 `python tools/init_check.py`。 | To upgrade: replace `runtime/` with a same-generation CPython distribution, keep `LICENSE.txt`, remove `__pycache__`, then run `python tools/init_check.py`. |

---

## 4. 从 GitHub 拿到后如何快速用起来 / Quick Start After Cloning

| # | 简体中文 | English |
|---|---|---|
| 1 | 前置：Windows + **VMware Workstation Pro 17+**，且至少成功开机过一台虚拟机。 | Prerequisite: Windows + **VMware Workstation Pro 17+**, with at least one VM successfully powered on once. |
| 2 | `git clone https://github.com/Catllx/VMForge-Studio.git`（或直接下载 ZIP 解压）。**不用装 Python、不用 pip、不用数据库、不用联网**。 | `git clone https://github.com/Catllx/VMForge-Studio.git` (or download and unzip the ZIP). **No Python install, no pip, no database, no internet needed**. |
| 3 | 双击 `run.bat` → 自动打开 <http://127.0.0.1:58888/login>；`data/`、`logs/`、`vms/`、`seeds/` 会在首次启动时自动创建。 | Double-click `run.bat` → it opens <http://127.0.0.1:58888/login>; `data/`, `logs/`, `vms/` and `seeds/` are created automatically on first start. |
| 4 | 用 `admin / qwe123R!` 登录 → 首次配置向导确认 VMware 安装目录、虚拟机目录、ISO 目录 → 保存。 | Sign in with `admin / qwe123R!` → the first-run wizard confirms the VMware install dir, VM root and ISO dir → save. |
| 5 | 右上角「+ 新建虚拟机」开始用；做完双击 `stop.bat`（只停服务，不关虚拟机）。 | Click "+ New VM" in the top right; double-click `stop.bat` when done (stops the service only, no VM is powered off). |

可选自检 / Optional preflight:

```bat
setup.bat
REM 或 / or: runtime\python.exe tools\init_check.py
```

> **中文**：自检会直接列出环境里不满足的项与处理入口；启动服务后，界面顶部还会同步显示醒目横幅，点「去设置」即可处理，不需要自己猜原因。  
> **EN**: The preflight lists every unmet requirement and how to fix it; once the service is up, a prominent banner repeats it in the UI with an "Open settings" shortcut — no guesswork.

> **中文**：换机器 / 换盘符后不需要改代码 —— 路径全部可配置，`core/env.py` 会按「环境变量 → 注册表 → ProgramFiles → 各盘常见路径」自动探测，代码里没有硬编码绝对路径。  
> **EN**: Moving to another machine or drive needs no code changes — all paths are configurable and `core/env.py` autodetects them (env var → registry → ProgramFiles → common paths); no absolute paths are hardcoded.

---

## 5. 初始化仓库并推送 / Initialize & Push

```bash
# 在项目根目录 / in the project root
git init
git add .
git status            # 确认 data/ logs/ vms/ seeds/ 没有出现 / confirm no runtime data is staged
git commit -m "Initial release: VMForge Studio 2.0.0"
git branch -M main
git remote add origin https://github.com/Catllx/VMForge-Studio.git
git push -u origin main
```

> **中文**：`git add .` 之后务必看一眼 `git status`：如果出现 `data/users.json`、`data/sessions.json` 或任何 `.vmdk`，说明 `.gitignore` 没生效，先停下排查再提交。  
> **EN**: After `git add .`, always inspect `git status`: if `data/users.json`, `data/sessions.json` or any `.vmdk` appears, `.gitignore` did not apply — stop and investigate before committing.

打标签发布 / Tagging a release:

```bash
git tag -a v2.0.0 -m "VMForge Studio 2.0.0"
git push origin v2.0.0
```

---

## 6. 开启可视化展示页 / Enable the Showcase Page

仓库根目录的 `index.html` 是一个自包含的单页展示（中英切换 + 亮暗主题 + 截图画廊 + 架构图，无外部依赖）。  
The root `index.html` is a self-contained single-page showcase (language toggle, light/dark theme, screenshot gallery, architecture diagram, zero external dependencies).

| # | 简体中文 | English |
|---|---|---|
| 1 | GitHub 仓库 → **Settings → Pages** | Open the repo → **Settings → Pages** |
| 2 | Source 选 **Deploy from a branch**，Branch 选 `main` / **`/ (root)`** → Save | Source: **Deploy from a branch**, Branch: `main` / **`/ (root)`** → Save |
| 3 | 访问 `https://catllx.github.io/VMForge-Studio/` | Visit `https://catllx.github.io/VMForge-Studio/` |

> **中文**：也可以直接在本地双击 `index.html` 打开（纯静态、离线可用）。截图路径是相对路径 `opensource/screenshots/*.png`，不要单独移动 `index.html`。  
> **EN**: You can also double-click `index.html` locally (pure static, works offline). Screenshot paths are relative (`opensource/screenshots/*.png`) — do not move `index.html` alone.

---

## 7. 许可证须知 / License Notes

| 简体中文 | English |
|---|---|
| 采用 **PolyForm Noncommercial License 1.0.0**：允许任意修改、再分发、二次开发；**禁止一切商业用途**，商业授权需作者书面许可。 | **PolyForm Noncommercial License 1.0.0**: free to modify, redistribute and build upon; **all commercial use is prohibited** without written permission from the author. |
| 按 OSI 开源定义第 6 条，禁止商用**不属于 OSI 认证的开源**，准确叫法「源码可用 / Source-Available」。GitHub 侧边栏可能显示 `Other` 或不识别 —— 正常，不影响效力。 | Under clause 6 of the OSI Open Source Definition, a noncommercial-only license is **not OSI-approved open source**; the accurate term is **source-available**. GitHub may show `Other` or not detect it — expected, and validity is unaffected. |
| 若希望 GitHub 自动识别并显示许可证徽标，`CC BY-NC 4.0` 是备选；但 Creative Commons 官方**不推荐将 CC 用于软件**。 | If you want GitHub to auto-detect a badge, `CC BY-NC 4.0` is an alternative; Creative Commons **does not recommend CC licenses for software**. |
| 第三方组件各自保留原许可证：`runtime/LICENSE.txt`（PSF）、`web/novnc/LICENSE.txt`（MPL 2.0）。本项目条款不覆盖它们。 | Third-party components keep their own licenses: `runtime/LICENSE.txt` (PSF), `web/novnc/LICENSE.txt` (MPL 2.0). This project's terms do not override them. |
| 请勿在 README 或 Issue 里宣称本项目是「MIT / Apache / GPL 开源」—— 与实际协议不符。 | Do not describe the project as "MIT / Apache / GPL open source" in the README or Issues — that would contradict the actual license. |

---

## 8. 常见问题 / FAQ

| 问题 / Question | 回答 / Answer |
|---|---|
| 需要 Git LFS 吗？ / Is Git LFS needed? | 不需要。最大单文件 `runtime/python313.dll` 约 6 MB，全仓库约 45 MB。/ No. The largest file (`runtime/python313.dll`) is ~6 MB; the whole repo is ~45 MB. |
| 杀毒软件报 `python.exe`？ / Antivirus flags `python.exe`? | 它是官方 CPython 可执行文件；可附上 `runtime/LICENSE.txt` 与 Python 官网来源说明。/ It is the official CPython binary; attach `runtime/LICENSE.txt` and note the python.org source. |
| 换行符导致 `.bat` 失效？ / Line endings break `.bat`? | `.gitattributes` 已强制 `*.bat / *.cmd` 为 CRLF；若仍异常，用 `git add --renormalize .` 重新规范化。/ `.gitattributes` forces CRLF; if it still breaks, run `git add --renormalize .`. |
| 为什么 clone 后没有 `data/`？ / Why is `data/` missing after clone? | 故意不提交；`core/env.py` 导入时自动创建，登录账号也会自动初始化。/ Intentional; `core/env.py` creates it on import and the default account is auto-initialized. |
| 中文验收报告怎么办？ / What about the Chinese acceptance reports? | 属开发过程记录，**不随开源包分发**，上传内容应保持干净；实测环境与适配范围见 `COMPATIBILITY.md`。/ They are development records, **not shipped in the open-source package** so the upload stays clean; see `COMPATIBILITY.md` for the test environment and compatibility summary. |
| 别人的二开版能商用吗？ / Can someone's fork be used commercially? | 不能，除非另行取得你的书面商业授权；衍生作品仍需遵守同样条款。/ No, unless they obtain written commercial permission from you; derivative works remain under the same terms. |

---

## 9. 相关文档 / See Also

- [主 README](../README.md) · [功能介绍](FEATURES.md) · [二开说明](DEVELOPMENT.md) · [展示页](../index.html)
- Main [README](../README.md) · [Feature tour](FEATURES.md) · [Developer guide](DEVELOPMENT.md) · [Showcase](../index.html)
