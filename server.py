"""VMForge Studio —— 本地 VMware Workstation 虚拟机管理器（HTTP 服务 + 图形界面）

启动：python server.py  [--port 58888] [--open] [--reset-password 新密码]
"""
import concurrent.futures as cf
import hashlib
import json
import mimetypes
import os
import re
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import auth, env, identity, netconf, provision, reset, unattend, vmops, wsproxy  # noqa: E402
from core.jobs import jobs  # noqa: E402

APP_TITLE = "VMForge Studio"
APP_VERSION = "2.0.0"
MAX_BODY = 2 * 1024 * 1024

# 免登录访问的路径
PUBLIC_PATHS = ("/login", "/api/login", "/api/login_hint")


def _vms():
    return vmops.list_vms()


def _by_ids(ids):
    index = {v["id"]: v for v in _vms()}
    return [index[i] for i in ids if i in index]


def api_state(handler, body):
    s = env.settings()
    health = env.path_health()
    isos = env.scan_isos()
    return {
        "app": APP_TITLE,
        "version": APP_VERSION,
        "user": getattr(handler, "user", None),
        "workstation": env.WS,
        "tools": {
            "vmrun": os.path.isfile(env.VMRUN or ""),
            "vmcli": os.path.isfile(env.VMCLI or ""),
            "vdisk": os.path.isfile(env.VDISK or ""),
            "mkisofs": os.path.isfile(env.MKISOFS or ""),
        },
        "settings": s,
        "pathHealth": health,
        "setupDone": bool(s.get("setupDone")),
        "vms": _vms(),
        "isos": isos,
        "isoMissing": env.iso_missing_dirs(),
        "nets": env.net_summary(),
        "envIssues": env.env_issues(isos=isos, health=health),
        "jobs": [j.id for j in sorted(jobs.jobs.values(), key=lambda x: x.started, reverse=True)[:10]],
        "serverTime": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


# ---------------- 登录 / 会话 ----------------
def api_login_hint(handler, body):
    return {"defaultPassword": auth.is_default_password(auth.DEFAULT_USER),
            "app": APP_TITLE, "version": APP_VERSION}


def api_login(handler, body):
    ip = handler.client_address[0] if handler.client_address else ""
    username = (body or {}).get("username") or ""
    password = (body or {}).get("password") or ""
    ok, res = auth.login(username, password, ip)
    if not ok:
        return {"error": res}
    token = res
    max_age = auth.SESSION_TTL if (body or {}).get("remember", True) else None
    handler._set_cookie = (token, max_age)
    return {"ok": True, "token": token, "user": username.strip(),
            "defaultPassword": auth.is_default_password(username.strip()),
            "app": APP_TITLE, "version": APP_VERSION}


def api_logout(handler, body):
    token = handler._cookie(auth.COOKIE_NAME) or (body or {}).get("token")
    auth.destroy_session(token)
    handler._clear_cookie = True
    return {"ok": True}


def api_me(handler, body):
    u = getattr(handler, "user", None)
    return {"ok": True, "user": u, "defaultPassword": auth.is_default_password(u or ""),
            "app": APP_TITLE, "version": APP_VERSION}


def api_auth_password(handler, body):
    u = getattr(handler, "user", None)
    if not u:
        return {"error": "未登录"}
    ok, msg = auth.change_password(u, (body or {}).get("oldPassword") or "",
                                   (body or {}).get("newPassword") or "")
    if ok:
        # 改密后让旧会话全部失效（强制重新登录）
        handler._clear_cookie = True
    return {"ok": ok, "msg": msg, "error": None if ok else msg}


def api_setup(handler, body):
    """首次配置向导：探测推荐路径 / 保存路径配置并标记完成。"""
    body = body or {}
    if body.get("action") == "detect" or not body:
        s = env.settings()
        return {
            "workstation": env.detect_workstation(),
            "vmDir": env.detect_vm_dir(),
            "isoDirs": env.detect_iso_dirs(),
            "current": {
                "vmwareDir": s.get("vmwareDir", ""),
                "vmRoots": s.get("vmRoots", []),
                "isoDirs": s.get("isoDirs", []),
            },
            "health": env.path_health(),
        }
    patch = {}
    if "vmwareDir" in body:
        patch["vmwareDir"] = (body.get("vmwareDir") or "").strip()
    if "vmRoots" in body:
        patch["vmRoots"] = body.get("vmRoots") or []
    if "isoDirs" in body:
        patch["isoDirs"] = body.get("isoDirs") or []
    if body.get("finish"):
        patch["setupDone"] = True
    saved = env.save_settings(patch)
    if "vmwareDir" in patch or body.get("refreshTools"):
        env.refresh_tools()
    env.scan_isos(force=True)
    return {"ok": True, "settings": saved, "health": env.path_health(),
            "workstation": env.WS}


def api_create(handler, body):
    body = body or {}
    # 创建前先把 IP 校验一遍：被占用的地址直接拒绝并报出是谁占的，别等到任务里再失败
    if body.get("ipMode") == "static":
        net = provision.net_info(body.get("netType", "nat"), body.get("vmnet"))
        count = int(body.get("count") or 1)
        ips, err, _notes = provision.parse_ip_range(
            body.get("ipRange") or body.get("ipStart"), count, net)
        if err:
            return {"error": err}
    job = jobs.create("批量创建虚拟机")
    jobs.run(job, provision.create_batch, body)
    return {"job": job.id}


def api_power(handler, body):
    ids = body.get("ids") or []
    action = body.get("action")
    vms = _by_ids(ids)
    if not vms:
        return {"error": "未选中虚拟机"}
    if action not in ("on", "off", "forceoff", "suspend", "reset"):
        return {"error": "不支持的操作: %s" % action}
    job = jobs.create("批量%s（%d 台）" % ({"on": "开机", "off": "关机", "forceoff": "强制关机",
                                          "suspend": "挂起", "reset": "重启"}[action], len(vms)))
    jobs.run(job, provision.batch_power, vms, action, gui=bool(body.get("gui")))
    return {"job": job.id}


def api_snapshot(handler, body):
    action = body.get("op") or "create"
    if action == "create":
        vms = _by_ids(body.get("ids") or [])
        if not vms:
            return {"error": "未选中虚拟机"}
        name = body.get("name") or time.strftime("snap-%Y%m%d-%H%M%S")
        job = jobs.create("批量快照（%d 台）" % len(vms))
        jobs.run(job, provision.batch_snapshot, vms, name)
        return {"job": job.id, "name": name}
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    if action == "list":
        return {"snapshots": [{"name": n, "current": n.startswith("*") or n.endswith("(current)")}
                              for n in vmops.snapshots(vm["vmx"])]}
    if action == "revert":
        ok, msg = vmops.revert(vm["vmx"], body.get("name"))
        return {"ok": ok, "msg": msg}
    if action == "delete":
        ok, msg = vmops.delete_snapshot(vm["vmx"], body.get("name"))
        return {"ok": ok, "msg": msg}
    return {"error": "未知快照操作"}


def api_vm_update(handler, body):
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    patch = body.get("patch") or {}
    key = env.meta_key(vm["vmx"])
    changes = []
    if "ip" in patch or "ipMode" in patch:
        ip = (patch.get("ip") or "").strip()

        def _set_ip(meta, _ip=ip):
            m = meta.setdefault(key, {})
            m["ip"] = _ip
            m["ipMode"] = patch.get("ipMode") or ("static" if _ip else "dhcp")
        env.update_meta(_set_ip)
        if ip:
            net = provision.net_info(patch.get("netType") or vm["netType"])
            ok, msg = netconf.add_reservations(net["vmnet"],
                                               [{"name": vm["name"], "mac": vm["mac"], "ip": ip}])
            changes.append(msg if ok else "IP 绑定失败: " + msg)
        else:
            netconf.remove_reservation(vm["netType"], mac=vm["mac"])
    if "note" in patch or "guestUser" in patch:
        def _set_extra(meta):
            m = meta.setdefault(key, {})
            if "note" in patch:
                m["note"] = patch["note"]
            if "guestUser" in patch:
                m["guestUser"] = patch["guestUser"]
        env.update_meta(_set_extra)
    hw = {k: patch[k] for k in ("cpu", "memMB", "iso", "netType", "mac", "firmware") if k in patch}
    if hw:
        ok, msg = vmops.update_vmx(vm["vmx"], hw)
        changes.append(msg)
        if not ok:
            return {"error": msg}
    return {"ok": True, "msg": "；".join([c for c in changes if c]) or "已保存"}


def api_vm_expand(handler, body):
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    ok, msg = vmops.expand_disk(vm["vmx"], int(body.get("gb") or 0), body.get("key"))
    return {"ok": ok, "msg": msg}


def _wait_identity(token, timeout=240, cancel=None):
    """等克隆机首次启动把身份报告回调回来（回报到达即醒，不再固定 4 秒轮询）。"""
    return identity.wait_identity_report(token, timeout=timeout, cancel=cancel)


def api_vm_clone(handler, body):
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    job = jobs.create("克隆 %s" % vm["name"], kind="clone")

    def work(job):
        count = int(body.get("count") or 1)
        prefix = (body.get("namePrefix") or (vm["name"] + "-clone")).strip()
        start = int(body.get("startIndex") or 1)
        linked = bool(body.get("linked"))
        roots = env.settings().get("vmRoots") or [env.VM_ROOT]
        root = body.get("dir") or (roots[0] if roots else env.VM_ROOT)
        do_identity = bool(body.get("identity", True))
        want_power = bool(body.get("powerOn", True))
        ip_range = (body.get("ipRange") or "").strip()
        net = provision.net_info(vm.get("netType") or "nat")
        static = bool(ip_range)
        ips_for = []
        if static:
            ips_for, err, notes = provision.parse_ip_range(ip_range, count, net)
            for n in notes:
                job.log(n, "warn")
            if err:
                job.log(err, "error")
                job.finish("error", error=err)
                return
            job.log("新 IP 规划: %s" % ", ".join(ips_for))

        names = [prefix if count == 1 else "%s-%d" % (prefix, start + i) for i in range(count)]
        job.total = count
        report_url = identity.report_url_for(net)
        conc = max(1, min(6, int(body.get("concurrency") or 3)))
        ident_timeout = int(body.get("identityTimeout") or 240)
        job.set_stage("完整克隆" if not linked else "链接克隆")
        job.log("以 %s 为模板，%s克隆 %d 台%s（并发 %d）"
                % (vm["name"], "链接" if linked else "完整", count,
                   "，克隆后执行系统身份初始化" if do_identity else "", conc))
        if linked:
            snaps = vmops.snapshots(vm["vmx"])
            if not snaps:
                job.log("链接克隆需要源虚拟机先有快照；已自动创建快照 base", "warn")
                ok, msg = vmops.snapshot(vm["vmx"], "base")
                if not ok:
                    job.log("创建快照失败: " + msg, "error")
                    job.finish("error", error="创建快照失败: " + msg)
                    return

        for name in names:
            job.target(name, "waiting", stage="等待克隆")

        # vmrun clone 要求源机处于关机状态。运行中的模板先自动关机，
        # 克隆阶段结束后按原状态恢复；否则批量克隆会直接失败或长时间挂起。
        was_running = vm.get("state") == "running"
        if was_running:
            job.log("模板 %s 正在运行，先自动关机以满足 vmrun clone 的前置条件" % vm["name"])
            if vmops.check_tools(vm["vmx"], timeout=6) != "running":
                okp, msgp = vmops.power_off(vm["vmx"], force=True)
            else:
                okp, msgp = vmops.power_off(vm["vmx"])
            if not okp:
                job.log("模板关机失败: %s" % msgp, "error")
                job.finish("error", error="模板关机失败: " + str(msgp))
                return

        # 阶段 1：并发克隆 + 改 vmx + 登记 + 身份 seed。共享文件（inventory / meta）
        # 已在 env 层加锁；DHCP 绑定集中到阶段 1 之后一次写入，避免每台重启一次服务。
        def prepare(i, name):
            job.target(name, "running", stage=("链接" if linked else "完整") + "克隆中")
            dest = os.path.join(root, name, name + ".vmx")
            if os.path.exists(dest):
                job.log("[%s] 已存在，跳过" % name, "warn")
                job.target(name, "error", stage="目标目录已存在", msg="跳过")
                return None
            ok, msg = vmops.clone_vm(vm["vmx"], dest, linked=linked)
            if not ok:
                job.log("[%s] 克隆失败: %s" % (name, msg), "error")
                job.target(name, "error", stage="克隆失败", msg=msg)
                return None
            try:
                vmops.update_vmx(dest, {"displayName": name})
            except Exception:  # noqa: BLE001
                pass
            env.register_in_inventory(dest, name)
            job.log("[%s] 克隆完成，已重新生成 MAC / UUID（实时画面端口开机时按需分配）" % name)

            def _clone_meta(meta, _dest=dest, _name=name):
                meta[env.meta_key(_dest)] = {
                    "ip": "", "ipMode": "dhcp", "guestUser": vm.get("guestUser"),
                    "createdAt": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "template": "clone-of:" + vm["name"], "note": "",
                }
            env.update_meta(_clone_meta)

            token = None
            ip = ips_for[i] if static else ""
            new_mac = vmops.read_vmx(dest).get("ethernet0.address", "")
            if do_identity:
                job.target(name, "running", stage="写入身份 seed")
                try:
                    vmops.eject_install_media(dest)
                except Exception:  # noqa: BLE001
                    pass
                cidr = "%s/%d" % (ip, net["prefix"]) if ip else ""
                token = identity.new_token()
                iso, err = identity.build_identity_seed(
                    token, name, mac=new_mac, ip=ip, cidr=cidr, netmask=net["mask"],
                    gateway=net["gateway"], dns=env.settings().get("dnsServers", ""),
                    report_url=report_url)
                if not iso:
                    job.log("[%s] %s" % (name, err), "error")
                    job.target(name, "error", stage="身份 seed 生成失败", msg=err)
                    return None
                vmops.attach_cdrom(dest, iso)
                identity.register_pending(token, name, dest)
                job.log("[%s] 身份初始化介质已挂载（主机名 %s%s）"
                        % (name, name, "，IP " + ip if ip else ""))
            return {"i": i, "name": name, "dest": dest, "token": token,
                    "ip": ip, "new_mac": new_mac}

        prepared, n = [], 0
        with cf.ThreadPoolExecutor(max_workers=conc) as ex:
            futs = {ex.submit(prepare, i, name): name for i, name in enumerate(names)}
            for f in cf.as_completed(futs):
                name = futs[f]
                try:
                    rec = f.result()
                except Exception as e:  # noqa: BLE001
                    rec = None
                    job.log("[%s] 克隆异常: %s" % (name, e), "error")
                    job.target(name, "error", stage="克隆异常", msg=str(e))
                n += 1
                job.progress(n)
                if rec:
                    prepared.append(rec)
                else:
                    job.result(name=name, ok=False, msg="克隆或身份 seed 失败")
        prepared.sort(key=lambda r: r["i"])

        if was_running:
            try:
                okr, msgr = vmops.power_on(vm["vmx"])
                job.log("模板 %s 已恢复开机" % vm["name"] if okr
                        else "模板恢复开机失败: %s" % msgr, "info" if okr else "warn")
            except Exception as e:  # noqa: BLE001
                job.log("模板恢复开机异常: %s" % e, "warn")

        if static and prepared:
            items = [{"name": r["name"], "mac": r["new_mac"], "ip": r["ip"]}
                     for r in prepared if r["ip"]]
            if items:
                okr, msg_r = netconf.add_reservations(net["vmnet"], items)
                job.log("静态 IP 绑定 %d 条: %s" % (len(items), msg_r), "info" if okr else "warn")

                def _set_ips(meta, _rs=prepared):
                    for r in _rs:
                        if not r["ip"]:
                            continue
                        m = meta.setdefault(env.meta_key(r["dest"]), {})
                        m["ip"] = r["ip"]
                        m["ipMode"] = "static"
                env.update_meta(_set_ips)

        # 阶段 2：并发开机（共享一次运行态刷新）
        powered = []
        if want_power and prepared:
            job.set_stage("开机")
            with cf.ThreadPoolExecutor(max_workers=conc) as ex:
                futs = {ex.submit(vmops.power_on, r["dest"], False, 0, False): r
                        for r in prepared}
                for f in cf.as_completed(futs):
                    r = futs[f]
                    try:
                        okp, msgp = f.result()
                    except Exception as e:  # noqa: BLE001
                        okp, msgp = False, "异常: %s" % e
                    if okp:
                        powered.append(r)
                    else:
                        job.log("[%s] 启动失败: %s" % (r["name"], msgp), "error")
                        job.target(r["name"], "error", stage="启动失败", msg=msgp)
                        job.result(name=r["name"], ok=False, msg=msgp)
            vmops.running_paths(force=True)

        if not want_power:
            for r in prepared:
                job.target(r["name"], "done", stage="克隆完成（未开机）")
                job.result(name=r["name"], ok=True, msg="克隆完成")

        # 阶段 3：并发等待首次启动身份回报；事件唤醒，不再每台串行等 4 秒轮询
        if do_identity and powered:
            waiting = [r for r in powered if r["token"]]
            job.set_stage("等待克隆机首次启动完成身份初始化")

            def wait_ident(r):
                job.target(r["name"], "running",
                           stage="等待首次启动应用身份（最长 %d 秒）" % ident_timeout)
                return r, identity.wait_identity_report(r["token"], timeout=ident_timeout)

            with cf.ThreadPoolExecutor(max_workers=max(1, min(8, len(waiting)))) as ex:
                futs = [ex.submit(wait_ident, r) for r in waiting]
                for f in cf.as_completed(futs):
                    try:
                        r, rep = f.result()
                    except Exception as e:  # noqa: BLE001
                        job.log("等待身份回报异常: %s" % e, "error")
                        continue
                    name, token = r["name"], r["token"]
                    if not rep:
                        job.log("[%s] 等待身份回调超时：首次启动可能未完成或网络未起来" % name, "warn")
                        job.target(name, "error", stage="身份初始化未确认",
                                   msg="未收到首次启动回调，可稍后查报告或进控制台查看 /var/log/vmforge-identity.log")
                        job.result(name=name, ok=False, msg="身份初始化未确认")
                        continue
                    ev = identity.evaluate(rep)
                    bad = [it for it in ev["items"] if not it["ok"] and it["name"] in
                           ("hostname", "machine-id", "SSH Host Keys")]
                    detail = "；".join("%s=%s" % (it["name"], "OK" if it["ok"] else it["detail"])
                                       for it in ev["items"])
                    job.log("[%s] 身份初始化报告：%s" % (name, detail))
                    if bad:
                        job.target(name, "error", stage="身份初始化校验未通过",
                                   msg="；".join(x["name"] for x in bad))
                    else:
                        job.target(name, "done", stage="克隆完成 · 身份已初始化",
                                   msg=rep.get("ip", "").strip())
                        def _inst(meta, _k=env.meta_key(r["dest"]), _token=token):
                            if _k in meta:
                                meta[_k]["installed"] = True
                                meta[_k]["identityAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
                                meta[_k]["identityToken"] = _token
                        env.update_meta(_inst)
                    job.result(name=name, ok=True, msg="克隆完成")
        elif powered:
            for r in powered:
                job.target(r["name"], "done", stage="克隆完成")
                job.result(name=r["name"], ok=True, msg="克隆完成")

        done = len(powered) if want_power else len(prepared)
        job.log("克隆结束：成功 %d 台" % done)

    jobs.run(job, work)
    return {"job": job.id}


def api_identity(handler, body):
    token = (body or {}).get("token") or handler.query.get("token", [""])[0]
    r = identity.get_report(token) if token else None
    if not r:
        return {"status": "waiting", "items": []}
    return identity.evaluate(r)


def api_identity_report(handler, body):
    fields = body or {}
    ok, msg = identity.accept_report(fields)
    return {"ok": ok, "msg": msg}


def api_install_report(handler, body):
    """全新安装的系统首次启动后回报安装完成（客户机匿名 POST）。"""
    ok, msg = identity.accept_install_report(body or {})
    return {"ok": ok, "msg": msg}


def api_exec_report(handler, body):
    """guest 内合并脚本执行完后的输出回报（供单台操作快速通道使用）。"""
    ok, msg = identity.accept_exec_report(body or {})
    return {"ok": ok, "msg": msg}


def api_probe_report(handler, body):
    """客户机把实测的 hostname / machine-id / SSH 指纹 / IP / 系统版本回报到宿主机。

    这是测试与交付验收用的轻量端点，只写 data/probe_reports.json，不改动虚拟机。
    """
    fields = body or {}
    name = (fields.get("host") or "").strip()[:80]
    if not name:
        return {"ok": False, "msg": "missing host"}
    fp = os.path.join(env.DATA_DIR, "probe_reports.json")
    try:
        with open(fp, "r", encoding="utf-8") as f:
            all_reports = json.load(f)
    except Exception:  # noqa: BLE001
        all_reports = {}
    rec = {k: str(v)[:2000] for k, v in fields.items()}
    rec["receivedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
    all_reports[name] = rec
    try:
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(all_reports, f, ensure_ascii=False, indent=1)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "msg": str(e)}
    env.log_event("系统验收上报: %s" % name)
    return {"ok": True, "host": name}


def api_vm_rename(handler, body):
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    ok, msg = vmops.rename_vm(vm["vmx"], (body.get("name") or "").strip())
    return {"ok": ok, "msg": msg}


def api_vm_folder(handler, body):
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    ok, msg = vmops.open_folder(vm["vmx"])
    return {"ok": ok, "msg": msg}


def _os_of(v):
    """从创建时记录的镜像判断系统，取不到就退回 vmx 里的 guestOS。"""
    tpl = v.get("template") or ""
    if tpl:
        try:
            det = unattend.detect_iso(tpl)
            if det.get("product") and det["product"] != "other":
                return det["distro"]
        except Exception:  # noqa: BLE001
            pass
    os_name = (v.get("os") or "").lower()
    for key, label in (("ubuntu", "Ubuntu Server"), ("debian", "Debian"),
                       ("windows", "Windows"), ("rhel", "RHEL 系")):
        if key in os_name:
            return label
    return os_name or "未知"


def api_vm_user(handler, body):
    """批量建普通用户 / 批量给普通用户授免密 sudo。

    两边都要求：虚拟机开机 + 所选机器系统一致（不同发行版的建用户/密码策略不一样）。
    """
    vms = _by_ids(body.get("ids") or [])
    if not vms:
        return {"error": "未选中虚拟机"}
    op = body.get("op") or "add"
    username = (body.get("username") or env.settings().get("addUserName") or "test").strip()
    user_password = body.get("password") or env.settings().get("addUserPassword") or "qwe123"
    if not username:
        return {"error": "请填写用户名"}

    # 系统一致性校验：镜像不同就拒绝，避免在异构机器上执行错的用户管理命令
    groups = {}
    for v in vms:
        groups.setdefault(_os_of(v), []).append(v["name"])
    if len(groups) > 1:
        detail = "；".join("%s：%s" % (k, "、".join(n)) for k, n in groups.items())
        return {"error": "所选虚拟机系统不一致，请只选同一系统的机器。当前选中 " + detail}

    label = "批量建普通用户" if op == "add" else "批量授免密 sudo"
    job = jobs.create("%s %s（%d 台）" % (label, username, len(vms)))
    guest_user = env.settings()["guestUser"]
    guest_pwd = env.settings()["guestPassword"]

    def work(job):
        import concurrent.futures as cf

        job.total = len(vms)
        n = 0
        for v in vms:
            job.target(v["name"], "waiting", stage="等待执行")

        def one(v):
            job.target(v["name"], "running", stage="正在建用户" if op == "add" else "正在写 sudoers")
            if v.get("state") != "running":
                return False, "虚拟机未开机（当前 %s），建用户需要先开机" % v.get("state")
            if op == "add":
                return vmops.add_user(v["vmx"], username, user_password, guest_user, guest_pwd)
            return vmops.grant_user_sudo(v["vmx"], username, guest_user, guest_pwd)

        with cf.ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(one, v): v for v in vms}
            for f in cf.as_completed(futs):
                v = futs[f]
                try:
                    ok, msg = f.result()
                except Exception as e:  # noqa: BLE001
                    ok, msg = False, "异常: %s" % e
                n += 1
                job.progress(n)
                job.log("[%s] %s" % (v["name"], msg if ok else "失败：" + str(msg).strip()[:400]),
                        "info" if ok else "error")
                job.target(v["name"], "done" if ok else "error",
                           stage=("完成" if ok else "失败"), msg=str(msg).strip()[:300])
                job.result(name=v["name"], ok=ok, msg=msg)

    jobs.run(job, work)
    return {"job": job.id, "os": list(groups.keys())[0], "user": username}


def api_vm_privilege(handler, body):
    vms = _by_ids(body.get("ids") or [])
    if not vms:
        return {"error": "未选中虚拟机"}
    op = body.get("op")
    label = {"root": "一键提权 root", "sudo": "授予 sudo", "noroot": "关闭 root 登录"}.get(op, op)
    job = jobs.create("%s（%d 台）" % (label, len(vms)))
    root_pw = body.get("rootPassword") or env.settings()["rootPassword"]
    user = env.settings()["guestUser"]
    pwd = env.settings()["guestPassword"]

    def work(job):
        import concurrent.futures as cf

        job.total = len(vms)
        n = 0
        for v in vms:
            job.target(v["name"], "waiting", stage="等待执行")

        def one(v):
            job.target(v["name"], "running", stage="正在执行" + str(label))
            if v.get("state") != "running":
                return False, "虚拟机未开机（当前 %s），请先启动" % v.get("state")
            if op == "root":
                return vmops.grant_root_login(v["vmx"], root_pw, user, pwd)
            if op == "noroot":
                return vmops.disable_root_login(v["vmx"], user, pwd)
            return vmops.grant_user_sudo(v["vmx"], body.get("username") or env.settings()["addUserName"],
                                         user, pwd)

        with cf.ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(one, v): v for v in vms}
            for f in cf.as_completed(futs):
                v = futs[f]
                try:
                    ok, msg = f.result()
                except Exception as e:  # noqa: BLE001
                    ok, msg = False, "异常: %s" % e
                n += 1
                job.progress(n)
                job.log("[%s] %s" % (v["name"], msg if ok else "失败：" + msg.strip()[:400]),
                        "info" if ok else "error")
                job.target(v["name"], "done" if ok else "error", stage="完成" if ok else "失败",
                           msg=str(msg).strip()[:300])
                job.result(name=v["name"], ok=ok, msg=msg)

    jobs.run(job, work)
    return {"job": job.id}


