"""虚拟机操作：解析/生成 .vmx、发现全部虚拟机、电源、快照、删除、扩盘、截屏、guest 执行。"""
import os
import re
import shutil
import socket
import threading
import time

from . import env, identity, unattend
from .env import VMRUN, VMCLI, VDISK, run, vmrun

_vm_lock = threading.Lock()

CDROM_KEY_RE = re.compile(r"^(ide|sata|scsi|nvme)\d+:\d+\.(fileName|deviceType|present|startConnected)$")


# ---------------- .vmx 解析 ----------------
def read_vmx(path):
    """解析 vmx 为有序 dict；容忍 \r\n 与注释。"""
    data = {}
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return data
    text = env.decode(raw)
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            v = v[1:-1]
        data[k.strip()] = v
    return data


def write_vmx(path, cfg):
    lines = ['.encoding = "UTF-8"']
    for k, v in cfg.items():
        if k == ".encoding":
            continue
        if v is None or v == "":
            continue
        lines.append('%s = "%s"' % (k, str(v).replace('"', "")))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)


def vmdk_capacity_bytes(vmdk_path):
    """从 vmdk 描述符读取容量（GB, 保留一位小数）。"""
    try:
        with open(vmdk_path, "rb") as f:
            head = f.read(8192)
        text = env.decode(head)
        m = re.search(r"RW\s+(\d+)\s+\S+\s*$", text, re.M)
        if not m:
            m = re.search(r"RW\s+(\d+)\s+", text)
        if m:
            return round(int(m.group(1)) * 512 / 2**30, 1)
    except OSError:
        pass
    return 0


_running_cache = {"t": 0.0, "set": set(), "raw": []}
_running_lock = threading.Lock()


def running_paths(force=False, ttl=1.5):
    """当前运行中的 vmx 集合（normcase 键）。

    `vmrun list` 一次约 0.5~0.6 秒，而状态接口、动作接口、每 6 秒轮询都要用，
    短时间内的重复调用直接复用上一次结果（动作完成后会 force 刷新）。
    """
    now = time.time()
    with _running_lock:
        if not force and now - _running_cache["t"] < ttl:
            return set(_running_cache["set"])
    rc, out = vmrun(["list"], timeout=30)
    if rc != 0:
        with _running_lock:
            return set(_running_cache["set"]) if _running_cache["t"] else set()
    paths, raw = set(), []
    for line in out.splitlines():
        line = line.strip()
        if not line.lower().endswith(".vmx"):
            continue
        raw.append(line)
        paths.add(os.path.normcase(os.path.normpath(line)))
    with _running_lock:
        _running_cache.update(t=time.time(), set=paths, raw=raw)
    return set(paths)


def _running_raw_paths():
    with _running_lock:
        if not _running_cache["t"]:
            pass
        else:
            return list(_running_cache["raw"])
    running_paths()
    with _running_lock:
        return list(_running_cache["raw"])


def vm_state(vmx_path, running):
    key = os.path.normcase(os.path.normpath(vmx_path))
    if key in running:
        return "running"
    folder = os.path.dirname(vmx_path)
    stem = os.path.splitext(os.path.basename(vmx_path))[0]
    if os.path.isfile(os.path.join(folder, stem + ".vmss")):
        return "suspended"
    return "off"


def vm_id_for(vmx_path):
    import hashlib

    return hashlib.sha1(os.path.normcase(os.path.abspath(vmx_path)).encode("utf-8")).hexdigest()[:12]


def _candidate_vmx_paths(running=None):
    roots = list(env.settings().get("vmRoots", []))
    found = []
    for r in roots:
        if not os.path.isdir(r):
            continue
        depth = r.rstrip("\\/").count(os.sep)
        for root, dirs, files in os.walk(r):
            if root.count(os.sep) - depth > 3:
                dirs[:] = []
                continue
            dirs[:] = [d for d in dirs if d.lower() not in (".git", "node_modules")]
            for fn in files:
                if fn.lower().endswith(".vmx"):
                    found.append(os.path.join(root, fn))
    for p, _name in env.read_inventory():
        found.append(p)
    if running is None:
        running = running_paths()
    for p in _running_raw_paths():
        found.append(p)
    seen, out = set(), []
    for p in found:
        k = os.path.normcase(os.path.abspath(p))
        if k in seen:
            continue
        seen.add(k)
        if os.path.isfile(p):
            out.append(os.path.abspath(p))
    return out


def _to_int(v, default):
    try:
        return int(str(v).split()[0])
    except (ValueError, IndexError, TypeError):
        return default


def describe_vm(vmx_path, running=None, meta=None):
    cfg = read_vmx(vmx_path)
    stem = os.path.splitext(os.path.basename(vmx_path))[0]
    folder = os.path.dirname(vmx_path)
    state = vm_state(vmx_path, running if running is not None else running_paths())

    disk_file = None
    cdroms = []
    for k, v in cfg.items():
        if k.endswith(".fileName") and v.lower().endswith(".vmdk") and not v.lower().endswith("-flat.vmdk"):
            if disk_file is None:
                disk_file = v
        if k.endswith(".fileName") and v.lower().endswith(".iso"):
            cdroms.append(v)
    disk_path = None
    if disk_file:
        disk_path = disk_file if os.path.isabs(disk_file) else os.path.join(folder, disk_file)
    disk_gb = vmdk_capacity_bytes(disk_path) if disk_path and os.path.isfile(disk_path) else 0

    m = (meta or {}).get(env.meta_key(vmx_path), {})
    try:
        disks = list_disks(vmx_path)
    except Exception:  # noqa: BLE001
        disks = []
    vmsd = os.path.join(folder, stem + ".vmsd")
    return {
        "id": vm_id_for(vmx_path),
        "name": cfg.get("displayName") or stem,
        "vmx": vmx_path,
        "folder": folder,
        "state": state,
        "os": cfg.get("guestOS", ""),
        "cpu": max(1, _to_int(cfg.get("numvcpus"), 1)),
        "memMB": max(128, _to_int(cfg.get("memsize"), 1024)),
        "firmware": cfg.get("firmware", "bios"),
        "diskGB": disk_gb,
        "diskPath": disk_path,
        "disks": disks,
        "hasSnap": os.path.isfile(vmsd) and os.path.getsize(vmsd) > 0,
        "mac": (cfg.get("ethernet0.address") or "").lower(),
        "netType": cfg.get("ethernet0.connectionType", ""),
        "iso": cdroms[0] if cdroms else "",
        "ip": m.get("ip", ""),
        "ipMode": m.get("ipMode", ""),
        "guestUser": m.get("guestUser", env.settings().get("guestUser")),
        "note": m.get("note", ""),
        "createdAt": m.get("createdAt", ""),
        "installSeconds": m.get("installSeconds") or 0,
        "template": m.get("template", ""),
        "mtime": os.path.getmtime(vmx_path) if os.path.isfile(vmx_path) else 0,
    }


def list_vms():
    running = running_paths()
    meta = env.load_meta()
    out, broken = [], []
    for p in _candidate_vmx_paths(running):
        try:
            out.append(describe_vm(p, running, meta))
        except Exception as e:  # noqa: BLE001
            # 单个坏 vmx 不能拖垮整个列表接口
            broken.append({"vmx": p, "error": str(e)})
    if broken:
        try:
            env.log_event("list_vms 跳过 %d 个异常 vmx: %s"
                          % (len(broken), "; ".join("%s (%s)" % (os.path.basename(b["vmx"]), b["error"])
                                                    for b in broken[:5])))
        except Exception:  # noqa: BLE001
            pass
    out.sort(key=lambda v: (v["name"].lower(), v["vmx"].lower()))
    return out


