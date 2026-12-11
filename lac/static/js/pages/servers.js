// Servers (Phase 4): inventory, SSH key + host key trust, real connection tests, multi-server overview and
// bulk actions. Every status shown here comes from a real test; cached data is labelled with its age.
import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, card, kv, bar, fmt, modal, toast, cmdLine, copyText, confirmBox, loading, statusBadge } from '../ui.js';
import { buildForm, renderResult, history } from '../actions.js';
import { selectTarget } from '../app.js';

addStrings({
  'srv.desc': ['Register Linux servers, trust their SSH host keys, test the real connection and choose which server the other pages manage. Remote changes run as Ansible modules over SSH.',
    'Linux 서버를 등록하고 SSH 호스트 키를 신뢰한 뒤 실제 연결을 테스트하고, 다른 화면이 관리할 서버를 선택합니다. 원격 변경은 SSH 위의 Ansible 모듈로 실행됩니다.'],
  'srv.add': ['Add server', '서버 추가'], 'srv.edit': ['Edit server', '서버 수정'], 'srv.check': ['Test', '연결 테스트'], 'srv.check_sel': ['Test selected', '선택 서버 테스트'],
  'srv.hostkey': ['Host key', '호스트 키'], 'srv.manage': ['Manage', '관리'], 'srv.managing': ['Managing now', '관리 중'], 'srv.terminal': ['Terminal', '터미널'], 'srv.delete': ['Remove', '제거'],
  'srv.name': ['Name', '이름'], 'srv.host': ['Address (IP or hostname)', '주소 (IP 또는 호스트 이름)'], 'srv.port': ['SSH port', 'SSH 포트'], 'srv.user': ['SSH account', 'SSH 계정'],
  'srv.role': ['Role', '역할'], 'srv.role_help': ['WEB, WAS, DB, INFRA, DEV, GENERAL or your own (becomes the Ansible group)', 'WEB, WAS, DB, INFRA, DEV, GENERAL 또는 직접 입력 (Ansible 그룹이 됨)'],
  'srv.note': ['Note', '메모'], 'srv.local_card': ['This server (manager, local)', '이 서버 (관리 서버, 로컬)'], 'srv.local_sub': ['Managed directly by LAC (privileged helper), no SSH', 'LAC 가 직접 관리 (권한 헬퍼), SSH 없음'],
  'srv.empty': ['No remote servers yet. Add one, create the LAC SSH key, install it on the server, trust the host key and run a test.',
    '아직 원격 서버가 없습니다. 서버를 추가하고, LAC SSH 키를 만들어 서버에 등록한 뒤, 호스트 키를 신뢰하고 테스트하세요.'],
  'srv.manager': ['Manager setup', '관리 서버 설정'], 'srv.key': ['LAC SSH key', 'LAC SSH 키'], 'srv.key_none': ['Not created yet', '아직 없음'], 'srv.key_create': ['Create key', '키 생성'],
  'srv.key_install': ['Install it on each server for the SSH account (run in the local Web Terminal; the server asks for that account\'s password once):',
    '각 서버의 SSH 계정에 등록하세요 (로컬 웹 터미널에서 실행, 서버가 해당 계정 비밀번호를 한 번 묻습니다):'],
  'srv.ansible': ['Ansible', 'Ansible'], 'srv.ansible_missing': ['not installed — run ./install.sh --with-ansible', '설치되지 않음 — ./install.sh --with-ansible 실행'],
  'srv.files': ['Generated files', '생성 파일'], 'srv.become': ['sudo', 'sudo'], 'srv.become_yes': ['passwordless sudo', '비밀번호 없는 sudo'],
  'srv.become_no': ['no passwordless sudo (read-only)', '비밀번호 없는 sudo 없음 (조회 전용)'], 'srv.ansible_ok': ['Ansible OK', 'Ansible 정상'], 'srv.ansible_fail': ['Ansible failed', 'Ansible 실패'],
  'srv.checked': ['Tested {t}', '{t} 테스트'], 'srv.never': ['Never tested', '테스트한 적 없음'], 'srv.stale': ['Last good data from {t} — the latest test failed', '{t} 의 마지막 정상 데이터 — 최근 테스트 실패'],
  'srv.facts_at': ['Data from {t}', '{t} 수집 데이터'], 'srv.disk_root': ['Disk /', '디스크 /'],
  'srv.scan': ['Scanned with', '스캔 명령'], 'srv.compare': ['Compare with the fingerprint printed on the server itself (its console, not over this network):',
    '서버 자체(콘솔, 이 네트워크가 아닌 곳)에서 출력한 지문과 비교하세요:'],
  'srv.compared': ['I compared the fingerprint on the server and it matches', '서버에서 지문을 비교했고 일치합니다'], 'srv.trust': ['Trust this host key', '이 호스트 키 신뢰'],
  'srv.trusted': ['trusted', '신뢰됨'], 'srv.key_changed': ['The scanned key differs from the trusted one. Do not trust it unless the server was reinstalled.',
    '스캔한 키가 신뢰된 키와 다릅니다. 서버를 재설치한 경우가 아니라면 신뢰하지 마세요.'], 'srv.no_keys': ['No host keys received (is SSH reachable?)', '받은 호스트 키 없음 (SSH 접속 가능?)'],
  'srv.del_q': ['Remove {n} from LAC? Nothing changes on the server itself; its trusted host key is forgotten.', 'LAC 에서 {n} 을(를) 제거할까요? 서버 자체는 변경되지 않으며 신뢰한 호스트 키는 삭제됩니다.'],
  'srv.bulk': ['Service action on selected', '선택 서버 서비스 작업'], 'srv.bulk_unit': ['Service unit', '서비스 유닛'], 'srv.bulk_verb': ['Action', '작업'],
  'srv.bulk_preview': ['Preview on each server', '서버별 미리보기'], 'srv.bulk_run': ['Run on {n} server(s)', '{n}대 서버에서 실행'],
  'srv.current': ['Managing now', '관리 중'], 'srv.selected': ['{n} selected', '{n}대 선택'], 'srv.services': ['Services', '서비스'], 'srv.ifaces': ['Interfaces', '인터페이스'],
});

