// Command palette (Ctrl/⌘+K): jump to any page, user, group, service or guide command, or run a shell command
// such as theme/language — without leaving the current screen. Read-only lookups use the existing APIs.
import { api } from './api.js';
import { t, addStrings } from './i18n.js';
import { h, clear, icon } from './ui.js';

addStrings({
  'pal.trigger': ['Search or jump to…', '검색 또는 이동…'], 'pal.placeholder': ['Type a page, user, group, service or command…', '페이지, 사용자, 그룹, 서비스, 명령어를 입력하세요…'],
  'pal.pages': ['Pages', '페이지'], 'pal.commands': ['Commands', '명령'], 'pal.users': ['Users', '사용자'], 'pal.groups': ['Groups', '그룹'],
  'pal.services': ['Services', '서비스'], 'pal.guide': ['Command guide', '명령어 가이드'], 'pal.navigate': ['navigate', '이동'], 'pal.open': ['open', '열기'],
  'pal.close': ['close', '닫기'], 'pal.none': ['No matches', '일치하는 항목이 없습니다'], 'pal.theme': ['Toggle light / dark theme', '라이트 / 다크 테마 전환'],
  'pal.lang': ['Switch language (한국어 / English)', '언어 전환 (한국어 / English)'], 'pal.sidebar': ['Collapse / expand sidebar', '사이드바 접기 / 펼치기'],
  'pal.searching': ['Searching…', '검색 중…'],
});

let cache = null;
async function entities() {
  if (cache) return cache;
  const safe = p => p.catch(() => null);
  const [u, g, s, gd] = await Promise.all([safe(api.get('/api/users')), safe(api.get('/api/groups')), safe(api.get('/api/services')), safe(api.get('/api/guide'))]);
  cache = {
    users: (u?.users || []).map(x => ({ label: x.name, sub: x.comment || `UID ${x.uid}`, icon: 'user', href: `#/users?q=${encodeURIComponent(x.name)}` })),
    groups: (g?.groups || []).map(x => ({ label: x.name, sub: `GID ${x.gid}`, icon: 'users', href: `#/groups?q=${encodeURIComponent(x.name)}` })),
    services: (s?.items || []).map(x => ({ label: x.unit.replace(/\.service$/, ''), sub: x.active, icon: 'server', href: `#/services?q=${encodeURIComponent(x.unit)}` })),
    guide: (gd?.entries || []).map(x => ({ label: x.command, sub: x.summary || x.area, icon: 'book', href: `#/guide?q=${encodeURIComponent(x.command)}`, mono: true })),
  };
  setTimeout(() => { cache = null; }, 60000);   // keep lookups fresh without refetching on every keystroke
  return cache;
}

export function openPalette({ pages, commands }) {
  if (document.querySelector('.palette')) return;
  let items = [], cur = 0, ents = null;
  const input = h('input', { type: 'text', placeholder: t('pal.placeholder'), spellcheck: false, autocomplete: 'off', 'aria-label': t('pal.trigger') });
  const list = h('div.p-list', { role: 'listbox' });
  const box = h('div.palette', { role: 'dialog', 'aria-modal': 'true' },
    h('div.p-input', icon('search'), input, h('kbd', 'Esc')), list,
    h('div.p-foot', h('span', h('kbd', '↑'), h('kbd', '↓'), t('pal.navigate')), h('span', h('kbd', '↵'), t('pal.open')), h('span', h('kbd', 'Esc'), t('pal.close'))));
  const ov = h('div.overlay.palette-ov', { onmousedown: e => { if (e.target === ov) close(); } }, box);
  const close = () => { ov.remove(); document.removeEventListener('keydown', key, true); };
  const match = (x, q) => !q || (x.label + ' ' + (x.sub || '')).toLowerCase().includes(q);

  function draw() {
    const q = input.value.trim().toLowerCase();
    const groups = [[t('pal.pages'), pages.filter(x => match(x, q)).slice(0, q ? 8 : 30)], [t('pal.commands'), commands.filter(x => match(x, q))]];
    if (q.length >= 2 && ents) groups.push([t('pal.users'), ents.users.filter(x => match(x, q)).slice(0, 5)], [t('pal.groups'), ents.groups.filter(x => match(x, q)).slice(0, 5)],
      [t('pal.services'), ents.services.filter(x => match(x, q)).slice(0, 6)], [t('pal.guide'), ents.guide.filter(x => match(x, q)).slice(0, 5)]);
    items = groups.flatMap(([, xs]) => xs);
    cur = Math.min(cur, Math.max(0, items.length - 1));
    let k = 0;
    clear(list, items.length ? groups.filter(([, xs]) => xs.length).map(([g, xs]) => [h('div.p-group', g), xs.map(x => {
      const idx = k++;
      return h('div.p-item', { class: idx === cur ? 'on' : '', role: 'option', onmousemove: () => { if (cur !== idx) { cur = idx; mark(); } }, onclick: () => pick(x) },
        h('span.p-ic', icon(x.icon)), h('span', { class: x.mono ? 'mono' : '' }, x.label), x.sub ? h('span.p-sub', x.sub) : null);
    })]) : h('div.empty', icon('search'), q.length >= 2 && !ents ? t('pal.searching') : t('pal.none')));
  }
  function mark() { list.querySelectorAll('.p-item').forEach((el, i) => el.classList.toggle('on', i === cur)); list.querySelector('.p-item.on')?.scrollIntoView({ block: 'nearest' }); }
  function pick(x) { close(); if (x.href) location.hash = x.href.slice(1); else x.run(); }
  function key(e) {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); cur = Math.min(items.length - 1, cur + 1); mark(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); cur = Math.max(0, cur - 1); mark(); }
    else if (e.key === 'Enter' && items[cur]) { e.preventDefault(); pick(items[cur]); }
  }
  input.addEventListener('input', () => { cur = 0; draw(); if (input.value.trim().length >= 2 && !ents) entities().then(x => { ents = x; draw(); }); });
  document.addEventListener('keydown', key, true);
  document.body.append(ov);
  draw();
  setTimeout(() => input.focus(), 20);
}
