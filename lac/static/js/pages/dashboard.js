import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, fmt, bar, card, sourceLine, statusBadge } from '../ui.js';
import { lineChart } from '../chart.js';
import { quick } from '../actions.js';

addStrings({
  'dash.desc': ['Live state of this machine, sampled every 2 seconds from /proc and standard tools.', '/proc 와 표준 도구에서 2초마다 수집한 이 컴퓨터의 실시간 상태입니다.'],
  'dash.cpu': ['CPU', 'CPU'], 'dash.live': ['Live', '실시간'], 'dash.memory': ['Memory', '메모리'], 'dash.swap': ['Swap', '스왑'], 'dash.disk_root': ['Disk /', '디스크 /'],
  'dash.net': ['Network', '네트워크'], 'dash.uptime': ['Uptime', '가동 시간'], 'dash.load': ['Load average', '평균 부하'],
  'dash.cpu_history': ['CPU & memory', 'CPU와 메모리'], 'dash.net_history': ['Network throughput', '네트워크 처리량'], 'dash.last5': ['last 5 min', '최근 5분'],
  'dash.cores': ['Per core', '코어별'], 'dash.system': ['System', '시스템'], 'dash.disks': ['Filesystems', '파일시스템'], 'dash.services': ['Key services', '주요 서비스'],
  'dash.summary': ['Health', '상태 점검'], 'dash.receive': ['Receive', '수신'], 'dash.send': ['Send', '송신'], 'dash.recent': ['Recent activity', '최근 작업'],
  'dash.quick': ['Quick actions', '빠른 작업'], 'dash.q_user': ['New user', '사용자 추가'], 'dash.q_term': ['Terminal', '터미널'], 'dash.q_svc': ['Services', '서비스'],
  'dash.q_fw': ['Firewall', '방화벽'], 'dash.q_logs': ['Logs', '로그'], 'dash.q_backup': ['Backup', '백업'], 'dash.free': ['{v} free', '{v} 남음'],
  'dash.start': ['Start', '시작'], 'dash.stop': ['Stop', '중지'], 'dash.restart': ['Restart', '재시작'], 'dash.no_activity': ['No actions yet', '아직 실행한 작업이 없습니다'],
  'dash.all': ['View all', '전체 보기'], 'dash.check_cpu': ['CPU below 90 %', 'CPU 90% 미만'], 'dash.check_mem': ['Memory below 90 %', '메모리 90% 미만'],
  'dash.check_disk': ['All filesystems below 90 %', '모든 파일시스템 90% 미만'], 'dash.check_svc': ['No failed key services', '실패한 주요 서비스 없음'],
  'dash.check_helper': ['Privileged helper ready', '권한 헬퍼 준비됨'],
  hostname: ['Hostname', '호스트 이름'], os: ['OS', '운영체제'], kernel: ['Kernel', '커널'], cpu_model: ['CPU model', 'CPU 모델'], cores: ['Cores', '코어'],
  virtualization: ['Virtualization', '가상화'], used_of: ['{used} of {total}', '{total} 중 {used}'], mount: ['Mount', '마운트'],
  'sum.ok': ['All checks normal', '모든 항목 정상'], 'sum.cpu_high': ['CPU usage is high', 'CPU 사용률이 높습니다'], 'sum.mem_high': ['Memory usage is high', '메모리 사용률이 높습니다'],
  'sum.disk_high': ['{m} is {p}% full', '{m} 사용률 {p}%'], 'sum.svc_failed': ['{u} has failed', '{u} 실패 상태'], 'sum.helper': ['Privileged helper not ready', '권한 헬퍼 미준비'],
});

const RO = ['iso9660', 'squashfs', 'udf'];
const C = 2 * Math.PI * 32;
function ring() {
  const val = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 76 76'); svg.setAttribute('class', 'ring'); svg.setAttribute('aria-hidden', 'true');
  svg.innerHTML = '<circle class="track" cx="38" cy="38" r="32"/>';
  [['class', 'val'], ['cx', 38], ['cy', 38], ['r', 32], ['stroke-dasharray', C], ['stroke-dashoffset', C]].forEach(([k, v]) => val.setAttribute(k, v));
  svg.append(val);
  svg.set = p => { val.setAttribute('stroke-dashoffset', C * (1 - Math.min(100, Math.max(0, p)) / 100)); svg.setAttribute('class', 'ring ' + (p >= 90 ? 'err' : p >= 75 ? 'warn' : '')); };
  return svg;
}

