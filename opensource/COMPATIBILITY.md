# 通用性、开发环境与适配范围 / Portability, Dev Environment & Compatibility

> 本项目是**通用工具**，不绑定作者的机器、网段、盘符或用户名。  
> This project is a **general-purpose tool** — it is not tied to the author's machine, subnet, drive letters or usernames.
>
> 本文说明：作者在哪测的、哪些系统实测过、哪些环节仍需要人工参与、文档里的示例怎么标注。  
> This document covers: where it was developed and tested, which guest OSes were verified, which steps still need a human, and how examples are marked.

简体中文与 English 逐项对照；截图见 [`FEATURES.md`](FEATURES.md) 与 [`screenshots/`](screenshots/)。
Bilingual throughout; screenshots live in [`FEATURES.md`](FEATURES.md) and [`screenshots/`](screenshots/).

---

## 1. 作者开发环境（仅作标注，不是使用要求）/ Author's dev environment (for reference only, NOT a requirement)

| 项目 / Item | 值 / Value |
|---|---|
| 操作系统 / OS | Windows（中文环境 / Chinese locale） |
| 虚拟化平台 / Hypervisor | VMware Workstation Pro **26.0.1**（另在 17.x 上验证 / also verified on 17.x） |
| Python | **3.13.14**，纯标准库；随包内置绿色版 / bundled portable build, stdlib only |
| 测试机硬件 / Test hardware | CPU 20 核 / 内存 31.7 GB / 数据盘剩余 1.1 TB |
| 虚拟网络 / Virtual network | VMnet8 NAT `192.168.88.0/24`，宿主机虚拟网卡 `192.168.88.1`，NAT 网关 `192.168.88.2` |
| 浏览器 / Browser | Google Chrome（真实渲染回归 / real-render regressions via CDP） |
| 服务端口 / Ports | 主服务 `0.0.0.0:58888`，身份回调 `0.0.0.0:58889` |

**中文**：上表只是**作者测试时的环境**，使用者不必相同。`192.168.88.0/24` 是本项目的 `example` 网段，只出现在历史截图与 `example` 示例里；程序运行时从使用者本机 `C:\ProgramData\VMware\vmnetdhcp.conf` 与 `vmnetnat.conf` 读取真实网段、掩码、网关、DHCP 池与宿主机地址。  
**EN**: The table describes **the author's test machine only** — your setup does not have to match. `192.168.88.0/24` is this project's `example` subnet and appears only in historical screenshots, test reports and examples. At runtime the program reads the real subnet, mask, gateway, DHCP range and host address from your local `C:\ProgramData\VMware\vmnetdhcp.conf` and `vmnetnat.conf`.

---

## 2. 不同网段能否通用 / Does it work on a different subnet?

**能 / Yes.** 使用者是 `192.168.11.x`、`172.16.x.x`、`10.x.x.x` 或任何其他网段，都不需要改代码。
No code change is needed whether your LAN is `192.168.11.x`, `172.16.x.x`, `10.x.x.x` or anything else.

| 简体中文 | English |
|---|---|
| 网段 / 掩码 / 网关 / DHCP 池 / 宿主机地址全部由 `core/env.py:read_vmnet_conf()` 动态解析，不写死。 | Subnet / mask / gateway / DHCP range / host address are all parsed dynamically by `core/env.py:read_vmnet_conf()`; nothing is hardcoded. |
| 填 IP 段时用 `ip_in_net()` 校验是否属于当前网段；不属于会明确报错，并给出**基于当前网段**的示例。 | A supplied IP range is validated with `ip_in_net()` against the current subnet; a foreign range is rejected with a **subnet-specific** example. |
| 留空则从该网段 `.10` 起自动挑空闲地址，并跳过网关、宿主机与已占用 IP。 | Leave it blank to auto-pick free addresses from `.10` in that subnet, skipping the gateway, host address and occupied IPs. |
| 网关 / DNS / 应答文件里的静态网络 / 克隆身份初始化 / Debian preseed 回调地址 / `vmnetdhcp.conf` 静态绑定，都跟着使用者实际配置走。 | Gateway / DNS / static networking in answer files / clone identity init / Debian preseed callback URL / `vmnetdhcp.conf` reservations all follow the user's real config. |
| 读不到 VMware 虚拟网络配置时**不再回退到任何固定网段**，而是明确报错提示检查 VMware 安装与配置文件。 | If the VMware config cannot be read, it **no longer falls back to a fixed subnet** — it raises a clear error asking you to check the VMware install and config. |

**实测 / Verified**：模拟 4 种网段，`28 / 28` 项通过，且**不修改本机任何 VMware 配置**：

| 模拟网段 / Simulated subnet | 掩码 / Mask | 结果 / Result |
|---|---|---|
| `192.168.11.0` | `255.255.255.0` | 通过 / PASS（IP 段、自动分配、DHCP 绑定、异网段拒绝） |
| `172.16.5.0` | `255.255.255.0` | 通过 / PASS |
| `10.20.30.0` | `255.255.255.0` | 通过 / PASS |
| `172.16.0.0` | `255.255.0.0`（/16） | 通过 / PASS（手动填完整 IP 段可用） |

