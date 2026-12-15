# 项目交接 / Handoff — VMForge Studio 2.0.0

> **中文**：这是一份自包含的交接文档。项目已交付、已发布、画句号；后续任何二开，读完本文件即可接着干，不需要其他历史会话记录或开发目录。  
> **EN**: This is a self-contained handoff. The project is delivered, published and closed. Read this file to resume development — no other conversation history or development folder is required.

生成日期 / Written: **2026-12-15** · 状态 / Status: **完整交付，无待办 / complete, no pending work**

---

## 0. 先读这一段 / Start Here

| 简体中文 | English |
|---|---|
| 这是**本地 VMware Workstation 的 Web 控制台**：在一台 Windows 机器上用浏览器批量管理 Linux 虚拟机。纯 Python 标准库 + 原生前端，无第三方依赖、无数据库、无需联网。 | A **local web console for VMware Workstation**: batch-manage Linux VMs from a browser on one Windows machine. Pure Python stdlib + native frontend, no third-party deps, no database, fully offline. |
| **权威代码源是 `D:\VMForge Studio-open-source`**：它本身就是 git 仓库，线上 GitHub 是它的镜像。所有代码修改、提交、推送都在这里做。 | **The canonical source is `D:\VMForge Studio-open-source`**: it is itself a git repo and GitHub is its mirror. Do all edits, commits and pushes here. |
| `D:\VMForge Studio` 是**本地自用实例**（仅中文），不是开发源。它与开源包共有的代码文件同版，但带有真实运行数据，不要拿它当发布源。 | `D:\VMForge Studio` is the **local self-use instance** (Chinese only), not the dev source. Shared code files are identical, but it holds real runtime data — never use it as the publish source. |
| **开发工作区 `D:\vmconsole` 及所有临时目录已被删除**：里面的 `logs/` 回归脚本、`docs/` 内部验收报告、`tools/` 测试与一次性补丁脚本、`.workbuddy/memory/` 工作日志都不存在了。本文档不引用它们；需要验证时按第 6 节现做。 | **The dev workspace `D:\vmconsole` and all temp folders are gone**: regression scripts, internal acceptance reports, test/one-off patch scripts and work logs there no longer exist. This document does not reference them; use §6 for verification. |
| 作者是运维工程师而非开发，代码由 AI 完成，只做功能验收、未做代码审阅。因此选用了「允许任意修改、禁止商用」的 Source-Available 协议。 | The author is in ops, not a dev; all code was AI-generated with feature-level acceptance only and no code review. That motivated the "free to modify, noncommercial only" source-available license. |

---

## 1. 最终状态快照 / Final State

| 项 / Item | 值 / Value |
|---|---|
| 产品 / Product | VMForge Studio **2.0.0**（`server.py: APP_TITLE / APP_VERSION`） |
| 仓库 / Repo | <https://github.com/Catllx/VMForge-Studio> · public · 分支 `main` |
| 交接时最新提交 / HEAD at handoff | `42c8419 README: pin live showcase links and retranslate author's note at the top` |
| 备份分支 / Backup branch | `final-local` → `eb86394`（初始发布版，仅本地备份，可删） |
| GitHub Pages | 已开启，`Settings → Pages → Deploy from a branch → main / (root)` |
| 线上展示页 / Showcase | <https://catllx.github.io/VMForge-Studio/>（中文双语首页，自带 EN 切换）<br> <https://catllx.github.io/VMForge-Studio/index-en.html>（独立英文页） |
| 协议 / License | **PolyForm Noncommercial License 1.0.0**（`LICENSE`）—— 任意修改/再分发/二开，禁止商用；按 OSI 定义不是认证开源，应称 Source-Available；GitHub 侧栏显示 `Other` 属正常 |
| 版权行 / Required Notice | `Copyright (c) 2026 Catllx`（`NOTICE.md`）；商业授权联系入口 <https://github.com/Catllx> |
| 内置运行时 / Bundled runtime | `runtime/python.exe` = **Python 3.13.14**（绿色版；`runtime/LICENSE.txt` 为 PSF License） |
| 服务端口 / Ports | 主服务 `0.0.0.0:58888`；身份回调 `0.0.0.0:58889`；VNC 端口池 `5900–5959` 按需分配 |
| 默认账号 / Default login | `admin` / `qwe123R!`（`core/auth.py: DEFAULT_USER / DEFAULT_PASSWORD`）；登录后请改 |
| 客户机账号 / Guest accounts | SSH `labadmin` / `qwe123R!`；root（启用后）`qwer123R!`；测试用户 `test` / `qwe123` |
| 第三方组件 / Vendored | `web/novnc/` noVNC 1.5（MPL 2.0，保留其 `LICENSE.txt`）；`runtime/`（PSF） |
| 交接时服务状态 | 主服务仍在运行（PID 31280，监听 58888/58889）。`stop.bat` 可停；**不会关闭已开机虚拟机** |

