"""环境探测与全局配置：VMware 工具链定位、设置读写、ISO 扫描、虚拟机清单、虚拟网络解析。"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

# ---------- 基础路径 ----------
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE, "data")
VM_ROOT = os.path.join(BASE, "vms")
SEED_DIR = os.path.join(BASE, "seeds")
LOG_DIR = os.path.join(BASE, "logs")
WEB_DIR = os.path.join(BASE, "web")
TMP_DIR = os.path.join(BASE, "临时")
# vmcli 的 captureScreenshot 不支持非 ASCII 路径，截图缓存放在纯英文目录
SHOT_DIR = os.path.join(DATA_DIR, "shots")
# Debian preseed 需要开机后通过 preseed/url 拉取：发布到 data/preseed/ 由内置 HTTP 服务提供
PRESEED_DIR = os.path.join(DATA_DIR, "preseed")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
META_FILE = os.path.join(DATA_DIR, "vms.json")

for d in (DATA_DIR, VM_ROOT, SEED_DIR, LOG_DIR, SHOT_DIR, PRESEED_DIR):
    os.makedirs(d, exist_ok=True)

VMREST_PORT = 8697


def detect_workstation():
    """返回 VMware Workstation 安装目录（含 vmrun.exe 的目录）。

    查找顺序：环境变量 VMFORGE_VMWARE_DIR → 设置里手动指定的 vmwareDir → 注册表 →
    各盘常见路径（Program Files / Program Files (x86) / VMware）。
    换机器部署时如果装在非默认目录，在「设置 → VMware 安装目录」里填一次即可。
    """
    candidates = []
    env_dir = (os.environ.get("VMFORGE_VMWARE_DIR") or "").strip()
    if env_dir:
        candidates.append(env_dir)
    try:
        if os.path.isfile(SETTINGS_FILE):
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                manual = (json.load(f).get("vmwareDir") or "").strip()
            if manual:
                candidates.append(manual)
    except Exception:  # noqa: BLE001
        pass
    try:
        import winreg
        for hive, key in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\VMware, Inc.\VMware Workstation"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\VMware, Inc.\VMware Workstation"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\VMware, Inc.\VMware Workstation"),
        ):
            try:
                with winreg.OpenKey(hive, key) as k:
                    p, _ = winreg.QueryValueEx(k, "InstallPath")
                    if p:
                        candidates.append(p)
            except OSError:
                pass
    except ImportError:
        pass
    # 环境变量里通常有 ProgramFiles / ProgramFiles(x86)，先试这些，再兜底各盘符
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        base = os.environ.get(var)
        if base:
            candidates.append(os.path.join(base, "VMware", "VMware Workstation"))
    for drive in ("C:", "D:", "E:", "F:", "G:"):
        candidates.append(os.path.join(drive, "Program Files (x86)", "VMware", "VMware Workstation"))
        candidates.append(os.path.join(drive, "Program Files", "VMware", "VMware Workstation"))
        candidates.append(os.path.join(drive, "VMware", "VMware Workstation"))
    for c in candidates:
        if c and os.path.isfile(os.path.join(c, "vmrun.exe")):
            return os.path.normpath(c)
    return None


def detect_vm_dir():
    """探测 VMware Workstation 默认的虚拟机存放目录（不存在则返回空）。"""
    cands = []
    try:
        import winreg
        # Workstation 把默认虚拟机路径写在 preferences.ini，不是注册表；先读文件
    except ImportError:
        pass
    pref = os.path.join(os.environ.get("APPDATA") or "", "VMware", "preferences.ini")
    if os.path.isfile(pref):
        try:
            text = open(pref, "r", encoding="utf-8", errors="ignore").read()
            m = re.search(r'prefvmx\.defaultVMPath\s*=\s*"([^"]+)"', text)
            if m:
                cands.append(m.group(1))
        except OSError:
            pass
    home = os.path.expanduser("~")
    cands.append(os.path.join(home, "Documents", "Virtual Machines"))
    cands.append(os.path.join(home, "Documents", "Virtual Machines.localized"))
    for c in cands:
        try:
            if c and os.path.isdir(c):
                return os.path.normpath(c)
        except OSError:
            continue
    return ""


def detect_iso_dirs():
    """在常见位置找放 ISO 的目录（只返回确实含 .iso 的目录）。"""
    home = os.path.expanduser("~")
    cands = [
        os.path.join(home, "Documents", "Virtual Machines", "ISO"),
        os.path.join(home, "Documents", "Virtual Machines", "00.Virtual ISO"),
        os.path.join(home, "ISO"),
        os.path.join(home, "ISOs"),
        os.path.join(home, "Downloads"),
    ]
    for drive in ("C:", "D:", "E:", "F:", "G:"):
        cands.append(os.path.join(drive, "ISO"))
        cands.append(os.path.join(drive, "ISOs"))
        cands.append(os.path.join(drive, "Virtual Machine", "00.Virtual ISO"))
        cands.append(os.path.join(drive, "Virtual Machine", "ISO"))
        cands.append(os.path.join(drive, "VMs", "ISO"))
    out = []
    for c in cands:
        try:
            if c and os.path.isdir(c) and any(f.lower().endswith(".iso") for f in os.listdir(c)):
                p = os.path.normpath(c)
                if p not in out:
                    out.append(p)
        except OSError:
            continue
    return out


WS = detect_workstation()


def tool(name):
    """定位工具可执行文件绝对路径。"""
    if not WS:
        raise RuntimeError("未找到 VMware Workstation 安装目录，请确认已安装 Workstation Pro")
    p = os.path.join(WS, name)
    if not os.path.isfile(p):
        raise RuntimeError("缺少工具: %s" % p)
    return p


VMRUN = os.path.join(WS, "vmrun.exe") if WS else None
VMCLI = os.path.join(WS, "vmcli.exe") if WS else None
VDISK = os.path.join(WS, "vmware-vdiskmanager.exe") if WS else None
MKISOFS = os.path.join(WS, "mkisofs.exe") if WS else None
VMWARE_UI = os.path.join(WS, "vmware.exe") if WS else None


def refresh_tools():
    """重新探测 VMware 安装目录（改了 vmwareDir 设置后调用，免重启服务）。"""
    global WS, VMRUN, VMCLI, VDISK, MKISOFS, VMWARE_UI
    WS = detect_workstation()
    VMRUN = os.path.join(WS, "vmrun.exe") if WS else None
    VMCLI = os.path.join(WS, "vmcli.exe") if WS else None
    VDISK = os.path.join(WS, "vmware-vdiskmanager.exe") if WS else None
    MKISOFS = os.path.join(WS, "mkisofs.exe") if WS else None
    VMWARE_UI = os.path.join(WS, "vmware.exe") if WS else None
    return WS


def decode(b):
    for enc in ("utf-8", "gbk", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", "replace")


def run(cmd, timeout=180, cwd=None, input_text=None):
    """执行命令，返回 (returncode, 输出文本)。不抛异常。

    失败（rc != 0）时把命令行和输出追加到 logs/exec.log，方便排查"报错但没信息"的情况。
    """
    try:
        cp = subprocess.run(
            cmd,
            cwd=cwd,
            input=input_text.encode("utf-8") if input_text is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
        out = decode(cp.stdout)
        if cp.returncode != 0:
            _log_exec(cmd, cp.returncode, out)
        return cp.returncode, out
    except subprocess.TimeoutExpired as e:
        out = decode(e.stdout or b"")
        _log_exec(cmd, 124, out)
        return 124, out + "\n[超时] 命令执行超过 %ss：%s" % (timeout, cmd[0] if cmd else "")
    except Exception as e:  # noqa: BLE001
        _log_exec(cmd, -1, str(e))
        return 1, "[异常] %s" % e


def log_event(msg):
    """记一条运行事件到 logs/events.log（不抛异常）。"""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, "events.log"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:  # noqa: BLE001
        pass


def _log_exec(cmd, rc, out):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, "exec.log"), "a", encoding="utf-8") as f:
            f.write("[%s] rc=%s cmd=%s\nout=%s\n\n"
                    % (time.strftime("%Y-%m-%d %H:%M:%S"), rc,
                       " ".join(str(c) for c in cmd), (out or "").strip()[:2000]))
    except Exception:  # noqa: BLE001
        pass


def vmrun(args, timeout=180):
    return run([VMRUN, "-T", "ws"] + args, timeout=timeout)


# ---------- 设置 ----------
DEFAULT_SETTINGS = {
    "httpPort": 58888,
    "vmwareDir": "",          # 留空 = 自动探测（注册表 + 环境变量 + 各盘常见路径）
    "vmRoots": [VM_ROOT],
    "isoDirs": [],            # 留空 = 首次启动时在界面里配置（或自动探测常见目录）
    "bootTimeout": 240,
    "guestUser": "labadmin",
    "guestPassword": "qwe123R!",
    "rootPassword": "qwer123R!",
    "addUserName": "test",
    "addUserPassword": "qwe123",
    "dnsServers": "223.5.5.5,114.114.114.114",
    "vncPassword": "vmconsole",
    "defaultFirmware": "efi",
    "defaultNet": "nat",
    "setupDone": False,       # 首次配置向导是否走完
}

_settings = None


def settings():
    global _settings
    if _settings is None:
        s = dict(DEFAULT_SETTINGS)
        if os.path.isfile(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                    s.update(json.load(f))
            except Exception:  # noqa: BLE001
                pass
        for key in ("vmRoots", "isoDirs"):
            if isinstance(s.get(key), list):
                s[key] = [os.path.normpath(x) for x in s[key] if str(x).strip()]
        _settings = s
    return _settings


def save_settings(patch):
    global _settings
    s = dict(settings())
    s.update(patch or {})
    for key in ("vmRoots", "isoDirs"):
        if isinstance(s.get(key), list):
            s[key] = [os.path.normpath(x) for x in s[key] if str(x).strip()]
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
    _settings = s
    return s


def path_health():
    """检查配置里引用的外部路径是否还存在（迁移到新电脑后用来提示重新配置）。"""
    s = settings()
    out = {"workstation": {"path": WS, "ok": bool(WS and os.path.isfile(os.path.join(WS, "vmrun.exe")))},
           "vmRoots": [], "isoDirs": [], "issues": []}
    for r in s.get("vmRoots") or []:
        ok = os.path.isdir(r)
        out["vmRoots"].append({"path": r, "ok": ok})
        if not ok:
            out["issues"].append("虚拟机目录不存在：%s" % r)
    for d in s.get("isoDirs") or []:
        ok = os.path.isdir(d)
        out["isoDirs"].append({"path": d, "ok": ok})
        if not ok:
            out["issues"].append("ISO 目录不存在：%s" % d)
    if not out["workstation"]["ok"]:
        out["issues"].append("未找到 VMware Workstation（需要指定含 vmrun.exe 的安装目录）")
    return out


def env_issues(isos=None, health=None):
    """汇总「从干净环境直接运行时可能踩到的环境问题」，供界面横幅、启动打印与自检共用。

    返回 [{code, level, msg, hint, msgEn, hintEn}]，level 为 error / warn。
    统一在这里判定，避免前端、启动日志、init_check.py 各写一套判断导致提示口径不一致；
    同时自带英文文案，切换英文界面时不会残留中文。用户数据（路径、文件名）不翻译。
    """
    h = health or path_health()
    if isos is None:
        isos = scan_isos()
    out = []

    if not h["workstation"]["ok"]:
        out.append({
            "code": "vmware", "level": "error",
            "msg": "未找到 VMware Workstation：创建、开关机、克隆等功能都不可用",
            "msgEn": "VMware Workstation not found: create, power and clone are unavailable",
            "hint": "点右上角用户名 →「设置 / 首次配置」，填写含 vmrun.exe 的安装目录",
            "hintEn": "Click your username → Settings / First-run setup, then enter the folder containing vmrun.exe",
        })

    missing = [name for name, p in (
        ("vmrun.exe", VMRUN), ("vmcli.exe", VMCLI),
        ("vmware-vdiskmanager.exe", VDISK), ("mkisofs.exe", MKISOFS),
    ) if not p or not os.path.isfile(p)]
    if missing:
        out.append({
            "code": "tools", "level": "warn",
            "msg": "VMware 工具链不完整：" + "、".join(missing),
            "msgEn": "Incomplete VMware toolchain: " + ", ".join(missing),
            "hint": "vmrun.exe 为必需项；mkisofs.exe 缺失会影响无人值守安装，请检查安装目录",
            "hintEn": "vmrun.exe is required; a missing mkisofs.exe breaks unattended installs. Check the install folder",
        })

    for issue in h.get("issues") or []:
        # 已由上面 code=vmware 的 error 覆盖，不重复列一条
        if "未找到 VMware Workstation" in issue:
            continue
        zh = issue
        en = issue
        for prefix, en_prefix in (("虚拟机目录不存在：", "VM directory missing: "),
                                  ("ISO 目录不存在：", "ISO directory missing: ")):
            if zh.startswith(prefix):
                en = en_prefix + zh[len(prefix):]
                break
        out.append({
            "code": "path", "level": "warn", "msg": zh, "msgEn": en,
            "hint": "在「设置 / 首次配置」里改成这台电脑上真实存在的目录",
            "hintEn": "Point Settings / First-run setup to directories that exist on this machine",
        })

    try:
        if not read_vmnet_conf():
            out.append({
                "code": "vmnet", "level": "error",
                "msg": "未读取到 VMware 虚拟网络配置：无法自动分配固定 IP",
                "msgEn": "VMware virtual network config not readable: cannot assign fixed IPs",
                "hint": "检查 C:\\ProgramData\\VMware\\vmnetdhcp.conf；网段由本机配置动态读取，无需修改网络",
                "hintEn": "Check C:\\ProgramData\\VMware\\vmnetdhcp.conf. Subnets are read dynamically; no network changes needed",
            })
    except Exception as e:  # noqa: BLE001
        out.append({
            "code": "vmnet", "level": "error",
            "msg": "读取 VMware 虚拟网络配置失败：%s" % e,
            "msgEn": "Failed to read VMware virtual network config: %s" % e,
            "hint": "检查 C:\\ProgramData\\VMware\\vmnetdhcp.conf 是否可读",
            "hintEn": "Check whether C:\\ProgramData\\VMware\\vmnetdhcp.conf is readable",
        })

    if not isos:
        out.append({
            "code": "iso", "level": "warn",
            "msg": "没有扫描到任何 ISO 镜像：暂时无法新建虚拟机",
            "msgEn": "No ISO images found: cannot create VMs yet",
            "hint": "在「设置 / 首次配置」里添加 ISO 目录，或把 ISO 放进已有目录后点「扫描」",
            "hintEn": "Add an ISO folder in Settings / First-run setup, or drop ISOs into a known folder and click Scan",
        })
    return out


# ---------- 虚拟机元数据（IP、凭据、备注等 vmx 里存不下的信息） ----------
def load_meta():
    if os.path.isfile(META_FILE):
        try:
            with open(META_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # noqa: BLE001
            return {}
    return {}


def save_meta(meta):
    tmp = META_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.replace(tmp, META_FILE)


_meta_lock = threading.Lock()


def update_meta(fn):
    """在锁内做 load -> 改 -> save。

    批量创建是多线程并发的，各自 load 再各自 save 会互相覆盖（表现是
    「有的机器装好了但列表里没有它的 IP」），所以写元数据一律走这里。
    fn(meta) 返回值原样带回。
    """
    with _meta_lock:
        meta = load_meta()
        ret = fn(meta)
        save_meta(meta)
        return ret


def meta_key(vmx_path):
    return os.path.normcase(os.path.abspath(vmx_path))


def prune_meta():
    """清掉 vmx 已经不存在的元数据（在 VMware 界面里手动删机、或移动目录后会留下）。"""
    dead = []

    def _prune(meta):
        dead.extend(k for k in list(meta) if not os.path.isfile(k))
        for k in dead:
            meta.pop(k, None)

    update_meta(_prune)
    return len(dead)


# ---------- ISO 扫描 ----------
_iso_cache = {"t": 0, "list": [], "missing": [], "key": None}


def scan_isos(force=False, dirs=None):
    dirs = list(settings().get("isoDirs", []) if dirs is None else dirs)
    key = tuple(dirs)
    if not force and _iso_cache["key"] == key and time.time() - _iso_cache["t"] < 20:
        return _iso_cache["list"]
    out, missing = [], []
    for d in dirs:
        if not os.path.isdir(d):
            missing.append(d)
            continue
        for root, sub, files in os.walk(d):
            if root[len(d):].count(os.sep) >= 2:
                sub[:] = []
                continue
            for fn in files:
                if fn.lower().endswith(".iso"):
                    p = os.path.join(root, fn)
                    try:
                        size = os.path.getsize(p)
                    except OSError:
                        continue
                    out.append({"path": p, "name": fn, "sizeGB": round(size / 2**30, 2),
                                "dir": os.path.normpath(d)})
    out.sort(key=lambda x: x["name"].lower())
    _iso_cache.update(t=time.time(), list=out, missing=missing, key=key)
    return out


def iso_missing_dirs():
    return list(_iso_cache.get("missing") or [])


# ---------- Workstation 清单（inventory.vmls） ----------
def inventory_path():
    appdata = os.environ.get("APPDATA") or ""
    return os.path.join(appdata, "VMware", "inventory.vmls")


def read_inventory():
    """返回 [(vmx路径, 显示名)]，跳过文件夹条目。"""
    p = inventory_path()
    if not os.path.isfile(p):
        return []
    raw = open(p, "rb").read()
    enc = "utf-8"
    m = re.search(rb'\.encoding\s*=\s*"([^"]+)"', raw[:200])
    if m:
        enc = m.group(1).decode("ascii", "ignore").strip().lower() or "utf-8"
    try:
        text = raw.decode(enc, "replace")
    except LookupError:
        text = raw.decode("utf-8", "replace")
    cfg = {}
    names = {}
    for line in text.splitlines():
        m = re.match(r'^(index\d+)\.config\s*=\s*"(.*)"\s*$', line)
        if m:
            cfg[m.group(1)] = m.group(2)
            continue
        m = re.match(r'^(index\d+)\.DisplayName\s*=\s*"(.*)"\s*$', line)
        if m:
            names[m.group(1)] = m.group(2)
    out = []
    for k, v in cfg.items():
        if v.lower().endswith(".vmx"):
            out.append((os.path.normpath(v), names.get(k, os.path.basename(v)[:-4])))
    return out


_inventory_lock = threading.Lock()


def register_in_inventory(vmx_path, display_name):
    """把虚拟机登记进 Workstation 库（幂等、写入前自动备份、线程安全）。

    inventory.vmls 是单个共享文件，批量创建/克隆并发时必须串行化读-改-写。
    """
    with _inventory_lock:
        return _register_in_inventory_unlocked(vmx_path, display_name)


def _register_in_inventory_unlocked(vmx_path, display_name):
    """把虚拟机登记进 Workstation 库（幂等，写入前自动备份）。"""
    p = inventory_path()
    if not os.path.isfile(p):
        return False
    raw = open(p, "rb").read()
    enc = "utf-8"
    m = re.search(rb'\.encoding\s*=\s*"([^"]+)"', raw[:200])
    if m:
        enc = m.group(1).decode("ascii", "ignore").strip() or "utf-8"
    try:
        text = raw.decode(enc, "replace")
    except LookupError:
        enc, text = "utf-8", raw.decode("utf-8", "replace")
    norm = os.path.normcase(vmx_path)
    for line in text.splitlines():
        m = re.match(r'^index\d+\.config\s*=\s*"(.*)"\s*$', line)
        if m and os.path.normcase(os.path.normpath(m.group(1))) == norm:
            return True
    m = re.search(r'^index\.count\s*=\s*"(\d+)"', text, re.M)
    count = int(m.group(1)) if m else 0
    add = 'index%d.config = "%s"\r\nindex%d.DisplayName = "%s"\r\n' % (
        count, vmx_path, count, display_name)
    text = text.replace('index.count = "%d"' % count, 'index.count = "%d"' % (count + 1))
    if not text.endswith("\r\n"):
        text += "\r\n"
    text += add
    try:
        shutil.copy2(p, p + ".bak-vmconsole")
        with open(p, "wb") as f:
            f.write(text.encode(enc, "replace"))
        return True
    except Exception:  # noqa: BLE001
        return False


def unregister_from_inventory(vmx_path):
    return unregister_from_inventory_many([vmx_path])


def unregister_from_inventory_many(vmx_paths):
    """批量从 VMware 全局 inventory 移除（一次读、一次写，线程安全）。

    inventory.vmls 是单个共享文件，多线程各自 load→save 会互相覆盖；
    批量删除时由调用方集中调用本函数，不要并发写。
    """
    with _inventory_lock:
        return _unregister_from_inventory_many_unlocked(vmx_paths)


def _unregister_from_inventory_many_unlocked(vmx_paths):
    paths = [os.path.normcase(os.path.normpath(p)) for p in (vmx_paths or []) if p]
    if not paths:
        return 0
    wanted = set(paths)
    p = inventory_path()
    if not os.path.isfile(p):
        return 0
    try:
        raw = open(p, "rb").read()
    except OSError:
        return 0
    enc = "utf-8"
    m = re.search(rb'\.encoding\s*=\s*"([^"]+)"', raw[:200])
    if m:
        enc = m.group(1).decode("ascii", "ignore").strip() or "utf-8"
    lines = raw.decode(enc, "replace").splitlines()
    drop = set()
    for line in lines:
        m = re.match(r'^(index\d+)\.config\s*=\s*"(.*)"\s*$', line)
        if m and os.path.normcase(os.path.normpath(m.group(2))) in wanted:
            drop.add(m.group(1))
    if not drop:
        return 0
    kept = [l for l in lines if not any(l.startswith(d + ".") for d in drop)]
    joined = "\n".join(kept)
    m = re.search(r'^index\.count\s*=\s*"(\d+)"', joined, re.M)
    if m and int(m.group(1)) > 0:
        n = max(0, int(m.group(1)) - len(drop))
        kept = [re.sub(r'^index\.count\s*=\s*"\d+"', 'index.count = "%d"' % n, l) for l in kept]
    try:
        with open(p, "wb") as f:
            f.write(("\r\n".join(kept) + "\r\n").encode(enc, "replace"))
    except OSError:
        return 0
    return len(drop)


# ---------- 虚拟网络（vmnetdhcp.conf） ----------
VMNET_DHCP_CONF = r"C:\ProgramData\VMware\vmnetdhcp.conf"
VMNET_NAT_CONF = r"C:\ProgramData\VMware\vmnetnat.conf"


def read_vmnet_conf():
    """解析 vmnetdhcp.conf，返回 {vmnet名: {...}}，并推断 NAT/仅主机。"""
    nets = {}
    if not os.path.isfile(VMNET_DHCP_CONF):
        return nets
    text = open(VMNET_DHCP_CONF, "r", encoding="utf-8", errors="replace").read()
    blocks = re.split(r"^#\s*Virtual ethernet segment\s+", text, flags=re.M)
    for b in blocks[1:]:
        mnum = re.match(r"\s*(\d+)", b)
        if not mnum:
            continue
        num = mnum.group(1)
        name = "vmnet" + num
        msub = re.search(r"subnet\s+(\d+\.\d+\.\d+\.\d+)\s+netmask\s+(\d+\.\d+\.\d+\.\d+)", b)
        if not msub:
            continue
        rng = re.search(r"range\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+\.\d+\.\d+\.\d+)", b)
        routers = re.findall(r"option\s+routers\s+(\d+\.\d+\.\d+\.\d+)", b)
        dns = re.findall(r"option\s+domain-name-servers\s+(\d+\.\d+\.\d+\.\d+)", b)
        hostblk = re.findall(r"host\s+(\S+)\s*\{([^}]*)\}", b)
        reservations = []
        host_ip = None
        for hname, body in hostblk:
            fixed = re.search(r"fixed-address\s+(\d+\.\d+\.\d+\.\d+)", body)
            mac = re.search(r"hardware\s+ethernet\s+([0-9a-fA-F:]{17})", body)
            if fixed and mac:
                if hname.upper() == ("VMNET" + num):
                    host_ip = fixed.group(1)
                else:
                    reservations.append({"name": hname, "mac": mac.group(1).lower(), "ip": fixed.group(1)})
        nets[name] = {
            "vmnet": name,
            "subnet": msub.group(1),
            "mask": msub.group(2),
            "rangeStart": rng.group(1) if rng else None,
            "rangeEnd": rng.group(2) if rng else None,
            "gateway": next((r for r in routers if r not in ("0.0.0.0",)), host_ip),
            "dns": next((d for d in dns if d not in ("0.0.0.0",)), host_ip),
            "hostIp": host_ip,
            "reservations": reservations,
            "type": "nat" if num == "8" else "hostonly",
        }
    # 用 vmnetnat.conf 校正 NAT 网关
    if os.path.isfile(VMNET_NAT_CONF):
        ntext = open(VMNET_NAT_CONF, "r", encoding="utf-8", errors="replace").read()
        m = re.search(r"\[nat\]\s*(?:[^\[]*?)ip\s*=\s*(\d+\.\d+\.\d+\.\d+)", ntext, re.S)
        if m and "vmnet8" in nets:
            nets["vmnet8"]["gateway"] = m.group(1)
            nets["vmnet8"]["dns"] = m.group(1)
    return nets


def net_summary():
    nets = read_vmnet_conf()
    out = []
    for n in nets.values():
        prefix = sum(bin(int(x)).count("1") for x in n["mask"].split(".")) if n.get("mask") else 24
        out.append({
            "vmnet": n["vmnet"],
            "type": n["type"],
            "subnet": n["subnet"],
            "mask": n["mask"],
            "prefix": prefix,
            "gateway": n["gateway"],
            "rangeStart": n["rangeStart"],
            "rangeEnd": n["rangeEnd"],
            "reserved": len(n["reservations"]),
        })
    out.sort(key=lambda x: x["vmnet"])
    return out


def ip_in_net(ip, subnet, mask):
    try:
        a = [int(x) for x in ip.split(".")]
        s = [int(x) for x in subnet.split(".")]
        m = [int(x) for x in mask.split(".")]
    except ValueError:
        return False
    return all((a[i] & m[i]) == (s[i] & m[i]) for i in range(4))
