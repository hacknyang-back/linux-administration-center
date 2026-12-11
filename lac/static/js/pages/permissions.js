import { api } from '../api.js';
import { t } from '../i18n.js';
import { h, clear, icon, pageHead, prompt, card, kv, fmt, loading } from '../ui.js';
import { runAction, runBatch } from '../actions.js';
import { explorer, fileIcon, permText } from '../files.js';

export function symbolic(mode, type = '-') {
  const b = n => (mode >> n) & 1;
  const x = (bit, special, s, S) => special ? (bit ? s : S) : (bit ? 'x' : '-');
  return type + (b(8) ? 'r' : '-') + (b(7) ? 'w' : '-') + x(b(6), b(11), 's', 'S')
    + (b(5) ? 'r' : '-') + (b(4) ? 'w' : '-') + x(b(3), b(10), 's', 'S')
    + (b(2) ? 'r' : '-') + (b(1) ? 'w' : '-') + x(b(0), b(9), 't', 'T');
}

export async function render(root, ctx) {
  const panel = h('div.stack');
  let accounts = null;
  api.get('/api/groups').then(d => { accounts = d; });
  const ex = explorer({ path: ctx.params.path || '', multiple: true, onSelect: sel => showPanel(sel),
    toolbar: x => [
      h('button.btn.sm', { onclick: () => create(x, 'file.mkdir') }, icon('folderplus', 'sm'), h('span.hide-sm', t('new_folder'))),
      h('button.btn.sm', { onclick: () => create(x, 'file.touch') }, icon('fileplus', 'sm'), h('span.hide-sm', t('new_file')))] });
  root.append(pageHead('key', t('nav.permissions'), t('perm.desc')), h('div.grid.side', ex.el, panel));
  showPanel([]);

  async function create(x, action) {
    const name = await prompt(action === 'file.mkdir' ? t('new_folder') : t('new_file'), t('name'), { placeholder: action === 'file.mkdir' ? 'new-folder' : 'new-file.txt' });
    if (!name) return;
    const r = await runAction({ action, title: action === 'file.mkdir' ? t('new_folder') : t('new_file'), iconName: action === 'file.mkdir' ? 'folderplus' : 'fileplus',
      fixed: { path: (x.path() === '/' ? '' : x.path()) + '/' + name }, submitLabel: t('create') });
    if (r && r.status === 'success') x.refresh();
  }

  async function showPanel(sel) {
    if (!sel.length) {
      const d = ex.data();
      clear(panel, card(t('perm.howto'), h('div.small', h('p', { style: { marginTop: 0 } }, t('perm.howto_text')),
        h('table.rwx', h('tr', h('th', ''), h('th', 'r = 4'), h('th', 'w = 2'), h('th', 'x = 1')),
          h('tr', h('td', t('perm.file')), h('td', t('perm.read_file')), h('td', t('perm.write_file')), h('td', t('perm.exec_file'))),
          h('tr', h('td', t('perm.dir')), h('td', t('perm.read_dir')), h('td', t('perm.write_dir')), h('td', t('perm.exec_dir')))),
        h('p', t('perm.special_text')))), d && d.self ? card(t('this_folder'), selfInfo(d.self)) : null);
      return;
    }
    if (sel.length > 1) return clear(panel, bulkPanel(sel));
    const e = sel[0];
    clear(panel, loading());
    let det = e;
    try { det = await api.get('/api/files/detail', { path: e.path }); } catch { /* keep listing info */ }
    clear(panel, singlePanel(det));
  }

  function selfInfo(s) {
    return h('div.small', h('div.row', permText(s.mode_symbolic), h('span.mono', s.mode_octal), h('span', `${s.owner}:${s.group}`)),
      h('div.access', h('div', icon(s.readable ? 'check' : 'x', 'sm ' + (s.readable ? 'yes' : 'no')), t('can_read')),
        h('div', icon(s.writable ? 'check' : 'x', 'sm ' + (s.writable ? 'yes' : 'no')), t('can_create_here'))));
  }

  function singlePanel(e) {
    const isDir = e.type === 'dir';
    let mode = parseInt(e.mode_octal, 8);
    const oct = h('span.oct'), sym = h('span.sym');
    const manual = h('input', { type: 'text', style: { width: '130px' }, placeholder: '0755 / u+x', title: t('perm.manual_tip') });
    const recursive = h('input', { type: 'checkbox' });
    const boxes = [];
    const bit = n => { const c = h('input', { type: 'checkbox', checked: !!((mode >> n) & 1), onchange: ev => { mode = ev.target.checked ? mode | (1 << n) : mode & ~(1 << n); upd(); } }); boxes.push([n, c]); return c; };
    const grid = h('table.rwx', h('tr', h('th', ''), h('th', t('perm.read') + ' (r)'), h('th', t('perm.write') + ' (w)'), h('th', t('perm.exec') + ' (x)')),
      [['owner', 6], ['group', 3], ['others', 0]].map(([who, base]) => h('tr', h('td', t('perm.' + who)), h('td', bit(base + 2)), h('td', bit(base + 1)), h('td', bit(base)))),
      h('tr', h('td', t('perm.special')), h('td', h('label.row', { style: { justifyContent: 'center', gap: '4px' } }, bit(11), 'SetUID')),
        h('td', h('label.row', { style: { justifyContent: 'center', gap: '4px' } }, bit(10), 'SetGID')), h('td', h('label.row', { style: { justifyContent: 'center', gap: '4px' } }, bit(9), 'Sticky'))));
    function upd() {
      const o = (mode & 0o7777).toString(8).padStart(4, '0');
      oct.textContent = o; sym.textContent = symbolic(mode, isDir ? 'd' : e.type === 'link' ? 'l' : '-');
      boxes.forEach(([n, c]) => { c.checked = !!((mode >> n) & 1); });
      manual.value = '';
    }
    upd();
    const ownerSel = h('select'), groupSel = h('select');
    const fill = () => {
      if (!accounts) return setTimeout(fill, 200);
      clear(ownerSel, accounts.users.map(u => h('option', { value: u.name, selected: u.name === e.owner }, u.name)));
      clear(groupSel, accounts.groups.map(g => h('option', { value: g.name, selected: g.name === e.group }, g.name)));
    };
    fill();
    const how = e.reasons && e.reasons.includes('protected') ? h('span.badge.err', icon('lock', 'sm'), t('perm.protected'))
      : e.change_direct ? h('span.badge.ok', t('perm.direct')) : h('span.badge.warn', icon('shield', 'sm'), t('perm.via_helper'));
    const applyMode = () => runAction({ action: 'file.chmod', title: `chmod: ${e.name}`, iconName: 'key', submitLabel: t('apply'),
      fixed: { path: e.path, mode: manual.value.trim() || oct.textContent, recursive: isDir && recursive.checked } });
    const applyOwner = () => {
      if (ownerSel.value === e.owner) return runAction({ action: 'file.chgrp', title: `chgrp: ${e.name}`, iconName: 'users', submitLabel: t('apply'),
        fixed: { path: e.path, group: groupSel.value, recursive: isDir && recursive.checked } });
      return runAction({ action: 'file.chown', title: `chown: ${e.name}`, iconName: 'user', submitLabel: t('apply'),
        fixed: { path: e.path, owner: ownerSel.value, group: groupSel.value, recursive: isDir && recursive.checked } });
    };
    return h('div.stack',
      card(h('span.fname', fileIcon(e), h('span', e.name)), h('div',
        h('div.mono.small.muted', { style: { wordBreak: 'break-all' } }, e.path),
        h('div.access',
          h('div', icon(e.readable ? 'check' : 'x', 'sm ' + (e.readable ? 'yes' : 'no')), t('can_read')),
          h('div', icon(e.writable ? 'check' : 'x', 'sm ' + (e.writable ? 'yes' : 'no')), t('can_write')),
          h('div', { style: { gridColumn: '1 / -1' } }, t('perm.change_how'), ': ', how)),
        e.file_type ? h('div.small.muted', e.file_type) : null)),
      card(t('perm.mode'), h('div',
        h('div.mode-display', oct, sym),
        grid,
        h('div.row', manual, isDir ? h('label.row.small', { style: { gap: '5px' } }, recursive, t('recursive')) : null, h('div', { style: { flex: 1 } }),
          h('button.btn.primary', { onclick: applyMode }, icon('check', 'sm'), 'chmod')),
        h('div.tiny.muted', { style: { marginTop: '6px' } }, t('perm.manual_tip'))), { iconName: 'key' }),
      card(t('perm.ownership'), h('div',
        h('div.form-grid', h('div.field', h('label', t('owner')), ownerSel), h('div.field', h('label', t('group')), groupSel)),
        h('div.row', h('span.small.muted', { style: { flex: 1 } }, t('perm.owner_help')), h('button.btn.primary', { onclick: applyOwner }, icon('check', 'sm'), 'chown / chgrp'))), { iconName: 'user' }),
      e.acl_entries ? aclCard(e, isDir) : null,
      card(t('details'), h('div',
        h('pre.code.plain.small', e.ls_output || ''),
        e.stat_output ? h('details', h('summary.small', 'stat'), h('pre.code.plain', e.stat_output)) : null,
        e.acl ? h('details', h('summary.small', 'getfacl'), h('pre.code.plain', e.acl)) : null,
        h('div.row', { style: { marginTop: '10px' } },
          h('button.btn.sm', { onclick: async () => {
            const n = await prompt(t('rename'), t('new_name'), { value: e.name });
            if (n && n !== e.name) { const r = await runAction({ action: 'file.rename', title: `${t('rename')}: ${e.name}`, iconName: 'edit', fixed: { path: e.path, target: e.path.replace(/[^/]+$/, n) }, submitLabel: t('rename') }); if (r && r.status === 'success') ex.refresh(); }
          } }, icon('edit', 'sm'), t('rename')),
          h('button.btn.sm.danger', { onclick: async () => { const r = await runAction({ action: 'file.delete', title: `${t('delete')}: ${e.name}`, iconName: 'trash', fixed: { path: e.path }, submitLabel: t('delete') }); if (r && r.status === 'success') ex.refresh(); } },
            icon('trash', 'sm'), t('delete')))), { iconName: 'info' }));
  }

  function aclCard(e, isDir) {
    const rows = e.acl_entries, named = rows.filter(r => r.name), hasExt = named.length || rows.some(r => r.tag === 'mask') || rows.some(r => r.scope === 'default');
    const label = r => (r.scope === 'default' ? 'default:' : '') + `${r.tag}:${r.name}`;
    const who = r => r.tag === 'user' ? (r.name || `${e.owner} (${t('owner')})`) : r.tag === 'group' ? (r.name || `${e.group} (${t('group')})`) : r.tag === 'mask' ? 'mask' : t('acl.other');
    const add = () => runAction({ action: 'acl.set', title: `setfacl -m: ${e.name}`, iconName: 'key', fixed: { path: e.path },
      values: { tag: 'user', name: '', perms: 'rx', default: false },
      fields: [{ name: 'tag', label: t('acl.tag'), type: 'select', options: ['user', 'group', 'mask', 'other'].map(x => ({ value: x, label: x })) },
        { name: 'name', label: t('acl.name') }, { name: 'perms', label: t('acl.perms') }, ...(isDir ? [{ name: 'default', label: t('acl.default'), type: 'checkbox' }] : [])] });
    const table = scope => { const list = rows.filter(r => r.scope === scope); if (!list.length) return null;
      return h('div', h('div.vol-h', scope === 'default' ? t('acl.defaults') : t('acl.access')), h('table.acl', h('tbody', list.map(r => h('tr', { class: r.effective !== r.perms ? 'masked' : '' },
        h('td.mono', label(r)), h('td', who(r)), h('td.mono', r.perms), h('td.mono', r.effective !== r.perms ? h('span.badge.warn', `${t('acl.effective')} ${r.effective}`) : ''),
        h('td', r.name ? h('button.btn.sm', { onclick: () => runAction({ action: 'acl.remove', title: `setfacl -x ${label(r)}`, iconName: 'x',
          fixed: { path: e.path, tag: r.tag, name: r.name, default: r.scope === 'default' } }) }, t('acl.remove')) : ''))))));
    };
    return card('ACL', h('div.stack', { style: { gap: '8px' } }, h('p.tiny.muted', t('acl.help')),
      hasExt ? null : h('div.small.muted', t('acl.none')), table('access'), table('default')),
      { iconName: 'shield', actions: [h('button.btn.sm.primary', { onclick: add }, icon('plus', 'sm'), t('acl.add')),
        hasExt ? h('button.btn.sm', { onclick: () => runAction({ action: 'acl.clear', title: `setfacl -b: ${e.name}`, iconName: 'x', fixed: { path: e.path } }) }, t('acl.clear')) : null] });
  }

  function bulkPanel(sel) {
    const mode = h('input', { type: 'text', placeholder: '0644', style: { width: '120px' } });
    const owner = h('input', { type: 'text', placeholder: 'user', style: { width: '120px' } });
    const group = h('input', { type: 'text', placeholder: 'group', style: { width: '120px' } });
    return h('div.stack', card(t('n_selected', { n: sel.length }), h('div',
      h('div.small', sel.slice(0, 12).map(e => h('div.fname', fileIcon(e), h('span', e.name), h('span.muted.mono.tiny', e.mode_octal)))),
      h('div.section-title', 'chmod'), h('div.row', mode, h('button.btn', { onclick: () => mode.value && runBatch('chmod ' + mode.value, sel.map(e => ({ action: 'file.chmod', args: { path: e.path, mode: mode.value.trim() }, label: `chmod ${mode.value} ${e.name}` }))).then(() => ex.refresh()) }, t('apply'))),
      h('div.section-title', 'chown'), h('div.row', owner, ':', group, h('button.btn', { onclick: () => (owner.value || group.value) && runBatch('chown', sel.map(e => owner.value
        ? { action: 'file.chown', args: { path: e.path, owner: owner.value.trim(), group: group.value.trim() || undefined }, label: `chown ${owner.value}${group.value ? ':' + group.value : ''} ${e.name}` }
        : { action: 'file.chgrp', args: { path: e.path, group: group.value.trim() }, label: `chgrp ${group.value} ${e.name}` })).then(() => ex.refresh()) }, t('apply'))),
      h('p.tiny.muted', t('bulk_note'))), { iconName: 'layers' }));
  }
  return { refresh: () => ex.refresh() };
}
