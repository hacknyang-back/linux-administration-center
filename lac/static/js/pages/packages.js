import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, tabs, dataTable, loading, drawer, sourceLine, fmt, toast } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'pkg.desc': ['Debian packages via dpkg-query, apt-cache and apt-get. Installs and removals run as root through the helper and are verified with dpkg-query.', 'dpkg-query, apt-cache, apt-get 으로 패키지를 관리합니다. 설치·제거는 헬퍼로 root 실행되고 dpkg-query 로 검증합니다.'],
  'pkg.installed': ['Installed', '설치됨'], 'pkg.search': ['Search & install', '검색 및 설치'], 'pkg.upgradable': ['Updates', '업데이트'], 'pkg.version': ['Version', '버전'],
  'pkg.section': ['Section', '분류'], 'pkg.install': ['Install', '설치'], 'pkg.remove': ['Remove', '제거'], 'pkg.purge': ['Also remove configuration (purge)', '설정 파일도 삭제 (purge)'],
  'pkg.upgrade': ['Upgrade', '업그레이드'], 'pkg.upgrade_all': ['Upgrade all', '전체 업그레이드'], 'pkg.update_index': ['Refresh index (apt-get update)', '목록 새로고침 (apt-get update)'],
  'pkg.search_hint': ['Package name (min 2 chars)', '패키지 이름 (2자 이상)'], 'pkg.new': ['New', '새 버전'], 'pkg.old': ['Installed', '현재 버전'], 'pkg.files': ['Files', '파일'],
  'pkg.no_updates': ['No upgradable packages. Run "Refresh index" to check again.', '업그레이드할 패키지가 없습니다. "목록 새로고침" 후 다시 확인하세요.'], 'pkg.priority': ['Priority', '우선순위'],
});

export async function render(root, ctx) {
  const body = h('div');
  let tab = 'installed';
  const tb = tabs([{ id: 'installed', label: t('pkg.installed'), icon: 'package' }, { id: 'search', label: t('pkg.search'), icon: 'search' }, { id: 'upgradable', label: t('pkg.upgradable'), icon: 'download' }], id => { tab = id; draw(); });
  root.append(pageHead('package', t('nav.packages'), t('pkg.desc'), [h('button.btn', { onclick: () => runAction({ action: 'package.update_index', title: t('pkg.update_index'), iconName: 'refresh', submitLabel: t('run') }) }, icon('refresh', 'sm'), t('pkg.update_index'))]), tb, body);

  const install = names => runAction({ action: 'package.install', title: `${t('pkg.install')}: ${names.join(', ')}`, iconName: 'download', fixed: { packages: names }, submitLabel: t('pkg.install') });
  const remove = names => runAction({ action: 'package.remove', title: `${t('pkg.remove')}: ${names.join(', ')}`, iconName: 'trash', fixed: { packages: names }, submitLabel: t('pkg.remove'),
    fields: [{ name: 'purge', label: t('pkg.purge'), type: 'checkbox', full: true }] });
  async function info(name) {
    const b = h('div', loading());
    drawer({ title: name, iconName: 'package', body: b });
    const d = await api.get(`/api/packages/info/${encodeURIComponent(name)}`);
    clear(b, h('div.section-title', 'apt-cache policy'), h('pre.code.plain', d.policy), h('div.section-title', 'apt-cache show'), h('pre.code.plain', { style: { maxHeight: '300px' } }, d.show),
      d.files.length ? [h('div.section-title', t('pkg.files'), ` (dpkg -L, ${d.files.length})`), h('pre.code.plain', { style: { maxHeight: '300px' } }, d.files.join('\n'))] : null);
  }
  async function draw() {
    clear(body, loading());
    if (tab === 'installed') {
      const d = await api.get('/api/packages/installed');
      const tbl = dataTable({ key: 'name', rows: d.items, selectable: true, initialSort: 'name', pageSize: 200, columns: [
        { key: 'name', label: t('name'), sort: true, render: p => h('div', h('div.name.small', p.name), h('div.sub', p.summary)) },
        { key: 'version', label: t('pkg.version'), sort: true, render: p => h('span.mono.small', p.version) }, { key: 'section', label: t('pkg.section'), sort: true },
        { key: 'priority', label: t('pkg.priority'), sort: true, render: p => h('span.badge', { class: ['required', 'important'].includes(p.priority) ? 'warn' : '' }, p.priority) },
        { key: 'size_kb', label: t('size'), num: true, sort: true, render: p => fmt.bytes(p.size_kb * 1024) },
        { key: '', label: '', cls: 'actions', render: p => h('button.btn.sm.danger', { onclick: () => remove([p.name]) }, icon('trash', 'sm')) }],
        searchKeys: ['name', 'summary', 'section'], onRow: p => info(p.name),
        selActions: rows => [h('button.btn.sm.danger', { onclick: () => remove(rows.map(r => r.name)) }, icon('trash', 'sm'), t('pkg.remove'))] });
      clear(body, h('div.card', tbl.el), sourceLine(d._source));
    } else if (tab === 'search') {
      const res = h('div');
      const q = h('input', { type: 'search', placeholder: t('pkg.search_hint'), style: { width: '320px' }, onkeydown: e => e.key === 'Enter' && go() });
      const go = async () => {
        clear(res, loading());
        try {
          const d = await api.get('/api/packages/search', { q: q.value.trim() });
          clear(res, dataTable({ key: 'name', rows: d.items, search: false, columns: [
            { key: 'name', label: t('name'), render: p => h('b.mono', p.name) }, { key: 'summary', label: t('description') },
            { key: '', label: '', cls: 'actions', render: p => h('div.row', { style: { gap: '4px', flexWrap: 'nowrap' } }, h('button.btn.sm', { onclick: () => info(p.name) }, icon('info', 'sm')),
              h('button.btn.sm.primary', { onclick: () => install([p.name]) }, icon('download', 'sm'), t('pkg.install'))) }] }).el, sourceLine(d._source));
        } catch (e) { clear(res); toast(t('status.invalid'), e.detail, 'error'); }
      };
      clear(body, h('div.card', h('div.toolbar', h('div.search', icon('search'), q), h('button.btn.primary', { onclick: go }, t('search'))), res));
      q.focus();
    } else {
      const d = await api.get('/api/packages/upgradable');
      const tbl = dataTable({ key: 'name', rows: d.items, selectable: true, columns: [
        { key: 'name', label: t('name'), sort: true, render: p => h('b.small', p.name) }, { key: 'old', label: t('pkg.old'), render: p => h('span.mono.small', p.old) },
        { key: 'new', label: t('pkg.new'), render: p => h('span.mono.small', { style: { color: 'var(--ok)' } }, p.new) }, { key: 'suite', label: 'suite', sort: true }],
        empty: t('pkg.no_updates'),
        toolbar: [h('button.btn.sm.primary', { disabled: !d.items.length, onclick: () => runAction({ action: 'package.upgrade', title: t('pkg.upgrade_all'), iconName: 'download', fixed: {}, submitLabel: t('pkg.upgrade') }) }, icon('download', 'sm'), t('pkg.upgrade_all'))],
        selActions: rows => [h('button.btn.sm.primary', { onclick: () => runAction({ action: 'package.upgrade', title: t('pkg.upgrade'), iconName: 'download', fixed: { packages: rows.map(r => r.name) }, submitLabel: t('pkg.upgrade') }) }, t('pkg.upgrade'))] });
      clear(body, h('div.card', tbl.el), sourceLine(d._source));
    }
  }
  draw();
  return { refresh: draw };
}