---

## 2. 两个保留目录 / The Two Folders

### 2.1 差异一览

| | `D:\VMForge Studio-open-source` | `D:\VMForge Studio` |
|---|---|---|
| 定位 / Role | 发布源 + git 仓库（含 `.git/`），中英双语 | 本地自用实例，仅中文，无 git |
| 运行代码 | `server.py`、`core/`、`web/`、`runtime/`、`tools/init_check.py`、三个 `.bat` | 同名同版（归一化换行后 0 处差异） |
| 开源专属物料 | `README.md`、`LICENSE`、`NOTICE.md`、`.gitignore`、`.gitattributes`、`index.html`、`index-en.html`、`opensource/`（4 份文档 + 11 张截图）、`handoff.md` | 无；另有中文 `使用说明.txt` |
| 运行数据 | `data/`、`logs/`、`vms/`、`seeds/` 为空目录（首次启动自动创建，`.gitignore` 已排除） | **有真实数据**：`data/users.json`（密码哈希）、`sessions.json`、`settings.json`、`vms.json`、`server.pid`、`logs/server.log`；另有 `__pycache__` / `.pyc` 运行缓存 |

### 2.2 注意事项

| 简体中文 | English |
|---|---|
| 自用包是**正在用的实例**：它的 `data/` 是用户数据，二开时不要覆盖、不要删除、不要提交；`__pycache__` 与 `.pyc` 只是缓存，删掉不影响运行。 | The self-use folder is a **live instance**: its `data/` is user data — never overwrite, delete or commit it. `__pycache__` / `.pyc` are just caches and safe to remove. |
| 想让自用包跟上二开版本，只复制**代码文件**（`server.py`、`core/`、`web/`、`*.bat`、`tools/init_check.py`），不要复制 `data/`、`logs/`、`vms/`、`seeds/`。 | To sync the self-use copy, copy **code files only**, never `data/`, `logs/`, `vms/`, `seeds/`. |
| 开源包里的 `data/` 等空目录是 `core/env.py` 导入时自动建的，属于正常运行行为，不必手工创建也不会进 git。 | The empty `data/`-style dirs in the open-source folder are auto-created on import by `core/env.py`; normal behaviour, ignored by git. |

---

## 3. 环境与运行事实 / Runtime Facts

| 项 / Item | 事实 / Fact |
|---|---|
| 平台 / Platform | Windows（中文环境）；需 **VMware Workstation Pro 17+**（作者 26.0.1 实测，17.x 亦验证） |
| Python | 优先用随包 `runtime/python.exe`（3.13.14）；`run.bat` 会退回系统 `python` / `py`（需 3.9+） |
| VMware 工具链 | `vmrun.exe`、`vmcli.exe`、`vmware-vdiskmanager.exe`、`mkisofs.exe`；由 `core/env.py: detect_workstation() / tool() / refresh_tools()` 探测 |
| 虚拟网络 / Networking | 运行时从 `C:\ProgramData\VMware\vmnetdhcp.conf` 与 `vmnetnat.conf` **动态读取** subnet / mask / gateway / hostIp / DHCP 池（`read_vmnet_conf()`、`net_summary()`、`ip_in_net()`）；`192.168.88.0/24` 只是作者开发环境的 `example` 网段，仅出现在历史截图与示例里 |
| 认证 / Auth | PBKDF2-HMAC-SHA256 260k 迭代；`vmsid` Cookie（HttpOnly / SameSite=Lax），12 小时 TTL；也支持 Bearer token；连续 5 次失败锁 60 秒 |
| 服务框架 | `ThreadingHTTPServer`，`server_version=VMForgeStudio/2.0`，`HTTP/1.1`；`0.0.0.0` 监听（Debian 安装器要访问 `/install/preseed/`，局域网也能开管理页）；启动时自动放行防火墙端口 |
| noVNC | 静态资源在 `web/novnc/`；VMware 原生 VNC 用 `RemoteDisplay.vnc.*`；`/ws/vnc?id=<VMID>` 走 58888 的 WebSocket 代理（`core/wsproxy.py`）；`core/rfb.py` 是纯标准库 DES 的极简 RFB 客户端，用于键盘注入 |
| 自动建目录 | `core/env.py` 导入即创建 `data/`、`vms/`、`seeds/`、`logs/`、`data/shots/`、`data/preseed/` |
| 启动入口 | `run.bat`（首次运行会先跑自检、再轮询 58888 最多约 20 秒）、`setup.bat`（仅自检）、`stop.bat`（按 `data/server.pid` 停服务） |
| 命令行启动 | `runtime\python.exe server.py --port 58888 [--open] [--host ...] [--reset-password 新密码]`；参数解析在 `server.py` 末尾 `__main__` 段 |

