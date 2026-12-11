import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, tabs, dataTable, loading, card, sourceLine, debounce } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'cron.timer_add': ['Create timer', '타이머 만들기'], 'cron.timer_name': ['Name', '이름'], 'cron.next': ['Next run', '다음 실행'], 'cron.last': ['Last run', '마지막 실행'],
  'cron.run_now': ['Run now', '지금 실행'], 'cron.calendar': ['Check a calendar expression', '달력 표현식 확인'],
  'cron.timer_cmd_help': ['Absolute program path and arguments, no shell (no |, >, &&). Use /bin/sh -c \'…\' only if you need a shell.', '절대 경로 프로그램과 인수, 셸 없음 (|, >, && 안 됨). 셸이 필요하면 /bin/sh -c \'…\' 를 쓰세요.'],
  'cron.calendar_desc': ['systemd-analyze calendar normalises an OnCalendar= expression and shows the next run times, on the selected server.', 'systemd-analyze calendar 는 OnCalendar= 표현식을 정규화하고 다음 실행 시각을 보여줍니다 (선택한 서버 기준).'],
  'cron.at': ['One-off (at)', '한 번 실행 (at)'], 'cron.at_add': ['Queue job', '작업 등록'], 'cron.at_when': ['When', '실행 시각'],
  'cron.at_none': ['No queued jobs (atq is empty).', '대기 중인 작업이 없습니다 (atq 비어 있음).'], 'cron.at_missing': ['at is not installed', 'at 이 설치되어 있지 않습니다'],
  'cron.at_desc': ['atq lists the jobs of the connected account (root would see everyone\'s); a job runs once as the user who queued it, then disappears from atq.', 'atq 는 접속한 계정의 작업을 보여줍니다 (root 는 모두). 작업은 등록한 사용자 권한으로 한 번 실행되고 atq 에서 사라집니다.'],
  'cron.desc': ['Per-user crontabs (crontab -l / crontab -), plus read-only system cron files and systemd timers. Every schedule is explained in plain language.', '사용자별 crontab(crontab -l / crontab -)과 읽기 전용 시스템 cron, systemd 타이머입니다. 모든 일정은 사람이 읽는 설명과 함께 표시됩니다.'],
  'cron.user_jobs': ['User crontab', '사용자 crontab'], 'cron.system': ['System cron', '시스템 cron'], 'cron.timers': ['systemd timers', 'systemd 타이머'],
  'cron.add': ['Add job', '작업 추가'], 'cron.edit': ['Edit job', '작업 수정'], 'cron.schedule': ['Schedule', '일정'], 'cron.next': ['Next runs', '다음 실행'],
  'cron.meaning': ['Meaning', '의미'], 'cron.of_user': ['Crontab of', 'crontab 사용자'], 'cron.toggle': ['Enable / disable', '사용 / 중지'],
  'cron.min': ['minute', '분'], 'cron.hour': ['hour', '시'], 'cron.dom': ['day', '일'], 'cron.mon': ['month', '월'], 'cron.dow': ['weekday', '요일'],
  'cron.p_min': ['Every minute', '매분'], 'cron.p_5': ['Every 5 min', '5분마다'], 'cron.p_hour': ['Hourly', '매시간'], 'cron.p_day': ['Daily 02:30', '매일 02:30'],
  'cron.p_week': ['Mondays 09:00', '월요일 09:00'], 'cron.p_month': ['Monthly 1st', '매월 1일'], 'cron.p_reboot': ['At boot', '부팅 시'], 'cron.p_wd': ['Weekdays 18:00', '평일 18:00'],
  'cron.help': ['Fields: minute hour day-of-month month day-of-week. * = any, */5 = every 5, 1-5 = range, 1,15 = list. Sunday = 0 or 7.',
    '필드: 분 시 일 월 요일. * = 모두, */5 = 5마다, 1-5 = 범위, 1,15 = 목록. 일요일 = 0 또는 7.'],
  'cron.comment': ['Comment (optional)', '설명 (선택)'], 'cron.raw': ['Raw crontab', 'crontab 원문'], 'cron.no_jobs': ['No cron jobs for this user', '이 사용자의 cron 작업이 없습니다'],
  'cron.periodic': ['run-parts folders', 'run-parts 폴더'],
});

