import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, card, pageHead, sourceLine, dataTable, tabs, loading, kv, cmdLine } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'fw.desc': ['UFW is managed directly; nftables and iptables are shown so you can see where UFW rules really end up. Changes are protected by auto-rollback.',
    'UFW 를 직접 관리하고, UFW 규칙이 실제로 어디에 들어가는지 nftables 와 iptables 로 보여줍니다. 변경은 자동 롤백으로 보호됩니다.'],
  'fw.relation': ['How the three tools relate on this machine', '이 컴퓨터에서 세 도구의 관계'], 'fw.ufw_box': ['front-end: writes rules through iptables', '프런트엔드: iptables 로 규칙 작성'],
  'fw.ipt_box': ['iptables CLI, backend {b}', 'iptables CLI, 백엔드 {b}'], 'fw.nft_box': ['kernel nf_tables — what really filters packets', '커널 nf_tables — 실제 패킷 필터'],
  'fw.writes': ['writes', '기록'], 'fw.translates': ['translates to', '변환'], 'fw.rules': ['UFW rules', 'UFW 규칙'], 'fw.add_rule': ['Add rule', '규칙 추가'],
  'fw.enable': ['Enable UFW', 'UFW 활성화'], 'fw.disable': ['Disable UFW', 'UFW 비활성화'], 'fw.defaults': ['Default policy', '기본 정책'],
  'fw.action': ['Action', '동작'], 'fw.direction': ['Direction', '방향'], 'fw.proto': ['Protocol', '프로토콜'], 'fw.from': ['From (source)', '출발지'], 'fw.to': ['To (destination)', '목적지'],
  'fw.port': ['Port', '포트'], 'fw.comment': ['Comment', '설명'], 'fw.iface': ['Interface (optional)', '인터페이스 (선택)'],
  'fw.in': ['in (incoming)', 'in (수신)'], 'fw.out': ['out (outgoing)', 'out (발신)'], 'fw.need_helper': ['Reading firewall state needs root (privileged helper).', '방화벽 상태 조회에는 root 권한(헬퍼)이 필요합니다.'],
  'fw.ufw_chains_ipt': ['ufw-* chains in iptables -S', 'iptables -S 의 ufw-* 체인'], 'fw.ufw_chains_nft': ['ufw chains inside nft ruleset', 'nft ruleset 안의 ufw 체인'],
  'fw.nft_tables': ['nftables tables', 'nftables 테이블'], 'fw.lac_table': ['LAC practice table (inet lac_filter)', 'LAC 연습용 테이블 (inet lac_filter)'], 'fw.add_nft': ['Add nft rule', 'nft 규칙 추가'],
  'fw.verdict': ['Verdict', '판정'], 'fw.rule_note': ['A test rule on an unused port (e.g. 9999/tcp, incoming allow) is safe. Outgoing deny can cut this machine off.', '사용하지 않는 포트의 테스트 규칙(예: 9999/tcp 수신 허용)은 안전합니다. 발신 차단은 이 컴퓨터의 연결을 끊을 수 있습니다.'],
  'fw.legacy': ['iptables-legacy (separate, usually empty)', 'iptables-legacy (별도, 보통 비어 있음)'], 'fw.boot': ['Enabled at boot', '부팅 시 활성화'], 'fw.logging': ['Logging', '로깅'],
  'fw.delete_table': ['Delete LAC table', 'LAC 테이블 삭제'], 'fw.highlight': ['Lines from UFW are highlighted', 'UFW 관련 줄은 강조 표시'],
});