---

## 4. 代码地图 / Code Map

### 4.1 `server.py`

| 部分 / Part | 说明 / Purpose |
|---|---|
| `PUBLIC_PATHS` | 免登录：`/login`、`/api/login`、`/api/login_hint` |
| `ROUTES`（35 个） | `/api/login`、`login_hint`、`logout`、`me`、`auth/password`、`setup`、`state`、`diag`、`create`、`power`、`snapshot`、`vm/update`、`vm/expand`、`vm/disk`、`vm/clone`、`identity`、`vm/privilege`、`vm/user`、`vm/rename`、`vm/folder`、`vm/delete`、`vm/open`、`vm/type`、`guest`、`net`、`net/ips`、`vnc`、`vm/scan`、`settings`、`iso/scan`、`job`、`jobs`、`jobs/clear`、`reset/preview`、`reset` |
| `Handler._dispatch()` | 鉴权 → 路由 → JSON 返回；异常统一 `{"error": ..., "trace": ...}` 500；GET 仅白名单接口允许 |
| `api_state()` | 返回 `app/version/user/workstation/tools/settings/pathHealth/setupDone/vms/isos/isoMissing/nets/jobs/envIssues/serverTime`；`envIssues` 是环境异常的结构化诊断（含中英双字段），前端据此渲染醒目横幅 |
| 静态分发 | `/install/preseed/` 匿名提供 preseed 文件；登录页静态资源必须匿名可访问，否则 302 被当脚本解析 |
| 启动段 | 打印访问地址、默认账号、VMware 状态、`env_issues()` 全量清单与处理入口；写 `data/server.pid`；启动身份回调监听 |

### 4.2 `core/`（12 个模块，纯标准库）

| 模块 | 职责 |
|---|---|
| `auth.py` | PBKDF2 哈希、用户/会话 JSON、限流、登录、`ensure_initialized()` |
| `env.py` | 路径探测、`settings()` / `save_settings()`、`path_health()`、`env_issues()`、`run()` / `vmrun()`、日志、ISO 扫描、元数据 `vms.json`、`inventory.vmls` 增删、虚拟网络解析 |
| `identity.py` | 克隆身份初始化、firstboot seed、`/api/identity/report` 回调判定、`report_url_for()`（动态 hostIp）、`evaluate()`；全新安装完成回报：`install_report_commands()` / `kickstart_post_lines()` / `autoinstall_late_commands()` / `preseed_late_command()` 注入一次性 `vmforge-install-report` systemd 服务，`/api/install/report`（58889 回调监听 + 主服务公开入口）记录 `register_install()` / `accept_install_report()` / `get_install_report()`；单台操作快速通道 `exec_report_url_for()` / `register_exec()` / `accept_exec_report()` / `wait_exec_report()`（`/api/exec/report`） |
| `jobs.py` | `Job` / `JobManager`；`MAX_JOBS=60`、`MAX_LOGS=1200`；`create/run/clear/save`；`clear` 永不清理 running |
| `netconf.py` | DHCP 保留增删、`ensure_pool()`、`restart_dhcp()`、`leases()`、`used_ips()`、`ip_owners()`、`probe_alive()`、`ip_status()` |
| `provision.py` | 批量编排：`create_batch`、`batch_power`、`batch_snapshot`、`batch_delete(concurrency=5)`、看门狗、`net_info()`、`parse_ip_range()`、`find_free_ips()`、Debian 自动 GRUB 注入；`_skip_boot_thread()` 开机后自动选中 Anaconda Install 项；`waitInstall` 以「装好的系统首次启动回调宿主机 + SSH 22 可连」判定安装完成（记录真实 `installSeconds`） |
| `reset.py` | 一键重置：`preview(level)` 影响清单 + 一次性 token，`execute()` 清历史 / 删全部 VM；保留账号与 settings |
| `unattend.py` | `detect_iso()` 按 ISO 文件名识别 family；`build_kickstart()` / `build_autoinstall()` / `build_preseed()` / `build_seed_iso()`；`sha512_crypt()` 纯标准库实现；纯标准库 ISO9660 GRUB 解析 `parse_grub_menu()` / `boot_menu_plan()`（判断菜单默认项、是否带 `rd.live.check`、需按几次 ↑）；Ubuntu autoinstall 安装阶段 `network: ethernets: {}` 让 subiquity 无默认路由（`has_network=False`）从而跳过 mirror/OEM/在线更新（实测 24.04 4:12 / 26.04 5:15），目标系统 IP 由 `_write_target_netplan_cmd()` 写 `/etc/netplan/99-vmforge.yaml` 首次启动生效，open-vm-tools/curl/chrony 由 `_firstboot_pkgs_cmd()` 首次启动补装，`_restore_security_cmd()` 恢复 security 源 |
| `vmops.py` | `.vmx` 读写、VM 列表、运行态快照、`check_tools()`、电源/快照/磁盘/克隆/删除、截图与屏幕像素探测、guest IP/SSH/命令执行、VNC 端口分配与释放；`skip_boot_menu()`（原生 VNC 键盘跳过安装盘 GRUB 60 秒等待/自检）、`_run_steps()`（多步合并为内联脚本，**一次 vmrun** `runScriptInGuest` + URL-safe base64 回调 `:58889/api/exec/report`，失败回退文件取回；单台实测 1.9～2.5 秒）；`api_guest` 批量执行命令并发 6 |
| `winutil.py` | `move_to_recycle()`（`SHFileOperationW`）、`empty_recycle_bin()` |
| `rfb.py` | 极简 RFB/VNC 客户端与 DES challenge-response |
| `wsproxy.py` | WebSocket 握手、帧读写、⇄ VNC 转发 |

