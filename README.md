# VMForge Studio

> **在线展示页**：<https://catllx.github.io/VMForge-Studio/> · **英文版**：<https://catllx.github.io/VMForge-Studio/index-en.html>  
> **Live showcase**: <https://catllx.github.io/VMForge-Studio/> · **English**: <https://catllx.github.io/VMForge-Studio/index-en.html>

> **中文**：本人是运维工程师而非开发，代码全由 AI 生成，仅做功能验收、未做代码审阅，所以使用了这样的开源协议，若不介意，欢迎任意取用与二开，无需联系作者获得书面同意。  
> **EN**: I'm in ops, not a dev — all code here is AI-generated, with feature-level acceptance only and no code review; that's why I chose this license. If that's fine with you, use and modify it freely, with no need to contact the author for written permission.

> **本地 VMware Workstation 虚拟化控制台 / Local VMware Workstation Console**
> **2.0.0** · 纯 Python 标准库 / Pure Python stdlib · 零第三方依赖 / No third-party dependencies · 无需数据库 / No database · 内置绿色版 Python / Bundled portable Python

![Python](https://img.shields.io/badge/Python-3.9%2B-blue) ![Deps](https://img.shields.io/badge/dependencies-none-brightgreen) ![Platform](https://img.shields.io/badge/platform-Windows-lightgrey) ![Version](https://img.shields.io/badge/version-2.0.0-blue)

**中文**：在一台 Windows 机器上，用浏览器批量管理本地 Linux 虚拟机 —— 建机、固定 IP、无人值守装机、完整克隆、批量开关机/快照、磁盘扩容、浏览器实时画面（noVNC），点几下就能完成。登录后使用，无需联网。  
**EN**: A local web console for batch-managing Linux VMs on a single Windows machine: create VMs, assign fixed IPs, install OS unattended, full clone, batch power/snapshot, resize disks, and view live screens in the browser (noVNC). Login-protected, fully offline.

![界面 / UI · 暗色主题 / Dark theme](opensource/screenshots/dashboard-dark.png)

| 简体中文 | English |
|---|---|
| **功能介绍（含截图）**：[opensource/FEATURES.md](opensource/FEATURES.md) | **Feature tour (with screenshots)**: [opensource/FEATURES.md](opensource/FEATURES.md) |
| **在线展示页**：<https://catllx.github.io/VMForge-Studio/> · [英文版](https://catllx.github.io/VMForge-Studio/index-en.html) · 源码 [index.html](index.html) | **Live showcase**: <https://catllx.github.io/VMForge-Studio/> · [English version](https://catllx.github.io/VMForge-Studio/index-en.html) · source [index.html](index.html) |
| **二开说明**：[opensource/DEVELOPMENT.md](opensource/DEVELOPMENT.md) · **发布指南**：[opensource/README.md](opensource/README.md) | **Developer guide**: [opensource/DEVELOPMENT.md](opensource/DEVELOPMENT.md) · **Publishing guide**: [opensource/README.md](opensource/README.md) |
| 本文件采用**中英对照**：每个小节标题、表格单元与说明均同时给出中文与英文；代码、路径与命令保持原样。 | This document is **bilingual**: section titles, table cells and descriptions are given in both Chinese and English; code, paths and commands stay as-is. |

---

## 目录 / Table of Contents

1. [快速开始 / Quick Start](#1-快速开始--quick-start)
2. [账号与安全 / Accounts & Security](#2-账号与安全--accounts--security)
3. [功能 / Features](#3-功能--features)
4. [核心机制 / How It Works](#4-核心机制--how-it-works)
5. [与 VMware 一致的规则 / VMware-Compatible Rules](#5-与-vmware-一致的规则--vmware-compatible-rules)
6. [目录结构 / Project Layout](#6-目录结构--project-layout)
7. [部署与迁移 / Deploy & Migrate](#7-部署与迁移--deploy--migrate)
8. [故障排查 / Troubleshooting](#8-故障排查--troubleshooting)
9. [已知限制 / Known Limitations](#9-已知限制--known-limitations)
10. [接口速查 / API Reference](#10-接口速查--api-reference)
11. [开发 / Development](#11-开发--development)
12. [贡献 / Contributing](#12-贡献--contributing)
13. [许可证 / License](#13-许可证--license)
14. [致谢 / Acknowledgements](#14-致谢--acknowledgements)

---

## 1. 快速开始 / Quick Start

**中文**：前置条件 —— 已安装 **VMware Workstation Pro 17+**（实测 17.x / 26.0.1），且至少成功开机过一台虚拟机。不需要安装 Python、不需要数据库、不需要联网。  
**EN**: Prerequisites — **VMware Workstation Pro 17+** installed (tested on 17.x / 26.0.1) and at least one VM successfully powered on once. No Python install, no database, no internet needed.

| # | 简体中文 | English |
|---|---|---|
| 1 | 双击 `run.bat`，自动打开 <http://127.0.0.1:58888/login> | Double-click `run.bat`; it opens <http://127.0.0.1:58888/login> |
| 2 | 用默认管理账号 `admin` / `qwe123R!` 登录（首次启动自动初始化，密码以 PBKDF2 哈希存于 `data/users.json`） | Sign in with `admin` / `qwe123R!` (auto-initialized on first start; PBKDF2 hash in `data/users.json`) |
| 3 | **首次配置向导**自动弹出：确认 VMware 安装目录、虚拟机存放目录、ISO 目录并保存 | The **first-run wizard** pops up: confirm the VMware install dir, VM root dirs and ISO dirs, then save |
| 4 | 右上角「+ 新建虚拟机」→ 选 ISO → 填数量、主机名、IP 段 → 开始；在「任务中心」看逐台真实进度 | Click "+ New VM" → pick an ISO → set count, hostname and IP range → start; watch per-VM progress in the Job Center |
| 5 | 装完点列表中的 IP 直接 SSH（客户机账号 `labadmin` / `qwe123R!`），或点「详情」看控制台、快照、磁盘 | SSH straight to the IP (`labadmin` / `qwe123R!`), or open "Details" for console, snapshots and disks |
| 6 | 关闭界面：双击 `stop.bat`（只停管理服务，**不会**关闭任何虚拟机） | To stop: double-click `stop.bat` (stops the service only; **no** VM is powered off) |

**中文**：右上角 `◐ 主题` 切换亮色/暗色，`EN / 中文` 切换界面语言（偏好存 localStorage，刷新与登录页同步生效）。任务标题、阶段、日志与虚拟机数据属于运行数据，保持原文不翻译。  
**EN**: Toggle light/dark with `◐ Theme` and switch UI language with `EN / 中文` (persisted in localStorage, applied on refresh and on the login page). Job titles, stages, logs and VM data are runtime data and stay untranslated.

> **中文**：VMnetDHCP 服务重启失败时，用管理员身份运行 `run.bat`（固定 IP 需要它）。忘记管理密码可执行 `python server.py --reset-password 新密码`。  
> **EN**: If restarting VMnetDHCP fails, run `run.bat` as Administrator (fixed IPs need it). To reset the admin password: `python server.py --reset-password NEW_PASSWORD`.

---

## 2. 账号与安全 / Accounts & Security

| 用途 / Purpose | 默认值 / Default | 存储 / Storage |
|---|---|---|
| 管理界面登录<br>Web console login | `admin` / `qwe123R!` | `data/users.json`（PBKDF2-HMAC-SHA256, 26 万次迭代 / 260k iterations）+ `data/sessions.json`（会话 token 只存哈希 / hashed session tokens only） |
| 虚拟机内 SSH 用户<br>In-guest SSH user | `labadmin` / `qwe123R!`（免密 sudo / passwordless sudo） | 各系统应答文件 / unattended answer files；root 默认锁定 / root locked by default |
| root 密码（点「一键提权」后）<br>root password (after "Enable root") | `qwer123R!` | 同上 / same as above |
| 测试普通用户<br>Test user | `test` / `qwe123` | 无 sudo，可再「授予 sudo」/ no sudo until "Grant sudo" |

**中文**：会话 12 小时有效，Cookie `vmsid`（HttpOnly / SameSite=Lax），也支持 Bearer token；连续 5 次密码错误锁定 60 秒；未登录访问任何页面或 `/api/*` 会跳登录页或返回 401。  
**EN**: Sessions last 12 hours via the `vmsid` cookie (HttpOnly / SameSite=Lax); Bearer tokens are also supported. Five consecutive failed logins trigger a 60-second lockout. Unauthenticated page/API access redirects to login or returns 401.

> **中文（开源使用前必读）**：服务默认监听 `0.0.0.0:58888`，同一局域网内可访问该端口的人都能操作你的虚拟机。**公开仓库/共享网络前请务必**：① 首次登录后立刻修改默认管理密码；② 用防火墙限制 58888/58889 的来源；③ 不要在生产或含敏感数据的机器上直接暴露。默认账号仅为本地单机实验设计。
> **EN (read before publishing)**: The service binds `0.0.0.0:58888` by default — anyone on the same LAN who can reach that port can control your VMs. **Before exposing it**: (1) change the default admin password immediately, (2) firewall ports 58888/58889, (3) never expose it on a machine holding sensitive data. The default credentials are for a local, single-user lab only.

---

## 3. 功能 / Features

### 3.1 批量操作 / Batch actions（列表勾选后点顶部按钮 / select rows, then use the toolbar）

| 功能 / Feature | 说明 / Description |
|---|---|
| 开机 / 关机 / 强制关机 / 重启 / 挂起<br>Power on / off / force off / reset / suspend | 并发执行，任务中心逐台显示成功或失败 / Runs concurrently; per-VM results in the Job Center |
| 一键快照<br>Snapshot all | 多台同时打快照，默认名 `snap-<时间戳>` / Snapshots all selected VMs at once |
| 读取 IP<br>Read IP | Tools 优先 → DHCP 租约 → 探 22 端口，不依赖 Tools 也能拿到 / Tools first, then DHCP lease, then port 22 probe |
| 建普通用户 / 授予 sudo<br>Add user / Grant sudo | 批量创建无 sudo 的普通用户，再批量授予免密 sudo（需开机、系统一致、Tools 在线）/ Needs powered-on, same-OS VMs with VMware Tools |
| 一键提权 / 关闭 root<br>Enable / disable root | 批量放开或收回 root 密码登录 / Toggle root password login in batch |
| 执行命令<br>Run command | 在多台虚拟机里跑同一条 shell 命令并回显 / Run one shell command across VMs and show output |
| 删除<br>Delete | 整个虚拟机目录移入**回收站**，可还原；IP 与 DHCP 绑定同步释放 / Moves the VM folder to the **Recycle Bin** (restorable) and frees its IP/binding |
| 扫描虚拟机<br>Scan VMs | 扫描已配置根目录里的 `.vmx`（含手动安装的）并纳入管理；单个坏 `.vmx` 不拖垮整次扫描 / Adopts existing `.vmx` files; a broken one is isolated |

### 3.2 单台（点行尾「详情」）/ Per-VM (click "Details")

| 功能 / Feature | 说明 / Description |
|---|---|
| 硬件<br>Hardware | CPU / 内存 / 网卡模式 / 挂载或卸载 ISO（需关机）/ CPU, RAM, NIC mode, attach/detach ISO (VM must be off) |
| 磁盘<br>Disks | 扩容、新增第二/第三块盘、移除、整理（defrag）、压缩（shrink）/ Expand, add, remove, defrag, shrink |
| 快照<br>Snapshots | 创建 / 恢复 / 删除 / 列表 / Create, revert, delete, list |
| 完整克隆<br>Full clone | 向导式克隆，支持名称、目录、批量台数、IP 段、开机与身份初始化 / Wizard with count, dir, IP range, power-on and identity init |
| 浏览器实时画面<br>Live browser screen | noVNC 1.5，可全屏、鼠标键盘操作、发送文本；走 VMware 原生 VNC（`RemoteDisplay.vnc.*`），**不需要 Tools**/ Full-screen noVNC 1.5 with keyboard/mouse; powered by VMware's native VNC, **no Tools needed** |
| 其它<br>Misc | 重命名、打开 Workstation 窗口、打开所在目录、备注 / Rename, open Workstation window, open folder, notes |

**中文**：VNC 端口在 `5900–5959` 内**按需分配**：开机时占用、关机后释放，因此本地 100+ 台虚拟机而同时只开几台也不会耗尽端口；分配时探测系统实际占用，避免与其它程序/另一个 VMware 实例冲突。WebSocket 复用 58888 的 `/ws/vnc`，不额外开端口。  
**EN**: VNC ports are allocated **on demand** from `5900–5959`: taken on power-on, released on power-off, so 100+ local VMs with only a few running never exhaust the pool. Real system port usage is probed to avoid conflicts. The WebSocket reuses 58888 at `/ws/vnc` — no extra port.

### 3.3 创建向导 / Creation wizard

- 一次创建 N 台同一镜像（1–50），每台一个独立任务目标（阶段/状态/日志）/ Create N VMs (1–50) from one ISO, each with its own target stage/state/logs.
- 主机名 = 虚拟机显示名 = 文件夹名；IP 段按向导里显示的**本机实际网段**填写（格式 `<本机网段>.100-103`）、单 IP 或留空自动分配 / Hostname = display name = folder name; fill the IP range with **your actual subnet shown in the wizard** (format `<your-subnet>.100-103`), a single IP, or leave blank for auto-assign.
- **已占用的 IP 不会再分配**，规划预览标红写明占用者；地址不够直接拒绝并列出明细 / Occupied IPs are never reused; the planner marks them in red with the owner and refuses when the pool is short.
- 高级选项：时区、安装 open-vm-tools（默认关）、建基线快照（默认关）/ Advanced: timezone, install open-vm-tools (off by default), baseline snapshot (off by default).
- 装完记录耗时、自动回填 IP、弹出安装介质（避免下次开机又进安装器）/ Records install time, backfills IP, ejects the ISO so the next boot won't re-enter the installer.

### 3.4 任务中心 / Job Center

**中文**：左侧任务卡片（名称、状态、真实进度条、耗时），右侧详情（**每台目标机独立的阶段/状态/消息**、完整日志、错误原因）。任务持久化在 `data/jobs.json`，重启服务后仍可查看最近历史；上次未结束的任务标为「已中断」，不会假装还在跑。  
**EN**: Left: job cards (title, status, real progress bar, elapsed). Right: **per-VM stage/state/message**, full logs and error reasons. Jobs persist in `data/jobs.json`; unfinished jobs from a previous run are marked "Interrupted" instead of pretending to run forever.

- 进度按「已完成目标数 / 总目标数」计算，**不编造百分比**；日志显示磁盘实际增长 MB 等真实信号 / Progress = finished targets / total targets — **no fabricated percentages**; logs show real signals like disk growth in MB.
- 安装等待内置**看门狗**：300 秒无实际进展自动诊断（虚拟机状态、磁盘、IP/22 端口、Tools、控制台画面）/ A **watchdog** diagnoses stalls after 300s with no real progress (VM state, disk, IP/port 22, Tools, console frame).
- 批量建机、电源/快照/删除、克隆走同一套任务模型 / Creation, power, snapshot, delete and clone all share this job model.
- 「清理历史任务」清掉已完成/失败/中断记录（执行中的保留）；「一键重置环境」先列**影响清单**并签发一次性令牌，勾选确认 + 二次确认后才执行 / "Clear job history" removes finished/failed/interrupted jobs (running ones stay); "Reset environment" first shows an **impact list**, issues a one-time token, and requires a checkbox plus a second confirmation.

### 3.5 环境重置与删除提速 / Environment reset & faster deletion

| 项目 / Item | 说明 / Description |
|---|---|
| 一键重置 · 干净可用环境<br>Reset · clean environment | 删除全部虚拟机 + 清空任务与运行数据（推荐）/ Delete all VMs + clear jobs and runtime data (recommended) |
| 一键重置 · 只清历史<br>Reset · history only | 保留虚拟机，仅清任务 / 报告 / 缓存 / Keep all VMs; clear jobs, reports and caches only |
| 始终保留<br>Always kept | `settings.json`、`users.json`、`sessions.json` —— 重置后无需重新登录或重配路径 / No re-login or path reconfiguration after reset |
| 回收站<br>Recycle Bin | 虚拟机目录一律移入回收站（可还原）；「同时清空回收站」默认关闭且不可撤销 / VM folders always go to the Recycle Bin (restorable); "empty Recycle Bin" is opt-in and irreversible |
| 删除后 IP<br>IP after delete | 统一清 `vms.json` 元数据、`inventory.vmls` 注册项与 `vmnetdhcp.conf` 绑定，同 IP 可立即再分配 / Metadata, inventory entry and DHCP binding are cleared together; the IP is immediately reusable |
| 批量删除提速<br>Faster batch delete | 一次 `vmrun list` 快照 + 最多 5 台并发 + 三个共享文件各写一次；20 台测试机实测 2.14s（并发 5）/ 2.39s（并发 1），旧串行逻辑在真实机器上约 2 分 32 秒 / One `vmrun list` snapshot, up to 5 parallel deletions, one write per shared file; 20 test VMs: 2.14s (5 workers) vs 2.39s (serial) vs ~2m32s for the old serial path on real VMs |

---

### 3.6 界面一览 / Screenshots

![暗色主界面 · 20 台虚拟机 / Dark dashboard, 20 VMs](opensource/screenshots/dashboard-dark.png)

<details>
<summary><b>展开更多截图 / More screenshots</b> — 亮色主题 · 英文界面 · 新建 · 任务中心 · 实时画面 · 详情 · 一键重置</summary>

**亮色主题 / 英文界面 · Light theme / English UI**

<img src="opensource/screenshots/dashboard-light.png" width="430" alt="Light theme">
<img src="opensource/screenshots/dashboard-en.png" width="430" alt="English UI">

**新建虚拟机 / 任务中心 · Create VM / Job Center**

<img src="opensource/screenshots/create-vm.png" width="430" alt="Create VM">
<img src="opensource/screenshots/job-center.png" width="430" alt="Job Center">

**详情 + noVNC 实时画面 / 一键重置 · Details + live noVNC / Reset**

<img src="opensource/screenshots/console-novnc.png" width="430" alt="noVNC">
<img src="opensource/screenshots/reset-zh.png" width="430" alt="Reset">

中文：全部截图位于 [opensource/screenshots/](opensource/screenshots/)，含中/英文界面与亮/暗主题。  
EN: All shots live in [opensource/screenshots/](opensource/screenshots/), covering both languages and both themes.

</details>

---

## 4. 核心机制 / How It Works

### 4.1 固定 IP / Fixed IPs

1. **虚拟机侧 / Guest**: 应答文件里直接写入静态 IP / 掩码 / 网关 / DNS（装完即固定 IP）/ The answer file writes static IP / mask / gateway / DNS, so the VM has a fixed IP right after install.
2. **宿主侧 / Host**: 自动往 `C:\ProgramData\VMware\vmnetdhcp.conf` 写 `host` 绑定（MAC ↔ IP）并重启 VMnetDHCP / A `host` block (MAC ↔ IP) is written to `vmnetdhcp.conf` and VMnetDHCP is restarted.

**中文**：每台分配固定 MAC（`00:50:56:2a:xx:xx`，VMware 手动地址段），IP 冲突自动排除。  
**EN**: Each VM gets a fixed MAC in VMware's manual range `00:50:56:2a:xx:xx`; IP conflicts are excluded automatically.

### 4.2 无人值守支持矩阵 / Unattended install matrix (tested)

| 系统 / OS | 机制 / Mechanism | 状态 / Status |
|---|---|---|
| Rocky Linux 9 / 10 | Anaconda kickstart（OEMDRV 卷标 ISO 自动加载 / auto-loaded via OEMDRV ISO） |  全自动 / Fully automatic |
| AlmaLinux 9 / 10 | 同上 / Same as above |  全自动 / Fully automatic |
| openEuler 24.03 LTS SP4 | 同上 / Same as above |  全自动（大镜像更慢 / larger image, slower） |
| 银河麒麟 V10 SP3 / V11<br>Kylin V10 SP3 / V11 | 同上（Anaconda 内核 / Anaconda kernel） |  全自动 / Fully automatic |
| Ubuntu Server 24.04 / 26.04 | Subiquity autoinstall（CIDATA 卷标 ISO / CIDATA ISO） |  全自动（有已知项 / see Known Limitations） |
| Debian 13 | preseed + **GRUB 引导参数注入 + 内置 HTTP 发布** / preseed + **GRUB parameter injection + built-in HTTP** |  全自动 / Fully automatic |
| Windows | `autounattend.xml` |  未内置，手动安装 / Not built in; install manually |

**中文**：Debian 安装器不会自动读第二张光盘上的 preseed。本工具开机后经 VMware 原生 VNC 检测 GRUB 菜单 → 切命令行 → 注入 `linux /install.amd/vmlinuz auto=true priority=critical preseed/url=http://<host>:58888/install/preseed/<token>.cfg` → `initrd` → `boot`；应答文件由内置 HTTP 服务以随机 token 文件名提供。**不需要改原 ISO、不需要敲任何键**。引导参数与回调地址用 VMnet8 宿主机地址（`hostIp`，从使用者本机 `vmnetdhcp.conf` 动态读取），服务监听 `0.0.0.0`；实测 NAT 客户机可访问 hostIp 的 58888/58889，而 NAT 网关地址不通。  
**EN**: The Debian installer does not auto-read preseed from a second CD. After power-on, the tool detects the GRUB menu over VMware's native VNC, switches to the command line, injects `linux /install.amd/vmlinuz auto=true priority=critical preseed/url=http://<host>:58888/install/preseed/<token>.cfg` → `initrd` → `boot`; the answer file is served over the built-in HTTP server under a random token. **No ISO modification, no keystrokes.** Boot parameters and callbacks use the VMnet8 host address (`hostIp`, read dynamically from the local `vmnetdhcp.conf`) with the service bound to `0.0.0.0`; NAT guests can reach `hostIp:58888/58889`, while the NAT gateway address is unreachable.

**中文（装机提速与完成判定 / 2026-12）**：  
- **跳过菜单等待与光盘自检**：Rocky / AlmaLinux / openEuler / 麒麟等 Anaconda 安装盘的 GRUB 菜单默认停 60 秒，部分默认项还是「Test this media & install …」（整盘校验多花十几秒）。工具纯标准库读取 ISO 内 `grub.cfg`，开机后经 VMware 原生 VNC 键盘按 ↑（按需）+ 回车选中「Install …」，约 9 秒即进入安装器；Ubuntu live-server 的 GRUB 默认等 30 秒，同样自动回车（实测 13 秒内进入安装器）。失败也不影响，只是退回默认等待。  
- **按“真正能登录”判定完成**：应答文件（kickstart `%post` / Ubuntu `late-commands` / Debian `late_command`）给目标系统注入一次性 `vmforge-install-report` systemd 服务；装好的系统重启首次启动、连上网络后回调宿主机 `http://<hostIp>:58889/api/install/report`（带 token/主机名/IP/发行版），宿主机收到回报并确认 SSH 22 真正可连才记为安装完成、写入真实耗时。不再把安装器中途提前监听 22 端口误判成“装完”；回调脚本自动在 curl / wget / python3 / bash `/dev/tcp` 中择优，不依赖单一工具。  
- **Ubuntu 安装阶段彻底断网（最快方案）**：subiquity 只有 `has_network`（= 有无默认路由）一个开关——为真就在重启前联网做 mirror 探测、OEM 元包加载、下载并安装几十个安全更新。autoinstall 里把 `network` 留空（`ethernets: {}`）让安装阶段没有默认路由，`has_network=False`，这些联网步骤全部跳过，这就是手动装「Continue without network」快的真正原因。目标系统真正的静态 IP 由 `late-commands` 写进 `/etc/netplan/99-vmforge.yaml`，装好首次启动才生效，因此回调与 SSH 完全不受影响。安装阶段只从 ISO 装内置的 openssh-server；open-vm-tools / curl / chrony 不在 ISO 里，改由首次启动的 systemd oneshot 联网补装，并恢复 security 源供日后手动 `apt update`。实测 Ubuntu 24.04 从 22 分 08 秒 → 11 分 44 秒 → **4 分 12 秒**，26.04 从 26 分 35 秒 → 19 分 33 秒 → **5 分 15 秒**；装好的系统已验证 SSH 可登录、IP/路由正确、open-vm-tools 已装好、guest 快通道正常，openssh 保持 ISO 原版（未被在线升级）。  
- **批量 guest 操作合并往返**：建普通用户 / 授予 sudo / root 提权 / 关闭 root 登录把每台的全部步骤合成一段内联脚本，**只调用一次 vmrun**，脚本执行结果用 URL-safe base64 直接回调 `:58889/api/exec/report`（没有 curl/wget/python3 时回退到文件取回）。并发提高到 6；单台实测 1.9～2.5 秒（3 台批量 2.8～3.4 秒），原来 20+ 次 vmrun 往返需要 6～8 秒 / 6 台 71 秒；未装 open-vm-tools 时约 1 秒报错，不再挂 120 秒。  
**EN**: 
- **Skip boot-menu wait & media check**: Anaconda-family ISOs (Rocky / AlmaLinux / openEuler / Kylin) wait 60 s at GRUB and often default to "Test this media & install …". The tool parses `grub.cfg` from the ISO with stdlib only, then sends ↑ (if needed) + Enter over VMware's native VNC after power-on, reaching the installer in ~9 s; Ubuntu live-server's 30 s GRUB timeout is skipped the same way (installer reached within 13 s in testing). Failure just falls back to the default wait.  
- **Completion means "actually booted and reachable"**: every answer file (kickstart `%post` / Ubuntu `late-commands` / Debian `late_command`) installs a one-shot `vmforge-install-report` systemd service. After reboot, the installed OS on first boot posts token/hostname/IP/OS back to `http://<hostIp>:58889/api/install/report`; the host marks the VM installed (and records real elapsed time) only after that report arrives **and** SSH 22 is actually reachable. Port 22 opened by an installer mid-way no longer causes a false "done". The reporter tries curl / wget / python3 / bash `/dev/tcp` in turn.  
- **Install Ubuntu fully offline (fastest)**: subiquity has a single switch — `has_network` (i.e. presence of a default route); when true it probes mirrors, loads OEM metapackages, and downloads/installs dozens of security updates before reboot. Leaving `network` empty (`ethernets: {}`) in autoinstall means no default route during install → `has_network=False` → all online steps are skipped. This is exactly why manual "Continue without network" is fast. The target's real static IP is written by `late-commands` into `/etc/netplan/99-vmforge.yaml` and only takes effect on first boot, so the callback and SSH are unaffected. Only the ISO-bundled openssh-server is installed during install; open-vm-tools / curl / chrony are not on the ISO, so a first-boot systemd oneshot installs them online and restores the security source for later manual `apt update`. Measured Ubuntu 24.04: 22:08 → 11:44 → **4:12**, 26.04: 26:35 → 19:33 → **5:15**; installed systems verified: SSH login works, IP/route correct, open-vm-tools present, guest fast-path works, openssh kept at the ISO version (not upgraded online).  
- **Merged guest round-trips**: add-user / grant-sudo / grant-root / disable-root steps are inlined into one script with **a single vmrun call**; output comes back via URL-safe base64 POST to `:58889/api/exec/report` (file-fetch fallback when no HTTP client exists in the guest). Concurrency raised to 6; measured 1.9–2.5 s per VM (3-VM batch 2.8–3.4 s) versus 6–8 s / 71 s with 20+ vmrun calls. Missing open-vm-tools now fails in ~1 s instead of hanging 120 s.

### 4.3 完整克隆 + Linux 身份初始化 / Full clone + Linux identity init

**中文**：「完整克隆」向导调用 `vmrun clone ... full`，**不修改母机**，克隆完立即重新生成 MAC / UUID；不做 Linked Clone。  
**EN**: The Full Clone wizard calls `vmrun clone ... full`, **leaves the source untouched**, and immediately regenerates MAC / UUID. Linked Clone is intentionally not implemented.

1. 弹出安装介质，挂载卷标 `VMFIDENT` 的小 ISO（`identity.env`：token、新主机名、MAC、IP、网关、DNS、回调地址）/ Eject the install media and attach a small `VMFIDENT` ISO (`identity.env`: token, hostname, MAC, IP, gateway, DNS, callback URL).
2. 客户机首次启动执行 `/usr/local/sbin/vmforge-identity`（由应答文件注入的 systemd unit）：改写 **hostname**、重建 **/etc/machine-id**、重生成 **SSH Host Keys**；按发行版适配网络（netplan / interfaces / nmcli / ifcfg）；**只读检查** fstab 的 UUID/PARTUUID 与 LVM UUID（不修改文件系统/LVM UUID）；用 curl 回调 `http://<hostIp>:58889/api/identity/report` / On first boot, a systemd unit rewrites **hostname**, regenerates **/etc/machine-id** and **SSH host keys**, adapts networking per distro, **read-only checks** fstab/LVM UUIDs (never modifies them), and reports back via curl.
3. 宿主机逐项判定（hostname / machine-id / SSH Keys / 网络 / IP / fstab / LVM / sshd），结果在任务中心与 `/api/identity?token=` 可查，原始报告存 `data/identity_reports.json` / The host evaluates each item; results appear in the Job Center and `/api/identity?token=`, raw reports in `data/identity_reports.json`.
4. `/var/lib/vmforge/identity.token` 去重，**重启不会重复执行** / A token file prevents re-execution after reboot.

> **中文**：应答文件（kickstart / autoinstall / preseed）都注入这个 firstboot 脚本，因此用本工具装出来的机器天然可当克隆母机。  
> **EN**: Every answer file injects this firstboot script, so any VM created here is clone-ready out of the box.

---

## 5. 与 VMware 一致的规则 / VMware-Compatible Rules

- 改硬件、加盘、扩容、整理磁盘 → **必须关机** / Hardware changes, add/expand/defrag disks → **VM must be off**.
- **存在快照时** VMware 不允许加盘 / 扩容 / 移除磁盘 → 工具给同样提示，不绕过 / With snapshots present, VMware forbids disk changes; the tool shows the same message and does not work around it.
- 挂起状态用 `start` 恢复 / Suspended VMs resume via `start`.
- 删除虚拟机 = 目录移到回收站 / Deleting a VM moves its folder to the Recycle Bin.

---

## 6. 目录结构 / Project Layout

```
<install-dir>\
├─ LICENSE / NOTICE.md     # 许可证 / 版权与许可说明 · license & plain-language notice
├─ .gitignore / .gitattributes   # 提交规则 / 二进制保护 · ignore rules & binary protection
├─ index.html              # GitHub Pages 展示页（自带中英切换）· landing page with zh/en toggle
├─ index-en.html           # 独立英文展示页 · standalone English showcase
├─ opensource\             # 功能介绍 / 二开说明 / 截图 / 发布指南 · showcase kit
├─ run.bat / stop.bat      # 启动 / 停止管理服务 · start / stop the service
├─ setup.bat               # 首次部署自检 · first-run preflight check
├─ runtime\                # 内置绿色版 Python 3.13（约 40 MB）· bundled portable Python 3.13 (~40 MB)
├─ server.py               # 本地 HTTP 服务，纯标准库 · local HTTP server, stdlib only
├─ core\                   # 后端逻辑 · backend modules
│   ├─ auth.py             # 登录 / 密码哈希 / 会话 / 限流 · auth, hashing, sessions, rate limit
│   ├─ env.py              # 工具链探测 / 设置 / ISO 扫描 / 路径健康 · toolchain probe, settings, health
│   ├─ vmops.py            # .vmx 读写 / 电源 / 快照 / 磁盘 / 克隆 · vmx, power, disks, clone
│   ├─ provision.py        # 批量编排 / 看门狗 / 诊断 · batch orchestration, watchdog
│   ├─ unattend.py         # kickstart / autoinstall / preseed 生成 · answer files + seed ISO
│   ├─ identity.py         # 克隆身份初始化 / 回调判定 · clone identity init + reports
│   ├─ jobs.py             # 任务持久化与真实进度 · job persistence and progress
│   ├─ netconf.py          # DHCP 静态绑定 / 地址池 / 租约 · DHCP reservations and leases
│   ├─ reset.py            # 环境重置（预览 / 令牌 / 执行）· environment reset (preview/token/execute)
│   ├─ rfb.py              # 极简 RFB 键盘注入（纯标准库 DES）· minimal RFB keyboard injection
│   ├─ wsproxy.py          # WebSocket ⇄ VNC 转发 · WebSocket to VNC bridge
│   └─ winutil.py          # 删除到回收站 / 清空回收站 · Recycle Bin helpers
├─ web\                    # 前端（原生 HTML/CSS/JS，无构建；含 noVNC 1.5）· frontend, no build step
├─ tools\                  # 首次部署自检 · preflight (init_check.py)
├─ docs\                   # 截图与验收报告 · screenshots and acceptance reports
├─ data\                   # 运行数据（不随程序复制）· runtime data (not shipped with the app)
│                          #   settings / users / sessions / vms / jobs / *_reports / preseed / shots
├─ seeds\                  # 应答文件与 seed ISO · answer files and seed ISOs
├─ logs\                   # 任务 / 事件 / 执行日志 · job, event and exec logs
└─ vms\                    # 默认虚拟机目录 · default VM root
```

> **中文**：**程序与数据分离** —— `core/`、`web/`、`server.py`、`*.bat`、`runtime/` 是程序；`data/`、`seeds/`、`logs/`、`vms/` 由首次启动自动创建。虚拟机根目录、ISO 目录、VMware 安装目录全部可配置，**代码里没有写死盘符、用户名或安装路径**。  
> **EN**: **Code and data are separate** — `core/`, `web/`, `server.py`, `*.bat`, `runtime/` are the program; `data/`, `seeds/`, `logs/`, `vms/` are created on first run. VM roots, ISO dirs and the VMware install dir are all configurable; **no drive letter, username or install path is hardcoded**.

---

## 7. 部署与迁移 / Deploy & Migrate

| # | 简体中文 | English |
|---|---|---|
| 1 | 复制程序文件到新目录，**不要带 `data/`** | Copy the program files to a new folder, **without `data/`** |
| 2 | 目标机装好 VMware Workstation Pro 17+；Python 已内置在 `runtime/`，无需另装 | Install VMware Workstation Pro 17+; Python is bundled in `runtime/`, nothing else to install |
| 3 | 双击 `run.bat` → 登录 → **首次配置向导**自动弹出 | Double-click `run.bat` → sign in → the **first-run wizard** appears |
| 4 | 向导探测：环境变量 `VMFORGE_VMWARE_DIR` → 注册表 `InstallPath` → `ProgramFiles*` → 各盘常见路径；虚拟机目录读 `preferences.ini` 的 `prefvmx.defaultVMPath` | Autodetect via `VMFORGE_VMWARE_DIR` → registry `InstallPath` → `ProgramFiles*` → common paths; VM dir from `prefvmx.defaultVMPath` in `preferences.ini` |
| 5 | 确认三处路径后保存；「设置 → 环境自检」与顶栏健康检查逐项显示可用性。换盘符/挪动虚拟机后，健康检查会列出失效目录，在向导里重配即可 | Save the three paths; "Settings → Self-check" and the top-bar health indicator show each item. After moving disks/VMs, stale dirs are listed and can be reconfigured in the wizard |

> **中文**：`setup.bat` 在启动前跑一次自检并打印版本、默认账号与探测结论。不做 Windows 服务/开机自启 —— Session 0 里 `vmrun`/`vmcli` 一律 `rc=5`，功能会全废。  
> **EN**: `setup.bat` runs a preflight check and prints version, default account and detection results. Running as a Windows service / auto-start is intentionally unsupported: in Session 0, `vmrun`/`vmcli` always return `rc=5`.

### 7.1 不同网段与通用性 / Different subnets & portability

**中文**：本项目是通用工具，不绑定作者的网段、盘符或用户名。网段、掩码、网关、DHCP 池与宿主机地址全部由 `core/env.py:read_vmnet_conf()` 从使用者本机 `C:\ProgramData\VMware\vmnetdhcp.conf` / `vmnetnat.conf` 动态读取，代码里没有写死任何 IP。填 IP 段时会校验是否属于当前网段，不属于会明确报错并给出**基于当前网段**的示例；留空则从该网段 `.10` 起自动挑空闲地址。已在 `192.168.11.0/24`、`172.16.5.0/24`、`10.20.30.0/24`、`172.16.0.0/16` 四种网段上做过模拟验证，28/28 项通过且不修改本机 VMware 配置。作者开发环境、10 个已适配 ISO、需要人工交互的环节与 `example` 示例约定见 [opensource/COMPATIBILITY.md](opensource/COMPATIBILITY.md)。  
**EN**: This is a general-purpose tool, not tied to the author's subnet, drive letters or usernames. Subnet, mask, gateway, DHCP range and host address are parsed dynamically by `core/env.py:read_vmnet_conf()` from the user's local `C:\ProgramData\VMware\vmnetdhcp.conf` / `vmnetnat.conf`; no IP is hardcoded. A supplied IP range is validated against the current subnet, and a foreign range is rejected with a **subnet-specific** example; leave it blank to auto-pick free addresses from `.10` in that subnet. Four subnets (`192.168.11.0/24`, `172.16.5.0/24`, `10.20.30.0/24`, `172.16.0.0/16`) were simulated with 28/28 checks passing and no change to the real VMware config. See [opensource/COMPATIBILITY.md](opensource/COMPATIBILITY.md) for the author's dev environment, the 10 verified ISOs, the steps needing a human, and the `example` conventions.

---

## 8. 故障排查 / Troubleshooting

| 简体中文 | English |
|---|---|
| 「设置 → 环境自检」（`POST /api/diag`）：列出 4 个 VMware 命令行工具路径并实跑一次 | "Settings → Self-check" (`POST /api/diag`): lists and actually runs the 4 VMware CLI tools |
| 顶栏 / 向导的**路径健康检查**：`GET /api/setup` 的 `health` 字段列出失效目录 | **Path health** in the top bar / wizard: the `health` field of `GET /api/setup` lists broken dirs |
| `logs/events.log`：介质弹出、preseed 拉取、身份回调、坏 `.vmx` 等事件 | `logs/events.log`: media eject, preseed fetch, identity callbacks, broken `.vmx` events |
| `logs/exec.log`：外部命令非 0 时记录命令行 + 返回码 + 输出；`rc=5 无输出` 多为权限/后台会话问题 | `logs/exec.log`: any non-zero external command with its command line, rc and output; `rc=5` with no output usually means permissions / background session |
| 任务中心：每台目标机的阶段、消息、看门狗诊断（`data/shots/*.png` 画面） | Job Center: per-VM stage, message and watchdog diagnostics (`data/shots/*.png` frames) |

---

## 9. 已知限制 / Known Limitations

| 简体中文 | English |
|---|---|
| **guest 内操作依赖 VMware Tools**：提权 / 建用户 / 授 sudo / 执行命令走 `vmrun` guest 通道，无 Tools 时报 `Invalid user name or password`；不影响建机、判完成、拿 IP、快照、加盘、克隆 | **In-guest actions need VMware Tools** (root/user/sudo/exec via `vmrun`). Without Tools they fail with `Invalid user name or password`; creation, completion detection, IP, snapshots, disks and cloning are unaffected |
| **安装器默认主机名**：部分 Ubuntu 未采用 CIDATA 的 `identity` 段（装出 `ubuntu-server`），Debian preseed 的 `netcfg/hostname` 未生效（装出 `debian`）；SSH、IP、machine-id、Host Keys 均正常 | **Installer default hostnames**: some Ubuntu builds ignore the CIDATA `identity` section (`ubuntu-server`), and Debian preseed ignores `netcfg/hostname` (`debian`). SSH, IP, machine-id and host keys are fine |
| **Debian 首次安装**：preseed 模板需 `d-i debconf/priority string critical` + `auto-install/enable boolean true`，否则退回手动主菜单（2.0 已修正） | **Debian first install**: the preseed template needs `d-i debconf/priority string critical` plus `auto-install/enable boolean true`, otherwise the installer returns to the manual menu (fixed in 2.0) |
| **控制台画面**：文本模式可截；图形安装界面在无头模式下是灰屏，请用「浏览器实时画面（noVNC）」或打开 Workstation 窗口 | **Console frames**: text mode works; graphical installers are grey in headless mode — use live noVNC or open the Workstation window |
| **固定 IP 依赖管理员权限**：改 `vmnetdhcp.conf` / 重启 VMnetDHCP 需要管理员；非管理员时绑定失败，但客户机内静态 IP 仍生效 | **Fixed IPs need Administrator** to edit `vmnetdhcp.conf` / restart VMnetDHCP; without it the binding fails but the guest's static IP still works |
| **删除有快照的虚拟机**：`vmrun` 会连带合并磁盘，机器/快照多时较慢 | **Deleting VMs with snapshots**: `vmrun` merges disks, which takes time with many snapshots |
| **DHCP 池**：VMware 默认仅 5 个地址（250–254）；固定 IP 走静态配置 + 绑定，实际不影响 | **DHCP pool**: VMware defaults to 5 addresses (250–254); fixed IPs use static config + reservations, so this does not matter |
| **身份回调端口 58889**：同机跑第二份实例时会冲突（不影响主界面） | **Identity callback port 58889**: conflicts when a second instance runs on the same host (main UI unaffected) |
| **静态资源缓存**：HTML/CSS/JS 带 ETag + no-cache，改前端后刷新即可，无需重启服务 | **Static assets**: ETag + no-cache; refresh after frontend edits, no service restart needed |

---

## 10. 接口速查 / API Reference

```text
# 认证 / Auth
POST /api/login                     {username,password} → Set-Cookie vmsid / token
POST /api/logout | GET /api/me | POST /api/auth/password {old,new}

# 状态与配置 / State & setup
GET|POST /api/setup                 action=detect / save vmwareDir,vmRoots,isoDirs / finish
GET  /api/state                     VMs + ISOs + networks + settings + path health + version
POST /api/diag                      environment self-check / 环境自检

# 批量 / Batch
POST /api/create                    {count,hostname,cpu,memMB,diskGB,netType,ipMode,ipRange,isoPath,unattended,rootDir,...}
POST /api/power                     {ids:[], action:on|off|forceoff|reset|suspend}
POST /api/snapshot                  {ids:[], name} | {op:list|revert|delete, id, name}
POST /api/vm/delete                 {ids:[]} → job / 任务
POST /api/vm/clone                  {id,count,namePrefix,startIndex,dir,linked:false,ipRange,identity,powerOn,identityTimeout}
POST /api/vm/update                 {id, patch:{cpu,memMB,iso,netType,ip,note}}
POST /api/vm/disk                   {op:add|expand|remove|defrag|shrink, id, gb, key}
POST /api/vm/rename | folder | open | type
POST /api/vm/scan | iso/scan         rescan VMs / ISOs / 重新扫描
POST /api/guest                     {op:ip|exec, ids:[], cmd}
POST /api/vm/user                   {op:add|sudo, ids:[], username, password?}
POST /api/vm/privilege              {op:root|noroot, ids:[], rootPassword?}
POST /api/vnc                       VNC status / live-screen port / 实时画面端口

# 任务与重置 / Jobs & reset
GET  /api/jobs | /api/job?id=&since=   list / detail with incremental logs / 列表 / 详情与增量日志
POST /api/jobs/clear                {scope:finished|all} — running jobs are never removed
POST /api/reset/preview             {level:clean|history} — read-only impact list + one-time token
POST /api/reset                     {level,token,confirm:true,emptyRecycle:false}

# 装机与克隆回调 / Install & clone callbacks
GET  /api/identity?token=           per-item identity results / 身份初始化逐项结论
POST /api/identity/report           guest callback (public, form/JSON) / 客户机回调
POST /api/install/report            installed OS first-boot report (public) / 装好的系统首次启动回报
POST /api/exec/report               guest operation output callback (public) / guest 操作输出回调
POST /api/probe/report              guest probe data (writes data/probe_reports.json)
```

**中文**：接口可用 Cookie 或 Bearer token 鉴权；`GET /api/state` 一次返回虚拟机、ISO、网络、任务与 `envIssues` 环境诊断，界面据此在顶部显示醒目提示。  
**EN**: APIs authenticate via cookie or Bearer token; `GET /api/state` returns VMs, ISOs, networks, jobs and `envIssues` diagnostics in one call, which drive the prominent top banner.

---

## 11. 开发 / Development

| 简体中文 | English |
|---|---|
| 后端：Python 3.9+ 标准库；`python -m py_compile server.py core/*.py` 做语法检查 | Backend: Python 3.9+ stdlib only; syntax check with `python -m py_compile server.py core/*.py` |
| 前端：原生 HTML/CSS/JS，无构建；`node --check web/app.js web/i18n.js` | Frontend: plain HTML/CSS/JS, no build; `node --check web/app.js web/i18n.js` |
| 验收数据：10 个 ISO 实测装机、完整克隆 + 身份初始化、迁移模拟、20 台并发删除 2.14s，摘要见 [opensource/COMPATIBILITY.md](opensource/COMPATIBILITY.md) | Acceptance data: 10 ISOs installed and verified, full clone + identity init, migration drill, 20-VM parallel delete in 2.14s — summary in [opensource/COMPATIBILITY.md](opensource/COMPATIBILITY.md) |

> **中文**：内部验收报告与交付清单属于开发记录，**不随开源包分发**；面向使用者的实测环境与适配范围摘要见 [opensource/COMPATIBILITY.md](opensource/COMPATIBILITY.md)。  
> **EN**: Internal acceptance reports and delivery checklists are development records and are **not shipped in the open-source package**; the user-facing summary of the test environment and compatibility is in [opensource/COMPATIBILITY.md](opensource/COMPATIBILITY.md).

---

## 12. 贡献 / Contributing

**中文**：欢迎 Issue 与 Pull Request。提交前请：① 跑一遍语法检查；② 不要引入第三方依赖或数据库（项目刻意保持纯标准库）；③ 涉及 VMware 命令行行为时附上实测环境（Workstation 版本、客户机系统）；④ 不要提交 `data/`、`seeds/`、`logs/`、`vms/` 等运行数据；⑤ 二开前先读 [opensource/DEVELOPMENT.md](opensource/DEVELOPMENT.md)（架构、模块地图、加功能步骤与常见坑）。  
**EN**: Issues and PRs are welcome. Before submitting: (1) run the syntax checks; (2) add no third-party dependencies or databases (the stdlib-only design is intentional); (3) for VMware CLI behavior, include your tested environment (Workstation version, guest OS); (4) never commit runtime data (`data/`, `seeds/`, `logs/`, `vms/`); (5) read [opensource/DEVELOPMENT.md](opensource/DEVELOPMENT.md) before extending the code (architecture, module map, extension steps and pitfalls).

---

## 13. 许可证 / License

**中文**：本项目采用 [**PolyForm Noncommercial License 1.0.0**](LICENSE) —— 允许**任意修改、再分发与二次开发**，但**禁止任何商业用途**（商业授权需向作者另行取得书面许可）。通俗版说明见 [NOTICE.md](NOTICE.md)（版权署名与商业授权联系入口已填好）。
请注意：按 OSI 开源定义（第 6 条「不得对用途领域设限」），禁止商用的许可**不属于 OSI 认证的开源软件**，准确叫法是「源码可用 / Source-Available」；GitHub 侧边栏可能显示 `Other` 或不自动识别，属正常现象。
内置的 `runtime/`（Python 3.13，PSF License）与 `web/novnc/`（noVNC，MPL 2.0）为第三方组件，各自保留原始许可证，本项目条款不覆盖它们。  
**EN**: This project is licensed under the [**PolyForm Noncommercial License 1.0.0**](LICENSE) — **modification, redistribution and derivative works are freely allowed**, but **any commercial use is prohibited** (obtain written permission from the author for commercial licensing). See [NOTICE.md](NOTICE.md) for a plain-language summary; the copyright holder and commercial-licensing contact are already filled in.
Note: under clause 6 of the OSI Open Source Definition ("No Discrimination Against Fields of Endeavor"), a noncommercial-only license is **not OSI-approved open source**; the accurate term is **source-available**. GitHub may show `Other` or fail to auto-detect the license in the sidebar — this is expected.
The bundled `runtime/` (Python 3.13, PSF License) and `web/novnc/` (noVNC, MPL 2.0) are third-party components that keep their own licenses; this project's terms do not override them.

---

## 14. 致谢 / Acknowledgements

**中文**：[noVNC 1.5](https://github.com/novnc/noVNC)（浏览器端 VNC 渲染）、Python 标准库、以及 VMware Workstation 提供的 `vmrun` / `vmcli` / `vdiskmanager` 命令行工具。本项目与 VMware / Broadcom 无隶属或授权关系；VMware Workstation 为其各自所有者的商标。  
**EN**: [noVNC 1.5](https://github.com/novnc/noVNC) for browser-side VNC rendering, the Python standard library, and VMware Workstation's `vmrun` / `vmcli` / `vdiskmanager` CLI tools. This project is not affiliated with or endorsed by VMware / Broadcom; VMware Workstation is a trademark of its respective owner.