function builder(vals, set) {
  const desc = h('div.cron-desc', '…');
  const inputs = [];
  const sync = debounce(async () => {
    const expr = vals.schedule || '';
    const r = await api.post('/api/cron/describe', { expr });
    desc.className = 'cron-desc' + (r.ok ? '' : ' bad');
    clear(desc, r.ok ? [h('div', r.description), h('div.tiny', { style: { fontWeight: 400, marginTop: '4px' } }, t('cron.next'), ': ', r.next.slice(0, 3).join(' · ') || '—')] : r.error);
  }, 250);
  const fromFields = () => { set('schedule', inputs.map(i => i.value.trim() || '*').join(' ')); sync(); };
  const toFields = expr => { const p = expr.startsWith('@') ? ['', '', '', '', ''] : expr.split(/\s+/); inputs.forEach((i, k) => { i.value = p[k] || ''; i.disabled = expr.startsWith('@'); }); };
  const labels = ['cron.min', 'cron.hour', 'cron.dom', 'cron.mon', 'cron.dow'];
  const fields = h('div.cron-fields', labels.map(l => { const i = h('input', { type: 'text', oninput: fromFields }); inputs.push(i); return h('div', i, h('label', t(l))); }));
  const presets = [['* * * * *', 'cron.p_min'], ['*/5 * * * *', 'cron.p_5'], ['0 * * * *', 'cron.p_hour'], ['30 2 * * *', 'cron.p_day'], ['0 18 * * 1-5', 'cron.p_wd'],
    ['0 9 * * 1', 'cron.p_week'], ['0 0 1 * *', 'cron.p_month'], ['@reboot', 'cron.p_reboot']];
  toFields(vals.schedule || '*/5 * * * *');
  setTimeout(sync, 0);
  return h('div.cron-builder', h('div.presets', presets.map(([e, l]) => h('button.btn.sm', { type: 'button', onclick: () => { set('schedule', e); toFields(e); sync(); } }, t(l)))),
    fields, desc, h('div.help', { style: { marginTop: '6px' } }, t('cron.help')));
}

