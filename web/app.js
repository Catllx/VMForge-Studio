'use strict';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

let S = { vms: [], isos: [], nets: [], settings: {} };
let sel = new Set();
let filter = 'all';
let q = '';
let drawerId = null;
let shotTimer = null;
let jobTimer = null;
let curJob = null;
let busy = false;
const EMPTY_DEFAULT = ($('#empty') || {}).innerHTML || '';

const STATE_TXT = { running: '运行中', off: '已关机', suspended: '已挂起' };

/* ---------------- 基础 ---------------- */
function toast(msg, kind = '') {
  const el = document.createElement('div');
  el.className = 'toast ' + kind;
  el.textContent = msg;
  $('#toasts').appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transition = '.3s'; }, 3600);
  setTimeout(() => el.remove(), 4000);
}

async function api(path, body, method) {
  const opt = { method: method || (body ? 'POST' : 'GET'), headers: {}, credentials: 'same-origin' };
  if (body) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  let r;
  try {
    r = await fetch(path, opt);
  } catch (e) {
    return { error: '无法连接本地服务', netError: true };
  }
  let data = {};
  try { data = await r.json(); } catch (e) { /* ignore */ }
  if (r.status === 401 && data && data.needLogin) {
    const next = encodeURIComponent(location.pathname + location.search);
    location.replace('/login?next=' + next);
    return { error: '未登录', needLogin: true };
  }
  if (!r.ok && data.error) toast(data.error, 'err');
  return data;
}

function fmtMB(mb) { return mb >= 1024 ? (mb / 1024).toFixed(mb % 1024 ? 1 : 0) + ' GB' : mb + ' MB'; }
function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

let bannerAction = 'retry';
const isEn = () => !!(window.I18N && I18N.getLang && I18N.getLang() === 'en');
/* 横幅文案由本函数按当前语言定稿；#bannerText 已加入 i18n 的 EXCLUDE，避免重复改写 */
function showBanner(text, actionText, action, kind) {
  const b = $('#banner');
  b.classList.remove('hidden');
  b.classList.toggle('err', kind === 'err');
  const en = isEn();
  $('#bannerText').textContent = (en && window.I18N && I18N.t) ? I18N.t(text) : text;
  const label = actionText || '重试';
  $('#bannerAction').textContent = (en && window.I18N && I18N.t) ? I18N.t(label) : label;
  $('#bannerAction').style.display = actionText === null ? 'none' : '';
  bannerAction = action || 'retry';
}
function hideBanner() {
  $('#banner').classList.add('hidden');
  $('#banner').classList.remove('err');
}
let envDismissedSig = '';
const envSig = (issues) => (issues || []).map(x => x.code + ':' + x.msg).join('|');
$('#bannerClose').addEventListener('click', () => {
  /* 记住已忽略的环境问题；问题列表变化（修好或新增）时才再次提醒 */
  if ($('#banner').classList.contains('err') && S.envIssues && S.envIssues.length) {
    envDismissedSig = envSig(S.envIssues);
  }
  hideBanner();
});
$('#bannerAction').addEventListener('click', async () => {
  if (bannerAction === 'setup') { hideBanner(); openSetup(); return; }
  hideBanner();
  await load(true);
});

/* 环境未就绪时给出醒目横幅：说明具体原因 + 一步到位的处理入口，不让使用者自己猜 */
function renderEnvIssues(issues) {
  if (!issues || !issues.length) return;
  if (envSig(issues) === envDismissedSig) return;
  const en = isEn();
  const errs = issues.filter(x => x.level === 'error');
  const head = errs.length
    ? (en ? 'Environment not ready: ' + errs.length + ' critical issue(s) — '
          : '环境未就绪：' + errs.length + ' 项关键问题：')
    : (en ? 'Environment notice: ' + issues.length + ' item(s) — '
          : '环境提示：' + issues.length + ' 项：');
  const pick = (x, k) => (en ? (x[k + 'En'] || x[k]) : x[k]);
  const detail = issues.slice(0, 2)
    .map(x => en ? (pick(x, 'msg') + ' (' + pick(x, 'hint') + ')')
                 : (pick(x, 'msg') + '（' + pick(x, 'hint') + '）'))
    .join(en ? '; ' : '；');
  const more = issues.length > 2
    ? (en ? '; ' + (issues.length - 2) + ' more, see Settings / First-run setup'
          : '；另有 ' + (issues.length - 2) + ' 项，详见「设置 / 首次配置」')
    : '';
  showBanner(head + detail + more, en ? 'Open settings' : '去设置', 'setup', 'err');
}
/* 切换语言时同步重绘环境横幅（此时 S.envIssues 是最近一次 /api/state 的结果） */
document.addEventListener('i18n:change', () => {
  if ($('#banner').classList.contains('err')) renderEnvIssues(S.envIssues);
});

/* ---------------- 状态加载 ---------------- */
let failing = 0;
async function load(force) {
  const d = await api('/api/state');
  if (d.error || !Array.isArray(d.vms)) {
    failing++;
    if (!S.vms || !S.vms.length) {
      // 首次加载失败：保留空状态但明确告诉用户原因，并提供重试入口
      render();
      $('#empty').classList.remove('hidden');
      $('#empty').innerHTML = `<div class="emptyicon">!</div><h3>暂时读不到虚拟机列表</h3>
        <div class="muted" style="margin:6px 0 14px">${esc((d && d.error) || '服务没有响应')}</div>
        <button class="btn primary" onclick="load(true)">重试</button>`;
    }
    showBanner('加载虚拟机状态失败：' + ((d && d.error) || '服务没有响应') + '（已保留上次的数据，会自动重试）', '重试', 'retry');
    return false;
  }
  failing = 0;
  hideBanner();
  S = d;
  document.title = (S.app || 'VMForge Studio') + ' · 本地虚拟化管理平台';
  $('#wsPath').textContent = d.workstation || '未检测到 VMware Workstation（点击左侧用户名 → 设置里指定）';
  const un = $('#userName');
  if (un && d.user) { un.textContent = d.user; $('#btnUser .avatar').textContent = d.user.slice(0, 1).toUpperCase(); }
  fillIsoSelect();
  render();
  renderEnvIssues(d.envIssues);
  if (!S.setupDone || (S.pathHealth && S.pathHealth.issues && S.pathHealth.issues.length && !setupShown)) {
    openSetup(true);
  }
  if (d.defaultPassword && d.user && !pwdWarned) {
    pwdWarned = true;
    setTimeout(() => toast('当前使用的是默认密码，建议点右上角用户名 → 修改密码', 'err'), 1200);
  }
  return true;
}
let pwdWarned = false;
let setupShown = false;

function visibleVms() {
  return S.vms.filter(v => {
    if (filter !== 'all' && v.state !== filter) return false;
    if (!q) return true;
    const hay = (v.name + ' ' + v.ip + ' ' + v.note + ' ' + v.mac).toLowerCase();
    return hay.includes(q);
  });
}

function render() {
  const run = S.vms.filter(v => v.state === 'running').length;
  const sus = S.vms.filter(v => v.state === 'suspended').length;
  $('#stRun').textContent = run;
  $('#stSus').textContent = sus;
  $('#stOff').textContent = S.vms.length - run - sus;
  $('#selCount').textContent = sel.size;

  const list = visibleVms();
  const tb = $('#tbody');
  tb.innerHTML = list.map(v => rowHtml(v)).join('');
  const emptyEl = $('#empty');
  if (list.length === 0 && emptyEl.innerHTML !== EMPTY_DEFAULT) emptyEl.innerHTML = EMPTY_DEFAULT;
  emptyEl.classList.toggle('hidden', list.length > 0);
  $('#chkAll').checked = list.length > 0 && list.every(v => sel.has(v.id));
  $$('#tbody tr').forEach(tr => tr.classList.toggle('sel', sel.has(tr.dataset.id)));

  if (drawerId) {
    const cur = S.vms.find(v => v.id === drawerId);
    if (cur) updateDrawerHead(cur);
  }
}

