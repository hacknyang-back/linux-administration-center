// Topology (Phase 4): Client → WEB → WAS → DB from the registered servers' roles. A line is only "reachable" after a
// real TCP connect run ON the source machine; until then it is drawn dashed as "configured, not tested".
import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, card, fmt, loading, cmdLine } from '../ui.js';

addStrings({
  'topo.desc': ['Service chain built from the roles in Servers (WEB, WAS, DB). Configured links come from the roles only; "Test links" opens a real TCP connection from each source machine to the next tier\'s service port.',
    '서버 화면의 역할(WEB, WAS, DB)로 만든 서비스 구조입니다. 구성된 연결은 역할만으로 그린 것이며, "연결 테스트"는 각 출발 서버에서 다음 계층의 서비스 포트로 실제 TCP 연결을 엽니다.'],
  'topo.test': ['Test links', '연결 테스트'], 'topo.client': ['Client', '클라이언트'], 'topo.client_sub': ['LAC manager (this machine)', 'LAC 관리 서버 (이 컴퓨터)'],
  'topo.empty': ['No server has the role WEB, WAS or DB yet. Set the role in Servers.', '아직 WEB, WAS, DB 역할의 서버가 없습니다. 서버 화면에서 역할을 지정하세요.'],
  'topo.ports': ['Service ports', '서비스 포트'], 'topo.links': ['Links', '연결'], 'topo.from': ['From', '출발'], 'topo.to': ['To', '도착'],
  'topo.st.configured': ['Configured, not tested', '구성됨, 미검사'], 'topo.st.ok': ['Reachable', '연결됨'], 'topo.st.fail': ['Not reachable', '연결 실패'],
  'topo.st.untested': ['Source not usable', '출발 서버 사용 불가'], 'topo.st.appfail': ['Port open, application failed', '포트 열림, 애플리케이션 실패'],
  'topo.app': ['Application answer', '애플리케이션 응답'], 'topo.ran_on': ['Run on {n}', '{n} 에서 실행'],
  'topo.port': ['Port', '포트'], 'topo.last_ok': ['Last connection test OK: {t}', '마지막 연결 테스트 성공: {t}'], 'topo.never_ok': ['No successful connection test yet', '아직 성공한 연결 테스트 없음'],
  'topo.legend': ['Solid green = a real connect and the application answer (HTTP status / DB greeting) succeeded just now. Amber = port open but the application failed (e.g. HTTP 5xx, DB host not allowed). Dashed = only configured by role. Red = the connect failed. The registered role says nothing about the network.',
    '초록 실선 = 방금 실제 연결과 애플리케이션 응답(HTTP 코드 / DB 인사 패킷) 성공. 주황 = 포트는 열렸지만 애플리케이션 실패(예: HTTP 5xx, DB 접속 허용 안 됨). 점선 = 역할로만 구성됨. 빨강 = 연결 실패. 등록된 역할만으로는 네트워크 상태를 알 수 없습니다.'],
});

const ST = { configured: ['info', 'info'], ok: ['ok', 'check'], fail: ['err', 'x'], untested: ['warn', 'alert'], appfail: ['warn', 'alert'] };
const edgeState = e => e.state === 'ok' && e.app && e.app.state === 'fail' ? 'appfail' : (e.state || 'configured');
const badge = s => h('span.badge', { class: ST[s][0] }, icon(ST[s][1], 'sm'), t('topo.st.' + s));

export async function render(root) {
  const body = h('div', loading());
  const ports = { WEB: 80, WAS: 8080, DB: 3306 };
  const portIn = tier => h('label.small', { style: { display: 'inline-flex', gap: '6px', alignItems: 'center' } }, tier,
    h('input.input', { type: 'number', min: 1, max: 65535, value: ports[tier], style: { width: '90px' }, oninput: e => { ports[tier] = +e.target.value; } }));
  const testBtn = h('button.btn.primary', { onclick: test, 'data-testid': 'topo-test' }, icon('pulse', 'sm'), t('topo.test'));
  root.append(pageHead('network', t('nav.topology'), t('topo.desc'), [testBtn]), body);

  async function test() {
    testBtn.disabled = true; testBtn.prepend(h('span.spinner'));
    try { draw(await api.post('/api/topology/check', { ports })); }
    finally { testBtn.disabled = false; testBtn.querySelector('.spinner')?.remove(); }
  }

  function draw(topo) {
    if (!topo.tiers.length) { clear(body, h('div.card', h('div.card-body', h('div.empty', icon('network'), t('topo.empty'))))); return; }
    const name = id => id === 'client' ? t('topo.client') : (topo.nodes.find(n => n.id === id) || {}).name;
    const worst = tier => { const es = topo.edges.filter(e => e.tier === tier).map(edgeState);
      return ['fail', 'appfail', 'untested', 'configured', 'ok'].find(s => es.includes(s)) || 'configured'; };
    const col = (title, nodes) => h('div.topo-col', h('div.topo-tier', title), nodes);
    const node = n => h('div.topo-node', h('b', n.name), h('div.small.muted', n.host),
      h('div.small.muted', n.last_ok_at ? t('topo.last_ok', { t: fmt.time(n.last_ok_at) }) : t('topo.never_ok')));
    const link = tier => h('div.topo-link', { class: worst(tier) }, h('span.topo-line'), h('span.small', `:${topo.ports[tier]}`), badge(worst(tier)));
    const cols = [col(t('topo.client'), h('div.topo-node', h('b', t('topo.client')), h('div.small.muted', t('topo.client_sub'))))];
    topo.tiers.forEach(tier => cols.push(link(tier), col(tier, topo.nodes.filter(n => n.role === tier).map(node))));
    const rows = topo.edges.map(e => h('tr',
      h('td', name(e.from)), h('td', name(e.to)), h('td', String(e.port || topo.ports[e.tier])), h('td', badge(edgeState(e))),
      h('td', e.app ? [h('span.badge', { class: e.app.state === 'ok' ? 'ok' : e.app.state === 'fail' ? 'err' : '' }, e.app.detail), e.app.command ? cmdLine(e.app.command) : null] : '—'),
      h('td', e.command ? [h('div.small.muted', t('topo.ran_on', { n: name(e.from) })), cmdLine(e.command)] : '—',
        e.detail ? h('div.small', e.detail) : null, e.ms != null ? h('div.small.muted', fmt.ms(e.ms)) : null)));
    clear(body,
      card(null, h('div.topo', cols), { cls: 'topo-card' }),
      h('p.small.muted', t('topo.legend')),
      card(t('topo.ports'), h('div.row', { style: { gap: '14px', flexWrap: 'wrap' } }, topo.tiers.map(portIn))),
      card(t('topo.links'), h('div.table-wrap', h('table.t', h('thead', h('tr', [t('topo.from'), t('topo.to'), t('topo.port'), t('status'), t('topo.app'), t('command')].map(x => h('th', x)))),
        h('tbody', rows))), { flush: true }));
  }

  draw(await api.get('/api/topology'));
  return { refresh: async () => draw(await api.get('/api/topology')) };
}
