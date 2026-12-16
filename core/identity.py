"""克隆后 Linux 系统身份初始化：firstboot 脚本注入、身份 seed ISO、报告回收。

思路（零新依赖、不改文件系统/LVM UUID）：
1. 无人值守安装时把 `/usr/local/sbin/vmforge-identity` 和对应的 systemd 服务装进目标系统；
2. 克隆完成后给克隆机挂一张卷标为 `VMFIDENT` 的小 ISO（identity.env：新主机名、新 MAC、
   新 IP、回调地址、一次性 token）；
3. 克隆机首次启动，vmforge-identity 读光盘 -> 重写主机名 / machine-id / SSH Host Keys /
   网络配置 -> 把结果（含 fstab UUID、PARTUUID、LVM UUID 的只读检查）POST 回宿主机；
4. 宿主机按 token 收报告，前端/接口可查。服务进程每次启动只应用一次（token 去重）。
"""
import base64
import json
import os
import secrets
import threading
import time

from . import env
from .env import MKISOFS, run

FIRSTBOOT_PATH = "/usr/local/sbin/vmforge-identity"
UNIT_NAME = "vmforge-identity.service"
INSTALL_REPORT_PATH = "/usr/local/sbin/vmforge-install-report"
INSTALL_REPORT_UNIT_NAME = "vmforge-install-report.service"
REPORTS_FILE = os.path.join(env.DATA_DIR, "identity_reports.json")
SEED_LABEL = "VMFIDENT"
CALLBACK_PORT = 58889

# 全新安装（非克隆）完成后，由装好的系统首次启动回报宿主机：
# 只要系统真的重启进入装好的系统并连上网络，就会回调；端口/安装器阶段不会再误报。
INSTALL_REPORT_SH = r"""#!/bin/bash
# vmforge-install-report —— 全新安装的系统首次启动时回报宿主机（VMForge Studio 写入）
set -u
LOG=/var/log/vmforge-install-report.log
STATE=/var/lib/vmforge
TOKEN="__VMFORGE_INSTALL_TOKEN__"
URL="__VMFORGE_INSTALL_URL__"
mkdir -p "$STATE"
exec >>"$LOG" 2>&1
echo "=== $(date '+%F %T') install report start (token=$TOKEN) ==="
[ -n "$TOKEN" ] && [ -n "$URL" ] || { echo "no token/url"; exit 0; }
[ -f "$STATE/install-reported" ] && { echo "already reported"; exit 0; }
ok_net=0
for i in $(seq 1 30); do
  if ip -4 addr show scope global 2>/dev/null | grep -q "inet "; then ok_net=1; break; fi
  sleep 2
done
if [ "$ok_net" != "1" ]; then echo "network not ready, retry later"; exit 1; fi
HOST="$(hostname 2>/dev/null || echo unknown)"
IPADDR="$(ip -4 -o addr show scope global 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1)"
OSNAME="$(. /etc/os-release 2>/dev/null && echo "${PRETTY_NAME:-${ID:-Linux}}")"
OSNAME="$(printf '%s' "$OSNAME" | tr '&\n\r' '   ')"
Q="kind=install&token=$TOKEN&hostname=$HOST&ip=$IPADDR&os=$OSNAME"

post_report() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsS -m 6 -X POST "$URL" -H 'Content-Type: application/x-www-form-urlencoded' \
      --data-urlencode "kind=install" --data-urlencode "token=$TOKEN" \
      --data-urlencode "hostname=$HOST" --data-urlencode "ip=$IPADDR" \
      --data-urlencode "os=$OSNAME" >/dev/null 2>&1
    return $?
  fi
  if command -v wget >/dev/null 2>&1; then
    wget -q -T 6 -O /dev/null --header='Content-Type: application/x-www-form-urlencoded' \
      --post-data="$Q" "$URL" >/dev/null 2>&1
    return $?
  fi
  if command -v python3 >/dev/null 2>&1; then
    python3 -c 'import sys,urllib.request; urllib.request.urlopen(urllib.request.Request(sys.argv[1],data=sys.argv[2].encode(),headers={"Content-Type":"application/x-www-form-urlencoded"}),timeout=6).read()' "$URL" "$Q" >/dev/null 2>&1
    return $?
  fi
  local hostport="${URL#http://}" host path hp pp bodylen resp
  host="${hostport%%/*}"
  path="/${hostport#*/}"
  hp="${host%%:*}"
  pp="${host##*:}"
  bodylen=${#Q}
  exec 3<>"/dev/tcp/$hp/$pp" 2>/dev/null || return 1
  printf 'POST %s HTTP/1.0\r\nHost: %s\r\nContent-Type: application/x-www-form-urlencoded\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s' "$path" "$host" "$bodylen" "$Q" >&3 || { exec 3>&- 3<&-; return 1; }
  resp="$(head -n 1 <&3 2>/dev/null)"
  exec 3>&- 3<&-
  case "$resp" in *" 200 "*) return 0;; *) return 1;; esac
}

ok=0
for i in $(seq 1 8); do
  if post_report; then
    ok=1; break
  fi
  sleep 2
done
echo "install report ok=$ok host=$HOST ip=$IPADDR os=$OSNAME"
if [ "$ok" = "1" ]; then touch "$STATE/install-reported"; exit 0; fi
exit 1
"""