function rowHtml(v) {
  const st = v.state;
  const ipCls = v.ip ? 'ipcell static' : 'ipcell empty';
  const bits = [];
  if (v.disks && v.disks.length > 1) bits.push(v.disks.length + ' 块磁盘');
  if (v.hasSnap) bits.push('有快照');
  let tpl = (v.template || '').replace(/\.iso$/i, '').replace(/-(x86_64|amd64|dvd\d*|live-server).*$/i, '');
  if (tpl.length > 22) tpl = tpl.slice(0, 22) + '…';
  if (tpl) bits.push(tpl);
  const sub = bits.join(' · ');
  return `<tr data-id="${v.id}">
    <td><input type="checkbox" class="rowchk" data-id="${v.id}" ${sel.has(v.id) ? 'checked' : ''}></td>
    <td class="name">${esc(v.name)}<span class="sub">${esc(sub)}</span></td>
    <td><span class="badge ${st}">${STATE_TXT[st] || st}</span></td>
    <td><div class="spec"><span>${v.cpu} 核</span><span>${fmtMB(v.memMB)}</span><span>${v.diskGB ? Math.round(v.diskGB) + ' GB' : '—'}</span></div></td>
    <td class="muted">${(v.netType || '').toUpperCase()}</td>
    <td class="${ipCls}">${v.ip ? esc(v.ip) : '—'}</td>
    <td class="muted" style="max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(v.note || '')}</td>
    <td>
      <div class="row-actions">
        <button class="btn sm ghost" data-act="toggle" data-id="${v.id}" title="${st === 'running' ? '关机' : '开机'}">${st === 'running' ? '关机' : '开机'}</button>
        <button class="btn sm ghost" data-act="detail" data-id="${v.id}">详情</button>
      </div>
    </td>
  </tr>`;
}

/* ---------------- 事件：表格 ---------------- */
$('#tbody').addEventListener('click', async e => {
  const tr = e.target.closest('tr');
  if (!tr) return;
  const id = tr.dataset.id;
  const chk = e.target.closest('.rowchk');
  if (chk) {
    chk.checked ? sel.add(id) : sel.delete(id);
    tr.classList.toggle('sel', chk.checked);
    $('#selCount').textContent = sel.size;
    return;
  }
  const btn = e.target.closest('button[data-act]');
  if (btn) {
    e.stopPropagation();
    if (btn.dataset.act === 'detail') return openDrawer(id);
    if (btn.dataset.act === 'toggle') {
      const vm = S.vms.find(v => v.id === id);
      if (!vm) return;
      const action = vm.state === 'running' ? 'off' : 'on';
      await runBatch(action, [id]);
      return;
    }
  }
  openDrawer(id);
});

$('#chkAll').addEventListener('change', e => {
  const list = visibleVms();
  if (e.target.checked) list.forEach(v => sel.add(v.id)); else list.forEach(v => sel.delete(v.id));
  render();
});

$('#search').addEventListener('input', e => { q = e.target.value.trim().toLowerCase(); render(); });

$('#filterSeg').addEventListener('click', e => {
  const b = e.target.closest('button[data-f]');
  if (!b) return;
  filter = b.dataset.f;
  $$('#filterSeg button').forEach(x => x.classList.toggle('on', x === b));
  render();
});

$('#btnRefresh').addEventListener('click', () => { load(); });

document.querySelectorAll('[data-batch]').forEach(b => {
  b.addEventListener('click', () => {
    const act = b.dataset.batch;
    if (!sel.size) { toast('请先勾选虚拟机', 'err'); return; }
    runBatch(act, Array.from(sel));
  });
});

async function runBatch(action, ids) {
  const vms = S.vms.filter(v => ids.includes(v.id));
  if (!vms.length) return;
  if (action === 'delete') {
    if (!confirm(`确定删除 ${vms.length} 台虚拟机？\n${vms.map(v => '· ' + v.name).join('\n')}\n\n目录会移入回收站，可从回收站还原。`)) return;
    const d = await api('/api/vm/delete', { ids });
    if (d.job) { sel.clear(); watchJob(d.job); }
    return;
  }
  if (action === 'snapshot') {
    const name = prompt('快照名称：', 'snap-' + new Date().toISOString().slice(0, 16).replace(/[-:T]/g, ''));
    if (name === null) return;
    const d = await api('/api/snapshot', { ids, name: name || undefined });
    if (d.job) watchJob(d.job, '正在为 ' + vms.length + ' 台虚拟机创建快照');
    return;
  }
  if (action === 'ip') {
    const d = await api('/api/guest', { op: 'ip', ids });
    if (d.job) watchJob(d.job);
    return;
  }
  if (action === 'adduser' || action === 'sudo') {
    openUserModal(action, ids);
    return;
  }
  if (action === 'root') {
    if (!confirm('为 ' + vms.length + ' 台虚拟机开启 root 密码登录（密码 qwer123R!）？')) return;
    const d = await api('/api/vm/privilege', { ids, op: 'root' });
    if (d.job) watchJob(d.job, '一键提权 root');
    return;
  }
  if (action === 'exec') {
    const cmd = prompt('在选中的 ' + vms.length + ' 台虚拟机内执行的命令：', 'uptime; df -h');
    if (!cmd) return;
    const d = await api('/api/guest', { op: 'exec', ids, cmd });
    if (d.job) watchJob(d.job, '在 ' + vms.length + ' 台虚拟机内执行命令');
    return;
  }
  if (action === 'forceoff') {
    if (!confirm(`强制断电 ${vms.length} 台虚拟机？未保存的数据会丢失。`)) return;
  }
  if (action === 'reset') {
    if (!confirm(`重启 ${vms.length} 台虚拟机？`)) return;
  }
  const d = await api('/api/power', { ids, action });
  if (d.job) watchJob(d.job);
}

/* ---------------- 创建 ---------------- */
function isoFamily(name) {
  const n = (name || '').toLowerCase();
  if (/rocky|alma|openeuler|kylin|centos|rhel|redhat|oracle|anolis|opencloudos/.test(n)) return 'anaconda';
  if (/ubuntu/.test(n)) return 'subiquity';
  if (/debian/.test(n)) return 'preseed';
  if (/windows|win\d/.test(n)) return 'windows';
  return 'manual';
}
const FAMILY_TXT = {
  anaconda: 'Anaconda 系 · 支持全自动无人值守（kickstart）',
  subiquity: 'Ubuntu · 支持 autoinstall 无人值守',
  preseed: 'Debian · 自动应答需在启动菜单确认（半自动）',
  windows: 'Windows · 需手动安装（自动应答未内置）',
  manual: '未能识别发行版 · 手动安装'
};

function fillIsoSelect() {
  const sel = $('#fIso');
  const prev = sel.value;
  const isos = S.isos || [];
  sel.innerHTML = '<option value="">不使用 ISO（空虚拟机）</option>' + isos.map(i =>
    `<option value="${esc(i.path)}" data-name="${esc(i.name)}">${esc(i.name)} · ${i.sizeGB}GB</option>`).join('');
  if (prev && isos.some(i => i.path === prev)) sel.value = prev;
  // 首次打开：默认选中第一个镜像，避免一不留神建出空虚拟机
  else if (!prev && isos.length) sel.value = isos[0].path;
  updateIsoTip();
}

function updateIsoTip() {
  const o = $('#fIso').selectedOptions[0];
  const name = o ? (o.dataset.name || '') : '';
  const fam = isoFamily(name);
  $('#isoTip').textContent = name ? FAMILY_TXT[fam] : '不挂载 ISO 时创建空虚拟机，可稍后再挂载';
  const autoOk = (fam === 'anaconda' || fam === 'subiquity' || fam === 'preseed');
  $('#fAuto').disabled = !autoOk;
  if (!autoOk) $('#fAuto').checked = false;
  $('#fAuto').closest('.switch').classList.toggle('off', !autoOk);
  updatePreview();
}

let ipTimer = null;