**边界与已知限制 / Limits**

| 简体中文 | English |
|---|---|
| VMware 默认 `vmnet8` = NAT、`vmnet1` = 仅主机；若把 NAT 改到别的 vmnet 段，请自行确认（建机流程按 `type` 找 NAT，克隆回调仍以 vmnet8 为准）。 | VMware defaults to `vmnet8` = NAT and `vmnet1` = host-only. If you moved NAT to another segment, verify it yourself (creation finds NAT by `type`; the clone callback still targets vmnet8). |
| IP 自动分配按 /24 习惯取网段前三段；非 /24（如 /16）下**手动填完整 IP 段完全可用**，留空自动分配只覆盖前三段那个 /24 区间（实测仍在同一网段内）。 | Auto-assignment takes the first three octets (a /24 habit). On non-/24 networks, **typing a full IP range works fine**; blank auto-assign only covers that one /24 slice (still inside the subnet, as tested). |
| DNS 默认 `223.5.5.5,114.114.114.114`（公共 DNS，可在新建向导高级选项里改）；纯离线内网不影响固定 IP 与 SSH。 | Default DNS is `223.5.5.5,114.114.114.114` (public DNS, editable in the wizard's advanced options); a fully offline intranet still gets fixed IPs and SSH. |
| 虚拟机根目录、ISO 目录、VMware 安装目录全部可配置，代码里没有写死盘符、用户名或安装路径。 | VM roots, ISO dirs and the VMware install dir are all configurable; no drive letter, username or install path is hardcoded. |

---

## 3. 已适配系统（10 个 ISO 逐一实测）/ Verified guest OSes (10 ISOs, tested one by one)

| 发行版 / Distro | 实测版本 / Tested version | 无人值守方式 / Unattended method | 结果 / Result |
|---|---|---|---|
| Ubuntu Server | 24.04.5 / 26.04.1 | Subiquity Autoinstall（`user-data` + `meta-data`，卷标 `CIDATA`） | 通过 / PASS |
| Debian | 13.8 | Preseed（`preseed.cfg`，卷标 `OEMDRV`）+ **自动 GRUB 引导参数注入** | 通过 / PASS |
| Rocky Linux | 9.9 / 10.3 | Anaconda Kickstart（`ks.cfg`，卷标 `OEMDRV`） | 通过 / PASS |
| AlmaLinux | 9.9 / 10.3 | Anaconda Kickstart | 通过 / PASS |
| openEuler | 24.03 LTS SP4 | Anaconda Kickstart | 通过 / PASS |
| 银河麒麟 Kylin | V10 SP3 / V11 | Anaconda Kickstart | 通过 / PASS |

**中文**：全部 10 个 ISO 完成实际安装与验收：进入系统、固定 IP、SSH 22 可用、`machine-id` 与 SSH Host Keys 重新生成、hostname 经客户机 shell 回报。发行版由 `core/unattend.py:detect_iso()` 按 ISO 文件名识别，分别走 Kickstart / Autoinstall / preseed 三条模板。  
**EN**: All 10 ISOs completed a real install and acceptance check: booted into the system, fixed IP, SSH on port 22, fresh `machine-id` and SSH Host Keys, hostname reported from the guest shell. `core/unattend.py:detect_iso()` recognises the distro from the ISO filename and routes to Kickstart / Autoinstall / preseed templates.

> **中文**：Ubuntu / Debian 的部分版本安装器会忽略应答文件里的 `hostname` / `username`，装出来是默认身份（`ubuntu-server` / `debian`）。SSH、IP、machine-id、SSH Host Keys 均正常，属于安装器行为，不影响使用。  
> **EN**: Some Ubuntu / Debian installer versions ignore `hostname` / `username` in the answer file and produce the default identity (`ubuntu-server` / `debian`). SSH, IP, machine-id and Host Keys are fine — this is installer behaviour and does not affect usability.

---

## 4. 需要人工参与 / 交互的环节 / Steps that still need a human

| 环节 / Step | 简体中文 | English |
|---|---|---|
| 首次配置向导 / First-run wizard | 一次性人工确认 VMware 安装目录、虚拟机根目录、ISO 目录；之后全部可配置，换机器不用改代码。 | One-time manual confirmation of the VMware install dir, VM root and ISO dir; everything stays configurable afterwards, no code changes when moving machines. |
| Debian 13 引导注入 / Debian boot injection | 工具**自动**经 VMware 原生 VNC 检测 GRUB 菜单并注入 `preseed/url=...` 引导参数，**无需人工敲键**；若菜单识别失败，需人工在 Workstation 窗口完成安装。 | The tool **automatically** detects the GRUB menu over VMware's native VNC and injects the `preseed/url=...` boot parameters — **no manual keystrokes**. If detection fails, finish the install manually in the Workstation window. |
| 未识别的 ISO / Unknown ISO | `family=manual`：能建空虚拟机并挂载 ISO，但**需人工安装系统**；刻意不做无人值守兜底。 | `family=manual`: an empty VM is created with the ISO attached, but **the OS is installed manually**; unattended install is intentionally skipped. |
| Windows / Windows | 不内置自动应答（`build_seed_iso()` 明确返回提示），需人工安装。 | No answer file is bundled (`build_seed_iso()` returns an explicit notice); install manually. |
| 无 VMware Tools / No VMware Tools | guest 通道（建普通用户 / 授 sudo / 提权 / 执行命令）不可用；不影响建机、装机判定、固定 IP、快照、磁盘、克隆。 | Guest-channel features (create user / grant sudo / privilege / run command) are unavailable; creation, install detection, fixed IPs, snapshots, disks and cloning are unaffected. |
| 管理员权限 / Admin rights | 固定 IP 的 DHCP 绑定与 `VMnetDHCP` 重启需要管理员；非管理员时静态 IP 仍生效，新绑定等下次服务重启加载。 | DHCP reservations and restarting `VMnetDHCP` need admin rights; without them static IPs still work and new bindings load on the next service restart. |
| 图形安装界面 / Graphical installer | 无头静态截图是灰屏；看画面请用浏览器实时画面（noVNC）或打开 Workstation 窗口。 | Headless static screenshots are blank; use the live browser screen (noVNC) or open the Workstation window. |
| 登录与安全 / Login & security | 首次登录后建议立即修改默认密码；服务默认绑 `0.0.0.0:58888`，建议用防火墙限制端口。 | Change the default password right after first login; the service binds `0.0.0.0:58888` by default, so restrict the port with a firewall. |

---

## 5. 文档里的示例约定 / How examples are marked

**中文**：文中带 `example` / 「示例」标注的值都来自**作者开发环境**，不是固定要求，请按本机实际情况替换：

| 示例 / Example | 替换为 / Replace with |
|---|---|
| `192.168.88.100-110 (example)` | 向导里显示的实际网段，例如 `192.168.11.100-110` / `172.16.5.100-110` |
| `admin / qwe123R! (example)` | 首次登录后立即修改的新密码 |
| `labadmin / qwe123R! (example)` | 新建向导「高级选项」里自定义的客户机账号 |
| `D:\... (example)` | 首次配置向导按本机探测结果填写的路径 |

程序本身**不硬编码**任何网段、盘符、用户名或安装路径；示例只出现在文档、截图与占位提示里。

**EN**: Every value marked `example` comes from **the author's dev environment** and is not a requirement — replace it with your own:

| Example | Replace with |
|---|---|
| `192.168.88.100-110 (example)` | Your actual subnet shown in the wizard, e.g. `192.168.11.100-110` / `172.16.5.100-110` |
| `admin / qwe123R! (example)` | A new password set right after first login |
| `labadmin / qwe123R! (example)` | Your own guest account in the wizard's advanced options |
| `D:\... (example)` | Paths detected by the first-run wizard on your machine |

The program **hardcodes** no subnet, drive letter, username or install path; examples appear only in docs, screenshots and placeholder hints.

---

## 6. 中英双语界面与截图 / Bilingual UI & screenshots

| 简体中文 | English |
|---|---|
| 界面支持亮 / 暗主题与中 / 英切换，导航、按钮、表头、弹窗、引导文案全量翻译；虚拟机名、IP、任务标题/阶段/日志属运行数据，保持原文。 | The UI supports Light / Dark and Chinese / English. Navigation, buttons, headers, dialogs and hints are fully translated; VM names, IPs and job titles/stages/logs are runtime data and stay untranslated. |
| 截图同时提供中文与英文版本：[`screenshots/dashboard-dark.png`](screenshots/dashboard-dark.png)、[`screenshots/dashboard-en.png`](screenshots/dashboard-en.png)、[`screenshots/dashboard-light-en.png`](screenshots/dashboard-light-en.png)、[`screenshots/reset-zh.png`](screenshots/reset-zh.png) 与 [`screenshots/reset-en.png`](screenshots/reset-en.png)。 | Screenshots come in both languages: [`dashboard-dark.png`](screenshots/dashboard-dark.png), [`dashboard-en.png`](screenshots/dashboard-en.png), [`dashboard-light-en.png`](screenshots/dashboard-light-en.png), [`reset-zh.png`](screenshots/reset-zh.png) and [`reset-en.png`](screenshots/reset-en.png). |
| 完整功能介绍见 [`FEATURES.md`](FEATURES.md)，可视化展示页见 [`../index.html`](../index.html)。 | See [`FEATURES.md`](FEATURES.md) for the full feature tour and [`../index.html`](../index.html) for the visual showcase. |

---

## 7. 相关文档 / See Also

- [功能介绍 / Feature tour](FEATURES.md) · [二开说明 / Developer guide](DEVELOPMENT.md) · [发布指南 / Publishing guide](README.md)
- [主 README / Main README](../README.md) · [可视化展示页 / Showcase](../index.html) · [功能介绍 / Feature tour](FEATURES.md) · [发布指南 / Publishing guide](README.md)
