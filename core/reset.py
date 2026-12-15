"""环境重置：影响预览 + 分级执行。

边界（很重要）：
- 只清理本平台自己产生的运行数据与虚拟机目录，不动 VMware 安装、ISO 镜像目录、用户个人文件；
- 虚拟机目录一律移入回收站（可撤销），只有显式勾选「清空回收站」才做不可撤销的清空；
- 执行必须先调用 preview() 拿到确认令牌，再带令牌调用 execute()，
  保证用户看过影响清单，不能被一个误触的请求直接触发。
"""
import json
import os
import shutil
import threading
import time
import uuid

from . import env, provision, vmops
from .jobs import jobs

HISTORY_FILES = [
    ("identity_reports.json", "克隆机身份上报记录"),
    ("probe_reports.json", "ISO 自动安装探测报告"),
    ("macseq.json", "MAC 分配序号"),
    ("vms.json", "虚拟机元数据 / IP 占用"),
]
HISTORY_DIRS = [
    ("preseed", "自动安装应答文件"),
    ("shots", "控制台画面缓存"),
]
KEEP_FILES = [
    ("settings.json", "路径 / 端口 / 默认账号设置"),
    ("users.json", "登录账号与密码哈希"),
    ("sessions.json", "当前登录会话"),
]

LEVELS = {
    "history": "只清历史（任务记录 + 报告 / 缓存 / 元数据），保留所有虚拟机",
    "clean": "干净可用环境（删除全部虚拟机 + 清空历史任务与运行数据）",
}
LEVEL_SHORT = {"history": "仅清理历史", "clean": "干净环境"}

_tokens = {}
_tokens_lock = threading.Lock()
TOKEN_TTL = 600  # 10 分钟


def _stat_file(name, label):
    p = os.path.join(env.DATA_DIR, name)
    exists = os.path.isfile(p)
    size = os.path.getsize(p) if exists else 0
    items = ""
    if exists and name.endswith(".json"):
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            items = "%d 条" % (len(d) if isinstance(d, (list, dict)) else 1)
        except Exception:  # noqa: BLE001
            items = ""
    return {"name": name, "label": label, "exists": exists, "size": size,
            "items": items, "sizeText": _size(size)}


def _stat_dir(name, label):
    p = os.path.join(env.DATA_DIR, name)
    n, size = 0, 0
    if os.path.isdir(p):
        for root, _dirs, files in os.walk(p):
            for fn in files:
                try:
                    size += os.path.getsize(os.path.join(root, fn))
                except OSError:
                    pass
                n += 1
    return {"name": name + "/", "label": label, "exists": os.path.isdir(p),
            "count": n, "size": size, "sizeText": _size(size)}


def _size(n):
    if n >= 1024 * 1024:
        return "%.1f MB" % (n / 1024 / 1024)
    if n >= 1024:
        return "%.1f KB" % (n / 1024)
    return "%d B" % n


def preview(level="clean"):
    """只读预检：列出将被影响/保留的对象。"""
    level = level if level in LEVELS else "clean"
    vms = vmops.list_vms()
    jl = jobs.list(1000)
    token = uuid.uuid4().hex[:16]
    with _tokens_lock:
        now = time.time()
        for k in [k for k, v in _tokens.items() if now - v["t"] > TOKEN_TTL]:
            _tokens.pop(k, None)
        _tokens[token] = {"t": now, "level": level}
    return {
        "ok": True,
        "level": level,
        "levelNote": LEVELS[level],
        "token": token,
        "vms": {
            "count": len(vms),
            "running": sum(1 for v in vms if v.get("state") == "running"),
            "names": [v["name"] for v in vms[:15]],
            "truncated": len(vms) > 15,
        },
        "jobs": {"count": len(jl), "running": sum(1 for j in jl if j.status == "running")},
        "files": [_stat_file(n, l) for n, l in HISTORY_FILES],
        "dirs": [_stat_dir(n, l) for n, l in HISTORY_DIRS],
        "keep": [{"name": n, "label": l, "exists": os.path.isfile(os.path.join(env.DATA_DIR, n))}
                 for n, l in KEEP_FILES],
        "recycleNote": "虚拟机目录移入回收站，可从回收站还原；勾选「同时清空回收站」后不可撤销。",
    }


def check_token(token, level):
    with _tokens_lock:
        d = _tokens.get(token or "")
        if not d or time.time() - d["t"] > TOKEN_TTL or d["level"] != level:
            return False
        _tokens.pop(token, None)
        return True


def _clean_history(job):
    job.set_stage("清理历史数据")
    removed = []
    for name, label in HISTORY_FILES:
        p = os.path.join(env.DATA_DIR, name)
        if os.path.isfile(p):
            try:
                os.remove(p)
                removed.append("%s（%s）" % (name, label))
            except OSError as e:
                job.log("清理 %s 失败: %s" % (name, e), "warn")
    for name, label in HISTORY_DIRS:
        p = os.path.join(env.DATA_DIR, name)
        if not os.path.isdir(p):
            continue
        n = 0
        for fn in os.listdir(p):
            fp = os.path.join(p, fn)
            try:
                if os.path.isdir(fp):
                    shutil.rmtree(fp)
                else:
                    os.remove(fp)
                n += 1
            except OSError as e:
                job.log("清理 %s/%s 失败: %s" % (name, fn, e), "warn")
        if n:
            removed.append("%s/ 共 %d 项（%s）" % (name, n, label))
    job.log("已清理：" + ("；".join(removed) if removed else "无历史数据"), "info")
    return len(removed)


def execute(job, level="clean", empty_recycle=False, concurrency=5):
    """由 jobs.run 在后台线程执行；保留本 job 作为唯一审计记录。"""
    level = level if level in LEVELS else "clean"
    job.set_stage("环境重置 · 预检")
    job.log("开始环境重置 · %s：%s" % (LEVEL_SHORT[level], LEVELS[level]), "warn")

    if level == "clean":
        vms = vmops.list_vms()
        if vms:
            job.log("共 %d 台虚拟机，开始删除（移入回收站）" % len(vms), "warn")
            provision.batch_delete(job, vms, concurrency=concurrency)
        else:
            job.log("当前没有虚拟机，跳过删除", "info")

    _clean_history(job)

    job.set_stage("清理任务记录")
    r = jobs.clear(scope="all", exclude={job.id})
    job.log("已清理历史任务 %d 条（保留本次重置记录 %d 条）" % (r["removed"], r["kept"]), "info")

    if empty_recycle:
        job.set_stage("清空回收站")
        from .winutil import empty_recycle_bin
        ok, msg = empty_recycle_bin()
        job.log("清空回收站：%s" % msg, "info" if ok else "warn")

    vmops.running_paths(force=True)
    job.log("环境重置完成。设置与登录账号保持不变，可直接继续使用。", "info")