# ---------------- 电源 ----------------
def check_tools(vmx, timeout=10):
    rc, out = vmrun(["checkToolsState", vmx], timeout=timeout)
    low = out.lower()
    if "running" in low:
        return "running"
    if "installed" in low:
        return "installed"
    return "not_installed"


def power_on(vmx, gui=False, wait_seconds=0, refresh=True):
    # 开机前把 VNC 配置补写进去（此刻是关机状态，写进去不会被 VMware 覆盖）
    try:
        if vm_state(vmx, running_paths()) == "off":
            vnc_setup(vmx)
    except Exception:  # noqa: BLE001
        pass
    rc, out = vmrun(["start", vmx, "gui" if gui else "nogui"], timeout=120)
    # 批量开机时由调用方最后统一刷新一次，避免 N 台并发各跑一次 `vmrun list`
    if refresh:
        running_paths(force=True)
    if rc != 0 and "already" not in out.lower():
        return False, out.strip()
    if wait_seconds:
        time.sleep(wait_seconds)
    return True, out.strip()


def power_off(vmx, force=False, soft_timeout=25):
    def _done(ok, msg):
        running_paths(force=True)
        if ok:
            # 关机后释放实时画面端口：100+ 台机器只在实际运行时占端口
            vnc_release(vmx)
        return ok, msg

    if force:
        rc, out = vmrun(["stop", vmx, "hard"], timeout=60)
        return _done(rc == 0, out.strip())
    rc, out = vmrun(["stop", vmx, "soft"], timeout=soft_timeout)
    if rc == 0:
        _maybe_eject_after_install(vmx)
        return _done(True, out.strip())
    if rc == 124:
        rc2, out2 = vmrun(["stop", vmx, "hard"], timeout=60)
        return _done(rc2 == 0, "[soft 超时，已强制断电]\n" + out2.strip())
    if rc != 0:
        rc2, out2 = vmrun(["stop", vmx, "hard"], timeout=60)
        if rc2 == 0:
            _maybe_eject_after_install(vmx)
        return _done(rc2 == 0, out.strip() + "\n[降级强制断电]\n" + out2.strip())
    return _done(True, out.strip())


def suspend(vmx):
    rc, out = vmrun(["suspend", vmx], timeout=120)
    running_paths(force=True)
    return rc == 0, out.strip()


def eject_install_media(vmx):
    """关机状态下卸载光驱里的安装 ISO / seed ISO（已装好的机器下次关机自动执行）。"""
    cfg = read_vmx(vmx)
    changed = []
    for k in list(cfg):
        if k.endswith(".fileName") and cfg[k].lower().endswith(".iso"):
            dev = k[:-len(".fileName")]
            changed.append(os.path.basename(cfg[k]))
            cfg[k] = ""
            cfg[dev + ".startConnected"] = "FALSE"
    if changed:
        write_vmx(vmx, cfg)
        env.log_event("已卸载安装介质 %s: %s" % (os.path.basename(vmx), ", ".join(changed)))
    return True, ("已卸载安装介质：%s" % "、".join(changed)) if changed else "光驱里没有 ISO"


def _maybe_eject_after_install(vmx):
    """装完的机器关机时顺手弹出安装 ISO，避免下次开机又进安装器。"""
    try:
        m = env.load_meta().get(env.meta_key(vmx)) or {}
        if not m.get("installed"):
            return
        eject_install_media(vmx)
    except Exception:  # noqa: BLE001
        pass


def reset(vmx):
    rc, out = vmrun(["reset", vmx, "soft"], timeout=120)
    if rc != 0:
        rc, out = vmrun(["reset", vmx, "hard"], timeout=120)
    running_paths(force=True)
    return rc == 0, out.strip()


# ---------------- 快照 ----------------
def snapshot(vmx, name):
    rc, out = vmrun(["snapshot", vmx, name], timeout=1200)
    return rc == 0, out.strip()


def snapshots(vmx):
    rc, out = vmrun(["listSnapshots", vmx], timeout=60)
    if rc != 0:
        return []
    return [l.strip() for l in out.splitlines()[1:] if l.strip()]


def has_snapshots(vmx):
    return len(snapshots(vmx)) > 0


# ---------------- 磁盘 ----------------
DISK_KEY_RE = re.compile(r"^((?:sata|scsi|nvme|ide)\d+):(\d+)\.fileName$")


def list_disks(vmx):
    """返回该虚拟机的所有硬盘：[{key, file, path, sizeGB, present}]"""
    cfg = read_vmx(vmx)
    folder = os.path.dirname(vmx)
    out = []
    for k, v in cfg.items():
        m = DISK_KEY_RE.match(k)
        if not m or not v.lower().endswith(".vmdk"):
            continue
        slot = "%s:%s" % (m.group(1), m.group(2))
        path = v if os.path.isabs(v) else os.path.join(folder, v)
        out.append({
            "key": slot,
            "file": v,
            "path": path,
            "sizeGB": vmdk_capacity_bytes(path) if os.path.isfile(path) else 0,
            "present": (cfg.get(slot + ".present", "TRUE").upper() == "TRUE"),
        })
    out.sort(key=lambda d: d["key"])
    return out


def _free_disk_slot(cfg):
    """在 sata0 控制器上找空闲插槽（0-29）。"""
    used = set()
    for k in cfg:
        m = re.match(r"^(sata\d+):(\d+)\.fileName$", k)
        if m:
            used.add("%s:%s" % (m.group(1), m.group(2)))
    for i in range(30):
        slot = "sata0:%d" % i
        if slot not in used:
            return slot
    return None


def add_disk(vmx, size_gb, disk_type="thin"):
    """新增一块硬盘。规则与 VMware 一致：关机 + 无快照。"""
    if vm_state(vmx, running_paths()) != "off":
        return False, "虚拟机必须关机才能新增硬盘"
    if has_snapshots(vmx):
        return False, "该虚拟机存在快照，VMware 不允许新增硬盘。请先删除全部快照后再添加。"
    cfg = read_vmx(vmx)
    slot = _free_disk_slot(cfg)
    if not slot:
        return False, "SATA 控制器插槽已满（最多 30 块）"
    base = os.path.splitext(os.path.basename(vmx))[0]
    idx = 1
    while True:
        fn = "%s-disk%d.vmdk" % (base, idx)
        if not os.path.isfile(os.path.join(os.path.dirname(vmx), fn)):
            break
        idx += 1
    path = os.path.join(os.path.dirname(vmx), fn)
    tflag = "-t 1" if disk_type == "prealloc" else "-t 0"
    rc, out = run([VDISK, "-c", "-s", "%dGB" % int(size_gb), "-a", "sata"] + tflag.split() + [path],
                  timeout=3600)
    if rc != 0 or not os.path.isfile(path):
        return False, "创建磁盘失败（rc=%s）: %s" % (rc, (out or "").strip()[:300] or "无输出，详见 logs/exec.log")
    cfg[slot + ".present"] = "TRUE"
    cfg[slot + ".deviceType"] = "disk"
    cfg[slot + ".fileName"] = fn
    write_vmx(vmx, cfg)
    return True, "已新增 %dGB 硬盘（%s，文件 %s），开机后需在系统内分区格式化" % (int(size_gb), slot, fn)


def remove_disk(vmx, key, delete_file=False):
    """移除一块硬盘（默认只从配置中摘除，保留磁盘文件）。"""
    if vm_state(vmx, running_paths()) != "off":
        return False, "虚拟机必须关机才能移除硬盘"
    if has_snapshots(vmx):
        return False, "该虚拟机存在快照，VMware 不允许移除硬盘。请先删除全部快照。"
    cfg = read_vmx(vmx)
    fn = cfg.get(key + ".fileName")
    if not fn:
        return False, "未找到 %s" % key
    for suffix in (".fileName", ".present", ".deviceType", ".mode"):
        cfg.pop(key + suffix, None)
    write_vmx(vmx, cfg)
    msg = "已移除 %s" % key
    if delete_file:
        fp = fn if os.path.isabs(fn) else os.path.join(os.path.dirname(vmx), fn)
        try:
            if os.path.isfile(fp):
                os.remove(fp)
                msg += "，磁盘文件已删除"
        except OSError as e:
            msg += "，磁盘文件删除失败: %s" % e
    else:
        msg += "（磁盘文件保留）"
    return True, msg


