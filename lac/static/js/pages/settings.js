import { api } from '../api.js';
import { t, addStrings, getLang, setLang } from '../i18n.js';
import { h, icon, pageHead, toast, cmdLine } from '../ui.js';

addStrings({
  'set.desc': ['LAC administrator account, privileged helper status and where LAC keeps its data.', 'LAC 관리자 계정, 권한 헬퍼 상태, LAC 데이터 저장 위치입니다.'],
  'set.account': ['Administrator account', '관리자 계정'], 'set.current_pw': ['Current password', '현재 비밀번호'], 'set.change_pw': ['Change password', '비밀번호 변경'],
  'set.pw_changed': ['Password changed', '비밀번호가 변경되었습니다'], 'set.helper': ['Privileged helper', '권한 헬퍼'], 'set.installed': ['Installed', '설치됨'],
  'set.usable': ['Usable (sudo rule)', '사용 가능 (sudo 규칙)'], 'set.current': ['Matches this version', '현재 버전과 일치'], 'set.app': ['Application', '애플리케이션'],
  'set.bind': ['Listening on', '수신 주소'], 'set.data_dir': ['Data directory', '데이터 폴더'], 'set.app_user': ['Runs as', '실행 계정'], 'set.core': ['Core version', '코어 버전'],
  'set.prefs': ['Preferences', '환경 설정'], 'set.language': ['Language', '언어'], 'set.install_cmd': ['Install or update the helper (once, as an administrator):', '헬퍼 설치·갱신 (관리자 권한으로 한 번):'],
  'set.security': ['Security model', '보안 모델'],
  'set.sec1': ['The web app runs as the normal account above — never as root.', '웹 앱은 위의 일반 계정으로 실행되며 root 로 실행되지 않습니다.'],
  'set.sec2': ['Root actions go through one root-owned helper with its own sudo rule; it accepts only registered actions and re-validates them.', 'root 작업은 root 소유 헬퍼 하나를 통해서만 실행되며, 헬퍼 전용 sudo 규칙을 사용하고 등록된 작업만 받아 다시 검증합니다.'],
  'set.sec3': ['Passwords are passed through stdin, never on a command line, and never stored in Audit.', '비밀번호는 stdin 으로 전달되며 명령줄이나 감사 기록에 남지 않습니다.'],
  'set.sec4': ['The server listens on 127.0.0.1 only; sessions use HttpOnly cookies and a CSRF token.', '서버는 127.0.0.1 에서만 수신하며 세션은 HttpOnly 쿠키와 CSRF 토큰을 사용합니다.'],
  'set.account_d': ['The LAC sign-in is separate from Linux accounts. It is stored as a scrypt hash.', 'LAC 로그인 계정은 리눅스 계정과 별개이며 scrypt 해시로 저장됩니다.'],
  'set.prefs_d': ['Stored in this browser only.', '이 브라우저에만 저장됩니다.'], 'set.theme': ['Theme', '테마'], 'set.light': ['Light', '라이트'], 'set.dark': ['Dark', '다크'],
  'set.helper_d': ['Root-owned program that runs privileged actions after re-validating them.', '권한 작업을 다시 검증한 뒤 실행하는 root 소유 프로그램입니다.'],
  'set.app_d': ['Where this LAC instance runs and keeps its data.', '이 LAC 인스턴스가 실행되는 위치와 데이터 저장 위치입니다.'],
  'set.security_d': ['How LAC keeps root access narrow.', 'LAC 가 root 권한을 최소한으로 유지하는 방법입니다.'],
});
const yn = v => v ? h('span.badge.ok', t('yes')) : h('span.badge.err', t('no'));
const row = (k, v) => h('div.s-row', h('span', k), v);