const ST = { ok: ['ok', 'check'], new: ['info', 'info'], host_key_unknown: ['warn', 'key'], host_key_changed: ['err', 'alert'],
  auth_failed: ['err', 'lock'], unreachable: ['err', 'x'], ssh_error: ['err', 'alert'] };
const stBadge = s => h('span.badge', { class: (ST[s] || ST.ssh_error)[0] }, icon((ST[s] || ST.ssh_error)[1], 'sm'), t('srv.st.' + s));

export async function render(root, ctx) {
  const selected = new Set();
  const grid = h('div.srv-grid'), mgr = h('div'), selInfo = h('span.muted.small');
  const bulkBtns = [h('button.btn', { onclick: () => testMany([...selected]) }, icon('pulse', 'sm'), t('srv.check_sel')),
    h('button.btn', { onclick: () => bulkService([...selected]) }, icon('server', 'sm'), t('srv.bulk'))];
  root.append(pageHead('layers', t('nav.servers'), t('srv.desc'), [
    h('button.btn', { onclick: load }, icon('refresh', 'sm'), t('refresh')),
    h('button.btn.primary', { onclick: () => edit() }, icon('plus', 'sm'), t('srv.add'))]),
  h('div.toolbar', { style: { marginBottom: '12px', display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' } }, selInfo, bulkBtns),
  h('div.grid.side', h('div', grid), mgr));
  let data = null;

  const syncSel = () => { selInfo.textContent = t('srv.selected', { n: selected.size }); bulkBtns.forEach(b => { b.disabled = !selected.size; }); };

  async function load() {
    data = await api.get('/api/servers');
    [...selected].forEach(id => { if (!data.items.some(s => s.id === id)) selected.delete(id); });
    clear(grid, localCard(), data.items.map(serverCard), data.items.length ? null : h('div.card', h('div.card-body', h('div.empty', icon('layers'), t('srv.empty')))));
    managerCard();
    syncSel();
  }

  function localCard() {
    const on = !ctx.target;
    return h('div.card.srv-card', { class: on ? 'selected' : '' }, h('div.card-body.stack',
      h('div.srv-head', icon('server'), h('div.t', h('b', data.local.name), h('small', t('srv.local_card'))), on ? h('span.badge.accent', t('srv.current')) : null),
      h('div.small.muted', data.local.os, ' · ', t('srv.local_sub')),
      h('div.srv-foot', h('button.btn.sm', { disabled: on, onclick: () => selectTarget('local') }, icon(on ? 'check' : 'enter', 'sm'), t(on ? 'srv.managing' : 'srv.manage')),
        h('a.btn.sm', { href: '#/dashboard' }, icon('dashboard', 'sm'), t('nav.dashboard')))));
  }

  function serverCard(s) {
    const f = s.facts;
    const on = ctx.target && ctx.target.id === s.id;
    const chk = h('input', { type: 'checkbox', checked: selected.has(s.id), 'aria-label': `${t('select')} ${s.name}`,
      onchange: e => { e.target.checked ? selected.add(s.id) : selected.delete(s.id); syncSel(); } });
    const root_ = f && (f.disks.find(d => d.target === '/') || f.disks[0]);
    const meter = (label, pct, sub) => h('div', h('div.lbl', h('span', label), h('b', pct == null ? '—' : `${Math.round(pct)}%`)), bar(pct || 0), sub ? h('div.tiny.muted', sub) : null);
    return h('div.card.srv-card', { class: on ? 'selected' : '' }, h('div.card-body.stack',
      h('div.srv-head', chk, h('div.t', h('b', s.name), h('small', `${s.user}@${s.host}:${s.port}${s.note ? ' · ' + s.note : ''}`)), on ? h('span.badge.accent', t('srv.current')) : null, h('span.badge.outline', s.role)),
      h('div.chips', stBadge(s.status),
        s.become !== 'unknown' ? h('span.badge', { class: s.become === 'yes' ? 'ok' : 'warn' }, t(s.become === 'yes' ? 'srv.become_yes' : 'srv.become_no')) : null,
        s.ansible === 'ok' ? h('span.badge.ok', t('srv.ansible_ok')) : s.ansible === 'failed' ? h('span.badge.err', t('srv.ansible_fail')) : null),
      s.status !== 'ok' && s.status_detail ? h('div.small', { style: { color: 'var(--err)' } }, s.status_detail) : null,
      f ? [h('div.small', h('b', f.info.hostname), ' · ', f.info.os, ' · ', f.info.kernel, ' · ', `${f.info.cores} ${t('cores')}`, ' · ', t('dash.uptime'), ' ', fmt.dur(f.uptime)),
        h('div.meters', meter('CPU', f.cpu), meter(t('dash.memory'), f.mem_pct, `${fmt.bytes(f.memory.used)} / ${fmt.bytes(f.memory.total)}`),
          meter(t('srv.disk_root'), root_ ? root_.percent : null, root_ ? t('dash.free', { v: fmt.bytes(root_.avail) }) : '')),
        h('div.tiny.muted', t('srv.services'), ': ', f.services.map(x => `${x.unit.replace('.service', '')} ${x.active}`).join(' · ') || '—'),
        h('div.tiny.muted', t('srv.ifaces'), ': ', f.ifaces.map(i => `${i.name} ${i.state} ${i.addrs.join(' ')}`).join(' · ') || '—'),
        s.status !== 'ok' ? h('div.stale', icon('alert', 'sm'), t('srv.stale', { t: fmt.time(s.facts_at) }))
          : h('div.tiny.muted', t('srv.facts_at', { t: fmt.time(s.facts_at) }))] : null,
      h('div.tiny.muted', s.checked_at ? t('srv.checked', { t: fmt.time(s.checked_at) }) : t('srv.never')),
      h('div.srv-foot',
        h('button.btn.sm.primary', { onclick: e => testOne(s, e.currentTarget) }, icon('pulse', 'sm'), t('srv.check')),
        h('button.btn.sm', { onclick: () => hostKey(s) }, icon('key', 'sm'), t('srv.hostkey')),
        h('button.btn.sm', { disabled: on, onclick: () => selectTarget(s.id) }, icon(on ? 'check' : 'enter', 'sm'), t(on ? 'srv.managing' : 'srv.manage')),
        h('button.btn.sm', { onclick: () => { location.hash = '#/terminal'; selectTarget(s.id); } }, icon('terminal', 'sm'), t('srv.terminal')),
        h('button.btn.sm.ghost', { onclick: () => edit(s) }, icon('edit', 'sm'), t('srv.edit')),
        h('button.btn.sm.ghost', { onclick: () => remove(s) }, icon('trash', 'sm'), t('srv.delete')))));
  }

  function managerCard() {
    const m = data.manager;
    const pub = m.public_key;
    clear(mgr, card(t('srv.manager'), h('div.stack',
      h('div', h('b', t('srv.key')), pub ? h('div.stack', { style: { gap: '6px', marginTop: '6px' } },
        h('code.small.key-box', pub), h('div', h('button.btn.sm', { onclick: () => copyText(pub).then(() => toast(t('copied'), '', 'success')) }, icon('copy', 'sm'), t('copy'))),
        h('div.small.muted', t('srv.key_install')), cmdLine(`ssh-copy-id -i ${m.key_path}.pub -p PORT USER@HOST`, 'edu'))
        : h('div.row', { style: { gap: '8px', marginTop: '6px' } }, h('span.muted.small', t('srv.key_none')),
          h('button.btn.sm.primary', { onclick: createKey }, icon('key', 'sm'), t('srv.key_create')))),
      h('div', h('b', t('srv.ansible')), h('div.small', m.ansible_bin ? h('code', m.ansible_bin) : h('span', { style: { color: 'var(--warn)' } }, t('srv.ansible_missing')))),
      h('div', h('b', t('srv.files')), kv([['inventory', h('code.small', m.inventory_file)], ['ansible.cfg', h('code.small', m.ansible_cfg)], ['known_hosts', h('code.small', m.known_hosts)]])),
      cmdLine(`ANSIBLE_CONFIG=${m.ansible_cfg} ansible all -m ansible.builtin.ping`, 'edu')), { iconName: 'cog' }));
  }

  async function createKey() {
    const r = await api.post('/api/servers/key');
    if (r.steps) modal({ title: t('srv.key_create'), iconName: 'key', body: h('div.sheet-single', renderResult(r)), size: 'sheet narrow' });
    load();
  }

  function showResults(title, results) {
    results.forEach(r => history.unshift({ ...r, at: Date.now() }));
    const m = modal({ title, iconName: 'pulse', size: 'sheet', body: h('div.sheet-single', results.length === 1 ? renderResult(results[0])
      : results.map(r => h('div.step', h('div.step-head', statusBadge(r.status), h('b', r.target), r.message ? h('span.muted.small', r.message) : null),
        h('details.out', h('summary', t('details')), renderResult(r, { compact: true }))))),
    foot: [h('button.btn.primary', { onclick: () => m.close() }, t('close'))] });
  }

  async function testOne(s, btn) {
    btn.disabled = true; clear(btn, h('span.spinner'), ' ', t('running'));
    try { showResults(`${t('srv.check')}: ${s.name}`, [await api.post(`/api/servers/${s.id}/test`)]); }
    catch (e) { toast(t('status.failed'), e.detail || String(e), 'error'); }
    load();
  }

  async function testMany(ids) {
    if (!ids.length) return;
    toast(t('running'), t('srv.selected', { n: ids.length }), 'info');
    try { showResults(t('srv.check_sel'), (await api.post('/api/servers/test', { ids })).results); }
    catch (e) { toast(t('status.failed'), e.detail || String(e), 'error'); }
    load();
  }

  async function hostKey(s) {
    const body = h('div', loading());
    const trustBtn = h('button.btn.primary', { disabled: true }, icon('key', 'sm'), t('srv.trust'));
    const m = modal({ title: `${t('srv.hostkey')}: ${s.name}`, iconName: 'key', body: h('div.sheet-single', body), size: 'sheet narrow',
      foot: [h('button.btn', { onclick: () => m.close() }, t('cancel')), trustBtn] });
    let r;
    try { r = await api.post(`/api/servers/${s.id}/hostkey/scan`); } catch (e) { clear(body, h('div.guard.deny', icon('alert'), e.detail || String(e))); return; }
    const chk = h('input', { type: 'checkbox', onchange: () => { trustBtn.disabled = !chk.checked || !r.keys.length; } });
    clear(body, h('div.small.muted', t('srv.scan')), cmdLine(r.step.display),
      r.changed ? h('div.guard.deny', icon('alert'), h('div', t('srv.key_changed'))) : null,
      r.keys.length ? h('div.card', r.keys.map(k => h('div.check', h('div.ico', { class: k.trusted ? 'ok' : '' }, icon(k.trusted ? 'check' : 'key', 'sm')),
        h('div.body', h('b', k.type), k.trusted ? h('span.badge.ok', { style: { marginLeft: '6px' } }, t('srv.trusted')) : null, h('div', h('code', k.fingerprint))))))
        : h('div.guard.deny', icon('alert'), h('div', t('srv.no_keys'))),
      h('div.small', { style: { marginTop: '12px' } }, t('srv.compare')), cmdLine('ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub', 'edu'),
      h('label.row', { style: { gap: '8px', marginTop: '12px' } }, chk, t('srv.compared')));
    trustBtn.onclick = async () => {
      trustBtn.disabled = true;
      try { await api.post(`/api/servers/${s.id}/hostkey/trust`, { fingerprints: r.keys.map(k => k.fingerprint) }); toast(t('srv.trusted'), s.name, 'success'); m.close(); load(); }
      catch (e) { toast(t('status.failed'), e.detail || String(e), 'error'); trustBtn.disabled = false; }
    };
  }

  function edit(s) {
    const form = buildForm([
      { name: 'name', label: t('srv.name'), required: true, placeholder: 'web-01' },
      { name: 'host', label: t('srv.host'), required: true, placeholder: '192.168.0.10' },
      { name: 'port', label: t('srv.port'), type: 'number', min: 1, max: 65535, default: 22 },
      { name: 'user', label: t('srv.user'), required: true, placeholder: 'lac' },
      { name: 'role', label: t('srv.role'), help: t('srv.role_help'), default: 'GENERAL' },
      { name: 'note', label: t('srv.note'), full: true }], s ? { ...s } : {});
    const save = h('button.btn.primary', { onclick: async () => {
      const v = form.values();
      save.disabled = true;
      try {
        await api.post(s ? `/api/servers/${s.id}/update` : '/api/servers', { name: v.name, host: v.host, port: v.port, user: v.user, role: v.role, note: v.note });
        m.close(); load();
      } catch (e) {
        const [field, ...msg] = String(e.detail || '').split(': ');
        if (!form.setError(field, msg.join(': '))) toast(t('status.failed'), e.detail, 'error');
        save.disabled = false;
      }
    } }, icon('check', 'sm'), t('save'));
    const m = modal({ title: s ? `${t('srv.edit')}: ${s.name}` : t('srv.add'), iconName: 'layers', body: form.el, size: 'sheet narrow',
      foot: [h('button.btn', { onclick: () => m.close() }, t('cancel')), save] });
  }

  async function remove(s) {
    if (!(await confirmBox(t('srv.delete'), t('srv.del_q', { n: s.name }), t('srv.delete'), true))) return;
    await api.post(`/api/servers/${s.id}/delete`);
    if (ctx.target && ctx.target.id === s.id) return selectTarget('local');
    load();
  }

  async function bulkService(ids) {
    const servers = data.items.filter(s => ids.includes(s.id));
    const form = buildForm([{ name: 'unit', label: t('srv.bulk_unit'), required: true, placeholder: 'nginx.service' },
      { name: 'verb', label: t('srv.bulk_verb'), type: 'select', default: 'restart', options: ['start', 'stop', 'restart', 'reload', 'enable', 'disable'].map(v => ({ value: v, label: v })) }]);
    const out = h('div');
    let previews = [], retypeInp = null;
    const runBtn = h('button.btn.primary', { disabled: true }, icon('play', 'sm'), t('srv.bulk_run', { n: servers.length }));
    const prevBtn = h('button.btn', { onclick: async () => {
      const v = form.values();
      runBtn.disabled = true; clear(out, loading());
      previews = await Promise.all(servers.map(s => api.preview(`service.${v.verb}`, { unit: v.unit }, String(s.id)).catch(e => ({ ok: false, error: e.detail || String(e) }))));
      const retype = previews.flatMap(p => (p.guards || []).filter(g => g.level === 'retype'));
      const want = retype.length ? retype[0].retype : null;
      const upd = () => { runBtn.disabled = !confirmChk.checked || !previews.some(p => p.ok) || (want && retypeInp.value.trim() !== want); };
      const confirmChk = h('input', { type: 'checkbox', onchange: upd });
      retypeInp = h('input', { type: 'text', placeholder: want || '', oninput: upd, 'aria-label': t('retype_to_confirm', { name: want || '' }) });
      clear(out, servers.map((s, i) => { const p = previews[i]; return h('div.step', h('div.step-head', h('b', s.name), p.ok ? h('span.badge.ok', 'preview') : h('span.badge.err', p.error)),
        p.ok ? [p.planned.map(x => [cmdLine(x.display, x.kind), x.note ? h('div.note', x.note) : null]), (p.cli_equivalent || []).map(c => cmdLine(c, 'edu')),
          (p.guards || []).map(g => h('div.guard', { class: g.level }, icon('alert'), h('div', g.message)))] : null); }),
      h('label.row', { style: { gap: '8px', marginTop: '10px' } }, confirmChk, t('i_understand')),
      want ? h('div.field', h('label', t('retype_to_confirm', { name: want })), retypeInp) : null);
    } }, icon('eye', 'sm'), t('srv.bulk_preview'));
    runBtn.onclick = async () => {
      const v = form.values();
      runBtn.disabled = true; clear(runBtn, h('span.spinner'), ' ', t('running'));
      const results = await Promise.all(servers.map((s, i) => previews[i].ok
        ? api.run(`service.${v.verb}`, { unit: v.unit }, { confirm: true, confirm_text: retypeInp && retypeInp.value.trim() ? retypeInp.value.trim() : null }, String(s.id)).catch(e => ({ status: 'failed', target: s.name, message: e.detail, steps: [], checks: [] }))
        : Promise.resolve({ status: 'invalid', target: s.name, message: previews[i].error, steps: [], checks: [] })));
      m.close(); showResults(t('srv.bulk'), results); load();
    };
    const m = modal({ title: t('srv.bulk'), iconName: 'server', size: 'sheet', body: h('div.sheet-single', form.el, h('div', { style: { margin: '10px 0' } }, prevBtn), out),
      foot: [h('button.btn', { onclick: () => m.close() }, t('cancel')), runBtn] });
  }

  await load();
  return { refresh: load };
}
