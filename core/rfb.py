"""极简 VNC(RFB 3.8) 客户端：只做两件事——VNC 密码认证 + 向虚拟机注入键盘/鼠标事件。

为什么不用 vmcli sendKeySequence：实测它只能敲可打印字符，回车/ESC/方向键/组合键都发不出去
（"\n" 会被当成两个字符反斜杠+n 敲进客户机）。Workstation 自带的 VNC 服务则完整支持
X11 keysym 键事件，所以自动化应答、Debian 引导参数注入都走这里。

纯标准库实现（含一个小 DES，用于 VNC 挑战应答），不引入第三方依赖。
"""
import socket
import struct
import time

# ---------------- DES（只用于 VNC 认证的低 56 位密钥 ECB 加密） ----------------
_IP = [58, 50, 42, 34, 26, 18, 10, 2, 60, 52, 44, 36, 28, 20, 12, 4,
       62, 54, 46, 38, 30, 22, 14, 6, 64, 56, 48, 40, 32, 24, 16, 8,
       57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3,
       61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7]
_FP = [40, 8, 48, 16, 56, 24, 64, 32, 39, 7, 47, 15, 55, 23, 63, 31,
       38, 6, 46, 14, 54, 22, 62, 30, 37, 5, 45, 13, 53, 21, 61, 29,
       36, 4, 44, 12, 52, 20, 60, 28, 35, 3, 43, 11, 51, 19, 59, 27,
       34, 2, 42, 10, 50, 18, 58, 26, 33, 1, 41, 9, 49, 17, 57, 25]
_E = [32, 1, 2, 3, 4, 5, 4, 5, 6, 7, 8, 9, 8, 9, 10, 11,
      12, 13, 12, 13, 14, 15, 16, 17, 16, 17, 18, 19, 20, 21, 20, 21,
      22, 23, 24, 25, 24, 25, 26, 27, 28, 29, 28, 29, 30, 31, 32, 1]
_P = [16, 7, 20, 21, 29, 12, 28, 17, 1, 15, 23, 26, 5, 18, 31, 10,
      2, 8, 24, 14, 32, 27, 3, 9, 19, 13, 30, 6, 22, 11, 4, 25]
_PC1 = [57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18, 10, 2,
        59, 51, 43, 35, 27, 19, 11, 3, 60, 52, 44, 36, 63, 55, 47, 39,
        31, 23, 15, 7, 62, 54, 46, 38, 30, 22, 14, 6, 61, 53, 45, 37,
        29, 21, 13, 5, 28, 20, 12, 4]
_PC2 = [14, 17, 11, 24, 1, 5, 3, 28, 15, 6, 21, 10, 23, 19, 12, 4,
        26, 8, 16, 7, 27, 20, 13, 2, 41, 52, 31, 37, 47, 55, 30, 40,
        51, 45, 33, 48, 44, 49, 39, 56, 34, 53, 46, 42, 50, 36, 29, 32]
_SHIFTS = [1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1]
_SBOX = [
    [14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7,
     0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
     4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0,
     15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13],
    [15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10,
     3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5,
     0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15,
     13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9],
    [10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8,
     13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
     13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7,
     1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12],
    [7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15,
     13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
     10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4,
     3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14],
    [2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9,
     14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
     4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14,
     11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3],
    [12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11,
     10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
     9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6,
     4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13],
    [4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1,
     13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
     1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2,
     6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12],
    [13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7,
     1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
     7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8,
     2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11],
]


def _bits(data, table):
    """按 table（1 起始的位号）从 data（字节串）取位，返回 0/1 列表。"""
    n = len(data) * 8
    out = []
    for t in table:
        b = data[(t - 1) // 8]
        out.append((b >> (7 - (t - 1) % 8)) & 1)
    return out


def _from_bits(bits):
    out = bytearray()
    for i in range(0, len(bits), 8):
        v = 0
        for b in bits[i:i + 8]:
            v = (v << 1) | b
        out.append(v)
    return bytes(out)


def _des_subkeys(key8):
    k = _bits(key8, _PC1)
    c, d = k[:28], k[28:]
    sub = []
    for s in _SHIFTS:
        c = c[s:] + c[:s]
        d = d[s:] + d[:s]
        sub.append(_bits(_from_bits(c + d), _PC2))
    return sub


def des_encrypt_block(key8, block8):
    """标准 DES ECB 加密一个 8 字节分组。"""
    sub = _des_subkeys(key8)
    bits = _bits(block8, _IP)
    left, right = bits[:32], bits[32:]
    for k in sub:
        e = [right[i - 1] for i in _E]
        x = [a ^ b for a, b in zip(e, k)]
        s_out = []
        for i in range(8):
            six = x[i * 6:i * 6 + 6]
            row = (six[0] << 1) | six[5]
            col = (six[1] << 3) | (six[2] << 2) | (six[3] << 1) | six[4]
            v = _SBOX[i][row * 16 + col]
            s_out += [(v >> 3) & 1, (v >> 2) & 1, (v >> 1) & 1, v & 1]
        f = [s_out[i - 1] for i in _P]
        new_right = [a ^ b for a, b in zip(left, f)]
        left, right = right, new_right
    return _from_bits(_bits(_from_bits(right + left), _FP))


def vnc_challenge_response(password, challenge16):
    """VNC 认证：密码逐字节位反转成 DES 密钥，对 16 字节挑战做两块 ECB 加密。"""
    pw = (password or "").encode("latin-1", "replace")[:8].ljust(8, b"\x00")
    key = bytes(int("{:08b}".format(b)[::-1], 2) for b in pw)
    return des_encrypt_block(key, challenge16[:8]) + des_encrypt_block(key, challenge16[8:16])


# ---------------- X11 keysym ----------------
KEYSYM = {
    "\n": 0xFF0D, "\r": 0xFF0D, "\t": 0xFF09, "\x1b": 0xFF1B, "\b": 0xFF08, " ": 0x20,
}
NAMED = {
    "enter": 0xFF0D, "return": 0xFF0D, "tab": 0xFF09, "esc": 0xFF1B, "escape": 0xFF1B,
    "backspace": 0xFF08, "delete": 0xFFFF, "del": 0xFFFF, "home": 0xFF50, "end": 0xFF57,
    "up": 0xFF52, "down": 0xFF54, "left": 0xFF51, "right": 0xFF53,
    "pageup": 0xFF55, "pagedown": 0xFF56, "f10": 0xFFC7, "f2": 0xFFBF, "f1": 0xFFBE,
    "ctrl": 0xFFE3, "shift": 0xFFE1, "alt": 0xFFE9,
}


_SHIFTED = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8",
    "(": "9", ")": "0", "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\",
    ":": ";", '"': "'", "<": ",", ">": ".", "?": "/", "~": "`",
}
SHIFT_L = 0xFFE1


