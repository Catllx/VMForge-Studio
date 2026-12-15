"""无人值守安装：识别 ISO 发行版，生成 kickstart / autoinstall / preseed，并制作 seed ISO。"""
import base64
import os
import re
import shutil

from . import env, identity
from .env import MKISOFS, run


# ---------------- 发行版识别 ----------------
def detect_iso(name):
    n = os.path.basename(name).lower()
    if re.search(r"(rocky)", n):
        return {"family": "anaconda", "distro": "Rocky Linux", "product": "rocky"}
    if re.search(r"almalinux|alma", n):
        return {"family": "anaconda", "distro": "AlmaLinux", "product": "alma"}
    if re.search(r"openeuler", n):
        return {"family": "anaconda", "distro": "openEuler", "product": "openeuler"}
    if re.search(r"kylin", n):
        return {"family": "anaconda", "distro": "银河麒麟 Kylin", "product": "kylin"}
    if re.search(r"(centos|anolis|opencloudos|rhel|redhat|oracle|fedora)", n):
        return {"family": "anaconda", "distro": "RHEL 系", "product": "rhel"}
    if re.search(r"ubuntu", n):
        return {"family": "subiquity", "distro": "Ubuntu Server", "product": "ubuntu"}
    if re.search(r"debian", n):
        return {"family": "preseed", "distro": "Debian", "product": "debian"}
    if re.search(r"windows|win10|win11|win20", n):
        return {"family": "windows", "distro": "Windows", "product": "windows"}
    return {"family": "manual", "distro": "未知/手动安装", "product": "other"}


def guest_os_for(product):
    return {
        "rocky": "rhel9-64",
        "alma": "rhel9-64",
        "rhel": "rhel9-64",
        "openeuler": "other5xlinux-64",
        "kylin": "other5xlinux-64",
        "ubuntu": "ubuntu-64",
        "debian": "other5xlinux-64",
        "windows": "windows9-64",
    }.get(product, "other5xlinux-64")


# ---------------- SHA-512 crypt（Ubuntu 密码哈希，Python 3.13 无 crypt 模块） ----------------
_B64 = "./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def _sha512_crypt_permutation():
    # SHA-512 crypt 特有的字节排列
    order = []
    for a, b, c in ((0, 21, 42), (22, 43, 1), (44, 2, 23), (3, 24, 45), (25, 46, 4),
                    (47, 5, 26), (6, 27, 48), (28, 49, 7), (50, 8, 29), (9, 30, 51),
                    (31, 52, 10), (53, 11, 32), (12, 33, 54), (34, 55, 13), (56, 14, 35),
                    (15, 36, 57), (37, 58, 16), (59, 17, 38), (18, 39, 60), (40, 61, 19),
                    (62, 20, 41)):
        order += [a, b, c]
    return order


_PERM = _sha512_crypt_permutation()


def _to64(v, n):
    out = ""
    for _ in range(n):
        out += _B64[v & 0x3F]
        v >>= 6
    return out


