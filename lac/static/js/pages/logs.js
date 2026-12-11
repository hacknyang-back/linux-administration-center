import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, tabs, dataTable, card, loading, cmdLine, toast, fmt, kv, sourceLine } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'logs.logins': ['Logins', '로그인 기록'], 'logs.local': ['local', '로컬'], 'logs.active': ['logged in', '접속 중'], 'logs.when': ['When', '시각'], 'logs.from': ['From', '접속 주소'],
  'logs.until': ['Until (duration)', '종료 (시간)'], 'logs.history': ['Login history', '로그인 기록'], 'logs.failed': ['Failed logins', '로그인 실패'], 'logs.since': ['since', '시작'],
  'logs.no_failed': ['No failed logins recorded.', '기록된 로그인 실패가 없습니다.'], 'logs.failed_by_host': ['Failed logins by address', '주소별 로그인 실패'], 'logs.failed_by_user': ['Failed logins by user name', '사용자 이름별 로그인 실패'],
  'logs.logins_help': ['last reads /var/log/wtmp (logins, reboots; "crash"/"down" = the system went away while logged in), lastb reads /var/log/btmp (failed logins, root only). Many failures from one address usually mean password guessing over SSH.',
    'last 는 /var/log/wtmp (로그인, 재부팅. "crash"/"down" = 로그인 중 시스템이 꺼짐), lastb 는 /var/log/btmp (로그인 실패, root 만) 를 읽습니다. 한 주소에서 실패가 많으면 보통 SSH 비밀번호 대입 공격입니다.'],
  'logs.desc': ['The systemd journal (journalctl) and classic text logs under /var/log. Filters map 1:1 to journalctl options shown below.', 'systemd 저널(journalctl)과 /var/log 의 텍스트 로그입니다. 필터는 아래 표시된 journalctl 옵션과 1:1 로 대응합니다.'],
  'logs.journal': ['Journal', '저널'], 'logs.files': ['Log files', '로그 파일'], 'logs.unit': ['Service (unit)', '서비스 (유닛)'], 'logs.priority': ['Severity (and worse)', '심각도 (이상)'],
  'logs.since': ['Since', '시작'], 'logs.until': ['Until', '종료'], 'logs.text': ['Text (regex)', '텍스트 (정규식)'], 'logs.lines': ['Lines', '줄 수'], 'logs.kernel': ['Kernel only (-k)', '커널만 (-k)'],
  'logs.boot': ['This boot (-b)', '현재 부팅 (-b)'], 'logs.follow': ['Follow (5s)', '실시간 (5초)'], 'logs.apply': ['Apply', '적용'], 'logs.any': ['any', '전체'],
  'logs.15m': ['Last 15 min', '최근 15분'], 'logs.1h': ['Last hour', '최근 1시간'], 'logs.today': ['Today', '오늘'], 'logs.yesterday': ['Since yesterday', '어제부터'],
  'logs.custom': ['Custom… (YYYY-MM-DD HH:MM)', '직접 입력… (YYYY-MM-DD HH:MM)'], 'logs.source': ['Source', '출처'], 'logs.message': ['Message', '메시지'], 'logs.pick': ['Click the eye icon on a log file to show its last lines (tail -n).', '로그 파일의 눈 아이콘을 누르면 마지막 줄을 보여줍니다 (tail -n).'], 'logs.tail': ['Show last lines', '마지막 줄 보기'],
  'logs.unreadable': ['Not readable by the LAC account', 'LAC 계정이 읽을 수 없음'],
  'logs.maint': ['Journal & rotation', '저널 · 로그 순환'], 'logs.message': ['Message', '메시지'], 'logs.vacuum': ['Clean up (vacuum)', '정리 (vacuum)'],
  'logs.storage': ['Change storage mode', '저장 방식 변경'], 'logs.storage_default': ['default (remove LAC setting → auto)', '기본값 (LAC 설정 삭제 → auto)'],
  'logs.journal_store': ['Journal storage', '저널 저장'], 'logs.writes_to': ['Writing to', '기록 위치'], 'logs.boots': ['Boots kept', '보관된 부팅 수'],
  'logs.usage': ['Disk usage', '디스크 사용량'], 'logs.logger': ['Test message (logger)', '테스트 메시지 (logger)'], 'logs.lr_paths': ['Log files', '로그 파일'],
  'logs.storage_desc': ['persistent keeps logs across reboots (journalctl -b -1 shows the previous boot); volatile keeps them in RAM only. auto = persistent if /var/log/journal exists.', 'persistent 는 재부팅 후에도 로그를 유지합니다 (journalctl -b -1 로 이전 부팅). volatile 은 메모리에만 둡니다. auto 는 /var/log/journal 이 있으면 persistent.'],
  'logs.lr_desc': ['cron.daily runs logrotate /etc/logrotate.conf, which includes these files. -d only shows what would happen; -f rotates now. A single file is read without the defaults of logrotate.conf (e.g. su root adm): if it relies on them, logrotate refuses ("insecure permissions").', 'cron.daily 가 logrotate /etc/logrotate.conf 를 실행하고 이 파일들을 포함합니다. -d 는 무엇을 할지 보여주기만 하고, -f 는 지금 순환합니다. 파일 하나만 실행하면 logrotate.conf 의 기본값 (예: su root adm) 없이 읽으므로, 그 기본값에 기대는 파일은 거부됩니다 ("insecure permissions").'],
});
const PRIO = ['emerg', 'alert', 'crit', 'err', 'warning', 'notice', 'info', 'debug'];
const prioBadge = p => h('span.badge', { class: p <= 3 ? 'err' : p === 4 ? 'warn' : p === 5 ? 'info' : '' }, PRIO[p] || p);