def api_vm_disk(handler, body):
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    op = body.get("op")
    if op == "list":
        return {"disks": vmops.list_disks(vm["vmx"]), "hasSnap": vmops.has_snapshots(vm["vmx"])}
    if op == "add":
        ok, msg = vmops.add_disk(vm["vmx"], int(body.get("gb") or 50), body.get("diskType") or "thin")
        return {"ok": ok, "msg": msg}
    if op == "expand":
        ok, msg = vmops.expand_disk(vm["vmx"], int(body.get("gb") or 0), body.get("key"))
        return {"ok": ok, "msg": msg}
    if op == "remove":
        ok, msg = vmops.remove_disk(vm["vmx"], body.get("key"), bool(body.get("deleteFile")))
        return {"ok": ok, "msg": msg}
    if op in ("defrag", "shrink"):
        ok, msg = vmops.maintain_disk(vm["vmx"], body.get("key"), mode=op)
        return {"ok": ok, "msg": msg}
    return {"error": "未知磁盘操作"}


def api_vm_delete(handler, body):
    vms = _by_ids(body.get("ids") or [])
    if not vms:
        return {"error": "未选中虚拟机"}
    job = jobs.create("删除 %d 台虚拟机" % len(vms))
    jobs.run(job, provision.batch_delete, vms)
    return {"job": job.id}