function updatePreview() {
  const count = Math.max(1, parseInt($('#fCount').value || '1', 10));
  let base = ($('#fHost').value || '').trim();
  if (!base) {
    const d = new Date();
    base = 'virtual-' + d.getFullYear() + String(d.getMonth() + 1).padStart(2, '0') + String(d.getDate()).padStart(2, '0');
  }
  const names = [];
  for (let i = 0; i < count; i++) names.push(count === 1 ? base : base + '-' + (i + 1));

  const staticIp = true;
  const range = $('#fIpRange').value.trim();
  const net = (S.nets || []).find(n => n.type === 'nat') || {};
  let ips = [];
  if (staticIp) {
    const m = range.match(/^(\d+\.\d+\.\d+\.)(\d+)\s*[-~]\s*(?:(\d+\.\d+\.\d+\.)?(\d+))$/);
    if (m) {
      const a = +m[2], b = +m[4];
      for (let i = Math.min(a, b); i <= Math.max(a, b) && ips.length < count; i++) ips.push(m[1] + i);
    } else if (/^\d+\.\d+\.\d+\.\d+$/.test(range)) {
      const pre = range.split('.').slice(0, 3).join('.') + '.';
      const s = +range.split('.')[3];
      for (let i = 0; i < count; i++) ips.push(pre + (s + i));
    } else {
      const pre = net.subnet ? (net.subnet.split('.').slice(0, 3).join('.') + '.') : '';
      for (let i = 0; i < count; i++) ips.push(pre ? (pre + (10 + i) + '（自动）') : '（未读取到网段，留空自动分配）');
    }
  }
  $('#preview').innerHTML = names.map((n, i) =>
    `<b>${esc(n)}</b>  ${staticIp ? 'IP ' + esc(ips[i] || '（不足）') : 'DHCP'}  目录 ${esc(n)}`).join('\n') || '—';

  // 异步校正：把已占用的地址标出来（服务端判定，和真正创建时用的是同一套逻辑）
  clearTimeout(ipTimer);
  ipTimer = setTimeout(async () => {
    const d = await api('/api/net/ips', { range, count, netType: 'nat' });
    if (!d || d.error) return;
    const list = d.ips || [];
    const rows = names.map((n, i) => {
      const it = d.auto ? list[i] : list[i];
      if (!it) return `<b>${esc(n)}</b>  IP （不足）  目录 ${esc(n)}`;
      const tag = it.occupied
        ? `IP ${esc(it.ip)}  <em class="bad">已被占用：${esc(it.owner || '未知')}</em>`
        : `IP ${esc(it.ip)}`;
      return `<b>${esc(n)}</b>  ${tag}  目录 ${esc(n)}`;
    });
    $('#preview').innerHTML = rows.join('\n');
    $('#createHint').textContent = d.err || (d.notes && d.notes.length ? d.notes.join('；') : $('#createHint').textContent);
    $('#createHint').classList.toggle('bad', !!d.err);
  }, 350);
  $('#rootTip').textContent = (S.settings.vmRoots || [])[0] || '';
  $('#netTip').textContent = net.vmnet
    ? `${net.vmnet} · ${net.subnet}/${net.prefix} · 网关 ${net.gateway} · DHCP 池 ${net.rangeStart || '—'}~${net.rangeEnd || '—'}`
    : '';
  const autoOn = !$('#fAuto').disabled && $('#fAuto').checked;
  $('#createHint').textContent = autoOn
    ? '将自动完成系统安装并配置静态 IP，无需打开 Workstation 窗口'
    : '未启用自动安装：开机后需在 Workstation 窗口中手动安装系统';
}

$$('#createModal input, #createModal select').forEach(el => {
  el.addEventListener('input', updatePreview);
  el.addEventListener('change', updatePreview);
});
$('#fIso').addEventListener('change', updateIsoTip);

$('#btnCreate').addEventListener('click', () => {
  updateIsoTip();
  openModal('createModal');
});

$('#btnDoCreate').addEventListener('click', async () => {
  if (busy) return;
  const o = $('#fIso').selectedOptions[0];
  const payload = {
    count: parseInt($('#fCount').value || '1', 10),
    hostname: $('#fHost').value.trim(),
    cpu: parseInt($('#fCpu').value || '2', 10),
    memMB: parseInt($('#fMem').value || '4096', 10),
    diskGB: parseInt($('#fDisk').value || '50', 10),
    diskType: $('#fDiskType').value,
    firmware: 'efi',
    netType: 'nat',
    ipMode: 'static',
    ipRange: $('#fIpRange').value.trim(),
    dns: ($('#fDns') && $('#fDns').value.trim()) || '',
    installTimeout: (parseInt(($('#fTimeout') && $('#fTimeout').value) || '40', 10)) * 60,
    isoPath: $('#fIso').value,
    isoName: o ? (o.dataset.name || '') : '',
    unattended: $('#fAuto').checked,
    installTools: $('#fTools').checked,
    rootPassword: $('#fRootPwd').value,
    guestUser: $('#fUser').value,
    guestPassword: $('#fPwd').value,
    timezone: $('#fTz').value,
    powerOn: $('#fPower').checked,
    waitInstall: $('#fWait').checked,
    snapshotAfter: $('#fSnap').checked,
    concurrency: parseInt($('#fConc').value || '3', 10)
  };
  if (!payload.unattended && !confirm('未启用无人值守，创建后将停在安装界面需手动安装。继续？')) return;
  busy = true;
  $('#btnDoCreate').disabled = true;
  const d = await api('/api/create', payload);
  busy = false;
  $('#btnDoCreate').disabled = false;
  if (d.error) { toast(d.error, 'err'); return; }
  closeModal('createModal');
  watchJob(d.job, `正在创建 ${payload.count} 台虚拟机`);
});

/* ---------------- 建用户 / 授予 sudo ---------------- */
let userMode = 'adduser', userIds = [];

function openUserModal(mode, ids) {
  const vms = S.vms.filter(v => ids.includes(v.id));
  if (!vms.length) return;
  userMode = mode;
  userIds = ids;
  const add = mode === 'adduser';
  $('#userTitle').textContent = add ? '批量建普通用户' : '批量授予 sudo';
  $('#userSub').textContent = vms.length + ' 台：' + vms.slice(0, 6).map(v => v.name).join('、') +
    (vms.length > 6 ? ' …' : '');
  $('#uPwdWrap').style.display = add ? '' : 'none';
  $('#uName').value = (S.settings && S.settings.addUserName) || 'test';
  $('#uPwd').value = (S.settings && S.settings.addUserPassword) || 'qwe123';
  const off = vms.filter(v => v.state !== 'running');
  $('#uTip').innerHTML = add
    ? `会创建一个不带 sudo 的普通用户（不加入 wheel/sudo 组）。<br>
       要求：虚拟机已开机；所选机器<b>系统必须一致</b>（不同发行版用户管理命令不同）。` +
      (off.length ? `<br><span style="color:var(--warn)">有 ${off.length} 台未开机（${off.map(v => v.name).join('、')}），会被跳过。</span>` : '')
    : `给该用户写入 <span class="mono">/etc/sudoers.d/90-用户名</span>（NOPASSWD），之后 sudo 不用输密码。<br>
       用户需要先存在（用「建普通用户」创建，或系统里已有）。`;
  openModal('userModal');
  setTimeout(() => { const el = add ? $('#uName') : $('#uName'); el.focus(); el.select(); }, 50);
}

$('#btnDoUser').addEventListener('click', async () => {
  const username = ($('#uName').value || '').trim();
  if (!username) { toast('请填写用户名', 'err'); return; }
  if (!/^[a-z_][a-z0-9_-]{0,31}$/.test(username)) { toast('用户名只能用 a-z0-9_- 且不能以数字开头', 'err'); return; }
  const body = { op: userMode === 'adduser' ? 'add' : 'sudo', ids: userIds, username };
  if (userMode === 'adduser') body.password = ($('#uPwd').value || '').trim() || 'qwe123';
  $('#btnDoUser').disabled = true;
  const d = await api('/api/vm/user', body);
  $('#btnDoUser').disabled = false;
  if (d.error) { toast(d.error, 'err'); return; }
  closeModal('userModal');
  watchJob(d.job, (userMode === 'adduser' ? '建普通用户 ' : '授予 sudo ') + username);
});

/* ---------------- 弹窗 ---------------- */
function openModal(id) { $('#' + id).classList.add('show'); $('#overlay').classList.add('show'); }
function closeModal(id) { $('#' + id).classList.remove('show'); if (!$('.modal.show')) $('#overlay').classList.remove('show'); }
$$('[data-close]').forEach(b => b.addEventListener('click', () => closeModal(b.dataset.close)));
$('#overlay').addEventListener('click', () => {
  $$('.modal.show').forEach(m => closeModal(m.id));
  closeDrawer();
});

/* ---------------- 任务 ---------------- */
function watchJob(id, title) {
  curJob = { id, since: 0 };
  $('#jobPanel').classList.add('show');
  $('#jobTitle').textContent = title || '任务进行中';
  $('#jobBody').innerHTML = '';
  $('#jobBar').style.width = '2%';
  $('#jobPct').textContent = '';
  if (jobTimer) clearInterval(jobTimer);
  jobTimer = setInterval(pollJob, 900);
  pollJob();
}

async function pollJob() {
  if (!curJob) return;
  const d = await api(`/api/job?id=${curJob.id}&since=${curJob.since}`);
  if (d.error) { clearInterval(jobTimer); jobTimer = null; return; }
  if (d.logs && d.logs.length) {
    const body = $('#jobBody');
    const atBottom = body.scrollTop + body.clientHeight >= body.scrollHeight - 30;
    d.logs.forEach(l => {
      const div = document.createElement('div');
      div.className = 'l ' + (l.l || '');
      div.innerHTML = `<span class="ts">${l.t}s</span>${esc(l.m)}`;
      body.appendChild(div);
    });
    curJob.since = d.since;
    if (atBottom) body.scrollTop = body.scrollHeight;
  }
  const pct = d.total ? Math.min(100, Math.round(d.done / d.total * 100)) : (d.status === 'done' ? 100 : 8);
  $('#jobBar').style.width = pct + '%';
  $('#jobPct').textContent = d.total ? `${d.done}/${d.total} · ${d.elapsed}s` : `${d.elapsed}s`;
  if (d.status !== 'running') {
    clearInterval(jobTimer);
    jobTimer = null;
    $('#jobTitle').textContent = (d.status === 'error' ? '任务出错' : '任务完成') + ' · ' + (d.title || '');
    $('#jobBar').style.width = '100%';
    toast(d.status === 'error' ? '任务出错，请查看日志' : '任务完成', d.status === 'error' ? 'err' : 'ok');
    load();
  }
}

