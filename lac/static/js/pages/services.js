import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, sourceLine, dataTable, drawer, kv, loading, fmt } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'svc.desc': ['systemd services (systemctl list-units + list-unit-files). Start/stop changes the running state; enable/disable changes boot behaviour.', 'systemd 서비스 (systemctl list-units + list-unit-files). 시작/중지는 현재 상태를, 활성화/비활성화는 부팅 동작을 바꿉니다.'],
  'svc.unit': ['Unit', '유닛'], 'svc.active': ['Active', '활성 상태'], 'svc.sub': ['Sub', '세부'], 'svc.boot': ['At boot', '부팅 시'],
  'svc.start': ['Start', '시작'], 'svc.stop': ['Stop', '중지'], 'svc.restart': ['Restart', '재시작'], 'svc.reload': ['Reload', '설정 다시 읽기'],
  'svc.enable': ['Enable', '자동 시작'], 'svc.disable': ['Disable', '자동 시작 해제'], 'svc.running': ['Running', '실행 중'], 'svc.failed': ['Failed', '실패'],
  'svc.stopped': ['Stopped', '중지됨'], 'svc.unit_file': ['Unit file', '유닛 파일'], 'svc.status': ['systemctl status', 'systemctl status'], 'svc.logs': ['Recent logs', '최근 로그'],
  'svc.main_pid': ['Main PID', '주 PID'], 'svc.memory': ['Memory', '메모리'], 'svc.since': ['Active since', '활성 시작'], 'svc.all_logs': ['Open in Logs', '로그 화면에서 보기'],
});
const badgeFor = a => h('span.badge', { class: a === 'active' ? 'ok' : a === 'failed' ? 'err' : a === 'activating' ? 'warn' : '' }, a);

export async function render(root, ctx) {
  const src = h('div');
  const svcAction = (verb, u) => runAction({ action: `service.${verb}`, title: `${t('svc.' + verb)}: ${u.unit}`, iconName: { start: 'play', stop: 'stop', restart: 'restart', reload: 'refresh', enable: 'power', disable: 'power' }[verb],
    fixed: { unit: u.unit }, submitLabel: t('svc.' + verb) });
  const table = dataTable({ key: 'unit', initialSort: 'unit', pageSize: 400, columns: [
    { key: 'unit', label: t('svc.unit'), sort: true, render: u => h('div', h('div.name.small', u.unit.replace(/\.service$/, '')), h('div.sub', u.description)) },
    { key: 'active', label: t('svc.active'), sort: true, render: u => h('div.row', { style: { gap: '6px', flexWrap: 'nowrap' } }, badgeFor(u.active), h('span.muted.small', u.sub)) },
    { key: 'enabled', label: t('svc.boot'), sort: true, render: u => h('span.badge', { class: u.enabled === 'enabled' ? 'accent' : '' }, u.enabled || '—') },
    { key: '', label: '', cls: 'actions', render: u => h('div.row', { style: { gap: '4px', justifyContent: 'flex-end', flexWrap: 'nowrap' } },
      u.active === 'active' ? h('button.btn.sm', { title: t('svc.stop'), onclick: () => svcAction('stop', u) }, icon('stop', 'sm'), h('span.hide-sm', t('svc.stop')))
        : h('button.btn.sm.ok', { title: t('svc.start'), onclick: () => svcAction('start', u) }, icon('play', 'sm'), h('span.hide-sm', t('svc.start'))),
      h('button.btn.sm.icon', { title: t('svc.restart'), onclick: () => svcAction('restart', u) }, icon('restart', 'sm')),
      ['enabled', 'disabled'].includes(u.enabled) ? h('button.btn.sm', { onclick: () => svcAction(u.enabled === 'enabled' ? 'disable' : 'enable', u) }, t(u.enabled === 'enabled' ? 'svc.disable' : 'svc.enable')) : null) }],
    searchKeys: ['unit', 'description'],
    filters: [{ key: 'st', options: [{ value: 'all', label: t('all') }, { value: 'active', label: t('svc.running') }, { value: 'failed', label: t('svc.failed') }, { value: 'inactive', label: t('svc.stopped') }],
      test: (u, v) => u.active === v }, { key: 'en', options: [{ value: 'all', label: t('svc.boot') + ': ' + t('all') }, { value: 'enabled', label: 'enabled' }, { value: 'disabled', label: 'disabled' }, { value: 'static', label: 'static' }],
      test: (u, v) => u.enabled === v }],
    onRow: u => details(u) });
  root.append(pageHead('server', t('nav.services'), t('svc.desc'), [h('button.btn', { onclick: load }, icon('refresh', 'sm'), t('refresh'))]), h('div.card', table.el), src);

  async function load() { const d = await api.get('/api/services'); table.setRows(d.items); clear(src, sourceLine(d._source)); if (ctx.params.q) { table.setQuery(ctx.params.q); ctx.params.q = null; } }
  async function details(u) {
    const body = h('div', loading());
    const dr = drawer({ title: u.unit, iconName: 'server', body, foot: ['start', 'stop', 'restart', 'enable', 'disable'].map(v => h('button.btn.sm', { onclick: () => { dr.close(); svcAction(v, u); } }, t('svc.' + v))) });
    const [d, logs] = await Promise.all([api.get(`/api/services/${encodeURIComponent(u.unit)}`), api.get('/api/logs', { unit: u.unit, lines: 60 })]);
    const p = d.props;
    clear(body, kv([[t('description'), p.Description], [t('svc.active'), h('span', badgeFor(p.ActiveState), ' ', p.SubState)], [t('svc.boot'), p.UnitFileState],
      [t('svc.main_pid'), p.MainPID !== '0' ? p.MainPID : '—'], [t('svc.memory'), p.MemoryCurrent && !isNaN(p.MemoryCurrent) ? fmt.bytes(Number(p.MemoryCurrent)) : '—'],
      [t('svc.since'), p.ActiveEnterTimestamp || '—'], ['Type', p.Type], ['User', p.User || 'root'], [t('path'), h('span.mono.small', p.FragmentPath)]]),
      h('div.section-title', t('svc.status')), h('pre.code', d.status),
      h('div.section-title', t('svc.logs'), h('a.small', { href: `#/logs?unit=${encodeURIComponent(u.unit)}`, onclick: () => dr.close() }, t('svc.all_logs'), ' →')),
      h('pre.code', { style: { maxHeight: '260px' } }, logs.entries.map(e => `${new Date(e.ts * 1000).toLocaleString()} ${e.ident}: ${e.message}`).join('\n') || '—'),
      d.unit_file ? [h('div.section-title', t('svc.unit_file')), h('pre.code.plain', d.unit_file)] : null);
  }
  await load();
  return { refresh: load };
}
