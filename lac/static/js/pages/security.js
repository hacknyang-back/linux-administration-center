// Security & Trust Center: read-only view of the stored assurance evidence (/api/security). Never runs a scanner.
import { api } from '../api.js';
import { t, addStrings, getLang } from '../i18n.js';
import { h, clear, icon, pageHead, tabs, kv, drawer } from '../ui.js';

addStrings({
  'sec.desc': ['What was security-tested in LAC, with which tools, what was fixed, and what is still untested or accepted as risk. Read-only: results come from the stored evidence of the last assessment.',
    'LAC 에서 무엇을 어떤 도구로 보안 검사했는지, 무엇을 고쳤고 무엇이 미검사·수용 위험으로 남았는지 보여줍니다. 읽기 전용이며 마지막 평가의 저장된 증거를 표시합니다.'],
  'sec.tab.trust': ['Trust Center', '신뢰 센터'], 'sec.tab.detail': ['Assurance detail', '검증 상세'],
  'sec.none': ['No security assessment has been recorded for this installation. Nothing is shown as passed.', '이 설치본에 기록된 보안 평가가 없습니다. 통과로 표시된 항목이 없습니다.'],
  'sec.build_ok': ['The running build matches the assessed build', '실행 중인 빌드가 평가된 빌드와 일치합니다'],
  'sec.build_changed': ['The code changed after the assessment — these results may not apply to the running build', '평가 이후 코드가 변경되었습니다 — 이 결과가 현재 빌드에 해당하지 않을 수 있습니다'],
  'sec.build_unknown': ['No integrity record — the assessed build cannot be compared', '무결성 기록이 없어 평가 빌드와 비교할 수 없습니다'],
  'sec.product': ['Product', '제품'], 'sec.date': ['Assessed', '평가일'], 'sec.commit': ['Assessed commit', '평가 커밋'], 'sec.hashed_commit': ['Hashed release commit', '해시 기준 커밋'], 'sec.assessor': ['Performed by', '수행 주체'],
  'sec.env': ['Environment', '환경'], 'sec.areas': ['10 verification areas', '10개 검증 영역'], 'sec.area': ['Area', '영역'], 'sec.tools': ['Tools', '도구'],
  'sec.status': ['Status', '상태'], 'sec.result': ['Result', '결과'], 'sec.scope': ['Scope', '범위'], 'sec.limits': ['Limits', '한계'],
  'sec.findings': ['Findings', '발견 사항'], 'sec.by_sev': ['Findings by severity', '위험도별 발견 사항'], 'sec.fixed': ['fixed and retested', '수정·재검사 완료'],
  'sec.residual': ['Residual risks', '잔여 위험'], 'sec.untested': ['Not tested / blocked / not applicable', '미검사·차단·해당 없음'],
  'sec.integrity': ['Release integrity (SHA-256)', '릴리스 무결성 (SHA-256)'], 'sec.files': ['Files', '파일 수'], 'sec.sums': ['SHA256SUMS hash', 'SHA256SUMS 해시'],
  'sec.fp_assessed': ['lac/ fingerprint (assessed)', 'lac/ 지문 (평가 시)'], 'sec.fp_running': ['lac/ fingerprint (running)', 'lac/ 지문 (실행 중)'],
  'sec.verify_hint': ['Check the files yourself: sha256sum -c docs/security-evidence/SHA256SUMS', '직접 확인: sha256sum -c docs/security-evidence/SHA256SUMS'],
  'sec.severity': ['Severity', '위험도'], 'sec.component': ['Component', '구성 요소'], 'sec.state': ['State', '처리'], 'sec.retest': ['Retest', '재검사'],
  'sec.commit_fix': ['Fix commit', '수정 커밋'], 'sec.regression': ['Regression checks after the fixes', '수정 후 회귀 검증'],
  'sec.reports': ['Reports', '보고서'], 'sec.reports_txt': ['Public: docs/SECURITY_AND_TRUST.md · Internal (with reproduction details): docs/SECURITY_ASSURANCE_REPORT.md · Raw scanner output stays on the assessing machine and is not published.',
    '공개: docs/SECURITY_AND_TRUST.md · 내부(재현 세부 포함): docs/SECURITY_ASSURANCE_REPORT.md · 스캐너 원본 출력은 평가 장비에만 보관하며 공개하지 않습니다.'],
  'sec.state.fixed': ['Fixed', '수정됨'], 'sec.assessment': ['Assessment', '평가 정보'],
  'sec.other_items': ['Residual risks and untested items', '잔여 위험·미검사 항목'], 'sec.helper': ['Root helper version', 'root 헬퍼 버전'], 'sec.legend': ['PASS counts only areas whose criteria were met with evidence. Accepted risks, untested and blocked items are never counted as PASS.',
    'PASS 는 증거로 기준을 충족한 영역만 셉니다. 수용 위험·미검사·차단 항목은 PASS 에 포함하지 않습니다.'],
});