$('#jobMin').addEventListener('click', () => $('#jobPanel').classList.remove('show'));

/* ---------------- 详情抽屉 ---------------- */
function openDrawer(id) {
  drawerId = id;
  const vm = S.vms.find(v => v.id === id);
  if (!vm) return;
  $('#drawer').classList.add('show');
  $('#overlay').classList.add('show');
  $('#dName').textContent = vm.name;
  $('#dPath').textContent = vm.vmx;
  $('#dCpu').value = vm.cpu;
  $('#dMem').value = vm.memMB;
  $('#dNet').value = vm.netType || 'nat';
  $('#dIso').value = vm.iso || '';
  $('#dIp').value = vm.ip || '';
  $('#dNote').value = vm.note || '';
  $('#dSnapName').value = '';
  updateDrawerHead(vm);
  renderDisks(vm);
  loadSnapshots(vm);
  if (vncVmId && vncVmId === vm.id && rfb) {
    vncState('已连接 · 可直接用鼠标键盘操作', 'ok');
    setMask(false);
  } else {
    vncDisconnect();
    setMask(true, '开机后自动连接实时画面', '连接');
    vncState('未连接');
    if (vm.state === 'running') vncConnect(vm);
  }
}

const OS_TXT = {
  'rhel9-64': 'RHEL 9 / 64 位', 'rhel8-64': 'RHEL 8 / 64 位', 'rhel7-64': 'RHEL 7 / 64 位',
  'ubuntu-64': 'Ubuntu / 64 位', 'debian10-64': 'Debian / 64 位', 'debian11-64': 'Debian / 64 位',
  'other5xlinux-64': 'Linux 5.x / 64 位', 'other4xlinux-64': 'Linux 4.x / 64 位',
  'windows9-64': 'Windows 10/Server 2016+ / 64 位', 'windows8-64': 'Windows 8 / 64 位'
};

function updateDrawerHead(vm) {
  $('#dState').innerHTML = `<span class="badge ${vm.state}">${STATE_TXT[vm.state] || vm.state}</span>`;
  $('#dKv').innerHTML = `
    <dt>磁盘</dt><dd>${vm.diskGB ? Math.round(vm.diskGB) + ' GB' : '—'}${vm.disks && vm.disks.length > 1 ? ' · ' + vm.disks.length + ' 块' : ''}</dd>
    <dt>MAC</dt><dd class="mono">${esc(vm.mac || '—')}</dd>
    <dt>网络</dt><dd>${esc((vm.netType || '').toUpperCase())}${vm.ip ? ' · ' + esc(vm.ip) : ''}</dd>
    <dt>固件</dt><dd>${esc((vm.firmware || '').toUpperCase())}</dd>
    <dt>系统类型</dt><dd>${esc(OS_TXT[vm.os] || vm.os || '—')}</dd>
    <dt>安装镜像</dt><dd style="font-size:12px">${esc((vm.template || '—').replace(/\.iso$/i, ''))}</dd>
    <dt>创建时间</dt><dd>${esc(vm.createdAt || '—')}</dd>
    <dt>安装耗时</dt><dd>${vm.installSeconds ? durText(vm.installSeconds) : '—'}</dd>`;
}

function durText(secs) {
  secs = Math.max(0, Math.round(secs));
  if (secs < 60) return secs + ' 秒';
  const h = Math.floor(secs / 3600), m = Math.floor((secs % 3600) / 60), s = secs % 60;
  return h ? `${h} 小时 ${String(m).padStart(2, '0')} 分` : `${m} 分 ${String(s).padStart(2, '0')} 秒`;
}

function renderDisks(vm) {
  const box = $('#dDisks');
  const disks = vm.disks || [];
  box.innerHTML = disks.map(d => `
    <div class="snapitem">
      <span class="nm">${esc(d.key)} · ${d.sizeGB}GB</span>
      <button class="btn sm ghost" data-disk="expand" data-key="${esc(d.key)}">扩容</button>
      <button class="btn sm ghost" data-disk="defrag" data-key="${esc(d.key)}">整理</button>
      <button class="btn sm ghost" data-disk="shrink" data-key="${esc(d.key)}">压缩</button>
      ${disks.length > 1 ? `<button class="btn sm ghost" data-disk="remove" data-key="${esc(d.key)}">移除</button>` : ''}
    </div>`).join('') || '<div class="muted" style="font-size:12px">无磁盘</div>';
  $('#dDiskTip').textContent = vm.hasSnap ? '存在快照：按 VMware 规则，需先删除全部快照才能新增/扩容/移除/整理磁盘' : '';
}

$('#dDisks').addEventListener('click', async e => {
  const b = e.target.closest('button[data-disk]');
  if (!b || !drawerId) return;
  const vm = S.vms.find(v => v.id === drawerId);
  const key = b.dataset.key;
  const disk = (vm.disks || []).find(d => d.key === key) || {};
  const op = b.dataset.disk;
  if (op === 'expand') {
    const gb = prompt(`把 ${key} 扩容到多少 GB？（当前 ${disk.sizeGB}GB，只能增大）`, String(Math.max(Math.round(disk.sizeGB) + 20, 50)));
    if (!gb) return;
    const d = await api('/api/vm/disk', { op: 'expand', id: drawerId, key, gb: parseInt(gb, 10) });
    toast(d.msg || d.error || '', d.ok ? 'ok' : 'err');
    if (d.ok) load();
    return;
  }
  if (op === 'remove') {
    if (!confirm(`移除 ${key}（${disk.sizeGB}GB）？磁盘文件会保留在虚拟机目录中。`)) return;
    const d = await api('/api/vm/disk', { op: 'remove', id: drawerId, key, deleteFile: false });
    toast(d.msg || d.error || '', d.ok ? 'ok' : 'err');
    if (d.ok) load();
    return;
  }
  if (op === 'defrag' || op === 'shrink') {
    const d = await api('/api/vm/disk', { op, id: drawerId, key });
    toast(d.msg || d.error || '', d.ok ? 'ok' : 'err');
    if (d.ok) load();
  }
});

$('#dAddDisk').addEventListener('click', async () => {
  if (!drawerId) return;
  const gb = parseInt($('#dNewDisk').value || '100', 10);
  const d = await api('/api/vm/disk', { op: 'add', id: drawerId, gb });
  toast(d.msg || d.error || '', d.ok ? 'ok' : 'err');
  if (d.ok) load();
});

async function loadSnapshots(vm) {
  const box = $('#dSnaps');
  box.innerHTML = '<div class="muted" style="font-size:12px">加载中…</div>';
  const d = await api('/api/snapshot', { op: 'list', id: vm.id });
  const list = d.snapshots || [];
  if (!list.length) { box.innerHTML = '<div class="muted" style="font-size:12px">暂无快照</div>'; return; }
  box.innerHTML = list.map(s => `
    <div class="snapitem">
      <span class="nm">${esc(s.name)}</span>
      <button class="btn sm ghost" data-snap="revert" data-name="${esc(s.name)}">恢复</button>
      <button class="btn sm ghost" data-snap="del" data-name="${esc(s.name)}">删除</button>
    </div>`).join('');
}

$('#dSnaps').addEventListener('click', async e => {
  const b = e.target.closest('button[data-snap]');
  if (!b || !drawerId) return;
  const name = b.dataset.name;
  if (b.dataset.snap === 'revert') {
    if (!confirm(`恢复到快照「${name}」？当前状态（含磁盘）将回滚到该快照。`)) return;
    const d = await api('/api/snapshot', { op: 'revert', id: drawerId, name });
    toast(d.msg || d.error || (d.ok ? '已恢复' : ''), d.ok ? 'ok' : 'err');
    load();
    setTimeout(() => { const v = S.vms.find(x => x.id === drawerId); if (v) vncConnect(v); }, 1500);
  } else {
    if (!confirm(`删除快照「${name}」？此操作不可撤销。`)) return;
    const d = await api('/api/snapshot', { op: 'delete', id: drawerId, name });
    toast(d.msg || d.error || (d.ok ? '已删除' : ''), d.ok ? 'ok' : 'err');
    loadSnapshots(S.vms.find(v => v.id === drawerId));
    load();
  }
});

$('#dSnapAdd').addEventListener('click', async () => {
  if (!drawerId) return;
  const name = $('#dSnapName').value.trim();
  const d = await api('/api/snapshot', { op: 'create', ids: [drawerId], name: name || undefined });
  if (d.job) watchJob(d.job, '正在创建快照');
  $('#dSnapName').value = '';
  setTimeout(() => { const vm = S.vms.find(v => v.id === drawerId); if (vm) loadSnapshots(vm); }, 3000);
});

