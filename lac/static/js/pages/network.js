import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, card, pageHead, sourceLine, dataTable, tabs, loading, kv } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'net.desc': ['Interfaces, routes and DNS from ip/nmcli/resolvectl. Ubuntu Desktop renders netplan to NetworkManager, so LAC edits NetworkManager profiles with nmcli. Risky changes roll back automatically unless you confirm.',
    'ip/nmcli/resolvectl 로 인터페이스, 경로, DNS 를 보여줍니다. Ubuntu Desktop 은 netplan 을 NetworkManager 로 렌더링하므로 LAC 는 nmcli 로 프로필을 편집합니다. 위험한 변경은 확인하지 않으면 자동 롤백됩니다.'],
  'net.interfaces': ['Interfaces', '인터페이스'], 'net.routes': ['Routes', '라우팅'], 'net.dns': ['DNS', 'DNS'], 'net.profiles': ['Connection profiles', '연결 프로필'],
  'net.default_route': ['default route', '기본 경로'], 'net.mac': ['MAC', 'MAC'], 'net.mtu': ['MTU', 'MTU'], 'net.state': ['State', '상태'],
  'net.edit': ['Edit IPv4 settings', 'IPv4 설정 편집'], 'net.method': ['Method', '방식'], 'net.dhcp': ['DHCP (automatic)', 'DHCP (자동)'], 'net.static': ['Static (manual)', '고정 (수동)'],
  'net.addresses': ['Addresses (CIDR, comma separated)', '주소 (CIDR, 쉼표 구분)'], 'net.gateway': ['Gateway', '게이트웨이'], 'net.dns_servers': ['DNS servers', 'DNS 서버'],
  'net.autoconnect': ['Connect automatically', '자동 연결'], 'net.apply_now': ['Apply now (nmcli connection up)', '지금 적용 (nmcli connection up)'],
  'net.add_dummy': ['Add test profile', '테스트 프로필 추가'], 'net.up': ['Activate', '활성화'], 'net.down': ['Deactivate', '비활성화'],
  'net.rollback_note': ['After applying, you have {s} seconds to confirm. Without confirmation the previous settings are restored automatically (like netplan try).',
    '적용 후 {s}초 안에 확인해야 합니다. 확인하지 않으면 이전 설정이 자동 복원됩니다 (netplan try 원리).'],
  'net.dummy_intro': ['A dummy interface is a safe virtual NIC for practice: it carries no traffic and cannot disconnect this machine.', 'dummy 인터페이스는 연습용 가상 NIC 로, 트래픽이 없어 이 컴퓨터의 연결을 끊지 않습니다.'],
  'net.netplan': ['netplan files', 'netplan 파일'], 'net.read_netplan': ['Read netplan (root)', 'netplan 읽기 (root)'], 'net.runtime': ['Runtime (kernel)', '현재 적용값 (커널)'], 'net.saved': ['Saved profile', '저장된 프로필'],
  'net.manager': ['Managed by', '관리 도구'], 'net.mtu_unsupported': ['MTU is not configurable for this connection type', '이 연결 유형은 MTU 를 설정할 수 없습니다'],
  'net.ifname': ['Interface name', '인터페이스 이름'], 'net.conn_type': ['Connection type', '연결 유형'], 'net.profile_name': ['Profile name', '프로필 이름'],
});

