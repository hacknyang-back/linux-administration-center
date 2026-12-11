import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, sourceLine, dataTable, tabs, fmt, drawer, loading, kv } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'proc.tree': ['Parent chain and children', '부모 계보와 자식 프로세스'], 'proc.unit': ['Unit (from cgroup)', '유닛 (cgroup 기준)'], 'proc.gone': ['The process has ended.', '프로세스가 종료되었습니다.'],
  'proc.renice': ['Priority', '우선순위'], 'proc.now': ['now', '현재'],
  'proc.nice_help': ['-20 (highest) … 19 (lowest). Raising it is allowed for your own processes; lowering it needs root (sudo renice).', '-20 (가장 높음) … 19 (가장 낮음). 자기 프로세스의 값을 올리는 것은 누구나, 낮추는 것은 root 만 가능합니다 (sudo renice).'],
  'proc.desc': ['Processes from ps, sockets from ss. Ports link to the owning process. Without the helper, ss shows owners only for your own processes.',
    'ps 로 프로세스를, ss 로 소켓을 보여줍니다. 포트는 소유 프로세스와 연결됩니다. 헬퍼가 없으면 ss 는 자신의 프로세스만 표시합니다.'],
  'proc.processes': ['Processes', '프로세스'], 'proc.listening': ['Listening ports', '수신 대기 포트'], 'proc.established': ['Connections', '연결'],
  'proc.cpu': ['CPU %', 'CPU %'], 'proc.mem': ['MEM %', '메모리 %'], 'proc.rss': ['RSS', 'RSS'], 'proc.elapsed': ['Running', '실행 시간'], 'proc.end': ['End', '종료'],
  'proc.signal': ['Signal', '시그널'], 'proc.auto': ['Auto refresh', '자동 새로고침'], 'proc.hide_kernel': ['Hide kernel threads', '커널 스레드 숨김'],
  'proc.local': ['Local address', '로컬 주소'], 'proc.peer': ['Peer', '상대 주소'], 'proc.process': ['Process', '프로세스'],
  'proc.partial': ['Process owners are partial (not root).', '프로세스 소유 정보가 일부만 표시됩니다 (root 아님).'], 'proc.full': ['All owners visible (ss via helper).', '모든 소유 정보 표시 (헬퍼 경유 ss).'],
  'proc.kill_title': ['End process', '프로세스 종료'],
  'proc.sig_help': ['TERM = polite stop · KILL = force · HUP = reload · INT = Ctrl+C · STOP/CONT = pause/resume', 'TERM = 정상 종료 · KILL = 강제 · HUP = 재시작/설정 · INT = Ctrl+C · STOP/CONT = 일시정지/재개'],
});