def api_guest(handler, body):
    op = body.get("op")
    vms = _by_ids(body.get("ids") or [])
    if not vms:
        return {"error": "未选中虚拟机"}
    job = jobs.create("批量 guest 操作（%d 台）" % len(vms))
    cmd = body.get("cmd") or ""

    def one(v):
        name = v["name"]
        if v.get("state") != "running":
            return name, "warn", "[%s] 虚拟机未开机（%s），跳过" % (name, v.get("state")), ""
        if op == "ip":
            ip = vmops.guest_ip(v["vmx"], wait=False)
            if ip:
                def _set_ip(meta, _ip=ip, _k=env.meta_key(v["vmx"])):
                    meta.setdefault(_k, {})["ip"] = _ip
                    meta[_k].setdefault("ipMode", "static" if v.get("ipMode") == "static" else "dhcp")
                env.update_meta(_set_ip)
            return (name, "info" if ip else "warn",
                    "[%s] IP: %s" % (name, ip or "未获取到（Tools 未就绪或未装）"), "")
        ok, out = vmops.guest_exec(v["vmx"], cmd, user=v.get("guestUser"))
        return (name, "info" if ok else "error",
                "[%s] %s" % (name, "执行成功" if ok else "执行失败"), out or "")

    def work(job):
        job.total = len(vms)
        with cf.ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(one, v) for v in vms]
            for i, f in enumerate(cf.as_completed(futs), 1):
                try:
                    name, level, msg, out = f.result()
                except Exception as e:  # noqa: BLE001
                    level, msg, out = "error", "异常: %s" % e, ""
                job.log(msg, level)
                if out:
                    job.log(out[:2000])
                job.progress(i)

    jobs.run(job, work)
    return {"job": job.id}


