import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, sourceLine, dataTable, tabs, fmt } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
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

  const procTable = dataTable({ key: 'pid', initialSort: 'cpu', pageSize: 200, columns: [
    { key: 'pid', label: 'PID', num: true, sort: true }, { key: 'user', label: t('user'), sort: true },
    { key: 'cpu', label: t('proc.cpu'), num: true, sort: true, render: p => h('span', { style: p.cpu > 50 ? { color: 'var(--err)', fontWeight: 700 } : null }, p.cpu.toFixed(1)) },
    { key: 'mem', label: t('proc.mem'), num: true, sort: true, render: p => p.mem.toFixed(1) },
    { key: 'rss', label: t('proc.rss'), num: true, sort: true, render: p => fmt.bytes(p.rss) },
    { key: 'elapsed', label: t('proc.elapsed'), num: true, sort: true, render: p => fmt.dur(p.elapsed) },
    { key: 'comm', label: t('command'), sort: true, render: p => h('div', h('div.name.small', p.comm), h('div.sub.mono', { style: { maxWidth: 'min(560px, 36vw)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }, title: p.args }, p.args)) },
    { key: '', label: '', cls: 'actions', render: p => p.kernel ? '' : h('button.btn.sm.danger', { onclick: () => kill(p) }, icon('x', 'sm'), t('proc.end')) }],
    searchKeys: ['pid', 'user', 'comm', 'args'],
    toolbar: [h('label.row.small', { style: { gap: '6px' } }, h('input', { type: 'checkbox', checked: hideK, onchange: e => { hideK = e.target.checked; load(); } }), t('proc.hide_kernel'))] });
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
