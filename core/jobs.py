"""后台任务：阶段、子目标状态、日志与持久化。

设计要点：
- 每个 Job 有 status：running / done / error / waiting / interrupted；
- 有 stage：当前阶段的中文描述（"创建磁盘"、"等待系统安装"…），不编造百分比：
  有子目标就按子目标完成数算，否则按阶段权重估算仅用于进度条宽度；
- targets：每台虚拟机独立状态（waiting / running / done / error）+ 当前步骤 + 说明，
  一台失败不影响其它台的记录；
- 持久化到 data/jobs.json（节流写入），重启后仍是 interrupted 状态可查，不会"永久执行中"。
"""
import json
import os
import threading
import time
import traceback
import uuid

from . import env

JOBS_FILE = os.path.join(env.DATA_DIR, "jobs.json")
MAX_JOBS = 60
MAX_LOGS = 1200

# 阶段权重（用于进度条；真实完成度以 targets 为准）
STAGE_WEIGHTS = {
    "初始化": 3, "规划 IP": 5, "创建磁盘": 15, "生成应答文件": 20, "写入配置": 25,
    "开机": 28, "等待系统安装": 85, "首次启动验证": 96, "收尾": 100,
}


class Job:
    def __init__(self, title, total=0, kind=""):
        self.id = uuid.uuid4().hex[:10]
        self.title = title
        self.kind = kind
        self.total = total
        self.done = 0
        self.status = "running"   # running | done | error | waiting | interrupted
        self.stage = ""
        self.error = ""
        self.logs = []
        self.results = []
        self.targets = {}         # name -> {"name","state","stage","msg","t0","t1"}
        self.started = time.time()
        self.finished = None
        self.updated = time.time()
        self._lock = threading.RLock()

    # ---------- 写 ----------
    def log(self, msg, level="info"):
        with self._lock:
            self.logs.append({"t": round(time.time() - self.started, 1), "m": str(msg), "l": level})
            if len(self.logs) > MAX_LOGS:
                self.logs = self.logs[-MAX_LOGS:]
            self.updated = time.time()

    def progress(self, done, total=None):
        with self._lock:
            self.done = done
            if total is not None:
                self.total = total
            self.updated = time.time()

    def set_stage(self, stage):
        with self._lock:
            self.stage = str(stage)
            self.updated = time.time()

    def target(self, name, state=None, stage=None, msg=None):
        """登记/更新一台虚拟机的执行状态。"""
        with self._lock:
            t = self.targets.setdefault(name, {"name": name, "state": "waiting", "stage": "",
                                               "msg": "", "t0": time.time(), "t1": None})
            if state is not None:
                if state in ("done", "error") and t["t1"] is None:
                    t["t1"] = time.time()
                t["state"] = state
            if stage is not None:
                t["stage"] = str(stage)
            if msg is not None:
                t["msg"] = str(msg)
            self.updated = time.time()
            return t

    def result(self, **kw):
        with self._lock:
            self.results.append(kw)
            self.updated = time.time()

    def finish(self, status="done", error=None):
        with self._lock:
            self.status = status
            if error:
                self.error = str(error)
            if not self.stage or status != "done":
                self.stage = self.stage if status == "done" else (self.stage or "")
            self.finished = time.time()
            self.updated = time.time()

    # ---------- 读 ----------
    def percent(self):
        t = list(self.targets.values())
        if t:
            fin = sum(1 for x in t if x["state"] in ("done", "error"))
            if self.status == "done":
                return 100
            base = fin / max(1, len(t))
            return min(99, int(base * 100)) if self.status == "running" else int(base * 100)
        if self.status == "done":
            return 100
        if self.done and self.total:
            return min(99, int(self.done / self.total * 100))
        return 4 if self.status == "running" else 100

    def to_dict(self, since=0, with_logs=True):
        with self._lock:
            targets = []
            for t in self.targets.values():
                d = {"name": t["name"], "state": t["state"], "stage": t["stage"], "msg": t["msg"]}
                if t.get("t1") and t.get("t0"):
                    d["secs"] = round(t["t1"] - t["t0"], 1)
                targets.append(d)
            return {
                "id": self.id,
                "title": self.title,
                "kind": self.kind,
                "total": self.total or len(targets),
                "done": self.done,
                "status": self.status,
                "stage": self.stage,
                "error": self.error,
                "percent": self.percent(),
                "logs": self.logs[since:] if with_logs else [],
                "logCount": len(self.logs),
                "results": self.results,
                "targets": targets,
                "startedAt": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.started)),
                "elapsed": round((self.finished or time.time()) - self.started, 1),
            }

    def to_persist(self):
        with self._lock:
            return {
                "id": self.id, "title": self.title, "kind": self.kind,
                "total": self.total, "done": self.done, "status": self.status,
                "stage": self.stage, "error": self.error,
                "logs": self.logs[-400:], "results": self.results[-200:],
                "targets": self.targets, "started": self.started, "finished": self.finished,
                "updated": self.updated,
            }

    @classmethod
    def from_persist(cls, d):
        j = cls(d.get("title", ""), d.get("total", 0), d.get("kind", ""))
        j.id = d.get("id") or j.id
        j.done = d.get("done", 0)
        j.status = d.get("status", "done")
        j.stage = d.get("stage", "")
        j.error = d.get("error", "")
        j.logs = d.get("logs", [])
        j.results = d.get("results", [])
        j.targets = d.get("targets", {}) or {}
        j.started = d.get("started", time.time())
        j.finished = d.get("finished")
        j.updated = d.get("updated", j.started)
        return j