$('#dSaveHw').addEventListener('click', async () => {
  if (!drawerId) return;
  const d = await api('/api/vm/update', {
    id: drawerId,
    patch: {
      cpu: parseInt($('#dCpu').value || '0', 10),
      memMB: parseInt($('#dMem').value || '0', 10),
      netType: $('#dNet').value,
      iso: $('#dIso').value.trim()
    }
  });
  toast(d.msg || d.error || '已保存', d.error ? 'err' : 'ok');
  load();
});

$('#dSaveIp').addEventListener('click', async () => {
  if (!drawerId) return;
  const d = await api('/api/vm/update', { id: drawerId, patch: { ip: $('#dIp').value.trim() } });
  toast(d.msg || d.error || '已保存', d.error ? 'err' : 'ok');
  load();
});

$('#dNote').addEventListener('change', async () => {
  if (!drawerId) return;
  await api('/api/vm/update', { id: drawerId, patch: { note: $('#dNote').value.trim() } });
  load();
});

async function sendTypeText(input) {
  if (!drawerId || !input) return;
  const t = input.value;
  if (!t) return;
  const d = await api('/api/vm/type', { id: drawerId, text: t.replace(/\\n/g, '\n') });
  if (!d.ok) toast(d.msg || '发送失败', 'err');
  else toast('已发送', 'ok');
  input.value = '';
  input.focus();
}

$('#dSend').addEventListener('click', () => sendTypeText($('#dType')));
$('#lbSend').addEventListener('click', () => sendTypeText($('#lbType')));
['#dType', '#lbType'].forEach(sel => {
  $(sel).addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); sendTypeText(e.target); }
  });
});

$('#dDelete').addEventListener('click', async () => {
  if (!drawerId) return;
  const vm = S.vms.find(v => v.id === drawerId);
  if (!confirm(`删除虚拟机「${vm.name}」？\n目录 ${vm.folder} 会移入回收站。`)) return;
  const d = await api('/api/vm/delete', { ids: [drawerId] });
  if (d.job) { closeDrawer(); watchJob(d.job); }
});

$('#dClose').addEventListener('click', closeDrawer);

/* ---- 抽屉动作条 ---- */
function curVm() { return S.vms.find(v => v.id === drawerId); }

$('#dPower').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  const action = vm.state === 'running' ? 'off' : 'on';
  const d = await api('/api/power', { ids: [vm.id], action });
  if (d.job) watchJob(d.job);
});

$('#dReset').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  if (!confirm(`重启「${vm.name}」？`)) return;
  const d = await api('/api/power', { ids: [vm.id], action: 'reset' });
  if (d.job) watchJob(d.job);
});

$('#dSuspend').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  if (vm.state !== 'running') { toast('只有运行中的虚拟机可以挂起', 'err'); return; }
  const d = await api('/api/power', { ids: [vm.id], action: 'suspend' });
  if (d.job) watchJob(d.job);
});

$('#dConsole').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  const d = await api('/api/vm/open', { id: vm.id });
  toast(d.msg || '', d.ok ? 'ok' : 'err');
});

$('#dFolder').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  await api('/api/vm/folder', { id: vm.id });
});

$('#dRename').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  const name = prompt('新的显示名称：', vm.name);
  if (!name || name === vm.name) return;
  const d = await api('/api/vm/rename', { id: vm.id, name });
  toast(d.msg || d.error || '', d.ok ? 'ok' : 'err');
  load();
});

$('#dClone').addEventListener('click', () => {
  const vm = curVm(); if (!vm) return;
  $('#cloneSub').textContent = '母机：' + vm.name + '（' + (vm.state === 'running' ? '运行中，克隆期间不会修改母机' : '已关机') + '）';
  $('#cCount').value = 1;
  $('#cPrefix').value = vm.name.replace(/\d+$/, '') || (vm.name + '-clone');
  $('#cStart').value = 1;
  $('#cDir').value = '';
  $('#cIpRange').value = '';
  $('#cIdentity').checked = true;
  $('#cPower').checked = true;
  updateClonePreview();
  openModal('cloneModal');
});

function updateClonePreview() {
  const vm = curVm(); if (!vm) return;
  const count = Math.max(1, parseInt($('#cCount').value || '1', 10));
  const prefix = ($('#cPrefix').value || '').trim() || (vm.name + '-clone');
  const start = parseInt($('#cStart').value || '1', 10);
  const names = [];
  for (let i = 0; i < count; i++) names.push(count === 1 ? prefix : prefix + '-' + (start + i));
  const dir = ($('#cDir').value || '').trim() || ((S.settings.vmRoots || [])[0] || '');
  const ipr = $('#cIpRange').value.trim();
  $('#cPreview').innerHTML = names.map(n =>
    `<b>${esc(n)}</b>  ${ipr ? 'IP 从 ' + esc(ipr) + ' 分配' : 'DHCP'}  目录 ${esc(dir)}\\${esc(n)}`).join('\n');
  $('#cHint').textContent = $('#cIdentity').checked
    ? '克隆后开机并等待首次启动上报身份初始化结果（最长 4 分钟）'
    : '仅克隆，不做系统身份初始化（可能继承母机 hostname / machine-id / SSH 密钥）';
}
['#cCount', '#cPrefix', '#cStart', '#cDir', '#cIpRange', '#cIdentity', '#cPower'].forEach(s => {
  const el = $(s); if (el) { el.addEventListener('input', updateClonePreview); el.addEventListener('change', updateClonePreview); }
});

$('#btnDoClone').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  const count = Math.max(1, parseInt($('#cCount').value || '1', 10));
  const prefix = ($('#cPrefix').value || '').trim();
  if (!prefix) { toast('请填写名称前缀', 'err'); return; }
  const body = {
    id: vm.id, count, namePrefix: prefix, startIndex: parseInt($('#cStart').value || '1', 10),
    dir: ($('#cDir').value || '').trim() || undefined,
    linked: false,
    ipRange: $('#cIpRange').value.trim(),
    identity: $('#cIdentity').checked,
    powerOn: $('#cPower').checked
  };
  if (body.ipRange && !body.identity && !confirm('填写了 IP 段但未启用系统身份初始化：克隆机内部 IP 不会改变，可能导致 IP 冲突。继续？')) return;
  $('#btnDoClone').disabled = true;
  const d = await api('/api/vm/clone', body);
  $('#btnDoClone').disabled = false;
  if (d.error) { toast(d.error, 'err'); return; }
  closeModal('cloneModal');
  watchJob(d.job, `正在克隆 ${count} 台`);
  openJobsModal(d.job);
});

$('#dSnapNow').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  const name = 'snap-' + new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '').slice(0, 15);
  const d = await api('/api/snapshot', { op: 'create', ids: [vm.id], name });
  if (d.job) watchJob(d.job, '正在创建快照');
  setTimeout(() => { const v = curVm(); if (v) loadSnapshots(v); }, 3000);
});

$('#dRoot').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  if (!confirm('为该虚拟机开启 root 密码登录（密码 qwer123R!）？')) return;
  const d = await api('/api/vm/privilege', { ids: [vm.id], op: 'root' });
  if (d.job) watchJob(d.job, '一键提权 root');
});

$('#dUser').addEventListener('click', () => { const vm = curVm(); if (vm) openUserModal('adduser', [vm.id]); });
$('#dSudo').addEventListener('click', () => { const vm = curVm(); if (vm) openUserModal('sudo', [vm.id]); });

$('#dGetIp').addEventListener('click', async () => {
  const vm = curVm(); if (!vm) return;
  const d = await api('/api/guest', { op: 'ip', ids: [vm.id] });
  if (d.job) watchJob(d.job, '读取 guest IP');
});

function closeDrawer() {
  closeLightbox();
  vncDisconnect();
  drawerId = null;
  $('#drawer').classList.remove('show');
  if (!$('.modal.show')) $('#overlay').classList.remove('show');
}

/* ---------------- 实时画面：抽屉小窗 + 全屏 ---------------- */
let lbOpen = false;

function shotUrl(id) {
  return `/api/shot?id=${id}&t=${Date.now()}`;
}

/** 把一帧画面放进目标容器；返回是否成功。 */
/* ---------------- 实时画面（noVNC 直连 Workstation 的 VNC） ---------------- */
let rfb = null;
let vncVmId = null;
let vncTried = null;

function vncState(txt, cls) {
  const el = $('#vncState');
  if (!el) return;
  el.textContent = txt;
  el.className = 'vnc-tip' + (cls ? ' ' + cls : '');
}

function setMask(show, hint, btn) {
  const m = $('#vncMask');
  m.style.display = show ? '' : 'none';
  if (hint !== undefined) $('#vncHint').textContent = hint;
  if (btn !== undefined) {
    $('#vncConnect').style.display = btn ? '' : 'none';
    if (btn) $('#vncConnect').textContent = btn;
  }
}

