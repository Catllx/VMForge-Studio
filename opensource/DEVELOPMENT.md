# 二开说明 / Developer Guide

> **VMForge Studio 2.0.0** · 简体中文 / English 对照
> 面向想改代码、加功能、接新发行版或做内部定制的维护者。
> For maintainers who want to change the code, add features, support new distros, or build an internal fork.

**中文**：读之前先看主 [README](../README.md) 的「快速开始」与「核心机制」。本项目刻意保持**纯 Python 标准库 + 原生前端、零构建步骤**，所以没有依赖安装、没有打包流程，改完刷新浏览器即可看到效果。  
**EN**: Read "Quick Start" and "How It Works" in the main [README](../README.md) first. The project intentionally stays **stdlib-only Python + plain frontend, with no build step** — there is no dependency install or bundling; refresh the browser and your change is live.

---

## 目录 / Contents

1. [开发前准备 / Dev Setup](#1-开发前准备--dev-setup)
2. [架构总览 / Architecture](#2-架构总览--architecture)
3. [模块地图 / Module Map](#3-模块地图--module-map)
4. [一次请求的完整链路 / Request Lifecycle](#4-一次请求的完整链路--request-lifecycle)
5. [任务模型 / Job Model](#5-任务模型--job-model)
6. [数据文件 / Data Files](#6-数据文件--data-files)
7. [扩展实战 / How to Extend](#7-扩展实战--how-to-extend)
8. [调试与自检 / Debug & Preflight](#8-调试与自检--debug--preflight)
9. [常见坑 / Pitfalls](#9-常见坑--pitfalls)
10. [编码约定 / Conventions](#10-编码约定--conventions)
11. [修改后再分发 / Redistributing Your Fork](#11-修改后再分发--redistributing-your-fork)

---

## 1. 开发前准备 / Dev Setup

| # | 简体中文 | English |
|---|---|---|
| 1 | clone 或复制项目到任意目录；`runtime/` 自带 Python 3.13.14，**不需要**安装 Python / venv / pip。 | Clone or copy the project anywhere; `runtime/` ships Python 3.13.14 — **no** Python / venv / pip install needed. |
| 2 | 开发时建议用控制台启动，能直接看到异常堆栈：`runtime\python.exe server.py --port 58888` | During development, launch from a console to see tracebacks: `runtime\python.exe server.py --port 58888` |
| 3 | 改后端后**重启服务**；改 `web/` 下前端文件后**刷新浏览器**即可（静态资源带 ETag + no-cache，改了立刻生效）。 | Restart the service after backend edits; for `web/` frontend edits just **refresh** (static files use ETag + no-cache). |
| 4 | 每行改动后跑语法检查（见第 8 节）。 | Run the syntax checks after each edit (see section 8). |

```bat
REM 语法检查 / syntax checks
runtime\python.exe -m py_compile server.py core\*.py
node --check web\app.js
node --check web\i18n.js
```

> **中文**：不要用 `pythonw.exe` 调试 —— 它的 `sys.stdout/stderr` 为 `None`，`server.py` 会把输出重定向到 `logs/server.log`。  
> **EN**: Do not debug with `pythonw.exe` — its `sys.stdout/stderr` are `None`; `server.py` redirects them to `logs/server.log`.

---

## 2. 架构总览 / Architecture

```mermaid
flowchart LR
  B["浏览器 / Browser<br/>原生 HTML/CSS/JS + noVNC"] -->|"HTTP /api/* + WebSocket"| S["server.py<br/>ThreadingHTTPServer :58888"]
  S -->|"函数调用 / function calls"| C["core/ 业务层<br/>13 个纯标准库模块"]
  C -->|"subprocess"| V["VMware CLI<br/>vmrun / vmcli / vdiskmanager / mkisofs"]
  C -->|"读写 / read-write"| D["data/*.json<br/>settings / users / sessions / vms / jobs"]
  G["Linux 客户机 / Guest"] -->|"身份回调 :58889"| S
  B -->|"/ws/vnc?id=... 复用 58888"| V
```

| 层 / Layer | 文件 / Files | 职责 / Responsibility |
|---|---|---|
| 前端 / Frontend | `web/index.html`、`app.js`、`style.css`、`i18n.js`、`login.html`、`novnc/` | 渲染、交互、任务轮询、noVNC 客户端、语言与主题 / rendering, interaction, job polling, noVNC client, language & theme |
| HTTP 层 / HTTP | `server.py` | 路由、鉴权、静态资源、会话 Cookie、WebSocket 入口 / routing, auth, static files, session cookie, WebSocket entry |
| 业务层 / Business | `core/*.py` | 虚拟机操作、批量编排、应答文件、网络配置、任务、重置 / VM ops, orchestration, answer files, network, jobs, reset |
| 外部 / External | VMware Workstation CLI | 真正的虚拟机生命周期 / the actual VM lifecycle |

**中文**：没有 ORM、没有消息队列、没有前端框架。`server.py` 用一个 `ROUTES` 字典把 `/api/xxx` 映射到 `api_xxx(handler, body)` 函数；批量耗时操作一律放进后台任务，接口只返回 `{"job": <id>}`。  
**EN**: There is no ORM, no message queue, no frontend framework. `server.py` maps `/api/xxx` to `api_xxx(handler, body)` via a `ROUTES` dict; every long-running batch operation becomes a background job and the endpoint returns only `{"job": <id>}`.

---

## 3. 模块地图 / Module Map

| 模块 / Module | 关键函数 / Key functions | 改它做什么 / When to edit |
|---|---|---|
| `core/env.py` | `detect_workstation()`、`detect_vm_dir()`、`detect_iso_dirs()`、`settings()`、`save_settings()`、`path_health()`、`register_in_inventory()`、`unregister_from_inventory_many()`、`load_meta()` / `update_meta()` | 路径探测、设置项、库存清单、元数据 / path detection, settings, inventory, metadata |
| `core/vmops.py` | `list_vms()`、`describe_vm()`、`running_paths()`、`vm_state()`、`power_on/off()`、`snapshot()`、`clone_vm()`、`expand_disk()`、`delete_vm()`、`screenshot()`、`alloc_vnc_port()` / `vnc_release()` | 单机粒度的 `.vmx` 读写与电源/磁盘/快照/克隆/VNC / single-VM vmx I/O, power, disks, snapshots, clone, VNC |
| `core/provision.py` | `create_batch()`、`batch_power()`、`batch_snapshot()`、`batch_delete(concurrency=5)`、`parse_ip_range()`、`find_free_ips()`、`build_vmx_cfg()`、`_diagnose()`、`_inject_debian_boot()` | 批量编排、看门狗、并发删除 / batch orchestration, watchdog, parallel deletion |
| `core/unattend.py` | `detect_iso()`、`guest_os_for()`、`build_kickstart()`、`build_autoinstall()`、`build_preseed()`、`build_seed_iso()` | 新增发行版 / 改应答文件 / add a distro or change answer files |
| `core/identity.py` | 克隆身份初始化、回调判定 / clone identity init & report handling | 改客户机首次启动脚本 / guest first-boot script |
| `core/jobs.py` | `Job`：`log()`、`progress()`、`set_stage()`、`target()`、`result()`、`finish()`；`JobManager`：`create()`、`run()`、`clear()`、`list()` | 改任务模型 / 进度上报 / change the job model or progress reporting |
| `core/netconf.py` | `ensure_pool()`、`remove_reservation()`、`remove_reservations_bulk()`、`restart_dhcp()` | 固定 IP / DHCP 绑定 / fixed IPs & DHCP bindings |
| `core/reset.py` | `preview()`、`check_token()`、重置执行 / reset execution | 一键重置级别与影响清单 / reset levels and impact preview |
| `core/auth.py` | `ensure_initialized()`、`verify_password()`、`session_user()`、`hash_password()` | 登录、会话、密码 / login, sessions, passwords |
| `core/wsproxy.py` | WebSocket 与 VNC 转发 / WebSocket ⇄ VNC bridge | 实时画面通道 / live-screen channel |
| `core/rfb.py` | 极简 RFB 客户端（含 DES）/ minimal RFB client with DES | 键盘注入 / keyboard injection |
| `core/winutil.py` | `move_to_recycle()`、`empty_recycle_bin()` | 回收站操作 / Recycle Bin operations |
| `web/i18n.js` | `EN` 字典、`EXCLUDE`、`apply()`、`MutationObserver` | 新增翻译词条 / add translations |
| `web/app.js` | `api()`、各面板渲染 / `api()` and panel rendering | 前端交互 / frontend interaction |

---

## 4. 一次请求的完整链路 / Request Lifecycle

以「批量开机」为例 / Take "batch power on" as an example:

| # | 简体中文 | English |
|---|---|---|
| 1 | `web/app.js` 调 `api('/api/power', {ids, action:'on'})`，`api()` 自动 POST JSON、带 `credentials:'same-origin'`、遇 401 跳登录页 | `web/app.js` calls `api('/api/power', {ids, action:'on'})`; the helper POSTs JSON with `credentials:'same-origin'` and redirects on 401 |
| 2 | `Handler._dispatch()` 解析路径与 query，`auth.session_user(self._token())` 解析 `vmsid` Cookie 或 `Authorization: Bearer` | `Handler._dispatch()` parses path/query and resolves the `vmsid` cookie or `Authorization: Bearer` via `auth.session_user()` |
| 3 | 未登录且路径不在公开白名单 → 401 `{"needLogin": true}`；公开路径见 `PUBLIC_PATHS`（`/login`、`/api/login`、`/api/login_hint`），另有 `/api/identity/report`、`/api/probe/report` 供客户机回调免登录 | Unauthenticated non-public paths get 401 `{"needLogin": true}`; see `PUBLIC_PATHS` (`/login`, `/api/login`, `/api/login_hint`), plus `/api/identity/report` and `/api/probe/report` for guest callbacks |
| 4 | 命中 `ROUTES['/api/power']` → `api_power()` 把 id 列表解析成 vmx 路径 | `ROUTES['/api/power']` → `api_power()` resolves ids to vmx paths |
| 5 | `jobs.create(...)` 建任务 → `jobs.run(job, provision.batch_power, vms, 'on')` 起后台线程 → 立即返回 `{"job": job.id}` | `jobs.create(...)` then `jobs.run(job, provision.batch_power, vms, 'on')` starts a thread and returns `{"job": job.id}` immediately |
| 6 | 前端轮询 `/api/job?id=...&since=...` 拿增量日志、阶段、百分比与逐台目标状态 | The frontend polls `/api/job?id=...&since=...` for incremental logs, stage, percent and per-target states |

> **中文**：任何超过 1 秒的操作都不要写在请求线程里 —— 浏览器刷新/关标签会断连，`ThreadingHTTPServer` 会抛 `BrokenPipeError`（代码已吞掉），但任务应继续跑完。  
> **EN**: Never put operations longer than a second in the request thread — a refresh or closed tab drops the connection (`BrokenPipeError` is already swallowed), but the job must keep running.

---

## 5. 任务模型 / Job Model

```python
from core.jobs import jobs          # 全局单例 / global singleton

job = jobs.create("批量示例 / Demo batch", total=len(vms), kind="demo")
jobs.run(job, my_batch_function, vms)   # fn 的第一个参数必须是 job
return {"job": job.id}
```

`Job` 的常用方法 / Common `Job` methods:

| 方法 / Method | 作用 / Purpose |
|---|---|
| `job.log(msg, level="info")` | 追加一条带时间戳的日志（`info` / `warn` / `error`）/ append a timestamped log line |
| `job.set_stage(text)` | 设置当前阶段文案 / set the current stage label |
| `job.progress(done)` | 更新完成数与百分比 / update completed count and percent |
| `job.target(name, state, stage, msg)` | 更新单台目标机状态（`running` / `done` / `error`）/ update one target's state |
| `job.result(**kw)` | 追加一条结果记录 / append a result record |
| `job.finish("done")` | 结束任务（`jobs.run` 会在函数正常返回后自动调用）/ finish the job (`jobs.run` calls it automatically on normal return) |

| 简体中文 | English |
|---|---|
| 任务持久化在 `data/jobs.json`，`MAX_JOBS=60`，服务重启后仍可查看。 | Jobs persist in `data/jobs.json` with `MAX_JOBS=60` and remain visible after a restart. |
| `jobs.clear(scope="finished")` 永不清理 `running` 状态的任务；一键重置会传 `exclude` 保护重置任务自身。 | `jobs.clear(scope="finished")` never removes `running` jobs; the reset flow passes `exclude` to protect its own job. |
| 任务标题、阶段、日志属**运行数据**，`i18n.js` 明确不翻译，避免把中文任务名翻成半吊子英文。 | Job titles, stages and logs are **runtime data** and are deliberately excluded from translation by `i18n.js`. |

---

## 6. 数据文件 / Data Files

| 文件 / File | 内容 / Contents | 提交到 Git？ / Commit? |
|---|---|---|
| `data/settings.json` | VMware 安装目录、虚拟机根目录、ISO 目录、端口等 | 否 / No |
| `data/users.json` | PBKDF2 密码哈希（首次启动自动初始化 `admin`） | 否 / No |
| `data/sessions.json` | 会话 token 与过期时间（12h TTL） | 否 / No |
| `data/vms.json` | 每台 VM 的固定 IP / MAC 等元数据；删除时清理以释放 IP | 否 / No |
| `data/jobs.json` | 任务记录与日志 | 否 / No |
| `data/identity_reports.json` | 克隆身份初始化回调记录 | 否 / No |
| `data/probe_reports.json` | ISO 自动安装探测报告 | 否 / No |
| `data/macseq.json` | MAC 分配计数器 | 否 / No |
| `data/preseed/`、`data/shots/` | 应答文件与控制台画面缓存 | 否 / No |
| `logs/` | 事件日志、执行日志 | 否 / No |
| `seeds/`、`vms/` | seed ISO 与虚拟机磁盘 | 否 / No |

> **中文**：`core/env.py` 在模块导入时 `os.makedirs()` 自动创建 `data/`、`vms/`、`seeds/`、`logs/`、`shots/`、`preseed/`，所以 clone 后这些目录不存在是正常的。  
> **EN**: `core/env.py` calls `os.makedirs()` at import time for `data/`, `vms/`, `seeds/`, `logs/`, `shots/` and `preseed/`, so their absence after cloning is expected.

---

## 7. 扩展实战 / How to Extend

### 7.1 新增一个 API / Add an API endpoint

```python
# server.py —— 1) 定义处理函数 / define the handler
def api_hello(handler, body):
    # handler: BaseHTTPRequestHandler，可用 self.user / self.query
    # body: 已解析的 JSON dict（GET 时为 {}）
    return {"ok": True, "echo": (body or {}).get("msg", "")}

# 2) 注册到 ROUTES 字典 / register in the ROUTES dict
ROUTES = {
    # ... 已有路由 / existing routes ...
    "/api/hello": api_hello,
}
```

```javascript
// web/app.js —— 前端调用 / frontend call
const d = await api('/api/hello', { msg: 'hi' });   // 自动 POST + JSON + Cookie
```

| 简体中文 | English |
|---|---|
| 处理函数返回 dict，`_json()` 会序列化并加 `Cache-Control: no-store`；返回 `{"error": "..."}` 时前端 `api()` 会弹 toast。 | Return a dict; `_json()` serialises it with `Cache-Control: no-store`. Returning `{"error": "..."}` makes the frontend `api()` show a toast. |
| 默认需要登录会话；确需免登录（如客户机回调）请在 `_dispatch()` 里显式放行，不要直接改 `PUBLIC_PATHS` 以外的鉴权逻辑。 | Endpoints require a session by default; for a genuinely public callback, whitelist it explicitly in `_dispatch()` rather than loosening the auth logic. |
| 新前端资源放 `web/`，通过 `/static/<file>` 引用；若登录页也要用，需确认静态白名单覆盖它。 | Put new frontend assets in `web/` and reference them as `/static/<file>`; if the login page needs them, make sure the static whitelist covers them. |

### 7.2 新增一个批量任务 / Add a batch operation

```python
# core/provision.py
def batch_reboot(job, vms):
    job.set_stage("批量重启 / Reboot VMs")
    for i, v in enumerate(vms):
        job.target(v["name"], "running", stage="重启中 / rebooting")
        ok, msg = vmops.power_off(v["vmx"])          # 复用现有单机函数
        if ok:
            ok, msg = vmops.power_on(v["vmx"])
        job.log("[%s] %s" % (v["name"], msg), "info" if ok else "error")
        job.target(v["name"], "done" if ok else "error",
                   stage="已完成 / done" if ok else "失败 / failed", msg=msg)
        job.result(name=v["name"], id=v["id"], ok=ok, msg=msg)
        job.progress(i + 1)

# server.py
def api_reboot(handler, body):
    vms = _by_ids(body.get("ids") or [])
    job = jobs.create("批量重启虚拟机")
    jobs.run(job, provision.batch_reboot, vms)
    return {"job": job.id}
```

| 简体中文 | English |
|---|---|
| 复用 `vmops.py` 的单机函数，不要在 `provision.py` 里重复拼 `vmrun` 命令。 | Reuse the single-VM functions in `vmops.py`; do not duplicate `vmrun` command assembly in `provision.py`. |
| 每台都要 `job.target(...)` + `job.result(...)`，否则任务中心里那台会一直显示「运行中」。 | Call `job.target(...)` and `job.result(...)` per VM, otherwise that target stays "running" in the Job Center. |
| 删除类任务参考 `batch_delete(concurrency=5)`：先取一次 `running_paths(force=True)` 快照，再并发，最后把 `inventory.vmls` / `vms.json` / `vmnetdhcp.conf` 各写一次。 | For deletion, follow `batch_delete(concurrency=5)`: take one `running_paths(force=True)` snapshot, run in parallel, then write `inventory.vmls`, `vms.json` and `vmnetdhcp.conf` once each. |

### 7.3 前端加按钮与翻译词条 / Add a button and its translation

| # | 简体中文 | English |
|---|---|---|
| 1 | 在 `web/index.html` 加按钮，文案写中文原文 | Add the button in `web/index.html` with the Chinese source text |
| 2 | 在 `web/i18n.js` 的 `EN` 字典里加 `'中文原文': 'English text'` | Add `'中文原文': 'English text'` to the `EN` dictionary in `web/i18n.js` |
| 3 | 属性文案（`title` / `placeholder` / `alt` / `aria-label`）也会被翻译，无需额外处理 | Attribute text (`title` / `placeholder` / `alt` / `aria-label`) is translated too — no extra work |
| 4 | 运行数据（VM 名、IP、任务标题/阶段/日志）不要加进字典；`EXCLUDE` 已排除这些容器 | Do not add runtime data (VM names, IPs, job titles/stages/logs) to the dictionary; `EXCLUDE` already skips those containers |
| 5 | `i18n.js` 同时观察 `document.body` 与 `document.head`（含 `<title>`）；动态插入的 DOM 会自动翻译 | `i18n.js` observes both `document.body` and `document.head` (including `<title>`); dynamically inserted DOM is translated automatically |
| 6 | 语言偏好存 `localStorage['vmforge-lang']`，登录页与主界面共享 | The language preference lives in `localStorage['vmforge-lang']` and is shared with the login page |

> **中文**：改 `i18n.js` 时不要删除 `observer.disconnect() → apply() → observer.observe()` 的顺序，也不要改成「每次都赋值」—— 那会让 `MutationObserver` 自触发死循环（项目早期踩过这个坑）。  
> **EN**: When editing `i18n.js`, keep the `observer.disconnect() → apply() → observer.observe()` order and never assign a value unconditionally — that causes a `MutationObserver` feedback loop (a bug hit earlier in this project).

### 7.4 新增一个 Linux 发行版的无人值守支持 / Support a new Linux distro

| # | 简体中文 | English |
|---|---|---|
| 1 | 在 `core/unattend.py` 的 `detect_iso(name)` 加一条正则，返回 `family` / `distro` / `product` | Add a regex branch to `detect_iso(name)` in `core/unattend.py` returning `family` / `distro` / `product` |
| 2 | 在 `guest_os_for(product)` 映射里补上对应的 VMware `guestOS` 标识 | Add the matching VMware `guestOS` id to `guest_os_for(product)` |
| 3 | 按安装器选 family：`anaconda` → `build_kickstart()`（RHEL 系）、`subiquity` → `build_autoinstall()`（Ubuntu）、`preseed` → `build_preseed()`（Debian） | Pick the family: `anaconda` → `build_kickstart()` (RHEL-like), `subiquity` → `build_autoinstall()` (Ubuntu), `preseed` → `build_preseed()` (Debian) |
| 4 | `build_seed_iso()` 会按 family 生成 `ks.cfg` / `user-data` + `meta-data` / `preseed.cfg`，卷标 `OEMDRV` 或 `CIDATA`，再用 `mkisofs` 打成 seed ISO | `build_seed_iso()` emits `ks.cfg` / `user-data` + `meta-data` / `preseed.cfg` with label `OEMDRV` or `CIDATA`, then packs it with `mkisofs` |
| 5 | 未识别的 ISO 返回 `family="manual"`，程序仍会建机并挂载 ISO，只是跳过无人值守 —— 这是刻意保留的兜底 | Unknown ISOs return `family="manual"`: the VM is still created with the ISO attached, just without unattended install — an intentional fallback |
| 6 | 若该发行版需要引导菜单交互（Debian 曾需要），参考 `_inject_debian_boot()` 用 `core/rfb.py` 注入按键 | If the installer needs boot-menu interaction (Debian did), see `_inject_debian_boot()` which injects keystrokes via `core/rfb.py` |

> **中文**：`windows` family 明确返回「Windows 自动应答暂未内置」，不要误以为改个映射就能自动装 Windows。  
> **EN**: The `windows` family explicitly returns "no Windows answer file bundled" — do not assume a mapping change enables unattended Windows installs.

### 7.5 改 VNC / 端口策略 / Change the VNC / port policy

| 简体中文 | English |
|---|---|
| 端口池 `5900–5959` 定义在 `core/vmops.py`；`alloc_vnc_port()` 池耗尽时返回 `None`，调用方必须明确报错，**绝不静默复用 5900**。 | The `5900–5959` pool lives in `core/vmops.py`; `alloc_vnc_port()` returns `None` when exhausted and callers must report an error — **never silently reuse 5900**. |
| `_port_free()` 会探测系统实际占用（不只是查本项目元数据），避免与外部 VNC 程序冲突。 | `_port_free()` checks real OS-level port occupancy (not just this app's metadata) to avoid collisions with external VNC programs. |
| 端口**按需分配**：开机流程 `power_on → vnc_setup` 分配，关机 `vnc_release()` 清 `.vmx` 与元数据。100+ 台登记也不会占满端口池。 | Ports are **on demand**: `power_on → vnc_setup` allocates, `vnc_release()` clears the `.vmx` and metadata on power-off. Registering 100+ VMs does not exhaust the pool. |
| WebSocket 代理复用 58888 的 `/ws/vnc?id=<VMID>`，不额外开端口；前端资源在 `web/novnc/`（MPL 2.0，勿删 LICENSE）。 | The WebSocket bridge reuses 58888 at `/ws/vnc?id=<VMID>`; no extra port. Frontend assets are in `web/novnc/` (MPL 2.0 — keep its LICENSE). |

---

## 8. 调试与自检 / Debug & Preflight

| 工具 / Tool | 用途 / Purpose |
|---|---|
| `tools/init_check.py`、`setup.bat` | 首次部署自检：Python、工具链、目录、端口、账号 / preflight: Python, toolchain, dirs, ports, account |
| 回归与验收脚本属于开发过程产物，**不随发布包分发**，仓库里只保留上面这个运行时自检。 | Regression and acceptance scripts are development artifacts, **not shipped**; only the runtime preflight above is included. |

```bat
REM 全量语法检查 / full syntax check
runtime\python.exe -m py_compile server.py core\*.py
node --check web\app.js && node --check web\i18n.js

```

| 简体中文 | English |
|---|---|
| 涉及 VMware CLI 行为时，记录 Workstation 版本与客户机系统，Issue/PR 里附上。 | For VMware CLI behavior, record the Workstation version and guest OS in your Issue/PR. |

---

## 9. 常见坑 / Pitfalls

| 简体中文 | English |
|---|---|
| **不要做成 Windows 服务 / 开机自启**：Session 0 里 `vmrun` / `vmcli` 恒返回 `rc=5`，功能全废。 | **Never run as a Windows service / auto-start**: in Session 0, `vmrun` / `vmcli` always return `rc=5`. |
| 固定 IP 需要重启 `VMnetDHCP` 服务；失败时用管理员身份运行 `run.bat`。 | Fixed IPs require restarting the `VMnetDHCP` service; run `run.bat` as Administrator if that fails. |
| 每次 `vmrun list` 约 0.6–0.7 秒：批量操作里要复用快照（`running_paths(force=True)`），不要每台各查一次。 | Each `vmrun list` costs ~0.6–0.7s: reuse one snapshot (`running_paths(force=True)`) in batch ops instead of querying per VM. |
| `inventory.vmls` / `vms.json` / `vmnetdhcp.conf` 是共享文件，并发写会互相覆盖；`batch_delete` 已改为各写一次，二开时别退回逐台写。 | `inventory.vmls`, `vms.json` and `vmnetdhcp.conf` are shared files; parallel writes clobber each other. `batch_delete` writes each once — do not regress to per-VM writes. |
| 删除虚拟机必须同时清 `vms.json` 元数据、`inventory.vmls` 注册项与 DHCP 绑定，否则该 IP 永远显示「已占用」。 | Deleting a VM must clear `vms.json` metadata, the `inventory.vmls` entry and the DHCP binding, or the IP stays "occupied" forever. |
| 无 VMware Tools 的机器别等 soft 关机 25 秒：`check_tools(vmx, timeout=6)` 短探测后直接 hard，并标注「降级强制断电」。 | Do not wait 25s for a soft power-off on VMs without VMware Tools: use `check_tools(vmx, timeout=6)` then hard off, marked as degraded. |
| `i18n.js` 的 `MutationObserver` 必须只在值变化时赋值，否则自触发死循环；切回中文靠 `data-i18n-zh-*` 还原。 | `i18n.js` must only assign a value when it changes, or the `MutationObserver` loops; switching back to Chinese restores text from `data-i18n-zh-*`. |
| `app.js` 有重设 `document.title` 的逻辑，改标题时两处都要同步；`i18n.js` 会观察 `document.head`。 | `app.js` resets `document.title`; when changing the title, update both places. `i18n.js` observes `document.head`. |
| 登录页加载的静态资源必须可匿名访问，否则 302 到登录页会被当脚本解析报错。 | Static assets used by the login page must be anonymously accessible, or the 302 to the login page is parsed as a script. |
| 不要提交 `data/`、`logs/`、`vms/`、`seeds/`、`临时/`；`.gitattributes` 保护了 `runtime/` 的二进制，别把它加进 `.gitignore`。 | Never commit `data/`, `logs/`, `vms/`, `seeds/`, `临时/`; `.gitattributes` protects `runtime/` binaries — do not ignore that folder. |
| 回收站 API（`SHFileOperationW`）是同步且较慢的；批量删除靠并发掩盖，不要改成「先标记后慢慢删」而破坏一致性。 | The Recycle Bin API (`SHFileOperationW`) is synchronous and slow; deletion uses concurrency to hide it — do not switch to lazy deletion and break consistency. |
| **不要硬编码网段**：`net_info()` 从 `vmnetdhcp.conf` / `vmnetnat.conf` 动态读取网段、掩码、网关与宿主机地址；读不到时明确报错，绝不回退到固定网段。详见 [COMPATIBILITY.md](COMPATIBILITY.md)。 | **Never hardcode a subnet**: `net_info()` reads subnet / mask / gateway / host dynamically from `vmnetdhcp.conf` / `vmnetnat.conf`; a missing config raises a clear error instead of falling back to a fixed subnet. See [COMPATIBILITY.md](COMPATIBILITY.md). |

---

## 10. 编码约定 / Conventions

| 简体中文 | English |
|---|---|
| 只用 Python 标准库与浏览器原生 API；不引入 pip 包、不引入前端框架与构建步骤、不引入数据库。 | Stdlib-only Python and native browser APIs; no pip packages, no frontend framework/build step, no database. |
| 代码与运行数据分离；所有可配置路径走 `env.settings()`，代码里不写死盘符、用户名或安装路径。 | Keep code and runtime data separate; all configurable paths go through `env.settings()`; no hardcoded drive letters, usernames or install paths. |
| 用户可见的中文文案都要在 `i18n.js` 有对应英文；运行数据保持原文。 | Every user-facing Chinese string needs an English entry in `i18n.js`; runtime data stays untranslated. |
| 长时间操作一律走 `jobs.create()` + `jobs.run()`，接口立即返回 job id。 | All long operations go through `jobs.create()` + `jobs.run()`; endpoints return a job id immediately. |
| 危险操作（删除、重置）遵循「影响预览 → 一次性令牌 → 用户勾选 → 二次确认」，并尽量可还原（回收站）。 | Destructive operations follow "impact preview → one-time token → checkbox → second confirmation" and stay recoverable (Recycle Bin) where possible. |
| 注释与文档保持中英双语；代码标识符用英文，日志文案用中文（属运行数据）。 | Keep comments and docs bilingual; identifiers in English, log messages in Chinese (runtime data). |
| 提交前跑语法检查，不要提交运行数据。 | Run syntax checks before committing; never commit runtime data. |

---

## 11. 修改后再分发 / Redistributing Your Fork

| 简体中文 | English |
|---|---|
| 本项目为 **PolyForm Noncommercial License 1.0.0**：你可以任意修改与再分发，但**衍生作品仍须遵守同样的非商业限制**，并随附许可证与 `Required Notice` 版权行。 | Licensed under **PolyForm Noncommercial License 1.0.0**: you may modify and redistribute freely, but **derivative works remain under the same noncommercial terms**, with the license and the `Required Notice` line attached. |
| 商业使用（含公司内部、付费托管、随商业产品分发）需向作者取得书面授权；请勿在二开版里擅自改成 MIT / Apache / GPL。 | Commercial use (including internal corporate use, paid hosting, bundling with commercial products) requires written permission from the author; do not silently relicense your fork as MIT / Apache / GPL. |
| 内置 `runtime/`（PSF License）与 `web/novnc/`（MPL 2.0）保留各自许可证；发布时不要删除这两个 LICENSE 文件。 | The bundled `runtime/` (PSF License) and `web/novnc/` (MPL 2.0) keep their own licenses; do not remove those LICENSE files when publishing. |
| 版权署名见 `NOTICE.md`（`Catllx`）；衍生作品仍需随附许可证与 `Required Notice` 行。 | The copyright holder is in `NOTICE.md` (`Catllx`); derivative works must keep the license and `Required Notice` line. |

---

## 相关文档 / See Also

- [主 README](../README.md) · [功能介绍](FEATURES.md) · [发布指南](README.md) · [展示页](../index.html)
- Main [README](../README.md) · [Feature tour](FEATURES.md) · [Publishing guide](README.md) · [Showcase](../index.html)