def expand_disk(vmx, new_gb, key=None):
    if vm_state(vmx, running_paths()) != "off":
        return False, "扩容前必须先关机"
    if has_snapshots(vmx):
        return False, "该虚拟机存在快照，VMware 不允许扩容磁盘。请先删除全部快照后再扩容。"
    disks = list_disks(vmx)
    if not disks:
        return False, "未找到虚拟磁盘文件"
    disk = next((d for d in disks if d["key"] == key), disks[0])
    if not os.path.isfile(disk["path"]):
        return False, "未找到虚拟磁盘文件: %s" % disk["path"]
    if new_gb <= disk["sizeGB"]:
        return False, "新容量必须大于当前容量 %.0fGB" % disk["sizeGB"]
    rc, out = run([VDISK, "-x", "%dGB" % int(new_gb), disk["path"]], timeout=3600)
    if rc != 0:
        return False, out.strip()[:400]
    return True, "磁盘已从 %.0fGB 扩容到 %dGB（还需在系统内扩展分区/文件系统）" % (disk["sizeGB"], int(new_gb))


def revert(vmx, name):
    rc, out = vmrun(["revertToSnapshot", vmx, name], timeout=300)
    return rc == 0, out.strip()


def delete_snapshot(vmx, name):
    rc, out = vmrun(["deleteSnapshot", vmx, name], timeout=600)
    return rc == 0, out.strip()


# ---------------- 克隆 ----------------
def clone_vm(src_vmx, dest_vmx, linked=True, snapshot_name=None):
    """克隆虚拟机。linked=True 为链接克隆（省空间、依赖源快照）。"""
    os.makedirs(os.path.dirname(dest_vmx), exist_ok=True)
    args = ["clone", src_vmx, dest_vmx]
    if linked:
        args.append("linked")
        if snapshot_name:
            args += ["-snapshot=" + snapshot_name]
    else:
        args.append("full")
    rc, out = run([VMRUN, "-T", "ws"] + args, timeout=1800)
    if rc != 0:
        return False, out.strip()[:400]
    # 克隆会把源机的 MAC / UUID / VNC 端口一起抄过来：同 MAC 会在同网段抢 IP，
    # 同端口会让两台机器抢画面，同 UUID 在 vCenter/授权里会冲突，所以克隆完成后立刻换掉。
    try:
        from . import provision as _prov
        src_cfg = read_vmx(src_vmx)
        cfg = read_vmx(dest_vmx)
        cfg["ethernet0.addressType"] = "static"
        cfg["ethernet0.address"] = _prov.next_mac()
        import uuid as _uuid
        if not cfg.get("uuid.bios") or cfg.get("uuid.bios") == src_cfg.get("uuid.bios"):
            cfg["uuid.bios"] = str(_uuid.uuid4())
        write_vmx(dest_vmx, cfg)
    except Exception:  # noqa: BLE001
        pass
    try:
        # 克隆会把源机的实时画面端口一起抄过来，这里直接清掉；
        # 开机时 vnc_setup 会按需分配一个新端口，避免两台机器抢画面。
        vnc_release(dest_vmx)
    except Exception:  # noqa: BLE001
        pass
    return True, "克隆完成: %s" % dest_vmx


def attach_cdrom(vmx, iso_path, prefer_key=None):
    """给虚拟机挂一张光盘 ISO（自动选空闲 sata 口）。返回使用的 key。"""
    cfg = read_vmx(vmx)
    candidates = [prefer_key] if prefer_key else []
    candidates += ["sata0:2", "sata0:3", "sata0:1", "sata0:4", "sata0:5"]
    key = None
    for k in candidates:
        if not k:
            continue
        if not cfg.get(k + ".present") or cfg.get(k + ".deviceType", "") in ("cdrom-image", "cdrom-raw", ""):
            cur = cfg.get(k + ".fileName", "")
            if not cur or cur.lower().endswith(".iso"):
                key = k
                break
    if not key:
        return None
    cfg[key + ".present"] = "TRUE"
    cfg[key + ".deviceType"] = "cdrom-image"
    cfg[key + ".startConnected"] = "TRUE"
    cfg[key + ".fileName"] = iso_path
    write_vmx(vmx, cfg)
    return key


# ---------------- 重命名 / 打开目录 ----------------
def rename_vm(vmx, new_name):
    cfg = read_vmx(vmx)
    old = cfg.get("displayName") or os.path.splitext(os.path.basename(vmx))[0]
    if vm_state(vmx, running_paths()) != "off":
        return False, "重命名（显示名）请先关机"
    cfg["displayName"] = new_name
    write_vmx(vmx, cfg)
    env.unregister_from_inventory(vmx)
    env.register_in_inventory(vmx, new_name)
    return True, "已重命名：%s → %s（文件名不变）" % (old, new_name)


def open_folder(vmx):
    try:
        os.startfile(os.path.dirname(vmx))  # noqa: S606
        return True, "已打开目录"
    except Exception as e:  # noqa: BLE001
        return False, str(e)


# ---------------- 磁盘维护 ----------------
def maintain_disk(vmx, key=None, mode="defrag"):
    """mode: defrag 整理 | shrink 压缩。均要求关机、无快照。"""
    if vm_state(vmx, running_paths()) != "off":
        return False, "需要先关机"
    if has_snapshots(vmx):
        return False, "存在快照，VMware 不允许整理/压缩磁盘，请先删除全部快照"
    disks = list_disks(vmx)
    disk = next((d for d in disks if d["key"] == key), disks[0] if disks else None)
    if not disk or not os.path.isfile(disk["path"]):
        return False, "未找到磁盘文件"
    flag = "-d" if mode == "defrag" else "-k"
    rc, out = run([VDISK, flag, disk["path"]], timeout=7200)
    if rc != 0:
        return False, out.strip()[:400]
    return True, ("磁盘整理完成" if mode == "defrag" else "磁盘压缩完成（需 guest 内已释放未用空间）")


# ---------------- 配置修改 ----------------
def update_vmx(vmx, patch):
    """patch: cpu/memMB/iso/netType/mac/firmware/diskGB。返回 (ok, msg)。"""
    if vm_state(vmx, running_paths()) != "off":
        return False, "虚拟机必须处于关机状态才能修改硬件配置"
    cfg = read_vmx(vmx)
    if "cpu" in patch and patch["cpu"]:
        cfg["numvcpus"] = str(int(patch["cpu"]))
        cfg["cpuid.coresPerSocket"] = str(int(patch["cpu"]))
    if "memMB" in patch and patch["memMB"]:
        cfg["memsize"] = str(int(patch["memMB"]))
    if patch.get("firmware") in ("bios", "efi"):
        cfg["firmware"] = patch["firmware"]
    if patch.get("iso") is not None:
        iso = (patch["iso"] or "").strip()
        if iso and not os.path.isfile(iso):
            return False, "ISO 文件不存在：%s" % iso
        if iso:
            cfg["sata0:1.present"] = "TRUE"
            cfg["sata0:1.deviceType"] = "cdrom-image"
            cfg["sata0:1.startConnected"] = "TRUE"
            cfg["sata0:1.fileName"] = iso
        else:
            cfg["sata0:1.present"] = "FALSE"
            cfg["sata0:1.startConnected"] = "FALSE"
            cfg.pop("sata0:1.fileName", None)
    if patch.get("netType") in ("nat", "bridged", "hostonly", "custom"):
        cfg["ethernet0.connectionType"] = patch["netType"]
    if patch.get("mac"):
        cfg["ethernet0.addressType"] = "static"
        cfg["ethernet0.address"] = patch["mac"]
    if patch.get("displayName"):
        cfg["displayName"] = str(patch["displayName"])
    write_vmx(vmx, cfg)
    return True, "配置已保存"