def api_net_ips(handler, body):
    """按输入的 IP 段返回每个地址的占用情况（界面预览用，只读不占用）。"""
    net = provision.net_info(body.get("netType", "nat"), body.get("vmnet"))
    count = int(body.get("count") or 1)
    text = (body.get("range") or "").strip()
    if not text:
        free = provision.find_free_ips(net, count)
        return {"ips": [{"ip": ip, "occupied": False, "owner": ""} for ip in free],
                "auto": True, "err": ""}
    # 复用同一套解析：err 里已经写明哪些被谁占了
    ips, err, notes = provision.parse_ip_range(text, count, net)
    if err:
        # 报错时也要把候选地址的占用明细给前端，好在预览里标红
        cands = provision._expand_candidates(text, count, net)
        return {"ips": netconf.ip_status(cands), "auto": False, "err": err, "notes": notes}
    return {"ips": [{"ip": ip, "occupied": False, "owner": ""} for ip in ips],
            "auto": False, "err": "", "notes": notes}


def api_net(handler, body):
    op = body.get("op")
    if op == "pool":
        ok, msg = netconf.ensure_pool(body.get("vmnet") or "vmnet8", body.get("start"), body.get("end"))
        return {"ok": ok, "msg": msg}
    if op == "reserve":
        vms = _by_ids(body.get("ids") or [])
        items = [{"name": v["name"], "mac": v["mac"], "ip": v["ip"]} for v in vms if v.get("ip")]
        if not items:
            return {"error": "没有设置静态 IP 的虚拟机"}
        net = provision.net_info(vms[0]["netType"])
        ok, msg = netconf.add_reservations(net["vmnet"], items)
        return {"ok": ok, "msg": msg}
    return {"error": "未知操作"}


