import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, tabs, dataTable, card, loading, cmdLine, toast, fmt } from '../ui.js';

addStrings({
  'logs.desc': ['The systemd journal (journalctl) and classic text logs under /var/log. Filters map 1:1 to journalctl options shown below.', 'systemd 저널(journalctl)과 /var/log 의 텍스트 로그입니다. 필터는 아래 표시된 journalctl 옵션과 1:1 로 대응합니다.'],
  'logs.journal': ['Journal', '저널'], 'logs.files': ['Log files', '로그 파일'], 'logs.unit': ['Service (unit)', '서비스 (유닛)'], 'logs.priority': ['Severity (and worse)', '심각도 (이상)'],
  'logs.since': ['Since', '시작'], 'logs.until': ['Until', '종료'], 'logs.text': ['Text (regex)', '텍스트 (정규식)'], 'logs.lines': ['Lines', '줄 수'], 'logs.kernel': ['Kernel only (-k)', '커널만 (-k)'],
  'logs.boot': ['This boot (-b)', '현재 부팅 (-b)'], 'logs.follow': ['Follow (5s)', '실시간 (5초)'], 'logs.apply': ['Apply', '적용'], 'logs.any': ['any', '전체'],
  'logs.15m': ['Last 15 min', '최근 15분'], 'logs.1h': ['Last hour', '최근 1시간'], 'logs.today': ['Today', '오늘'], 'logs.yesterday': ['Since yesterday', '어제부터'],
  'logs.custom': ['Custom… (YYYY-MM-DD HH:MM)', '직접 입력… (YYYY-MM-DD HH:MM)'], 'logs.source': ['Source', '출처'], 'logs.message': ['Message', '메시지'], 'logs.tail': ['Show last lines', '마지막 줄 보기'],
  'logs.unreadable': ['Not readable by the LAC account', 'LAC 계정이 읽을 수 없음'],
});
const PRIO = ['emerg', 'alert', 'crit', 'err', 'warning', 'notice', 'info', 'debug'];
const prioBadge = p => h('span.badge', { class: p <= 3 ? 'err' : p === 4 ? 'warn' : p === 5 ? 'info' : '' }, PRIO[p] || p);

