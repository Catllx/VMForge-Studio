"""极简 WebSocket ↔ TCP 代理：把浏览器的 noVNC 连接桥到本机虚拟机的 VNC 端口。

只做一件事：握手、解帧、双向搬运字节。VNC 协议本身（含密码认证、画面解码）
全部交给前端 noVNC 处理，服务端不解析 RFB，所以不存在协议兼容问题。
"""
import base64
import hashlib
import os
import socket
import struct
import threading
import time

LOG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs", "wsproxy.log")


def _dbg(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), msg))
    except OSError:
        pass

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def handshake(handler):
    """完成 WebSocket 握手，返回 True 表示可以开始搬运数据。"""
    key = handler.headers.get("Sec-WebSocket-Key")
    if not key:
        handler.send_error(400, "missing Sec-WebSocket-Key")
        return False
    accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
    handler.send_response(101, "Switching Protocols")
    handler.send_header("Upgrade", "websocket")
    handler.send_header("Connection", "Upgrade")
    handler.send_header("Sec-WebSocket-Accept", accept)
    # Chrome 要求：客户端请求了子协议，服务端必须明确选一个，否则直接 1006 断开。
    # noVNC 默认请求 'binary'，这里原样回显即可。
    proto = handler.headers.get("Sec-WebSocket-Protocol")
    if proto:
        handler.send_header("Sec-WebSocket-Protocol", proto.split(",")[0].strip())
    handler.end_headers()
    handler.wfile.flush()
    return True


def _recv_exact(sock, n, buf):
    while len(buf[0]) < n:
        chunk = sock.recv(65536)
        if not chunk:
            return None
        buf[0] += chunk
    out, buf[0] = buf[0][:n], buf[0][n:]
    return out


def _read_frame(sock, buf):
    """读一个 WebSocket 帧，返回 (opcode, payload)；连接结束返回 (None, b"")。"""
    head = _recv_exact(sock, 2, buf)
    if not head:
        return None, b""
    b1, b2 = head[0], head[1]
    opcode = b1 & 0x0F
    masked = b2 & 0x80
    length = b2 & 0x7F
    if length == 126:
        ext = _recv_exact(sock, 2, buf)
        if not ext:
            return None, b""
        length = struct.unpack(">H", ext)[0]
    elif length == 127:
        ext = _recv_exact(sock, 8, buf)
        if not ext:
            return None, b""
        length = struct.unpack(">Q", ext)[0]
    mask = b""
    if masked:
        mask = _recv_exact(sock, 4, buf)
        if not mask:
            return None, b""
    payload = _recv_exact(sock, length, buf) if length else b""
    if payload is None:
        return None, b""
    if mask:
        payload = bytes(payload[i] ^ mask[i % 4] for i in range(len(payload)))
    return opcode, payload


def _frame(payload, opcode=0x2):
    n = len(payload)
    if n < 126:
        head = struct.pack(">BB", 0x80 | opcode, n)
    elif n < 65536:
        head = struct.pack(">BBH", 0x80 | opcode, 126, n)
    else:
        head = struct.pack(">BBQ", 0x80 | opcode, 127, n)
    return head + payload


def proxy(handler, target_port, on_close=None):
    """把当前 HTTP 连接升级为 WebSocket，并与 127.0.0.1:target_port 双向转发。"""
    if not handshake(handler):
        return
    ws = handler.connection
    _dbg("handshake ok, target port %s" % target_port)
    try:
        tcp = socket.create_connection(("127.0.0.1", int(target_port)), timeout=8)
        _dbg("tcp connected to vnc")
    except OSError as e:
        _dbg("tcp connect failed: %s" % e)
        handler.log_message("vnc 连接失败: %s", e)
        try:
            ws.sendall(_frame(("vnc connect failed: %s" % e).encode(), 0x1))
            ws.sendall(_frame(b"", 0x8))
        except OSError:
            pass
        return

    tcp.settimeout(None)
    ws.settimeout(None)
    stop = threading.Event()
    buf = [b""]

    def tcp_to_ws():
        try:
            while not stop.is_set():
                data = tcp.recv(65536)
                if not data:
                    _dbg("vnc closed")
                    break
                ws.sendall(_frame(data))
        except OSError:
            pass
        finally:
            stop.set()
            try:
                ws.sendall(_frame(b"", 0x8))
            except OSError:
                pass

    t = threading.Thread(target=tcp_to_ws, daemon=True)
    t.start()

    try:
        while not stop.is_set():
            opcode, payload = _read_frame(ws, buf)
            _dbg("ws frame opcode=%s len=%s" % (opcode, len(payload) if payload else 0))
            if opcode is None:
                break
            if opcode == 0x8:  # close
                break
            if opcode == 0x9:  # ping
                ws.sendall(_frame(payload, 0xA))
                continue
            if opcode == 0xA:  # pong
                continue
            if payload:
                tcp.sendall(payload)
    except OSError:
        pass
    finally:
        _dbg("closing bridge")
        stop.set()
        for s in (tcp, ws):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                s.close()
            except OSError:
                pass
        if on_close:
            try:
                on_close()
            except Exception:  # noqa: BLE001
                pass