### 4.3 `web/`

| 文件 | 说明 |
|---|---|
| `index.html` / `login.html` | 主界面（任务中心、设置、重置弹窗、banner）与登录页 |
| `app.js` | API 封装（`api(path, body, method)`，`credentials:'same-origin'`，401 跳登录）、`load()`、`render()`、`renderEnvIssues()`、`showBanner()`、重置流程、`i18n:change` 事件、`RESET_LABELS` |
| `i18n.js` | 中英字典 + `MutationObserver`（同时观察 `document.body` 与 `document.head`）、`EXCLUDE` 排除运行数据节点、`data-i18n-zh-*` 还原、`setLang()`、`localStorage['vmforge-lang']` |
| `style.css` | 亮暗主题 CSS 变量、抽屉/任务中心宽度、`.banner` / `.banner.err`、`.rp`、`.jobcard`；`tbody tr:hover` 悬停整行高亮（深色 rgba(90,150,255,.3) / 浅色 rgba(47,111,228,.2)）+ 左侧 4px 强调线，深浅主题均已覆盖 |
| `novnc/` | noVNC 1.5 静态资源（含 `LICENSE.txt`，MPL 2.0） |

### 4.4 数据文件（都不进 git）

| 文件 | 内容 |
|---|---|
| `data/settings.json` | 可配置路径（VMware 目录、VM 根目录、ISO 目录、httpPort 等）与 `setupDone` |
| `data/users.json` / `sessions.json` | 账号哈希与会话 |
| `data/vms.json` | VM 元数据（IP、凭据、备注、VNC 端口等 `.vmx` 存不下的信息） |
| `data/jobs.json` | 任务历史（`MAX_JOBS=60`） |
| `data/server.pid` | 服务进程号，供 `stop.bat` 使用 |
| `data/preseed/` / `seeds/` | preseed 发布目录与无人值守应答文件 |
| `data/shots/` / `logs/events.log` / `logs/exec.log` | 截图缓存与事件/执行日志 |
| 外部 | `C:\ProgramData\VMware\vmnetdhcp.conf`（DHCP 保留与地址池）、`inventory.vmls`（VMware 注册清单） |

### 4.5 任务模型与危险操作流程

| 简体中文 | English |
|---|---|
| 所有耗时操作走 `jobs.create()` + `jobs.run()`，接口立即返回 job id；`Job` 用 `log/progress/set_stage/target/result/finish`，正常返回后自动 `finish("done")`。 | All long operations use `jobs.create()` + `jobs.run()`; the endpoint returns a job id immediately. `Job` exposes `log/progress/set_stage/target/result/finish` and auto-finishes on normal return. |
| 删除、重置遵循「影响预览 → 一次性 token → 用户勾选 → 二次确认」，虚拟机移入回收站可还原。 | Delete/reset follow "impact preview → one-time token → checkbox → second confirmation"; VMs go to the Recycle Bin and are restorable. |

---

## 5. 二开工作流 / How to Continue

### 5.1 每次动手的顺序

1. 读本文件第 7 节的「不要做的事」，再读 `opensource/DEVELOPMENT.md`（架构图、模块地图、请求链路、5 类扩展实战）与 `README.md` 第 11–13 节。
2. **在 `D:\VMForge Studio-open-source` 改代码**，不要改自用包，也不要新建开发工作区。
3. 语法检查（第 6 节），然后冷启动自测。
4. 提交并推送（第 5.2 节）。GitHub Pages 会自动重新构建，无需额外操作。
5. 可选：把代码文件同步到 `D:\VMForge Studio`（见 2.2）。

