/* VMForge Studio 中英文切换。
 * 思路：不改动原有 HTML/JS 结构，用「中文短语 -> English」字典对文本节点和
 * title/placeholder 等属性做替换；MutationObserver 自动覆盖之后动态渲染的内容。
 * 切回中文时从 data-i18n-zh* 还原原文。语言偏好存 localStorage。
 */
(function () {
  'use strict';

  var EN = {
    /* 品牌与顶栏 */
    'VMForge Studio · 本地虚拟化管理平台': 'VMForge Studio · Local Virtualization Platform',
    'VMForge Studio · 登录': 'VMForge Studio · Sign in',
    '本地虚拟化基础设施': 'Local virtualization infrastructure',
    '控制平面': 'Control plane',
    '以 VMware Workstation 为引擎，把创建、批量部署、无人值守安装、完整克隆与浏览器实时画面收进一个窗口。':
      'Powered by VMware Workstation: create, deploy, install unattended, full clone and view live screens in one window.',
    '批量编排': 'Batch orchestration',
    '多台虚拟机并行创建、开关机、快照与克隆，每台独立进度。': 'Create, power, snapshot and clone machines in parallel, with per-VM progress.',
    '无人值守安装': 'Unattended install',
    'Kickstart / Autoinstall / Preseed，装完直接拿到可用的固定 IP。': 'Kickstart / Autoinstall / Preseed: get a usable fixed IP when installation finishes.',
    '原生实时控制台': 'Live browser screen', '登录管理界面': 'Sign in', '进入管理界面': 'Enter dashboard',
    '基于 noVNC 直连 Workstation，鼠标键盘即点即用。': 'noVNC connects directly to Workstation; mouse and keyboard work instantly.',
    '正在检测 VMware Workstation…': 'Detecting VMware Workstation…',
    '运行': 'Running', '关机': 'Power off', '挂起': 'Suspended',
    '运行中': 'Running', '已关机': 'Off', '已挂起': 'Suspended',
    '任务': 'Jobs', '任务中心': 'Job center',
    '任务中心：查看进行中和历史任务': 'Job center: running and historical batch jobs',
    '◐ 主题': '◐ Theme', '切换亮/暗模式': 'Toggle light / dark theme',
    '? 说明': '? Help', '使用说明': 'User guide',
    '扫描': 'Scan', '扫描磁盘上已有的虚拟机（含你手动装的）': 'Scan existing VMs on disk (including manually created ones)',
    '设置': 'Settings', '刷新': 'Refresh', '+ 新建虚拟机': '+ New VM',
    '修改密码': 'Change password', '退出登录': 'Sign out',
    '重试': 'Retry', '忽略': 'Dismiss',
    '搜索名称 / IP / 备注': 'Search name / IP / note',
    '全部': 'All', '已选': 'Selected', ' 台': ' VMs',
    '开机': 'Power on', '强制关机': 'Force off', '重启': 'Restart',
    '一键快照': 'Snapshot all', '读取 IP': 'Read IP', '执行命令': 'Run command',
    '建普通用户': 'Add user', '授予 sudo': 'Grant sudo', '一键提权': 'Enable root',
    '一键提权 root': 'Enable root', '删除': 'Delete',
    '名称 / 主机名': 'Name / Hostname', '状态': 'State', '配置': 'Specs',
    '网络': 'Network', 'IP 地址': 'IP address', '备注': 'Note',
    '还没有虚拟机': 'No virtual machines yet',
    '点右上角「+ 新建虚拟机」': 'Click "+ New VM" in the top right',
    '选镜像、填数量与 IP 段': 'Pick an ISO, set count and IP range',
    '自动装机，完成后按 IP 直连': 'Install automatically, then connect by IP',
    '三步上手': 'Three steps to start',
    '· 本地虚拟化管理平台': '· Local virtualization platform',

    /* 新建向导 */
    '新建虚拟机': 'New virtual machine',
    '选镜像 → 定规格 → 分配 IP → 自动安装，全程无需打开 Workstation 窗口':
      'Pick ISO → set specs → assign IP → install automatically, no Workstation window needed',
    '系统镜像': 'System image', '选择 ISO 后自动识别发行版': 'Distribution is detected from the ISO',
    '创建数量与命名': 'Count and naming', '数量': 'Count',
    '主机名（= 虚拟机名 = 文件夹名）': 'Hostname (= VM name = folder name)',
    '例如 web、db01；留空自动命名 virtual-20260101': 'e.g. web, db01; leave blank for auto naming',
    '多台时自动加序号：web-1、web-2…；同名目录已存在会自动追加 -2 后缀。存放位置：':
      'Multiple VMs get a suffix: web-1, web-2…; existing folders get -2. Location:',
    '规格与 IP': 'Specs and IP', '磁盘 (GB)': 'Disk (GB)',
    '网络与 IP': 'Network and IP', '网络模式': 'Network mode',
    'NAT': 'NAT', '仅主机': 'Host-only', '桥接': 'Bridged',
    '存放与网络': 'Storage and network',
    'IP 段（按顺序自动分配固定 IP，留空从 .10 起）': 'IP range (fixed IPs assigned in order; blank starts at .10)',
    '固定 IP（写入 DHCP 绑定）': 'Fixed IP (written into DHCP binding)',
    'DNS（逗号分隔）': 'DNS (comma separated)', '时区': 'Time zone',
    '高级选项（已按常用值填好，一般不用改）': 'Advanced options (sensible defaults, rarely needed)',
    '安装超时（分钟）': 'Install timeout (minutes)', '开机并发数': 'Power-on concurrency',
    '精简置备（快）': 'Thin provision (fast)', '预分配（稳）': 'Preallocated (stable)',
    '磁盘类型': 'Disk type', '安装 open-vm-tools（可选）': 'Install open-vm-tools (optional)',
    '无人值守自动安装': 'Unattended installation',
    '创建完成后立即开机并自动安装': 'Power on and install automatically after creation',
    '无人值守默认开（Windows / 个别不支持的镜像会自动退回手动安装）；基线快照默认关——':
      'Unattended install is on by default (Windows / unsupported images fall back to manual); baseline snapshot is off —',
    '，需要打快照再勾。': ', tick it only when you want a snapshot.',
    '，可改）。': ', configurable).',
    '建基线快照': 'Create baseline snapshot',
    '无人值守支持：Rocky / AlmaLinux / openEuler / 麒麟（Anaconda kickstart）、Ubuntu（autoinstall）； Debian preseed 与 Windows 需在启动菜单手动确认。':
      'Unattended: Rocky / AlmaLinux / openEuler / Kylin (Anaconda kickstart), Ubuntu (autoinstall); Debian preseed and Windows need confirmation at the boot menu.',
    '勾选「启用无人值守自动安装」后，系统会自动装完并配好静态 IP，无需打开 Workstation 窗口。':
      'With unattended install enabled, the OS is installed and a static IP is configured automatically; no Workstation window needed.',
    '未启用自动安装：开机后需在 Workstation 窗口中手动安装系统': 'Auto install disabled: install the OS manually in the Workstation window after power-on',
    '将自动完成系统安装并配置静态 IP，无需打开 Workstation 窗口': 'The OS and static IP are configured automatically, no Workstation window needed',
    '不挂载 ISO 时创建空虚拟机，可稍后再挂载': 'Without an ISO an empty VM is created; you can attach one later',
    '不使用 ISO（空虚拟机）': 'No ISO (empty VM)',
    '规划预览': 'Plan preview', '开始创建': 'Create', '创建': 'Create',
    '创建后': 'After creation', '结果': 'Result',
    'IP 从 ': 'IP from ', '分配': 'assigned', '目录': 'Folder',
    '（不足）': '(not enough)', 'IP ': 'IP ',
    '点「+ 新建虚拟机」→ 选 ISO → 填数量、主机名、IP 段（如': 'Click "+ New VM" → pick ISO → set count, hostname, IP range (e.g.',
    '等装完回填 IP 并记录耗时': 'IP and elapsed time are filled in when installation finishes',
    '填写了 IP 段但未启用系统身份初始化：克隆机内部 IP 不会改变，可能导致 IP 冲突。继续？':
      'IP range set but identity initialization is off: the clone keeps its internal IP, which may collide. Continue?',
    '未启用无人值守，创建后将停在安装界面需手动安装。继续？':
      'Unattended install is off: the VM will stop at the installer and need manual setup. Continue?',

    /* 详情抽屉 */
    '开机 / 关机': 'Power on / off', '打开控制台': 'Open Workstation window',
    '打开目录': 'Open folder', '重命名': 'Rename', '克隆': 'Clone',
    '立即快照': 'Snapshot now', '全屏': 'Fullscreen', '全屏（Esc 退出）': 'Fullscreen (Esc to exit)',
    '浏览器实时画面（noVNC）': 'Live browser screen (noVNC)',
    '实时画面': 'Live screen',
    '保存当前画面': 'Save current frame', '抓一张当前画面存成图片': 'Save the current frame as an image',
    '开机后自动连接实时画面': 'Connects automatically after power-on',
    '连接': 'Connect', '未连接': 'Not connected', '连接中…': 'Connecting…',
    '正在连接…': 'Connecting…', '重连': 'Reconnect',
    '已连接 · 可直接用鼠标键盘操作': 'Connected · mouse and keyboard are live',
    '连接断开，点「连接」重试': 'Disconnected, click Connect to retry',
    '连接失败，点「连接」重试': 'Connection failed, click Connect to retry',
    '连接失败：': 'Connection failed: ', '已断开': 'Disconnected', '画面已断开': 'Screen disconnected',
    '无法开启实时画面：': 'Cannot start live screen: ',
    '虚拟机关机中，开机后会自动连上': 'VM is off; it will connect automatically after power-on',
    '虚拟机已关机，开机后自动开启实时画面': 'VM is off; live screen starts after power-on',
    '先点「连接」看到画面，再全屏': 'Click Connect first, then go fullscreen',
    'Esc 退出 · 双击画面切换 1:1 / 适应窗口 · noVNC 实时画面流': 'Esc to exit · double-click for 1:1 / fit · live noVNC stream',
    'Esc 退出 · 双击画面切换 1:1 / 适应窗口': 'Esc to exit · double-click for 1:1 / fit · live noVNC stream',
    '经 noVNC 直连 Workstation 原生 VNC，鼠标键盘可直接操作；非静态截图。': 'noVNC connects to the native Workstation VNC; mouse and keyboard are live, not a static screenshot.',
    '保存当前画面为图片': 'Save the current frame as an image', '打开 Workstation 窗口': 'Open Workstation window',
    '已打开 Workstation 窗口': 'Workstation window opened',
    '浏览器实时画面已就绪': 'Live browser screen ready', '已开启浏览器实时画面': 'Live browser screen enabled',
    '该虚拟机还没开启实时画面': 'Live screen is not enabled on this VM',
    '正在验证…': 'Signing in…', '登录成功，正在进入…': 'Signed in, opening…',
    '切换到中文': 'Switch to Chinese',
    '等待画面…': 'Waiting for screen…', '发完看画面有没有反应': 'Check the screen after sending',
    '向虚拟机键盘输入文本，\\n 表示回车': 'Type text into the VM; \\n means Enter',
    '向虚拟机键盘发送文本，\\n 表示回车，多个用空格分隔': 'Type text into the VM; \\n means Enter, separate multiple with spaces',
    '发送': 'Send',
    '硬件配置（需关机）': 'Hardware (power off required)',
    'CPU 核心': 'CPU cores', '内存 (MB)': 'Memory (MB)',
    '挂载 ISO（留空卸载）': 'Attach ISO (blank to detach)',
    '保存配置': 'Save settings', '磁盘': 'Disks', '快照': 'Snapshots',
    '新增一块磁盘 (GB)': 'Add a disk (GB)', '新增磁盘': 'Add disk',
    '无磁盘': 'No disks', '暂无快照': 'No snapshots',
    '快照名称（留空自动生成）': 'Snapshot name (blank for auto)',
    '有快照': 'Has snapshots', '移除': 'Remove', ' 块': ' disk(s)', ' 块磁盘': ' disks',
    ' 核': ' cores', '详情': 'Details', '已被占用：': 'Already used by: ',
    '改硬件配置、加盘、扩容、整理磁盘都需要虚拟机关机。': 'Changing hardware, adding / expanding / defragmenting disks requires a powered-off VM.',
    '存在快照时，VMware 不允许加盘/扩容/移除磁盘；先删快照再操作。':
      'VMware does not allow adding / expanding / removing disks while snapshots exist; delete them first.',
    '有快照时 VMware 不允许加盘和扩容': 'VMware blocks adding / expanding disks while snapshots exist',
    '存在快照：按 VMware 规则，需先删除全部快照才能新增/扩容/移除/整理磁盘':
      'Snapshots exist: VMware requires deleting all snapshots before disk add / expand / remove / defrag',
    '收起': 'Collapse', '用途说明，例如 MySQL 主库': 'Note, e.g. MySQL primary',
    '危险操作': 'Dangerous actions',
    '删除这台虚拟机（移入回收站）': 'Delete this VM (moves to Recycle Bin)',
    '新的显示名称：': 'New display name:',
    '为该虚拟机开启 root 密码登录（密码 qwer123R!）？': 'Enable root password login on this VM (password qwer123R!)?',
    '把 ': 'Expand ', '扩容到多少 GB？（当前 ': ' to how many GB? (current ',
    'GB，只能增大）': 'GB, can only grow)',
    '移除 ': 'Remove ', '（': ' (', 'GB）？磁盘文件会保留在虚拟机目录中。': 'GB)? The disk file stays in the VM folder.',
    '删除快照「': 'Delete snapshot "', '」？此操作不可撤销。': '"? This cannot be undone.',
    '恢复到快照「': 'Restore snapshot "', '」？当前状态（含磁盘）将回滚到该快照。': '"? Current state (including disks) will roll back.',

    /* 任务中心 */
    '进行中与历史的批量任务，点击查看每台虚拟机的执行步骤和日志':
      'Running and historical batch jobs; click to see per-VM steps and logs',
    '任务记录保存在本地，重启后仍可查看；任务标题、阶段与日志为运行数据，保持原文':
      'Job history is stored locally; titles, stages and logs are runtime data and stay in their original language',
    '选择左侧任务查看详情': 'Select a job on the left to see details',
    '加载中…': 'Loading…', '还没有任务记录': 'No jobs yet', '暂无日志': 'No logs yet',
    '任务进行中': 'Job running', '任务完成': 'Job completed', '任务出错': 'Job failed',
    '任务出错，请查看日志': 'Job failed, check the logs',
    '已完成': 'Completed', '已中断': 'Interrupted', '执行中': 'Running',
    '等待确认': 'Waiting', '失败': 'Failed', '等待执行': 'Waiting',
    '阶段：': 'Stage: ', '关闭': 'Close', '取消': 'Cancel', '确定': 'OK', '知道了': 'Got it',
    '任务完成': 'Job completed', '保存': 'Save', '保存并进入': 'Save and continue',
    ' 小时 ': 'h ', ' 分 ': 'm ', ' 秒': 's',

    /* 设置 / 向导 / 用户 */
    '首次运行配置': 'First-run setup', '首次部署默认账号': 'Default account',
    '确认环境路径；这台电脑已有的配置会自动带出来': 'Confirm environment paths; existing settings are filled in automatically',
    '环境检查': 'Environment check', '环境自检': 'Environment check',
    'VMware Workstation 安装目录': 'VMware Workstation directory',
    'VMware 安装目录': 'VMware directory',
    'VMware 工具链：': 'VMware toolchain:',
    '检查 VMware 命令行工具是否可用（创建虚拟机失败时先点这里）':
      'Check that VMware CLI tools work (try this first if VM creation fails)',
    '自动探测失败时，填写含 vmrun.exe 的目录': 'If auto-detection fails, enter the folder containing vmrun.exe',
    '留空自动探测（注册表 / 各盘常见路径）。换机器后如果提示“未找到 VMware”，把含 vmrun.exe 的目录填这里':
      'Blank = auto-detect (registry / common paths). After moving to another PC, enter the folder containing vmrun.exe',
    '例如 D:\\Program Files\\VMware\\VMware Workstation': 'e.g. D:\\Program Files\\VMware\\VMware Workstation',
    '虚拟机存放目录': 'VM storage directory', 'ISO 镜像目录': 'ISO directory',
    '每行一个目录，新建的虚拟机会放在第一个目录下': 'One directory per line; new VMs go to the first one',
    '每行一个目录，新建的虚拟机放在第一个目录下': 'One directory per line; new VMs go to the first one',
    '每行一个目录，会自动扫描其中的 .iso 文件': 'One directory per line; .iso files inside are scanned',
    '每行一个目录，会自动扫描其中（最多两层）的 .iso 文件': 'One directory per line; scans up to two levels for .iso files',
    '每行一个目录；留空则自动扫各磁盘根目录（最多 3 层）': 'One per line; blank scans drive roots (up to 3 levels)',
    '这些路径保存在 data/settings.json，迁移到其他电脑后在这里重新指定即可':
      'Paths live in data/settings.json; re-specify them here after moving to another PC',
    '重新探测': 'Re-detect', '重新自动探测': 'Re-detect', '已自动探测到：': 'Auto-detected: ',
    '已重新探测': 'Re-detected', '运行自检': 'Run self-check', '自检中...': 'Checking...',
    '管理端口': 'Management port', '默认账号与端口': 'Default account and port',
    '默认用户': 'Default user', '默认密码': 'Default password',
    '，登录后请及时修改密码': ', please change it after signing in',
    '当前使用的是默认密码，建议点右上角用户名 → 修改密码':
      'You are using the default password; click your username in the top right → Change password',
    '修改登录密码': 'Change login password', '当前密码': 'Current password',
    '新密码（至少 6 位）': 'New password (at least 6 characters)',
    '确认新密码': 'Confirm new password', '修改后立即生效': 'Takes effect immediately',
    '修改后需要重新登录。': 'You will need to sign in again.',
    '两次输入的新密码不一致': 'The two passwords do not match',
    '新密码至少 6 位': 'Password must be at least 6 characters',
    '密码已修改，请重新登录': 'Password changed, please sign in again',
    '请填写当前密码': 'Enter your current password',
    '保存失败': 'Save failed', '修改失败': 'Change failed',
    '已保存': 'Saved', '设置已保存': 'Settings saved', '配置已保存': 'Configuration saved',
    '请先勾选虚拟机': 'Select VMs first', '请填写名称前缀': 'Enter a name prefix',
    '请填写用户名': 'Enter a username',
    '用户名只能用 a-z0-9_- 且不能以数字开头': 'Username may only use a-z0-9_- and cannot start with a digit',
    '常用账号': 'Common accounts', '用户名': 'Username', '用户密码': 'User password',
    '账号': 'Account', '密码': 'Password', '请输入管理员账号以继续': 'Sign in with the admin account to continue',
    '保持登录状态': 'Keep me signed in', '会话 12 小时有效': 'Session valid for 12 hours',
    '进入控制台': 'Enter console', '登录控制台': 'Sign in',
    '本地服务运行中': 'Local service running', '显示/隐藏密码': 'Show / hide password',
    '默认账号': 'Default account', '（免密 sudo，装机和工具操作都用它）；root 默认关闭，点「一键提权 root」后密码为':
      ' (passwordless sudo, used by install and tooling); root is locked by default, enable it with "Enable root", password:',
    'root 密码（提权后生效）': 'root password (after enabling root)',

    '列表左侧勾选多台 → 顶部按钮批量开机 / 关机 / 重启 / 挂起 / 一键快照 / 删除。':
      'Select multiple rows on the left → use the top buttons to power on / off, restart, suspend, snapshot or delete.',
    '点任意一行打开右侧详情，可改 CPU、内存、磁盘（扩容/加盘/移除）、快照（创建/恢复/删除）、克隆。':
      'Click any row to open details: CPU, memory, disks (expand / add / remove), snapshots (create / restore / delete), clone.',
    '无人值守支持：Rocky / AlmaLinux / openEuler / 麒麟（Anaconda kickstart）、Ubuntu（autoinstall）；':
      'Unattended support: Rocky / AlmaLinux / openEuler / Kylin (Anaconda kickstart), Ubuntu (autoinstall);',
    'Debian preseed 与 Windows 需在启动菜单手动确认。': 'Debian preseed and Windows need confirmation at the boot menu.',
    '普通用户': 'Regular user', '扩容': 'Expand', '整理': 'Defrag', '压缩': 'Shrink',
    '网关': 'Gateway', 'DHCP 池': 'DHCP pool', '固件': 'Firmware', '系统类型': 'Guest OS',
    '安装镜像': 'Install media', '创建时间': 'Created', '安装耗时': 'Install time',
    '磁盘': 'Disks', '网络': 'Network',
    /* 帮助与规则 */
    '怎么用': 'How to use', '规则说明（与 VMware 一致）': 'Rules (same as VMware)',
    '1. 批量创建': '1. Batch creation', '2. 日常批量操作': '2. Daily batch actions',
    '3. 规则说明（与 VMware 一致）': '3. Rules (same as VMware)',
    '列表左侧勾选多台 → 顶部按钮批量开机 / 关机 / 重启 / 挂起 / 一键快照 / 删除。 点任意一行打开右侧详情，可改 CPU、内存、磁盘（扩容/加盘/移除）、快照（创建/恢复/删除）、克隆。':
      'Select multiple rows → use the top buttons to power on / off, restart, suspend, snapshot or delete. Click a row to open details: CPU, memory, disks (expand / add / remove), snapshots (create / restore / delete), clone.',
    '「固定 IP」通过 DHCP 绑定（MAC↔IP）+ 安装时写入静态地址，双保险；网络固定 vmnet8(NAT)、UEFI 固件。':
      '"Fixed IP" uses DHCP binding (MAC↔IP) plus a static address written at install time; network is vmnet8 (NAT) with UEFI firmware.',
    '「建普通用户」= 在选中的（已开机、同一系统）虚拟机里批量建一个普通用户，默认没有 sudo。':
      '"Add user" creates a regular user in the selected (powered-on, same OS) VMs, without sudo by default.',
    '「授予 sudo」= 给上一步建的普通用户批量写免密 sudo（sudoers.d），之后 sudo 不用输密码。':
      '"Grant sudo" writes passwordless sudo (sudoers.d) for that user in bulk.',
    '「一键提权 root」= 解锁 root 密码登录；labadmin 本身已带免密 sudo，工具的 guest 操作都靠它。':
      '"Enable root" unlocks root password login; labadmin already has passwordless sudo and is used by all guest operations.',
    '。测试用的普通用户建议用「建普通用户」批量创建（默认':
      '. For test accounts, use "Add user" in bulk (default',
    '完整克隆（Full Clone）：复制独立虚拟磁盘，不依赖母机；不提供链接克隆。':
      'Full Clone: an independent copy of the virtual disk, no dependency on the source; linked clones are not offered.',
    '身份初始化通过挂载 VMFIDENT 身份介质在首次启动时自动完成；文件系统 UUID / PARTUUID / LVM UUID 只做检查不改动，避免破坏启动。':
      'Identity initialization runs at first boot via the VMFIDENT seed; filesystem UUID / PARTUUID / LVM UUID are checked only, never changed, to avoid breaking boot.',
    '需要母机系统里装有初始化组件（由本工具的无人值守安装自动注入）。':
      'The source VM must contain the component (injected by unattended install).',
    '首次启动初始化系统身份（hostname / machine-id / SSH Host Keys / 网络）':
      'Initialize system identity at first boot (hostname / machine-id / SSH host keys / network)',
    '克隆方式与数量': 'Clone method and count', '副本数量': 'Number of copies',
    '名称前缀（单台=原名）': 'Name prefix (single = original name)',
    '起始序号': 'Starting index', '目标目录（留空用默认虚拟机目录）': 'Target folder (blank = default VM directory)',
    '克隆后处理': 'Post-clone actions', '克隆完成后立即开机': 'Power on immediately after clone',
    '克隆后开机并等待首次启动上报身份初始化结果（最长 4 分钟）':
      'Power on after clone and wait for first-boot identity report (up to 4 minutes)',
    '仅克隆，不做系统身份初始化（可能继承母机 hostname / machine-id / SSH 密钥）':
      'Clone only, no identity initialization (may inherit hostname / machine-id / SSH keys)',
    '新 IP 段（可选：留空 = DHCP；填了会同时写 DHCP 绑定和系统内静态 IP）':
      'New IP range (optional: blank = DHCP; otherwise writes DHCP binding and in-guest static IP)',
    '绑定 IP': 'Bind IP', '母机：': 'Source: ',
    '运行中，克隆期间不会修改母机': 'Running; the source VM is not modified during cloning',
    '开始克隆': 'Start clone', '克隆虚拟机': 'Clone virtual machine',
    '正在克隆 ': 'Cloning ',
    '正在创建 ': 'Creating ', '台虚拟机': ' VMs', '台：': ':',

    /* 扫描 / 快照 / 批量动作 */
    '扫描已有虚拟机': 'Scan existing VMs',
    '找出磁盘上手动安装、或用 Workstation 建的虚拟机': 'Find VMs installed manually or created in Workstation',
    '扫描目录': 'Scan directory', '扫描层数': 'Scan depth', '开始扫描': 'Start scan',
    '扫描中…': 'Scanning…', '还没扫描': 'Not scanned yet',
    '没有找到 .vmx 文件，换个目录再试': 'No .vmx files found; try another directory',
    '扫描到后点「全部加入」，以后就在列表里常驻了': 'Click "Add all" after scanning to keep them in the list',
    '全部加入': 'Add all', '新发现': 'New', '已在列表': 'Already listed',
    '已加入 ': 'Added ', '台虚拟机': ' VMs',
    '扫描到 ': 'Found ', '台，其中 ': ' VMs, ', '台还没加入管理': ' not yet managed',
    '台，都已在管理列表里': ' VMs, all already managed',
    '台虚拟机创建快照': ' VMs to snapshot', '快照名称：': 'Snapshot name: ',
    '正在创建快照': 'Creating snapshot', '批量建普通用户': 'Add users in bulk',
    '批量授予 sudo': 'Grant sudo in bulk',
    '台虚拟机内执行命令': ' VMs to run a command on',
    '台虚拟机内执行的命令：': 'Command to run on selected VMs:',
    '台虚拟机开启 root 密码登录（密码 qwer123R!）？': ' VMs to enable root password login (qwer123R!)?',
    '在选中的': 'On ', '正在为': 'Working on ',
    '只有运行中的虚拟机可以挂起': 'Only running VMs can be suspended',
    '强制断电 ': 'Force off ', '台虚拟机？未保存的数据会丢失。': ' VMs? Unsaved data will be lost.',
    '重启 ': 'Restart ', '台虚拟机？': ' VMs?',
    '重启「': 'Restart "', '」？': '"?',
    '删除虚拟机「': 'Delete VM "', '」？\\n目录 ': '"?\\nFolder ',
    '会移入回收站。': ' will move to the Recycle Bin.',
    '确定删除 ': 'Delete ', '台虚拟机？\\n': ' VMs?\\n',
    '目录会移入回收站，可从回收站还原。': 'Folders move to the Recycle Bin and can be restored.',
    '有 ': 'There are ', '台未开机（': ' powered-off VMs (',
    '），会被跳过。': '), they will be skipped.',
    '读取 guest IP': 'Read guest IP',
    '已删除': 'Deleted', '已恢复': 'Restored', '已发送': 'Sent',
    '发送失败': 'Send failed', '未找到': 'Not found', '未检测到': 'Not detected',
    '未检测到 VMware Workstation（点击左侧用户名 → 设置里指定）':
      'VMware Workstation not detected (username → Settings to specify it)',
    '未登录': 'Not signed in', '未启用': 'Disabled',
    '无法连接本地服务': 'Cannot reach the local service', '服务没有响应': 'Service did not respond',
    '加载虚拟机状态失败：': 'Failed to load VM state: ',
    '没有自动探测到 VMware，请手动填写': 'VMware not auto-detected; enter the path manually',
    '没有自动探测到 VMware，请手动填写含 vmrun.exe 的目录':
      'VMware not auto-detected; enter the folder containing vmrun.exe',
    '这个目录下没有 vmrun.exe，可以继续使用，但创建虚拟机前需要填对':
      'vmrun.exe is missing in this folder; you can continue, but fix it before creating VMs',
    '未知': 'Unknown',
    '（尚未配置任何目录）': '(no directories configured)',
    '（已保留上次的数据，会自动重试）': '(last data kept, will retry automatically)',
    '（自动）': '(auto)', '适应窗口': 'Fit to window',

    /* 镜像识别与发行版 */
    'Anaconda 系 · 支持全自动无人值守（kickstart）': 'Anaconda family · fully unattended (kickstart)',
    'Ubuntu · 支持 autoinstall 无人值守': 'Ubuntu · unattended autoinstall',
    'Debian · 自动应答需在启动菜单确认（半自动）': 'Debian · answer file needs boot-menu confirmation (semi-auto)',
    'Windows · 需手动安装（自动应答未内置）': 'Windows · manual install (no answer file built in)',
    '未能识别发行版 · 手动安装': 'Unrecognized distribution · manual install',
    'RHEL 7 / 64 位': 'RHEL 7 / 64-bit', 'RHEL 8 / 64 位': 'RHEL 8 / 64-bit',
    'RHEL 9 / 64 位': 'RHEL 9 / 64-bit', 'Ubuntu / 64 位': 'Ubuntu / 64-bit',
    'Debian / 64 位': 'Debian / 64-bit', 'Linux 4.x / 64 位': 'Linux 4.x / 64-bit',
    'Linux 5.x / 64 位': 'Linux 5.x / 64-bit',
    'Windows 8 / 64 位': 'Windows 8 / 64-bit',
    'Windows 10/Server 2016+ / 64 位': 'Windows 10 / Server 2016+ / 64-bit',
    'ISO 目录:': 'ISO dir:', '虚拟机目录:': 'VM dir:',
    'Asia/Shanghai（中国标准时间）': 'Asia/Shanghai (China Standard Time)',
    'Asia/Hong_Kong（中国香港）': 'Asia/Hong_Kong (Hong Kong, China)',
    'Asia/Taipei（中国台北）': 'Asia/Taipei (Taipei, China)',
    'Asia/Tokyo（日本）': 'Asia/Tokyo (Japan)',
    'Asia/Seoul（韩国）': 'Asia/Seoul (Korea)',
    'Asia/Singapore（新加坡）': 'Asia/Singapore (Singapore)',
    'Asia/Bangkok（曼谷）': 'Asia/Bangkok (Bangkok)',
    'Europe/London（伦敦）': 'Europe/London (London)',
    'Europe/Berlin（柏林）': 'Europe/Berlin (Berlin)',
    'America/New_York（纽约）': 'America/New_York (New York)',
    'America/Los_Angeles（洛杉矶）': 'America/Los_Angeles (Los Angeles)',
    'Etc/UTC（协调世界时）': 'Etc/UTC (UTC)',

    /* 任务清理与一键重置 */
    '清理历史任务': 'Clear job history',
    '清理已完成 / 失败 / 中断的任务记录，执行中的任务会保留': 'Clear finished / failed / interrupted jobs; running jobs are kept',
    '一键重置环境': 'Reset environment',
    '查看影响清单并重置环境': 'Review the impact list and reset the environment',
    '环境维护': 'Environment maintenance',
    '清理历史任务，或把环境恢复成「零虚拟机、零历史任务」的干净状态（会先列出影响清单并二次确认）':
      'Clear job history, or restore a clean state with zero VMs and zero jobs (impact list + confirmation required)',
    '打开一键重置…': 'Open reset dialog…',
    '先列清单，再二次确认；只清理本平台产生的数据': 'Review the impact list first, then confirm; only this app\u2019s data is touched',
    '重置级别': 'Reset level',
    '干净可用环境（推荐）：删除全部虚拟机 + 清空任务与运行数据':
      'Clean usable environment (recommended): delete all VMs + clear jobs and runtime data',
    '只清历史：保留虚拟机，仅清任务 / 报告 / 缓存':
      'History only: keep all VMs, clear jobs / reports / caches',
    '将受影响的对象': 'Affected items',
    '不可撤销选项': 'Irreversible option',
    '同时清空回收站（删除的虚拟机将无法还原）': 'Also empty the Recycle Bin (deleted VMs cannot be restored)',
    '我已了解以上影响，并已备份需要保留的数据': 'I understand the impact and have backed up anything I need',
    '设置、登录账号与当前会话会保留': 'Settings, accounts and the current session are kept',
    '确认重置': 'Confirm reset'
  };

  var KEYS = Object.keys(EN).sort(function (a, b) { return b.length - a.length; });
  var ATTRS = ['title', 'placeholder', 'alt', 'aria-label'];
  /* 只排除真正的用户数据：任务标题/阶段/日志、备注、IP 数值、虚拟机名与路径。
     界面标签（状态徽章、规格单位、行内按钮、预览标签）必须翻译，
     否则英文模式下列表里仍是大片中文。tr() 只替换命中的字典键，不会误改英文数据。 */
  var EXCLUDE = '.jobcard, .jobbody, .targets, .jd-head, td.muted, .ipcell, #dPath, #dName, .jstate, .tstate, #btnLang, #resetPreview, #bannerText, #bannerAction';
  var lang = 'zh';
  var observer = null;
  var applying = false;

  function tr(s) {
    if (!s || !/[\u4e00-\u9fa5]/.test(s)) return s;
    var out = s;
    for (var i = 0; i < KEYS.length; i++) {
      if (out.indexOf(KEYS[i]) !== -1) out = out.split(KEYS[i]).join(EN[KEYS[i]]);
    }
    return out;
  }

  function apply(root) {
    root = root || document.body;
    if (!root) return;
    /* 属性 */
    var els = root.querySelectorAll ? root.querySelectorAll('[' + ATTRS.join('],[') + ']') : [];
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      if (el.closest && el.closest(EXCLUDE)) continue;
      for (var j = 0; j < ATTRS.length; j++) {
        var a = ATTRS[j], orig = el.getAttribute('data-i18n-zh-' + a);
        if (lang === 'en') {
          if (orig === null && el.hasAttribute(a)) el.setAttribute('data-i18n-zh-' + a, el.getAttribute(a));
          var base = el.getAttribute('data-i18n-zh-' + a);
          if (base !== null) {
            var next = tr(base);
            if (el.getAttribute(a) !== next) el.setAttribute(a, next);
          }
        } else if (orig !== null) {
          if (el.getAttribute(a) !== orig) el.setAttribute(a, orig);
          el.removeAttribute('data-i18n-zh-' + a);
        }
      }
    }
    /* 文本节点 */
    var tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        if (!n.nodeValue) return NodeFilter.FILTER_REJECT;
        var p = n.parentElement;
        if (!p) return NodeFilter.FILTER_REJECT;
        var tag = p.tagName;
        if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT') return NodeFilter.FILTER_REJECT;
        if (p.isContentEditable) return NodeFilter.FILTER_REJECT;
        if (p.closest && p.closest(EXCLUDE)) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    var nodes = [], n;
    while ((n = tw.nextNode())) nodes.push(n);
    for (var k = 0; k < nodes.length; k++) {
      var node = nodes[k], p2 = node.parentElement;
      if (!p2) continue;
      /* 每个文本节点用父元素上的下标属性存原文，避免污染用户可见 DOM */
      var key = 'data-i18n-zh-' + Array.prototype.indexOf.call(p2.childNodes, node);
      if (lang === 'en') {
        var saved = p2.getAttribute(key);
        if (saved === null) { saved = node.nodeValue; p2.setAttribute(key, saved); }
        var next = tr(saved);
        if (node.nodeValue !== next) node.nodeValue = next;
      } else {
        var zh = p2.getAttribute(key);
        if (zh !== null) {
          if (node.nodeValue !== zh) node.nodeValue = zh;
          p2.removeAttribute(key);
        }
      }
    }
  }

  var OPTS = { childList: true, subtree: true, characterData: true };

  function observe() {
    if (typeof MutationObserver === 'undefined') return;
    if (!observer) {
      observer = new MutationObserver(onMutate);
    }
    observer.observe(document.body, OPTS);
    /* app.js 每次刷新状态都会重设 document.title，head 也要跟着翻译 */
    if (document.head) observer.observe(document.head, OPTS);
  }

  function onMutate() {
    if (applying || lang !== 'en' || !observer) return;
    applying = true;
    try {
      /* 先断开再处理：翻译本身会改动文本，不能让这些改动重新入队造成死循环 */
      observer.disconnect();
      if (observer.takeRecords) observer.takeRecords();
      apply(document.body);
      if (document.head) apply(document.head);
    } finally {
      applying = false;
      observer.observe(document.body, OPTS);
      if (document.head) observer.observe(document.head, OPTS);
    }
  }

  function setLang(l) {
    lang = (l === 'en') ? 'en' : 'zh';
    try { localStorage.setItem('vmforge-lang', lang); } catch (e) { }
    document.documentElement.lang = (lang === 'en') ? 'en' : 'zh-CN';
    applying = true;
    try {
      if (observer) { observer.disconnect(); if (observer.takeRecords) observer.takeRecords(); }
      apply(document.body);
      if (document.head) apply(document.head);
    } finally {
      applying = false;
      if (lang === 'en') observe();
    }
    var btn = document.getElementById('btnLang');
    if (btn) {
      btn.textContent = lang === 'en' ? '中文' : 'EN';
      var tip = lang === 'en' ? 'Switch to Chinese' : 'Switch to English';
      btn.setAttribute('title', tip);
      btn.setAttribute('aria-label', tip);
    }
    document.dispatchEvent(new CustomEvent('i18n:change', { detail: { lang: lang } }));
  }

  function init() {
    var saved = 'zh';
    try { saved = localStorage.getItem('vmforge-lang') || 'zh'; } catch (e) { }
    setLang(saved);
    var btn = document.getElementById('btnLang');
    if (btn) btn.addEventListener('click', function () { setLang(lang === 'en' ? 'zh' : 'en'); });
  }

  window.I18N = { t: tr, apply: apply, setLang: setLang, getLang: function () { return lang; }, init: init };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