INSTALL_REPORT_UNIT = """[Unit]
Description=VMForge install completion report
After=network.target
ConditionPathExists=!/var/lib/vmforge/install-reported
StartLimitIntervalSec=0

[Service]
Type=simple
ExecStart=/usr/local/sbin/vmforge-install-report
Restart=on-failure
RestartSec=8

[Install]
WantedBy=multi-user.target
"""

# ---------------- firstboot 脚本（目标系统内执行，bash） ----------------
FIRSTBOOT_SH = r"""#!/bin/bash
# vmforge-identity —— 克隆机首次启动时应用新身份（由 VMForge Studio 注入）
set -u
LOG=/var/log/vmforge-identity.log
STATE=/var/lib/vmforge
mkdir -p "$STATE"
exec >>"$LOG" 2>&1
echo "=== $(date '+%F %T') vmforge-identity start ==="

DEV=""
for d in /dev/sr0 /dev/sr1 /dev/sr2 /dev/sr3 /dev/cdrom; do
  [ -b "$d" ] || continue
  lbl=$(blkid -o value -s LABEL "$d" 2>/dev/null || true)
  if [ "$lbl" = "VMFIDENT" ]; then DEV="$d"; break; fi
done
if [ -z "$DEV" ]; then echo "no VMFIDENT media, nothing to do"; exit 0; fi

MNT=/run/vmforge-id
mkdir -p "$MNT"
mount -o ro "$DEV" "$MNT" 2>/dev/null || mount "$DEV" "$MNT" 2>/dev/null || { echo "mount failed"; exit 0; }
if [ ! -f "$MNT/identity.env" ]; then echo "no identity.env"; umount "$MNT" 2>/dev/null; exit 0; fi
. "$MNT/identity.env"

TOKEN="${IDENTITY_TOKEN:-}"
if [ -f "$STATE/identity.token" ] && [ "$(cat "$STATE/identity.token" 2>/dev/null)" = "$TOKEN" ]; then
  echo "token already applied: $TOKEN"
  umount "$MNT" 2>/dev/null
  exit 0
fi

OSID=""; OSNAME="unknown"
if [ -f /etc/os-release ]; then
  . /etc/os-release
  OSID="${ID:-}"; OSLIKE="${ID_LIKE:-}"; OSNAME="${PRETTY_NAME:-$OSID}"
fi

OLDHOST="$(hostname 2>/dev/null || echo unknown)"
NEWHOST="${NEW_HOSTNAME:-$OLDHOST}"

# ---- 1. 主机名 ----
hostnamectl set-hostname "$NEWHOST" 2>/dev/null || echo "$NEWHOST" > /etc/hostname
hostname "$NEWHOST" 2>/dev/null || true
if [ -f /etc/hosts ] && [ "$OLDHOST" != "$NEWHOST" ]; then
  sed -i "s/[[:<:]]${OLDHOST}[[:>:]]/${NEWHOST}/g" /etc/hosts 2>/dev/null || sed -i "s/${OLDHOST}/${NEWHOST}/g" /etc/hosts
fi
if [ -f /etc/hosts ] && ! grep -q "$NEWHOST" /etc/hosts; then
  echo "127.0.1.1 $NEWHOST" >> /etc/hosts
fi
echo "hostname: $OLDHOST -> $NEWHOST"

# ---- 2. machine-id ----
OLD_MID="$(cat /etc/machine-id 2>/dev/null || echo '')"
rm -f /etc/machine-id
touch /etc/machine-id
systemd-machine-id-setup >/dev/null 2>&1 || true
if [ ! -s /etc/machine-id ]; then
  if command -v dbus-uuidgen >/dev/null 2>&1; then
    dbus-uuidgen --ensure=/etc/machine-id
  else
    head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n' > /etc/machine-id
    echo >> /etc/machine-id
  fi
fi
if [ -d /var/lib/dbus ] || [ -e /var/lib/dbus/machine-id ]; then
  cp -f /etc/machine-id /var/lib/dbus/machine-id 2>/dev/null || true
fi
NEW_MID="$(cat /etc/machine-id 2>/dev/null || echo '')"
echo "machine-id: $OLD_MID -> $NEW_MID"

# ---- 3. SSH Host Keys ----
OLD_FP="$(for f in /etc/ssh/ssh_host_*_key.pub; do [ -f "$f" ] && echo "$(basename "$f") $(ssh-keygen -lf "$f" 2>/dev/null | awk '{print $2}')"; done)"
rm -f /etc/ssh/ssh_host_key /etc/ssh/ssh_host_key.pub /etc/ssh/ssh_host_*_key /etc/ssh/ssh_host_*_key.pub
ssh-keygen -A >/dev/null 2>&1 || true
NEW_FP="$(for f in /etc/ssh/ssh_host_*_key.pub; do [ -f "$f" ] && echo "$(basename "$f") $(ssh-keygen -lf "$f" 2>/dev/null | awk '{print $2}')"; done)"

# ---- 4. 网络配置（按发行版适配；默认按 seed 里的 IP/MAC 重写） ----
NEW_IP="${NEW_IP:-}"
NEW_CIDR="${NEW_CIDR:-}"
NEW_NETMASK="${NEW_NETMASK:-255.255.255.0}"
NEW_GATEWAY="${NEW_GATEWAY:-}"
NEW_DNS="${NEW_DNS:-8.8.8.8}"
NEW_MAC="${NEW_MAC:-}"
NET_APPLIED="skip"

all_ifaces() { ls /sys/class/net 2>/dev/null | grep -v '^lo$' || true; }
pick_iface() {
  local m="$1" i
  for i in $(all_ifaces); do
    local m2=""
    [ -r "/sys/class/net/$i/address" ] && m2="$(cat /sys/class/net/$i/address)"
    if [ -n "$m" ] && [ "$(echo "$m2" | tr 'A-Z' 'a-z')" = "$(echo "$m" | tr 'A-Z' 'a-z')" ]; then echo "$i"; return; fi
  done
  all_ifaces | head -1
}

apply_net_debian() {
  local ifc="$1" f=/etc/network/interfaces
  mkdir -p /etc/network/interfaces.d
  local out=/etc/network/interfaces.d/99-vmforge
  {
    echo "# vmforge identity"
    if [ -n "$NEW_IP" ]; then
      echo "auto $ifc"
      echo "iface $ifc inet static"
      echo "    address $NEW_IP"
      echo "    netmask $NEW_NETMASK"
      [ -n "$NEW_GATEWAY" ] && echo "    gateway $NEW_GATEWAY"
      echo "    dns-nameservers $(echo "$NEW_DNS" | tr ',' ' ')"
    else
      echo "auto $ifc"
      echo "iface $ifc inet dhcp"
    fi
  } > "$out"
  # 去掉主文件里对同一网卡的旧定义
  if [ -f "$f" ]; then
    awk -v ifc="$ifc" '
      BEGIN{skip=0}
      /^(auto|allow-hotplug|iface) /{ if ($0 ~ ("[[:space:]]" ifc "([[:space:]]|$)")) { skip=1; next } else { skip=0 } }
      skip && /^[[:space:]]/{ next }
      { skip=0; print }
    ' "$f" > "$f.vmforge" && cat "$f.vmforge" > "$f" && rm -f "$f.vmforge"
  fi
  if command -v ifreload >/dev/null 2>&1; then ifreload -a >/dev/null 2>&1 || true; else
    ifdown "$ifc" >/dev/null 2>&1 || true; ifup "$ifc" >/dev/null 2>&1 || true
  fi
  NET_APPLIED="debian-interfaces($ifc)"
}

apply_net_netplan() {
  local ifc="$1"
  mkdir -p /etc/netplan
  local f=/etc/netplan/99-vmforge.yaml
  {
    echo "network:"
    echo "  version: 2"
    echo "  ethernets:"
    echo "    $ifc:"
    if [ -n "$NEW_MAC" ]; then
      echo "      match:"
      echo "        macaddress: \"$NEW_MAC\""
    fi
    echo "      set-name: $ifc"
    if [ -n "$NEW_IP" ]; then
      echo "      dhcp4: false"
      echo "      addresses: [\"${NEW_CIDR:-$NEW_IP}\"]"
      if [ -n "$NEW_GATEWAY" ]; then
        echo "      routes:"
        echo "        - to: default"
        echo "          via: \"$NEW_GATEWAY\""
      fi
      local dnsyaml=""
      IFS=',' read -ra arr <<< "$NEW_DNS"
      for x in "${arr[@]}"; do dnsyaml="$dnsyaml\"$x\", "; done
      echo "      nameservers:"
      echo "        addresses: [${dnsyaml%, }]"
    else
      echo "      dhcp4: true"
    fi
  } > "$f"
  chmod 600 "$f"
  netplan apply >/dev/null 2>&1 || true
  NET_APPLIED="netplan($ifc)"
}

apply_net_nmcli() {
  local ifc="$1"
  local con
  con=$(nmcli -t -f NAME,DEVICE con show --active 2>/dev/null | grep -v ':lo$' | head -1 | cut -d: -f1)
  if [ -z "$con" ]; then
    con=$(nmcli -t -f NAME con show 2>/dev/null | head -1)
  fi
  [ -z "$con" ] && return 1
  [ -n "$NEW_MAC" ] && nmcli con mod "$con" 802-3-ethernet.mac-address "$NEW_MAC" >/dev/null 2>&1 || true
  nmcli con mod "$con" connection.interface-name "" >/dev/null 2>&1 || true
  if [ -n "$NEW_IP" ]; then
    nmcli con mod "$con" ipv4.method manual ipv4.addresses "${NEW_CIDR:-$NEW_IP}" ipv4.dns "${NEW_DNS}" ipv6.method ignore >/dev/null 2>&1 || true
    if [ -n "$NEW_GATEWAY" ]; then nmcli con mod "$con" ipv4.gateway "$NEW_GATEWAY" >/dev/null 2>&1 || true; fi
  else
    nmcli con mod "$con" ipv4.method auto ipv6.method ignore >/dev/null 2>&1 || true
  fi
  nmcli con up "$con" >/dev/null 2>&1 || true
  NET_APPLIED="nmcli($con)"
  return 0
}

IFACE="$(pick_iface "$NEW_MAC")"
echo "iface: $IFACE (mac=$NEW_MAC)"
if echo "$OSID $OSLIKE" | grep -qiE 'ubuntu'; then
  if command -v netplan >/dev/null 2>&1 && [ -d /etc/netplan ]; then apply_net_netplan "$IFACE"; else apply_net_debian "$IFACE"; fi
elif echo "$OSID $OSLIKE" | grep -qiE 'debian'; then
  if command -v netplan >/dev/null 2>&1 && [ -d /etc/netplan ] && ls /etc/netplan/*.yaml >/dev/null 2>&1; then apply_net_netplan "$IFACE"; else apply_net_debian "$IFACE"; fi
else
  if command -v nmcli >/dev/null 2>&1; then
    apply_net_nmcli "$IFACE" || true
  fi
  if [ "$NET_APPLIED" = "skip" ]; then
    # 老式 ifcfg 兜底（CentOS 7 / 麒麟 V10 早期）
    f=/etc/sysconfig/network-scripts/ifcfg-$IFACE
    if [ -d /etc/sysconfig/network-scripts ]; then
      {
        echo "# generated by vmforge-identity"
        echo "TYPE=Ethernet"
        echo "BOOTPROTO=$([ -n "$NEW_IP" ] && echo none || echo dhcp)"
        echo "NAME=$IFACE"
        echo "DEVICE=$IFACE"
        echo "ONBOOT=yes"
        [ -n "$NEW_MAC" ] && echo "HWADDR=$NEW_MAC"
        if [ -n "$NEW_IP" ]; then
          echo "IPADDR=$NEW_IP"
          echo "NETMASK=$NEW_NETMASK"
          echo "PREFIX=${NEW_CIDR##*/}"
          [ -n "$NEW_GATEWAY" ] && echo "GATEWAY=$NEW_GATEWAY"
          echo "DNS1=$(echo $NEW_DNS | cut -d, -f1)"
          echo "DNS2=$(echo $NEW_DNS | cut -d, -f2)"
        fi
      } > "$f"
      chmod 644 "$f"
      NET_APPLIED="ifcfg($IFACE)"
      systemctl restart network 2>/dev/null || systemctl restart NetworkManager 2>/dev/null || true
    fi
  fi
fi

# 等网络起来（最多 20 秒），供上报用
for i in $(seq 1 10); do
  ip -4 addr show scope global 2>/dev/null | grep -q "inet " && break
  sleep 2
done

# ---- 5. 只读检查：fstab 里 UUID 引用是否都能对上（不做修改） ----
FSTAB_MISMATCH="0"
if [ -f /etc/fstab ]; then
  for u in $(grep -oE 'UUID=[0-9a-fA-F-]{8,}' /etc/fstab | cut -d= -f2); do
    blkid -U "$u" >/dev/null 2>&1 || FSTAB_MISMATCH=$((FSTAB_MISMATCH+1))
  done
fi
FS_INFO="$(lsblk -no NAME,FSTYPE,UUID,PARTUUID,MOUNTPOINT 2>/dev/null | tr '\n' ';' | cut -c1-1500)"
LVM_INFO="$(lvs --noheadings -o lv_name,uuid 2>/dev/null | tr '\n' ';' | cut -c1-800)"
IP_NOW="$(ip -4 -o addr show scope global 2>/dev/null | awk '{print $2"="$4}' | tr '\n' ' ')"
SSH_ACTIVE="$(systemctl is-active sshd 2>/dev/null || systemctl is-active ssh 2>/dev/null || echo unknown)"

# ---- 6. 写本地报告 + 回调宿主机 ----
REPORT_JSON="$STATE/identity-report.json"
cat > "$REPORT_JSON" <<EOF
{
  "hostname": "$NEWHOST",
  "old_hostname": "$OLDHOST",
  "machine_id": "$NEW_MID",
  "old_machine_id": "$OLD_MID",
  "ssh_keys": "$(echo "$NEW_FP" | tr '\n' ';' | sed 's/"/\\"/g')",
  "old_ssh_keys": "$(echo "$OLD_FP" | tr '\n' ';' | sed 's/"/\\"/g')",
  "network": "$NET_APPLIED",
  "ip": "$IP_NOW",
  "os": "$OSNAME",
  "fstab_uuid_mismatch": "$FSTAB_MISMATCH",
  "fs": "$FS_INFO",
  "lvm": "$LVM_INFO",
  "sshd": "$SSH_ACTIVE",
  "applied_at": "$(date '+%F %T')"
}
EOF
echo "$TOKEN" > "$STATE/identity.token"
echo "local report written"

if [ -n "${REPORT_URL:-}" ] && command -v curl >/dev/null 2>&1; then
  ok=0
  for i in $(seq 1 12); do
    if curl -s -m 6 -X POST "$REPORT_URL" \
        -H 'Content-Type: application/x-www-form-urlencoded' \
        --data-urlencode "token=$TOKEN" \
        --data-urlencode "hostname=$NEWHOST" \
        --data-urlencode "old_hostname=$OLDHOST" \
        --data-urlencode "machine_id=$NEW_MID" \
        --data-urlencode "old_machine_id=$OLD_MID" \
        --data-urlencode "ssh_keys=$NEW_FP" \
        --data-urlencode "old_ssh_keys=$OLD_FP" \
        --data-urlencode "network=$NET_APPLIED" \
        --data-urlencode "ip=$IP_NOW" \
        --data-urlencode "os=$OSNAME" \
        --data-urlencode "fstab_uuid_mismatch=$FSTAB_MISMATCH" \
        --data-urlencode "fs=$FS_INFO" \
        --data-urlencode "lvm=$LVM_INFO" \
        --data-urlencode "sshd=$SSH_ACTIVE" >/dev/null 2>&1; then
      ok=1; break
    fi
    sleep 5
  done
  echo "report callback ok=$ok"
fi

umount "$MNT" 2>/dev/null || true
echo "=== done ==="
"""