async function vncConnect(vm) {
  if (!vm) return;
  const d = await api('/api/vnc', { id: vm.id });
  if (d.error) { vncState('无法开启实时画面：' + d.error, 'bad'); return; }
  if (vm.state !== 'running') {
    setMask(true, '虚拟机关机中，开机后会自动连上', '重试');
    vncState('未连接');
    return;
  }
  setMask(true, '正在连接…');
  vncState('连接中…');
  const url = (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + d.path;
  const creds = { password: d.password };
  try {
    if (rfb) { try { rfb.disconnect(); } catch (e) {} rfb = null; }
    $('#vncStage').innerHTML = '';
    const mod = await import('/static/novnc/core/rfb.js');
    const RFB = mod.default;
    const r = new RFB($('#vncStage'), url, { credentials: creds, shared: true, wsProtocols: ['binary'] });
    r.background = '#000';
    r.scaleViewport = true;
    r.clipViewport = false;
    r.addEventListener('connect', () => {
      setMask(false);
      vncState('已连接 · 可直接用鼠标键盘操作', 'ok');
    });
    r.addEventListener('disconnect', e => {
      if (e && e.clean === false) vncState('连接断开，点「连接」重试', 'bad');
      else vncState('已断开');
      if (vncVmId) setMask(true, '画面已断开', '重连');
    });
    r.addEventListener('credentialsrequired', () => {
      r.sendCredentials({ password: d.password });
    });
    rfb = r;
    vncVmId = vm.id;
    vncTried = vm.id;
  } catch (e) {
    vncState('连接失败：' + e.message, 'bad');
    setMask(true, '连接失败，点「连接」重试', '重试');
  }
}

function vncDisconnect() {
  if (rfb) { try { rfb.disconnect(); } catch (e) {} rfb = null; }
  vncVmId = null;
  $('#vncStage').innerHTML = '';
}

/** 抽屉/全屏切换时，把同一个 canvas 挪个位置，不重连（重连很慢）。 */
function vncReparent(full) {
  const stage = $('#vncStage');
  const host = full ? $('#lbStage') : $('#dScreen');
  if (stage && stage.parentElement !== host) {
    host.appendChild(stage);
    window.dispatchEvent(new Event('resize'));
  }
  $('#lbStage').querySelectorAll('.ph').forEach(el => el.remove());
}

/* ---------------- 全屏（同一个 canvas 挪进 lightbox，不重连） ---------------- */
let lbZoomed = false;

function openLightbox() {
  if (!vncVmId || !rfb) { toast('先点「连接」看到画面，再全屏', 'err'); return; }
  $('#lightbox').classList.add('show');
  lbOpen = true;
  vncReparent(true);
}

function closeLightbox() {
  if (!lbOpen) return;
  $('#lightbox').classList.remove('show');
  lbOpen = false;
  vncReparent(false);
}

function toggleZoom() {
  if (!rfb) return;
  lbZoomed = !lbZoomed;
  rfb.scaleViewport = !lbZoomed;
  rfb.clipViewport = lbZoomed;
  rfb.focusOnClick = true;
  $('#lbZoom').textContent = lbZoomed ? '适应窗口' : '1:1';
}

/* ---------------- 主题 ---------------- */
function applyTheme(mode) {
  document.body.classList.toggle('light', mode === 'light');
  localStorage.setItem('vmconsole-theme', mode);
}
$('#btnTheme').addEventListener('click', () => {
  applyTheme(document.body.classList.contains('light') ? 'dark' : 'light');
});
const urlTheme = new URLSearchParams(location.search).get('theme');
applyTheme(urlTheme || localStorage.getItem('vmconsole-theme') || 'dark');

/* ---------------- 说明 / 设置 ---------------- */
$('#btnHelp').addEventListener('click', () => openModal('helpModal'));
/* ---------------- 扫描已有虚拟机 ---------------- */
let scanFound = [];

function renderScanList(list) {
  const box = $('#scanList');
  if (!list.length) {
    box.innerHTML = '<div class="hint">没有找到 .vmx 文件，换个目录再试</div>';
    return;
  }
  box.innerHTML = list.map((it, i) => `
    <div class="snapitem scanitem">
      <div>
        <b>${esc(it.name)}</b>
        ${it.known ? '<span class="badge running">已在列表</span>' : '<span class="badge off">新发现</span>'}
        <div class="muted mono" style="font-size:11px">${esc(it.folder)}</div>
      </div>
    </div>`).join('');
  const todo = list.filter(x => !x.known).length;
  $('#scanAdopt').disabled = todo === 0;
  $('#scanHint').textContent = todo
    ? `扫描到 ${list.length} 台，其中 ${todo} 台还没加入管理`
    : `扫描到 ${list.length} 台，都已在管理列表里`;
}

$('#btnScan').addEventListener('click', () => {
  $('#scanList').innerHTML = '<div class="hint">还没扫描</div>';
  $('#scanAdopt').disabled = true;
  $('#scanHint').textContent = '扫描到后点「全部加入」，以后就在列表里常驻了';
  openModal('scanModal');
});

$('#scanGo').addEventListener('click', async () => {
  const dirs = $('#scanDirs').value.split('\n').map(x => x.trim()).filter(Boolean);
  $('#scanHint').textContent = '扫描中…';
  const d = await api('/api/vm/scan', { dirs, auto: !dirs.length, depth: parseInt($('#scanDepth').value || '3', 10) });
  if (d.error) { $('#scanHint').textContent = d.error; return; }
  scanFound = d.found || [];
  renderScanList(scanFound);
});

$('#scanAdopt').addEventListener('click', async () => {
  const dirs = $('#scanDirs').value.split('\n').map(x => x.trim()).filter(Boolean);
  const d = await api('/api/vm/scan', { dirs, auto: !dirs.length, adopt: true,
                                        depth: parseInt($('#scanDepth').value || '3', 10) });
  if (d.error) { $('#scanHint').textContent = d.error; return; }
  scanFound = d.found || [];
  renderScanList(scanFound);
  toast(`已加入 ${d.adopted || 0} 台虚拟机`, 'ok');
  closeModal('scanModal');
  load();
});

$('#btnSettings').addEventListener('click', () => {
  const s = S.settings || {};
  $('#sVmRoots').value = (s.vmRoots || []).join('\n');
  $('#sIsoDirs').value = (s.isoDirs || []).join('\n');
  $('#sUser').value = s.guestUser || 'ops';
  $('#sPwd').value = s.guestPassword || '';
  $('#sPort').value = s.httpPort || 58888;
  $('#sWsDir').value = s.vmwareDir || '';
  $('#sTools').textContent = S.workstation || '未检测到';
  const out = $('#sDiagOut');
  out.hidden = true;
  out.textContent = '';
  openModal('settingsModal');
});

$('#sDiag').addEventListener('click', async () => {
  const box = $('#sDiagOut');
  box.hidden = false;
  box.textContent = '自检中...';
  const d = await api('/api/diag', {});
  if (d.error) { box.textContent = d.error; return; }
  const lines = [];
  lines.push('VMware: ' + (d.workstation || '未检测到'));
  Object.entries(d.tools || {}).forEach(([k, v]) => {
    lines.push((v.exists ? '✔ ' : '✘ ') + k + '  ' + (v.path || ''));
  });
  (d.checks || []).forEach(c => {
    lines.push((c.ok ? '✔ ' : '✘ ') + c.cmd + '   rc=' + c.rc + (c.out ? '\n    ' + c.out.split('\n')[0] : ''));
  });
  box.textContent = lines.join('\n');
});

$('#sSave').addEventListener('click', async () => {
  const patch = {
    vmRoots: $('#sVmRoots').value.split('\n').map(x => x.trim()).filter(Boolean),
    isoDirs: $('#sIsoDirs').value.split('\n').map(x => x.trim()).filter(Boolean),
    guestUser: $('#sUser').value.trim(),
    guestPassword: $('#sPwd').value,
    httpPort: parseInt($('#sPort').value || '58888', 10),
    vmwareDir: $('#sWsDir').value.trim()
  };
  const d = await api('/api/settings', patch);
  if (d.ok) {
    toast(d.msg || '设置已保存', 'ok');
    closeModal('settingsModal');
    load();
  } else {
    toast(d.error || '保存失败', 'err');
  }
});

/* ---------------- 实时画面全屏 ---------------- */
$('#vncConnect').addEventListener('click', () => {
  const vm = curVm();
  if (vm) vncConnect(vm);
});

$('#dVncShot').addEventListener('click', async () => {
  const vm = curVm();
  if (!vm) return;
  window.open(`/api/shot?id=${vm.id}&t=${Date.now()}`, '_blank');
});

$('#dFull').addEventListener('click', openLightbox);
$('#lbClose').addEventListener('click', closeLightbox);
$('#lbZoom').addEventListener('click', toggleZoom);
$('#lbStage').addEventListener('dblclick', toggleZoom);
$('#dScreen').addEventListener('dblclick', openLightbox);
$('#lightbox').addEventListener('click', e => { if (e.target.id === 'lightbox') closeLightbox(); });

/* ---------------- 键盘快捷键 ---------------- */
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    if (lbOpen) closeLightbox();
    else if ($('.modal.show')) $$('.modal.show').forEach(m => closeModal(m.id));
    else closeDrawer();
  }
  // 不再劫持 Ctrl+R / F5：浏览器原生刷新就能正确恢复数据
});