export async function render(root, ctx) {
  const body = h('div');
  let data = null, tab = 'interfaces';
  const tb = tabs([{ id: 'interfaces', label: t('net.interfaces'), icon: 'cable' }, { id: 'profiles', label: t('net.profiles'), icon: 'layers' },
    { id: 'routes', label: t('net.routes'), icon: 'arrowright' }, { id: 'dns', label: t('net.dns'), icon: 'globe' }], id => { tab = id; draw(); });
  root.append(pageHead('network', t('nav.network'), t('net.desc'), [
    h('button.btn', { onclick: load }, icon('refresh', 'sm'), t('refresh')),
    h('button.btn.primary', { onclick: addDummy }, icon('plus', 'sm'), t('net.add_dummy'))]), tb, body);

  async function load() { data = await api.get('/api/network'); draw(); }
  const connOf = dev => data.connections.find(c => c.device === dev && c.active);

  function draw() {
    if (!data) return clear(body, loading());
    const defaults = new Set(data.default_devices);
    if (tab === 'interfaces') {
      clear(body, h('div.grid.c3', data.interfaces.map(i => {
        const c = connOf(i.name);
        return h('div.card', h('div.card-head', h('h3', icon(i.name === 'lo' ? 'server' : i.link_type === 'ether' ? 'cable' : 'network', 'sm'), i.name),
          h('div.actions', defaults.has(i.name) ? h('span.badge.accent', t('net.default_route')) : null,
            h('span.badge', { class: i.state === 'UP' ? 'ok' : i.state === 'DOWN' ? 'err' : '' }, i.state))),
          h('div.card-body', kv([['IPv4', i.ipv4.length ? h('div.mono.small', i.ipv4.map(a => h('div', a, i.dynamic ? h('span.badge.info', { style: { marginLeft: '6px' } }, 'DHCP') : null))) : '—'],
            ['IPv6', i.ipv6.length ? h('div.mono.tiny', i.ipv6.map(a => h('div', a))) : '—'], [t('net.mac'), h('span.mono.small', i.mac || '—')], [t('net.mtu'), i.mtu],
            [t('net.manager'), i.nm ? `NetworkManager (${i.nm.state})` : '—'], [t('net.profiles'), c ? c.name : '—']]),
            c ? h('div.row', { style: { marginTop: '12px' } }, h('button.btn.sm', { onclick: () => edit(c) }, icon('edit', 'sm'), t('net.edit'))) : null));
      })), sourceLine(data._source));
    } else if (tab === 'profiles') {
      const tbl = dataTable({ key: 'uuid', rows: data.connections, columns: [
        { key: 'name', label: t('net.profile_name'), sort: true, render: c => h('div', h('div.name', c.name), h('div.sub.mono', c.uuid)) },
        { key: 'type', label: t('type'), sort: true }, { key: 'device', label: t('device'), sort: true, render: c => c.device || '—' },
        { key: 'active', label: t('net.state'), sort: true, render: c => h('div.row', { style: { gap: '4px' } }, c.active ? h('span.badge.ok', t('active')) : h('span.badge', t('inactive')),
          defaults.has(c.device) && c.active ? h('span.badge.accent', t('net.default_route')) : null) },
        { key: '', label: '', cls: 'actions', render: c => h('div.row', { style: { gap: '4px', justifyContent: 'flex-end', flexWrap: 'nowrap' } },
          h('button.btn.sm', { onclick: () => edit(c) }, icon('edit', 'sm'), t('edit')),
          c.active ? h('button.btn.sm', { onclick: () => runAction({ action: 'network.down', title: `${t('net.down')}: ${c.name}`, iconName: 'power', fixed: { connection: c.uuid }, submitLabel: t('net.down') }) }, icon('stop', 'sm'))
            : h('button.btn.sm', { onclick: () => runAction({ action: 'network.up', title: `${t('net.up')}: ${c.name}`, iconName: 'play', fixed: { connection: c.uuid }, submitLabel: t('net.up') }) }, icon('play', 'sm')),
          h('button.btn.sm.icon.danger', { onclick: () => runAction({ action: 'network.delete', title: `${t('delete')}: ${c.name}`, iconName: 'trash', fixed: { connection: c.uuid }, submitLabel: t('delete') }) }, icon('trash', 'sm'))) }] });
      const np = h('div');
      clear(body, h('div.card', tbl.el), h('div', { style: { height: '14px' } }),
        card(t('net.netplan'), [h('pre.code.plain.small', data.netplan_files), np], { iconName: 'file', actions: h('button.btn.sm', { onclick: async () => {
          clear(np, loading()); const r = await api.get('/api/network/netplan');
          clear(np, r.status === 'success' ? [h('div.cmd', h('span.prompt', '#'), h('code', r.command)), h('pre.code', r.content)] : h('div.guard.confirm', icon('lock'), h('div', r.message)));
        } }, icon('eye', 'sm'), t('net.read_netplan')) }));
    } else if (tab === 'routes') {
      const rows = [...data.routes4.map(r => ({ ...r, fam: 'IPv4' })), ...data.routes6.map(r => ({ ...r, fam: 'IPv6' }))].map((r, k) => ({ ...r, k }));
      clear(body, h('div.card', dataTable({ key: 'k', rows, columns: [
        { key: 'dst', label: t('net.routes'), sort: true, render: r => h('span.mono', r.dst === 'default' ? h('b', 'default') : r.dst) },
        { key: 'gateway', label: t('net.gateway'), render: r => h('span.mono', r.gateway || '—') }, { key: 'dev', label: t('device'), sort: true },
        { key: 'protocol', label: 'proto' }, { key: 'metric', label: 'metric', num: true, sort: true }, { key: 'prefsrc', label: 'src', render: r => h('span.mono.small', r.prefsrc || '') },
        { key: 'fam', label: '', sort: true }] }).el), sourceLine(['ip -j route show', 'ip -j -6 route show']));
    } else {
      clear(body, h('div.grid.c2', card('resolvectl dns', h('table.t', h('tbody', data.dns.map(d => h('tr', h('td', h('b', d.scope)), h('td.mono', d.servers.join(', ') || '—'))))), { iconName: 'globe', flush: true }),
        card('/etc/resolv.conf', h('pre.code.plain', data.resolv_conf), { iconName: 'file' })), sourceLine(['resolvectl dns', '[api] read /etc/resolv.conf']));
    }
  }

  async function edit(c) {
    const cur = await api.get(`/api/network/connection/${encodeURIComponent(c.uuid)}`);
    const isDefault = data.default_devices.includes(c.device) && c.active;
    runAction({ action: 'network.modify', title: `${t('net.edit')}: ${cur.id}`, iconName: 'network', submitLabel: t('apply'),
      fixed: { connection: cur.uuid },
      intro: h('span', isDefault ? h('span.badge.err', icon('alert', 'sm'), t('net.default_route')) : null, ' ', t('net.rollback_note', { s: ctx.meta.rollback_seconds })),
      values: { method: cur.method, addresses: cur.addresses, gateway: cur.gateway, dns: cur.dns, mtu: cur.mtu_supported ? Number(cur.mtu || 0) : undefined,
        autoconnect: cur.autoconnect, apply: c.active },
      toArgs: v => ({ method: v.method, addresses: v.method === 'manual' ? v.addresses : (v.addresses && v.addresses.length ? v.addresses : []),
        gateway: v.method === 'manual' ? (v.gateway || '') : '', dns: v.dns || [], mtu: cur.mtu_supported ? v.mtu : undefined,
        autoconnect: v.autoconnect, apply: v.apply }),
      fields: [
        { name: 'method', label: t('net.method'), type: 'select', options: [{ value: 'auto', label: t('net.dhcp') }, { value: 'manual', label: t('net.static') }, { value: 'disabled', label: t('disabled') }] },
        { name: 'mtu', label: t('net.mtu') + ' (0 = auto)', type: 'number', show: () => cur.mtu_supported, help: cur.mtu_supported ? null : t('net.mtu_unsupported') },
        { name: 'addresses', label: t('net.addresses'), type: 'list', placeholder: '192.168.10.5/24', full: true, show: v => v.method === 'manual' },
        { name: 'gateway', label: t('net.gateway'), placeholder: '192.168.10.1', show: v => v.method === 'manual' },
        { name: 'dns', label: t('net.dns_servers'), type: 'list', placeholder: '1.1.1.1, 8.8.8.8' },
        { name: 'autoconnect', label: t('net.autoconnect'), type: 'checkbox' },
        { name: 'apply', label: t('net.apply_now'), type: 'checkbox' },
        { name: '_rt', type: 'custom', full: true, render: () => h('div.small', h('div.section-title', t('net.runtime')), kv([['IP4', cur.runtime_addresses.join(', ') || '—'], [t('net.gateway'), cur.runtime_gateway || '—'], ['DNS', cur.runtime_dns.join(', ') || '—']])) },
      ] });
  }
  function addDummy() {
    runAction({ action: 'network.add', title: t('net.add_dummy'), iconName: 'plus', submitLabel: t('create'), intro: t('net.dummy_intro'),
      values: { name: 'lac-test-dummy0', type: 'dummy', ifname: 'lacdummy0', method: 'manual', addresses: ['10.250.0.1/24'], autoconnect: false },
      fields: [{ name: 'name', label: t('net.profile_name'), required: true }, { name: 'ifname', label: t('net.ifname'), required: true },
        { name: 'type', label: t('net.conn_type'), type: 'select', options: [{ value: 'dummy', label: 'dummy' }, { value: 'ethernet', label: 'ethernet' }] },
        { name: 'method', label: t('net.method'), type: 'select', options: [{ value: 'manual', label: t('net.static') }, { value: 'auto', label: t('net.dhcp') }, { value: 'disabled', label: t('disabled') }] },
        { name: 'addresses', label: t('net.addresses'), type: 'list', full: true }, { name: 'autoconnect', label: t('net.autoconnect'), type: 'checkbox' }] });
  }
  await load();
  return { refresh: load };
}