export async function render(root, ctx) {
  const heroTitle = h('h1'), heroMeta = h('div.h-meta'), heroTop = h('div.h-top');
  const q = (href, ic, key) => h('a', { href }, icon(ic), t(key));
  root.append(h('section.dash-hero',
    h('div', heroTop, heroTitle, heroMeta),
    h('div.quick', { 'aria-label': t('dash.quick') }, q('#/users?new=1', 'user', 'dash.q_user'), q('#/terminal', 'terminal', 'dash.q_term'), q('#/services', 'server', 'dash.q_svc'),
      q('#/firewall', 'shield', 'dash.q_fw'), q('#/logs', 'logs', 'dash.q_logs'), q('#/backup', 'save', 'dash.q_backup'))));

  const tile = (ic, label, withRing = true) => {
    const v = h('div.value'), f = h('div.foot'), c = h('canvas'), r = withRing ? ring() : null;
    const el = h('div.card.gauge-tile', h('div', h('div.label', icon(ic), label), v, f), r, withRing ? null : c);
    return { el, v, f, c, r };
  };
  const cpu = tile('cpu', t('dash.cpu')), mem = tile('memory', t('dash.memory')), disk = tile('disk', t('dash.disk_root')), net = tile('network', t('dash.net'), false);
  root.append(h('div.grid.c4', { style: { marginBottom: '16px' } }, cpu.el, mem.el, disk.el, net.el));
  const netSpark = lineChart(net.c, { series: [{ color: '--chart-1' }, { color: '--chart-2', fill: false }], spark: true, points: 60 });

  const c1 = h('canvas'), c2 = h('canvas');
  const legend = pairs => h('div.legend', pairs.map(([c, l]) => h('span', h('i', { style: { background: `var(${c})` } }), l)));
  const diskBox = h('div'), heatBox = h('div.heat'), svcBox = h('div'), sumBox = h('div'), actBox = h('div'), src = h('div');
  root.append(h('div.dash-grid',
    h('div.stack',
      card(t('dash.cpu_history'), [legend([['--chart-1', 'CPU %'], ['--chart-2', t('dash.memory') + ' %']]), h('div.chart-box', c1)],
        { iconName: 'activity', actions: h('span.muted.tiny', t('dash.last5')) }),
      card(t('dash.net_history'), [legend([['--chart-1', t('dash.receive')], ['--chart-2', t('dash.send')]]), h('div.chart-box', { style: { height: '180px' } }, c2)],
        { iconName: 'network', actions: h('span.muted.tiny', t('dash.last5')) }),
      h('div.grid.c2', card(t('dash.disks'), diskBox, { iconName: 'disk', flush: true, actions: h('a.small', { href: '#/storage' }, t('nav.storage'), ' →') }),
        card(t('dash.cores'), heatBox, { iconName: 'cpu' }))),
    h('div.stack',
      card(t('dash.summary'), sumBox, { iconName: 'shieldcheck' }),
      card(t('dash.services'), svcBox, { iconName: 'server', flush: true, actions: h('a.small', { href: '#/services' }, t('dash.all'), ' →') }),
      card(t('dash.recent'), actBox, { iconName: 'history', flush: true, actions: h('a.small', { href: '#/audit' }, t('dash.all'), ' →') }))), src);

  const cpuChart = lineChart(c1, { series: [{ color: '--chart-1', label: 'CPU' }, { color: '--chart-2', label: 'MEM', fill: false }], max: 100, fmtY: v => `${Math.round(v)}%` });
  const netChart = lineChart(c2, { series: [{ color: '--chart-1', label: 'RX' }, { color: '--chart-2', label: 'TX' }], fmtY: v => fmt.rate(v) });

  let d = null;
  async function recent() {
    let items = [];
    try { items = (await api.get('/api/audit', { limit: 5 })).items; } catch { /* audit optional here */ }
    clear(actBox, items.length ? items.map(r => {
      const s = (r.steps || [])[0];
      return h('a.svc-row', { href: `#/audit?id=${r.id}`, style: { color: 'inherit', textDecoration: 'none' } },
        h('div.s-main', h('b', r.title || r.action), h('span.mono', s ? (s.kind === 'api' ? (s.api || s.display) : s.display) : r.action)), statusBadge(r.status));
    }) : h('div.empty', icon('history'), t('dash.no_activity')));
  }
  async function full() {
    d = await api.get('/api/dashboard');
    const hist = d.history || [];
    cpuChart.set([hist.map(p => p.cpu), hist.map(p => p.mem)]);
    netChart.set([hist.map(p => p.rx), hist.map(p => p.tx)]);
    netSpark.set([hist.map(p => p.rx), hist.map(p => p.tx)]);
    const i = d.info;
    clear(heroTop, h('span.badge.ok', h('span.dot.ok'), t('dash.live')), ctx.target ? h('span.badge.accent', icon('globe', 'sm'), `ssh ${ctx.target.user}@${ctx.target.host}`) : null, h('span', i.os));
    heroTitle.textContent = i.hostname;
    clear(heroMeta, h('span', icon('cpu'), `${i.cores} ${t('cores')} · ${i.cpu_model}`), h('span', icon('layers'), `${i.kernel} · ${i.arch}`),
      h('span', icon('clock'), t('dash.uptime'), ' ', h('b', { id: 'uptime' }, fmt.dur(d.uptime))), i.virtualization ? h('span', icon('server'), i.virtualization) : null);
    clear(diskBox, d.disks.map(x => h('div.fs-row', h('div.fs-top', h('b', { title: x.target }, x.target), h('span', `${x.percent}% · ${t('used_of', { used: fmt.bytes(x.used), total: fmt.bytes(x.size) })}`)),
      bar(x.percent, RO.includes(x.fstype) ? 'neutral' : ''), h('div.sub.tiny.muted', { style: { marginTop: '5px' } }, `${x.source} · ${x.fstype}`))));
    clear(svcBox, d.services.map(s => {
      const on = s.active === 'active';
      const act = (a, ic, k) => h('button.btn.ghost.icon.sm', { title: t(k), 'aria-label': `${t(k)} ${s.unit}`, onclick: () => quick(a, { unit: s.unit }, `${t(k)}: ${s.unit}`, ic, t(k)) }, icon(ic, 'sm'));
      return h('div.svc-row', h('span.dot', { class: on ? 'ok' : s.active === 'failed' ? 'err' : '' }),
        h('div.s-main', h('b', s.unit.replace('.service', '')), h('span', `${s.active} · ${s.enabled} · ${s.description}`)),
        h('div.s-act', on ? [act('service.restart', 'restart', 'dash.restart'), act('service.stop', 'stop', 'dash.stop')] : act('service.start', 'play', 'dash.start')));
    }));
    clear(src, sourceLine(d._source));
    tick(hist[hist.length - 1]);
    recent();
  }
  function tick(p) {
    if (!p || !d) return;
    const m = d.memory;
    cpu.v.replaceChildren(String(p.cpu.toFixed(1)), h('small', '%')); cpu.r.set(p.cpu); cpu.f.textContent = `${t('dash.load')} ${d.load.map(x => x.toFixed(2)).join(' · ')}`;
    mem.v.replaceChildren(String(p.mem.toFixed(1)), h('small', '%')); mem.r.set(p.mem); mem.f.textContent = `${fmt.bytes(m.used)} / ${fmt.bytes(m.total)} · ${t('dash.swap')} ${fmt.pct(p.swap)}`;
    const r = d.disks.find(x => x.target === '/') || d.disks[0];
    if (r) { disk.v.replaceChildren(String(r.percent), h('small', '%')); disk.r.set(r.percent); disk.f.textContent = `${t('dash.free', { v: fmt.bytes(r.avail) })} / ${fmt.bytes(r.size)}`; }
    net.v.replaceChildren(h('span', '↓ ', fmt.rate(p.rx))); net.f.textContent = `↑ ${fmt.rate(p.tx)}`;
    clear(heatBox, (p.cores || []).map((c, k) => { const el = h('div', { title: `CPU${k} ${Math.round(c)}%` }, h('span', `CPU${k}`), h('b', `${Math.round(c)}%`)); el.style.setProperty('--p', Math.round(c * .85)); return el; }));
    const failed = d.services.filter(s => s.active === 'failed');
    const full90 = d.disks.filter(x => x.percent >= 90 && !RO.includes(x.fstype));
    const hs = ctx.meta.helper;
    const checks = [[p.cpu <= 90, 'dash.check_cpu', t('sum.cpu_high')], [p.mem <= 90, 'dash.check_mem', t('sum.mem_high')],
      [!full90.length, 'dash.check_disk', full90.map(x => t('sum.disk_high', { m: x.target, p: x.percent })).join(', ')],
      [!failed.length, 'dash.check_svc', failed.map(s => t('sum.svc_failed', { u: s.unit })).join(', ')], ctx.target ? null : [hs.usable && hs.current, 'dash.check_helper', t('sum.helper')]].filter(Boolean);
    clear(sumBox, checks.map(([ok, k, bad]) => h('div.health-item', icon(ok ? 'check' : 'alert', ok ? 'ok' : 'warn'), h('span', ok ? t(k) : bad))));
  }
  let last = 0;
  async function poll() {
    try {
      const m = await api.get('/api/metrics');
      if (m.latest && m.latest.t !== last) {
        last = m.latest.t;
        d.memory = m.memory; d.load = m.load;
        cpuChart.push([m.latest.cpu, m.latest.mem]); netChart.push([m.latest.rx, m.latest.tx]); netSpark.push([m.latest.rx, m.latest.tx]);
        tick(m.latest);
        const u = document.getElementById('uptime'); if (u) u.textContent = fmt.dur(m.uptime);
      }
    } catch { /* keep polling */ }
  }
  await full();
  const iv = setInterval(poll, 2000);
  const iv2 = setInterval(full, 30000);
  const redraw = () => { cpuChart.redraw(); netChart.redraw(); netSpark.redraw(); };
  window.addEventListener('lac:theme', redraw);
  return { refresh: full, destroy() { clearInterval(iv); clearInterval(iv2); window.removeEventListener('lac:theme', redraw); [cpuChart, netChart, netSpark].forEach(c => c.destroy()); } };
}