# ---------------- 删除 ----------------
def delete_vm(vmx, to_recycle=True, running=None, purge_meta=True, unregister=True):
    """删除单台虚拟机。

    running / purge_meta / unregister 供批量删除使用：
    - running：传入一次 running_paths(force=True) 的快照，避免每台各跑一次 vmrun list；
    - purge_meta=False / unregister=False：由批量层在并发结束后集中写 vms.json 和
      inventory.vmls（这两个是共享文件，并发各写各的会互相覆盖）。
    """
    from .winutil import move_to_recycle

    folder = os.path.dirname(vmx)
    if vm_state(vmx, running if running is not None else running_paths()) != "off":
        power_off(vmx, force=True)
        time.sleep(2)
    if unregister:
        env.unregister_from_inventory(vmx)
    if purge_meta:
        # 清掉元数据，否则这条旧记录会让该 IP 永远显示"已占用"、同 IP 无法再建
        def _purge_meta(meta):
            meta.pop(env.meta_key(vmx), None)

        env.update_meta(_purge_meta)
    # 若目录内还有别的 vmx，只删单个文件组
    siblings = [f for f in os.listdir(folder) if f.lower().endswith(".vmx")]
    if len(siblings) > 1:
        for fn in os.listdir(folder):
            if fn.lower().startswith(os.path.splitext(os.path.basename(vmx))[0].lower()):
                try:
                    os.remove(os.path.join(folder, fn))
                except OSError:
                    pass
        return True, "已删除该虚拟机文件（同目录其他虚拟机保留）"
    ok = move_to_recycle(folder)
    return True, ("已移入回收站: %s" % folder) if ok else ("目录未找到或无法删除: %s" % folder)


# ---------------- 截屏 / 控制台 ----------------
_shot_locks = {}
_shot_locks_guard = threading.Lock()


def _shot_lock(key):
    with _shot_locks_guard:
        lk = _shot_locks.get(key)
        if lk is None:
            lk = threading.Lock()
            _shot_locks[key] = lk
        return lk


def screenshot(vmx, out_png=None):
    """截一帧控制台画面。

    两个细节决定"看起来是不是实时"：
    1. 同一台虚拟机同时只能有一个 captureScreenshot 在跑（抽屉和全屏会同时要画面，
       并发写同一个文件会互相踩，表现出来的就是偶尔一帧空白/超时）；
    2. 先写临时文件再原子替换，并且失败时保留上一帧 —— 偶尔超时就继续显示旧画面，
       不会突然变成"暂无画面"。
    """
    shot_dir = env.SHOT_DIR
    os.makedirs(shot_dir, exist_ok=True)
    out_png = out_png or os.path.join(shot_dir, vm_id_for(vmx) + ".png")
    if not VMCLI:
        return None, "当前版本缺少 vmcli.exe（需 Workstation 17+）"

    with _shot_lock(os.path.normcase(vmx)):
        tmp = out_png + ".tmp.png"
        for f in (tmp,):
            if os.path.isfile(f):
                try:
                    os.remove(f)
                except OSError:
                    pass
        rc, out = run([VMCLI, vmx, "MKS", "captureScreenshot", tmp], timeout=40)
        if rc == 0 and os.path.isfile(tmp) and os.path.getsize(tmp) > 0:
            try:
                os.replace(tmp, out_png)
                return out_png, ""
            except OSError:
                if os.path.isfile(tmp):
                    return tmp, ""
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except OSError:
            pass
        # 失败时如果还有上一帧，就继续用上一帧（画面不会闪成空白）
        if os.path.isfile(out_png) and os.path.getsize(out_png) > 0:
            return out_png, ""
        return None, out.strip() or "截屏失败"


def _paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def png_rgb(path):
    """纯标准库解码 PNG（8bit、非隔行、灰度/RGB/RGBA），返回 (w, h, rgb_bytes)；
    解不了就返回 None（调用方降级为"看不到画面"）。"""
    import struct
    import zlib

    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    idat = []
    w = h = bd = ct = 0
    while pos + 8 <= len(data):
        ln, = struct.unpack(">I", data[pos:pos + 4])
        typ = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bd, ct, _comp, _filt, inter = struct.unpack(">IIBBBBB", chunk)
            if bd != 8 or inter != 0 or ct not in (0, 2, 4, 6):
                return None
        elif typ == b"IDAT":
            idat.append(chunk)
        elif typ == b"IEND":
            break
    if not w or not h or not idat:
        return None
    try:
        raw = zlib.decompress(b"".join(idat))
    except Exception:  # noqa: BLE001
        return None
    bpp = {0: 1, 4: 2, 2: 3, 6: 4}[ct]
    stride = w * bpp
    if len(raw) < h * (stride + 1):
        return None
    out = bytearray(h * stride)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                c = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(a, prev[i], c)) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line
    if ct == 2:
        return w, h, bytes(out)
    rgb = bytearray(w * h * 3)
    if ct == 6:
        rgb[0::3] = out[0::4]
        rgb[1::3] = out[1::4]
        rgb[2::3] = out[2::4]
    elif ct == 0:
        rgb[0::3] = out
        rgb[1::3] = out
        rgb[2::3] = out
    else:  # 4 = 灰度+alpha
        g = out[0::2]
        rgb[0::3] = g
        rgb[1::3] = g
        rgb[2::3] = g
    return w, h, bytes(rgb)


def screen_pixels(vmx, points, prefix="probe"):
    """新截一帧并取若干相对坐标点的 RGB（points: [(fx, fy), ...] 取值 0~1）。
    返回 (w, h, [(r,g,b), ...])；截屏/解码失败返回 None。"""
    shot = os.path.join(env.SHOT_DIR, "%s-%s.png" % (prefix, vm_id_for(vmx)))
    os.makedirs(env.SHOT_DIR, exist_ok=True)
    try:
        if os.path.isfile(shot):
            os.remove(shot)
    except OSError:
        pass
    if not VMCLI:
        return None
    rc, _out = run([VMCLI, vmx, "MKS", "captureScreenshot", shot], timeout=40)
    if rc != 0 or not os.path.isfile(shot):
        return None
    dec = png_rgb(shot)
    if not dec:
        return None
    w, h, rgb = dec
    vals = []
    for fx, fy in points:
        x = min(w - 1, max(0, int(fx * w)))
        y = min(h - 1, max(0, int(fy * h)))
        i = (y * w + x) * 3
        vals.append((rgb[i], rgb[i + 1], rgb[i + 2]))
    return w, h, vals


def type_text(vmx, text):
    """向虚拟机键盘注入文本（\\n 为回车）。"""
    if not VMCLI:
        return False, "缺少 vmcli.exe"
    rc, out = run([VMCLI, vmx, "MKS", "sendKeySequence", text], timeout=40)
    return rc == 0, out.strip()


