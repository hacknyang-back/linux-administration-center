import { api } from '../api.js';
import { t } from '../i18n.js';
import { h, clear, icon, dataTable, pageHead, sourceLine, drawer, kv, loading, card } from '../ui.js';
import { runAction, runBatch } from '../actions.js';

const statusBadge = s => s === 'locked' ? h('span.badge.err', icon('lock', 'sm'), t('u.locked'))
  : s === 'active' ? h('span.badge.ok', t('u.active')) : s === 'no_password' ? h('span.badge.warn', t('u.no_password'))
  : h('span.badge', { title: t('u.status_unknown_tip') }, '—');

export async function render(root, ctx) {
  let data = null;
  const src = h('div');
  const table = dataTable({
    key: 'name', selectable: true, initialSort: 'uid',
    columns: [
      { key: 'name', label: t('username'), sort: true, render: u => h('div', h('div.name', u.name, u.name === (ctx.target ? ctx.target.user : ctx.meta.app_user) ? h('span.badge.accent', { style: { marginLeft: '6px' } }, 'LAC') : null), u.comment ? h('div.sub', u.comment) : null) },
      { key: 'uid', label: 'UID', sort: true, num: true },
      { key: 'primary_group', label: t('primary_group'), sort: true, render: u => h('span.chip.primary', u.primary_group) },
      { key: 'groups', label: t('supp_groups'), render: u => h('div', u.groups.slice(0, 6).map(g => h('span.chip.static', g)), u.groups.length > 6 ? h('span.muted.small', ` +${u.groups.length - 6}`) : null) },
      { key: 'home', label: t('home_dir'), sort: true, render: u => h('span.mono.small', u.home) },
      { key: 'shell', label: t('shell'), sort: true, render: u => h('span.mono.small', { class: u.login ? '' : 'muted' }, u.shell) },
      { key: 'status', label: t('status'), sort: true, render: u => statusBadge(u.status) },
      { key: '', label: '', cls: 'actions', render: u => h('div.row', { style: { gap: '4px', justifyContent: 'flex-end', flexWrap: 'nowrap' } },
        h('button.btn.sm', { onclick: () => editUser(u) }, icon('edit', 'sm'), t('edit')),
        h('button.btn.sm.icon', { title: t('set_password'), onclick: () => setPassword(u) }, icon('key', 'sm')),
        h('button.btn.sm.icon', { title: t('chage'), onclick: () => aging(u) }, icon('clock', 'sm')),
        u.status === 'locked' ? h('button.btn.sm.icon', { title: t('unlock'), onclick: () => lock(u, false) }, icon('unlock', 'sm'))
          : h('button.btn.sm.icon', { title: t('lock'), onclick: () => lock(u, true) }, icon('lock', 'sm')),
        h('button.btn.sm.icon.danger', { title: t('delete'), onclick: () => del(u) }, icon('trash', 'sm'))) },
    ],
    searchKeys: ['name', 'comment', 'home', 'shell', 'primary_group', u => u.groups.join(' ')],
    filters: [{ key: 'kind', options: [{ value: 'regular', label: t('u.regular') }, { value: 'system', label: t('u.system') }, { value: 'all', label: t('all') }],
      test: (u, v) => v === 'system' ? u.system : !u.system }],
    onRow: u => details(u),
    selActions: rows => [
      h('button.btn.sm', { onclick: () => bulkGroup(rows) }, icon('users', 'sm'), t('add_to_group')),
      h('button.btn.sm', { onclick: () => runBatch(t('lock'), rows.map(u => ({ action: 'user.lock', args: { username: u.name }, label: `${t('lock')}: ${u.name}` }))) }, icon('lock', 'sm'), t('lock')),
      h('button.btn.sm', { onclick: () => runBatch(t('unlock'), rows.map(u => ({ action: 'user.unlock', args: { username: u.name }, label: `${t('unlock')}: ${u.name}` }))) }, icon('unlock', 'sm'), t('unlock')),
    ],
  });
  root.append(pageHead('user', t('nav.users'), t('users.desc'), [
    h('button.btn', { onclick: () => load() }, icon('refresh', 'sm'), t('refresh')),
    h('button.btn.primary', { onclick: () => createUser() }, icon('plus', 'sm'), t('create_user'))]),
  h('div.card', table.el), src);

  async function load() {
    data = await api.get('/api/users');
    table.setRows(data.users);
    clear(src, sourceLine(data._source));
    if (ctx.params.q) { table.setQuery(ctx.params.q); ctx.params.q = null; }
  }
  const groupOpts = (exclude = []) => data.groups.filter(g => !exclude.includes(g)).map(g => ({ value: g, label: g }));
  const shellOpts = () => data.shells.map(s => ({ value: s, label: s }));

  function createUser() {
    runAction({ action: 'user.create', title: t('create_user'), iconName: 'user', submitLabel: t('create'),
      fields: [
        { name: 'username', label: t('username'), required: true, placeholder: 'alice' },
        { name: 'comment', label: t('full_name'), placeholder: 'Alice Kim' },
        { name: 'password', label: t('password'), type: 'password', help: t('pw_stdin_help') },
        { name: 'shell', label: t('shell'), type: 'select', options: shellOpts(), default: '/bin/bash' },
        { name: 'create_home', label: t('create_home'), type: 'checkbox', default: true },
        { name: 'system', label: t('system_account'), type: 'checkbox', default: false },
        { name: 'uid', label: 'UID', type: 'number', placeholder: t('auto') },
        { name: 'primary_group', label: t('primary_group'), type: 'select', options: [{ value: '', label: t('same_name_group') }, ...groupOpts()] },
        { name: 'home', label: t('home_dir'), placeholder: t('auto') + ' (/home/USER)' },
        { name: 'groups', label: t('supp_groups'), type: 'multi', options: groupOpts() },
      ] });
  }
  function editUser(u) {
    runAction({ action: 'user.modify', title: `${t('edit_user')}: ${u.name}`, iconName: 'edit', submitLabel: t('save'),
      fixed: { username: u.name },
      values: { comment: u.comment, shell: u.shell, home: u.home, uid: u.uid, primary_group: u.primary_group, groups: u.groups, move_home: true },
      toArgs: v => ({ comment: v.comment ?? '', shell: v.shell, home: v.home, move_home: v.move_home, uid: v.uid,
        primary_group: v.primary_group, groups: v.groups }),
      fields: [
        { name: 'comment', label: t('full_name') },
        { name: 'shell', label: t('shell'), type: 'select', options: shellOpts() },
        { name: 'uid', label: 'UID', type: 'number' },
        { name: 'primary_group', label: t('primary_group'), type: 'select', options: groupOpts() },
        { name: 'home', label: t('home_dir') },
        { name: 'move_home', label: t('move_home'), type: 'checkbox' },
        { name: 'groups', label: t('supp_groups'), type: 'multi', help: t('supp_groups_help'), options: groupOpts([u.primary_group]) },
      ] });
  }
  function setPassword(u) {
    runAction({ action: 'user.password', title: `${t('set_password')}: ${u.name}`, iconName: 'key', fixed: { username: u.name }, submitLabel: t('save'),
      intro: t('pw_stdin_help'),
      fields: [{ name: 'password', label: t('new_password'), type: 'password', required: true, full: true }] });
  }
  const aging = u => runAction({ action: 'user.chage', title: `${t('chage')}: ${u.name}`, iconName: 'clock', fixed: { username: u.name }, intro: t('chage_intro'),
    values: { max_days: '', min_days: '', warn_days: '', inactive_days: '', expire: '' },
    fields: [{ name: 'max_days', label: t('chage_max'), type: 'number' }, { name: 'min_days', label: t('chage_min'), type: 'number' },
      { name: 'warn_days', label: t('chage_warn'), type: 'number' }, { name: 'inactive_days', label: t('chage_inactive'), type: 'number' },
      { name: 'expire', label: t('chage_expire'), help: 'YYYY-MM-DD · -1 = never', full: true }] }).then(() => load());
  const lock = (u, on) => runAction({ action: on ? 'user.lock' : 'user.unlock', title: `${t(on ? 'lock' : 'unlock')}: ${u.name}`, iconName: on ? 'lock' : 'unlock',
    fixed: { username: u.name }, submitLabel: t(on ? 'lock' : 'unlock'), intro: t(on ? 'lock_intro' : 'unlock_intro') });
  const del = u => runAction({ action: 'user.delete', title: `${t('delete_user')}: ${u.name}`, iconName: 'trash', fixed: { username: u.name },
    submitLabel: t('delete'), fields: [{ name: 'remove_home', label: t('remove_home'), type: 'checkbox', default: false, full: true }] });
  function bulkGroup(rows) {
    runAction({ action: 'group.add_member', title: t('add_to_group'), iconName: 'users', fixed: { username: rows[0].name },
      intro: rows.length > 1 ? t('bulk_group_intro', { n: rows.length }) : null,
      fields: [{ name: 'group', label: t('group'), type: 'select', options: [{ value: '', label: '—' }, ...groupOpts()], full: true }] })
      .then(r => {
        if (r && r.status === 'success' && rows.length > 1) {
          const g = r.args.group;
          runBatch(t('add_to_group'), rows.slice(1).map(u => ({ action: 'group.add_member', args: { group: g, username: u.name }, label: `${u.name} → ${g}` })));
        }
      });
  }
  const sudoGrant = (u, scope) => runAction({ action: 'sudo.grant', title: `${t('su.grant')}: ${u.name}`, iconName: 'shield', fixed: { user: u.name },
    values: { scope, commands: '/usr/bin/systemctl', nopasswd: false }, intro: h('span.muted.small', t('su.intro')),
    fields: [{ name: 'scope', label: t('su.scope'), type: 'select', options: [{ value: 'commands', label: t('su.scope_cmds') }, { value: 'all', label: t('su.scope_all') }] },
      { name: 'commands', label: t('su.commands'), full: true, help: '/usr/bin/systemctl, /usr/bin/journalctl' }, { name: 'nopasswd', label: t('su.nopasswd'), type: 'checkbox' }] });
  function sudoBox(u, d) {
    const box = h('div', loading());
    api.get(`/api/users/${encodeURIComponent(u.name)}/sudo`).then(s => clear(box,
      s.status !== 'success' ? h('div.muted.small', s.message || s.status) : h('pre.mono.small', { style: { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', margin: 0 } }, s.output || '—'),
      h('div.row', { style: { gap: '6px', marginTop: '8px', flexWrap: 'wrap' } },
        s.lac_file ? h('span.badge.info', s.path) : null,
        h('button.btn.sm', { onclick: () => { d.close(); sudoGrant(u, 'commands'); } }, icon('plus', 'sm'), t('su.grant')),
        s.lac_file ? h('button.btn.sm.danger', { onclick: () => { d.close(); runAction({ action: 'sudo.revoke', title: `${t('su.revoke')}: ${u.name}`, iconName: 'trash', fixed: { user: u.name } }); } }, icon('trash', 'sm'), t('su.revoke')) : null))).catch(e => clear(box, h('div.muted.small', String(e.message || e))));
    return box;
  }
  function keysBox(u, d) {
    const box = h('div', loading());
    const add = () => { d.close(); runAction({ action: 'sshkey.add', title: `${t('sk.add')}: ${u.name}`, iconName: 'key', fixed: { user: u.name },
      intro: h('span.muted.small', t('sk.intro')), fields: [{ name: 'key', label: t('sk.key'), type: 'textarea', rows: 4, required: true, placeholder: 'ssh-ed25519 AAAA… user@host' }] }); };
    api.get(`/api/users/${encodeURIComponent(u.name)}/keys`).then(s => clear(box,
      s.status !== 'success' ? h('div.muted.small', s.message || s.status)
        : !s.keys.length ? h('div.muted.small', s.exists ? t('sk.none') : t('sk.nofile'))
        : h('div.stack', { style: { gap: '6px' } }, s.keys.map(k => h('div.row', { style: { gap: '6px', flexWrap: 'wrap', alignItems: 'center' } },
            h('span.badge', k.type.replace('ssh-', '')), h('code.small', { style: { overflowWrap: 'anywhere' } }, k.fingerprint), k.comment ? h('span.muted.small', k.comment) : null,
            k.options ? h('span.badge.warn', { title: k.options }, t('sk.options')) : null,
            k.lac ? h('button.btn.sm.danger', { title: t('delete'), onclick: () => { d.close(); runAction({ action: 'sshkey.remove', title: `${t('sk.remove')}: ${u.name}`, iconName: 'trash', fixed: { user: u.name, fingerprint: k.fingerprint } }); } }, icon('trash', 'sm'))
              : h('span.badge', { title: t('sk.hand_tip') }, t('sk.hand'))))),
      h('div.row', { style: { marginTop: '8px' } }, h('button.btn.sm', { onclick: add }, icon('plus', 'sm'), t('sk.add'))))).catch(e => clear(box, h('div.muted.small', String(e.message || e))));
    return box;
  }
  function details(u) {
    const memberBox = h('div');
    const d = drawer({ title: u.name, iconName: 'user', body: h('div',
      kv([[t('username'), u.name], [t('full_name'), u.comment], ['UID', u.uid], ['GID', `${u.gid} (${u.primary_group})`], [t('home_dir'), h('span.mono', u.home)],
        [t('shell'), h('span.mono', u.shell)], [t('status'), statusBadge(u.status)], [t('type'), u.system ? t('u.system') : t('u.regular')]]),
      h('div.section-title', icon('users', 'sm'), t('group_membership')),
      memberBox,
      h('div.section-title', icon('key', 'sm'), t('sk.title')),
      keysBox(u, { close: () => d.close() }),
      h('div.section-title', icon('shield', 'sm'), t('su.title')),
      u.uid === 0 ? h('div.muted.small', 'root') : sudoBox(u, { close: () => d.close() }),
      h('div.section-title', icon('terminal', 'sm'), t('check_with_cli')),
      ...[`getent passwd ${u.name}`, `id ${u.name}`, `sudo passwd -S ${u.name}`, `sudo -l -U ${u.name}`, `sudo ssh-keygen -lf ~${u.name}/.ssh/authorized_keys`].map(c => h('div.cmd', h('span.prompt.mono', '$'), h('code', c)))),
      foot: [h('button.btn', { onclick: () => { d.close(); editUser(u); } }, icon('edit', 'sm'), t('edit')),
        h('button.btn', { onclick: () => { d.close(); setPassword(u); } }, icon('key', 'sm'), t('set_password')),
        h('button.btn.danger', { onclick: () => { d.close(); del(u); } }, icon('trash', 'sm'), t('delete'))] });
    const sel = h('select', h('option', { value: '' }, t('choose_group')), groupOpts([u.primary_group, ...u.groups]).map(o => h('option', { value: o.value }, o.label)));
    clear(memberBox,
      h('div', h('span.chip.primary', { title: t('primary_tip') }, icon('key', 'sm'), u.primary_group, ' (', t('primary'), ')'),
        u.groups.map(g => h('span.chip', g, h('button', { title: t('remove_from_group'), onclick: async () => {
          const r = await runAction({ action: 'group.remove_member', title: `${t('remove_from_group')}: ${u.name} ⟵ ${g}`, iconName: 'users', fixed: { group: g, username: u.name }, submitLabel: t('remove') });
          if (r && r.status === 'success') { d.close(); }
        } }, icon('x', 'sm'))))),
      h('div.row', { style: { marginTop: '10px' } }, sel, h('button.btn.sm', { onclick: async () => {
        if (!sel.value) return;
        const r = await runAction({ action: 'group.add_member', title: `${t('add_to_group')}: ${u.name} → ${sel.value}`, iconName: 'users', fixed: { group: sel.value, username: u.name }, submitLabel: t('add') });
        if (r && r.status === 'success') d.close();
      } }, icon('plus', 'sm'), t('add_to_group'))));
  }
  root.append(loading());
  await load();
  root.querySelector('.loading')?.remove();
  if (ctx.params.new) createUser();
  return { refresh: load };
}