export async function render(root, ctx) {
  const body = h('div');
  let d = null, tab = 'ufw';
  const tb = tabs([{ id: 'ufw', label: 'UFW', icon: 'shield' }, { id: 'nft', label: 'nftables', icon: 'layers' }, { id: 'ipt', label: 'iptables', icon: 'list' }], id => { tab = id; draw(); });
  const head = h('div');
  root.append(pageHead('shield', t('nav.firewall'), t('fw.desc'), [h('button.btn', { onclick: load }, icon('refresh', 'sm'), t('refresh'))]), head, tb, body);

  async function load() { clear(body, loading()); d = await api.get('/api/firewall'); drawHead(); draw(); }

  function drawHead() {
    const priv = d.privileged;
    const box = (cls, ic, title, lines) => h('div.box', { class: cls }, h('h4', icon(ic, 'sm'), title), h('div.small.muted', lines));
    clear(head, card(t('fw.relation'), h('div',
      h('div.diagram',
        box(priv && d.ufw_active ? 'active' : '', 'shield', 'UFW', [t('fw.ufw_box'), h('br'),
          priv ? h('span', h('b', d.ufw_active ? 'active' : 'inactive'), ` · ${(d.ufw_rules || []).length} ${t('fw.rules')}`) : '?']),
        h('div.arrow', icon('arrowright'), t('fw.writes')),
        box('', 'list', 'iptables / ip6tables', [t('fw.ipt_box', { b: d.iptables_backend }), h('br'), h('span.mono.tiny', d.iptables_link), h('br'),
          priv ? `${t('fw.ufw_chains_ipt')}: ${(d.iptables_ufw_chains || []).length}` : '']),
        h('div.arrow', icon('arrowright'), t('fw.translates')),
        box('active', 'layers', 'nf_tables (nft)', [t('fw.nft_box'), h('br'), priv ? `${t('fw.nft_tables')}: ${(d.nft_tables || []).length} · ${t('fw.ufw_chains_nft')}: ${d.nft_ufw_chain_count}` : ''])),
      !priv ? h('div.guard.confirm', { style: { marginTop: '12px' } }, icon('lock'), h('div', t('fw.need_helper'), ' ', d.read_message || '')) : null), { iconName: 'info' }),
      h('div', { style: { height: '14px' } }));
  }

  function draw() {
    if (!d) return;
    if (tab === 'ufw') {
      const rules = dataTable({ key: 'number', rows: d.ufw_rules || [], search: false, columns: [
        { key: 'number', label: '#', num: true }, { key: 'to', label: t('fw.to'), render: r => h('span.mono', r.to) },
        { key: 'action', label: t('fw.action'), render: r => h('span.badge', { class: /ALLOW/.test(r.action) ? 'ok' : /DENY|REJECT/.test(r.action) ? 'err' : 'warn' }, r.action) },
        { key: 'from', label: t('fw.from'), render: r => h('span.mono', r.from) }, { key: 'v6', label: '', render: r => r.v6 ? h('span.badge', 'IPv6') : '' },
        { key: '', label: '', cls: 'actions', render: r => h('button.btn.sm.icon.danger', { title: t('delete'), onclick: () => runAction({ action: 'firewall.rule_delete', title: `${t('delete')} #${r.number}`, iconName: 'trash',
          fixed: { number: r.number, expect: r.text }, submitLabel: t('delete') }) }, icon('trash', 'sm')) }],
        toolbar: [h('button.btn.sm.primary', { onclick: addRule }, icon('plus', 'sm'), t('fw.add_rule'))], empty: d.privileged ? t('no_items') : t('fw.need_helper') });
      clear(body, h('div.grid.side',
        h('div.card', rules.el),
        h('div.stack', card('UFW', h('div', kv([[t('status'), d.privileged ? h('span.badge', { class: d.ufw_active ? 'ok' : '' }, d.ufw_active ? 'active' : 'inactive') : '?'],
          [t('fw.defaults'), d.ufw_defaults || '—'], [t('fw.logging'), d.ufw_logging || '—'], [t('fw.boot'), d.ufw_enabled_at_boot === null ? '—' : d.ufw_enabled_at_boot ? t('yes') : t('no')],
          ['ufw.service', d.ufw_service]]),
          h('div.row', { style: { marginTop: '12px' } }, d.ufw_active
            ? h('button.btn.danger', { onclick: () => runAction({ action: 'firewall.disable', title: t('fw.disable'), iconName: 'power', submitLabel: t('fw.disable') }) }, icon('power', 'sm'), t('fw.disable'))
            : h('button.btn.ok', { onclick: () => runAction({ action: 'firewall.enable', title: t('fw.enable'), iconName: 'shield', submitLabel: t('fw.enable'), intro: t('net.rollback_note', { s: ctx.meta.rollback_seconds }) }) }, icon('shield', 'sm'), t('fw.enable')),
            h('button.btn', { onclick: setDefault }, icon('sliders', 'sm'), t('fw.defaults')))), { iconName: 'shield' }),
          card(null, h('div.small.muted', icon('info', 'sm'), ' ', t('fw.rule_note'))))), sourceLine(d.read_commands));
    } else if (tab === 'nft') {
      const lac = d.nft_lac_table || '';
      clear(body, h('div.grid.c2',
        card(t('fw.nft_tables'), h('table.t', h('tbody', (d.nft_tables || []).map(x => h('tr', h('td.mono', `${x.family} ${x.name}`), h('td', x.ufw_chains ? h('span.badge.warn', `${x.ufw_chains} ufw chains`) : h('span.muted.small', '—')))))), { iconName: 'layers', flush: true }),
        card(t('fw.lac_table'), h('div', lac ? h('pre.code', lac) : h('div.muted.small', t('no_items')), h('div.row', { style: { marginTop: '10px' } },
          h('button.btn.sm.primary', { onclick: addNft }, icon('plus', 'sm'), t('fw.add_nft')),
          lac ? h('button.btn.sm.danger', { onclick: () => runAction({ action: 'firewall.nft_table_delete', title: t('fw.delete_table'), iconName: 'trash', submitLabel: t('delete') }) }, icon('trash', 'sm'), t('fw.delete_table')) : null,
          lac ? h('button.btn.sm', { onclick: delNftRule }, icon('x', 'sm'), 'handle…') : null)), { iconName: 'layers' })),
        h('div', { style: { height: '14px' } }),
        card('nft list ruleset', h('div', h('div.small.muted', t('fw.highlight')), h('pre.code', { style: { maxHeight: '520px' } },
          (d.nft_ruleset || '').split('\n').map(l => h('div', { style: /ufw/.test(l) ? { color: 'var(--code-hl)' } : null }, l || ' ')))), { iconName: 'terminal' }));
    } else {
      clear(body, h('div.grid.c2', card('iptables -S (IPv4)', h('pre.code', { style: { maxHeight: '520px' } }, (d.iptables_rules || '').split('\n').map(l => h('div', { style: /ufw/.test(l) ? { color: 'var(--code-hl)' } : null }, l || ' '))), { iconName: 'list' }),
        card('ip6tables -S (IPv6)', h('pre.code', { style: { maxHeight: '520px' } }, d.ip6tables_rules || ''), { iconName: 'list' })), h('div', { style: { height: '14px' } }),
        card(t('fw.legacy'), h('pre.code.plain', d.iptables_legacy_rules || '—'), { iconName: 'info' }));
    }
  }
  function addRule() {
    runAction({ action: 'firewall.rule_add', title: t('fw.add_rule'), iconName: 'shield', submitLabel: t('add'),
      intro: t('net.rollback_note', { s: ctx.meta.rollback_seconds }),
      values: { rule: 'allow', direction: 'in', proto: 'tcp', source: 'any', destination: 'any', port: '' },
      fields: [
        { name: 'rule', label: t('fw.action'), type: 'select', options: ['allow', 'deny', 'reject', 'limit'].map(x => ({ value: x, label: x })) },
        { name: 'direction', label: t('fw.direction'), type: 'select', options: [{ value: 'in', label: t('fw.in') }, { value: 'out', label: t('fw.out') }] },
        { name: 'proto', label: t('fw.proto'), type: 'select', options: ['tcp', 'udp', 'any'].map(x => ({ value: x, label: x })) },
        { name: 'port', label: t('fw.port'), placeholder: '9999 or 9000:9010' },
        { name: 'source', label: t('fw.from'), placeholder: 'any / 192.168.1.0/24' }, { name: 'destination', label: t('fw.to'), placeholder: 'any' },
        { name: 'interface', label: t('fw.iface'), placeholder: 'ens32' }, { name: 'comment', label: t('fw.comment'), placeholder: 'lac test' }] });
  }
  function setDefault() {
    runAction({ action: 'firewall.default', title: t('fw.defaults'), iconName: 'sliders', submitLabel: t('apply'), values: { direction: 'incoming', policy: 'deny' },
      fields: [{ name: 'direction', label: t('fw.direction'), type: 'select', options: ['incoming', 'outgoing', 'routed'].map(x => ({ value: x, label: x })) },
        { name: 'policy', label: t('fw.action'), type: 'select', options: ['deny', 'allow', 'reject'].map(x => ({ value: x, label: x })) }] });
  }
  function addNft() {
    runAction({ action: 'firewall.nft_rule_add', title: t('fw.add_nft'), iconName: 'layers', submitLabel: t('add'), values: { proto: 'tcp', port: '9999', source: 'any', verdict: 'accept' },
      fields: [{ name: 'proto', label: t('fw.proto'), type: 'select', options: ['tcp', 'udp'].map(x => ({ value: x, label: x })) }, { name: 'port', label: t('fw.port') },
        { name: 'source', label: t('fw.from') }, { name: 'verdict', label: t('fw.verdict'), type: 'select', options: ['accept', 'drop'].map(x => ({ value: x, label: x })) }] });
  }
  function delNftRule() {
    runAction({ action: 'firewall.nft_rule_delete', title: 'nft delete rule … handle N', iconName: 'trash', submitLabel: t('delete'),
      fields: [{ name: 'handle', label: 'handle', type: 'number', full: true, help: 'nft -a list table inet lac_filter → "# handle N"' }] });
  }
  await load();
  return { refresh: load };
}
