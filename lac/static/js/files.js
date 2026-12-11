// Real file explorer (server-side listing through the executor) + path picker modal.
import { api } from './api.js';
import { t, addStrings } from './i18n.js';
addStrings({ places: ['Places', '위치'], 'pl.root': ['Root (/)', '루트 (/)'] });
import { h, clear, icon, fmt, modal, toast } from './ui.js';

const ARCH = /\.(zip|7z|tar|tgz|tbz2|txz|tar\.(gz|bz2|xz))$/i;
const ENC = /\.(gpg|asc|pgp)$/i;
export function fileIcon(e) {
  if (e.type === 'dir' || e.link_is_dir) return icon('folder', 'dir');
  if (e.type === 'link') return icon('link', 'link');
  if (ARCH.test(e.name)) return icon('archive', 'arc');
  if (ENC.test(e.name)) return icon('lock', 'enc');
  return icon('file');
}
export function permText(sym) {
  // highlight s/S/t/T special bits
  return h('span.perm', [...sym].map((c, i) => ('sStT'.includes(c) && i > 0) ? h('b', c) : c));
}

export function explorer({ path = '', multiple = true, mode = 'any', onSelect = () => {}, onOpen, toolbar = () => [], height = '560px', compact = false } = {}) {
  const st = { path, data: null, sel: new Set(), hidden: localStorage.getItem('lac.hidden') !== '0', anchor: null };
  const crumbs = h('div.crumbs', { onclick: e => { if (e.target === crumbs) editPath(); } });
  const listBody = h('tbody');
  const info = h('div.table-foot');
  const extra = h('div.row', { style: { gap: '6px' } });
  const PLACES = [['', 'home', t('home')], ['/', 'server', t('pl.root')], ['/etc', 'cog', '/etc'], ['/var/log', 'logs', '/var/log'], ['/tmp', 'clock', '/tmp'], ['/srv', 'database', '/srv']];
  let homePath = null;
  const placesEl = h('div.places', h('div.p-label', t('places')));
  const drawPlaces = () => clear(placesEl, h('div.p-label', t('places')), PLACES.map(([p, ic, label]) =>
    h('button', { class: (p === '' ? st.path === homePath : st.path === p) ? 'on' : '', title: p || label, 'aria-label': label, onclick: () => go(p) }, icon(ic), h('span.p-name', label))));
  const el = h('div.card.explorer',
    h('div.pathbar',
      h('button.btn.icon.sm', { title: t('up'), onclick: () => st.data && st.data.parent && go(st.data.parent) }, icon('arrowup', 'sm')),
      h('button.btn.icon.sm', { title: t('home'), onclick: () => go('') }, icon('home', 'sm')),
      h('button.btn.icon.sm', { title: t('refresh'), onclick: () => go(st.path) }, icon('refresh', 'sm')),
      crumbs,
      h('label.row.small', { style: { gap: '5px' } }, h('input', { type: 'checkbox', checked: st.hidden, onchange: e => { st.hidden = e.target.checked; localStorage.setItem('lac.hidden', e.target.checked ? '1' : '0'); go(st.path); } }), t('show_hidden')),
      extra),
    h('div.ex-body', placesEl, h('div.table-wrap', { style: { maxHeight: height } }, h('table.t', h('thead', h('tr',
      multiple ? h('th.cb', '') : null, h('th', t('name')), compact ? null : h('th', t('permissions')), h('th', t('owner')), compact ? null : h('th', t('group')),
      h('th.num', t('size')), compact ? null : h('th.c-mod', t('modified')))), listBody))),
    info);

  function editPath() {
    const inp = h('input', { type: 'text', value: st.path, onkeydown: e => { if (e.key === 'Enter') go(inp.value.trim()); if (e.key === 'Escape') drawCrumbs(); }, onblur: () => drawCrumbs() });
    clear(crumbs, inp); inp.focus(); inp.select();
  }
  function drawCrumbs() {
    const parts = st.path.split('/').filter(Boolean);
    const items = [icon('folder', 'sm'), h('button', { onclick: () => go('/') }, '/')];
    parts.forEach((p, i) => { items.push(h('span.sep', '›')); items.push(h('button', { onclick: () => go('/' + parts.slice(0, i + 1).join('/')) }, p)); });
    clear(crumbs, items, h('button', { title: t('edit_path'), style: { marginLeft: 'auto', color: 'var(--text-3)' }, onclick: editPath }, icon('edit', 'sm')));
  }
  async function go(p) {
    const keep = (p === st.path && st.data) ? new Set(st.sel) : new Set();
    clear(listBody, h('tr', h('td', { colSpan: 7 }, h('div.loading', h('span.spinner')))));
    try {
      const d = await api.get('/api/files', { path: p, hidden: st.hidden });
      st.data = d; st.path = d.path; st.anchor = null;
      if (p === '') homePath = d.path;
      st.sel = new Set(d.entries.map(e => e.path).filter(x => keep.has(x)));
    } catch (e) {
      toast(t('cannot_open'), `${p}: ${t('err.' + e.detail) || e.detail}`, 'error');
      if (!st.data) { st.data = { entries: [], path: p }; }
    }
    drawCrumbs(); drawPlaces(); draw(); onSelect(selected(), st.data);
    clear(extra, toolbar(api_));
  }
  function selected() { return (st.data ? st.data.entries : []).filter(e => st.sel.has(e.path)); }
  function draw() {
    const d = st.data;
    if (d.error === 'permission_denied') {
      clear(listBody, h('tr', h('td', { colSpan: 7 }, h('div.empty', icon('lock'), t('dir_no_permission', { user: '' }), h('div.small', t('dir_no_permission_hint'))))));
    } else if (!d.entries.length) {
      clear(listBody, h('tr', h('td', { colSpan: 7 }, h('div.empty', icon('folder'), t('empty_folder')))));
    } else {
      clear(listBody, d.entries.map((e, idx) => {
        const sel = st.sel.has(e.path);
        const selectable = mode === 'any' || (mode === 'dir' ? (e.type === 'dir' || e.link_is_dir) : true);
        const tr = h('tr.clickable', { class: sel ? 'selected' : '', ondblclick: () => (e.type === 'dir' || e.link_is_dir) ? go(e.path) : (onOpen && onOpen(e)),
          onclick: ev => {
            if (ev.target.closest('input')) return;
            if (!selectable) { if (e.type === 'dir') go(e.path); return; }
            if (multiple && (ev.ctrlKey || ev.metaKey)) { sel ? st.sel.delete(e.path) : st.sel.add(e.path); }
            else if (multiple && ev.shiftKey && st.anchor !== null) { const [a, b] = [st.anchor, idx].sort((x, y) => x - y); d.entries.slice(a, b + 1).forEach(x => st.sel.add(x.path)); }
            else { st.sel.clear(); st.sel.add(e.path); }
            st.anchor = idx; draw(); onSelect(selected(), d);
          } },
          multiple ? h('td.cb', h('input', { type: 'checkbox', checked: sel, disabled: !selectable, onchange: ev => { ev.target.checked ? st.sel.add(e.path) : st.sel.delete(e.path); st.anchor = idx; draw(); onSelect(selected(), d); } })) : null,
          h('td', h('div.fname', fileIcon(e), h('span', e.name), e.type === 'link' ? h('span.muted.tiny', '→ ' + (e.link_target || '')) : null,
            e.special && e.special.setuid ? h('span.badge.err', 'SUID') : null, e.special && e.special.setgid ? h('span.badge.warn', 'SGID') : null,
            e.special && e.special.sticky ? h('span.badge.info', 'Sticky') : null,
            !e.readable ? h('span.badge', { title: t('not_readable') }, icon('lock', 'sm')) : null)),
          compact ? null : h('td', h('span.row.nowrap', { style: { gap: '6px' } }, permText(e.mode_symbolic), h('span.muted.mono.tiny', e.mode_octal))),
          h('td', e.owner), compact ? null : h('td', e.group),
          h('td.num', e.type === 'dir' ? '' : fmt.bytes(e.size)),
          compact ? null : h('td.c-mod.muted.small.mono.nowrap', fmt.time(e.mtime)));
        return tr;
      }));
    }
    const n = selected().length;
    clear(info, h('span', t('n_items', { n: d.entries.length }), n ? ` · ${t('n_selected', { n })}` : ''),
      h('span.row', { style: { gap: '8px' } }, d.self ? [h('span', t('this_folder') + ':'), permText(d.self.mode_symbolic || ''), h('span', `${d.self.owner || ''}:${d.self.group || ''}`),
        d.self.writable ? h('span.badge.ok', t('writable')) : h('span.badge', t('read_only'))] : null));
  }
  const api_ = { el, go, refresh: () => go(st.path), selected, path: () => st.path, data: () => st.data,
    select(paths) { st.sel = new Set(paths); draw(); onSelect(selected(), st.data); } };
  go(path);
  return api_;
}

export function pickPath({ mode = 'any', multiple = false, start = '' } = {}) {
  return new Promise(resolve => {
    let chosen = [];
    let result = null;
    const lbl = h('span.mono.small.muted', '');
    const ex = explorer({ path: start ? (start.endsWith('/') ? start : start.replace(/\/[^/]*$/, '') || '/') : '', multiple, mode, compact: true, height: '420px',
      onSelect: (sel, d) => { chosen = sel.map(e => e.path); lbl.textContent = chosen.length ? chosen.join(', ') : (mode === 'dir' ? d.path : ''); } });
    const m = modal({ title: mode === 'dir' ? t('choose_folder') : t('choose_files'), iconName: 'folder', size: 'wide', body: ex.el, onClose: () => resolve(result),
      foot: [h('div.left', lbl),
        h('button.btn', { onclick: () => m.close() }, t('cancel')),
        mode === 'dir' ? h('button.btn', { onclick: () => { result = [ex.path()]; m.close(); } }, t('use_this_folder')) : null,
        h('button.btn.primary', { onclick: () => { result = chosen.length ? chosen : (mode === 'dir' ? [ex.path()] : null); m.close(); } }, t('select'))] });
  });
}
