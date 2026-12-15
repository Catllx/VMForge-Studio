"""登录认证：账号密码、PBKDF2 哈希、签名会话、登录限流。

设计要点：
- 密码只存 PBKDF2-HMAC-SHA256 哈希（随机盐，26 万次迭代），不存明文；
- 会话令牌 = 随机串，服务端保存令牌哈希 + 过期时间（data/sessions.json），可下线、可跨重启；
- 首次启动自动初始化默认管理员 admin / qwe123R!（仅在 users.json 不存在时写入）；
- 不依赖任何第三方库。
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

from . import env

USERS_FILE = os.path.join(env.DATA_DIR, "users.json")
SESSIONS_FILE = os.path.join(env.DATA_DIR, "sessions.json")
SESSION_TTL = 12 * 3600          # 12 小时
PBKDF2_ITER = 260_000
DEFAULT_USER = "admin"
DEFAULT_PASSWORD = "qwe123R!"

_lock = threading.Lock()
_fail_lock = threading.Lock()
_fails = {}          # ip -> {"n": 连续失败次数, "until": 解锁时间戳}

COOKIE_NAME = "vmsid"


# ---------------- 密码哈希 ----------------
def hash_password(password, iterations=PBKDF2_ITER, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, salt, dk.hex())


def verify_password(password, stored):
    try:
        algo, iters, salt, want = stored.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        got = hash_password(password, int(iters), salt).split("$", 3)[3]
    except Exception:  # noqa: BLE001
        return False
    return hmac.compare_digest(got, want)


# ---------------- 用户存储 ----------------
def _load_users():
    if not os.path.isfile(USERS_FILE):
        return {}
    try:
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            return (json.load(f) or {}).get("users", {})
    except Exception:  # noqa: BLE001
        return {}


def _save_users(users):
    tmp = USERS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"users": users}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, USERS_FILE)


def ensure_initialized():
    """首次启动时初始化默认管理员（已有 users.json 则不动）。"""
    with _lock:
        if os.path.isfile(USERS_FILE) and _load_users():
            return
        users = _load_users()
        if DEFAULT_USER not in users:
            users[DEFAULT_USER] = {
                "hash": hash_password(DEFAULT_PASSWORD),
                "role": "admin",
                "createdAt": time.strftime("%Y-%m-%d %H:%M:%S"),
                "pwdDefault": True,
            }
        _save_users(users)


def list_users():
    return sorted(_load_users().keys())


def change_password(username, old_pwd, new_pwd):
    if not new_pwd or len(new_pwd) < 6:
        return False, "新密码至少 6 位"
    with _lock:
        users = _load_users()
        u = users.get(username)
        if not u:
            return False, "用户不存在"
        if not verify_password(old_pwd or "", u["hash"]):
            return False, "当前密码不正确"
        u["hash"] = hash_password(new_pwd)
        u["pwdDefault"] = False
        u["pwdChangedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _save_users(users)
    return True, "密码已修改，请用新密码重新登录"


def reset_password(username, new_pwd):
    """管理员重置（命令行 --reset-password 使用）。"""
    if len(new_pwd or "") < 6:
        return False, "新密码至少 6 位"
    with _lock:
        users = _load_users()
        if username not in users:
            return False, "用户不存在: %s" % username
        users[username]["hash"] = hash_password(new_pwd)
        users[username]["pwdDefault"] = False
        _save_users(users)
    return True, "已重置 %s 的密码" % username


# ---------------- 会话 ----------------
def _load_sessions():
    if not os.path.isfile(SESSIONS_FILE):
        return {}
    try:
        with open(SESSIONS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f) or {}
        now = time.time()
        return {k: v for k, v in d.items() if isinstance(v, dict) and v.get("exp", 0) > now}
    except Exception:  # noqa: BLE001
        return {}


def _save_sessions(s):
    tmp = SESSIONS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False)
    os.replace(tmp, SESSIONS_FILE)


def _token_key(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(username):
    token = secrets.token_urlsafe(32)
    with _lock:
        s = _load_sessions()
        s[_token_key(token)] = {"user": username, "exp": time.time() + SESSION_TTL,
                                "at": time.time()}
        _save_sessions(s)
    return token


def session_user(token):
    if not token:
        return None
    with _lock:
        s = _load_sessions()
        info = s.get(_token_key(token))
        if not info:
            return None
        if info.get("exp", 0) <= time.time():
            s.pop(_token_key(token), None)
            _save_sessions(s)
            return None
        return info.get("user")


def destroy_session(token):
    if not token:
        return
    with _lock:
        s = _load_sessions()
        if s.pop(_token_key(token), None) is not None:
            _save_sessions(s)


# ---------------- 登录限流 ----------------
def _client_blocked(ip):
    with _fail_lock:
        rec = _fails.get(ip)
        if not rec:
            return 0
        if rec.get("until", 0) > time.time():
            return int(rec["until"] - time.time()) + 1
        if rec.get("until", 0):
            _fails.pop(ip, None)
        return 0


def _note_fail(ip):
    with _fail_lock:
        rec = _fails.setdefault(ip, {"n": 0, "until": 0})
        rec["n"] += 1
        if rec["n"] >= 5:
            rec["until"] = time.time() + 60
            rec["n"] = 0


def _note_ok(ip):
    with _fail_lock:
        _fails.pop(ip, None)


def login(username, password, ip=""):
    """返回 (ok, token_or_msg)。"""
    wait = _client_blocked(ip)
    if wait:
        return False, "失败次数过多，请 %d 秒后再试" % wait
    username = (username or "").strip()
    users = _load_users()
    u = users.get(username)
    if not u or not verify_password(password or "", u.get("hash", "")):
        _note_fail(ip)
        return False, "账号或密码不正确"
    _note_ok(ip)
    return True, create_session(username)


def is_default_password(username):
    u = _load_users().get(username) or {}
    return bool(u.get("pwdDefault"))
