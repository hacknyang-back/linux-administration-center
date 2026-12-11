import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, dataTable, modal, statusBadge, fmt, debounce } from '../ui.js';
import { renderResult } from '../actions.js';

addStrings({
  'aud.desc': ['Every action LAC ran — who, when, what, the exact commands, exit codes and verification. Passwords and passphrases are never stored.', 'LAC 가 실행한 모든 작업 — 누가, 언제, 무엇을, 정확한 명령, 종료 코드, 검증 결과. 비밀번호·패스프레이즈는 저장하지 않습니다.'],
  'aud.actor': ['Actor', '실행자'], 'aud.action': ['Action', '작업'], 'aud.verified': ['Verified', '검증'], 'aud.duration': ['Duration', '소요'], 'aud.total': ['Total', '전체'], 'aud.export': ['Export JSON', 'JSON 내보내기'],
  'aud.any_status': ['Any status', '모든 상태'], 'aud.any_area': ['Any area', '모든 영역'], 'aud.source': ['Source', '경로'],
});

export async function render(root, ctx) {
  const stats = h('div.row', { style: { gap: '8px', margin: '0 0 12px' } });
  const f = { area: '', status: '', q: '' };
  let items = [];
  const table = dataTable({ key: 'id', search: false, pageSize: 100, columns: [
    { key: 'id', label: '#', num: true, sort: true }, { key: 'ts', label: t('time'), sort: true, render: r => h('span.small', { style: { whiteSpace: 'nowrap' } }, fmt.time(r.ts)) },
    { key: 'title', label: t('aud.action'), sort: true, render: r => h('div', h('div.name.small', r.title), h('div.sub.mono', r.action)) },
    { key: 'target', label: t('target'), render: r => h('span.mono.small', r.target) },
    { key: 'status', label: t('status'), sort: true, render: r => statusBadge(r.status) },
    { key: 'verified', label: t('aud.verified'), render: r => r.verified ? h('span.badge.ok', icon('check', 'sm')) : (r.checks || []).length ? h('span.badge.err', icon('x', 'sm')) : '—' },
    { key: 'privileged', label: 'root', render: r => r.privileged ? h('span.badge.warn', r.target && r.target !== 'local' ? 'sudo (--become)' : 'helper') : '' },
    { key: 'actor', label: t('aud.actor'), sort: true, render: r => h('span.small', r.actor, h('span.muted', ` · ${r.source}`)) },
    { key: 'duration_ms', label: t('aud.duration'), num: true, render: r => h('span.tiny.muted', fmt.ms(r.duration_ms || 0)) }],
    onRow: r => show(r) });
  const areaSel = h('select', { onchange: e => { f.area = e.target.value; load(); } }, h('option', { value: '' }, t('aud.any_area')),
    ['users', 'groups', 'files', 'archive', 'services', 'processes', 'packages', 'network', 'firewall', 'scheduler', 'storage', 'luks', 'crypto', 'backup', 'integrity', 'terminal'].map(a => h('option', { value: a }, a)));
  const stSel = h('select', { onchange: e => { f.status = e.target.value; load(); } }, h('option', { value: '' }, t('aud.any_status')),
    ['success', 'failed', 'no_change', 'permission_required', 'confirmation_required', 'unsupported'].map(s => h('option', { value: s }, t('status.' + s))));
  const qIn = h('input', { type: 'search', placeholder: t('search'), oninput: debounce(e => { f.q = e.target.value; load(); }, 300) });
  const exportBtn = h('button.btn', { onclick: () => { const a = h('a', { href: URL.createObjectURL(new Blob([JSON.stringify(items, null, 2)], { type: 'application/json' })), download: 'lac-audit.json' }); a.click(); } }, icon('download', 'sm'), t('aud.export'));
  root.append(pageHead('history', t('nav.audit'), t('aud.desc'), [exportBtn]), stats,
    h('div.card', h('div.toolbar', h('div.search', icon('search'), qIn), areaSel, stSel, h('div.spacer'), h('button.btn.sm', { onclick: load }, icon('refresh', 'sm'))), table.el));

  async function load() {
    const d = await api.get('/api/audit', { limit: 500, ...f });
    items = d.items;
    table.setRows(items);
    clear(stats, h('span.badge', `${t('aud.total')} ${d.stats.total}`), Object.entries(d.stats.by_status).map(([k, n]) => h('span.badge', { class: { success: 'ok', failed: 'err', invalid: 'err', no_change: 'info', permission_required: 'perm-req' }[k] || 'warn' }, `${t('status.' + k)} ${n}`)));
  }
  async function show(r) {
    const full = await api.get(`/api/audit/${r.id}`);
    const res = { ...full, audit_id: full.id, cli_equivalent: full.cli, verified: !!full.verified };
    modal({ title: `#${full.id} ${full.title}`, iconName: 'history', size: 'sheet narrow', body: h('div.sheet-single',
      h('div.small.muted', { style: { marginBottom: '10px' } }, `${fmt.time(full.ts)} · ${full.actor} (${full.source}) · ${full.action}`,
        Object.keys(full.args || {}).length ? h('pre.code.plain.small', JSON.stringify(full.args, null, 2)) : null),
      renderResult(res)) });
  }
  await load();
  if (ctx.params.id) show({ id: Number(ctx.params.id) });
  return { refresh: load };
}
