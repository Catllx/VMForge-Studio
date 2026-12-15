"""Windows 小工具：安全删除到回收站。"""
import ctypes
import os

FO_DELETE = 3
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", ctypes.c_int),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


def move_to_recycle(path):
    """把文件/目录移入回收站（可撤销）。返回是否成功。"""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        return False
    try:
        op = SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = FO_DELETE
        op.pFrom = path + "\0\0"
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return res == 0
    except Exception:  # noqa: BLE001
        return False


def empty_recycle_bin():
    """清空回收站（不可撤销）。SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND。"""
    try:
        flags = 0x00000001 | 0x00000002 | 0x00000004
        rc = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, flags)
        # 0 = 成功；0x8000FFFF / -2147418113 表示回收站本来就是空的
        if rc == 0 or rc in (-2147418113, 0x8000FFFF):
            return True, "回收站已清空"
        return False, "清空回收站失败（代码 %s）" % rc
    except Exception as e:  # noqa: BLE001
        return False, "清空回收站异常: %s" % e