def api_vm_scan(handler, body):
    """扫描磁盘上的 .vmx（等同 VMware 的「扫描虚拟机」），可顺手纳管。"""
    dirs = body.get("dirs") or []
    if body.get("auto"):
        # 没指定目录时，扫各固定磁盘的根 + 现有管理目录
        dirs = list(env.settings().get("vmRoots") or [])
        for drive in ("C:", "D:", "E:", "F:", "G:"):
            if os.path.isdir(drive + "\\"):
                dirs.append(drive + "\\")
    dirs = [d for d in dirs if d]
    found = vmops.scan_vmx(dirs, depth=int(body.get("depth") or 3), skip_known=False)
    if body.get("adopt"):
        done = 0
        for it in found:
            if it["known"]:
                continue
            ok, _msg, _added = vmops.adopt_vm(it["vmx"], it["name"])
            if ok:
                it["known"] = True
                done += 1
        return {"found": found, "adopted": done, "dirs": dirs}
    return {"found": found, "dirs": dirs}


def api_vnc(handler, body):
    """确保该虚拟机开着 VNC，返回浏览器连接画面所需的参数。"""
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    if vm["state"] == "off":
        # 关机状态不分配端口：100+ 台机器只在开机（power_on → vnc_setup）时按需占用
        return {"ok": False, "msg": "虚拟机已关机，开机后自动开启实时画面",
                "port": 0, "password": env.settings().get("vncPassword"),
                "state": "off", "needRestart": False,
                "path": "/ws/vnc?id=%s" % vm["id"]}
    ok, msg, port = vmops.vnc_setup(vm["vmx"])
    info = vmops.vnc_info(vm["vmx"])
    return {
        "ok": ok,
        "msg": msg,
        "port": info["port"] or port,
        "password": info["password"] or env.settings().get("vncPassword"),
        "state": vm["state"],
        "needRestart": ok and vm["state"] != "off" and str(info["port"]) != str(port),
        "path": "/ws/vnc?id=%s" % vm["id"],
    }


