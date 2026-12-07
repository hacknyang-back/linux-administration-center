import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, tabs, dataTable, loading, card, sourceLine, debounce } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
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
  let tab = 'user', user = ctx.meta.app_user;
  const tb = tabs([{ id: 'user', label: t('cron.user_jobs'), icon: 'clock' }, { id: 'system', label: t('cron.system'), icon: 'server' }, { id: 'timers', label: t('cron.timers'), icon: 'zap' }], id => { tab = id; draw(); });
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
    } else {
      const d = await api.get('/api/cron/system');
      if (tab === 'system') {
        clear(body, h('div.stack', d.files.map(f => card(f.path, f.jobs.length ? h('table.t', h('tbody', f.jobs.map(j => h('tr', h('td', h('code', j.schedule), h('div.sub', j.description)), h('td', h('span.badge', j.user)), h('td.mono.small', j.command))))) : h('div.muted.small', '—'), { iconName: 'file', flush: !!f.jobs.length })),
          card(t('cron.periodic'), h('div.grid.c4', Object.entries(d.periodic).map(([k, v]) => h('div', h('b', `/etc/cron.${k}`), h('div.small.mono.muted', v.join('\n') || '—', { style: { whiteSpace: 'pre' } })))), { iconName: 'folder' })), sourceLine(d._source));
      } else {
        clear(body, card('systemctl list-timers --all', h('pre.code', d.timers), { iconName: 'zap' }));
      }
    }
  }
  draw();
  return { refresh: draw };
}