def _keysym_for(ch):
    """返回 (keysym, 是否需要按 Shift)。

    实测 Workstation VNC 对 X11 keysym 的映射只覆盖"未按 Shift"的键位，
    直接发 '(' 会敲出 '9'。所以这里把需要 Shift 的符号/大写字母拆成
    未按 Shift 的键位 + 显式 Shift 修饰键。
    """
    if ch in KEYSYM:
        return KEYSYM[ch], False
    if ch in _SHIFTED:
        base = _SHIFTED[ch]
        return ord(base), True
    if "A" <= ch <= "Z":
        return ord(ch.lower()), True
    o = ord(ch)
    if 0x20 <= o <= 0x7E:
        return o, False
    return None, False


class VncError(RuntimeError):
    pass


class VncClient:
    """连接到 Workstation 的 VNC 端口（默认 127.0.0.1:590x），发送键鼠事件。"""

    def __init__(self, port, password="", host="127.0.0.1", timeout=8.0):
        self.sock = socket.create_connection((host, int(port)), timeout=timeout)
        self.sock.settimeout(timeout)
        self.buf = b""
        self._handshake(password)

    # ---- 基础收发 ----
    def _recv(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise VncError("VNC 连接被关闭")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send(self, data):
        self.sock.sendall(data)

    # ---- 握手 ----
    def _handshake(self, password):
        ver = self._recv(12)
        if not ver.startswith(b"RFB "):
            raise VncError("不是 VNC 服务: %r" % ver[:12])
        self._send(b"RFB 003.008\n")
        n = self._recv(1)[0]
        if n == 0:
            ln = struct.unpack(">I", self._recv(4))[0]
            raise VncError(self._recv(ln).decode("utf-8", "replace"))
        types = self._recv(n)
        if 2 not in types:
            if 1 in types:
                self._send(b"\x01")
            else:
                raise VncError("VNC 不支持认证类型: %r" % (types,))
        else:
            self._send(b"\x02")
            chal = self._recv(16)
            self._send(vnc_challenge_response(password, chal))
            res = struct.unpack(">I", self._recv(4))[0]
            if res != 0:
                reason = b""
                try:
                    self.sock.settimeout(0.5)
                    ln = struct.unpack(">I", self._recv(4))[0]
                    reason = self._recv(ln)
                except Exception:  # noqa: BLE001
                    pass
                raise VncError("VNC 认证失败（密码不对？）: %s" % reason.decode("utf-8", "replace"))
        # ClientInit: shared=1
        self._send(b"\x01")
        hdr = self._recv(24)
        self.width, self.height = struct.unpack(">HH", hdr[:4])
        self._name = self._recv(struct.unpack(">I", hdr[20:24])[0]).decode("utf-8", "replace")

    # ---- 输入事件 ----
    def key(self, keysym, down):
        self._send(struct.pack(">BBxxI", 4, 1 if down else 0, keysym))

    def tap(self, keysym, mods=()):
        for m in mods:
            self.key(m, True)
        self.key(keysym, True)
        time.sleep(0.03)
        self.key(keysym, False)
        for m in reversed(mods):
            self.key(m, False)

    def type_text(self, text, delay=0.02):
        """把文本敲进去：支持 \\n \\t \\x1b 以及 <enter>/<esc>/<tab>/<up> 等记号，
        修饰键组合写成 <ctrl-c> / <alt-f2>。返回实际敲入（无法映射的字符会被跳过）。"""
        i = 0
        typed = []
        while i < len(text):
            ch = text[i]
            if ch == "<":
                j = text.find(">", i)
                if j > 0:
                    name = text[i + 1:j].strip().lower()
                    mods = []
                    while "-" in name:
                        m, _, name = name.partition("-")
                        if m in ("ctrl", "shift", "alt"):
                            mods.append(NAMED[m])
                        else:
                            mods = []
                            break
                    ks = NAMED.get(name)
                    if ks is None and len(name) == 1:
                        ks, sh = _keysym_for(name)
                        if sh:
                            mods.append(SHIFT_L)
                        ks = ks or None
                    if ks:
                        self.tap(ks, mods)
                        typed.append(text[i:j + 1])
                        i = j + 1
                        time.sleep(delay)
                        continue
            ks, sh = _keysym_for(ch)
            if ks:
                self.tap(ks, (SHIFT_L,) if sh else ())
                typed.append(ch)
            i += 1
            time.sleep(delay)
        return "".join(typed)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
