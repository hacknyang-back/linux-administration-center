import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, loading, cmdLine, debounce } from '../ui.js';

addStrings({
  'guide.desc': ['Every command LAC uses, with key options and examples. "Used by" links each command to the LAC actions that run it — the same registry that drives execution and audit.',
    'LAC 가 사용하는 모든 명령어와 주요 옵션, 예시입니다. "사용하는 작업" 은 실행과 감사에 쓰이는 같은 레지스트리에서 각 명령을 쓰는 LAC 작업을 연결합니다.'],
  'guide.search': ['Search commands, options, actions…', '명령어, 옵션, 작업 검색…'], 'guide.used_by': ['Used by', '사용하는 작업'], 'guide.examples': ['Examples', '예시'],
  'guide.all_areas': ['All areas', '모든 영역'], 'guide.actions': ['LAC actions', 'LAC 작업'], 'guide.commands': ['Commands', '명령어'],
  'risk.read': ['read-only', '읽기 전용'], 'risk.low': ['low', '낮음'], 'risk.medium': ['medium', '중간'], 'risk.high': ['high', '높음'],
});

export async function render(root, ctx) {
  const d = await api.get('/api/guide');
  const areas = [...new Set(d.entries.map(e => e.area))].sort();
  let q = (ctx.params.q || '').toLowerCase(), area = '', view = 'commands';
  const grid = h('div');
  const search = h('input', { type: 'search', placeholder: t('guide.search'), style: { width: '320px' }, value: ctx.params.q || '', oninput: debounce(e => { q = e.target.value.toLowerCase(); draw(); }, 150) });
  const viewBtns = h('div.seg', ['commands', 'actions'].map(v => h('button', { class: v === view ? 'on' : '', onclick: e => { view = v; [...e.target.parentNode.children].forEach(b => b.classList.toggle('on', b === e.target)); draw(); } }, t('guide.' + v))));
  root.append(pageHead('book', t('nav.guide'), t('guide.desc')),
    h('div.toolbar', { style: { padding: '0 0 14px' } }, h('div.search', icon('search'), search),
      h('select', { onchange: e => { area = e.target.value; draw(); } }, h('option', { value: '' }, t('guide.all_areas')), areas.map(a => h('option', { value: a }, t('nav.' + a) !== 'nav.' + a ? t('nav.' + a) : a))), viewBtns), grid);
  const navFor = a => `#/${a === 'luks' ? 'encryption' : a === 'archive' ? 'compression' : a}`;

  function draw() {
    if (view === 'commands') {
      const rows = d.entries.filter(e => (!area || e.area === area) && (!q || JSON.stringify(e).toLowerCase().includes(q)));
      clear(grid, h('div.guide-grid', rows.map(e => h('div.card.guide-card',
        h('div.card-head', h('h3', h('code', e.command)), h('div.actions', h('span.badge', t('nav.' + e.area) !== 'nav.' + e.area ? t('nav.' + e.area) : e.area))),
        h('div.card-body', e.summary ? h('p', { style: { marginTop: 0 } }, e.summary) : null,
          e.options.length ? h('table.t.opts', h('tbody', e.options.map(o => h('tr', h('td', h('code', o.option)), h('td.small', o.description))))) : null,
          e.examples.length ? [h('div.section-title', t('guide.examples')), e.examples.map(x => cmdLine(x, 'edu'))] : null,
          e.actions.length ? [h('div.section-title', t('guide.used_by')), h('div.row', { style: { gap: '4px' } }, e.actions.map(a => h('a.chip', { href: navFor(a.area), title: a.id }, a.title)))] : null)))),
        rows.length ? null : h('div.empty', t('no_items')));
    } else {
      const rows = d.actions.filter(a => (!area || a.area === area) && (!q || JSON.stringify(a).toLowerCase().includes(q)));
      clear(grid, h('div.card', h('table.t', h('thead', h('tr', h('th', 'ID'), h('th', t('name')), h('th', t('guide.commands')), h('th', 'risk'), h('th', 'root'))),
        h('tbody', rows.map(a => h('tr', h('td', h('code.small', a.id)), h('td', h('div.name.small', a.title), h('div.sub', a.summary)),
          h('td', a.commands.map(c => h('span.chip.static.mono', c))), h('td', h('span.badge', { class: { high: 'err', medium: 'warn', low: 'info', read: '' }[a.risk] }, t('risk.' + a.risk))),
          h('td', a.privileged === true ? h('span.badge.warn', 'helper') : a.privileged === 'auto' ? h('span.badge', t('auto')) : h('span.muted.small', '—'))))))));
    }
  }
  draw();
  return {};
}
