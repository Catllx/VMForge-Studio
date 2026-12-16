# VMForge Studio · 功能介绍 / Feature Tour

> **版本 / Version 2.0.0** · 本地 VMware Workstation 虚拟化控制台 / Local VMware Workstation Console
> 简体中文与 English 逐项对照；所有截图位于 [`screenshots/`](screenshots/)。
> Bilingual (Chinese / English) throughout; all screenshots live in [`screenshots/`](screenshots/).

![主界面 / Main dashboard](screenshots/dashboard-dark.png)

| 简体中文 | English |
|---|---|
| 在一台 Windows 机器上，用浏览器批量管理本地 Linux 虚拟机：建机、固定 IP、无人值守装机、完整克隆、批量开关机与快照、磁盘扩容、浏览器实时画面（noVNC），点几下就能完成。 | A local web console for batch-managing Linux VMs on one Windows machine: create VMs, assign fixed IPs, install OS unattended, full clone, batch power/snapshot, resize disks, and view live screens in the browser (noVNC). |
| 纯 Python 标准库、零第三方依赖、无数据库、内置绿色版 Python、登录后使用、完全离线。 | Pure Python stdlib, zero third-party dependencies, no database, bundled portable Python, login-protected, fully offline. |

---

## 目录 / Contents

1. [一眼看懂 / At a Glance](#1-一眼看懂--at-a-glance)
2. [功能矩阵 / Feature Matrix](#2-功能矩阵--feature-matrix)
3. [界面导览 / UI Walkthrough](#3-界面导览--ui-walkthrough)
4. [典型工作流 / Typical Workflow](#4-典型工作流--typical-workflow)
5. [技术亮点 / Technical Highlights](#5-技术亮点--technical-highlights)
6. [适用与不适用 / Use Cases & Limits](#6-适用与不适用--use-cases--limits)
7. [继续阅读 / Read Next](#7-继续阅读--read-next)

---

## 1. 一眼看懂 / At a Glance

> 表中耗时与台数为**特定环境下的本地参考值**，仅作旁证；CPU、磁盘、网络与 VMware 版本不同会有明显差异，不是性能承诺。  
> Timings and counts below are **local reference values from one particular setup**, supporting evidence only; they vary widely with CPU, storage, networking and VMware version and are not a performance guarantee.

| 指标 / Metric | 数值 / Value | 含义 / Meaning |
|---|---|---|
| 运行时依赖 / Runtime deps | **0** | 只用 Python 标准库 / Python stdlib only |
| 内置解释器 / Bundled Python | **3.13.x · 约 40 MB** | 获取代码后无需安装 Python / no Python install needed |
| 适配发行版 / Supported distros | Ubuntu / Debian / Rocky / AlmaLinux / openEuler / 麒麟 | Kickstart / Autoinstall / preseed 三条模板 / three answer-file templates |
| 批量删除 / Batch delete | **并发 + 共享文件一次写入** | 避免逐台探测与逐台重启 DHCP / no per-VM probe or DHCP restart |
| 同时开机数 / Concurrent VMs | **无硬限制**（取决于宿主机资源） | 实时画面端口按需分配 / VNC ports allocated on demand |
| VNC 端口 / VNC ports | **按需分配 / on demand** | 开机才占端口，关机即释放 / allocated on power-on, released on power-off |
| 界面 / UI | **亮 / 暗 · 中 / 英** | Light / Dark · Chinese / English |
| 网络 / Network | **完全离线** | Fully offline; no telemetry, no cloud |

---

## 2. 功能矩阵 / Feature Matrix

| # | 简体中文 | English |
|---|---|---|
| 1 | **批量建机**：选 ISO、填数量/主机名前缀/IP 段，一次生成多台；自动分配 MAC、UUID、固定 IP | **Batch creation**: pick an ISO, set count / hostname prefix / IP range; MAC, UUID and fixed IPs are assigned automatically |
| 2 | **无人值守装机**：按发行版自动生成 Kickstart / Autoinstall / preseed 应答文件与 seed ISO，装完即可用固定 IP 登录 | **Unattended install**: generates Kickstart / Autoinstall / preseed answer files and seed ISOs per distro; the VM is reachable on its fixed IP right after install |
| 3 | **安装看门狗**：300 秒无进展自动诊断（虚拟机状态、磁盘、IP/22 端口、Tools、控制台画面），并保存现场画面 | **Install watchdog**: after 300s without progress it diagnoses VM state, disk, IP/port 22, Tools and console frame, and saves a screenshot |
| 4 | **完整克隆（Full Clone）**：重新生成 MAC / UUID / 静态 IP，Linux 客户机首次启动自动改主机名与网络身份 | **Full Clone**: regenerates MAC / UUID / static IP; the Linux guest re-initialises hostname and network identity on first boot |
| 5 | **批量电源与快照**：开机 / 关机 / 重启 / 挂起 / 强制断电 / 一键快照，逐台独立进度 | **Batch power & snapshots**: power on/off, restart, suspend, force off, snapshot all — with per-VM progress |
| 6 | **固定 IP 与 DHCP 绑定**：应答文件写静态网络，同时维护 `vmnetdhcp.conf` 绑定；删除虚拟机立即释放 IP | **Fixed IPs & DHCP reservations**: static networking in the answer file plus `vmnetdhcp.conf` bindings; deleting a VM frees the IP immediately |
| 7 | **浏览器实时画面（noVNC）**：直连 Workstation 原生 VNC，非静态截图；可切全屏、可直接注入键盘输入 | **Live browser screen (noVNC)**: connects to Workstation's native VNC, not a static screenshot; fullscreen and keyboard injection supported |
| 8 | **任务中心**：阶段、百分比、逐台目标状态、日志、耗时；记录持久化，重启后仍可查看 | **Job Center**: stage, percent, per-target state, logs, elapsed time; jobs persist across restarts |
| 9 | **磁盘与配置**：在线查看/修改 CPU、内存、网络模式、挂 ISO、扩容磁盘、读取 IP、执行命令、授予 sudo | **Disk & config**: view/edit CPU, RAM, network mode, mount ISO, resize disk, read IP, run commands, grant sudo |
| 10 | **环境维护**：一键清理历史任务；一键重置（影响清单 + 一次性令牌 + 二次确认），虚拟机移入回收站可还原 | **Environment maintenance**: clear job history; one-click reset with impact preview, one-time token and double confirmation; VMs go to the Recycle Bin and can be restored |
| 11 | **登录与安全**：PBKDF2 密码哈希、12 小时会话、登录限流、默认账号首次启动自动初始化 | **Login & security**: PBKDF2 password hashing, 12-hour sessions, login rate limiting, default account auto-initialized on first start |
| 12 | **跨机器迁移**：路径自动探测（环境变量 → 注册表 → ProgramFiles → 各盘常见路径），代码里无硬编码绝对路径 | **Portable deployment**: path autodetection (env var → registry → ProgramFiles → common paths), no hardcoded absolute paths |

---

## 3. 界面导览 / UI Walkthrough

### 3.1 登录 / Sign in

![登录页 / Login page](screenshots/login.png)

**中文**：品牌化的登录页，默认账号 `admin / qwe123R!`（首次启动写入 `data/users.json`，密码为 PBKDF2 哈希）。支持「保持登录状态」（12 小时会话），登录页与主界面共享语言与主题偏好。  
**EN**: A branded login page with the default account `admin / qwe123R!` (written on first start into `data/users.json` as a PBKDF2 hash). "Keep me signed in" gives a 12-hour session; language and theme preferences are shared with the main UI.

### 3.2 主界面：亮色 / 暗色 / 英文 / Main dashboard: Light / Dark / English

![暗色主界面 / Dark dashboard](screenshots/dashboard-dark.png)

**中文**：顶栏显示运行 / 关机 / 挂起计数与工具链健康状态；列表给出状态、配置、网络、IP 地址、备注；批量操作栏覆盖常用动作。右上角可切换主题与语言。  
**EN**: The top bar shows running / off / suspended counts and toolchain health; the list shows state, specs, network, IP address and notes. A bulk-action row covers the common operations. Theme and language toggles sit in the top right.

<img src="screenshots/dashboard-light.png" width="48%" alt="Light theme"> <img src="screenshots/dashboard-en.png" width="48%" alt="English UI">

| 亮色主题 / Light theme | 英文界面 / English UI |
|---|---|
| 同一套语义色板，亮暗主题统一，无错位与对比度问题。 | 导航、按钮、表头、引导文案、弹窗全部翻译；虚拟机名、IP、任务标题/阶段/日志属运行数据，保持原文。 |
| One semantic palette shared by both themes, with consistent contrast and no layout shifts. | Navigation, buttons, headers, hints and dialogs are translated; VM names, IPs and job titles/stages/logs are runtime data and stay untranslated. |

### 3.3 新建虚拟机 / Create VM

![新建虚拟机 / Create VM](screenshots/create-vm.png)

**中文**：四步向导 —— 选系统镜像（或不使用 ISO 的空虚拟机）→ 数量与主机名 → 规格与 IP 段 → 创建后动作与规划预览。IP 段按顺序自动分配固定 IP，提交前即可看到每台虚拟机的预期名称与地址。  
**EN**: A four-step wizard — choose the ISO (or an empty VM without ISO) → count and hostname → specs and IP range → post-create action and plan preview. Fixed IPs are allocated in order, and the expected name/address of every VM is visible before you submit.

### 3.4 任务中心 / Job Center

![任务中心 / Job Center](screenshots/job-center.png)

**中文**：每个批量操作都是一条任务，含阶段、百分比、逐台目标状态、消息与耗时；日志按时间追加，可增量拉取。执行中的任务不会被「清理历史任务」误删。  
**EN**: Every batch operation is a job with a stage, percent, per-target state, message and elapsed time; logs are appended with timestamps and can be fetched incrementally. Running jobs are never removed by "Clear job history".

### 3.5 详情面板与浏览器实时画面 / Details & live noVNC screen

<img src="screenshots/console-novnc.png" width="48%" alt="Live noVNC"> <img src="screenshots/details-drawer.png" width="48%" alt="Details drawer">

**中文**：右侧详情抽屉集中展示电源操作、克隆、快照、重命名、磁盘/MAC/固件/网络类型，以及**浏览器实时画面（noVNC）**——直连 Workstation 原生 VNC，不是定时刷新的静态截图，可切全屏、可直接向客户机注入键盘输入。画面下方提供命令输入框（`\n` 表示回车）。  
**EN**: The right-hand details drawer groups power actions, clone, snapshot, rename, disk/MAC/firmware/network info, and the **live browser screen (noVNC)** — a direct connection to Workstation's native VNC rather than a periodically refreshed static screenshot. Fullscreen and keyboard injection are supported; the input box below sends commands (`\n` = Enter).

### 3.6 一键重置 / One-click reset

<img src="screenshots/reset-zh.png" width="48%" alt="Reset (Chinese)"> <img src="screenshots/reset-en.png" width="48%" alt="Reset (English)">

| 项目 / Item | 说明 / Description |
|---|---|
| 影响清单 / Impact preview | 执行前逐项列出将被删除 / 清空 / 保留的对象与数量 / Lists every object to be deleted, cleared or kept, with counts |
| 两档级别 / Two levels | 「干净可用环境」（删全部虚拟机 + 清历史，推荐）/「只清历史」（保留虚拟机）· "Clean environment" (delete all VMs + clear history, recommended) / "History only" (keep VMs) |
| 双重确认 / Double confirmation | 影响清单 + 一次性令牌 + 勾选「我已了解」+ 弹窗二次确认 / Impact list + one-time token + checkbox + second dialog |
| 始终保留 / Always kept | `settings.json`、`users.json`、`sessions.json` —— 重置后无需重新登录或重配路径 / No re-login or path reconfiguration after reset |
| 可还原 / Recoverable | 虚拟机目录一律移入回收站；「同时清空回收站」默认关闭且不可撤销 / VM folders always go to the Recycle Bin; emptying it is opt-in and irreversible |

---

## 4. 典型工作流 / Typical Workflow

| # | 简体中文 | English |
|---|---|---|
| 1 | 双击 `run.bat` → 浏览器打开 `http://127.0.0.1:58888/login` | Double-click `run.bat` → the browser opens `http://127.0.0.1:58888/login` |
| 2 | 用默认账号登录；首次配置向导确认 VMware 安装目录、虚拟机目录、ISO 目录 | Sign in with the default account; the first-run wizard confirms the VMware install dir, VM root and ISO dir |
| 3 | 「+ 新建虚拟机」→ 选 ISO → 填数量 / 主机名 / IP 段 → 开始创建 | "+ New VM" → pick an ISO → set count / hostname / IP range → start |
| 4 | 在任务中心看逐台进度；装机停滞时看门狗自动诊断并保存画面 | Watch per-VM progress in the Job Center; the watchdog diagnoses stalls and saves a frame |
| 5 | 装完点列表中的 IP 直接 SSH，或点「详情」看实时画面、做快照 / 克隆 / 扩容 | SSH straight to the IP, or open "Details" for the live screen, snapshots, clone and disk resize |
| 6 | 收工时批量关机；双击 `stop.bat` 只停管理服务，不关闭任何虚拟机 | Batch power-off when done; `stop.bat` stops the service only and powers off no VM |
| 7 | 需要回到干净状态时，用「一键重置」并保留账号与配置 | Use "Reset environment" to return to a clean state while keeping accounts and settings |

---

## 5. 技术亮点 / Technical Highlights

| 主题 / Topic | 简体中文 | English |
|---|---|---|
| 架构 / Architecture | 浏览器 ↔ `ThreadingHTTPServer`（58888）↔ `core/` ↔ VMware CLI（`vmrun` / `vmcli` / `vdiskmanager`）；身份回调独立监听 58889 | Browser ↔ `ThreadingHTTPServer` (58888) ↔ `core/` ↔ VMware CLI (`vmrun` / `vmcli` / `vdiskmanager`); identity callbacks on 58889 |
| 实时画面 / Live screen | Workstation 原生 `RemoteDisplay.vnc.*` + noVNC 1.5 + 自写 WebSocket 代理（复用 58888，不额外开端口）；端口 5900–5959 **按需分配/释放** | Workstation native `RemoteDisplay.vnc.*` + noVNC 1.5 + a hand-written WebSocket bridge (reuses 58888); ports 5900–5959 are **allocated on demand and released on power-off** |
| 键盘注入 / Keyboard injection | 纯标准库实现的极简 RFB 客户端，内含 DES，无需第三方库 | A minimal RFB client implemented with the stdlib, DES included, no third-party library |
| 任务模型 / Job model | `data/jobs.json` 持久化、`MAX_JOBS=60`、stages / targets / percent / logs | Persisted in `data/jobs.json`, `MAX_JOBS=60`, with stages / targets / percent / logs |
| 删除提速 / Faster deletion | 一次 `vmrun list` 快照 + 最多 5 台并发 + 三个共享文件各写一次；逐台探测与逐台 DHCP 重启被合并 | One `vmrun list` snapshot, up to 5 parallel deletions, one write per shared file; per-VM probes and DHCP restarts are merged |
| 关机提速 / Faster power-off | 短超时探测 Tools；无 Tools 直接硬断电并标注「降级」，避免每台等满软关机超时 | A short-timeout Tools probe; VMs without Tools are powered off directly and marked as degraded, avoiding a full soft-shutdown timeout per VM |
| 批量任务并发 / Batch concurrency | 磁盘/应答文件创建、开机、克隆、回报等待分阶段并发；DHCP 绑定集中写入并后台重启 | Disk/answer-file creation, power-on, cloning and report waiting are phased and concurrent; DHCP bindings are written in one batch and the service restarts in the background |
| 程序与数据分离 / Code/data split | `core/`、`web/`、`server.py`、`runtime/` 是程序；`data/`、`seeds/`、`logs/`、`vms/` 首次启动自动创建 | `core/`, `web/`, `server.py`, `runtime/` are the program; `data/`, `seeds/`, `logs/`, `vms/` are created on first run |

---

## 6. 适用与不适用 / Use Cases & Limits

| 简体中文 | English |
|---|---|
|  适合：单机实验环境、教学/培训、离线内网、需要反复重装与批量克隆的 Linux 实验台、个人学习二开。 |  Good for: single-machine labs, teaching/training, offline intranets, Linux test benches that are reinstalled and cloned repeatedly, and personal learning/hacking. |
|  已适配：Ubuntu 24.04 / 26.04、Debian 13、Rocky 9 / 10、AlmaLinux 9 / 10、openEuler 24.03、银河麒麟 V10 SP3 / V11。 |  Supported: Ubuntu 24.04 / 26.04, Debian 13, Rocky 9 / 10, AlmaLinux 9 / 10, openEuler 24.03, Kylin V10 SP3 / V11. |
|  本机没有的 OS **不做**无人值守自动安装，但仍可「新建空虚拟机 + 挂载 ISO 手动安装」，能建能装。 |  OSes not present locally have **no** unattended install, but you can still create an empty VM, attach the ISO and install manually. |
|  不做：Windows 服务/开机自启（Session 0 中 `vmrun` 恒返回 `rc=5`）、性能监控平台、SQLite/数据库、公司级多用户与权限体系、跨主机集群。 |  Out of scope: Windows service / auto-start (`vmrun` always returns `rc=5` in Session 0), monitoring platform, SQLite/databases, enterprise multi-user/RBAC, multi-host clustering. |
|  服务默认绑定 `0.0.0.0:58888`：同网段设备可访问。首次登录请立即修改默认密码，并用防火墙限制端口。 |  The service binds `0.0.0.0:58888` by default: devices on the same network can reach it. Change the default password immediately and restrict the port with a firewall. |

---

## 7. 继续阅读 / Read Next

| 简体中文 | English |
|---|---|
| [主 README](../README.md) —— 完整安装、配置、接口速查与故障排查 | [Main README](../README.md) — full install, configuration, API reference and troubleshooting |
| [可视化展示页](../index.html) —— 可用 GitHub Pages 直接发布 | [Visual showcase](../index.html) — publishable directly with GitHub Pages |
| [二开说明](DEVELOPMENT.md) —— 架构、模块地图、加功能步骤与常见坑 | [Developer guide](DEVELOPMENT.md) — architecture, module map, how to extend, and pitfalls |
| [发布指南](README.md) —— 放到 GitHub 的完整步骤与许可证说明 | [Publishing guide](README.md) — full GitHub publishing steps and license notes |
| [通用性与适配范围](COMPATIBILITY.md) —— 跨网段机制、已适配发行版、需交互的环节、`example` 示例约定 | [Portability & compatibility](COMPATIBILITY.md) — subnet handling, supported distros, manual steps, `example` conventions |
| [全部截图](screenshots/) —— 原始 PNG | [All screenshots](screenshots/) — original PNGs |