def api_settings(handler, body):
    patch = body or {}
    old_port = env.settings().get("httpPort")
    s = env.save_settings(patch)
    if "vmwareDir" in patch:
        ws = env.refresh_tools()
        if not ws:
            return {"ok": False, "settings": s,
                    "error": "该目录下没有 vmrun.exe，VMware 安装目录可能填错了"}
    env.scan_isos(force=True)
    warn = None
    if patch.get("httpPort") and patch.get("httpPort") != old_port:
        warn = "端口已保存，重启服务（stop.bat → run.bat）后生效"
    return {"ok": True, "settings": s, "msg": warn, "health": env.path_health()}


def api_iso_scan(handler, body):
    return {"isos": env.scan_isos(force=True)}


def api_vm_open(handler, body):
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    ok, msg = vmops.open_console(vm["vmx"])
    return {"ok": ok, "msg": msg}


def api_vm_type(handler, body):
    vm = (_by_ids([body.get("id")]) or [None])[0]
    if not vm:
        return {"error": "虚拟机不存在"}
    ok, msg = vmops.type_text(vm["vmx"], body.get("text") or "")
    return {"ok": ok, "msg": msg}


def api_job(handler, body):
    jid = handler.query.get("id", [""])[0]
    since = int(handler.query.get("since", ["0"])[0] or 0)
    job = jobs.get(jid)
    if not job:
        return {"error": "任务不存在"}
    d = job.to_dict(since)
    d["since"] = since + len(d["logs"])
    return d


def api_jobs(handler, body):
    return {"jobs": [j.to_dict(0, with_logs=False) for j in jobs.list(30)]}


def api_jobs_clear(handler, body):
    r = jobs.clear(body.get("scope") or "finished")
    r["ok"] = True
    r["msg"] = "已清理 %d 条任务记录%s" % (
        r["removed"], ("；%d 条执行中的任务已保留" % r["running"]) if r["running"] else "")
    return r


def api_reset_preview(handler, body):
    """只读：列出重置将影响 / 保留的对象，并签发一次性确认令牌。"""
    return reset.preview(body.get("level") or "clean")


def api_reset(handler, body):
    level = body.get("level") or "clean"
    if level not in ("history", "clean"):
        return {"error": "未知重置级别"}
    if not body.get("confirm"):
        return {"error": "缺少确认标记"}
    if not reset.check_token(body.get("token"), level):
        return {"error": "确认令牌无效或已过期，请重新打开重置窗口查看影响清单"}
    name = "环境重置（干净环境）" if level == "clean" else "环境重置（仅清理历史）"
    job = jobs.create(name)
    jobs.run(job, reset.execute, level, bool(body.get("emptyRecycle")))
    return {"ok": True, "job": job.id, "msg": "已开始，可在任务中心查看进度"}


def api_diag(handler, body):
    """环境自检：工具路径 + 能否正常调用 VMware 命令行（排查"创建失败但没输出"用）。"""
    out = {"workstation": env.WS, "cwd": os.getcwd(), "python": sys.version.split()[0],
           "tools": {}, "checks": []}
    for name in ("VMRUN", "VMCLI", "VDISK", "MKISOFS"):
        p = getattr(env, name, None)
        out["tools"][name] = {"path": p, "exists": bool(p and os.path.isfile(p))}
    probes = [
        ("vmrun list", [env.VMRUN, "-T", "ws", "list"], (0,)),
        # vdiskmanager 打印用法后固定以 1 退出，属于正常
        ("vdiskmanager -?", [env.VDISK, "-?"], (0, 1)),
    ]
    for label, cmd, ok_codes in probes:
        if not cmd[0]:
            out["checks"].append({"cmd": label, "ok": False, "rc": None, "out": "未找到可执行文件"})
            continue
        rc, txt = env.run(cmd, timeout=60)
        out["checks"].append({"cmd": label, "ok": rc in ok_codes, "rc": rc, "out": (txt or "").strip()[:600]})
    return out


ROUTES = {
    "/api/login": api_login,
    "/api/login_hint": api_login_hint,
    "/api/logout": api_logout,
    "/api/me": api_me,
    "/api/auth/password": api_auth_password,
    "/api/setup": api_setup,
    "/api/state": api_state,
    "/api/diag": api_diag,
    "/api/create": api_create,
    "/api/power": api_power,
    "/api/snapshot": api_snapshot,
    "/api/vm/update": api_vm_update,
    "/api/vm/expand": api_vm_expand,
    "/api/vm/disk": api_vm_disk,
    "/api/vm/clone": api_vm_clone,
    "/api/identity": api_identity,
    "/api/vm/privilege": api_vm_privilege,
    "/api/vm/user": api_vm_user,
    "/api/vm/rename": api_vm_rename,
    "/api/vm/folder": api_vm_folder,
    "/api/vm/delete": api_vm_delete,
    "/api/vm/open": api_vm_open,
    "/api/vm/type": api_vm_type,
    "/api/guest": api_guest,
    "/api/net": api_net,
    "/api/net/ips": api_net_ips,
    "/api/vnc": api_vnc,
    "/api/vm/scan": api_vm_scan,
    "/api/settings": api_settings,
    "/api/iso/scan": api_iso_scan,
    "/api/job": api_job,
    "/api/jobs": api_jobs,
    "/api/jobs/clear": api_jobs_clear,
    "/api/reset/preview": api_reset_preview,
    "/api/reset": api_reset,
}