/* ---------------- 用户菜单 / 改密 / 退出 ---------------- */
$('#btnUser').addEventListener('click', e => {
  e.stopPropagation();
  $('#umPop').classList.toggle('show');
});
document.addEventListener('click', () => $('#umPop') && $('#umPop').classList.remove('show'));

$('#umPwd').addEventListener('click', () => {
  $('#umPop').classList.remove('show');
  $('#pwdSub').textContent = S.user || 'admin';
  $('#pwdOld').value = ''; $('#pwdNew').value = ''; $('#pwdNew2').value = '';
  $('#pwdTip').textContent = '修改后需要重新登录。';
  openModal('pwdModal');
  setTimeout(() => $('#pwdOld').focus(), 60);
});

$('#btnPwdSave').addEventListener('click', async () => {
  const oldPwd = $('#pwdOld').value, p1 = $('#pwdNew').value, p2 = $('#pwdNew2').value;
  if (!oldPwd) { toast('请填写当前密码', 'err'); return; }
  if (p1.length < 6) { toast('新密码至少 6 位', 'err'); return; }
  if (p1 !== p2) { toast('两次输入的新密码不一致', 'err'); return; }
  $('#btnPwdSave').disabled = true;
  const d = await api('/api/auth/password', { oldPassword: oldPwd, newPassword: p1 });
  $('#btnPwdSave').disabled = false;
  if (d.ok) {
    toast('密码已修改，请重新登录', 'ok');
    setTimeout(() => location.replace('/login?next=' + encodeURIComponent('/')), 600);
  } else {
    toast(d.error || d.msg || '修改失败', 'err');
  }
});

$('#umLogout').addEventListener('click', async () => {
  await api('/api/logout', {});
  location.replace('/login');
});

/* ---------------- 首次配置向导 ---------------- */
let setupDetected = null;
async function openSetup(auto) {
  setupShown = true;
  const d = await api('/api/setup', { action: 'detect' });
  if (d.error) return;
  setupDetected = d;
  fillSetup(d, auto);
  openModal('setupModal');
}

function fillSetup(d, auto) {
  const cur = d.current || {};
  // 用户已经配置过且路径有效时，不覆盖用户输入；否则用探测结果预填
  const roots = (cur.vmRoots && cur.vmRoots.length) ? cur.vmRoots : (d.vmDir ? [d.vmDir] : []);
  // 自动探测到的 ISO 目录追加在后面（去重）
  const curIsos = (cur.isoDirs || []).slice();
  (d.isoDirs || []).forEach(x => { if (!curIsos.some(y => y.toLowerCase() === x.toLowerCase())) curIsos.push(x); });
  if (!cur.vmwareDir && d.workstation && auto) $('#setupWs').value = d.workstation;
  else if (!$('#setupWs').value) $('#setupWs').value = cur.vmwareDir || d.workstation || '';
  if (!$('#setupRoots').value || auto) $('#setupRoots').value = roots.join('\n');
  if (!$('#setupIsos').value || auto) $('#setupIsos').value = curIsos.join('\n');
  $('#setupWsTip').textContent = d.workstation
    ? '已自动探测到：' + d.workstation
    : '没有自动探测到 VMware，请手动填写含 vmrun.exe 的目录';
  renderHealth(d.health);
}

function renderHealth(h) {
  const box = $('#setupHealth');
  if (!h) { box.textContent = '—'; return; }
  const lines = [];
  lines.push((h.workstation && h.workstation.ok ? '✔ ' : '✘ ') + 'VMware: ' + ((h.workstation || {}).path || '未找到'));
  (h.vmRoots || []).forEach(x => lines.push((x.ok ? '✔ ' : '✘ ') + '虚拟机目录: ' + x.path));
  (h.isoDirs || []).forEach(x => lines.push((x.ok ? '✔ ' : '✘ ') + 'ISO 目录: ' + x.path));
  if (!lines.length) lines.push('（尚未配置任何目录）');
  box.textContent = lines.join('\n');
}

$('#setupRedetect').addEventListener('click', async () => {
  const d = await api('/api/setup', { action: 'detect' });
  if (d.error) return;
  setupDetected = d;
  if (d.workstation) $('#setupWs').value = d.workstation;
  if (d.vmDir) $('#setupRoots').value = d.vmDir;
  if (d.isoDirs && d.isoDirs.length) $('#setupIsos').value = d.isoDirs.join('\n');
  $('#setupWsTip').textContent = d.workstation ? '已自动探测到：' + d.workstation : '没有自动探测到 VMware，请手动填写';
  renderHealth(d.health);
  toast('已重新探测', 'ok');
});

$('#btnSetupSave').addEventListener('click', async () => {
  const body = {
    vmwareDir: $('#setupWs').value.trim(),
    vmRoots: $('#setupRoots').value.split('\n').map(x => x.trim()).filter(Boolean),
    isoDirs: $('#setupIsos').value.split('\n').map(x => x.trim()).filter(Boolean),
    finish: true
  };
  const d = await api('/api/setup', body);
  if (d.error) { toast(d.error, 'err'); return; }
  if (!d.workstation) {
    toast('这个目录下没有 vmrun.exe，可以继续使用，但创建虚拟机前需要填对', 'err');
  }
  renderHealth(d.health);
  closeModal('setupModal');
  toast('配置已保存', 'ok');
  load(true);
});

/* ---------------- 任务中心 ---------------- */
let openJobId = null;
let jobsTimer = null;

const JOB_STATUS = {
  running: ['执行中', 'running'], done: ['已完成', 'done'],
  error: ['失败', 'error'], waiting: ['等待确认', 'waiting'], interrupted: ['已中断', 'error']
};

async function openJobsModal(id) {
  openModal('jobsModal');
  await loadJobsList();
  if (id) selectJob(id);
  if (jobsTimer) clearInterval(jobsTimer);
  jobsTimer = setInterval(async () => {
    if (!$('#jobsModal').classList.contains('show')) { clearInterval(jobsTimer); jobsTimer = null; return; }
    await loadJobsList();
    if (openJobId) await renderJobDetail(openJobId, true);
  }, 1500);
}

async function loadJobsList() {
  const d = await api('/api/jobs');
  const list = d.jobs || [];
  const box = $('#jobsList');
  if (!list.length) { box.innerHTML = '<div class="hint">还没有任务记录</div>'; return; }
  const running = list.filter(j => j.status === 'running').length;
  const badge = $('#jobBadge');
  badge.textContent = running;
  badge.classList.toggle('hidden', running === 0);
  box.innerHTML = list.map(j => {
    const [txt, cls] = JOB_STATUS[j.status] || [j.status, 'off'];
    const targets = (j.targets || []).map(t => t.state);
    const ok = targets.filter(s => s === 'done').length;
    const fail = targets.filter(s => s === 'error').length;
    return `<div class="jobcard ${openJobId === j.id ? 'on' : ''}" data-jid="${j.id}">
      <div class="jc-top"><b>${esc(j.title)}</b><span class="jstate ${cls}">${txt}</span></div>
      <div class="jc-sub">
        ${j.stage ? esc(j.stage) : ''}${j.stage ? ' · ' : ''}${ok}/${j.total || (j.targets || []).length || '?'} 完成${fail ? ' · ' + fail + ' 失败' : ''} · ${durText(j.elapsed || 0)}
      </div>
      <div class="jc-bar"><i style="width:${j.percent || 0}%"></i></div>
    </div>`;
  }).join('');
  // 顶部「任务」徽标
  const topBadge = $('#jobBadge');
  if (!running) topBadge.classList.add('hidden');
}

$('#jobsList').addEventListener('click', e => {
  const card = e.target.closest('.jobcard');
  if (card) selectJob(card.dataset.jid);
});

async function selectJob(id) {
  openJobId = id;
  $$('#jobsList .jobcard').forEach(c => c.classList.toggle('on', c.dataset.jid === id));
  await renderJobDetail(id, false);
}

