"""虚拟网络：DHCP 静态地址绑定（vmnetdhcp.conf host 保留）+ 地址池调整。"""
import os
import re
import shutil
import threading
import time

from . import env
from .env import run

CONF = env.VMNET_DHCP_CONF


def _read():
    if not os.path.isfile(CONF):
        return None
    with open(CONF, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _write(text):
    shutil.copy2(CONF, CONF + ".bak-vmconsole")
    with open(CONF, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _segments(text):
    """返回 [(num, start, end)] —— 每个 segment 的起止字符区间。"""
    marks = [(m.start(), m.group(1)) for m in re.finditer(r"#\s*Virtual ethernet segment\s+(\d+)", text)]
    out = []
    for i, (pos, num) in enumerate(marks):
        nxt = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        out.append((num, pos, nxt))
    return out


def _strip_hosts(text, macs, ips):
    """删除与给定 mac/ip 冲突的 host 块。"""
    def repl(m):
        body = m.group(2)
        mmac = re.search(r"hardware\s+ethernet\s+([0-9a-fA-F:]{17})", body)
        mip = re.search(r"fixed-address\s+(\d+\.\d+\.\d+\.\d+)", body)
        if mmac and mmac.group(1).lower() in macs:
            return ""
        if mip and mip.group(1) in ips:
            return ""
        return m.group(0)

    return re.sub(r"host\s+(\S+)\s*\{([^}]*)\}", repl, text)


def add_reservations(vmnet, items):
    """items: [{'name','mac','ip'}]。返回 (ok, msg)。"""
    text = _read()
    if text is None:
        return False, "未找到 %s" % CONF
    nets = env.read_vmnet_conf()
    net = nets.get(vmnet)
    if not net:
        return False, "虚拟网络 %s 不存在" % vmnet
    for it in items:
        if not env.ip_in_net(it["ip"], net["subnet"], net["mask"]):
            return False, "IP %s 不在 %s(%s/%s) 网段内" % (it["ip"], vmnet, net["subnet"], net["mask"])

    macs = {it["mac"].lower() for it in items}
    ips = {it["ip"] for it in items}
    text = _strip_hosts(text, macs, ips)

    segs = _segments(text)
    target = None
    for num, s, e in segs:
        chunk = text[s:e]
        if re.search(r"subnet\s+%s\b" % re.escape(net["subnet"]), chunk):
            target = (num, s, e)
            break
    if not target:
        return False, "在配置文件中找不到 %s 的 subnet 段" % vmnet

    num, s, e = target
    chunk = text[s:e]
    blocks = "\n".join(
        "host %s {\n    hardware ethernet %s;\n    fixed-address %s;\n}"
        % (re.sub(r"[^A-Za-z0-9_.-]", "-", it["name"]), it["mac"].lower(), it["ip"])
        for it in items
    )
    # 插到本段 "# End" 之前
    idx = chunk.rfind("# End")
    if idx < 0:
        idx = len(chunk)
    new_chunk = chunk[:idx] + blocks + "\n" + chunk[idx:]
    text = text[:s] + new_chunk + text[e:]

    _write(text)
    # 目标系统用静态 IP（netplan 写死），DHCP 绑定只用于避免地址池把同一地址分给别人；
    # 服务重启约 3~6 秒，无需阻塞创建/克隆主流程，放到后台串行执行即可。
    schedule_dhcp_restart()
    return True, "已写入 %d 条静态绑定（DHCP 服务后台重启中）" % len(items)


def remove_reservation(vmnet, mac=None, ip=None):
    text = _read()
    if text is None:
        return False, "配置文件不存在"
    macs = {mac.lower()} if mac else set()
    ips = {ip} if ip else set()
    new = _strip_hosts(text, macs, ips)
    if new != text:
        _write(new)
        restart_dhcp()
        return True, "已移除绑定"
    return True, "无需变更"


def remove_reservations_bulk(macs=None, ips=None):
    """一次读、一次剔除、一次写、一次重启 DHCP。

    remove_reservation() 每台删除都会走一遍 net stop/start VMnetDHCP（含 1s sleep），
    批量删除 20 台就是 20 次服务重启。批量场景一律走这里。
    """
    macs = {m.lower() for m in (macs or []) if m}
    ips = set(ips or [])
    if not macs and not ips:
        return True, "无需变更"
    text = _read()
    if text is None:
        return False, "配置文件不存在"
    new = _strip_hosts(text, macs, ips)
    if new == text:
        return True, "无需变更"
    _write(new)
    ok, msg = restart_dhcp()
    return True, "已批量移除 %d 个 MAC / %d 个 IP 的绑定%s" % (
        len(macs), len(ips), ("；" + msg) if msg else "")


def ensure_pool(vmnet, start, end):
    text = _read()
    if text is None:
        return False, "配置文件不存在"
    nets = env.read_vmnet_conf()
    net = nets.get(vmnet)
    if not net:
        return False, "虚拟网络 %s 不存在" % vmnet
    segs = _segments(text)
    for num, s, e in segs:
        chunk = text[s:e]
        if re.search(r"subnet\s+%s\b" % re.escape(net["subnet"]), chunk):
            new_chunk = re.sub(r"range\s+\d+\.\d+\.\d+\.\d+\s+\d+\.\d+\.\d+\.\d+;",
                               "range %s %s;" % (start, end), chunk, count=1)
            text = text[:s] + new_chunk + text[e:]
            _write(text)
            ok, msg = restart_dhcp()
            return True, "地址池已调整为 %s - %s%s" % (start, end, ("；" + msg) if msg else "")
    return False, "找不到 subnet 段"


_dhcp_bg_lock = threading.Lock()
_dhcp_bg_started = False
_dhcp_bg_event = threading.Event()


def _dhcp_bg_worker():
    """串行执行后台 DHCP 重启：多次写入只重启一次，不阻塞任何前台任务。"""
    while True:
        _dhcp_bg_event.wait()
        _dhcp_bg_event.clear()
        ok, msg = restart_dhcp()
        env.log_event("DHCP 绑定生效（后台重启）: %s" % msg)


def schedule_dhcp_restart():
    global _dhcp_bg_started
    with _dhcp_bg_lock:
        if not _dhcp_bg_started:
            _dhcp_bg_started = True
            threading.Thread(target=_dhcp_bg_worker, daemon=True).start()
    _dhcp_bg_event.set()


def restart_dhcp():
    """重启 VMnetDHCP 让新的静态绑定生效。

    注意：没有管理员权限时 net stop 会失败，net start 又因为"服务已在运行"报 2182，
    这不是故障 —— 服务照旧在跑，只是新绑定要等下次重启才加载（静态 IP 不受影响）。
    """
    run(["net", "stop", "VMnetDHCP"], timeout=60)
    time.sleep(1)
    rc, out = run(["net", "start", "VMnetDHCP"], timeout=60)
    low = (out or "").lower()
    if rc == 0:
        return True, "VMnetDHCP 服务已重启（新绑定立即生效）"
    if "2182" in (out or "") or "已经启动" in (out or "") or "already" in low:
        return True, "VMnetDHCP 在运行，但本次没能重启（需要管理员权限）：新绑定在服务下次重启后生效，静态 IP 不受影响"
    return False, "VMnetDHCP 没起来（需要管理员权限）: %s" % (out or "").strip()[:200]


LEASES = r"C:\ProgramData\VMware\vmnetdhcp.leases"


def leases():
    """解析 DHCP 租约文件，返回 {mac: ip}（无 Tools 时据此推断 guest IP）。"""
    if not os.path.isfile(LEASES):
        return {}
    text = open(LEASES, "r", encoding="utf-8", errors="replace").read()
    out = {}
    for m in re.finditer(r"lease\s+(\d+\.\d+\.\d+\.\d+)\s*\{(.*?)\}", text, re.S):
        ip, body = m.group(1), m.group(2)
        mmac = re.search(r"hardware\s+ethernet\s+([0-9a-fA-F:]{17})", body)
        if mmac:
            out[mmac.group(1).lower()] = ip
    return out


def ip_by_mac(mac):
    return leases().get((mac or "").lower(), "")


def used_ips():
    """已被绑定的 IP 集合（含保留与所有 VM 元数据）。

    元数据里可能留着已删除虚拟机的旧记录（vms.json 是历史累积的），
    只有 vmx 文件还在的才算真正占用，否则删掉机器后同 IP 再也建不出来。
    """
    import os

    ips = set(ip_owners().keys())
    for key, m in env.load_meta().items():
        if m.get("ip") and os.path.isfile(key):
            ips.add(m["ip"])
    return ips


def ip_owners():
    """{ip: 占用者描述}：网关、宿主机、DHCP 保留、以及在用虚拟机的 IP。

    只用本地信息（不探测网络），够快，可随界面输入实时调用。
    """
    import os

    owners = {}
    nets = env.read_vmnet_conf()
    for name, net in nets.items():
        if net.get("gateway"):
            owners.setdefault(net["gateway"], "%s 网关" % name)
        if net.get("hostIp"):
            owners.setdefault(net["hostIp"], "%s 宿主机" % name)
        for r in net["reservations"]:
            owners.setdefault(r["ip"], "DHCP 保留（%s）" % (r.get("name") or r["mac"]))
    meta = env.load_meta()
    for key, m in meta.items():
        ip = (m.get("ip") or "").strip()
        if not ip or not os.path.isfile(key):
            continue
        name = os.path.basename(os.path.dirname(key)) or os.path.basename(key)
        owners[ip] = "虚拟机 %s" % name
    return owners


def probe_alive(ips, timeout=0.4, workers=16):
    """并发 ping 探测哪些 IP 在网络上已经有响应（防止撞上不受本工具管理的设备）。"""
    import concurrent.futures as cf
    import subprocess

    def one(ip):
        try:
            cp = subprocess.run(["ping", "-n", "1", "-w", str(int(timeout * 1000)), ip],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=3, creationflags=0x08000000)
            text = cp.stdout.decode("gbk", "replace")
            return ip, ("TTL=" in text.upper() or "ttl=" in text)
        except Exception:  # noqa: BLE001
            return ip, False

    alive = set()
    if not ips:
        return alive
    with cf.ThreadPoolExecutor(max_workers=max(1, min(workers, len(ips)))) as ex:
        for ip, ok in ex.map(one, ips):
            if ok:
                alive.add(ip)
    return alive


def ip_status(ips, probe=True):
    """逐个 IP 给状态：[{ip, occupied, owner}]，用于界面提示与创建前校验。"""
    owners = ip_owners()
    alive = probe_alive(ips) if (probe and ips) else set()
    out = []
    for ip in ips:
        owner = owners.get(ip)
        if not owner and ip in alive:
            owner = "网络上已有设备响应（非本工具管理）"
        out.append({"ip": ip, "occupied": bool(owner), "owner": owner or ""})
    return out