class Handler(BaseHTTPRequestHandler):
    server_version = "VMForgeStudio/2.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # 静默访问日志
        pass

    def handle_one_request(self):
        """客户端中途断开（F5、关标签、取消请求）是常态，不该往日志里刷 traceback。"""
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            self.close_connection = True
        except TimeoutError:
            self.close_connection = True

    def finish(self):
        try:
            super().finish()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

    # ---------- Cookie / 鉴权 ----------
    def _cookie(self, name):
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def _token(self):
        t = self.headers.get("Authorization") or ""
        if t.lower().startswith("bearer "):
            return t[7:].strip()
        return self._cookie(auth.COOKIE_NAME)

    # ---------- 工具 ----------
    def _cookie_headers(self):
        out = []
        if getattr(self, "_set_cookie", None):
            token, max_age = self._set_cookie
            ck = "%s=%s; Path=/; HttpOnly; SameSite=Lax" % (auth.COOKIE_NAME, token)
            if max_age:
                ck += "; Max-Age=%d" % int(max_age)
            out.append(("Set-Cookie", ck))
            self._set_cookie = None
        if getattr(self, "_clear_cookie", False):
            out.append(("Set-Cookie", "%s=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
                        % auth.COOKIE_NAME))
            self._clear_cookie = False
        return out

    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in self._cookie_headers():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _redirect(self, loc, code=302):
        self.send_response(code)
        self.send_header("Location", loc)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        for k, v in self._cookie_headers():
            self.send_header(k, v)
        self.end_headers()

    def _file(self, path, cache=False):
        if not os.path.isfile(path):
            self._json({"error": "文件不存在"}, 404)
            return
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        # Windows 的注册表常把 .js 关联成 text/plain，浏览器会拒绝加载 ES 模块，
        # noVNC 是 ESM 写法，必须显式给对类型
        ext = os.path.splitext(path)[1].lower()
        if ext in (".js", ".mjs"):
            ctype = "text/javascript"
        elif ext == ".css":
            ctype = "text/css"
        elif ext == ".svg":
            ctype = "image/svg+xml"
        elif ext == ".json":
            ctype = "application/json"
        elif ext == ".woff2":
            ctype = "font/woff2"
        elif ext in (".cfg", ".ks"):
            ctype = "text/plain"
        st = os.stat(path)
        etag = '"%x-%x"' % (int(st.st_mtime), st.st_size)
        inm = self.headers.get("If-None-Match")
        if inm and inm.strip() == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
        self.send_header("Content-Length", str(st.st_size))
        self.send_header("ETag", etag)
        self.send_header("Last-Modified", self.date_time_string(int(st.st_mtime)))
        # 前端资源用 no-cache + ETag：每次都校验，没改就 304，改了立刻生效（不再出现改了 JS 还跑旧缓存）
        self.send_header("Cache-Control", "no-cache")
        for k, v in self._cookie_headers():
            self.send_header(k, v)
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            try:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        if n > MAX_BODY:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    # ---------- 路由 ----------
    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        self.query = urllib.parse.parse_qs(parsed.query)
        self._set_cookie = None
        self._clear_cookie = False
        self.user = auth.session_user(self._token())
        try:
            # 登录页：已登录直接跳到主页
            if path == "/login":
                if self.user:
                    self._redirect("/")
                else:
                    self._file(os.path.join(env.WEB_DIR, "login.html"))
                return
            if path == "/api/login":
                body = self._body() if method == "POST" else {}
                result = api_login(self, body)
                self._json(result, 200 if not result.get("error") else 401)
                return
            if path == "/api/login_hint":
                self._json(api_login_hint(self, {}))
                return
            if path == "/api/identity/report":
                self._json(api_identity_report(self, self._body()))
                return
            if path == "/api/install/report":
                self._json(api_install_report(self, self._body()))
                return
            if path == "/api/exec/report":
                self._json(api_exec_report(self, self._body()))
                return
            # 客户机系统验收上报（表单）：供交付测试报告记录真实实测数据
            if path == "/api/probe/report":
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n).decode("utf-8", "replace") if 0 < n <= MAX_BODY else ""
                fields = {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}
                self._json(api_probe_report(self, fields))
                return
            # Debian 安装器开机后按 preseed/url 拉取应答文件：公开只读，文件名带随机 token
            if path.startswith("/install/preseed/"):
                name = path[len("/install/preseed/"):]
                if not re.match(r"^[A-Za-z0-9_-]+\.cfg$", name):
                    self._json({"error": "bad preseed name"}, 400)
                    return
                fp = os.path.join(env.PRESEED_DIR, name)
                if not os.path.isfile(fp):
                    self._json({"error": "preseed not found"}, 404)
                    return
                env.log_event("preseed 被拉取: %s" % name)
                self._file(fp, cache=False)
                return
            # 登录页自身要用的静态资源：公开只读，避免未登录时浏览器把 302 页面当脚本解析
            if path in ("/static/i18n.js", "/static/style.css"):
                self._file(os.path.join(env.WEB_DIR, os.path.basename(path)), cache=True)
                return
            # 其余一律要登录
            if not self.user:
                if path.startswith("/api/") or path == "/api" or path == "/ws/vnc":
                    self._json({"error": "未登录或会话已过期", "needLogin": True}, 401)
                else:
                    nxt = urllib.parse.quote(self.path if path != "/" else "/", safe="")
                    self._redirect("/login?next=" + nxt)
                return
            if path in ("/", "/index.html"):
                self._file(os.path.join(env.WEB_DIR, "index.html"))
                return
            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                fp = os.path.normpath(os.path.join(env.WEB_DIR, rel))
                if not fp.startswith(env.WEB_DIR):
                    self._json({"error": "非法路径"}, 403)
                    return
                self._file(fp, cache=True)
                return
            if path == "/ws/vnc":
                vid = (self.query.get("id") or [""])[0]
                vm = (_by_ids([vid]) or [None])[0]
                if not vm:
                    self._json({"error": "虚拟机不存在"}, 404)
                    return
                info = vmops.vnc_info(vm["vmx"])
                if not info["enabled"] or not info["port"]:
                    self._json({"error": "该虚拟机还没开启实时画面"}, 400)
                    return
                try:
                    self.connection.settimeout(None)
                except OSError:
                    pass
                wsproxy.proxy(self, info["port"])
                self.close_connection = True
                return
            if path == "/api/shot":
                vid = (self.query.get("id") or [""])[0]
                vm = (_by_ids([vid]) or [None])[0]
                if not vm:
                    self._json({"error": "虚拟机不存在"}, 404)
                    return
                if vm["state"] != "running":
                    self._json({"error": "虚拟机关机中，无法截屏"}, 400)
                    return
                png, err = vmops.screenshot(vm["vmx"])
                if not png:
                    self._json({"error": err or "截屏失败"}, 500)
                    return
                self._file(png)
                return
            if path in ROUTES:
                body = self._body() if method == "POST" else {}
                if method != "POST" and path not in ("/api/state", "/api/job", "/api/jobs",
                                                     "/api/me", "/api/login_hint", "/api/setup"):
                    self._json({"error": "请使用 POST"}, 405)
                    return
                result = ROUTES[path](self, body)
                self._json(result)
                return
            self._json({"error": "未知接口 %s" % path}, 404)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:  # noqa: BLE001
            tb = traceback.format_exc()
            sys.stderr.write(tb)
            try:
                self._json({"error": str(e), "trace": tb[-1500:]}, 500)
            except (BrokenPipeError, ConnectionResetError):
                pass