### 5.2 git 命令（重要：本机没有系统级 git）

`git` 不在系统 PATH 里，一直用的是 WorkBuddy 自带的 PortableGit。在 PowerShell 里：

```powershell
cd "D:\VMForge Studio-open-source"
$G = "D:\Program Files\WorkBuddy\versions\5.12.3\resources\vendor\PortableGit\cmd\git.exe"
& $G add -A
& $G status --short          # 确认没有运行数据/测试产物被暂存
& $G commit -m "说明 / message"
$env:HTTP_PROXY=""; $env:HTTPS_PROXY=""; $env:http_proxy=""; $env:https_proxy=""
& $G -c http.proxy= -c https.proxy= push origin main
```

| 简体中文 | English |
|---|---|
| 清代理变量是必须的：会话注入的代理只允许 `api.github.com`，对 `github.com:443` 的 CONNECT 隧道返回 502。用户自己开的终端通常没这变量。 | Clearing proxy vars is required: the session-injected proxy only allows `api.github.com` and returns 502 for CONNECT to `github.com:443`. A terminal opened by the user usually has no such vars. |
| 推送认证走 Git Credential Manager 2.9.0（`credential.helper=manager`），凭据已缓存；非交互会话能直接读到。若换机器或凭据失效，会弹 GitHub 登录窗，用 `Catllx` 授权。 | Auth uses Git Credential Manager 2.9.0 (`credential.helper=manager`) with cached credentials; a fresh machine will show the GitHub login window. |
| 若 PortableGit 路径失效，自行安装 [Git for Windows](https://git-scm.com/download/win)，装完 `git` 会进入系统 PATH。 | If the PortableGit path disappears, install Git for Windows to get `git` on the system PATH. |

### 5.3 典型扩展点（细节见 `opensource/DEVELOPMENT.md` 第 7 节）

| 需求 / Goal | 改哪里 / Where |
|---|---|
| 新增 API | `server.py` 写 `api_xxx(handler, body)` → 注册进 `ROUTES` → `web/app.js` 加 `api()` 调用与按钮 |
| 新增批量任务 | `core/provision.py` 或 `core/vmops.py` 写批量函数，用 `jobs.create()` + `jobs.run()` 包裹，复用一次 `running_paths(force=True)` 快照 |
| 新增前端文案 | `web/index.html` / `app.js` 写中文，同时在 `web/i18n.js` 补英文字典项；运行数据节点加进 `EXCLUDE` |
| 新增发行版 | `core/unattend.py: detect_iso()` 加识别 → 复用或新增 `build_*` 模板 → `guest_os_for()` |
| 改 VNC / 端口策略 | `core/vmops.py: alloc_vnc_port()` / `vnc_release()` / `vnc_setup()`、`core/wsproxy.py` |

---

## 6. 验证清单 / Verification Checklist

历史回归脚本（真实 Chrome CDP、冷启动冒烟、跨网段模拟、ZIP 下载比对等）**随开发工作区已删除**。需要验证时按下面现做，或按需重写成脚本（临时产物不要放进开源包）。

| # | 检查 / Check | 做法 / How |
|---|---|---|
| 1 | Python 语法 | `runtime\python.exe -m py_compile server.py core\*.py tools\init_check.py` |
| 2 | JS 语法 | `node --check web\app.js` 与 `node --check web\i18n.js` |
| 3 | 内置解释器 | `runtime\python.exe -V` 应为 `Python 3.13.14` |
| 4 | 环境自检 | 双击 `setup.bat` 或 `runtime\python.exe tools\init_check.py`（只读，除自动建目录外不写文件） |
| 5 | 冷启动 | 用 `runtime\python.exe server.py --port <临时端口>` 启动；检查登录页 200、静态资源 200、未登录 `/api/state` 401、默认账号登录 200、`/api/state` 含 `envIssues`、自动创建 `data/` 等目录 |
| 6 | 界面回归 | 真实浏览器打开 UI：中/英切换（含 `document.title`、toast、重置弹窗清单）、亮/暗主题、任务中心、详情抽屉、红色环境横幅、无横向溢出 |
| 7 | 环境与错误提示 | 故意让 VMware 路径失效 / 无 ISO，确认启动控制台打印问题清单、界面顶部横幅写明原因与「去设置」入口、`run.bat` 失败分支给出查看完整报错的命令 |
| 8 | 干净度 | `git status --short` 为空；`git ls-files` 中不含 `data/`、`logs/`、`vms/`、`seeds/`、`docs/`、`临时/`、`.workbuddy/`、`__pycache__/`、`*.pyc`、`*.log`、测试/回归/验收脚本 |
| 9 | 文档 | 6 份 md 的中→英边界中文行末尾两个空格；相对链接与截图资源无死链 |
| 10 | 发布包 | 从 GitHub 下载 ZIP 解压到**含空格与中文的路径**，确认 `run.bat` 为 CRLF + 纯 ASCII、`"%PY%"` 引号完好、`runtime/` 完整，双击 `run.bat` 能起服务、`stop.bat` 能停 |
| 11 | 线上 | `catllx.github.io/VMForge-Studio/` 与 `/index-en.html` 均 200；raw `README.md` 与本地 MD5 一致 |

历史结论（脚本已删，结论仍有效）：10 个 ISO 逐一实测装机通过；4 种网段（`192.168.11.0/24`、`172.16.5.0/24`、`10.20.30.0/24`、`172.16.0.0/16`）动态适配 28/28；20 台并发删除端到端 2.14s；clone 后冷启动 20/20；展示页 17/17、英文页 16/16、环境横幅 13/13；GitHub ZIP 下载逐文件比对 0 处差异。详见 `opensource/COMPATIBILITY.md` 与 `README.md` 第 11 节。

---

## 7. 必须遵守的边界与坑 / Do Not

### 7.1 架构边界

| 简体中文 | English |
|---|---|
| 只用 Python 标准库与浏览器原生 API；不引入 pip 包、前端框架/构建步骤、数据库（SQLite 曾被明确否决）。 | Stdlib-only Python + native browser APIs; no pip packages, frontend framework/build step or database (SQLite was explicitly rejected). |
| 明确不做的范围：性能监控平台、公司级/多用户功能、Linked Clone、**作者本机以外的 ISO 不做无人值守适配**（能装即可）。 | Out of scope: performance-monitoring platform, enterprise/multi-user features, Linked Clone, and **no unattended-install adaptation for ISOs beyond the author's local set** (manual install is fine). |
| 不要把服务做成 Windows 服务 / 开机自启：Session 0 中 `vmrun` / `vmcli` 恒返回 `rc=5`，功能全废。 | Never run as a Windows service / auto-start: in Session 0 `vmrun`/`vmcli` always return `rc=5`. |
| 代码与运行数据分离；所有可配置路径走 `env.settings()`，不写死盘符、用户名、安装路径。 | Keep code and runtime data separate; all configurable paths go through `env.settings()` — no hardcoded drives, usernames or install paths. |
| **不要硬编码网段，也不要改本机 `vmnetdhcp.conf`**：`net_info()` / `read_vmnet_conf()` 动态读取，读不到时明确 `RuntimeError`，绝不回退 `192.168.88.*`。 | **Never hardcode a subnet and never edit the machine's `vmnetdhcp.conf`**: `net_info()` / `read_vmnet_conf()` read it dynamically and raise a clear error instead of falling back to a fixed subnet. |

### 7.2 发布与文件处理

| 简体中文 | English |
|---|---|
| 上传内容要干净：不提交 `data/`、`logs/`、`vms/`、`seeds/`、`临时/`、`__pycache__/`、`*.pyc`、`*.log`、内部验收报告、测试/回归/临时补丁脚本。 | Keep uploads clean: never commit runtime data, internal acceptance reports, test/regression/one-off scripts. |
| `runtime/` 与 `web/novnc/` **必须随包分发**（否则「下载即用」失效），不要加进 `.gitignore`；`runtime/LICENSE.txt` 与 `web/novnc/LICENSE.txt` 不能删。 | `runtime/` and `web/novnc/` **must ship** (otherwise "download and use" breaks); do not ignore them and keep their LICENSE files. |
| `.gitattributes` 规则：`.py/.js/.html/.css/.md/.json/.txt` 仓库内 LF；`.bat/.cmd` `text eol=crlf`；`.exe/.dll/.pyd/.png` 与 `runtime/**` 标 `binary`。GitHub 的 Download ZIP 走 `git archive`，会正确导出 CRLF 的 bat。 | `.gitattributes` rules: text files LF in repo; `.bat/.cmd` `eol=crlf`; binaries and `runtime/**` marked `binary`. GitHub's Download ZIP uses `git archive` and correctly exports CRLF bats. |
| 三个 bat 的提示必须是**纯 ASCII + CRLF**：CMD 在 `chcp 65001` 下解析长中文行会字节错位；加 UTF-8 BOM 会让 `@echo off` 失效。中文提示由 Python 自检输出。 | The three bats must be **pure ASCII + CRLF**: CMD under `chcp 65001` mis-parses long Chinese lines; a UTF-8 BOM breaks `@echo off`. Chinese output comes from the Python preflight. |
| bat 里调用解释器要写 `"%PY%"` / `start "" "%PYW%" ...`（路径含空格必须加引号）；`run.bat` 用轮询 58888 而非固定 `ping` 延时判断启动成功。 | Quote interpreter calls (`"%PY%"`, `start "" "%PYW%" ...`) because paths may contain spaces; `run.bat` polls port 58888 instead of a fixed delay. |
| Markdown 双语边界：中文行末尾**两个空格**实现 GFM 硬换行（`<br>`），否则中英挤成一段；表格、标题、列表、代码围栏、目录树不动。 | Markdown bilingual boundaries: **two trailing spaces** on the Chinese line for a GFM hard break; leave tables, headings, lists, code fences and trees alone. |
| **编辑器/预览面板打开 README.md 会自动整篇格式化**（badge 拆行、`<br>`→`<br />`、表格列宽对齐、加空行）。改 README 前先用 `git show HEAD:README.md` 取基线，字符串层定点替换后以 bytes 写回，再核对 diff 只有预期行。 | **The editor/preview panel auto-formats the whole README** when open (splits badges, rewrites `<br>`, aligns table columns, adds blank lines). Rebuild from `git show HEAD:README.md`, apply targeted string replacements, write bytes back, and verify the diff. |

### 7.3 代码层坑（详见 `opensource/DEVELOPMENT.md` 第 9 节）

| 简体中文 | English |
|---|---|
| 每次 `vmrun list` 约 0.6–0.7s：批量操作复用 `running_paths(force=True)` 快照，不要每台各查一次。 | Each `vmrun list` costs ~0.6–0.7s: reuse one `running_paths(force=True)` snapshot in batch ops. |
| `inventory.vmls` / `vms.json` / `vmnetdhcp.conf` 是共享文件，并发写会互相覆盖；`batch_delete` 已做到各写一次，别退回逐台写。 | `inventory.vmls`, `vms.json`, `vmnetdhcp.conf` are shared; `batch_delete` writes each once — do not regress. |
| 删除 VM 必须同时清 `vms.json` 元数据、`inventory.vmls` 注册项与 DHCP 绑定，否则该 IP 永远显示「已占用」。 | Deleting a VM must clear metadata, inventory entry and DHCP binding, or the IP stays "occupied". |
| 无 VMware Tools 的机器用 `check_tools(vmx, timeout=6)` 短探测后直接 hard 关机，别等 25s soft 超时。 | For VMs without Tools, use `check_tools(vmx, timeout=6)` then hard power-off instead of waiting 25s. |
| VNC 端口池耗尽时 `alloc_vnc_port()` 返回 `None` 并明确报错，绝不静默复用 5900；开机按需分配、关机 `vnc_release()`。 | `alloc_vnc_port()` returns `None` and errors when the pool is exhausted — never silently reuse 5900; allocate on power-on, release on power-off. |
| `i18n.js` 的 `MutationObserver` 必须只在值变化时赋值，否则自触发死循环；切回中文靠 `data-i18n-zh-*`；`app.js` 重设 `document.title` 时两处要同步。 | `i18n.js` must assign only on change (otherwise the observer loops); Chinese restore uses `data-i18n-zh-*`; keep `document.title` in sync in both places. |
| 登录页加载的静态资源必须匿名可访问，否则 302 到登录页会被当脚本解析。 | Login-page static assets must be anonymously accessible, or the 302 gets parsed as a script. |
| 固定 IP 需要重启 `VMnetDHCP` 服务；失败时用管理员身份运行 `run.bat`。 | Fixed IPs require restarting the `VMnetDHCP` service; run `run.bat` as Administrator if it fails. |

### 7.4 协议边界

| 简体中文 | English |
|---|---|
| 衍生作品仍须遵守 **PolyForm Noncommercial 1.0.0** 的非商业限制，并随附许可证与 `Required Notice` 版权行；不要擅自改成 MIT / Apache / GPL。 | Derivative works remain under the **PolyForm Noncommercial 1.0.0** noncommercial terms, with the license and `Required Notice` line attached; do not relicense as MIT/Apache/GPL. |
| 商业使用（含公司内部、付费托管、随商业产品分发）需向作者取得书面授权；联系入口见 `NOTICE.md`。 | Commercial use (internal corporate, paid hosting, bundling with commercial products) needs written permission; see `NOTICE.md`. |

---

## 8. 需要人工参与 / 交互的环节 / Human Steps

| 简体中文 | English |
|---|---|
| 首次配置向导：确认 VMware 安装目录、虚拟机存放目录、ISO 目录并保存。 | First-run wizard: confirm the VMware install dir, VM root dirs and ISO dirs. |
| Debian 13 自动 GRUB 引导参数注入失败时，需要手动在控制台继续安装。 | If automatic Debian 13 GRUB injection fails, finish the install manually in the console. |
| 未识别的 ISO、Windows 客户机、无 VMware Tools 的 guest 通道走手动安装/交互。 | Unrecognised ISOs, Windows guests and guests without VMware Tools need manual install/interaction. |
| 涉及 DHCP/防火墙/服务重启的操作可能需要管理员权限；图形安装界面本身靠 noVNC 人工操作。 | DHCP/firewall/service operations may need Administrator rights; graphical installers are operated by hand via noVNC. |
| 用户登录与安全：首次登录后应修改默认密码；服务默认 `0.0.0.0:58888`，同网段可达者能控制虚拟机，暴露前需改密码并配置防火墙。 | Change the default password after first login; the service binds `0.0.0.0:58888`, so secure it before any exposure. |

---

## 9. 文档索引 / Where to Look

| 文件 | 内容 |
|---|---|
| `handoff.md`（本文件） | 交接状态、两目录关系、代码地图、续开发流程、验证清单、边界与坑 |
| `README.md` | 中英双语主文档：快速开始、账号与安全、功能、机制、目录结构、部署迁移、故障排查、限制、接口速查、开发、贡献、许可证 |
| `opensource/DEVELOPMENT.md` | 二开说明：架构 mermaid、模块地图、请求链路、Job 模型、数据文件、5 类扩展实战、调试、常见坑、编码约定 |
| `opensource/FEATURES.md` | 中英功能介绍与界面导览（引用 11 张截图） |
| `opensource/COMPATIBILITY.md` | 通用性、作者开发环境（example）、10 个 ISO 适配范围、需人工交互环节、跨网段动态读取 |
| `opensource/README.md` | 发布指南：检查清单、仓库文件清单、`runtime/` 说明、clone 后快速使用、推送命令、Pages 开启、许可证 FAQ |
| `opensource/screenshots/` | 11 张中英/亮暗/登录/创建/任务中心/noVNC/详情/重置截图 |
| `NOTICE.md` / `LICENSE` | 通俗许可说明与 PolyForm Noncommercial 1.0.0 全文 |
| `index.html` / `index-en.html` | GitHub Pages 双语展示页与独立英文页（自带中英切换、亮暗主题、11 张截图画廊、架构图） |
| `D:\VMForge Studio\使用说明.txt` | 自用包中文使用说明 |

---

## 10. 给接手者（人或 AI）的提示 / Notes for the Next Maintainer

| 简体中文 | English |
|---|---|
| 用户是运维工程师，非开发；沟通用**中文**，涉及方案、原因、风险时**先说明白再动手**（历史上明确要求过「先不要开发 先说明白了」）。 | The user is in ops, not a dev; communicate in **Chinese** and **explain the approach, reasons and risks before acting**. |
| 不喜欢无谓改动：说过「已经是双语的就别改了」「更新 readme 即可，其他的不用动」。改动范围尽量收窄，改完给出精确 diff/结论。 | Avoid unnecessary changes ("don't touch what is already bilingual", "only update the README"). Keep diffs minimal and report them precisely. |
| 不擅自修改本机系统环境、网络配置；涉及危险操作要先列影响清单并二次确认；上传内容必须干净。 | Never modify the machine's system/network config unasked; list impact and ask twice before destructive ops; keep uploads clean. |
| 界面要求：亮暗主题统一、中英切换彻底（含 title / toast / 弹窗），文案不要让人混淆，报错要醒目且给出可操作入口，不能让使用者自己猜。 | UI expectations: consistent light/dark theme, complete zh/en switch (title/toast/dialogs), unambiguous copy, prominent actionable errors. |
| 项目已画句号，**当前没有待办**。GitHub 发布、Pages、双语文档、英文展示页、干净度验证均已完成。 | The project is closed with **no pending work**: release, Pages, bilingual docs, English showcase and clean-package verification are all done. |

---

## English Abstract

VMForge Studio 2.0.0 is a delivered, published, stdlib-only local VMware Workstation web console (Python 3.13.14 bundled, no database, offline). `D:\VMForge Studio-open-source` is the canonical git repo mirrored at <https://github.com/Catllx/VMForge-Studio> (branch `main`); `D:\VMForge Studio` is a Chinese-only self-use instance holding real runtime data. All other development folders were removed, so this handoff is the single entry point for future work. It records the final state, runtime facts (ports 58888/58889, `admin` / `qwe123R!`, dynamic VMware virtual-network discovery), the code map (`server.py` + 12 `core/` modules + `web/`), the Job model and data files, the exact git workflow on a machine without system-level git, a verification checklist, hard architectural and licensing constraints (PolyForm Noncommercial 1.0.0), known pitfalls (Session 0 `rc=5`, no hardcoded subnet, ASCII+CRLF bats, GFM hard line breaks, editor auto-formatting of README), and where to find the bilingual docs. No pending work remains.