export async function render(root, ctx) {
  const body = h('div');
  let tab = 'journal';
  const tb = tabs([{ id: 'journal', label: t('logs.journal'), icon: 'list' }, { id: 'files', label: t('logs.files'), icon: 'file' }], id => { tab = id; draw(); });
  root.append(pageHead('logs', t('nav.logs'), t('logs.desc')), tb, body);
  const f = { unit: ctx.params.unit || '', priority: '', since: '-1h', until: '', q: '', lines: 300, kernel: false, boot: false };
  let follow = false, iv = null;
  const units = [];
  api.get('/api/services').then(d => { units.push(...d.items.map(u => u.unit)); });

  function draw() { clearInterval(iv); tab === 'journal' ? journal() : files(); }

  function journal() {
    const out = h('div');
    const cmd = h('div');
    const dl = h('datalist#unitlist', units.map(u => h('option', { value: u })));
    const sinceSel = h('select', { onchange: e => { if (e.target.value === 'custom') { customSince.classList.remove('hidden'); customSince.focus(); } else { customSince.classList.add('hidden'); f.since = e.target.value; load(); } } },
      [['-15min', t('logs.15m')], ['-1h', t('logs.1h')], ['today', t('logs.today')], ['yesterday', t('logs.yesterday')], ['', t('logs.any')], ['custom', t('logs.custom')]]
        .map(([v, l]) => h('option', { value: v, selected: f.since === v }, l)));
    const customSince = h('input.hidden', { type: 'text', placeholder: '2026-12-04 09:00', style: { width: '150px' }, onchange: e => { f.since = e.target.value.trim(); load(); } });
    const bar = h('div.toolbar',
      h('div.field', { style: { margin: 0 } }, h('label', t('logs.unit')), h('input', { type: 'text', list: 'unitlist', value: f.unit, placeholder: 'ssh.service', style: { width: '200px' }, onchange: e => { f.unit = e.target.value.trim(); load(); } }), dl),
      h('div.field', { style: { margin: 0 } }, h('label', t('logs.priority')), h('select', { onchange: e => { f.priority = e.target.value; load(); } }, h('option', { value: '' }, t('logs.any')), PRIO.map(p => h('option', { value: p }, p)))),
      h('div.field', { style: { margin: 0 } }, h('label', t('logs.since')), h('div.row', { style: { gap: '4px' } }, sinceSel, customSince)),
      h('div.field', { style: { margin: 0 } }, h('label', t('logs.text')), h('input', { type: 'search', placeholder: 'error|fail', style: { width: '160px' }, onchange: e => { f.q = e.target.value; load(); } })),
      h('div.field', { style: { margin: 0 } }, h('label', t('logs.lines')), h('select', { onchange: e => { f.lines = Number(e.target.value); load(); } }, [100, 300, 1000, 3000].map(n => h('option', { value: n, selected: n === f.lines }, n)))),
      h('div.stack', { style: { gap: '4px' } },
        h('label.row.small', { style: { gap: '5px' } }, h('input', { type: 'checkbox', checked: f.kernel, onchange: e => { f.kernel = e.target.checked; load(); } }), t('logs.kernel')),
        h('label.row.small', { style: { gap: '5px' } }, h('input', { type: 'checkbox', checked: f.boot, onchange: e => { f.boot = e.target.checked; load(); } }), t('logs.boot'))),
      h('div.spacer'),
      h('label.row.small', { style: { gap: '5px' } }, h('input', { type: 'checkbox', checked: follow, onchange: e => { follow = e.target.checked; } }), t('logs.follow')),
      h('button.btn', { onclick: load }, icon('refresh', 'sm'), t('refresh')));
    const table = dataTable({ key: 'k', search: true, pageSize: 500, columns: [
      { key: 'ts', label: t('time'), sort: true, render: e => h('span.mono.small', { style: { whiteSpace: 'nowrap' } }, new Date(e.ts * 1000).toLocaleString()) },
      { key: 'priority', label: t('logs.priority'), sort: true, render: e => prioBadge(e.priority) },
      { key: 'ident', label: t('logs.source'), sort: true, render: e => h('div', h('div.small.name', e.ident), e.unit ? h('div.sub', e.unit) : null) },
      { key: 'message', label: t('logs.message'), render: e => h('span.mono.small', { style: { whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: e.priority <= 3 ? 'var(--err)' : e.priority === 4 ? 'var(--warn)' : null } }, e.message) }],
      searchKeys: ['message', 'ident', 'unit'] });
    clear(body, h('div.card', bar, cmd, table.el), out);
    async function load() {
      try {
        const d = await api.get('/api/logs', f);
        table.setRows(d.entries.map((e, k) => ({ ...e, k })));
        clear(cmd, h('div', { style: { padding: '8px 12px 0' } }, cmdLine(d.command.map(a => /\s|\|/.test(a) ? `'${a}'` : a).join(' '))));
        if (d.stderr && !d.entries.length) toast('journalctl', d.stderr, 'warn');
      } catch (e) { toast(t('status.failed'), e.detail, 'error'); }
    }
    load();
    iv = setInterval(() => follow && load(), 5000);
  }

  async function files() {
    clear(body, loading());
    const d = await api.get('/api/logs/files');
    const view = h('div');
    const table = dataTable({ key: 'path', rows: d.items, initialSort: 'name', columns: [
      { key: 'name', label: t('name'), sort: true, render: f => h('span.mono', f.name) }, { key: 'size', label: t('size'), num: true, sort: true, render: f => fmt.bytes(f.size) },
      { key: 'mtime', label: t('modified'), sort: true, render: f => h('span.small', fmt.time(f.mtime)) }, { key: 'owner', label: t('owner'), render: f => `${f.owner}:${f.group}` },
      { key: 'readable', label: '', render: f => f.readable ? h('button.btn.sm', { onclick: () => show(f) }, icon('eye', 'sm'), t('logs.tail')) : h('span.badge', { title: t('logs.unreadable') }, icon('lock', 'sm')) }] });
    clear(body, h('div.grid.c2', h('div.card', table.el), view));
    async function show(f) {
      clear(view, loading());
      const r = await api.get('/api/logs/file', { path: f.path, lines: 400 });
      clear(view, card(f.path, h('div', cmdLine(`tail -n 400 ${f.path}`), h('pre.code', { style: { maxHeight: '620px' } }, r.content || r.error)), { iconName: 'file' }));
    }
  }
  draw();
  return { destroy: () => clearInterval(iv) };
}
