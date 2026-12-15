"""首次部署 / 迁移后的初始化自检（供 setup.bat 调用，纯标准库）。

检查：Python 版本、VMware 工具链、程序与数据目录、端口占用、管理账号初始化状态。
不做任何写操作（除 env 模块导入时自动创建 data/ 等目录）。
"""
import json
import os
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import env  # noqa: E402

OK, WARN, BAD = "[OK]  ", "[提示]", "[错误]"


def main():
    print("=" * 62)
    print(" VMForge Studio 2.0.0 · 首次部署自检")
    print("=" * 62)
    fatal = 0
    py = sys.version_info
    if py >= (3, 9):
        print("%s Python %d.%d.%d" % (OK, py.major, py.minor, py.micro))
    else:
        print("%s Python 版本过低（需 3.9+）：%d.%d" % (BAD, py.major, py.minor))
        fatal += 1

    print("%s 程序目录 %s" % (OK, env.BASE))
    for label, path in (("数据目录", env.DATA_DIR), ("日志目录", env.LOG_DIR),
                        ("应答目录", env.SEED_DIR), ("默认 VM 目录", env.VM_ROOT)):
        print("%s %s %s" % (OK if os.path.isdir(path) else WARN, label, path))

    ws = env.detect_workstation()
    if ws:
        print("%s VMware Workstation 安装目录 %s" % (OK, ws))
    else:
        print("%s 未自动探测到 VMware Workstation；登录后可在「首次配置 / 设置」里手动指定" % WARN)
    for tool in ("vmrun.exe", "vmcli.exe", "vmware-vdiskmanager.exe", "mkisofs.exe"):
        try:
            p = env.tool(tool)
            print("%s %-26s %s" % (OK if os.path.isfile(p) else WARN, tool, p))
        except Exception as e:  # noqa: BLE001
            print("%s %-26s %s" % (WARN, tool, e))

    users = os.path.join(env.DATA_DIR, "users.json")
    if os.path.isfile(users):
        try:
            with open(users, encoding="utf-8") as f:
                names = list((json.load(f).get("users") or {}).keys())
            print("%s 管理账号已初始化：%s" % (OK, ", ".join(names) or "无"))
        except Exception:  # noqa: BLE001
            print("%s 管理账号文件存在但读取失败，服务启动时会自动重建" % WARN)
    else:
        print("%s 管理账号尚未初始化；首次启动服务会自动创建 admin / qwe123R!" % WARN)

    s = env.settings()
    print("%s 配置：VMware 目录=%s；VM 根目录=%s；ISO 目录=%s；setupDone=%s" %
          (OK, s.get("vmwareDir") or "(自动探测)", s.get("vmRoots"), s.get("isoDirs"), s.get("setupDone")))
    health = env.path_health()
    # 与界面横幅、服务启动日志共用同一套判定，避免三处口径不一致
    env_problems = env.env_issues(health=health)
    if env_problems:
        print("-" * 62)
        print(" 环境检查（界面顶部横幅会同步显示，并给出处理入口）")
        for it in env_problems:
            print("%s %s" % (BAD if it["level"] == "error" else WARN, it["msg"]))
            print("        → %s" % it["hint"])

    sock = socket.socket()
    try:
        sock.bind(("0.0.0.0", 58888))
        print("%s 管理端口 58888 空闲" % OK)
    except OSError:
        print("%s 管理端口 58888 已被占用（若服务已在运行属正常）" % WARN)
    finally:
        sock.close()

    print("-" * 62)
    if fatal:
        print("自检未通过：%d 项致命问题，请先处理再双击 run.bat" % fatal)
        return 1
    if env_problems:
        critical = sum(1 for i in env_problems if i["level"] == "error")
        print("!! 注意：发现 %d 项环境问题（%d 项关键）。启动后界面顶部会显示红色横幅，"
              "点「去设置」即可处理；不处理时创建/开关机等功能可能不可用。"
              % (len(env_problems), critical))
    print("自检完成。双击 run.bat 启动，浏览器打开 http://127.0.0.1:58888/login")
    print("默认管理账号 admin / qwe123R!（登录后请修改）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