export async function render(root, ctx) {
  const m = ctx.meta, hs = m.helper;
  const cur = h('input', { type: 'password', autocomplete: 'current-password' }), n1 = h('input', { type: 'password', autocomplete: 'new-password' }), n2 = h('input', { type: 'password', autocomplete: 'new-password' });
  const pwForm = h('form.card.card-body', { style: { padding: '18px' }, onsubmit: async e => {
    e.preventDefault();
    if (n1.value !== n2.value) return toast(t('pw_mismatch'), '', 'error');
    try { await api.post('/api/password', { current: cur.value, new: n1.value }); toast(t('set.pw_changed'), '', 'success'); e.target.reset(); }
    catch (err) { toast(t('status.failed'), err.detail, 'error'); }
  } }, h('div.field', h('label', t('set.current_pw')), cur), h('div.form-grid', h('div.field', h('label', t('new_password')), n1), h('div.field', h('label', t('password_repeat')), n2)),
    h('div', h('button.btn.primary', { type: 'submit' }, icon('key', 'sm'), t('set.change_pw'))));
  const theme = h('div.seg', ['light', 'dark'].map(th => h('button', { class: document.documentElement.dataset.theme === th ? 'on' : '',
    onclick: e => { document.documentElement.dataset.theme = th; localStorage.setItem('lac.theme', th); window.dispatchEvent(new Event('lac:theme'));
      [...e.target.parentNode.children].forEach(b => b.classList.toggle('on', b === e.target)); } }, t('set.' + th))));
  const sections = [
    ['account', 'key', t('set.account'), t('set.account_d'), pwForm],
    ['prefs', 'sliders', t('set.prefs'), t('set.prefs_d'), h('div.s-rows',
      row(t('set.language'), h('div.seg', [['ko', '한국어'], ['en', 'English']].map(([v, l]) => h('button', { class: getLang() === v ? 'on' : '', onclick: () => { setLang(v); location.reload(); } }, l)))),
      row(t('set.theme'), theme))],
    ['helper', 'shield', t('set.helper'), t('set.helper_d'), h('div.stack', { style: { gap: '12px' } },
      h('div.s-rows', row(t('set.installed'), yn(hs.installed)), row(t('set.usable'), yn(hs.usable)), row(t('set.current'), yn(hs.current)),
        hs.version ? row('helper', h('span.mono.small', hs.version.slice(0, 16))) : null, hs.detail ? row('detail', h('span.small', hs.detail)) : null),
      h('p.small.muted', { style: { margin: 0 } }, t('helper_explain')), h('div.small', t('set.install_cmd')), cmdLine('sudo bash scripts/setup-privileged.sh', 'edu', '$'))],
    ['app', 'server', t('set.app'), t('set.app_d'), h('div.s-rows', row(t('set.app_user'), h('b', m.app_user)), row(t('set.bind'), h('span.mono', m.bind)),
      row(t('set.data_dir'), h('span.mono.small', m.data_dir)), row(t('set.core'), h('span.mono.small', m.core_version.slice(0, 16))), row('host', `${m.host} · ${m.os}`))],
    ['security', 'shieldcheck', t('set.security'), t('set.security_d'), h('div.s-rows', ['set.sec1', 'set.sec2', 'set.sec3', 'set.sec4'].map(k =>
      h('div.s-row', icon('check', 'sm'), h('span', { style: { textAlign: 'left' } }, t(k)))))],
  ];
  const nav = h('nav.s-nav', sections.map(([id, ic, title], i) => h('a', { href: `#s-${id}`, class: i ? '' : 'on',
    onclick: e => { e.preventDefault(); document.getElementById(`s-${id}`).scrollIntoView({ behavior: 'smooth' }); nav.querySelectorAll('a').forEach(a => a.classList.toggle('on', a === e.currentTarget)); } },
    icon(ic), title)));
  root.append(pageHead('cog', t('nav.settings'), t('set.desc')), h('div.settings', nav,
    h('div', sections.map(([id, , title, desc, body]) => h('section.s-section', { id: `s-${id}` }, h('div', h('h2', title), h('p', desc)), body)))));
  return {};
}