def _start_identity_listener():
    """克隆机首次启动时通过 VMnet8 主机地址回调身份报告，独立监听不暴露主界面。"""
    try:
        nets = env.read_vmnet_conf()
        nat = nets.get("vmnet8") or {}
        hip = nat.get("hostIp") or nat.get("gateway")
        if not hip:
            return None

        class ReportHandler(BaseHTTPRequestHandler):
            server_version = "VMForgeReport/1.0"

            def log_message(self, fmt, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n).decode("utf-8", "replace") if n else ""
                fields = {}
                try:
                    if "json" in (self.headers.get("Content-Type") or ""):
                        fields = json.loads(raw) or {}
                    else:
                        fields = {k: v[0] for k, v in
                                  urllib.parse.parse_qs(raw, keep_blank_values=True).items()}
                except Exception:  # noqa: BLE001
                    fields = {}
                if self.path.startswith("/api/exec/report") or fields.get("kind") == "exec":
                    ok, msg = identity.accept_exec_report(fields)
                elif self.path.startswith("/api/install/report") or fields.get("kind") == "install":
                    ok, msg = identity.accept_install_report(fields)
                else:
                    ok, msg = identity.accept_report(fields)
                data = json.dumps({"ok": ok, "msg": msg}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except Exception:  # noqa: BLE001
                    pass

        # 监听所有网卡：NAT 网关转发过来的目标地址可能是 127.0.0.1 / hostIp 中任意一个，
        # 只绑 hostIp 会漏掉经 VMware NAT 服务转发的回调。
        srv = ThreadingHTTPServer(("0.0.0.0", identity.CALLBACK_PORT), ReportHandler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(" 身份回调监听： http://%s:%d（全网卡）" % (hip, identity.CALLBACK_PORT))
        return srv
    except Exception as e:  # noqa: BLE001
        print("身份回调监听启动失败（不影响主功能）: %s" % e)
        return None


def _ensure_stdio():
    """用 pythonw 启动时 sys.stdout / sys.stderr 是 None，print 会直接抛异常，
    这里把它们接到 logs\\server.log，既不出错，也留下启动日志。"""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        os.makedirs(env.LOG_DIR, exist_ok=True)
        f = open(os.path.join(env.LOG_DIR, "server.log"), "a", encoding="utf-8", buffering=1)
    except OSError:
        return
    if sys.stdout is None:
        sys.stdout = f
    if sys.stderr is None:
        sys.stderr = f


def _ensure_firewall(port):
    """放行入站端口（管理员权限下生效）：虚拟机里的安装器要回连 preseed/身份上报端口。
    非管理员或已存在规则时静默跳过，不影响启动。"""
    if os.name != "nt":
        return
    try:
        import subprocess
        rule = "VMForge Studio (%d)" % port
        r = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", "name=" + rule],
                           capture_output=True, text=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            return
        subprocess.run(["netsh", "advfirewall", "firewall", "add", "rule", "name=" + rule,
                        "dir=in", "action=allow", "protocol=TCP", "localport=%d" % port,
                        "profile=any"],
                       capture_output=True, text=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:  # noqa: BLE001
        pass


def main():
    _ensure_stdio()
    args = sys.argv[1:]
    # 命令行重置登录密码：python server.py --reset-password 新密码 [--user admin]
    if "--reset-password" in args:
        i = args.index("--reset-password")
        newp = args[i + 1] if i + 1 < len(args) else ""
        user = auth.DEFAULT_USER
        if "--user" in args:
            user = args[args.index("--user") + 1]
        auth.ensure_initialized()
        ok, msg = auth.reset_password(user, newp)
        print(msg)
        sys.exit(0 if ok else 1)
    try:
        auth.ensure_initialized()
    except Exception as e:  # noqa: BLE001
        print("!! 初始化登录账号失败: %s" % e)
    try:
        removed = env.prune_meta()
        if removed:
            print("清理了 %d 条已失效的虚拟机元数据" % removed)
    except Exception:  # noqa: BLE001
        pass
    port = env.settings().get("httpPort", 58888)
    # 默认监听所有网卡：虚拟机里的 Debian 安装器要访问 /install/preseed/，局域网也能打开管理页
    host = "0.0.0.0"
    for i, a in enumerate(args):
        if a in ("--port", "-p") and i + 1 < len(args):
            port = int(args[i + 1])
        if a in ("--host",):
            host = args[i + 1]
    if not env.WS:
        print("!! 未找到 VMware Workstation：登录后在「首次配置 / 设置」里指定安装目录")
    _ensure_firewall(port)
    _ensure_firewall(identity.CALLBACK_PORT)
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    url = "http://%s:%d/" % ("127.0.0.1" if host == "0.0.0.0" else host, port)
    pid_file = os.path.join(env.DATA_DIR, "server.pid")
    try:
        with open(pid_file, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except OSError:
        pass
    print("=" * 58)
    print(" %s %s 已启动" % (APP_TITLE, APP_VERSION))
    print(" 访问地址： %s" % url)
    print(" 默认账号： %s / %s（首次登录后请修改）" % (auth.DEFAULT_USER, auth.DEFAULT_PASSWORD))
    print(" VMware: %s" % (env.WS or "未找到（登录后到设置里指定）"))
    print(" 按 Ctrl+C 停止服务（不会影响已开机的虚拟机）")
    print("=" * 58)
    # 环境问题必须在控制台就显式列出来，不能让使用者对着空白界面猜原因
    try:
        issues = env.env_issues()
    except Exception as e:  # noqa: BLE001
        issues = [{"level": "error", "msg": "环境检查本身失败：%s" % e,
                   "hint": "双击 setup.bat 查看详细自检"}]
    if issues:
        errs = sum(1 for i in issues if i.get("level") == "error")
        print("!" * 58)
        print("!! 环境检查发现 %d 项问题（%d 项关键）；界面顶部会同步显示醒目横幅" % (len(issues), errs))
        for i in issues:
            print("   [%s] %s" % ("错误" if i.get("level") == "error" else "提示", i["msg"]))
            print("          → %s" % i["hint"])
        print("!! 处理入口：登录后「首次配置 / 设置」，或双击 setup.bat 重新自检")
        print("!" * 58)
    _start_identity_listener()
    if "--open" in args:
        import webbrowser

        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        try:
            if os.path.isfile(pid_file):
                os.remove(pid_file)
        except OSError:
            pass


if __name__ == "__main__":
    main()