UNIT_FILE = """[Unit]
Description=VMForge identity initialization (reads VMFIDENT seed media)
After=network-online.target local-fs.target
Wants=network-online.target
Before=sshd.service ssh.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/vmforge-identity
RemainAfterExit=yes
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
"""


def _b64(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def install_commands():
    """返回需要在目标系统 chroot 里执行的一串命令（幂等）。"""
    return [
        "mkdir -p /usr/local/sbin /var/lib/vmforge",
        "echo %s | base64 -d > %s" % (_b64(FIRSTBOOT_SH), FIRSTBOOT_PATH),
        "chmod 755 %s" % FIRSTBOOT_PATH,
        "echo %s | base64 -d > /etc/systemd/system/%s" % (_b64(UNIT_FILE), UNIT_NAME),
        "systemctl enable %s" % UNIT_NAME,
    ]


def install_report_commands(install_token="", report_url=""):
    """把「装完回报宿主机」的服务装机注入目标系统（仅全新安装且有 token 时）。"""
    if not install_token or not report_url:
        return []
    sh = (INSTALL_REPORT_SH
          .replace("__VMFORGE_INSTALL_TOKEN__", install_token)
          .replace("__VMFORGE_INSTALL_URL__", report_url))
    return [
        "mkdir -p /usr/local/sbin /var/lib/vmforge",
        "echo %s | base64 -d > %s" % (_b64(sh), INSTALL_REPORT_PATH),
        "chmod 755 %s" % INSTALL_REPORT_PATH,
        "echo %s | base64 -d > /etc/systemd/system/%s" % (_b64(INSTALL_REPORT_UNIT), INSTALL_REPORT_UNIT_NAME),
        "systemctl enable %s" % INSTALL_REPORT_UNIT_NAME,
    ]


def kickstart_post_lines(install_token="", report_url=""):
    lines = ["# ---- vmforge firstboot（克隆后身份初始化） ----"]
    lines += install_commands()
    report = install_report_commands(install_token, report_url)
    if report:
        lines += ["# ---- vmforge install-report（首次启动回报安装完成） ----"] + report
    return "\n".join(lines)


def autoinstall_late_commands(install_token="", report_url=""):
    cmds = ["curtin in-target -- sh -c '%s'" % c for c in install_commands()]
    cmds += ["curtin in-target -- sh -c '%s'" % c
             for c in install_report_commands(install_token, report_url)]
    return cmds


def preseed_late_command(install_token="", report_url=""):
    parts = ["in-target sh -c '%s'" % c for c in install_commands()]
    parts += ["in-target sh -c '%s'" % c
              for c in install_report_commands(install_token, report_url)]
    return "; ".join(parts)


# ---------------- 克隆用身份 seed ISO ----------------
def build_identity_seed(token, hostname, mac="", ip="", cidr="", netmask="", gateway="",
                        dns="", report_url="", out_dir=None):
    """生成卷标 VMFIDENT 的身份 seed ISO；返回 (iso路径, 错误)。"""
    work = out_dir or os.path.join(env.SEED_DIR, "_identity_" + token[:10])
    os.makedirs(work, exist_ok=True)
    lines = [
        "IDENTITY_TOKEN=%s" % token,
        "NEW_HOSTNAME=%s" % hostname,
        "NEW_MAC=%s" % (mac or ""),
        "NEW_IP=%s" % (ip or ""),
        "NEW_CIDR=%s" % (cidr or ""),
        "NEW_NETMASK=%s" % (netmask or "255.255.255.0"),
        "NEW_GATEWAY=%s" % (gateway or ""),
        "NEW_DNS=%s" % (dns or "223.5.5.5,114.114.114.114"),
        "REPORT_URL=%s" % (report_url or ""),
    ]
    with open(os.path.join(work, "identity.env"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    iso = os.path.join(work, "identity.iso")
    if os.path.isfile(iso):
        os.remove(iso)
    rc, out = run([MKISOFS, "-quiet", "-o", iso, "-V", SEED_LABEL, "-J", "-R", work], timeout=120)
    if rc != 0 or not os.path.isfile(iso):
        return None, "身份 seed ISO 制作失败: %s" % (out or "").strip()[:200]
    return iso, ""


# ---------------- 安装完成回报（内存态，与服务同进程） ----------------
_install_reports = {}
_install_lock = threading.Lock()
# 任意安装回报到达就唤醒等待循环，把"回报到达 → 被检测到"的延迟从固定轮询的
# 平均 1.5 秒压到接近 0；循环本身仍保留超时上限，唤醒丢失也不会漏判。
_install_wake = threading.Event()


def wait_install_activity(timeout):
    """等待"有新安装回报到达"或超时。返回后调用方应立即复查各 token。"""
    _install_wake.wait(float(timeout))
    _install_wake.clear()


def register_install(token, vm_name, vmx):
    with _install_lock:
        if len(_install_reports) > 200:
            old = sorted(_install_reports.items(), key=lambda kv: kv[1].get("registeredAt", 0))
            for k, _v in old[:len(_install_reports) - 100]:
                _install_reports.pop(k, None)
        _install_reports[token] = {
            "vm": vm_name, "vmx": vmx, "status": "waiting",
            "registeredAt": time.time(),
        }


def accept_install_report(fields):
    token = (fields.get("token") or "").strip()
    if not token:
        return False, "missing token"
    now = time.time()
    with _install_lock:
        rec = _install_reports.setdefault(token, {"vm": "", "vmx": "", "registeredAt": now})
        rec.update({
            "status": "received", "receivedAt": now,
            "hostname": fields.get("hostname", ""),
            "ip": (fields.get("ip") or "").strip(),
            "os": fields.get("os", ""),
        })
    env.log_event("安装完成回报: token=%s vm=%s host=%s ip=%s"
                  % (token, rec.get("vm", ""), rec.get("hostname", ""), rec.get("ip", "")))
    _install_wake.set()
    return True, "ok"


def get_install_report(token):
    with _install_lock:
        r = _install_reports.get(token)
        return {k: v for k, v in r.items() if k != "event"} if r else None


# ---------------- 单台 guest 操作回报（内存态，进程内一次性 waiter） ----------------
# 批量建用户/授权原来每台要 5 次 vmrun 往返（查 Tools、传脚本、执行、取输出、删文件），
# 单次 6~8 秒。这里让 guest 把合并输出直接 POST 回来，宿主机只做 1 次 vmrun 执行。
_exec_reports = {}
_exec_lock = threading.Lock()


def exec_report_url_for():
    """guest 执行完一步操作后把输出回传的地址。"""
    return "http://%s:%d/api/exec/report" % (_callback_host(), CALLBACK_PORT)


def register_exec(token):
    with _exec_lock:
        if len(_exec_reports) > 200:
            old = sorted(_exec_reports.items(), key=lambda kv: kv[1].get("registeredAt", 0))
            for k, _v in old[:len(_exec_reports) - 100]:
                _exec_reports.pop(k, None)
        rec = _exec_reports.get(token)
        if rec is None:
            rec = {"event": threading.Event()}
            _exec_reports[token] = rec
        rec.update({"status": "waiting", "fields": {}, "registeredAt": time.time()})
        return rec


def accept_exec_report(fields):
    token = (fields.get("token") or "").strip()
    if not token:
        return False, "missing token"
    with _exec_lock:
        rec = _exec_reports.setdefault(
            token, {"event": threading.Event(), "status": "waiting", "registeredAt": time.time()})
        rec["fields"] = dict(fields)
        rec["status"] = "received"
        rec["receivedAt"] = time.time()
        ev = rec["event"]
    ev.set()
    return True, "ok"


def wait_exec_report(token, timeout=10):
    """阻塞等待回报；取到即销毁，避免内存泄露。没等到返回空字典。"""
    with _exec_lock:
        rec = _exec_reports.get(token)
    if rec is None:
        return {}
    rec["event"].wait(max(0.0, float(timeout)))
    with _exec_lock:
        got = _exec_reports.pop(token, None)
        return dict(got.get("fields") or {}) if got else {}


# ---------------- 报告回收 ----------------
_lock = threading.Lock()
# 身份报告是文件持久化的；这个事件只用于把等待循环从定时轮询改成"到达即醒"
_identity_wake = threading.Event()


def _load_reports():
    if not os.path.isfile(REPORTS_FILE):
        return {}
    try:
        with open(REPORTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001
        return {}


def _save_reports(d):
    tmp = REPORTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REPORTS_FILE)


def new_token():
    return secrets.token_hex(8)


def register_pending(token, vm_name, vmx):
    """记录一次待回收的身份报告（不影响收报告本身）。"""
    with _lock:
        d = _load_reports()
        d.setdefault(token, {}).update({"vm": vm_name, "vmx": vmx, "requestedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
                                        "status": "waiting"})
        _save_reports(d)


def accept_report(fields):
    token = (fields.get("token") or "").strip()
    if not token:
        return False, "missing token"
    with _lock:
        d = _load_reports()
        rec = d.setdefault(token, {})
        rec.update({
            "status": "received",
            "receivedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
            "hostname": fields.get("hostname", ""),
            "old_hostname": fields.get("old_hostname", ""),
            "machine_id": fields.get("machine_id", ""),
            "old_machine_id": fields.get("old_machine_id", ""),
            "ssh_keys": fields.get("ssh_keys", ""),
            "old_ssh_keys": fields.get("old_ssh_keys", ""),
            "network": fields.get("network", ""),
            "ip": fields.get("ip", ""),
            "os": fields.get("os", ""),
            "fstab_uuid_mismatch": fields.get("fstab_uuid_mismatch", ""),
            "fs": fields.get("fs", ""),
            "lvm": fields.get("lvm", ""),
            "sshd": fields.get("sshd", ""),
        })
        _save_reports(d)
    env.log_event("身份报告已回收: token=%s vm=%s hostname=%s" % (token, rec.get("vm", ""), rec.get("hostname", "")))
    _identity_wake.set()
    return True, "ok"


def wait_identity_report(token, timeout=240, cancel=None):
    """等某台克隆机的身份报告；回报到达立即返回，不再固定 4 秒轮询一次。

    报告本身持久化在文件里，服务重启后仍可读；事件只负责把等待从"定时轮询"
    变成"到达即醒"，超时上限不变。
    """
    deadline = time.time() + float(timeout)
    while time.time() < deadline:
        r = get_report(token)
        if r and r.get("status") == "received":
            return r
        if cancel is not None and cancel.is_set():
            return None
        _identity_wake.wait(min(2.0, max(0.05, deadline - time.time())))
        _identity_wake.clear()
    return None


def get_report(token):
    return _load_reports().get(token)


def evaluate(report):
    """把原始报告转成逐项结论（用于界面展示）。未知就是未知。"""
    if not report or report.get("status") != "received":
        return {"status": "waiting", "items": []}
    items = []

    def add(name, ok, detail):
        items.append({"name": name, "ok": ok, "detail": detail})

    host_ok = bool(report.get("hostname")) and report.get("hostname") != report.get("old_hostname")
    add("hostname", host_ok, "%s → %s" % (report.get("old_hostname") or "?", report.get("hostname") or "?"))
    mid_ok = bool(report.get("machine_id")) and report.get("machine_id") != report.get("old_machine_id")
    add("machine-id", mid_ok, (report.get("machine_id") or "")[:32])
    keys_ok = bool(report.get("ssh_keys")) and report.get("ssh_keys") != report.get("old_ssh_keys")
    add("SSH Host Keys", keys_ok, "已重新生成" if keys_ok else "与原来相同或未取到")
    net_ok = bool(report.get("network")) and report.get("network") != "skip"
    add("网络配置", net_ok, report.get("network") or "未识别")
    add("IP 地址", bool(report.get("ip")), (report.get("ip") or "未知").strip())
    try:
        mis = int(report.get("fstab_uuid_mismatch") or 0)
    except ValueError:
        mis = -1
    add("fstab UUID 引用", mis == 0, "全部匹配（文件系统 UUID 保持不变）" if mis == 0 else "有 %s 项对不上" % report.get("fstab_uuid_mismatch"))
    add("LVM UUID", True, (report.get("lvm") or "(无 LVM)").strip()[:120])
    sshd_raw = (report.get("sshd") or "").strip()
    sshd = sshd_raw.splitlines()[0] if sshd_raw else "未知"
    add("sshd", sshd == "active", sshd)
    return {"status": "received", "items": items,
            "hostname": report.get("hostname"), "os": report.get("os"),
            "receivedAt": report.get("receivedAt"), "raw": report}


def _callback_host(net=None):
    """宿主机回调地址：优先按本次虚拟机所在虚拟网络（NAT/仅主机）取 hostIp。"""
    nets = env.read_vmnet_conf()
    host_ip = ""
    cand = None
    if isinstance(net, dict):
        cand = net
    elif isinstance(net, str):
        cand = next((v for v in nets.values() if v.get("type") == net), None)
    if cand:
        host_ip = cand.get("hostIp") or cand.get("gateway") or ""
    if not host_ip:
        nat = nets.get("vmnet8") or {}
        host_ip = nat.get("hostIp") or nat.get("gateway")
    if not host_ip:
        raise RuntimeError("未读取到 NAT 宿主机地址，请检查 VMware 虚拟网络配置 / "
                           "NAT host address not found; check the VMware virtual network config")
    return host_ip


def report_url_for(net=None):
    """克隆机回调宿主机用的地址：宿主机虚拟网卡地址（hostIp）+ 回调端口。

    实测 NAT 客户机可访问 hostIp 的 58888/58889，而 NAT 网关地址不通。
    """
    return "http://%s:%d/api/identity/report" % (_callback_host(net), CALLBACK_PORT)


def install_report_url_for(net=None):
    """全新安装完成后，客户机首次启动回报「安装完成」的地址。"""
    return "http://%s:%d/api/install/report" % (_callback_host(net), CALLBACK_PORT)
