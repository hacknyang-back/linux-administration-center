import { api } from '../api.js';
import { t } from '../i18n.js';
import { h, clear, icon, pageHead, card, fmt, loading, dataTable, toast } from '../ui.js';
import { runAction } from '../actions.js';
import { explorer, pickPath } from '../files.js';

const ARCH = /\.(zip|7z|tar|tgz|tbz2|txz|tar\.(gz|bz2|xz))$/i;
export const FORMATS = [
  { id: 'zip', label: 'ZIP', note: 'zip -r' }, { id: 'zip-aes', label: 'ZIP (AES-256)', note: 'pyzipper', enc: true },
  { id: '7z', label: '7z', note: '7z a' }, { id: '7z-aes', label: '7z (AES-256)', note: 'py7zr', enc: true },
  { id: 'tar', label: 'TAR', note: 'tar -cf' }, { id: 'tar.gz', label: 'TAR.GZ', note: 'tar + gzip' },
  { id: 'tar.bz2', label: 'TAR.BZ2', note: 'tar + bzip2' }, { id: 'tar.xz', label: 'TAR.XZ', note: 'tar + xz' },
];
const DEF_LEVEL = { zip: 6, 'zip-aes': 6, tar: 0, 'tar.gz': 6, 'tar.bz2': 9, 'tar.xz': 6, '7z': 5, '7z-aes': 5 };

