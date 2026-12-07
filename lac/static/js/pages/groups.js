import { api } from '../api.js';
import { t } from '../i18n.js';
import { h, clear, icon, dataTable, pageHead, sourceLine, drawer, kv, loading } from '../ui.js';
import { runAction, runBatch } from '../actions.js';

export async function render(root, ctx) {
  let data = null;
  const src = h('div');
  const table = dataTable({
    key: 'name', selectable: true, initialSort: 'gid',
    columns: [
      { key: 'name', label: t('group'), sort: true, render: g => h('div.name', g.name, ['sudo', 'adm', 'root', 'shadow', 'disk', 'lxd', 'docker'].includes(g.name) ? h('span.badge.warn', { style: { marginLeft: '6px' } }, t('privileged')) : null) },
      { key: 'gid', label: 'GID', sort: true, num: true },
      { key: 'all_members', label: t('members'), sort: g => g.all_members.length, render: g => h('div',
        g.primary_members.map(m => h('span.chip.primary', { title: t('primary_member_tip') }, icon('key', 'sm'), m)),
        g.members.filter(m => !g.primary_members.includes(m)).map(m => h('span.chip.static', m)),
        !g.all_members.length ? h('span.muted.small', t('no_members')) : null) },
      { key: 'system', label: t('type'), sort: true, render: g => h('span.badge', { class: g.system ? '' : 'accent' }, g.system ? t('u.system') : t('u.regular')) },
      { key: '', label: '', cls: 'actions', render: g => h('div.row', { style: { gap: '4px', justifyContent: 'flex-end', flexWrap: 'nowrap' } },
        h('button.btn.sm', { onclick: () => details(g) }, icon('users', 'sm'), t('members')),
        h('button.btn.sm.icon', { title: t('edit'), onclick: () => edit(g) }, icon('edit', 'sm')),
        h('button.btn.sm.icon.danger', { title: t('delete'), onclick: () => del(g) }, icon('trash', 'sm'))) },
    ],
    searchKeys: ['name', 'gid', g => g.all_members.join(' ')],
    filters: [{ key: 'kind', options: [{ value: 'regular', label: t('u.regular') }, { value: 'system', label: t('u.system') }, { value: 'all', label: t('all') }],
      test: (g, v) => v === 'system' ? g.system : !g.system }],
    onRow: g => details(g),
    selActions: rows => [h('button.btn.sm', { onclick: () => bulkAdd(rows) }, icon('user', 'sm'), t('add_user_to_selected'))],
  });
  root.append(pageHead('users', t('nav.groups'), t('groups.desc'), [
    h('button.btn', { onclick: () => load() }, icon('refresh', 'sm'), t('refresh')),
    h('button.btn.primary', { onclick: () => create() }, icon('plus', 'sm'), t('create_group'))]),
  h('div.card', table.el),
  h('div.card', { style: { marginTop: '14px' } }, h('div.card-body.small', icon('info', 'sm'), ' ', t('primary_group_explain'))), src);

  async function load() {
    data = await api.get('/api/groups');
    table.setRows(data.groups);
    clear(src, sourceLine(data._source));
    if (ctx.params.q) { table.setQuery(ctx.params.q); ctx.params.q = null; }
  }
  const userOpts = (exclude = []) => data.users.filter(u => !exclude.includes(u.name)).map(u => ({ value: u.name, label: u.name, hint: u.uid >= 1000 && u.uid < 60000 ? '' : `uid ${u.uid}` }));

  const create = () => runAction({ action: 'group.create', title: t('create_group'), iconName: 'users', submitLabel: t('create'),
    fields: [{ name: 'group', label: t('group_name'), required: true, placeholder: 'developers' },
      { name: 'gid', label: 'GID', type: 'number', placeholder: t('auto') },
      { name: 'system', label: t('system_group'), type: 'checkbox' },
      { name: 'members', label: t('initial_members'), type: 'multi', options: userOpts().sort((a, b) => (a.hint ? 1 : 0) - (b.hint ? 1 : 0)) }] });
  const edit = g => runAction({ action: 'group.modify', title: `${t('edit_group')}: ${g.name}`, iconName: 'edit', fixed: { group: g.name }, submitLabel: t('save'),
    values: { gid: g.gid, new_name: '' },
    fields: [{ name: 'new_name', label: t('new_name'), placeholder: g.name }, { name: 'gid', label: 'GID', type: 'number' }] });
  const del = g => runAction({ action: 'group.delete', title: `${t('delete_group')}: ${g.name}`, iconName: 'trash', fixed: { group: g.name }, submitLabel: t('delete') });
  function bulkAdd(rows) {
    runAction({ action: 'group.add_member', title: t('add_user_to_selected'), iconName: 'user', fixed: { group: rows[0].name },
      intro: rows.length > 1 ? t('bulk_user_intro', { n: rows.length }) : null,
      fields: [{ name: 'username', label: t('username'), type: 'select', options: [{ value: '', label: '—' }, ...userOpts()], full: true }] })
      .then(r => {
        if (r && r.status === 'success' && rows.length > 1) runBatch(t('add_user_to_selected'), rows.slice(1).map(g => ({ action: 'group.add_member', args: { group: g.name, username: r.args.username }, label: `${r.args.username} → ${g.name}` })));
      });
  }
  function details(g) {
    const sel = h('select', h('option', { value: '' }, t('choose_user')), userOpts(g.all_members).map(o => h('option', { value: o.value }, o.label + (o.hint ? ` (${o.hint})` : ''))));
    const d = drawer({ title: g.name, iconName: 'users', body: h('div',
      kv([[t('group'), g.name], ['GID', g.gid], [t('type'), g.system ? t('u.system') : t('u.regular')]]),
      h('div.section-title', icon('key', 'sm'), t('primary_members')),
      h('p.small.muted', t('primary_member_tip')),
      g.primary_members.length ? g.primary_members.map(m => h('span.chip.primary', m)) : h('span.muted.small', t('none')),
      h('div.section-title', icon('users', 'sm'), t('supp_members')),
      g.members.length ? g.members.map(m => h('span.chip', m, h('button', { title: t('remove'), onclick: async () => {
        const r = await runAction({ action: 'group.remove_member', title: `${t('remove_from_group')}: ${m} ⟵ ${g.name}`, iconName: 'users', fixed: { group: g.name, username: m }, submitLabel: t('remove') });
        if (r && r.status === 'success') d.close();
      } }, icon('x', 'sm')))) : h('span.muted.small', t('none')),
      h('div.row', { style: { marginTop: '12px' } }, sel, h('button.btn.sm.primary', { onclick: async () => {
        if (!sel.value) return;
        const r = await runAction({ action: 'group.add_member', title: `${t('add_member')}: ${sel.value} → ${g.name}`, iconName: 'users', fixed: { group: g.name, username: sel.value }, submitLabel: t('add') });
        if (r && r.status === 'success') d.close();
      } }, icon('plus', 'sm'), t('add_member'))),
      h('div.section-title', icon('arrowright', 'sm'), t('change_primary_group')),
      h('p.small.muted', t('change_primary_help')),
      h('button.btn.sm', { onclick: () => { d.close(); setPrimary(g); } }, icon('key', 'sm'), t('make_primary_for')),
      h('div.section-title', icon('terminal', 'sm'), t('check_with_cli')),
      ...[`getent group ${g.name}`, `awk -F: '$4 == ${g.gid} {print $1}' /etc/passwd   # ${t('primary_members')}`].map(c => h('div.cmd', h('span.prompt.mono', '$'), h('code', c)))) });
  }
  const setPrimary = g => runAction({ action: 'user.set_primary_group', title: `${t('change_primary_group')} → ${g.name}`, iconName: 'key', fixed: { group: g.name }, submitLabel: t('apply'),
    fields: [{ name: 'username', label: t('username'), type: 'select', options: [{ value: '', label: '—' }, ...userOpts(g.primary_members)], full: true }] });

  root.append(loading());
  await load();
  root.querySelector('.loading')?.remove();
  return { refresh: load };
}