def sha512_crypt(password, salt=None, rounds=5000):
    """纯 Python SHA-512 crypt 实现，返回 $6$salt$hash。"""
    import hashlib
    import secrets

    if salt is None:
        salt = "".join(secrets.choice(_B64[2:]) for _ in range(16))
    salt = salt[:16]
    pwd = password.encode("utf-8")
    slt = salt.encode("ascii")

    b = hashlib.sha512(pwd + slt + pwd).digest()
    a = hashlib.sha512(pwd + slt)
    n = len(pwd)
    while n > 64:
        a.update(b)
        n -= 64
    a.update(b[:n])
    n = len(pwd)
    while n > 0:
        a.update(b if n & 1 else pwd)
        n >>= 1
    a = a.digest()

    dp = hashlib.sha512(pwd * len(pwd)).digest()
    p = (dp * (len(pwd) // 64 + 1))[:len(pwd)]
    ds = hashlib.sha512(slt * (16 + a[0])).digest()
    s = (ds * (len(slt) // 64 + 1))[:len(slt)]

    c = a
    for i in range(rounds):
        h = hashlib.sha512()
        h.update(p if i & 1 else c)
        if i % 3:
            h.update(s)
        if i % 7:
            h.update(p)
        h.update(c if i & 1 else p)
        c = h.digest()

    out = ""
    for i in range(0, 63, 3):
        v = (c[_PERM[i]] << 16) | (c[_PERM[i + 1]] << 8) | c[_PERM[i + 2]]
        out += _to64(v, 4)
    out += _to64(c[63], 2)
    prefix = "$6$" if rounds == 5000 else "$6$rounds=%d$" % rounds
    return "%s%s$%s" % (prefix, salt, out)


# ---------------- kickstart（Anaconda 系） ----------------
def build_kickstart(p):
    ip, mask, gw, dns = p["ip"], p["netmask"], p["gateway"], p["dns"]
    host = p["hostname"]
    rootpw = p["rootPassword"]
    user, userpw = p["user"], p["userPassword"]
    tz = p.get("timezone", "Asia/Shanghai")
    efi = p.get("firmware", "efi") == "efi"
    tools = p.get("installTools", True)
    # 关掉的话可以自己装 VMware 官方版 Tools，或装完再手动装 open-vm-tools
    tools_pkg = "open-vm-tools" if tools else ""
    firstboot = identity.kickstart_post_lines(p.get("installToken", ""), p.get("reportUrl", ""))
    if tools:
        tools_post = """# 光盘里没有 open-vm-tools 的系统（如麒麟 V10）走在线源补装，失败也不影响装机
if ! command -v vmtoolsd >/dev/null 2>&1; then
    dnf -y install open-vm-tools >/dev/null 2>&1 || yum -y install open-vm-tools >/dev/null 2>&1 || true
fi
systemctl enable open-vm-tools 2>/dev/null || systemctl enable vmtoolsd 2>/dev/null || true
systemctl start open-vm-tools 2>/dev/null || systemctl start vmtoolsd 2>/dev/null || true"""
    else:
        tools_post = "# 已关闭 VMware Tools 自动安装"

    parts = []
    if efi:
        parts.append("part /boot/efi --fstype=efi --size=600 --ondisk=sda")
        parts.append("part /boot --fstype=xfs --size=1024 --ondisk=sda")
    else:
        parts.append("part biosboot --fstype=biosboot --size=2 --ondisk=sda")
        parts.append("part /boot --fstype=xfs --size=1024 --ondisk=sda")
    parts.append("part pv.01 --size=1 --grow --ondisk=sda")

    net_line = (
        "network --bootproto=%s --device=link --activate --hostname=%s"
        % ("static", host)
        if ip
        else "network --bootproto=dhcp --device=link --activate --hostname=%s" % host
    )
    if ip:
        ns = ",".join([x.strip() for x in str(dns).replace(" ", ",").split(",") if x.strip()])
        net_line += " --ip=%s --netmask=%s --gateway=%s --nameserver=%s" % (ip, mask, gw, ns)

    return """#version=RHEL9
# vmconsole 生成 - 无人值守安装
text
lang en_US.UTF-8
keyboard --vckeymap=us --xlayouts='us'
timezone {tz} --utc
{net_line}
rootpw --lock
user --name={user} --password='{userpw}' --groups=wheel --gecos="{user}" --plaintext
selinux --disabled
firewall --disabled
services --enabled=sshd
firstboot --disable
skipx
ignoredisk --only-use=sda
zerombr
clearpart --all --initlabel --drives=sda
{parts}
volgroup vg0 pv.01
logvol swap --vgname=vg0 --size=2048 --name=swap
logvol / --vgname=vg0 --size=1 --grow --name=root --fstype=xfs
reboot --eject
eula --agreed

%packages --ignoremissing --excludedocs
@^minimal-environment
@core
openssh-server
{tools_pkg}
chrony
tar
curl
%end

%post
systemctl enable sshd 2>/dev/null || systemctl enable ssh 2>/dev/null || true
{tools_post}
echo "{user} ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/90-{user} 2>/dev/null || true
chmod 440 /etc/sudoers.d/90-{user} 2>/dev/null || true
sed -i 's/^#\\?PermitRootLogin .*/PermitRootLogin no/' /etc/ssh/sshd_config 2>/dev/null || true
systemctl restart sshd 2>/dev/null || service sshd restart 2>/dev/null || true
{firstboot}
%end
""".format(
        tz=tz,
        net_line=net_line,
        rootpw=rootpw,
        user=user,
        userpw=userpw,
        tools_pkg=tools_pkg,
        tools_post=tools_post,
        parts="\n".join(parts),
        firstboot=firstboot,
    )


# ---------------- Ubuntu autoinstall（subiquity） ----------------
# 安装阶段禁用 security 源后，subiquity 就不会联网下载几十个安全更新包（这是 Ubuntu
# 比 RHEL 系慢十几分钟的主因）。但这个"禁用"是 curtin 写进目标系统 sources 的，
# 装完若不恢复，用户以后 apt update 也拿不到安全补丁。装完用下面的脚本按发行代号
# 动态把 security 源写回，兼容旧 sources.list 和 24.04+ 的 deb822 ubuntu.sources。
_RESTORE_SECURITY_SH = r"""#!/bin/sh
f=/etc/os-release
codename=""
[ -f "$f" ] && . "$f" 2>/dev/null
codename="${VERSION_CODENAME:-${UBUNTU_CODENAME:-}}"
[ -n "$codename" ] || exit 0
u=/etc/apt/sources.list.d/ubuntu.sources
if [ -f "$u" ]; then
  grep -qi -- "-security" "$u" 2>/dev/null && exit 0
  cat >> "$u" <<EOF

Types: deb
URIs: http://security.ubuntu.com/ubuntu/
Suites: ${codename}-security
Components: main restricted universe multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
EOF
else
  l=/etc/apt/sources.list
  [ -f "$l" ] || exit 0
  grep -qi -- "-security" "$l" 2>/dev/null && exit 0
  printf '\ndeb http://security.ubuntu.com/ubuntu/ %s-security main restricted universe multiverse\n' "$codename" >> "$l"
fi
exit 0
"""


def _restore_security_cmd():
    """late-commands 用的一条命令：在目标系统里恢复 Ubuntu security 源。"""
    b64 = base64.b64encode(_RESTORE_SECURITY_SH.encode("utf-8")).decode("ascii")
    return "curtin in-target -- sh -c 'echo %s | base64 -d | sh'" % b64


def _write_target_netplan_cmd(content):
    """late-commands 用的一条命令：把目标系统真实 netplan 写入 /etc/netplan。

    安装阶段 autoinstall 的 network 段留空以跳过在线更新；目标系统真正的 IP 在装完
    首次启动才需要，这里提前把配置写进目标文件系统，首次启动时 networkd/netplan 读取生效。
    """
    b64 = base64.b64encode(content.encode("utf-8")).decode("ascii")
    return ("curtin in-target -- sh -c 'mkdir -p /etc/netplan && "
            "echo %s | base64 -d > /etc/netplan/99-vmforge.yaml && "
            "chmod 600 /etc/netplan/99-vmforge.yaml'" % b64)


# 安装阶段断网后，open-vm-tools/curl/chrony 不在 ISO 里装不上。首次启动联网后由
# 这个脚本补装：等网络 → 恢复 apt 源 → apt-get install（只装缺失的）→ 忽略失败。
_FIRSTBOOT_PKGS_SH = r"""#!/bin/sh
# vmforge-firstboot-pkgs —— 首次启动补装安装阶段离线时装不了的包
LOG=/var/log/vmforge-firstboot-pkgs.log
STATE=/var/lib/vmforge
mkdir -p "$STATE"
exec >>"$LOG" 2>&1
[ -f "$STATE/firstboot-pkgs-done" ] && { echo "already done"; exit 0; }
echo "=== $(date '+%F %T') firstboot pkgs start ==="
for i in $(seq 1 45); do
  ip -4 addr show scope global 2>/dev/null | grep -q "inet " && break
  sleep 2
done
ip -4 addr show scope global 2>/dev/null | grep -q "inet " || { echo "no network, exit"; exit 0; }
# 恢复 security 源（安装阶段的 disable_suites 只作用于安装期）
f=/etc/os-release; codename=""
[ -f "$f" ] && . "$f" 2>/dev/null
codename="${VERSION_CODENAME:-${UBUNTU_CODENAME:-}}"
u=/etc/apt/sources.list.d/ubuntu.sources
if [ -f "$u" ] && [ -n "$codename" ] && ! grep -qi -- "-security" "$u" 2>/dev/null; then
  cat >> "$u" <<EOF

Types: deb
URIs: http://security.ubuntu.com/ubuntu/
Suites: ${codename}-security
Components: main restricted universe multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
EOF
fi
export DEBIAN_FRONTEND=noninteractive
missing=""
for p in __PKGS__; do
  dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" || missing="$missing $p"
done
if [ -n "$missing" ]; then
  echo "installing:$missing"
  apt-get update -qq >/dev/null 2>&1
  apt-get install -y -qq $missing >/dev/null 2>&1 || echo "apt install failed (non-fatal)"
fi
# tools 装好后启动服务，保证后续 guest 快通道可用
if dpkg-query -W -f='${Status}' open-vm-tools 2>/dev/null | grep -q "install ok installed"; then
  systemctl enable open-vm-tools >/dev/null 2>&1 || true
  systemctl start open-vm-tools >/dev/null 2>&1 || true
fi
echo "=== $(date '+%F %T') firstboot pkgs done ==="
touch "$STATE/firstboot-pkgs-done"
exit 0
"""


def _firstboot_pkgs_cmd(pkgs):
    """late-commands：把补装脚本注入目标系统并建 systemd oneshot 服务（首次启动执行）。"""
    sh = _FIRSTBOOT_PKGS_SH.replace("__PKGS__", " ".join(pkgs))
    b64 = base64.b64encode(sh.encode("utf-8")).decode("ascii")
    unit = """[Unit]
Description=VMForge firstboot package install
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/vmforge-firstboot-pkgs

[Install]
WantedBy=multi-user.target
"""
    ub64 = base64.b64encode(unit.encode("utf-8")).decode("ascii")
    return [
        "curtin in-target -- sh -c 'echo %s | base64 -d > /usr/local/sbin/vmforge-firstboot-pkgs && chmod 755 /usr/local/sbin/vmforge-firstboot-pkgs'" % b64,
        "curtin in-target -- sh -c 'echo %s | base64 -d > /etc/systemd/system/vmforge-firstboot-pkgs.service'" % ub64,
        "curtin in-target -- systemctl enable vmforge-firstboot-pkgs.service",
    ]


def build_autoinstall(p):
    ip, cidr, gw, dns = p["ip"], p["cidr"], p["gateway"], p["dns"]
    mac = p["mac"]
    hashed = sha512_crypt(p["userPassword"])
    root_hashed = sha512_crypt(p["rootPassword"])
    tools = p.get("installTools", False)

    # 目标系统真正的网络配置（首次启动生效）。安装阶段 autoinstall.network 留空是
    # 为了让 subiquity 判定 has_network=False、跳过在线更新下载（这就是"断网装"的快）。
    if ip:
        ns_list = ", ".join(['"%s"' % x.strip() for x in str(dns).replace(" ", ",").split(",") if x.strip()])
        target_netplan = """network:
  version: 2
  ethernets:
    eth0:
      match:
        macaddress: "%s"
      set-name: eth0
      dhcp4: false
      addresses: ["%s"]
      routes:
        - to: default
          via: "%s"
      nameservers:
        addresses: [%s]
""" % (mac, cidr, gw, ns_list)
    else:
        target_netplan = """network:
  version: 2
  ethernets:
    eth0:
      match:
        macaddress: "%s"
      set-name: eth0
      dhcp4: true
""" % mac
    write_netplan = _write_target_netplan_cmd(target_netplan)

    # 安装阶段只从 ISO 装 openssh-server（ISO 内置，能离线装）。open-vm-tools/curl/chrony
    # 不在 ISO 里，断网时装不上，改为首次启动联网后补装 —— 这样安装阶段彻底不联网，最快。
    deferred = ["curl", "chrony"]
    if tools:
        deferred.append("open-vm-tools")
    firstboot_pkg_cmds = _firstboot_pkgs_cmd(deferred)

    # 目标系统首次启动联网后恢复 security 源，供用户日后手动 apt update 拿补丁。
    # 安装阶段断网 → 无需 disable_suites；这里只需保证目标系统源是完整的。
    late = []
    late.append("    - curtin in-target -- systemctl enable ssh")
    late.append("    - " + write_netplan)
    late.append("    - curtin in-target -- sh -c 'echo \"{user} ALL=(ALL) NOPASSWD:ALL\" > /etc/sudoers.d/90-{user}'".format(user=p["user"]))
    late.append("    - curtin in-target -- sh -c 'chmod 440 /etc/sudoers.d/90-{user}'".format(user=p["user"]))
    late.append("    - " + _restore_security_cmd())
    late += ["    - " + c for c in firstboot_pkg_cmds]
    late += ["    - " + c for c in identity.autoinstall_late_commands(
        p.get("installToken", ""), p.get("reportUrl", ""))]

    return """#cloud-config
autoinstall:
  version: 1
  interactive-sections: []
  locale: en_US.UTF-8
  keyboard:
    layout: us
  timezone: {tz}
  identity:
    hostname: {host}
    username: {user}
    password: "{hashed}"
  # 关键：安装阶段不给网卡配地址 → 没有默认路由 → subiquity 判定 has_network=False，
  # 跳过 mirror 探测/OEM 元包/在线更新下载。目标系统 IP 由 late-commands 写入，
  # 首次启动才生效，因此回调与 SSH 不受影响。
  network:
    version: 2
    ethernets: {{}}
  packages:
    - openssh-server
  storage:
    layout:
      name: direct
  late-commands:
{late_cmds}
  user-data:
    disable_root: true
    chpasswd:
      expire: false
      list: |
        {user}:{userpw}
""".format(
        tz=p.get("timezone", "Asia/Shanghai"),
        host=p["hostname"],
        user=p["user"],
        hashed=hashed,
        userpw=p["userPassword"],
        late_cmds="\n".join(late),
    )


def build_meta_data(p):
    return "instance-id: %s\nlocal-hostname: %s\n" % (p["hostname"], p["hostname"])


# ---------------- Debian preseed ----------------
def build_preseed(p):
    return """#### VMForge Studio 生成（Debian preseed，经 HTTP 发布于 /install/preseed/）
d-i debian-installer/locale string en_US.UTF-8
d-i localechooser/supported-locales multiselect en_US.UTF-8
d-i keyboard-configuration/xkb-keymap select us
# 注意：必须是四段格式（question/type/value）。写成 "d-i debconf/priority critical"
# 会被解析成把优先级设为空值，反而覆盖内核的 priority=critical，安装器退回手动主菜单。
d-i debconf/priority string critical
d-i auto-install/enable boolean true
d-i time/zone string {tz}
d-i netcfg/choose_interface select auto
d-i netcfg/hostname string {host}
d-i netcfg/get_domain string localdomain
{netcfg}
# 离线从安装光盘装包：不连网络镜像（DVD-1 已包含 curl/sudo 等常用包）
d-i mirror/country string manual
d-i apt-setup/use_mirror boolean false
d-i apt-setup/cdrom/set-first boolean false
d-i apt-setup/cdrom/set-next boolean false
d-i apt-setup/cdrom/set-failed boolean false
d-i passwd/root-login boolean false
d-i passwd/user-fullname string {user}
d-i passwd/username string {user}
d-i passwd/user-password password {userpw}
d-i passwd/user-password-again password {userpw}
d-i passwd/user-default-groups string audio cdrom dip floppy video plugdev users netdev sudo
d-i clock-setup/utc boolean true
d-i partman-auto/method string regular
d-i partman-auto/choose_recipe select atomic
d-i partman/confirm_write_new_label boolean true
d-i partman/choose_partition select finish
d-i partman/confirm boolean true
d-i partman/confirm_nooverwrite boolean true
tasksel tasksel/first multiselect standard, ssh-server
d-i pkgsel/include string openssh-server{tools_pkg_deb} sudo curl
d-i pkgsel/upgrade select none
d-i grub-installer/only_debian boolean true
d-i grub-installer/with_other_os boolean true
d-i grub-installer/choose_bootdev select /dev/sda
d-i preseed/late_command string {late_cmd}
d-i finish-install/reboot_in_progress note
""".format(
        late_cmd=identity.preseed_late_command(
            p.get("installToken", ""), p.get("reportUrl", "")),
        host=p["hostname"],
        netcfg=(
            "d-i netcfg/disable_autoconfig boolean true\n"
            "d-i netcfg/get_ipaddress string %s\n"
            "d-i netcfg/get_netmask string %s\n"
            "d-i netcfg/get_gateway string %s\n"
            "d-i netcfg/get_nameservers string %s\n"
            "d-i netcfg/confirm_static boolean true" % (p["ip"], p["netmask"], p["gateway"], p["dns"])
        )
        if p.get("ip")
        else "d-i netcfg/disable_autoconfig boolean false",
        tz=p.get("timezone", "Asia/Shanghai"),
        tools_pkg_deb=" open-vm-tools" if p.get("installTools", True) else "",
        rootpw=p["rootPassword"],
        user=p["user"],
        userpw=p["userPassword"],
    )


def publish_preseed(name, content):
    """把 preseed 发布到内置 HTTP 服务的公开路径，返回可拉取的 token（文件名）。

    同一台主机的旧文件会被清掉，避免 data/preseed 无限增长。"""
    safe = re.sub(r"[^\w-]", "_", name or "vm")[:40]
    token = "%s-%s.cfg" % (safe, os.urandom(4).hex())
    try:
        for fn in os.listdir(env.PRESEED_DIR):
            if fn.startswith(safe + "-") and fn.endswith(".cfg"):
                try:
                    os.remove(os.path.join(env.PRESEED_DIR, fn))
                except OSError:
                    pass
    except OSError:
        pass
    os.makedirs(env.PRESEED_DIR, exist_ok=True)
    with open(os.path.join(env.PRESEED_DIR, token), "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return token


# ---------------- 生成 seed ISO ----------------
def build_seed_iso(p, out_dir=None):
    """根据发行版生成引导用 seed ISO；返回 (iso路径, 类型说明) 或 (None, 原因)。"""
    family = p["family"]
    if family == "windows":
        return None, "Windows 自动应答暂未内置，请在安装界面手动操作"
    if family == "manual":
        return None, "未能识别该 ISO 的发行版，跳过无人值守"

    label = "OEMDRV"
    if family == "subiquity":
        label = "CIDATA"

    name = p["hostname"] or p["name"]
    work = out_dir or os.path.join(env.SEED_DIR, re.sub(r"[^\w\-.]", "_", name))
    if os.path.isdir(work):
        shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)

    if family == "anaconda":
        content = build_kickstart(p)
        fn = "ks.cfg"
    elif family == "subiquity":
        content = build_autoinstall(p)
        fn = "user-data"
        with open(os.path.join(work, "meta-data"), "w", encoding="utf-8", newline="\n") as f:
            f.write(build_meta_data(p))
        with open(os.path.join(work, "vendor-data"), "w", encoding="utf-8", newline="\n") as f:
            f.write("")
    elif family == "preseed":
        content = build_preseed(p)
        fn = "preseed.cfg"

    with open(os.path.join(work, fn), "w", encoding="utf-8", newline="\n") as f:
        f.write(content)

    iso_path = os.path.join(work, "seed.iso")
    if os.path.isfile(iso_path):
        os.remove(iso_path)
    rc, out = run([MKISOFS, "-quiet", "-o", iso_path, "-V", label, "-J", "-R", work], timeout=180)
    if rc != 0 or not os.path.isfile(iso_path):
        return None, "seed ISO 制作失败: %s" % out.strip()[:300]
    return iso_path, "%s 无人值守（卷标 %s）" % (family, label)


# ---------------- 启动菜单解析（跳过 GRUB 倒计时与光盘自检） ----------------
def _iso_dir_records(f, lba, length):
    """读 ISO9660 目录项，返回 [(name, lba, size, is_dir)]（不区分大小写匹配由调用方做）。"""
    f.seek(lba * 2048)
    data = f.read(length)
    out, i = [], 0
    while i + 34 <= len(data):
        rl = data[i]
        if rl == 0:
            # 目录项不跨扇区，剩余填充字节跳过到下一个逻辑扇区
            i = (i // 2048 + 1) * 2048
            continue
        rec = data[i:i + rl]
        i += rl
        nl = rec[32]
        name = rec[33:33 + nl]
        if name in (b"\x00", b"\x01"):
            continue
        nm = name.decode("ascii", "ignore").split(";")[0].rstrip(".")
        out.append((nm, int.from_bytes(rec[2:6], "little"),
                    int.from_bytes(rec[10:14], "little"), bool(rec[25] & 0x02)))
    return out


def _iso_read_small(f, parts, max_bytes=131072):
    """按路径从 ISO9660 读一个小文本文件（如 EFI/BOOT/grub.cfg），读不到返回 None。"""
    f.seek(16 * 2048)
    pvd = f.read(2048)
    if pvd[1:6] != b"CD001":
        return None
    root = pvd[156:156 + 34]
    cur_lba = int.from_bytes(root[2:6], "little")
    cur_len = int.from_bytes(root[10:14], "little")
    for n_part, part in enumerate(parts):
        is_last = n_part == len(parts) - 1
        hit = None
        for nm, lba, size, is_dir in _iso_dir_records(f, cur_lba, cur_len):
            if nm.lower() == part.lower() and (is_dir != is_last):
                hit = (lba, size)
                break
        if not hit:
            return None
        cur_lba, cur_len = hit
    f.seek(cur_lba * 2048)
    return f.read(min(cur_len, max_bytes))


def parse_grub_menu(text):
    """解析 EFI GRUB 顶层菜单：返回 {default, target, up, label, default_checks_media}。

    target 是第一个不带 rd.live.check 的非救援项（即真正开始安装、不做光盘自检的项）。
    up 是从默认项按 ↑ 到 target 需要的次数。解析不了返回 None。
    """
    if not text:
        return None
    m = re.search(r'set\s+default\s*=\s*"?(\d+)"?', text)
    default = int(m.group(1)) if m else 0
    entries = []  # 只收顶层 menuentry；submenu 当作一个不可选项占位
    i, n = 0, len(text)
    while i < n:
        # 只在大括号外、行首匹配菜单项
        line_start = (i == 0) or text[i - 1] in "\r\n"
        if line_start:
            j = i
            while j < n and text[j] in " \t":
                j += 1
            mm = re.match(r"(menuentry|submenu)\s+(['\"])(.*?)\2[^{]*\{", text[j:], re.S)
            if mm:
                kind, label = mm.group(1), mm.group(3)
                body_start = j + mm.end()
                depth, k = 1, body_start
                while k < n and depth:
                    ch = text[k]
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                    k += 1
                body = text[body_start:k - 1]
                entries.append({"kind": kind, "label": label, "body": body})
                i = k
                continue
        i += 1
    if not entries:
        return None
    if default >= len(entries):
        default = 0
    de = entries[default]
    default_checks = "rd.live.check" in de["body"].lower()
    target = None
    for idx, e in enumerate(entries):
        low = (e["label"] + " " + e["body"]).lower()
        if e["kind"] != "menuentry" or "rd.live.check" in low:
            continue
        if re.search(r"rescue|troubleshoot|firmware|memory test|boot from", low):
            continue
        target = idx
        break
    if target is None:
        target = default if not default_checks else 0
    up = (default - target) % len(entries)
    return {"default": default, "target": target, "up": up, "count": len(entries),
            "label": entries[target]["label"], "default_checks_media": default_checks}


_plan_cache = {}


def boot_menu_plan(iso_path):
    """读 ISO 里的 EFI grub.cfg 得出开机键位方案（只读文件头，不挂载不解析整盘）。

    解析不到就返回 None —— 调用方不做键盘注入，安装仍会照常进行（只是多等默认倒计时）。
    """
    if not iso_path:
        return None
    try:
        st = os.stat(iso_path)
    except OSError:
        return None
    key = (os.path.normcase(os.path.abspath(iso_path)), st.st_size, int(st.st_mtime))
    if key in _plan_cache:
        return _plan_cache[key]
    plan = None
    try:
        with open(iso_path, "rb") as f:
            for parts in (("EFI", "BOOT", "grub.cfg"),
                          ("boot", "grub2", "grub.cfg"),
                          ("boot", "grub", "grub.cfg")):
                raw = _iso_read_small(f, parts)
                if raw:
                    plan = parse_grub_menu(raw.decode("utf-8", "replace"))
                    if plan:
                        break
    except Exception:  # noqa: BLE001
        plan = None
    _plan_cache[key] = plan
    return plan