async function renderJobDetail(id, keepScroll) {
  const d = await api(`/api/job?id=${id}&since=0`);
  if (d.error) { $('#jobDetail').innerHTML = `<div class="hint">${esc(d.error)}</div>`; return; }
  const [stTxt, stCls] = JOB_STATUS[d.status] || [d.status, 'off'];
  const targets = d.targets || [];
  const tHtml = targets.map(t => {
    const [tt, tc] = JOB_STATUS[t.state === 'done' ? 'done' : (t.state === 'error' ? 'error' : (t.state === 'running' ? 'running' : 'waiting'))] || [t.state, 'off'];
    return `<div class="target-row ${t.state}">
      <span class="tname">${esc(t.name)}</span>
      <span class="tstage">${esc(t.stage || t.msg || '')}</span>
      <span class="tstate ${tc}">${tt}</span>
    </div>`;
  }).join('');
  const logs = (d.logs || []).map(l =>
    `<div class="l ${l.l || ''}"><span class="ts">${l.t}s</span>${esc(l.m)}</div>`).join('');
  const html = `
    <div class="jd-head">
      <div><b>${esc(d.title)}</b> <span class="jstate ${stCls}">${stTxt}</span></div>
      <div class="muted" style="font-size:12px;margin-top:3px">
        ${d.stage ? '阶段：' + esc(d.stage) + ' · ' : ''}${d.done}/${d.total || '?'} · 耗时 ${durText(d.elapsed || 0)}
        ${d.error ? ' · <span style="color:var(--red)">' + esc(d.error) + '</span>' : ''}
      </div>
    </div>
    ${targets.length ? `<div class="targets">${tHtml}</div>` : ''}
    <div class="jobbody" id="jdLogs">${logs || '<span class="muted">暂无日志</span>'}</div>`;
  const box = $('#jobDetail');
  box.innerHTML = html;
  if (keepScroll) {
    const el = $('#jdLogs');
    if (el) el.scrollTop = el.scrollHeight;
  } else {
    setTimeout(() => { const el = $('#jdLogs'); if (el) el.scrollTop = el.scrollHeight; }, 30);
  }
}

$('#btnJobs').addEventListener('click', () => openJobsModal());

/* ---------------- 清理任务 / 一键重置 ---------------- */
let resetData = null;
const L = (zh, en) => (window.I18N && I18N.getLang() === 'en') ? en : zh;
/* 后端返回的是运行数据（中文标签保持原文），英文模式下由前端给出对应译名 */
const RESET_LABELS = {
  '克隆机身份上报记录': 'Clone identity reports',
  'ISO 自动安装探测报告': 'ISO auto-install probe reports',
  'MAC 分配序号': 'MAC allocation counter',
  '虚拟机元数据 / IP 占用': 'VM metadata / IP reservations',
  '自动安装应答文件': 'Unattended answer files',
  '控制台画面缓存': 'Console screen cache'
};

$('#jobsClear').addEventListener('click', async () => {
  if (!confirm(L('清理已完成 / 失败 / 中断的任务记录？\n执行中的任务会保留，此操作不可撤销。',
                  'Clear finished / failed / interrupted job records?\nRunning jobs are kept. This cannot be undone.'))) return;
  const d = await api('/api/jobs/clear', { scope: 'finished' });
  if (d.error) return;
  toast(d.msg, 'ok');
  await loadJobsList();
  refreshJobBadge();
});

function renderResetPreview(d) {
  if (!d) return;
  const clean = d.level === 'clean';
  const rows = [];
  const row = (k, v, cls, sub) => rows.push(
    `<div class="rp-row"><span class="k">${esc(k)}</span><span class="v ${cls || ''}">${esc(v)}</span>` +
    (sub ? `<span class="sub">${esc(sub)}</span>` : '') + '</div>');
  const unit = (n, zh, en) => n + ' ' + L(zh, en);

  row(L('虚拟机', 'Virtual machines'), clean ? L('全部移入回收站', 'All moved to Recycle Bin') : L('保留不动', 'Kept'),
      clean ? 'warn' : 'keep',
      unit(d.vms.count, '台', 'VMs') + (d.vms.running ? ' · ' + unit(d.vms.running, '台运行中', 'running') : ''));
  row(L('任务记录', 'Job records'), L('清空历史任务', 'Clear history'), 'warn',
      unit(d.jobs.count, '条', 'records') + (d.jobs.running ? ' · ' + unit(d.jobs.running, '条执行中保留', 'running kept') : ''));
  (d.files || []).forEach(f => {
    if (!f.exists) return;
    const items = (f.items || '').replace(/(\d+)\s*条/, (m, n) => unit(Number(n), '条', 'records'));
    row(f.name, L(f.label, RESET_LABELS[f.label] || f.label), '',
        [items, f.sizeText].filter(Boolean).join(' · '));
  });
  (d.dirs || []).forEach(x => {
    if (!x.exists || !x.count) return;
    row(x.name, L(x.label, RESET_LABELS[x.label] || x.label), '',
        unit(x.count, '项', 'files') + ' · ' + x.sizeText);
  });
  const keep = (d.keep || []).filter(k => k.exists).map(k => k.name).join(' / ');
  row(L('保持不变', 'Kept as-is'), L('设置 / 账号 / 会话', 'Settings / accounts / session'), 'keep', keep);

  let html = rows.join('');
  if (d.vms.names && d.vms.names.length) {
    html += `<div class="rp-names">${L('虚拟机名称', 'VM names')}：${esc(d.vms.names.join('、'))}` +
            (d.vms.truncated ? ' …' : '') + '</div>';
  }
  html += `<div class="rp-note">${esc(L(d.recycleNote,
    'VM folders go to the Recycle Bin and can be restored; emptying the Recycle Bin is irreversible.'))}</div>`;
  $('#resetPreview').innerHTML = html;
}

async function loadResetPreview() {
  const level = ($('input[name=resetLevel]:checked') || {}).value || 'clean';
  $('#resetPreview').innerHTML = `<span class="muted">${L('正在读取影响清单…', 'Loading impact list…')}</span>`;
  const d = await api('/api/reset/preview', { level });
  if (!d || d.error) { $('#resetPreview').innerHTML = `<span class="muted">${esc((d && d.error) || 'error')}</span>`; return; }
  resetData = d;
  renderResetPreview(d);
}

function openReset() {
  closeModal('jobsModal');
  closeModal('settingsModal');
  openModal('resetModal');
  $('#resetAck').checked = false;
  $('#resetEmptyRecycle').checked = false;
  $('#resetGo').disabled = true;
  loadResetPreview();
}

$('#btnOpenReset').addEventListener('click', openReset);
$('#sOpenReset').addEventListener('click', openReset);
$$('input[name=resetLevel]').forEach(r => r.addEventListener('change', () => {
  $('#resetAck').checked = false;
  $('#resetGo').disabled = true;
  loadResetPreview();
}));
$('#resetAck').addEventListener('change', () => { $('#resetGo').disabled = !$('#resetAck').checked; });
document.addEventListener('i18n:change', () => {
  if ($('#resetModal').classList.contains('show')) renderResetPreview(resetData);
});

$('#resetGo').addEventListener('click', async () => {
  if (!resetData || !$('#resetAck').checked) return;
  const clean = resetData.level === 'clean';
  const wipe = $('#resetEmptyRecycle').checked;
  const warn = clean
    ? L(`即将删除全部 ${resetData.vms.count} 台虚拟机并清空历史任务与运行数据。\n虚拟机目录移入回收站${wipe ? '，且回收站会被清空（不可撤销）' : '，可从回收站还原'}。\n设置与登录账号保持不变。\n\n确认执行？`,
        `This will delete all ${resetData.vms.count} VMs and clear job history / runtime data.\nVM folders go to the Recycle Bin${wipe ? ', which will also be emptied (irreversible)' : ' (restorable)'}.\nSettings and accounts are kept.\n\nProceed?`)
    : L('即将清空历史任务、报告与缓存，虚拟机全部保留。\n\n确认执行？',
        'This clears job history, reports and caches. All VMs are kept.\n\nProceed?');
  if (!confirm(warn)) return;
  const d = await api('/api/reset', {
    level: resetData.level, token: resetData.token, confirm: true, emptyRecycle: wipe
  });
  if (d.error) return;
  resetData = null;
  closeModal('resetModal');
  toast(d.msg || L('已开始重置', 'Reset started'), 'ok');
  await openJobsModal(d.job);
});

/* ---------------- 启动 ---------------- */
load().then(() => {
  const h = location.hash;
  if (h === '#new') { updateIsoTip(); openModal('createModal'); }
  const m = h.match(/^#vm=([\w-]+)/);
  if (m) openDrawer(m[1]);
});
setInterval(() => { if (!document.hidden && !document.querySelector('.modal.show')) load(); }, 6000);
setInterval(refreshJobBadge, 5000);

async function refreshJobBadge() {
  const d = await api('/api/jobs');
  if (!d || !d.jobs) return;
  const running = d.jobs.filter(j => j.status === 'running').length;
  const badge = $('#jobBadge');
  if (!badge) return;
  badge.textContent = running;
  badge.classList.toggle('hidden', running === 0);
}
refreshJobBadge();
