"""批量创建 / 批量电源 / 批量快照 等编排逻辑。"""
import concurrent.futures as cf
import json
import os
import re
import shutil
import threading
import time
import uuid

from . import env, identity, netconf, unattend, vmops
from .env import VDISK, run


# ---------------- MAC 分配 ----------------
MAC_SEQ_FILE = os.path.join(env.DATA_DIR, "macseq.json")


def _load_seq():
    if os.path.isfile(MAC_SEQ_FILE):
        try:
            return json.load(open(MAC_SEQ_FILE, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return {"n": 16}


def _save_seq(s):
    json.dump(s, open(MAC_SEQ_FILE, "w", encoding="utf-8"))


def alloc_macs(count):
    """分配连续 MAC（00:50:56:2A:xx:xx，避开已有虚拟机）。"""
    used = set()
    for v in vmops.list_vms():
        if v.get("mac"):
            used.add(v["mac"].lower())
    s = _load_seq()
    out = []
    while len(out) < count:
        n = s["n"]
        s["n"] = n + 1
        if s["n"] > 0x2AFFFF:
            s["n"] = 16
        mac = "00:50:56:2a:%02x:%02x" % ((n >> 8) & 0xFF, n & 0xFF)
        if mac in used:
            continue
        used.add(mac)
        out.append(mac)
    _save_seq(s)
    return out


def next_mac():
    return alloc_macs(1)[0]


# ---------------- 网络与 IP ----------------
def net_info(net_type, vmnet=None):
    nets = env.read_vmnet_conf()
    if net_type == "hostonly":
        key = vmnet or next((k for k, v in nets.items() if v["type"] == "hostonly"), "vmnet1")
    else:
        key = vmnet or next((k for k, v in nets.items() if v["type"] == "nat"), "vmnet8")
    n = dict(nets.get(key, {}))
    if not n:
        # 不再回退到任何固定网段：那会在别人的机器上静默创建一批网络不通的虚拟机。
        # Never fall back to a hardcoded subnet: it would silently create unreachable VMs elsewhere.
        raise RuntimeError(
            "未读取到 VMware 虚拟网络配置（%s）。请确认已安装 VMware Workstation Pro、"
            "至少成功启动过一台 NAT 虚拟机，且 C:\\ProgramData\\VMware\\vmnetdhcp.conf 可读。"
            " / VMware virtual network config not found. Install Workstation Pro, power on a NAT VM once, "
            "and check that C:\\ProgramData\\VMware\\vmnetdhcp.conf is readable." % key
        )
    prefix = sum(bin(int(x)).count("1") for x in n["mask"].split("."))
    n["prefix"] = prefix
    n["dns"] = n.get("dns") or n.get("gateway")
    return n


def ip_prefix(subnet):
    return ".".join(subnet.split(".")[:3])


def _expand_candidates(text, count, net):
    """把「<本机网段>.100-103」这类输入展开成候选 IP 列表（不做占用判断）。"""
    text = (text or "").strip()
    pre = ip_prefix(net["subnet"])
    m = re.match(r"^(\d+\.\d+\.\d+\.)(\d+)\s*[-~]\s*(?:(\d+\.\d+\.\d+\.)?(\d+))$", text)
    if m:
        prefix, a, b = m.group(1), int(m.group(2)), int(m.group(4))
        if b < a:
            a, b = b, a
        return [("%s%d" % (prefix, last)) for last in range(a, b + 1)
                if env.ip_in_net("%s%d" % (prefix, last), net["subnet"], net["mask"])]
    if re.match(r"^\d+\.\d+\.\d+\.\d+$", text):
        start = int(text.split(".")[-1])
        return ["%s.%d" % (pre, start + k) for k in range(count)]
    return []


def parse_ip_range(text, count, net):
    """解析 IP 段：<本机网段>.100-103 / <本机网段>.100-<本机网段>.103 / 单个 IP / 空。

    返回 (ips, err, notes)：
    - 已占用的地址一律跳过，不会二次分配；
    - 跳过的地址写进 notes（界面/日志里会显示是谁占的）；
    - 可用地址不够 count 个时，err 里逐个列出被占用的地址和占用者。
    """
    text = (text or "").strip()
    sample = "%s.100-103" % ip_prefix(net["subnet"])
    if not text:
        return find_free_ips(net, count), "", []

    cands = _expand_candidates(text, count, net)
    if not cands:
        if re.match(r"^[\d.\-\s~]+$", text):
            return [], "%s 不在当前网段 %s 内，或格式无法识别（示例：%s）" % (text, net["subnet"], sample), []
        return [], "IP 段格式无法识别，示例：%s" % sample, []

    status = netconf.ip_status(cands)
    free = [s["ip"] for s in status if not s["occupied"]]
    taken = [s for s in status if s["occupied"]]
    note = []
    if taken:
        note.append("已跳过被占用地址：%s" % "、".join("%s（%s）" % (s["ip"], s["owner"]) for s in taken[:8]))

    if len(free) < count:
        if len(cands) == 1:
            err = ("IP %s 已被占用（%s），请换一个地址，或把 IP 段留空自动分配"
                   % (cands[0], taken[0]["owner"] if taken else "未知"))
        else:
            detail = "、".join("%s（%s）" % (s["ip"], s["owner"]) for s in taken) or "部分地址不可用"
            err = ("%s 里可用的地址不够：需要 %d 个，只剩 %d 个。已被占用的：%s\n"
                   "换个 IP 段，或把「IP 段」留空让工具自动挑空闲地址。"
                   % (text, count, len(free), detail))
        return [], err, note
    return free[:count], "", note


def find_free_ips(net, count, start=None):
    """在网段内自动找 count 个空闲 IP（从 .10 起）。"""
    used = netconf.used_ips()
    pre = ip_prefix(net["subnet"])
    out = []
    last = int(str(start).strip().split(".")[-1] or 10) if start else 10
    while len(out) < count and last < 254:
        ip = "%s.%d" % (pre, last)
        if ip not in used and ip != net.get("gateway") and not ip.endswith(".0") and not ip.endswith(".255"):
            out.append(ip)
            used.add(ip)
        last += 1
    return out
    """在网段内找 count 个可用 IP。"""
    used = netconf.used_ips()
    pre = ip_prefix(net["subnet"])
    out = []
    if start:
        last = int(str(start).strip().split(".")[-1] or 10)
    else:
        last = 10
    while len(out) < count and last < 254:
        ip = "%s.%d" % (pre, last)
        if ip not in used and ip != net.get("gateway") and not ip.endswith(".0") and not ip.endswith(".255"):
            out.append(ip)
            used.add(ip)
        last += 1
    return out


# ---------------- VMX 生成 ----------------
def build_vmx_cfg(spec, vm):
    cfg = {
        "config.version": "8",
        "virtualHW.version": "20",
        "displayName": vm["name"],
        "guestOS": vm["guestOS"],
        "firmware": vm["firmware"],
        "memsize": str(vm["memMB"]),
        "numvcpus": str(vm["cpu"]),
        "cpuid.coresPerSocket": str(vm["cpu"]),
        "vmci0.present": "TRUE",
        "hpet0.present": "TRUE",
        "tools.syncTime": "TRUE",
        "tools.upgrade.policy": "useGlobal",
        "powerType.powerOff": "soft",
        "powerType.suspend": "soft",
        "powerType.powerOn": "soft",
        "powerType.reset": "soft",
        "sata0.present": "TRUE",
        "sata0:0.present": "TRUE",
        "sata0:0.deviceType": "disk",
        "sata0:0.fileName": vm["name"] + ".vmdk",
        "sata0:1.present": "TRUE",
        "sata0:1.deviceType": "cdrom-image",
        "sata0:1.startConnected": "TRUE",
        "sata0:1.fileName": vm.get("iso") or "",
        "ethernet0.present": "TRUE",
        "ethernet0.virtualDev": "e1000",
        "ethernet0.connectionType": vm["netType"],
        "ethernet0.addressType": "static",
        "ethernet0.address": vm["mac"],
        "ethernet0.startConnected": "TRUE",
        "ethernet0.pciSlotNumber": "16",
        "floppy0.present": "FALSE",
        "sound.present": "FALSE",
        "usb.present": "FALSE",
        "uuid.bios": vm["uuid"],
        "nvram": vm["name"] + ".nvram",
        "extendedConfigFile": vm["name"] + ".vmxf",
    }
    if vm.get("seedIso"):
        cfg["sata0:2.present"] = "TRUE"
        cfg["sata0:2.deviceType"] = "cdrom-image"
        cfg["sata0:2.startConnected"] = "TRUE"
        cfg["sata0:2.fileName"] = vm["seedIso"]
    return cfg


def create_one(job, vm, spec):
    """创建单台虚拟机（磁盘 + seed ISO + vmx + 登记）。返回 (ok, msg)。"""
    folder = os.path.normpath(vm["folder"])
    vm["folder"] = folder
    os.makedirs(folder, exist_ok=True)
    vmdk = os.path.normpath(os.path.join(folder, vm["name"] + ".vmdk"))
    if os.path.isfile(vmdk):
        return False, "磁盘已存在: %s" % vmdk
    dtype = "-t 1" if spec.get("diskType") == "prealloc" else "-t 0"
    rc, out = run([VDISK, "-c", "-s", "%dGB" % int(vm["diskGB"]), "-a", "sata"] + dtype.split() + [vmdk],
                  timeout=3600)
    if rc != 0 or not os.path.isfile(vmdk):
        return False, "创建磁盘失败（rc=%s）: %s" % (rc, (out or "").strip()[:300] or "无输出，详见 logs/exec.log")
    job.log("  [%s] 磁盘 %dGB 已创建" % (vm["name"], vm["diskGB"]))

    seed_iso = None
    if spec.get("unattended") and vm.get("iso"):
        det = unattend.detect_iso(vm["iso"])
        if det["family"] in ("anaconda", "subiquity", "preseed"):
            # 全新安装：为这台机生成一次性 token，装好的系统首次启动时回调宿主机；
            # 只有收到回调（且 SSH 可连）才算安装完成，不再拿安装器提前开的 22 端口误判。
            if not vm.get("installToken"):
                try:
                    url = identity.install_report_url_for(vm.get("netType") or "nat")
                    tok = identity.new_token()
                    vm["installToken"], vm["reportUrl"] = tok, url
                except Exception as e:  # noqa: BLE001
                    job.log("  [%s] 无法生成安装完成回调地址，将退回端口探测（可能提前判定）: %s"
                            % (vm["name"], e), "warn")
            p = {
                "family": det["family"],
                "name": vm["name"],
                "hostname": vm["hostname"],
                "ip": vm["ip"] if vm["ipMode"] == "static" else "",
                "netmask": vm["netmask"],
                "cidr": "%s/%d" % (vm["ip"], vm["netmaskCidr"]),
                "gateway": vm["gateway"],
                "dns": spec.get("dns") or env.settings().get("dnsServers") or vm["gateway"],
                "mac": vm["mac"],
                "rootPassword": spec.get("rootPassword") or env.settings()["rootPassword"],
                "user": spec.get("guestUser") or env.settings()["guestUser"],
                "userPassword": spec.get("guestPassword") or env.settings()["guestPassword"],
                "timezone": spec.get("timezone") or "Asia/Shanghai",
                "installTools": spec.get("installTools", False),
                "firmware": vm["firmware"],
                "installToken": vm.get("installToken") or "",
                "reportUrl": vm.get("reportUrl") or "",
            }
            try:
                seed_iso, note = unattend.build_seed_iso(p)
            except Exception as e:  # noqa: BLE001
                seed_iso, note = None, "seed 生成异常: %s" % e
            job.log("  [%s] %s" % (vm["name"], note))
            if det["family"] == "preseed":
                # Debian 安装器不会自动读取第二张光盘上的 preseed，必须在启动菜单里带
                # preseed/url= 参数。这里把 preseed 发布到内置 HTTP 服务，开机后由
                # _inject_debian_boot 自动在 GRUB 命令行注入引导参数；seed ISO 无需挂载。
                try:
                    work_dir = os.path.join(env.SEED_DIR, re.sub(r"[^\w\-.]", "_",
                                                                 vm["hostname"] or vm["name"]))
                    with open(os.path.join(work_dir, "preseed.cfg"), encoding="utf-8") as f:
                        content = f.read()
                    token = unattend.publish_preseed(vm["hostname"] or vm["name"], content)
                    vm["preseedToken"] = token
                    seed_iso = None
                    job.log("  [%s] preseed 已发布到内置 HTTP 服务（/install/preseed/%s），"
                            "开机后自动注入引导参数" % (vm["name"], token))
                except Exception as e:  # noqa: BLE001
                    job.log("  [%s] preseed 发布失败: %s" % (vm["name"], e), "error")
        else:
            job.log("  [%s] 该镜像不支持自动应答（%s），将停在安装界面" % (vm["name"], det["distro"]), "warn")

    vm["seedIso"] = seed_iso
    vmx_path = os.path.join(folder, vm["name"] + ".vmx")
    vmops.write_vmx(vmx_path, build_vmx_cfg(spec, vm))
    env.register_in_inventory(vmx_path, vm["name"])
    if vm.get("installToken"):
        identity.register_install(vm["installToken"], vm["name"], vmx_path)

    def _write_meta(meta):
        meta[env.meta_key(vmx_path)] = {
            "ip": vm["ip"] if vm["ipMode"] == "static" else "",
            "ipMode": vm["ipMode"],
            "guestUser": spec.get("guestUser") or env.settings()["guestUser"],
            "createdAt": time.strftime("%Y-%m-%d %H:%M:%S"),
            "template": spec.get("isoName", ""),
            "note": spec.get("note", ""),
        }
    env.update_meta(_write_meta)
    job.log("  [%s] 虚拟机文件已生成: %s" % (vm["name"], vmx_path))
    return True, vmx_path


def _dur(secs):
    """把秒数写成 8分32秒 / 1小时02分 这种好读的形式。"""
    secs = max(0, int(secs))
    if secs < 60:
        return "%d秒" % secs
    h, m, s = secs // 3600, (secs % 3600) // 60, secs % 60
    if h:
        return "%d小时%02d分" % (h, m)
    return "%d分%02d秒" % (m, s)


def _unique_name(root, base, count):
    """生成 count 个不冲突的名称：base-1、base-2…（目录名 = 虚拟机名 = 主机名）。"""
    names = []
    candidates = [base] if count == 1 else ["%s-%d" % (base, i + 1) for i in range(count)]
    for c in candidates:
        name = c
        n = 2
        while os.path.exists(os.path.join(root, name)):
            name = "%s-%d" % (c, n)
            n += 1
        names.append(name)
    return names


def create_batch(job, spec):
    count = int(spec.get("count") or 1)
    base = (spec.get("hostname") or spec.get("namePrefix") or "").strip()
    roots = env.settings().get("vmRoots") or [env.VM_ROOT]
    root = spec.get("rootDir") or (roots[0] if roots else env.VM_ROOT)
    # 用户可能粘贴带正斜杠/重复分隔符的路径（D:/VMs//x/），vdiskmanager 遇到 "//" 会直接失败
    root = os.path.normpath(os.path.abspath(root))
    os.makedirs(root, exist_ok=True)
    job.total = count
    t_batch = time.time()
    done = {}
    inst_secs = {}
    job.log("开始批量创建 %d 台虚拟机（镜像：%s，从本地 ISO 离线安装，不联网下载）"
            % (count, spec.get("isoName") or "无 ISO"))

    iso_path = spec.get("isoPath") or ""
    if iso_path and not os.path.isfile(iso_path):
        job.log("ISO 文件不存在：%s" % iso_path, "error")
        return
    # Anaconda 系安装盘 GRUB 默认等 60 秒（部分默认项还是 Test media 整盘自检），
    # Ubuntu live-server 默认等 30 秒：解析 ISO 里的 grub.cfg 算出键位，
    # 开机后用 VNC 键盘直接选中安装项并回车，不必干等菜单超时。
    boot_plan = None
    if iso_path:
        try:
            det_iso = unattend.detect_iso(spec.get("isoName") or os.path.basename(iso_path))
            if det_iso["family"] in ("anaconda", "subiquity"):
                boot_plan = unattend.boot_menu_plan(iso_path)
                if boot_plan:
                    job.log("启动菜单：开机后自动选中「%s」%s"
                            % (boot_plan.get("label", "Install"),
                               "，跳过光盘自检" if boot_plan.get("default_checks_media") else ""))
        except Exception as e:  # noqa: BLE001
            job.log("启动菜单解析失败（不影响安装）: %s" % e, "warn")
            boot_plan = None

    net = net_info(spec.get("netType", "nat"), spec.get("vmnet"))
    static = spec.get("ipMode") == "static"
    ips = []
    if static:
        ips, err, notes = parse_ip_range(spec.get("ipRange") or spec.get("ipStart"), count, net)
        for n in notes:
            job.log(n, "warn")
        if err:
            job.log(err, "error")
            job.finish("error")
            return
        job.log("IP 规划: %s" % ", ".join(ips))
    if not base:
        base = "virtual-" + time.strftime("%Y%m%d")
        job.log("未指定主机名，自动命名为 %s 系列" % base)
    names = _unique_name(root, base, count)
    macs = alloc_macs(count)

    vms = []
    for i, name in enumerate(names):
        folder = os.path.join(root, name)
        vms.append({
            "name": name,
            "hostname": name,
            "folder": folder,
            "cpu": int(spec.get("cpu") or 2),
            "memMB": int(spec.get("memMB") or 2048),
            "diskGB": int(spec.get("diskGB") or 30),
            "firmware": spec.get("firmware") or "efi",
            "netType": spec.get("netType", "nat"),
            "mac": macs[i],
            "ip": ips[i] if static else "",
            "ipMode": spec.get("ipMode", "dhcp"),
            "netmask": net["mask"],
            "netmaskCidr": net["prefix"],
            "gateway": net["gateway"],
            "iso": spec.get("isoPath") or "",
            "isoName": spec.get("isoName") or "",
            "guestOS": spec.get("guestOS") or unattend.guest_os_for(
                unattend.detect_iso(spec.get("isoPath") or "")["product"]),
            "uuid": str(uuid.uuid4()),
            "seedIso": None,
            "installToken": "",
            "reportUrl": "",
        })

    created = []
    job.set_stage("创建磁盘与配置")
    # 磁盘创建 / seed ISO 生成 / vmx 写入彼此独立，串行做批量时 N 台要等 N × 单台耗时。
    # 并发度默认 3：vdiskmanager 与 mkisofs 都是磁盘 I/O 型，过高反而互相抢带宽。
    create_conc = max(1, min(6, int(spec.get("createConcurrency") or 3)))
    job.log("并行创建虚拟机文件（并发 %d）" % create_conc)

    def _create(vm):
        job.log("创建 %s ..." % vm["name"])
        job.target(vm["name"], "running", stage="创建磁盘与应答文件")
        return vm, create_one(job, vm, spec)

    with cf.ThreadPoolExecutor(max_workers=create_conc) as ex:
        futs = [ex.submit(_create, vm) for vm in vms]
        for f in cf.as_completed(futs):
            try:
                vm, (ok, msg) = f.result()
            except Exception as e:  # noqa: BLE001
                job.log("  创建线程异常: %s" % e, "error")
                continue
            if ok:
                created.append(vm)
                job.progress(len(created), count)
                job.target(vm["name"], "running", stage="虚拟机文件已生成")
                job.result(name=vm["name"], ok=True, msg="创建完成", vmx=msg)
            else:
                job.log("  [%s] 失败: %s" % (vm["name"], msg), "error")
                job.target(vm["name"], "error", stage="创建失败", msg=msg)
                job.result(name=vm["name"], ok=False, msg=msg)

    # 实时画面端口改为按需分配：开机前由 power_on 调 vnc_setup 分配，关机后释放。
    # 这样 100+ 台虚拟机也不会占满 5900-5959，只有实际运行的机器占端口。

    if static and created:
        items = [{"name": v["hostname"], "mac": v["mac"], "ip": v["ip"]} for v in created]
        ok, msg = netconf.add_reservations(net["vmnet"], items)
        job.log("静态 IP 绑定: %s" % msg, "info" if ok else "warn")

    t_power = {}
    if spec.get("powerOn"):
        conc = int(spec.get("concurrency") or 4)
        job.set_stage("开机")
        job.log("开始并行开机（并发 %d）..." % conc)
        with cf.ThreadPoolExecutor(max_workers=max(1, conc)) as ex:
            futs = {ex.submit(vmops.power_on,
                              os.path.join(v["folder"], v["name"] + ".vmx"),
                              False, 0, False): v for v in created}
            for f in cf.as_completed(futs):
                v = futs[f]
                ok, msg = f.result()
                if ok:
                    t_power[v["name"]] = time.time()
                    job.target(v["name"], "running", stage="已开机，正在引导安装器")
                    if boot_plan:
                        threading.Thread(
                            target=_skip_boot_thread,
                            args=(job, v["name"], os.path.join(v["folder"], v["name"] + ".vmx"), boot_plan),
                            daemon=True).start()
                job.log("  [%s] %s" % (v["name"], "已开机" if ok else "开机失败: " + msg), "info" if ok else "error")
                if not ok:
                    job.target(v["name"], "error", stage="开机失败", msg=msg)
                job.result(name=v["name"], ok=ok, msg=msg)
        vmops.running_paths(force=True)
        if not t_power and created:
            job.set_stage("开机失败")

    # Debian(preseed)：启动菜单出现后自动注入引导参数（VNC 键盘注入，带画面检测）
    for v in created:
        if v.get("preseedToken") and v["name"] in t_power:
            threading.Thread(
                target=_inject_debian_boot, daemon=True,
                args=(job, v["name"], os.path.join(v["folder"], v["name"] + ".vmx"),
                      v["preseedToken"])).start()

    if spec.get("snapshotAfter") and created:
        job.log("创建基线快照 ...")
        for v in created:
            vmx = os.path.join(v["folder"], v["name"] + ".vmx")
            ok, msg = vmops.snapshot(vmx, "baseline")
            job.log("  [%s] %s" % (v["name"], "快照 baseline 完成" if ok else "快照失败: " + msg),
                    "info" if ok else "error")

    if spec.get("waitInstall") and created and spec.get("unattended"):
        job.set_stage("等待系统安装")
        timeout = int(spec.get("installTimeout") or 2400)
        job.log("等待安装完成（最长 %d 分钟）：全新系统装完重启、首次启动连网后主动回调宿主机，"
                "宿主机收到回调并确认 SSH 可连才算完成（不再拿安装器提前开的 22 端口误判）"
                % (timeout // 60))
        deadline = time.time() + timeout
        pending = {v["name"]: (os.path.join(v["folder"], v["name"] + ".vmx"), v.get("ip") or "", v)
                   for v in created}
        # Ubuntu(subiquity) 会弹 "Continue with autoinstall? (yes/no)" 要求确认，
        # 内核命令行里没有 autoinstall 参数时必然出现；这里按时间点自动把 yes 敲进去。
        def _family(v):
            f = unattend.detect_iso(v.get("iso") or "")["family"]
            if f == "manual":  # iso 路径丢了就看镜像名，别把 Ubuntu 当手动安装
                f = unattend.detect_iso(v.get("isoName") or "")["family"]
            return f

        fam = {v["name"]: _family(v) for v in created}
        job.log("镜像类型判定: %s" % ", ".join("%s=%s" % (k, v) for k, v in fam.items()))
        confirmed = {}
        hits = {}
        stall = {}   # name -> {"sig": (磁盘MB, 已回报, ready), "since": ts, "warn": ts}
        confirm_marks = (20, 30, 40, 50, 62, 76, 92, 112)
        install_started = set()

        def _probe(name, vmx, planned_ip, vm, elapsed):
            """只读探测一台机器的安装状态，供每轮并发调用。"""
            token = vm.get("installToken") or ""
            reported = False
            ip = planned_ip
            how = ""
            if token:
                rep = identity.get_install_report(token) or {}
                reported = rep.get("status") == "received"
                if reported:
                    ip = (rep.get("ip") or "").strip() or planned_ip
                # 系统真的装完并首次启动才会回报；再确认 SSH 已起来即真正可登录
                ready = bool(reported and ip and vmops.tcp_open(ip, 22, timeout=0.8))
                if ready:
                    how = "装好的系统首次启动回报，SSH 已可连"
            else:
                # 没拿到回报 token（生成回调地址失败等）才退回端口探测，可能提前判定
                ready, ip2, how_old = vmops.guest_ready(vmx, planned_ip)
                ip = ip2 or ip
                # Ubuntu 的安装器在安装过程中就会开着 22 端口（subiquity 自带的 sshd），
                # 光看端口会把它当"装完"。实测安装至少 5 分钟，所以 subiquity 加一个下限。
                if ready and fam.get(name) == "subiquity" and elapsed < 330:
                    ready = False
                if ready:
                    how = {"tools": "Tools", "ssh": "SSH 端口", "lease": "DHCP 租约",
                           "rdp": "RDP 端口"}.get(how_old, str(how_old))
            return {"ip": ip, "how": how, "ready": bool(ready), "reported": reported,
                    "token": token, "disk": _disk_mb(vmx)}

        while pending and time.time() < deadline:
            now = time.time()
            # VNC 按键串行、且只在提示可能出现的时间窗内敲；提示比旧版假设出现得更早，
            # 所以从 20 秒起短间隔重试。磁盘开始增长即说明安装已启动，立刻停手，
            # 避免继续把字符打进安装器界面。
            for name, (vmx, _ip, _vm) in list(pending.items()):
                if fam.get(name) != "subiquity" or name in install_started:
                    continue
                elapsed = now - t_power.get(name, t_batch)
                for mark in confirm_marks:
                    if elapsed >= mark and mark not in confirmed.get(name, set()):
                        confirmed.setdefault(name, set()).add(mark)
                        # 只有确认画面已不是 GRUB 菜单/编辑器才敲 yes；
                        # 否则让 GRUB 自己超时启动，绝不把字符打进编辑器。
                        if _grub_screen(vmx) is not False:
                            job.log("  [%s] 仍在 GRUB 阶段，暂不发送确认按键（第 %d 秒）"
                                    % (name, mark), "warn")
                            break
                        vmops.type_text(vmx, "yes")
                        time.sleep(0.2)
                        vmops.type_text(vmx, "\n")
                        job.log("  [%s] 自动确认 autoinstall 提示（第 %d 秒）" % (name, mark), "info")
                        break

            # 每轮的端口探测、磁盘占用、Tools 检查彼此独立，并发跑完再统一更新状态
            probes = {}
            with cf.ThreadPoolExecutor(max_workers=max(1, min(8, len(pending)))) as ex:
                futs = {ex.submit(_probe, name, vmx, planned_ip, vm,
                                  now - t_power.get(name, t_batch)): name
                        for name, (vmx, planned_ip, vm) in list(pending.items())}
                for f in cf.as_completed(futs):
                    name = futs[f]
                    try:
                        probes[name] = f.result()
                    except Exception as e:  # noqa: BLE001
                        job.log("  [%s] 安装状态探测异常: %s" % (name, e), "warn")

            for name, (vmx, planned_ip, vm) in list(pending.items()):
                r = probes.get(name)
                if not r:
                    continue
                elapsed = now - t_power.get(name, t_batch)
                ip, how, ready, reported = r["ip"], r["how"], r["ready"], r["reported"]
                if r["disk"] > 200:
                    install_started.add(name)
                if ready:
                    # 端口探测路径要求连续两次探测都就绪（安装途中也可能短暂开端口）；
                    # 回报路径已由"装完首次启动 + SSH 可连"双重确认，无需复检。
                    if r["token"]:
                        hits[name] = 2
                    else:
                        hits[name] = hits.get(name, 0) + 1
                else:
                    hits[name] = 0

                # 进展信号：主磁盘实际占用 + 是否已回报 + 是否就绪。长时间不变就判定"卡住"，打印诊断
                sig = (r["disk"], reported, bool(ready))
                st = stall.setdefault(name, {"sig": sig, "since": time.time(), "warn": 0.0})
                if sig != st["sig"]:
                    st["sig"] = sig
                    st["since"] = time.time()
                    st["warn"] = 0.0

                if ready and hits.get(name, 0) >= 2:
                    done[name] = ip
                    secs = int(now - t_power.get(name, t_batch))
                    inst_secs[name] = secs
                    job.log("  [%s] 安装完成，IP = %s（%s），耗时 %s"
                            % (name, ip, how, _dur(secs)), "info")
                    job.target(name, "done", stage="安装完成（%s），IP %s" % (_dur(secs), ip))

                    def _mark(meta, _ip=ip, _secs=secs, _k=env.meta_key(vmx)):
                        if _k in meta:
                            if not meta[_k].get("ip"):
                                meta[_k]["ip"] = _ip
                                meta[_k].setdefault("ipMode", "dhcp")
                            meta[_k]["installSeconds"] = _secs
                            meta[_k]["installAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
                            meta[_k]["installed"] = True
                    env.update_meta(_mark)
                    pending.pop(name)
                    continue

                if ready:
                    job.target(name, "running", stage="复检就绪状态（%s）" % _dur(elapsed))
                elif reported:
                    job.target(name, "running", stage="系统已回报安装完成，等待 SSH（已 %s）" % _dur(elapsed))
                else:
                    job.target(name, "running", stage="等待安装（已 %s · 磁盘 %d MB）" % (_dur(elapsed), sig[0]))
                    idle = time.time() - st["since"]
                    if idle > 300 and time.time() - st["warn"] > 300:
                        st["warn"] = time.time()
                        job.log("  [%s] 已 %s 没有实际进展（磁盘 %d MB 未增长、未收到安装完成回报），开始诊断"
                                % (name, _dur(idle), sig[0]), "warn")
                        _diagnose(job, name, vmx, planned_ip)
            if pending:
                # 回报到达即唤醒，不再固定睡满 3 秒；超时上限与诊断节奏不变
                identity.wait_install_activity(3)
        for name in list(pending):
            vmx, planned_ip, vm = pending[name]
            tok = vm.get("installToken") or ""
            rep = (identity.get_install_report(tok) or {}) if tok else {}
            tail_txt = "，已收到回报但 SSH 未可连" if rep.get("status") == "received" else "，未收到安装完成回报"
            job.log("  [%s] 安装超时：%s 内未完成（最后磁盘占用 %d MB%s），已停止等待"
                    % (name, _dur(timeout), _disk_mb(vmx), tail_txt), "error")
            job.target(name, "error", stage="安装超时，未完成",
                       msg="可查看任务日志和控制台画面，或稍后刷新重试")
            job.result(name=name, ok=False, msg="安装超时")
        if not pending:
            job.set_stage("安装完成，收尾")

    elif spec.get("powerOn") and created:
        for v in created:
            if v["name"] in t_power:
                job.target(v["name"], "done", stage="已开机（未等待安装完成）")

    if spec.get("waitInstall") and created and not spec.get("unattended"):
        for v in created:
            job.target(v["name"], "waiting", stage="等待在控制台手动完成安装", msg="未启用无人值守")

    job.set_stage("收尾")
    total_secs = time.time() - t_batch
    tail = "，失败 %d 台" % (len(vms) - len(created)) if len(vms) != len(created) else ""
    if done:
        avg = sum(inst_secs.values()) / max(1, len(inst_secs)) if inst_secs else total_secs
        job.log("批量创建结束：成功 %d 台%s，总耗时 %s（%d 台安装完成，单台平均 %s）"
                % (len(created), tail, _dur(int(total_secs)), len(done), _dur(int(avg))))
    else:
        job.log("批量创建结束：成功 %d 台%s，总耗时 %s" % (len(created), tail, _dur(int(total_secs))))
    if job.targets and any(t["state"] == "error" for t in job.targets.values()):
        errs = [n for n, t in job.targets.items() if t["state"] == "error"]
        job.log("有 %d 台未成功：%s" % (len(errs), "、".join(errs)), "warn")


def _disk_mb(vmx):
    """虚拟机目录里所有 .vmdk 的实际占用（MB），用来判断安装是否有实质进展。"""
    folder = os.path.dirname(vmx)
    total = 0
    try:
        for fn in os.listdir(folder):
            if fn.lower().endswith(".vmdk"):
                try:
                    total += os.path.getsize(os.path.join(folder, fn))
                except OSError:
                    pass
    except OSError:
        pass
    return int(total / (1024 * 1024))


def _debian_menu_visible(vmx):
    """通过控制台画面判断 Debian 安装器的 GRUB 菜单是否已出现。

    Debian 13 UEFI 安装菜单：蓝绿底 + 中间一条浅灰高亮条 + 底部 Debian 漩涡 logo。
    采样三个相对坐标点即可稳定区分（固件 logo / 黑屏文字 / 安装器界面都不满足）。
    """
    pts = [(0.05, 0.5), (0.30, 0.375), (0.78, 0.62)]
    res = vmops.screen_pixels(vmx, pts, prefix="grubmenu")
    if not res:
        return False
    _w, _h, (p_bg, p_bar, p_logo) = res
    bg_ok = p_bg[2] > 60 and (p_bg[2] - p_bg[0]) > 20      # 蓝绿背景
    bar_ok = min(p_bar) > 140                               # 高亮条浅灰
    logo_ok = p_logo[2] > 90 and p_logo[2] >= p_logo[0]    # 右下角蓝色漩涡
    return bg_ok and bar_ok and logo_ok


def _grub_screen(vmx):
    """判断当前画面是否仍是 GRUB 菜单/编辑器。

    自动确认 autoinstall 提示必须避开 GRUB 阶段：字符串 "yes" 里的 e 会让 GRUB
    菜单进入编辑模式，把按键全打进编辑器，安装器再也不会启动。GRUB 菜单是蓝底，
    编辑器有清晰的白色矩形边框；subiquity 的确认提示是黑底白字、无边框。
    返回 True/False；拿不到画面时返回 None（调用方应保守跳过）。
    """
    pts = [(0.05, 0.5), (0.20, 0.45), (0.80, 0.45), (0.50, 0.28), (0.50, 0.62)]
    res = vmops.screen_pixels(vmx, pts, prefix="grubchk")
    if not res:
        return None
    _w, _h, (bg, left, right, top, bottom) = res
    blue = bg[2] > 60 and (bg[2] - bg[0]) > 20
    border = sum(1 for p in (left, right, top, bottom) if min(p) > 120) >= 2
    return blue or border


def _inject_debian_boot(job, name, vmx, token, timeout=240):
    """等待 Debian 的 GRUB 菜单出现，切到命令行，输入带 preseed/url 的引导命令并启动。

    为什么要在 GRUB 里敲命令：Debian 安装器不像 Anaconda 那样自动读 OEMDRV 卷，
    preseed 只能通过内核参数 preseed/url=... 传入；ISO 本身不能改，所以开机时注入。
    """
    nets = env.read_vmnet_conf()
    nat_key = next((k for k, v in nets.items() if v.get("type") == "nat"), "vmnet8")
    nat = nets.get(nat_key) or {}
    # 实测结论（在已装好的 NAT 客户机里 curl 验证）：宿主机虚拟网卡地址 hostIp
    # 的 58888/58889 均可达，VMware NAT 网关地址 gateway 反而不通。
    # 两者都从使用者本机的 vmnetdhcp.conf 动态读取，不写死任何网段。
    # 主服务/回调监听需绑 0.0.0.0 且放通入站规则。
    host = nat.get("hostIp") or nat.get("gateway")
    if not host:
        raise RuntimeError("未读取到 NAT 宿主机地址，请检查 VMware 虚拟网络配置 / "
                           "NAT host address not found; check the VMware virtual network config")
    port = int(env.settings().get("httpPort") or 58888)
    url = "http://%s:%d/install/preseed/%s" % (host, port, token)
    t0 = time.time()
    seen = 0
    while time.time() - t0 < timeout:
        try:
            if _debian_menu_visible(vmx):
                seen += 1
                if seen >= 2:
                    break
            else:
                seen = 0
        except Exception:  # noqa: BLE001
            seen = 0
        time.sleep(2.5)
    else:
        job.log("  [%s] %s 内未检测到 Debian 安装菜单，未能注入 preseed 引导参数（虚拟机停在菜单）"
                % (name, _dur(int(timeout))), "error")
        job.target(name, "running", stage="未检测到安装菜单，preseed 未注入",
                   msg="可在控制台手动按回车进入安装")
        return
    try:
        from . import rfb
        info = vmops.vnc_info(vmx)
        if not info.get("enabled") or not info.get("port"):
            job.log("  [%s] 未开启实时画面，无法注入引导参数" % name, "error")
            return
        pw = info.get("password") or env.settings().get("vncPassword") or "vmconsole"
        cli = rfb.VncClient(int(info["port"]), pw)
        time.sleep(0.5)
        cli.tap(ord("c"))            # 切到 GRUB 命令行
        time.sleep(1.2)
        cmds = [
            "insmod part_gpt",
            "insmod part_msdos",
            "insmod iso9660",
            "search --file /install.amd/vmlinuz --set root",
            "linux /install.amd/vmlinuz auto=true priority=critical preseed/url=%s" % url,
            "initrd /install.amd/initrd.gz",
            "boot",
        ]
        for c in cmds:
            cli.type_text(c, delay=0.035)
            time.sleep(0.12)
            cli.tap(0xFF0D)
            time.sleep(0.5)
        try:
            cli.close()
        except Exception:  # noqa: BLE001
            pass
        job.log("  [%s] 已向 Debian 安装器注入 preseed 引导参数（%s）" % (name, url), "info")
        job.target(name, "running", stage="已注入 preseed 引导参数，等待安装")
        env.log_event("[%s] Debian 引导参数注入: %s" % (name, url))
    except Exception as e:  # noqa: BLE001
        job.log("  [%s] 注入 Debian 引导参数失败: %s" % (name, e), "error")
        env.log_event("[%s] Debian 引导参数注入失败: %s" % (name, e))


def _skip_boot_thread(job, name, vmx, plan):
    """开机后自动跳过安装盘的 GRUB 60 秒等待 / 光盘自检（失败不影响安装）。"""
    try:
        time.sleep(0.5)
        ok, msg = vmops.skip_boot_menu(vmx, plan, timeout=30)
        if ok:
            job.log("  [%s] 已自动选择启动项「%s」并回车（跳过菜单等待）" % (name, msg), "info")
        else:
            job.log("  [%s] 自动选择启动项未生效（%s），将等默认 60 秒超时后继续安装" % (name, msg), "warn")
    except Exception as e:  # noqa: BLE001
        job.log("  [%s] 自动选择启动项异常（不影响安装）: %s" % (name, e), "warn")


def _diagnose(job, name, vmx, planned_ip):
    """安装长时间无进展时的现场诊断：虚拟机状态、磁盘、端口、控制台画面。"""
    try:
        running = vmops.running_paths()
        state = vmops.vm_state(vmx, running)
        info = []
        info.append("虚拟机状态=%s" % state)
        info.append("磁盘=%dMB" % _disk_mb(vmx))
        ip = planned_ip or vmops.guest_ip(vmx, wait=False) or ""
        if ip:
            reach = vmops.tcp_open(ip, 22, timeout=2)
            info.append("IP=%s 22端口=%s" % (ip, "通" if reach else "不通"))
        else:
            info.append("未拿到 IP")
        tools = vmops.check_tools(vmx) if state == "running" else "n/a"
        info.append("Tools=%s" % tools)
        try:
            png, err = vmops.screenshot(vmx) if state == "running" else (None, "未运行")
            if png:
                info.append("控制台截图=%s" % png)
            elif err:
                info.append("截图失败=%s" % err)
        except Exception as e:  # noqa: BLE001
            info.append("截图异常=%s" % e)
        job.log("  [%s] 诊断: %s" % (name, "；".join(info)), "warn")
        env.log_event("[%s] 安装无进展诊断: %s" % (name, "；".join(info)))
    except Exception as e:  # noqa: BLE001
        job.log("  [%s] 诊断执行失败: %s" % (name, e), "warn")


# ---------------- 批量操作 ----------------
def batch_power(job, vms, action, **kw):
    job.total = len(vms)
    labels = {"on": "开机", "off": "关机", "forceoff": "强制关机", "suspend": "挂起", "reset": "重启"}
    label = labels.get(action, action)
    job.set_stage("批量" + label)
    job.log("批量%s %d 台" % (label, len(vms)))
    conc = int(kw.get("concurrency") or 6)
    for v in vms:
        job.target(v["name"], "waiting", stage="等待执行")

    def work(v):
        vmx = v["vmx"]
        job.target(v["name"], "running", stage="正在" + label)
        if action == "on":
            return vmops.power_on(vmx, gui=kw.get("gui", False))
        if action == "off":
            # 无 Tools 在线时 soft stop 必然等满 25s 超时才降级断电（约 30s/台）。
            # 先做一次短超时探测，收不到 Tools 就直接断电，避免无谓等待。
            if vmops.check_tools(vmx, timeout=6) != "running":
                job.log("  [%s] VMware Tools 不在线，跳过软关机，直接强制断电" % v["name"], "warn")
                job.target(v["name"], "running", stage="Tools 不在线 · 直接断电")
                ok, msg = vmops.power_off(vmx, force=True)
                return ok, ("[Tools 不在线，已直接断电] " + msg) if ok else msg
            return vmops.power_off(vmx)
        if action == "forceoff":
            return vmops.power_off(vmx, force=True)
        if action == "suspend":
            return vmops.suspend(vmx)
        if action == "reset":
            return vmops.reset(vmx)
        return False, "未知操作"

    n = 0
    with cf.ThreadPoolExecutor(max_workers=max(1, conc)) as ex:
        futs = {ex.submit(work, v): v for v in vms}
        for f in cf.as_completed(futs):
            v = futs[f]
            try:
                ok, msg = f.result()
            except Exception as e:  # noqa: BLE001
                ok, msg = False, "异常: %s" % e
            n += 1
            job.progress(n)
            downgraded = ok and any(k in (msg or "") for k in
                                    ("[soft 超时，已强制断电]", "[降级强制断电]", "[Tools 不在线，已直接断电]"))
            if downgraded:
                job.log("  [%s] 本次为强制断电，未执行客户机正常关机流程" % v["name"], "warn")
            job.log("[%s] %s %s" % (v["name"], label, "成功" if ok else "失败: " + msg),
                    "warn" if downgraded else ("info" if ok else "error"))
            stage = ("%s成功（强制断电）" % label) if downgraded else (("%s成功" % label) if ok else ("%s失败" % label))
            job.target(v["name"], "done" if ok else "error", stage=stage,
                       msg=(msg or "").strip()[:300])
            job.result(name=v["name"], id=v["id"], ok=ok, msg=msg)
    okn = sum(1 for r in job.results if r.get("ok"))
    job.log("完成：成功 %d / %d" % (okn, len(vms)))


def batch_snapshot(job, vms, name):
    job.total = len(vms)
    job.set_stage("创建快照 %s" % name)
    job.log("批量快照（名称：%s），共 %d 台" % (name, len(vms)))
    for v in vms:
        job.target(v["name"], "waiting", stage="等待创建快照")

    def work(v):
        job.target(v["name"], "running", stage="正在创建快照")
        return vmops.snapshot(v["vmx"], name)

    n = 0
    with cf.ThreadPoolExecutor(max_workers=2) as ex:
        futs = {ex.submit(work, v): v for v in vms}
        for f in cf.as_completed(futs):
            v = futs[f]
            try:
                ok, msg = f.result()
            except Exception as e:  # noqa: BLE001
                ok, msg = False, "异常: %s" % e
            n += 1
            job.progress(n)
            job.log("[%s] %s" % (v["name"], "快照完成" if ok else "快照失败: " + msg), "info" if ok else "error")
            job.target(v["name"], "done" if ok else "error",
                       stage=("快照 %s 已创建" % name) if ok else "快照失败", msg=(msg or "")[:300])
            job.result(name=v["name"], id=v["id"], ok=ok, msg=msg)


def batch_delete(job, vms, concurrency=5):
    """并发删除 + 共享配置集中写。

    串行版本的耗时构成（20 台约 2 分 30 秒）：
    - SHFileOperationW 移入回收站是同步阻塞调用，单台数秒；
    - 每台各跑一次 `vmrun list` 探测运行状态（约 0.6s）；
    - 每台各写一次 inventory.vmls / vms.json，各调用一次 remove_reservation
      （内部 net stop/start VMnetDHCP + 1s sleep）。
    这里改成：一次运行态快照 + 最多 6 并发移入回收站 + 三个共享文件各写一次。
    """
    conc = max(1, min(6, int(concurrency or 5)))
    job.total = len(vms)
    job.set_stage("删除虚拟机")
    job.log("批量删除 %d 台（移入回收站，%d 并发）" % (len(vms), conc))
    for v in vms:
        job.target(v["name"], "waiting", stage="等待删除")

    running = vmops.running_paths(force=True)

    def work(v):
        job.target(v["name"], "running", stage="移入回收站")
        return vmops.delete_vm(v["vmx"], to_recycle=True, running=running,
                               purge_meta=False, unregister=False)

    done, n = [], 0
    with cf.ThreadPoolExecutor(max_workers=conc) as ex:
        futs = {ex.submit(work, v): v for v in vms}
        for f in cf.as_completed(futs):
            v = futs[f]
            try:
                ok, msg = f.result()
            except Exception as e:  # noqa: BLE001
                ok, msg = False, "异常: %s" % e
            n += 1
            job.progress(n)
            job.log("[%s] %s" % (v["name"], msg), "info" if ok else "error")
            job.target(v["name"], "done" if ok else "error",
                       stage="已删除" if ok else "删除失败", msg=(msg or "")[:300])
            job.result(name=v["name"], id=v["id"], ok=ok, msg=msg)
            if ok:
                done.append(v)

    # 共享文件集中一次写，避免并发互相覆盖，也避免 N 次 DHCP 服务重启
    if done:
        keys = [env.meta_key(v["vmx"]) for v in done]

        def _purge(meta):
            for k in keys:
                meta.pop(k, None)

        env.update_meta(_purge)
        inv = env.unregister_from_inventory_many([v["vmx"] for v in done])
        ok2, msg2 = netconf.remove_reservations_bulk(
            [v.get("mac") for v in done], [v.get("ip") for v in done])
        job.log("清理配置：元数据 %d 条、inventory %d 条；%s" % (len(done), inv, msg2),
                "info" if ok2 else "warn")
    vmops.running_paths(force=True)
    okn = len(done)
    job.log("完成：成功 %d / %d" % (okn, len(vms)))