def skip_boot_menu(vmx, plan, timeout=30):
    """开机后跳过安装盘的 GRUB 菜单等待与光盘自检（Anaconda 系 ISO 通用）。

    这些 ISO 的 GRUB 默认停 60 秒（timeout=60），默认项往往还是
    "Test this media & install ..."（先整盘校验 10.8GB ISO，多花十几秒）。
    VMware UEFI 阶段 VNC 分辨率通常 640x480，GRUB 接管并设好图形模式后变成
    1024x768；借此判断菜单已出现，再用 VNC 键盘按 ↑（按需）选中 Install 项回车。
    即使这里失败也不影响安装，只是多等默认的 60 秒。
    """
    from . import rfb

    info = vnc_info(vmx)
    if not info.get("enabled") or not info.get("port"):
        return False, "未开启实时画面"
    pw = info.get("password") or env.settings().get("vncPassword") or "vmconsole"
    port = int(info["port"])
    t0 = time.time()
    cli = None
    first_w = None
    while time.time() - t0 < timeout:
        try:
            c = rfb.VncClient(port, pw, host="127.0.0.1", timeout=3.0)
        except Exception:  # noqa: BLE001
            time.sleep(0.15)
            continue
        if first_w is None:
            first_w = c.width
        # 分辨率变成 GRUB 的图形模式，或已经等够 8 秒（菜单肯定已出现）就发键
        if (first_w and c.width != first_w and c.width >= 640) or time.time() - t0 >= 8.0:
            cli = c
            break
        try:
            c.close()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.15)
    if cli is None:
        return False, "%d 秒内未连上 VNC 画面" % timeout
    try:
        time.sleep(0.15)
        for _ in range(max(0, int(plan.get("up") or 0))):
            cli.tap(0xFF52)      # ↑
            time.sleep(0.15)
        cli.tap(0xFF0D)          # Enter
        time.sleep(0.1)
    except Exception as e:  # noqa: BLE001
        return False, "按键发送失败: %s" % e
    finally:
        try:
            cli.close()
        except Exception:  # noqa: BLE001
            pass
    return True, plan.get("label") or "Install"


def open_console(vmx):
    if not env.VMWARE_UI:
        return False, "未找到 vmware.exe"
    try:
        import subprocess

        subprocess.Popen([env.VMWARE_UI, "-X", vmx], close_fds=True)
        return True, "已打开 Workstation 窗口"
    except Exception as e:  # noqa: BLE001
        return False, str(e)


# ---------------- guest 内操作（需要 Tools + 凭据） ----------------
def tcp_open(ip, port=22, timeout=1.2):
    """探测某 IP 的端口是否可连（不依赖 VMware Tools，纯 TCP 握手）。"""
    import socket

    if not ip:
        return False
    s = None
    try:
        s = socket.create_connection((ip, int(port)), timeout=timeout)
        return True
    except OSError:
        return False
    finally:
        if s:
            try:
                s.close()
            except OSError:
                pass


def ssh_banner(ip, port=22, timeout=3.0):
    """读 SSH 版本串（形如 SSH-2.0-OpenSSH_8.7），顺带证明 sshd 已起来。"""
    import socket

    if not ip:
        return ""
    s = None
    try:
        s = socket.create_connection((ip, int(port)), timeout=timeout)
        s.settimeout(timeout)
        data = s.recv(128)
        return data.decode("ascii", "replace").strip()
    except OSError:
        return ""
    finally:
        if s:
            try:
                s.close()
            except OSError:
                pass


def guest_ip(vmx, wait=True, static_ip=""):
    """取 guest IP：Tools 优先，其次 DHCP 租约，最后按规划 IP 探端口。

    没有 VMware Tools 的机器依然能拿到 IP —— 静态 IP 规划时直接探 22 端口即可。
    """
    args = ["getGuestIPAddress", vmx] + (["-wait"] if wait else [])
    rc, out = vmrun(args, timeout=90 if wait else 25)
    if rc == 0:
        for line in out.splitlines():
            line = line.strip()
            if re.match(r"^\d+\.\d+\.\d+\.\d+$", line):
                return line
    # 1) DHCP 租约表（按 MAC 匹配）
    try:
        from . import netconf

        mac = read_vmx(vmx).get("ethernet0.address", "")
        if mac:
            ip = netconf.ip_by_mac(mac)
            if ip:
                return ip
    except Exception:  # noqa: BLE001
        pass
    # 2) 规划好的静态 IP，端口通就算拿到了
    if static_ip and tcp_open(static_ip, 22):
        return static_ip
    return ""


def guest_ready(vmx, static_ip=""):
    """判断无人值守安装是否已经完成（不依赖 Tools）。

    返回 (ready, ip, how)：how 说明是靠什么判断的，方便日志里看清。
    """
    state = (read_vmx(vmx).get("guestOS") or "").lower()
    is_win = "win" in state
    port = 3389 if is_win else 22

    # A. Tools 在跑 → 直接用 Tools 的 IP
    if check_tools(vmx) == "running":
        ip = guest_ip(vmx, wait=False, static_ip=static_ip)
        if ip:
            return True, ip, "tools"

    # B. 静态 IP：端口一通就是装好了
    probe = static_ip or guest_ip(vmx, wait=False)
    if probe and tcp_open(probe, port):
        return True, probe, "ssh" if not is_win else "rdp"

    # C. DHCP：租约里出现且端口通
    ip = guest_ip(vmx, wait=False)
    if ip and tcp_open(ip, port):
        return True, ip, "lease"
    return False, ip or "", ""


def guest_exec(vmx, cmd, user=None, password=None, timeout=120, capture=True):
    """在 guest 内执行命令并取回输出（需要 VMware Tools + guest 凭据）。

    两个坑都在这里绕开了：
    1. vmrun 的 runProgramInGuest 不回传 stdout —— 让 guest 把输出写进临时文件再拷回来。
    2. vmrun 会自己对参数做一遍切分/引号处理，命令里一旦出现嵌套引号（还很常见），
       guest 侧 /bin/sh 就会报语法错误（退出码 2）—— 所以命令一律写成脚本文件传进去，
       只让 vmrun 传一个不含空格和引号的路径。
    """
    import uuid as _uuid

    user = user or env.settings().get("guestUser")
    password = password or env.settings().get("guestPassword")
    if not _guest_tools_ok(vmx):
        return False, ("系统内执行通道没起来，这个操作暂时做不了。"
                       "需要的话在虚拟机里装一次 open-vm-tools 再点一次按钮：\n"
                       "  dnf/yum install -y open-vm-tools && systemctl enable --now vmtoolsd\n"
                       "  apt install -y open-vm-tools && systemctl enable --now open-vm-tools")
    guest_os = (read_vmx(vmx).get("guestOS") or "").lower()
    is_win = "win" in guest_os
    tag = _uuid.uuid4().hex[:8]
    local_out = os.path.join(env.DATA_DIR, "shots", "guest_%s.txt" % tag)
    auth = ["-gu", user, "-gp", password]

    if is_win:
        remote = "C:/Windows/Temp/vmconsole_%s.log" % tag
        inner = '( %s ) > "%s" 2>&1' % (cmd, remote)
        rc, out = vmrun(auth + ["runProgramInGuest", vmx,
                               "C:/Windows/System32/cmd.exe", "/c", inner], timeout=timeout)
        if not capture:
            return rc == 0, (out or "").strip()
        text = (out or "").strip()
        rc2, _ = vmrun(auth + ["copyFileFromGuestToHost", vmx, remote, local_out], timeout=60)
        if rc2 == 0 and os.path.isfile(local_out):
            try:
                text = open(local_out, "r", encoding="utf-8", errors="replace").read().strip()
            finally:
                _unlink(local_out)
            vmrun(auth + ["deleteFileInGuest", vmx, remote], timeout=30)
        return rc == 0, text

    # Linux / 其他类 Unix：走合并回调通道（1 次 vmrun），顺便彻底绕开引号问题
    if capture:
        return _run_steps(vmx, [("执行", cmd)], user, password, timeout=timeout, raw=True)

    # capture=False（只管发命令、不要输出）走老路径
    remote_sh = "/tmp/.vmconsole_%s.sh" % tag
    remote_log = "/tmp/.vmconsole_%s.out" % tag
    script = (
        "#!/bin/sh\n"
        "(\n%s\n) > %s 2>&1\n"
        "echo \"RC=$?\" >> %s\n"
        "rm -f \"$0\" 2>/dev/null\n" % (cmd, remote_log, remote_log)
    )
    try:
        os.makedirs(env.SHOT_DIR, exist_ok=True)
    except OSError:
        pass
    local_sh = os.path.join(env.DATA_DIR, "shots", "guest_%s.sh" % tag)
    with open(local_sh, "w", encoding="utf-8", newline="\n") as f:
        f.write(script)
    rc_up, out_up = vmrun(auth + ["copyFileFromHostToGuest", vmx, local_sh, remote_sh], timeout=60)
    if rc_up != 0:
        _unlink(local_sh)
        return False, "无法把脚本写入 guest（检查 VMware Tools）：" + (out_up or "").strip()

    rc, out = vmrun(auth + ["runProgramInGuest", vmx, "/bin/sh", remote_sh], timeout=timeout)
    if not capture:
        _unlink(local_sh)
        return rc == 0, (out or "").strip()

    text = ""
    rc2, _ = vmrun(auth + ["copyFileFromGuestToHost", vmx, remote_log, local_out], timeout=60)
    if rc2 == 0 and os.path.isfile(local_out):
        try:
            text = open(local_out, "r", encoding="utf-8", errors="replace").read().strip()
        finally:
            _unlink(local_out)
        vmrun(auth + ["deleteFileInGuest", vmx, remote_log], timeout=30)
    _unlink(local_sh)

    m = re.search(r"RC=(\d+)\s*$", text)
    code = int(m.group(1)) if m else (0 if rc == 0 else rc)
    text = re.sub(r"\s*RC=\d+\s*$", "", text)
    return code == 0, text