export async function render(root, ctx) {
  const panel = h('div.stack');
  const ex = explorer({ path: ctx.params.path || '', multiple: true, onSelect: sel => show(sel), onOpen: e => ARCH.test(e.name) && show([e]) });
  root.append(pageHead('archive', t('nav.compression'), t('comp.desc')), h('div.grid.side', ex.el, panel));
  show([]);

  function show(sel) {
    const archives = sel.filter(e => e.type === 'file' && ARCH.test(e.name));
    if (sel.length === 1 && archives.length === 1) return clear(panel, extractPanel(archives[0]), compressPanel(sel));
    clear(panel, compressPanel(sel));
  }

  function compressPanel(sel) {
    const st = { format: 'zip', level: 6, name: '', dest: ex.path(), password: '', password2: '' };
    if (sel.length === 1) st.name = sel[0].name.replace(/\.[^.]+$/, '') || sel[0].name;
    else if (sel.length > 1) st.name = (ex.path().split('/').pop() || 'archive');
    const levelOut = h('b');
    const levelIn = h('input', { type: 'range', min: 0, max: 9, oninput: e => { st.level = Number(e.target.value); levelOut.textContent = st.level; } });
    const pwBox = h('div');
    const fmtBtns = h('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '6px' } });
    const drawFmt = () => clear(fmtBtns, FORMATS.map(f => h('button.btn.sm', { class: st.format === f.id ? 'primary' : '', style: { justifyContent: 'space-between' },
      onclick: () => { st.format = f.id; st.level = DEF_LEVEL[f.id]; levelIn.value = st.level; levelOut.textContent = st.level; drawFmt(); drawPw(); } },
      h('span', f.enc ? icon('lock', 'sm') : null, ' ', f.label), h('span.tiny', { style: { opacity: .7 } }, f.note))));
    const drawPw = () => {
      const enc = FORMATS.find(f => f.id === st.format).enc;
      clear(pwBox, enc ? [h('div.form-grid', h('div.field', h('label', t('password')), h('input', { type: 'password', autocomplete: 'new-password', oninput: e => { st.password = e.target.value; } })),
        h('div.field', h('label', t('password_repeat')), h('input', { type: 'password', autocomplete: 'new-password', oninput: e => { st.password2 = e.target.value; } }))),
        h('p.tiny.muted', { style: { marginTop: '-6px' } }, st.format === 'zip-aes' ? t('comp.aes_note') : t('comp.7z_note'))] : null);
    };
    levelIn.value = st.level; levelOut.textContent = st.level;
    drawFmt(); drawPw();
    const destIn = h('input', { type: 'text', value: st.dest, oninput: e => { st.dest = e.target.value; } });
    const nameIn = h('input', { type: 'text', value: st.name, oninput: e => { st.name = e.target.value; } });
    const go = () => {
      if (FORMATS.find(f => f.id === st.format).enc && st.password !== st.password2) return toast(t('pw_mismatch'), '', 'error');
      runAction({ action: 'archive.create', title: t('comp.create'), iconName: 'archive', submitLabel: t('compress'),
        fixed: { sources: sel.map(e => e.path), dest_dir: st.dest, name: st.name, format: st.format, level: st.level, password: st.password || undefined } })
        .then(r => { if (r && r.status === 'success') ex.refresh(); });
    };
    return card(t('comp.add_to_archive'), sel.length ? h('div',
      h('div.small.muted', t('n_selected', { n: sel.length }), ': ', sel.slice(0, 4).map(e => e.name).join(', '), sel.length > 4 ? '…' : ''),
      h('div.section-title', t('format')), fmtBtns,
      h('div.section-title', t('comp.level')), h('div.slider-row', h('span.tiny', t('comp.fast')), levelIn, h('span.tiny', t('comp.small')), levelOut),
      h('div.section-title', t('comp.output')),
      h('div.field', h('label', t('file_name')), nameIn),
      h('div.field', h('label', t('save_to')), h('div.input-group', destIn, h('button.btn', { onclick: async () => { const p = await pickPath({ mode: 'dir', start: st.dest }); if (p) { st.dest = p[0]; destIn.value = p[0]; } } }, icon('folder', 'sm')))),
      pwBox,
      h('button.btn.primary', { style: { width: '100%', justifyContent: 'center' }, onclick: go }, icon('archive', 'sm'), t('compress')))
      : h('div.empty', icon('archive'), t('comp.select_hint')), { iconName: 'archive' });
  }

  function extractPanel(e) {
    const st = { dest: ex.path(), password: '' };
    const list = h('div', loading());
    const pw = h('div');
    const destIn = h('input', { type: 'text', value: st.dest, oninput: ev => { st.dest = ev.target.value; } });
    api.get('/api/archive/list', { path: e.path }).then(d => {
      clear(pw, d.encrypted ? h('div.field', h('label', icon('lock', 'sm'), t('password')), h('input', { type: 'password', oninput: ev => { st.password = ev.target.value; } })) : null);
      if (d.aes) list.before(h('pre.code.plain.tiny', d.aes));
      if (d.error && !d.members.length) return clear(list, h('div.guard.confirm', icon('lock'), h('div', t('comp.encrypted_headers'))));
      const tbl = dataTable({ key: 'name', search: d.members.length > 8, columns: [
        { key: 'name', label: t('name'), sort: true, render: m => h('span.mono.small', m.dir ? '📁 ' : '', m.name) },
        { key: 'size', label: t('size'), num: true, sort: true, render: m => m.dir ? '' : fmt.bytes(m.size) },
        { key: 'method', label: t('method'), render: m => m.encrypted ? h('span.badge', { class: m.method === 'AES' ? 'ok' : 'warn' }, icon('lock', 'sm'), m.method || 'enc') : (m.method || '') }], rows: d.members, pageSize: 100 });
      clear(list, h('div.small.muted', `${d.format} · ${t('n_items', { n: d.members.length })}${d.encrypted ? ' · ' + t('encrypted') : ''}`), tbl.el);
    });
    return card(h('span', t('comp.contents'), ': ', e.name), h('div',
      list, pw,
      h('div.field', { style: { marginTop: '10px' } }, h('label', t('extract_to')), h('div.input-group', destIn, h('button.btn', { onclick: async () => { const p = await pickPath({ mode: 'dir', start: st.dest }); if (p) { st.dest = p[0]; destIn.value = p[0]; } } }, icon('folder', 'sm')))),
      h('button.btn.primary', { style: { width: '100%', justifyContent: 'center' }, onclick: () => runAction({ action: 'archive.extract', title: `${t('extract')}: ${e.name}`, iconName: 'archive', submitLabel: t('extract'),
        fixed: { archive: e.path, dest_dir: st.dest, password: st.password || undefined } }).then(r => { if (r && r.status === 'success') ex.refresh(); }) }, icon('download', 'sm'), t('extract'))), { iconName: 'archive' });
  }
  return { refresh: () => ex.refresh() };
}