export async function render(root, ctx) {
  const body = h('div');
  let tab = 'processes', auto = true, hideK = true;
  const tb = tabs([{ id: 'processes', label: t('proc.processes'), icon: 'activity' }, { id: 'listening', label: t('proc.listening'), icon: 'network' },
    { id: 'established', label: t('proc.established'), icon: 'link' }], id => { tab = id; load(); });
  root.append(pageHead('activity', t('nav.processes'), t('proc.desc'), [
    h('label.row.small', { style: { gap: '6px' } }, h('input', { type: 'checkbox', checked: auto, onchange: e => { auto = e.target.checked; } }), t('proc.auto')),
    h('button.btn', { onclick: () => load() }, icon('refresh', 'sm'), t('refresh'))]), tb, body);

  const kill = p => runAction({ action: 'process.kill', title: `${t('proc.kill_title')}: ${p.comm} (${p.pid})`, iconName: 'x', submitLabel: t('proc.end'),
    fixed: { pid: p.pid }, values: { signal: 'TERM' },
    fields: [{ name: 'signal', label: t('proc.signal'), type: 'select', full: true, help: t('proc.sig_help'), options: ['TERM', 'KILL', 'HUP', 'INT', 'STOP', 'CONT'].map(x => ({ value: x, label: 'SIG' + x })) }] });

  const renice = p => runAction({ action: 'process.renice', title: `renice: ${p.comm} (${p.pid})`, iconName: 'zap', fixed: { pid: p.pid },
    values: { nice: Number(p.ni) || 0 }, fields: [{ name: 'nice', label: `nice (${t('proc.now')} ${p.ni})`, type: 'number', full: true, help: t('proc.nice_help') }] }).then(() => load());

  const procTable = dataTable({ key: 'pid', initialSort: 'cpu', pageSize: 200, columns: [
    { key: 'pid', label: 'PID', num: true, sort: true }, { key: 'user', label: t('user'), sort: true },
    { key: 'cpu', label: t('proc.cpu'), num: true, sort: true, render: p => h('span', { style: p.cpu > 50 ? { color: 'var(--err)', fontWeight: 700 } : null }, p.cpu.toFixed(1)) },
    { key: 'mem', label: t('proc.mem'), num: true, sort: true, render: p => p.mem.toFixed(1) },
    { key: 'rss', label: t('proc.rss'), num: true, sort: true, render: p => fmt.bytes(p.rss) },
    { key: 'ni', label: 'NI', num: true, sort: true, render: p => h('span.mono', { style: p.ni !== '0' && p.ni !== '-' ? { fontWeight: 700 } : null }, p.ni) },
    { key: 'elapsed', label: t('proc.elapsed'), num: true, sort: true, render: p => fmt.dur(p.elapsed) },
    { key: 'comm', label: t('command'), sort: true, render: p => h('div', h('div.name.small', p.comm), h('div.sub.mono', { style: { maxWidth: 'min(400px, 21vw)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }, title: p.args }, p.args)) },
    { key: '', label: '', cls: 'actions', render: p => p.kernel ? '' : h('div.row', { style: { gap: '6px', justifyContent: 'flex-end', flexWrap: 'nowrap' } },
      p.ni !== '-' ? h('button.btn.sm', { onclick: () => renice(p) }, t('proc.renice')) : null,
      h('button.btn.sm.danger', { onclick: () => kill(p) }, icon('x', 'sm'), t('proc.end'))) }],
    searchKeys: ['pid', 'user', 'comm', 'args'], onRow: p => detail(p.pid),
    toolbar: [h('label.row.small', { style: { gap: '6px' } }, h('input', { type: 'checkbox', checked: hideK, onchange: e => { hideK = e.target.checked; load(); } }), t('proc.hide_kernel'))] });
  async function detail(pid) {
    const b = h('div', loading());
    drawer({ title: `PID ${pid}`, iconName: 'activity', body: b });
    const d = await api.get(`/api/processes/${pid}`);
    if (!d.exists) { clear(b, h('div.muted', t('proc.gone'))); return; }
    const node = (p, me) => h('div.row', { style: { gap: '6px', alignItems: 'center', padding: '3px 8px', borderRadius: '6px', background: me ? 'var(--accent-soft, var(--bg-2))' : null, fontWeight: me ? 700 : 400 } },
      h('span.mono.small', String(p.pid)), h('span.mono', p.comm), h('span.tiny.muted', p.user));
    const tree = h('div.stack', { style: { gap: '2px' } },
      ...d.ancestors.map((p, i) => h('div', { style: { marginLeft: `${i * 14}px` } }, node(p))),
      h('div', { style: { marginLeft: `${d.ancestors.length * 14}px` } }, node({ pid, comm: d.status.Name, user: '' }, true)),
      ...d.children.map(p => h('div', { style: { marginLeft: `${(d.ancestors.length + 1) * 14}px` } }, node(p))));
    clear(b, h('div.section-title', t('proc.tree'), ' (pstree -s -p / ps --ppid)'), tree,
      h('div.section-title', 'systemd'), kv([[t('proc.unit'), d.unit ? h('a.mono', { href: `#/services?q=${encodeURIComponent(d.unit.replace(/\.service$/, ''))}` }, d.unit) : '—'], ['cgroup', h('span.mono.tiny', d.cgroup || '—')]]),
      h('div.section-title', `/proc/${pid}/status`), kv(Object.entries(d.status)),
      h('div.section-title', `/proc/${pid}/cmdline`), h('pre.code.plain', d.cmdline || '—'),
      d.limits.length ? [h('div.section-title', `/proc/${pid}/limits`), h('pre.code.plain', d.limits.join('\n'))] : null, sourceLine(d._source));
  }
  const procCol = { key: 'processes', label: t('proc.process'), render: s => s.processes.length ? s.processes.map(p => h('a.chip.static', { href: `#/processes`, onclick: ev => { ev.preventDefault(); tb.set('processes'); tab = 'processes'; load().then(() => procTable.setQuery(String(p.pid))); } }, `${p.name} (${p.pid})`)) : h('span.muted.small', '—') };
  const listenTable = dataTable({ key: 'k', initialSort: 'port', columns: [
    { key: 'proto', label: 'Proto', sort: true, render: s => h('span.badge', { class: s.proto === 'tcp' ? 'accent' : 'info' }, s.proto) },
    { key: 'address', label: t('proc.local'), sort: true, render: s => h('span.mono', s.address) },
    { key: 'port', label: t('fw.port'), sort: s => Number(s.port), num: true, render: s => h('b.mono', s.port) },
    { key: 'state', label: t('status'), sort: true }, procCol], searchKeys: ['address', 'port', 'proto', s => s.processes.map(p => p.name).join(' ')] });
  const estTable = dataTable({ key: 'k', columns: [
    { key: 'proto', label: 'Proto', sort: true }, { key: 'local', label: t('proc.local'), sort: true, render: s => h('span.mono.small', s.local) },
    { key: 'peer', label: t('proc.peer'), sort: true, render: s => h('span.mono.small', s.peer) }, procCol], searchKeys: ['local', 'peer', s => s.processes.map(p => p.name).join(' ')] });
  const src = h('div');

  async function load() {
    if (tab === 'processes') {
      const d = await api.get('/api/processes');
      procTable.setRows(hideK ? d.items.filter(p => !p.kernel) : d.items);
      clear(body, h('div.card', procTable.el), src); clear(src, sourceLine(d._source));
    } else {
      const d = await api.get('/api/ports');
      const note = h('div.small', { style: { margin: '8px 2px' } }, d.privileged ? h('span.badge.ok', icon('shieldcheck', 'sm'), t('proc.full')) : h('span.badge.warn', icon('alert', 'sm'), t('proc.partial')));
      if (tab === 'listening') { listenTable.setRows(d.listening.map((s, k) => ({ ...s, k }))); clear(body, note, h('div.card', listenTable.el), src); }
      else { estTable.setRows(d.established.map((s, k) => ({ ...s, k }))); clear(body, note, h('div.card', estTable.el), src); }
      clear(src, sourceLine(d._source.concat(d.privileged ? ['sudo ss -H -tulpn (helper)'] : [])));
    }
  }
  await load();
  const iv = setInterval(() => { if (auto && !document.querySelector('.overlay') && tab === 'processes') load(); }, 5000);
  return { refresh: load, destroy: () => clearInterval(iv) };
}
