import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, tabs, dataTable, loading, drawer, sourceLine, fmt, toast } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'pkg.sources': ['Sources', '저장소'], 'pkg.src_file': ['File', '파일'], 'pkg.src_on': ['on', '사용'], 'pkg.src_off': ['commented out', '주석 처리됨'],
  'pkg.src_missing': ['no index', '색인 없음'], 'pkg.src_missing_tip': ['apt has no package index for this component (apt-get indextargets): the archive does not publish it for this suite, or apt update has not run since the line was added.', 'apt 에 이 구성요소의 패키지 색인이 없습니다 (apt-get indextargets): 저장소가 이 배포판에 제공하지 않거나, 줄을 추가한 뒤 apt update 를 하지 않았습니다.'],
  'pkg.src_suite': ['Suite', '배포판 (suite)'], 'pkg.src_comp': ['Components', '구성요소'], 'pkg.src_global': ['any trusted key', '신뢰된 모든 키'],
  'pkg.src_help': ['apt update downloads the package lists of every enabled source. A source without Signed-By accepts any key in /etc/apt/trusted.gpg(.d); third-party repositories should name their own key. One-line format in *.list, deb822 stanzas in *.sources (sources.list(5)).',
    'apt update 는 사용 중인 모든 저장소의 패키지 목록을 받습니다. Signed-By 가 없는 저장소는 /etc/apt/trusted.gpg(.d) 의 어떤 키든 받아들이므로, 외부 저장소는 자기 키를 지정해야 합니다. *.list 는 한 줄 형식, *.sources 는 deb822 형식입니다 (sources.list(5)).'],
  'pkg.verify': ['Files vs. package', '파일 · 패키지 비교'], 'pkg.verify_ok': ['All files match the package', '모든 파일이 패키지와 같음'],
  'pkg.verify_changed': ['{n} file(s) differ from the package (5 = content/MD5 changed, c = configuration file, missing = deleted).', '패키지와 다른 파일 {n}개 (5 = 내용/MD5 변경, c = 설정 파일, missing = 삭제됨).'],
  'pkg.owner': ['Which package owns a file?', '이 파일은 어느 패키지 것인가?'], 'pkg.owner_none': ['No installed package owns this path.', '이 경로를 가진 설치 패키지가 없습니다.'],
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
  const tb = tabs([{ id: 'installed', label: t('pkg.installed'), icon: 'package' }, { id: 'search', label: t('pkg.search'), icon: 'search' }, { id: 'upgradable', label: t('pkg.upgradable'), icon: 'download' }, { id: 'sources', label: t('pkg.sources'), icon: 'globe' }], id => { tab = id; draw(); });
  root.append(pageHead('package', t('nav.packages'), t('pkg.desc'), [h('button.btn', { onclick: () => runAction({ action: 'package.update_index', title: t('pkg.update_index'), iconName: 'refresh', submitLabel: t('run') }) }, icon('refresh', 'sm'), t('pkg.update_index'))]), tb, body);

  const install = names => runAction({ action: 'package.install', title: `${t('pkg.install')}: ${names.join(', ')}`, iconName: 'download', fixed: { packages: names }, submitLabel: t('pkg.install') });
  const remove = names => runAction({ action: 'package.remove', title: `${t('pkg.remove')}: ${names.join(', ')}`, iconName: 'trash', fixed: { packages: names }, submitLabel: t('pkg.remove'),
    fields: [{ name: 'purge', label: t('pkg.purge'), type: 'checkbox', full: true }] });
  async function info(name) {
    const b = h('div', loading());
    drawer({ title: name, iconName: 'package', body: b });
    const d = await api.get(`/api/packages/info/${encodeURIComponent(name)}`);
    const v = d.verify;
    const hold = d.files.length ? h('div.row', { style: { gap: '8px', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap' } },
      d.held ? h('span.badge.warn', icon('lock', 'sm'), 'hold') : null,
      h('button.btn.sm', { onclick: () => runAction({ action: d.held ? 'package.unhold' : 'package.hold', title: `apt-mark ${d.held ? 'unhold' : 'hold'} ${name}`, iconName: 'lock', fixed: { package: name } }).then(() => info(name)) },
        icon('lock', 'sm'), d.held ? 'apt-mark unhold' : 'apt-mark hold')) : null;
    clear(b, hold,
      v ? [h('div.section-title', t('pkg.verify'), ' (dpkg --verify)'), v.lines.length
        ? h('div', h('div.small.muted', t('pkg.verify_changed', { n: v.lines.length })), h('pre.code.plain', { style: { maxHeight: '200px' } }, v.lines.join('\n')))
        : h('div.row', { style: { gap: '6px' } }, h('span.badge.ok', icon('check', 'sm'), t('pkg.verify_ok')))] : null,
      h('div.section-title', 'apt-cache depends'), h('pre.code.plain', { style: { maxHeight: '200px' } }, d.depends || '—'),
      d.rdepends ? [h('div.section-title', 'apt-cache rdepends --installed'), h('pre.code.plain', { style: { maxHeight: '200px' } }, d.rdepends)] : null,
      h('div.section-title', 'apt-cache policy'), h('pre.code.plain', d.policy), h('div.section-title', 'apt-cache show'), h('pre.code.plain', { style: { maxHeight: '300px' } }, d.show),
      d.files.length ? [h('div.section-title', t('pkg.files'), ` (dpkg -L, ${d.files.length})`), h('pre.code.plain', { style: { maxHeight: '300px' } }, d.files.join('\n'))] : null);
  }
  async function draw() {
    clear(body, loading());
    if (tab === 'sources') {
      const d = await api.get('/api/packages/sources');
      const list = a => h('span.mono.small', (a || []).join(' ') || '—');
      clear(body, h('div.card', dataTable({ key: 'file', rows: d.rows, search: true, columns: [
        { key: 'file', label: t('pkg.src_file'), render: r => h('div', h('span.mono.small', { style: { overflowWrap: 'anywhere' } }, r.file.replace('/etc/apt/', '')), h('div.muted.tiny', r.format === 'deb822' ? 'deb822' : `line ${r.line}`)) },
        { key: 'enabled', label: t('status'), render: r => h('span.badge', { class: r.enabled ? 'ok' : '' }, r.enabled ? t('pkg.src_on') : t('pkg.src_off')) },
        { key: 'types', label: t('type'), render: r => list(r.types) },
        { key: 'uris', label: 'URI', render: r => h('span.mono.small', { style: { overflowWrap: 'anywhere' } }, r.uris.join(' ')) },
        { key: 'suites', label: t('pkg.src_suite'), render: r => list(r.suites) }, { key: 'components', label: t('pkg.src_comp'), render: r => h('div', list(r.components), (r.missing || []).length ? h('div', h('span.badge.warn', { title: t('pkg.src_missing_tip') }, `${t('pkg.src_missing')}: ${r.missing.join(' ')}`)) : null) },
        { key: 'signed_by', label: 'Signed-By', render: r => r.signed_by ? h('span.mono.tiny', { style: { overflowWrap: 'anywhere' } }, r.signed_by) : h('span.muted.small', t('pkg.src_global')) }] }).el),
        h('div.muted.small', { style: { marginTop: '10px' } }, t('pkg.src_help')), sourceLine(d._source));
      return;
    }
    if (tab === 'installed') {
      const d = await api.get('/api/packages/installed');
      const tbl = dataTable({ key: 'name', rows: d.items, selectable: true, initialSort: 'name', pageSize: 200, columns: [
        { key: 'name', label: t('name'), sort: true, render: p => h('div', h('div.name.small', p.name, p.held ? h('span.badge.warn', { style: { marginLeft: '6px' } }, 'hold') : null), h('div.sub', p.summary)) },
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
      const ores = h('div');
      const fq = h('input', { type: 'search', placeholder: '/usr/bin/vim.basic', style: { width: '320px' }, onkeydown: e => e.key === 'Enter' && owner() });
      const owner = async () => {
        clear(ores, loading());
        try {
          const d = await api.get('/api/packages/owner', { path: fq.value.trim() });
          clear(ores, d.owners.length ? h('div.row', { style: { gap: '6px', flexWrap: 'wrap', alignItems: 'center' } }, d.owners.map(o => h('button.btn.sm', { onclick: () => info(o) }, icon('package', 'sm'), o)))
            : h('div.small.muted', d.output || t('pkg.owner_none')), h('pre.code.plain', { style: { marginTop: '8px' } }, d.output), sourceLine(d._source));
        } catch (e) { clear(ores); toast(t('status.invalid'), e.detail, 'error'); }
      };
      clear(body, h('div.card', h('div.toolbar', h('div.search', icon('search'), q), h('button.btn.primary', { onclick: go }, t('search'))), res),
        h('div.card', { style: { marginTop: '12px' } }, h('div.toolbar', h('b', t('pkg.owner')), h('div.search', icon('file'), fq), h('button.btn', { onclick: owner }, 'dpkg -S')), h('div', { style: { padding: '0 16px 12px' } }, ores)));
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