export async function render(root, ctx) {
  const body = h('div');
  let tab = 'user', user = ctx.target ? ctx.target.user : ctx.meta.app_user;
  const tb = tabs([{ id: 'user', label: t('cron.user_jobs'), icon: 'clock' }, { id: 'system', label: t('cron.system'), icon: 'server' }, { id: 'timers', label: t('cron.timers'), icon: 'zap' }, { id: 'at', label: t('cron.at'), icon: 'clock' }], id => { tab = id; draw(); });
  root.append(pageHead('clock', t('nav.scheduler'), t('cron.desc'), [h('button.btn.primary', { onclick: () => add() }, icon('plus', 'sm'), t('cron.add'))]), tb, body);
  const jobFields = [{ name: 'schedule', label: t('cron.schedule'), type: 'custom', render: builder, full: true },
    { name: 'command', label: t('command'), required: true, full: true, placeholder: '/usr/local/bin/backup.sh >> /tmp/backup.log 2>&1' }];
  const add = () => runAction({ action: 'cron.add', title: `${t('cron.add')} (${user})`, iconName: 'clock', submitLabel: t('add'), fixed: { user }, values: { schedule: '*/5 * * * *' },
    fields: [...jobFields, { name: 'comment', label: t('cron.comment'), full: true }] });
  const loc = e => ({ user, line: e.line, line_hash: e.hash });

  async function draw() {
    clear(body, loading());
    if (tab === 'user') {
      const d = await api.get('/api/cron', { user });
      const jobs = d.entries.filter(e => e.kind === 'job');
      const userSel = h('select', { onchange: e => { user = e.target.value; draw(); } }, d.users.map(u => h('option', { value: u, selected: u === user }, u)));
      const tbl = dataTable({ key: 'line', rows: jobs, search: jobs.length > 6, columns: [
        { key: 'enabled', label: '', render: e => h('input', { type: 'checkbox', checked: e.enabled, title: t('cron.toggle'), onchange: ev => { ev.target.checked = e.enabled; runAction({ action: 'cron.toggle', title: `${t('cron.toggle')}: ${e.schedule}`, iconName: 'clock', fixed: loc(e) }); } }) },
        { key: 'schedule', label: t('cron.schedule'), render: e => h('div', h('code.mono', { style: { fontWeight: 700 } }, e.schedule), h('div.sub', e.description)) },
        { key: 'command', label: t('command'), render: e => h('span.mono.small', { style: { opacity: e.enabled ? 1 : .5 } }, e.command) },
        { key: 'next', label: t('cron.next'), render: e => h('div.tiny.muted', (e.next || []).slice(0, 2).map(x => h('div', x))) },
        { key: '', label: '', cls: 'actions', render: e => h('div.row', { style: { gap: '4px', flexWrap: 'nowrap', justifyContent: 'flex-end' } },
          h('button.btn.sm', { onclick: () => runAction({ action: 'cron.update', title: t('cron.edit'), iconName: 'edit', submitLabel: t('save'), fixed: loc(e), values: { schedule: e.schedule, command: e.command }, fields: jobFields }) }, icon('edit', 'sm')),
          h('button.btn.sm.danger', { onclick: () => runAction({ action: 'cron.delete', title: `${t('delete')}: ${e.schedule} ${e.command}`, iconName: 'trash', fixed: loc(e), submitLabel: t('delete') }) }, icon('trash', 'sm'))) }],
        empty: t('cron.no_jobs'), toolbar: [h('span.small', t('cron.of_user')), userSel] });
      clear(body, h('div.card', tbl.el), d.status !== 'success' ? h('div.guard.confirm', { style: { marginTop: '10px' } }, icon('lock'), h('div', d.message)) : null,
        d.raw ? h('details', { style: { marginTop: '12px' } }, h('summary.small', t('cron.raw')), h('pre.code.plain', d.raw)) : null, sourceLine(d._source));
    } else if (tab === 'at') {
      const d = await api.get('/api/cron/at');
      const add = () => runAction({ action: 'at.add', title: t('cron.at_add'), iconName: 'clock', values: { when: 'now + 5 minutes', command: '' },
        fields: [{ name: 'when', label: t('cron.at_when'), full: true, help: 'now + 5 minutes · 14:30 · 14:30 2027-01-31 · noon · midnight · teatime · tomorrow' },
          { name: 'command', label: t('command'), full: true, required: true }] }).then(draw);
      clear(body, !d.installed ? h('div.card', h('div.row', { style: { gap: '8px' } }, h('span.badge.warn', t('cron.at_missing')),
          h('button.btn.sm', { onclick: () => runAction({ action: 'package.install', title: 'apt install at', iconName: 'package', fixed: { packages: ['at'] } }).then(draw) }, 'apt install at')))
        : h('div.card', dataTable({ key: 'id', rows: d.jobs, empty: t('cron.at_none'), toolbar: [h('span.badge', { class: d.active === 'active' ? 'ok' : 'warn' }, `atd: ${d.active}`),
            h('div', { style: { flex: 1 } }), h('button.btn.sm.primary', { onclick: add }, icon('plus', 'sm'), t('cron.at_add'))], columns: [
            { key: 'id', label: 'Job', num: true }, { key: 'when', label: t('cron.at_when'), render: j => h('span.mono.small', j.when) }, { key: 'user', label: t('user') },
            { key: 'command', label: t('command'), render: j => h('span.mono.small', j.command) },
            { key: '', label: '', cls: 'actions', render: j => h('button.btn.sm.danger', { onclick: () => runAction({ action: 'at.remove', title: `atrm ${j.id}`, iconName: 'trash', fixed: { job: j.id } }).then(draw) }, icon('trash', 'sm')) }] }).el),
        h('div.small.muted', { style: { marginTop: '8px' } }, t('cron.at_desc')), sourceLine(d._source));
    } else {
      const d = await api.get('/api/cron/system');
      if (tab === 'system') {
        clear(body, h('div.stack', d.files.map(f => card(f.path, f.jobs.length ? h('table.t', h('tbody', f.jobs.map(j => h('tr', h('td', h('code', j.schedule), h('div.sub', j.description)), h('td', h('span.badge', j.user)), h('td.mono.small', j.command))))) : h('div.muted.small', '—'), { iconName: 'file', flush: !!f.jobs.length })),
          card(t('cron.periodic'), h('div.grid.c4', Object.entries(d.periodic).map(([k, v]) => h('div', h('b', `/etc/cron.${k}`), h('div.small.mono.muted', v.join('\n') || '—', { style: { whiteSpace: 'pre' } })))), { iconName: 'folder' })), sourceLine(d._source));
      } else {
        const tm = await api.get('/api/cron/timers');
        const calOut = h('pre.code.plain', { style: { minHeight: '40px' } }, '—');
        const calIn = h('input', { type: 'text', value: 'Mon..Fri 09:00', style: { width: '260px' }, onkeydown: e => e.key === 'Enter' && cal() });
        const cal = async () => { try { const r = await api.get('/api/cron/calendar', { expr: calIn.value.trim() }); calOut.textContent = r.output; calOut.style.color = r.ok ? '' : 'var(--err)'; } catch (e) { calOut.textContent = e.detail; } };
        const add = () => runAction({ action: 'timer.add', title: t('cron.timer_add'), iconName: 'zap', values: { name: 'test', on_calendar: calIn.value.trim() || 'daily', command: '/usr/bin/touch /tmp/lac-timer-ran', user: 'root' },
          fields: [{ name: 'name', label: t('cron.timer_name'), help: 'lac-NAME.timer / lac-NAME.service' }, { name: 'user', label: 'User=' },
            { name: 'on_calendar', label: 'OnCalendar=', full: true, help: 'daily · Mon..Fri 09:00 · *-*-* 02:30:00 · *:0/15 (systemd.time(7))' },
            { name: 'command', label: 'ExecStart=', full: true, help: t('cron.timer_cmd_help') }] }).then(draw);
        const when = s => s ? h('span.small', s) : h('span.muted', '—');
        const tbl = dataTable({ key: 'Id', rows: tm.items, initialSort: 'Id', toolbar: [h('div', { style: { flex: 1 } }), h('button.btn.sm.primary', { onclick: add }, icon('plus', 'sm'), t('cron.timer_add'))], columns: [
          { key: 'Id', label: 'Timer', sort: true, render: r => h('div', h('div.name.small.mono', r.Id, r.lac ? h('span.badge.info', { style: { marginLeft: '6px' } }, 'LAC') : null), h('div.sub', '→ ', h('span.mono', r.Triggers || '—'))) },
          { key: 'calendar', label: t('cron.schedule'), render: r => h('div.mono.small', [...r.calendar.map(c => h('div', `OnCalendar=${c}`)), ...r.monotonic.map(([k, v]) => h('div', `${k}=${v}`))]) },
          { key: 'NextElapseUSecRealtime', label: t('cron.next'), sort: true, render: r => when(r.NextElapseUSecRealtime) },
          { key: 'LastTriggerUSec', label: t('cron.last'), sort: true, render: r => h('div', when(r.LastTriggerUSec), r.LastTriggerUSec && r.service.Result ? h('span.badge', { class: r.service.Result === 'success' ? 'ok' : 'err', style: { marginLeft: '6px' } }, r.service.Result) : null) },
          { key: 'ActiveState', label: t('status'), sort: true, render: r => h('div.row', { style: { gap: '4px' } }, h('span.badge', { class: r.ActiveState === 'active' ? 'ok' : '' }, r.ActiveState), h('span.badge', r.UnitFileState)) },
          { key: '', label: '', cls: 'actions', render: r => h('div.row', { style: { gap: '6px', justifyContent: 'flex-end', flexWrap: 'nowrap' } },
            h('button.btn.sm', { onclick: () => runAction({ action: 'timer.run', title: `systemctl start ${r.Triggers}`, iconName: 'play', fixed: { timer: r.Id } }).then(draw) }, icon('play', 'sm'), t('cron.run_now')),
            r.lac ? h('button.btn.sm.danger', { onclick: () => runAction({ action: 'timer.remove', title: `${t('delete')}: ${r.Id}`, iconName: 'trash', fixed: { name: r.Id.slice(4, -6) } }).then(draw) }, icon('trash', 'sm')) : null) }] });
        clear(body, h('div.card', tbl.el),
          card(t('cron.calendar'), h('div.stack', { style: { gap: '8px' } }, h('div.small.muted', t('cron.calendar_desc')),
            h('div.row', { style: { gap: '8px', flexWrap: 'wrap' } }, calIn, h('button.btn.sm', { onclick: cal }, 'systemd-analyze calendar')), calOut), { iconName: 'clock' }),
          sourceLine(tm._source));
        cal();
      }
    }
  }
  draw();
  return { refresh: draw };
}