export async function render(root, ctx) {
  const body = h('div');
  let tab = 'journal';
  const tb = tabs([{ id: 'journal', label: t('logs.journal'), icon: 'list' }, { id: 'files', label: t('logs.files'), icon: 'file' }, { id: 'logins', label: t('logs.logins'), icon: 'user' }, { id: 'maint', label: t('logs.maint'), icon: 'settings' }], id => { tab = id; draw(); });
  root.append(pageHead('logs', t('nav.logs'), t('logs.desc')), tb, body);
  const f = { unit: ctx.params.unit || '', priority: '', since: '-1h', until: '', q: '', lines: 300, kernel: false, boot: false };
  let follow = false, iv = null;
  const units = [];
  api.get('/api/services').then(d => { units.push(...d.items.map(u => u.unit)); });

  function draw() { clearInterval(iv); tab === 'journal' ? journal() : tab === 'files' ? files() : tab === 'logins' ? logins() : maint(); }

  async function logins() {
    clear(body, loading());
    const d = await api.get('/api/logs/logins');
    const time = s => s ? s.replace('T', ' ').replace(/:\d\d([+-]\d\d:\d\d)$/, '') : '—';
    const host = x => x === '0.0.0.0' ? h('span.muted', t('logs.local')) : h('span.mono', x);
    const st = r => r.state === 'active' ? h('span.badge.ok', t('logs.active')) : r.state ? h('span.badge', { class: /crash|down/.test(r.state) ? 'warn' : '' }, r.state)
      : h('span.mono.small', `${time(r.end)}${r.duration ? `  (${r.duration})` : ''}`);
    const counts = (title, rows) => card(title, rows.length ? h('div.stack', { style: { gap: '4px' } }, rows.map(([k, n]) => h('div.row', { style: { justifyContent: 'space-between' } }, h('span.mono.small', k), h('b', n)))) : h('div.muted.small', '—'), { iconName: 'alert' });
    const failed = d.failed_status.status !== 'success' ? h('div.muted.small', d.failed_status.message || d.failed_status.status)
      : dataTable({ key: 'start', rows: d.failed.rows, empty: t('logs.no_failed'), search: true, columns: [
        { key: 'start', label: t('logs.when'), render: r => h('span.mono.small', time(r.start)) }, { key: 'user', label: t('user'), render: r => h('b.mono', r.user) },
        { key: 'tty', label: 'TTY', render: r => h('span.small', r.tty || '—') }, { key: 'host', label: t('logs.from'), render: r => host(r.host) }] }).el;
    clear(body, h('div.stack', { style: { gap: '14px' } },
      h('div.grid.c2', counts(t('logs.failed_by_host'), d.by_host), counts(t('logs.failed_by_user'), d.by_user)),
      card(`${t('logs.history')} (last)`, dataTable({ key: 'start', rows: d.last.rows, search: true, columns: [
        { key: 'start', label: t('logs.when'), render: r => h('span.mono.small', time(r.start)) },
        { key: 'user', label: t('user'), render: r => r.kind === 'boot' ? h('span.badge.info', r.user) : h('b.mono', r.user) },
        { key: 'tty', label: 'TTY', render: r => h('span.small', r.tty || '—') }, { key: 'host', label: t('logs.from'), render: r => host(r.host) },
        { key: 'state', label: t('logs.until'), render: st }] }).el, { iconName: 'history', actions: d.last.since ? [h('span.muted.small', `wtmp ${t('logs.since')} ${time(d.last.since)}`)] : [] }),
      card(`${t('logs.failed')} (lastb, /var/log/btmp)`, failed, { iconName: 'shield', actions: d.failed.since ? [h('span.muted.small', `btmp ${t('logs.since')} ${time(d.failed.since)}`)] : [] }),
      h('div.muted.small', t('logs.logins_help')), sourceLine(d._source)));
  }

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
    const view = h('div.card', h('div.card-body', h('div.empty', icon('file'), t('logs.pick'))));
    const table = dataTable({ key: 'path', rows: d.items, initialSort: 'name', columns: [
      { key: 'name', label: t('name'), sort: true, render: f => h('span.mono', f.name) }, { key: 'size', label: t('size'), num: true, sort: true, render: f => fmt.bytes(f.size) },
      { key: 'mtime', label: t('modified'), sort: true, render: f => h('span.small.mono.nowrap', fmt.time(f.mtime)) }, { key: 'owner', label: t('owner'), render: f => `${f.owner}:${f.group}` },
      { key: 'readable', label: '', render: f => f.readable ? h('button.btn.sm.icon', { title: t('logs.tail'), 'aria-label': t('logs.tail'), onclick: () => show(f) }, icon('eye', 'sm')) : h('span.badge', { title: t('logs.unreadable') }, icon('lock', 'sm')) }] });
    clear(body, h('div.grid.side-wide', h('div.card', table.el), view));
    async function show(f) {
      clear(view, loading());
      const r = await api.get('/api/logs/file', { path: f.path, lines: 400 });
      clear(view, card(f.path, h('div', cmdLine(`tail -n 400 ${f.path}`), h('pre.code', { style: { maxHeight: '620px' } }, r.content || r.error)), { iconName: 'file' }));
    }
  }
  async function maint() {
    clear(body, loading());
    const d = await api.get('/api/logs/maint');
    const logger = () => runAction({ action: 'log.logger', title: 'logger', iconName: 'edit', values: { tag: 'lac-test', priority: 'notice', message: '' },
      fields: [{ name: 'tag', label: '-t' }, { name: 'priority', label: '-p user.', type: 'select', options: ['err', 'warning', 'notice', 'info', 'debug'].map(v => ({ value: v, label: v })) },
        { name: 'message', label: t('logs.message'), full: true, required: true }] }).then(maint);
    const vacuum = () => runAction({ action: 'log.vacuum', title: t('logs.vacuum'), iconName: 'trash', values: { size_mb: '', days: '' },
      fields: [{ name: 'size_mb', label: '--vacuum-size (MB)', type: 'number' }, { name: 'days', label: '--vacuum-time (days)', type: 'number' }] }).then(maint);
    const storage = () => runAction({ action: 'log.storage', title: t('logs.storage'), iconName: 'database', values: { storage: d.storage === 'volatile' ? 'persistent' : 'volatile' },
      fields: [{ name: 'storage', label: 'Storage=', type: 'select', options: [['persistent', 'persistent (/var/log/journal)'], ['volatile', 'volatile (/run/log/journal, RAM)'], ['default', t('logs.storage_default')]].map(([value, label]) => ({ value, label })) }] }).then(maint);
    const where = d.persistent_file ? '/var/log/journal' : d.volatile_file ? '/run/log/journal' : '—';
    const lr = dataTable({ key: 'name', rows: d.logrotate, empty: '—', columns: [
      { key: 'name', label: '/etc/logrotate.d', render: c => h('span.mono', c.name) },
      { key: 'paths', label: t('logs.lr_paths'), render: c => h('span.mono.small', c.paths.join(' ') || '—') },
      { key: '', label: '', cls: 'actions', render: c => h('div.row', { style: { gap: '6px', justifyContent: 'flex-end', flexWrap: 'nowrap' } },
        h('button.btn.sm', { onclick: () => runAction({ action: 'log.rotate_check', title: `logrotate -d ${c.name}`, iconName: 'check', fixed: { config: c.name }, submitLabel: 'logrotate -d' }) }, 'logrotate -d'),
        h('button.btn.sm', { onclick: () => runAction({ action: 'log.rotate_force', title: `logrotate -f ${c.name}`, iconName: 'refresh', fixed: { config: c.name } }).then(maint) }, 'logrotate -f')) }] });
    clear(body, h('div.stack', { style: { gap: '14px' } },   // stacked: the logrotate table needs the full width
      card(t('logs.journal_store'), h('div.stack', { style: { gap: '10px' } },
        kv([['Storage=', h('span.mono', d.storage + (d.lac_storage ? ' (LAC drop-in)' : ''))], [t('logs.writes_to'), h('span.mono', where)],
          [t('logs.boots'), String(d.boots)], [t('logs.usage'), h('span.small', d.disk_usage)]]),
        h('div.small.muted', t('logs.storage_desc')),
        h('div.row', { style: { gap: '8px', flexWrap: 'wrap' } }, h('button.btn.sm', { onclick: storage }, t('logs.storage')),
          h('button.btn.sm', { onclick: vacuum }, icon('trash', 'sm'), t('logs.vacuum')),
          h('button.btn.sm', { onclick: logger }, icon('edit', 'sm'), t('logs.logger')))), { iconName: 'database' }),
      card('logrotate', h('div.stack', { style: { gap: '8px' } }, h('div.small.muted', t('logs.lr_desc')),
        h('div', h('button.btn.sm', { onclick: () => runAction({ action: 'log.rotate_check', title: 'logrotate -d /etc/logrotate.conf', iconName: 'check', fixed: { config: 'logrotate.conf' }, submitLabel: 'logrotate -d' }) }, 'logrotate -d /etc/logrotate.conf')), lr.el), { iconName: 'refresh' })),
      sourceLine(d._source));
  }
  draw();
  return { destroy: () => clearInterval(iv) };
}
