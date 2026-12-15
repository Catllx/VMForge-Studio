"""无人值守安装：识别 ISO 发行版，生成 kickstart / autoinstall / preseed，并制作 seed ISO。"""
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
        firstboot=identity.kickstart_post_lines(),
    )


# ---------------- Ubuntu autoinstall（subiquity） ----------------
def build_autoinstall(p):
    ip, cidr, gw, dns = p["ip"], p["cidr"], p["gateway"], p["dns"]
    mac = p["mac"]
    if ip:
        ns_list = ", ".join(['"%s"' % x.strip() for x in str(dns).replace(" ", ",").split(",") if x.strip()])
        netplan = """        set-name: eth0
        match:
          macaddress: "%s"
        dhcp4: false
        addresses: ["%s"]
        routes:
          - to: default
            via: "%s"
        nameservers:
          addresses: [%s]""" % (mac, cidr, gw, ns_list)
    else:
        netplan = """        set-name: eth0
        match:
          macaddress: "%s"
        dhcp4: true""" % mac

    hashed = sha512_crypt(p["userPassword"])
    root_hashed = sha512_crypt(p["rootPassword"])
    tools = p.get("installTools", False)
    # openssh-server 装进目标系统；不再用 ssh.install-server（那会让安装器自己起 sshd，
    # 22 端口提前可连，就被误判为"系统装好了"）
    pkgs = "    - openssh-server\n    - chrony\n    - curl\n"
    if tools:
        pkgs = "    - open-vm-tools\n" + pkgs
    tools_cmd = "    - curtin in-target -- systemctl enable open-vm-tools\n" if tools else ""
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
  packages:
{pkgs}  storage:
    layout:
      name: direct
  network:
    version: 2
    ethernets:
      eth0:
{netplan}
  late-commands:
    - curtin in-target -- systemctl enable ssh
{tools_cmd}    - curtin in-target -- sh -c 'echo "{user} ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/90-{user}'
    - curtin in-target -- sh -c 'chmod 440 /etc/sudoers.d/90-{user}'
{firstboot_cmds}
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
        rootpw=p["rootPassword"],
        userpw=p["userPassword"],
        pkgs=pkgs,
        tools_cmd=tools_cmd,
        netplan=netplan,
        firstboot_cmds="\n".join("    - " + c for c in identity.autoinstall_late_commands()),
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
        late_cmd=identity.preseed_late_command(),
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