def _unlink(path):
    try:
        os.remove(path)
    except OSError:
        pass


# ---------------- 提权 / sudo ----------------
def _sh_quote(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


_tools_cache = {}          # vmx -> (checked_at, ok)，60 秒内复用
_tools_probe_locks = {}    # vmx -> Lock，并发时同一台只探一次
_tools_locks_guard = threading.Lock()


def _guest_tools_ok(vmx):
    key = os.path.normcase(vmx)
    hit = _tools_cache.get(key)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    with _tools_locks_guard:
        lk = _tools_probe_locks.setdefault(key, threading.Lock())
    with lk:
        hit = _tools_cache.get(key)
        if hit and time.time() - hit[0] < 60:
            return hit[1]
        ok = check_tools(vmx, timeout=8) != "not_installed"
        _tools_cache[key] = (time.time(), ok)
        return ok


def _run_steps(vmx, steps, user, password, timeout=120, raw=False):
    """把一台机器的全部步骤合并成一次 guest 执行，输出直接回调宿主机。

    旧实现每台要 5~6 次 vmrun 往返（查 Tools、传脚本、执行、取输出、删文件两处），
    单台 6~8 秒。现在：1 次 vmrun 执行内联脚本 + guest 把输出 POST 回 :58889，
    宿主机内存里等回报即可；取不到回报时才回退到旧的文件取回方式。
    """
    import base64
    import uuid

    user = user or env.settings().get("guestUser")
    password = password or env.settings().get("guestPassword")
    if "win" in (read_vmx(vmx).get("guestOS") or "").lower():
        # Windows 仍走单步通道（步骤命令是 sh，本来也不适用）
        log = []
        for label, cmd in steps:
            ok, out = guest_exec(vmx, cmd, user, password, timeout=timeout)
            if not ok:
                log.append("%s：失败 %s" % (label, (out or "").strip()))
                return False, "\n".join(log)
            log.append("%s：OK" % label)
        return True, "\n".join(log)

    # 必须先查 Tools：Tools 没跑起来时 vmrun guest 操作会一直挂到超时（实测麒麟未装 Tools 挂 120 秒）
    if not _guest_tools_ok(vmx):
        return False, ("系统内执行通道没起来，这个操作暂时做不了。"
                       "需要的话在虚拟机里装一次 open-vm-tools 再点一次按钮：\n"
                       "  dnf/yum install -y open-vm-tools && systemctl enable --now vmtoolsd\n"
                       "  apt install -y open-vm-tools && systemctl enable --now open-vm-tools")
    tag = uuid.uuid4().hex[:8]
    token = "exec-" + tag
    remote_out = "/tmp/.vmconsole_%s.out" % tag
    auth = ["-gu", user, "-gp", password]

    calls = []
    for label, cmd in steps:
        b64 = base64.b64encode(str(cmd).encode("utf-8")).decode("ascii")
        calls.append("  run_step %s %s" % (_sh_quote(label), _sh_quote(b64)))

    script = r"""#!/bin/sh
OUT=@OUT@
TOKEN=@TOKEN@
URL=@URL@
run_step() {
  printf '%s\n' "===step $1"
  printf '%s' "$2" | base64 -d | sh 2>&1
  _rc=$?
  if [ $_rc -ne 0 ]; then printf '__FAIL__ %s rc=%s\n' "$1" "$_rc"; return $_rc; fi
  printf '__OK__ %s\n' "$1"
  return 0
}
post() {
  # 用 URL-safe base64：普通 base64 里的 + 会被表单解析成空格，回调输出会损坏
  _b64=$(base64 "$1" 2>/dev/null | tr '+/' '-_' | tr -d '\n')
  _data="token=$TOKEN&out=$_b64"
  if command -v curl >/dev/null 2>&1; then
    curl -s -m 5 -X POST "$URL" -d "$_data" >/dev/null 2>&1 && return 0
  fi
  if command -v wget >/dev/null 2>&1; then
    wget -q -O /dev/null --post-data="$_data" "$URL" >/dev/null 2>&1 && return 0
  fi
  if command -v python3 >/dev/null 2>&1; then
    python3 -c 'import sys,urllib.request;urllib.request.urlopen(sys.argv[1],data=sys.argv[2].encode()).read()' "$URL" "$_data" >/dev/null 2>&1 && return 0
  fi
  return 1
}
{
@CALLS@
} > "$OUT" 2>&1
post "$OUT" && rm -f "$OUT"
rm -f "$0" 2>/dev/null
exit 0
"""
    script = (script.replace("@OUT@", _sh_quote(remote_out))
                    .replace("@TOKEN@", _sh_quote(token))
                    .replace("@URL@", _sh_quote(identity.exec_report_url_for()))
                    .replace("@CALLS@", " &&\n".join(calls) if calls else "  true"))

    identity.register_exec(token)
    b64 = base64.b64encode(script.encode("utf-8")).decode("ascii")
    # 关键：只发一次 vmrun，脚本内联在 runProgramInGuest 的参数里，不再上传文件。
    # 脚本文本用单个无空格 token（管道符两侧不留空格），避开 vmrun 的二次参数切分
    rc, out = vmrun(auth + ["runScriptInGuest", vmx, "/bin/sh",
                            "echo " + b64 + "|base64 -d|sh"], timeout=timeout)
    rep = identity.wait_exec_report(token, timeout=4)
    text = ""
    if rep:
        report_out = rep.get("out") or ""
        if report_out:
            try:
                text = base64.urlsafe_b64decode(report_out).decode("utf-8", "replace").strip()
            except Exception:  # noqa: BLE001
                text = report_out
    else:
        # 回退：guest 没有 curl/wget/python3 时，仍可按老办法把输出文件取回来
        local_out = os.path.join(env.SHOT_DIR, "guest_%s.txt" % tag)
        try:
            os.makedirs(env.SHOT_DIR, exist_ok=True)
            rc2, _ = vmrun(auth + ["copyFileFromGuestToHost", vmx, remote_out, local_out], timeout=30)
            if rc2 == 0 and os.path.isfile(local_out):
                with open(local_out, "r", encoding="utf-8", errors="replace") as f:
                    text = f.read().strip()
                vmrun(auth + ["deleteFileInGuest", vmx, remote_out], timeout=20)
        except OSError:
            pass
        finally:
            _unlink(local_out)

    if rc != 0 and not text:
        return False, ("系统内执行通道没起来或脚本执行失败：%s\n"
                       "需要的话在虚拟机里装一次 open-vm-tools：\n"
                       "  dnf/yum install -y open-vm-tools && systemctl enable --now vmtoolsd\n"
                       "  apt install -y open-vm-tools && systemctl enable --now open-vm-tools"
                       % (out or "").strip()[:300])
    if "__OK__" not in text and "__FAIL__" not in text:
        return False, (text or out or "").strip()[:500] or "guest 执行失败（无输出）"

    if raw:
        # 单条命令（界面"执行命令"）要原始输出，不带步骤标记
        ok = "__FAIL__" not in text
        cleaned = "\n".join(l for l in text.splitlines()
                            if not l.startswith(("__OK__ ", "__FAIL__ ", "===step ")))
        return ok, cleaned.strip()

    ok_lines = []
    for lb, _c in steps:
        if ("__OK__ " + lb) in text:
            ok_lines.append("%s：OK" % lb)
            continue
        m = re.search(r"__FAIL__ " + re.escape(lb) + r" rc=(\d+)", text)
        start = text.find("===step " + lb)
        end = text.find("__FAIL__ " + lb)
        detail = ""
        if start >= 0:
            detail = text[start + len("===step " + lb):end if end > start else len(text)].strip()
        rc_txt = ("rc=" + m.group(1)) if m else "无步骤标记"
        return False, "\n".join(ok_lines + ["%s：失败 %s" % (lb, detail[:500] or rc_txt)])
    return True, "\n".join(ok_lines)


def grant_root_login(vmx, root_password, user=None, password=None):
    """开启 root 密码登录：设置 root 密码 + PermitRootLogin yes + 重启 sshd（需免密 sudo）。"""
    cfg = "/etc/ssh/sshd_config"
    # 直接写密文哈希：绕开 pam_cracklib 的字典检查（麒麟等系统会拒绝 qwer123R! 这种口令）
    root_hash = unattend.sha512_crypt(root_password)
    steps = [
        ("设置 root 密码",
         "sudo -n usermod -p " + _sh_quote(root_hash) + " root"),
        ("解锁 root 账户",
         "sudo -n usermod -U root 2>/dev/null || sudo -n passwd -u root 2>/dev/null || true"),
        ("写入 PermitRootLogin",
         "sudo -n sh -c " + _sh_quote(
             'if grep -qE "^[#[:space:]]*PermitRootLogin" ' + cfg + '; then '
             'sed -i -E "s/^[#[:space:]]*PermitRootLogin.*/PermitRootLogin yes/" ' + cfg + '; '
             'else echo "PermitRootLogin yes" >> ' + cfg + '; fi')),
        ("重启 sshd",
         "sudo -n sh -c " + _sh_quote(
             'systemctl reload sshd 2>/dev/null || systemctl reload ssh 2>/dev/null '
             '|| systemctl restart sshd 2>/dev/null || systemctl restart ssh 2>/dev/null '
             '|| service sshd restart 2>/dev/null || service ssh restart 2>/dev/null || true')),
        ("确认结果",
         "sudo -n grep -E '^PermitRootLogin' " + cfg),
    ]
    ok, log = _run_steps(vmx, steps, user, password)
    if ok:
        return True, "已开启 root 登录，密码：" + root_password
    return False, log


def add_user(vmx, username, user_password, user=None, password=None):
    """在 guest 里建一个普通用户（不进 wheel/sudo 组、没有免密 sudo）。

    密码直接写 SHA-512 密文，绕开 pam_cracklib 的弱口令字典检查；
    借 labadmin 的免密 sudo 提权，所以虚拟机必须是开机状态。
    """
    u = str(username or "").strip()
    if not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", u):
        return False, "用户名只能用 a-z0-9_- 且不能以数字开头"
    pw_hash = unattend.sha512_crypt(user_password or "qwe123")
    target = "/etc/sudoers.d/90-" + u
    steps = [
        ("创建用户",
         "id -u " + _sh_quote(u) + " >/dev/null 2>&1 || "
         "sudo -n useradd -m -s /bin/bash " + _sh_quote(u) + " || "
         "sudo -n useradd -m " + _sh_quote(u)),
        ("设置密码",
         "sudo -n usermod -p " + _sh_quote(pw_hash) + " " + _sh_quote(u)),
        ("清理特权（保持为普通用户）",
         "sudo -n sh -c " + _sh_quote(
             "rm -f " + target + "; "
             "gpasswd -d " + u + " wheel 2>/dev/null; "
             "gpasswd -d " + u + " sudo 2>/dev/null; exit 0")),
        ("确认结果",
         "id -u " + _sh_quote(u) + " && getent passwd " + _sh_quote(u)),
    ]
    ok, log = _run_steps(vmx, steps, user, password)
    if ok:
        return True, "已创建普通用户 %s（无 sudo）" % u
    return False, log


def grant_user_sudo(vmx, username, user=None, password=None):
    """给指定普通用户授予免密 sudo（写独立 sudoers 片段，不依赖用户组）。"""
    u = str(username or "").strip()
    if not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", u):
        return False, "用户名不合法"
    target = "/etc/sudoers.d/90-" + u
    entry = "%s ALL=(ALL) NOPASSWD:ALL" % u
    steps = [
        ("确认用户存在",
         "id -u " + _sh_quote(u)),
        ("写入免密 sudo",
         "sudo -n sh -c " + _sh_quote("echo " + _sh_quote(entry) + " > " + target +
                                     " && chmod 440 " + target)),
        ("校验 sudoers",
         "sudo -n visudo -c -f " + target + " >/dev/null && echo OK"),
        ("确认结果",
         "sudo -n sudo -l -U " + _sh_quote(u) + " | grep -i nopasswd"),
    ]
    ok, log = _run_steps(vmx, steps, user, password)
    if ok:
        return True, "%s 已获得免密 sudo" % u
    return False, log


def disable_root_login(vmx, user=None, password=None):
    cfg = "/etc/ssh/sshd_config"
    steps = [
        ("关闭 PermitRootLogin",
         "sudo -n sh -c " + _sh_quote(
             'sed -i -E "s/^[#[:space:]]*PermitRootLogin.*/PermitRootLogin no/" ' + cfg)),
        ("重启 sshd",
         "sudo -n sh -c " + _sh_quote(
             'systemctl reload sshd 2>/dev/null || systemctl reload ssh 2>/dev/null '
             '|| systemctl restart sshd 2>/dev/null || systemctl restart ssh 2>/dev/null '
             '|| service sshd restart 2>/dev/null || service ssh restart 2>/dev/null || true')),
    ]
    ok, log = _run_steps(vmx, steps, user, password)
    return (True, "已关闭 root 登录") if ok else (False, log)


# ---------------- 实时画面（Workstation 原生 VNC + 浏览器 noVNC） ----------------
VNC_BASE_PORT = 5900
VNC_WINDOW = 60          # 5900-5959 之间分配，避开常用端口


def vnc_info(vmx):
    """读该虚拟机当前的 VNC 配置。"""
    cfg = read_vmx(vmx)
    on = (cfg.get("RemoteDisplay.vnc.enabled", "").upper() == "TRUE")
    try:
        port = int(cfg.get("RemoteDisplay.vnc.port") or 0)
    except ValueError:
        port = 0
    return {"enabled": on, "port": port, "password": cfg.get("RemoteDisplay.vnc.password", "")}


_vnc_lock = threading.Lock()


def _port_free(p):
    """探测本机该端口是否真的可绑定，避开外部程序/其它 VMware 实例占用的端口。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", p))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _vnc_used(meta, owner_key=None):
    """已被占用的 VNC 端口集合（元数据记录 + 磁盘上已启用 VNC 的 .vmx 实际值）。

    批量创建时多台并发，光看元数据会有竞态；把落盘的端口也算上才稳妥。
    关机后 vnc_release 会清掉两者，所以这个集合只包含"正在用/待生效"的端口。
    """
    used = set()
    for k, m in meta.items():
        if owner_key and os.path.normcase(k) == os.path.normcase(owner_key):
            continue
        try:
            p = int(m.get("vncPort") or 0)
        except (TypeError, ValueError):
            p = 0
        if p:
            used.add(p)
        if os.path.isfile(k):
            try:
                vi = vnc_info(k)
                q = int(vi.get("port") or 0) if vi.get("enabled") else 0
            except (TypeError, ValueError):
                q = 0
            if q:
                used.add(q)
    return used


def alloc_vnc_port(meta=None, prefer=None, owner_key=None):
    """分配一个没被其它虚拟机占用的 VNC 端口（调用方负责加锁）。"""
    meta = meta if meta is not None else env.load_meta()
    used = _vnc_used(meta, owner_key)
    if prefer and int(prefer) not in used and _port_free(int(prefer)):
        return int(prefer)
    for p in range(VNC_BASE_PORT, VNC_BASE_PORT + VNC_WINDOW):
        if p not in used and _port_free(p):
            return p
    return None  # 端口池耗尽：交给调用方明确报错，绝不静默复用 5900 造成冲突


def vnc_release(vmx):
    """关机后释放实时画面端口，让 100+ 台机器只在运行时占用端口。

    VMware 关机时会用内存配置回写 .vmx，所以必须在关机动作完成后调用。
    """
    try:
        cfg = read_vmx(vmx)
        keys = ("RemoteDisplay.vnc.enabled", "RemoteDisplay.vnc.port", "RemoteDisplay.vnc.password")
        if any(k in cfg for k in keys):
            for k in keys:
                cfg.pop(k, None)
            write_vmx(vmx, cfg)
    except Exception:  # noqa: BLE001
        pass
    try:
        key = env.meta_key(vmx)

        def _drop(m):
            if key in m:
                m[key].pop("vncPort", None)
        env.update_meta(_drop)
    except Exception:  # noqa: BLE001
        pass


def vnc_setup(vmx, password=None, port=None, force=False):
    """把 VNC 配置写进 .vmx。

    只能在关机状态改：VMware 关机时会用内存里的配置回写 .vmx，
    运行中改的会被覆盖，所以运行中只记录"待生效"，等下次开机前再落笔。
    返回 (ok, msg, port)。
    """
    password = password or env.settings().get("vncPassword") or "vmconsole"
    meta = env.load_meta()
    key = env.meta_key(vmx)
    cur = vnc_info(vmx)
    with _vnc_lock:
        used = _vnc_used(meta, key)
        # 候选：显式指定 > 元数据记录 > vmx 里现有值；被别的机器占了就重新分配
        cand = 0
        for c in (port, (meta.get(key) or {}).get("vncPort"), cur.get("port")):
            try:
                cand = int(c or 0)
            except (TypeError, ValueError):
                cand = 0
            # 候选是本机现有端口时不要再探测占用：VM 运行时自己的 VNC 正在监听，
            # bind 必然失败，会被误判成冲突而另分端口（前端就会显示"下次开机生效"）。
            if cand and cand not in used and (cand == cur.get("port") or _port_free(cand)):
                break
            cand = 0
        port = cand or alloc_vnc_port(meta, owner_key=key)
        if not port:
            return False, ("VNC 端口池已满（%d-%d 全被占用），无法分配实时画面端口；"
                           "请关闭部分虚拟机的实时画面或调大 VNC_WINDOW"
                           % (VNC_BASE_PORT, VNC_BASE_PORT + VNC_WINDOW - 1)), 0

        def _stamp(m):
            if key in m and int(m[key].get("vncPort") or 0) != port:
                m[key]["vncPort"] = port
        env.update_meta(_stamp)
    running = vm_state(vmx, running_paths()) != "off"
    changed = (cur["enabled"] is False
               or str(cur.get("port") or "") != str(port)
               or (cur.get("password") or "") != password)
    if not changed and not force:
        return True, "实时画面已就绪（端口 %d）" % port, port
    if running:
        # 记下目标端口，开机前会自动补写
        def _later(m):
            if key in m:
                m[key]["vncPort"] = port
        env.update_meta(_later)
        return True, "实时画面已就绪（端口 %d），下次开机生效" % port, port
    cfg = read_vmx(vmx)
    cfg["RemoteDisplay.vnc.enabled"] = "TRUE"
    cfg["RemoteDisplay.vnc.port"] = str(port)
    cfg["RemoteDisplay.vnc.password"] = password
    write_vmx(vmx, cfg)

    def _done(m):
        if key in m:
            m[key]["vncPort"] = port
    env.update_meta(_done)
    return True, "已开启实时画面（端口 %d）" % port, port


# ---------------- 扫描已有虚拟机（等同于 VMware 的「扫描虚拟机」） ----------------
def scan_vmx(dirs, depth=3, skip_known=True):
    """在给定目录里递归找 .vmx。返回 [{vmx, name, folder, known}]。

    深度默认 3 层，足够覆盖「D:/Virtual Machine\机器名\机器名.vmx」这种结构；
    跳过快照目录（.vmx 在快照里也有副本，加进来会重复）。
    """
    known = set()
    if skip_known:
        for v in list_vms():
            known.add(os.path.normcase(v["vmx"]))
    found, seen = [], set()
    for d in dirs:
        d = (d or "").strip()
        if not d or not os.path.isdir(d):
            continue
        base = os.path.normpath(os.path.abspath(d))  # 盘符根目录 "D:\" 必须保留反斜杠
        base_depth = base.count(os.sep)
        for root, subdirs, files in os.walk(base):
            if root.count(os.sep) - base_depth > int(depth):
                subdirs[:] = []
                continue
            subdirs[:] = [s for s in subdirs
                          if s.lower() not in (".git", "node_modules", "lost+found")]
            for fn in files:
                if not fn.lower().endswith(".vmx"):
                    continue
                p = os.path.abspath(os.path.join(root, fn))
                key = os.path.normcase(p)
                if key in seen:
                    continue
                seen.add(key)
                folder = os.path.dirname(p)
                if os.path.basename(folder).lower().endswith(".vmsd"):
                    continue
                found.append({
                    "vmx": p,
                    "name": os.path.splitext(fn)[0],
                    "folder": folder,
                    "known": key in known,
                })
    found.sort(key=lambda x: x["name"].lower())
    return found


def adopt_vm(vmx, display_name=None):
    """把发现的虚拟机纳入管理：登记进 Workstation 库 + 记住所在目录。

    这样它下次也能被扫到（目录写进 vmRoots），在 Workstation 界面里也能看到。
    """
    folder = os.path.dirname(vmx)
    parent = os.path.dirname(folder)
    name = display_name or os.path.splitext(os.path.basename(vmx))[0]
    roots = list(env.settings().get("vmRoots") or [])
    target = parent if os.path.basename(folder).lower() == name.lower() else folder
    added = False
    if not any(os.path.normcase(r) == os.path.normcase(target) for r in roots):
        roots.append(target)
        env.save_settings({"vmRoots": roots})
        added = True
    registered = env.register_in_inventory(vmx, name)
    msg = "已加入管理" + ("，并把 %s 登记为扫描目录" % target if added else "")
    if not registered:
        msg += "（Workstation 库文件没找到，未登记，但已纳入本工具管理）"
    return True, msg, added