const STATUS_CLS = { 'PASS': 'ok', 'FAIL': 'err', 'BLOCKED': 'warn', 'RETEST REQUIRED': 'warn', 'DEFERRED': 'warn', 'MITIGATED': 'perm-req', 'ACCEPTED RISK': 'perm-req', 'NOT TESTED': '', 'N/A': '' };
const SEV_CLS = { Critical: 'err', High: 'err', Medium: 'warn', Low: 'info', Informational: '' };
const SEVS = ['Critical', 'High', 'Medium', 'Low', 'Informational'];
const status = s => h('span.badge', { class: STATUS_CLS[s] ?? '' }, s);
const sev = s => h('span.badge', { class: SEV_CLS[s] ?? '' }, s);
const L = pair => (Array.isArray(pair) ? pair[getLang() === 'ko' ? 1 : 0] : pair) || '—';
const pair = (badge, n) => h('span.row.nowrap', { style: { gap: '6px' } }, badge, h('b', String(n)));
const short = c => (c ? h('code', c.slice(0, 12)) : '—');

export async function render(root) {
  const d = await api.get('/api/security');
  root.append(pageHead('shieldcheck', t('nav.security'), t('sec.desc')));
  if (!d.available) { root.append(h('div.card', h('div.card-body', h('div.why', icon('info'), t('sec.none'))))); return {}; }
  const body = h('div.stack');
  root.append(tabs([{ id: 'trust', label: t('sec.tab.trust'), icon: 'shieldcheck' }, { id: 'detail', label: t('sec.tab.detail'), icon: 'list' }], id => draw(id)), body);
  const integ = d.integrity || {};
  const build = () => !integ.lac_fingerprint ? h('span.badge.warn', t('sec.build_unknown'))
    : d.build_matches ? h('span.badge.ok', t('sec.build_ok')) : h('span.badge.warn', t('sec.build_changed'));

  function areaDrawer(a) {
    drawer({ title: `${a.id} · ${L(a.name)}`, iconName: 'shieldcheck', body: [kv([[t('sec.status'), status(a.status)],
      [t('sec.tools'), a.tools.map(([n, v]) => h('span.chip.static.mono', v ? `${n} ${v}` : n))], [t('sec.scope'), L(a.scope)], [t('sec.result'), L(a.result)], [t('sec.limits'), L(a.limits)]])] });
  }
  function trust() {
    const tally = list => list.reduce((m, x) => ({ ...m, [x]: (m[x] || 0) + 1 }), {});
    const counts = tally(d.areas.map(a => a.status)), other = tally([...d.residual, ...d.not_tested].map(r => r.state));
    const sevCount = Object.fromEntries(SEVS.map(s => [s, d.findings.filter(f => f.severity === s).length]));
    const fixed = d.findings.filter(f => f.state === 'fixed' && f.retest === 'PASS').length;
    return [
      h('div.card', h('div.card-head', h('h3', icon('info'), t('sec.assessment')), h('div.actions', build())),
        h('div.card-body', kv([[t('sec.product'), d.product], [t('sec.date'), d.assessed_at], [t('sec.commit'), short(d.assessed_commit || integ.commit)],
          [t('sec.assessor'), L(d.assessor)], [t('sec.env'), L(d.environment)]]), h('p.small.muted', L(d.disclaimer)))),
      h('div.grid.c2',
        h('div.card', h('div.card-head', h('h3', icon('shieldcheck'), t('sec.areas'))), h('div.card-body', h('div.row', Object.entries(counts).map(([s, n]) => pair(status(s), n))),
          h('div.section-title', t('sec.other_items')), h('div.row', Object.entries(other).map(([s, n]) => pair(status(s), n))),
          h('p.tiny.muted', t('sec.legend')))),
        h('div.card', h('div.card-head', h('h3', icon('alert'), t('sec.by_sev'))), h('div.card-body', h('div.row', SEVS.map(s => pair(sev(s), sevCount[s]))),
          h('p.tiny.muted', `${fixed}/${d.findings.length} ${t('sec.fixed')}`)))),
      h('div.card', h('div.card-head', h('h3', icon('list'), t('sec.areas'))), h('div.card-body.flush', h('div.table-wrap', h('table.t', { style: { minWidth: '820px' } },
        h('thead', h('tr', h('th', '#'), h('th', t('sec.area')), h('th', t('sec.tools')), h('th', t('sec.status')), h('th', t('sec.result')))),
        h('tbody', d.areas.map(a => h('tr', { class: 'clickable', tabindex: 0, onclick: () => areaDrawer(a), onkeydown: e => { if (e.key === 'Enter') areaDrawer(a); } },
          h('td.mono.nowrap', a.id), h('td', h('div.name', L(a.name))), h('td.small', a.tools.map(x => x[0]).join(', ')), h('td', status(a.status)), h('td.small', L(a.result))))))))),
      h('div.grid.c2',
        h('div.card', h('div.card-head', h('h3', icon('alert'), t('sec.residual'))), h('div.card-body', h('div.stack', d.residual.map(r =>
          h('div', h('div.row', h('code.small', r.id), sev(r.severity), status(r.state), h('b.small', L(r.title))), h('p.small.muted', L(r.detail))))))),
        h('div.card', h('div.card-head', h('h3', icon('info'), t('sec.untested'))), h('div.card-body', h('div.stack', d.not_tested.map(r =>
          h('div', h('div.row', status(r.state), h('b.small', L(r.title))), h('p.small.muted', L(r.reason)))))))),
      h('div.card', h('div.card-head', h('h3', icon('fingerprint'), t('sec.integrity')), h('div.actions', build())), h('div.card-body',
        kv([[t('sec.hashed_commit'), integ.commit ? h('code', integ.commit) : '—'], [t('sec.files'), integ.files ?? '—'], [t('sec.sums'), integ.sums_sha256 ? h('code.small', integ.sums_sha256) : '—'],
          [t('sec.fp_assessed'), integ.lac_fingerprint ? h('code.small', integ.lac_fingerprint) : '—'], [t('sec.fp_running'), h('code.small', d.running_fingerprint)]]),
        h('p.tiny.muted', t('sec.verify_hint')))),
    ];
  }
  function findingDrawer(f) {
    drawer({ title: `${f.id} · ${L(f.title)}`, iconName: 'alert', body: [kv([[t('sec.severity'), sev(f.severity)], [t('sec.component'), f.component],
      [t('sec.state'), h('span.badge.ok', t('sec.state.' + f.state))], [t('sec.retest'), status(f.retest)], [t('sec.commit_fix'), short(f.fixed_in)]]), h('p', L(f.detail))] });
  }
  function detail() {
    const rg = d.regression || {};
    return [
      h('div.card', h('div.card-head', h('h3', icon('alert'), t('sec.findings'))), h('div.card-body.flush', h('div.table-wrap', h('table.t', { style: { minWidth: '820px' } },
        h('thead', h('tr', h('th', 'ID'), h('th', t('sec.severity')), h('th', t('sec.component')), h('th', t('sec.findings')), h('th', t('sec.state')), h('th', t('sec.retest')), h('th', t('sec.commit_fix')))),
        h('tbody', d.findings.map(f => h('tr', { class: 'clickable', tabindex: 0, onclick: () => findingDrawer(f), onkeydown: e => { if (e.key === 'Enter') findingDrawer(f); } },
          h('td.mono.nowrap', f.id), h('td', sev(f.severity)), h('td.small', f.component), h('td', h('div.name.small', L(f.title))),
          h('td', h('span.badge.ok', t('sec.state.' + f.state))), h('td', status(f.retest)), h('td', short(f.fixed_in))))))))),
      h('div.card', h('div.card-head', h('h3', icon('check'), t('sec.regression'))), h('div.card-body', kv([['pytest', rg.pytest], [t('sec.helper'), h('code', d.helper_version || '—')],
        ['root (verify_privileged)', rg.privileged], ['UI (Playwright)', rg.ui]]))),
      h('div.card', h('div.card-head', h('h3', icon('book'), t('sec.reports'))), h('div.card-body', h('p.small', t('sec.reports_txt')))),
    ];
  }
  const draw = id => clear(body, id === 'detail' ? detail() : trust());
  draw('trust');
  return {};
}