class JobManager:
    def __init__(self):
        self.jobs = {}
        self._lock = threading.Lock()
        self._save_lock = threading.Lock()
        self._last_save = 0.0
        self._load()

    def _load(self):
        if not os.path.isfile(JOBS_FILE):
            return
        try:
            with open(JOBS_FILE, "r", encoding="utf-8") as f:
                items = json.load(f) or []
        except Exception:  # noqa: BLE001
            return
        changed = False
        for d in items:
            if not isinstance(d, dict) or not d.get("id"):
                continue
            j = Job.from_persist(d)
            if j.status == "running":
                # 上次服务退出时没跑完：标记为已中断，避免永久"执行中"
                j.status = "interrupted"
                j.error = "服务重启，任务已中断"
                for t in j.targets.values():
                    if t.get("state") not in ("done", "error"):
                        t["state"] = "error"
                        t["stage"] = "任务被服务重启中断"
                changed = True
            self.jobs[j.id] = j
        if changed:
            self.save(force=True)

    def save(self, force=False):
        now = time.time()
        if not force and now - self._last_save < 2.0:
            return
        with self._save_lock:
            if not force and now - self._last_save < 2.0:
                return
            self._last_save = now
            items = [j.to_persist() for j in
                     sorted(self.jobs.values(), key=lambda x: x.started, reverse=True)[:MAX_JOBS]]
            tmp = JOBS_FILE + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(items, f, ensure_ascii=False)
                os.replace(tmp, JOBS_FILE)
            except Exception:  # noqa: BLE001
                pass

    def create(self, title, total=0, kind=""):
        j = Job(title, total, kind)
        with self._lock:
            self.jobs[j.id] = j
            if len(self.jobs) > MAX_JOBS:
                for k in sorted(self.jobs, key=lambda x: self.jobs[x].started)[:-MAX_JOBS]:
                    self.jobs.pop(k, None)
        self.save(force=True)
        return j

    def clear(self, scope="finished", exclude=None):
        """清理任务记录。正在执行的任务永不清理（后台线程还在写它）。

        scope="finished"：只清已完成/失败/中断的历史；
        scope="all"：清掉除 running 以外的全部记录（exclude 额外保护）。
        """
        exclude = set(exclude or [])
        done_states = ("done", "error", "interrupted", "waiting")
        with self._lock:
            victims = [k for k, j in self.jobs.items()
                       if k not in exclude and j.status != "running"
                       and (scope != "finished" or j.status in done_states)]
            for k in victims:
                self.jobs.pop(k, None)
            running = sum(1 for j in self.jobs.values() if j.status == "running")
            kept = len(self.jobs)
            self.save(force=True)
        return {"removed": len(victims), "kept": kept, "running": running}

    def get(self, job_id):
        return self.jobs.get(job_id)

    def list(self, limit=30):
        return sorted(self.jobs.values(), key=lambda x: x.started, reverse=True)[:limit]

    def run(self, job, fn, *args, **kwargs):
        def wrapper():
            try:
                fn(job, *args, **kwargs)
                if job.status == "running":
                    job.finish("done")
                elif job.status == "waiting":
                    pass
            except Exception as e:  # noqa: BLE001
                job.log("任务异常: %s" % e, "error")
                job.log(traceback.format_exc(), "error")
                job.finish("error", error=str(e))
            finally:
                # 收尾：没标记的子目标全部按当前状态落定，不留"执行中"
                for t in job.targets.values():
                    if t["state"] == "running":
                        t["state"] = "done" if job.status == "done" else "error"
                self.save(force=True)

        t = threading.Thread(target=wrapper, daemon=True)
        t.start()
        return job


jobs = JobManager()
