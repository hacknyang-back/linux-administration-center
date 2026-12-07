// App shell: auth screen, sidebar + inset content frame, breadcrumb, command palette, activity panel,
// status bar (last executed command), hash router and the global rollback bar.
import { api, setCsrf } from './api.js';
import { t, setLang, getLang, addStrings } from './i18n.js';
import { h, clear, icon, drawer, toast, cmdLine, statusBadge, fmt, setPageContext } from './ui.js';
import { history, rollbackControls } from './actions.js';
import { openPalette } from './palette.js';

addStrings({
  activity: ['Activity', '활동'], 'act.empty': ['Nothing has run yet. Every action you run appears here with its exact commands.', '아직 실행한 작업이 없습니다. 실행한 모든 작업이 정확한 명령과 함께 여기에 표시됩니다.'],
  live_preview: ['live preview', '실시간 미리보기'], 'sb.none': ['No commands run in this session yet', '이 세션에서 아직 실행한 명령이 없습니다'],
  'sb.last': ['Last command', '마지막 명령'], console: ['Console', '콘솔'],
  'login.h': ['Every click is a real Linux command.', '모든 클릭은 실제 리눅스 명령입니다.'],
  'login.p': ['Administer this Ubuntu machine from the browser — and see exactly which command runs, what it printed and how the result was verified.',
    '브라우저에서 이 Ubuntu 컴퓨터를 관리하세요. 어떤 명령이 실행되고, 무엇을 출력했고, 결과를 어떻게 검증했는지 그대로 보여 줍니다.'],
  'login.f1': ['Runs as a normal account', '일반 계정으로 실행'], 'login.f2': ['Root only through a verified helper', 'root 는 검증된 헬퍼로만'], 'login.f3': ['Every action audited', '모든 작업 감사 기록'],
  'login.welcome': ['Welcome back', '다시 오신 것을 환영합니다'], 'lt.will': ['will run', '실행 예정'], 'lt.verify': ['verified', '검증'],
});

export const NAV = [
  { section: 'nav.s.overview', items: [['dashboard', 'dashboard']] },
  { section: 'nav.s.identity', items: [['users', 'user'], ['groups', 'users'], ['permissions', 'key']] },
  { section: 'nav.s.network', items: [['network', 'network'], ['firewall', 'shield']] },
  { section: 'nav.s.system', items: [['processes', 'activity'], ['services', 'server'], ['logs', 'logs'], ['packages', 'package'], ['scheduler', 'clock']] },
  { section: 'nav.s.data', items: [['storage', 'disk'], ['encryption', 'lock'], ['compression', 'archive'], ['backup', 'save'], ['integrity', 'fingerprint']] },
  { section: 'nav.s.learn', items: [['guide', 'book'], ['audit', 'history']] },
  { section: 'nav.s.tools', items: [['terminal', 'terminal'], ['settings', 'cog']] },
];
const PAGE = Object.fromEntries(NAV.flatMap(s => s.items.map(([id, ic]) => [id, { section: s.section, icon: ic }])));

const state = { meta: null, page: null, user: null };
const root = document.getElementById('app');

function applyTheme(th) { document.documentElement.dataset.theme = th; localStorage.setItem('lac.theme', th); }
applyTheme(localStorage.getItem('lac.theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
function toggleTheme() { applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'); window.dispatchEvent(new Event('lac:theme')); }
const logoMark = () => h('div.logo', icon('mark'));

// ---------------------------------------------------------------- auth screen
function authScreen(setup) {
  const user = h('input', { type: 'text', autocomplete: 'username', value: setup ? 'admin' : '' });
  const pw = h('input', { type: 'password', autocomplete: setup ? 'new-password' : 'current-password' });
  const pw2 = h('input', { type: 'password', autocomplete: 'new-password' });
  const err = h('div.err.small', { style: { color: 'var(--err)', minHeight: '20px' } });
  const btn = h('button.btn.primary', { type: 'submit' }, setup ? t('create_admin') : t('login'), icon('arrowright', 'sm'));
  const form = h('form', { onsubmit: async e => {
    e.preventDefault(); err.textContent = '';
    if (setup && pw.value !== pw2.value) { err.textContent = t('pw_mismatch'); return; }
    if (setup && !/^[A-Za-z0-9_.-]{3,32}$/.test(user.value.trim())) { err.textContent = t('setup_user_hint'); return; }
    if (setup && (Array.from(pw.value).length < 8 || Array.from(pw.value).length > 256)) { err.textContent = t('setup_pw_hint'); return; }
    btn.disabled = true;
    try {
      const r = await api.post(setup ? '/api/setup' : '/api/login', { username: user.value.trim(), password: pw.value });
      setCsrf(r.csrf); state.user = r.user; boot();
    } catch (ex) {
      const d = String(ex.detail || '');
      err.textContent = d.startsWith('locked:') ? t('login_locked', { s: d.split(':')[1] }) : setup ? d : t('login_failed');
      btn.disabled = false;
    }
  } },
  h('div.field', h('label', t('username')), user), h('div.field', h('label', t('password')), pw),
  setup ? h('div.field', h('label', t('password_repeat')), pw2) : null,
  setup ? h('p.small.muted', t('setup_hint')) : null, err, btn);
  const term = h('div.login-term', h('div.lt-head', h('i'), h('i'), h('i')), h('div.lt-body',
    h('div', h('span.c', `# ${t('lt.will')}`)), h('div', h('span.p', '$ '), 'sudo useradd -m -s /bin/bash alice'),
    h('div', h('span.p', '$ '), "printf 'alice:••••' | sudo chpasswd"),
    h('div', h('span.c', `# ${t('lt.verify')}`)), h('div', h('span.p', '$ '), 'getent passwd alice  ', h('span.ok', '✓'))));
  clear(root, h('div.login-wrap',
    h('div.login-art', h('div.brand', logoMark(), h('div.wordmark', 'LAC', h('span', 'Console'))),
      h('div', h('h2', t('login.h')), h('p', t('login.p')), term),
      h('div.foot', h('span', icon('user'), t('login.f1')), h('span', icon('shieldcheck'), t('login.f2')), h('span', icon('history'), t('login.f3')))),
    h('div.login-side', h('div.login-card',
      h('h1', setup ? t('first_setup') : t('login.welcome')), h('p', setup ? t('setup_hint') : t('sign_in')), form,
      h('div.l-foot', langToggle(), themeButton())))));
  setTimeout(() => (setup ? pw : user).focus(), 50);
}

function themeButton() {
  return h('button.btn.ghost.icon.keep', { title: t('theme'), 'aria-label': t('theme'), onclick: e => { toggleTheme(); clear(e.currentTarget, icon(document.documentElement.dataset.theme === 'dark' ? 'sun' : 'moon')); } },
    icon(document.documentElement.dataset.theme === 'dark' ? 'sun' : 'moon'));
}
function langToggle() {
  return h('div.btn-group', ['ko', 'en'].map(l => h('button.btn.sm', { class: getLang() === l ? 'on' : '', onclick: () => { setLang(l); location.reload(); } }, l === 'ko' ? '한국어' : 'English')));
}

// ---------------------------------------------------------------- shell
let mainEl, topHelper, rbBar, navEl, crumbEl, sbLast, hostDot, app;
function shell() {
  const m = state.meta;
  navEl = h('nav.nav', NAV.map(sec => [h('div.section', t(sec.section)),
    sec.items.map(([id, ic]) => h('a', { href: `#/${id}`, 'data-id': id, title: t('nav.' + id), onclick: () => app.classList.remove('nav-open') }, icon(ic), h('span.lbl', t('nav.' + id))))]));
  mainEl = h('main.main', { tabindex: '-1' });
  topHelper = h('span');
  crumbEl = h('div.crumb');
  hostDot = h('span.dot');
  sbLast = h('button.sb-last', { onclick: openActivity, title: t('cli_history') });
  app = h('div.app',
    h('aside.sidebar',
      h('div.brand', logoMark(), h('div.wordmark', 'LAC', h('span', 'Console'))),
      h('button.host-card', { onclick: () => { location.hash = '#/dashboard'; }, title: `${m.host} · ${m.os}` },
        h('span.hc-icon', icon('server', 'sm'), hostDot), h('span.hc-text', h('b', m.host), h('small', m.os)), icon('chevrons', 'sm')),
      h('button.search-trigger', { onclick: palette, title: t('pal.trigger') }, icon('search', 'sm'), h('span.lbl', t('pal.trigger')), h('kbd', 'Ctrl K')),
      navEl,
      h('div.side-foot', h('div.who', h('span.avatar', (state.user || 'a').slice(0, 1)), h('span', state.user || '')),
        themeButton(),
        h('button.btn.ghost.icon', { title: t('logout'), 'aria-label': t('logout'), onclick: logout }, icon('logout')))),
    h('div.frame',
      h('header.topbar',
        h('button.btn.ghost.icon.sm.menu-btn', { title: t('toggle_nav'), 'aria-label': t('toggle_nav'), onclick: toggleNav }, icon('sidebar', 'sm')),
        h('span.vsep.hide-sm'), crumbEl, h('div.spacer'), topHelper,
        h('button.btn.ghost.sm', { onclick: openActivity, title: t('cli_history') }, icon('history', 'sm'), h('span.hide-sm', t('activity'))),
        h('span.hide-sm', langToggle())),
      mainEl,
      h('footer.statusbar', sbLast,
        h('span.sb-item', icon('user', 'sm'), `${m.app_user}@${m.host}`), h('span.sb-item', icon('globe', 'sm'), m.bind))),
    h('div.nav-backdrop', { onclick: () => app.classList.remove('nav-open') }));
  app.classList.toggle('nav-collapsed', localStorage.getItem('lac.nav') === 'rail');
  clear(root, app);
  renderHelperBadge();
  renderLast(null);
  api.get('/api/audit', { limit: 1 }).then(d => d.items[0] && renderLast(d.items[0])).catch(() => {});
}
function toggleNav() {
  if (matchMedia('(max-width: 860px)').matches) return app.classList.toggle('nav-open');
  localStorage.setItem('lac.nav', app.classList.toggle('nav-collapsed') ? 'rail' : 'full');
}
async function logout() { await api.post('/api/logout'); location.hash = ''; location.reload(); }
function palette() {
  openPalette({
    pages: NAV.flatMap(s => s.items.map(([id, ic]) => ({ label: t('nav.' + id), sub: t(s.section), icon: ic, href: `#/${id}` }))),
    commands: [{ label: t('pal.theme'), icon: 'moon', run: toggleTheme }, { label: t('pal.lang'), icon: 'globe', run: () => { setLang(getLang() === 'ko' ? 'en' : 'ko'); location.reload(); } },
      { label: t('activity'), sub: t('cli_history'), icon: 'history', run: openActivity }, { label: t('pal.sidebar'), icon: 'sidebar', run: toggleNav },
      { label: t('logout'), icon: 'logout', run: logout }],
  });
}
function renderHelperBadge() {
  const hs = state.meta.helper;
  hostDot.className = 'dot ' + (hs.usable && hs.current ? 'ok' : hs.usable ? 'warn' : 'perm');
  clear(topHelper, hs.usable ? (hs.current ? h('span.badge.ok', { title: t('helper_ok_tip') }, h('span.hide-sm', t('helper_ok')))
    : h('span.badge.warn', { title: t('helper_outdated_tip') }, h('span.hide-sm', t('helper_outdated'))))
    : h('span.badge.perm-req', { title: t('helper_missing_tip') }, h('span.hide-sm', t('helper_missing'))));
}
const cls = { success: 'ok', failed: 'err', invalid: 'err', no_change: 'info', permission_required: 'perm' };
function renderLast(r) {
  if (!r) return clear(sbLast, icon('terminal', 'sm'), h('span', t('sb.none')));
  const s = (r.steps || [])[0];
  const cmd = s ? (s.kind === 'api' ? (s.api || s.display) : s.display) : (r.cli || [])[0] || r.action;
  clear(sbLast, h('span.dot', { class: cls[r.status] || 'warn' }), h('span', t('sb.last') + ':'), h('code', (s && s.privileged ? '# ' : '$ ') + cmd), h('span', `· ${r.title || r.action}`));
}
export function helperNotice() {
  const hs = state.meta.helper;
  if (hs.usable && hs.current) return null;
  return h('div.helper-warning', icon('lock'), h('span', hs.usable ? t('helper_outdated_tip') : t('helper_missing_tip')),
    h('code.small', 'sudo bash scripts/setup-privileged.sh'));
}

// ---------------------------------------------------------------- activity panel (what really ran)
async function openActivity() {
  const body = h('div', h('div.loading', h('span.spinner')));
  drawer({ title: t('activity'), iconName: 'history', body });
  let rows = [];
  try { rows = (await api.get('/api/audit', { limit: 60 })).items; } catch { rows = []; }
  const ic = { success: 'check', failed: 'x', invalid: 'x', no_change: 'info', permission_required: 'lock' };
  const dc = { success: 'ok', failed: 'err', invalid: 'err', no_change: 'info', permission_required: 'perm-req' };
  clear(body, h('p.small.muted', { style: { marginTop: 0 } }, t('cli_history_desc')),
    rows.length ? h('div.feed', rows.map(r => h('div.feed-item',
      h('span.f-dot', { class: dc[r.status] || 'warn' }, icon(ic[r.status] || 'alert')),
      h('div', h('div.f-title', h('b', r.title || r.action), statusBadge(r.status), r.privileged ? h('span.badge.outline', 'root') : null),
        h('div.f-meta', h('span', fmt.time(r.ts)), h('span.mono', r.action), h('a', { href: `#/audit?id=${r.id}` }, `#${r.id}`)),
        (r.steps || []).map(s => cmdLine(s.kind === 'api' ? (s.api || s.display) : s.display, s.kind === 'api' ? 'api' : 'exec', s.kind === 'api' ? 'API' : (s.privileged ? '#' : '$'))),
        (r.cli || []).map(c => cmdLine(c, 'edu')))))) : h('div.empty', icon('terminal'), t('act.empty')));
}

// ---------------------------------------------------------------- rollback bar
let rbTimer = null;
async function refreshRollbacks() {
  let pend = [];
  try { pend = (await api.get('/api/rollbacks')).pending; } catch { return; }
  showRollbackBar(pend[0] ? { id: pend[0].id, deadline: pend[0].deadline, title: pend[0].title } : null);
}
function showRollbackBar(rb) {
  if (rbBar) rbBar.remove(); rbBar = null;
  clearTimeout(rbTimer);
  if (!rb) return;
  rbBar = h('div.rollback-bar', icon('alert'), h('b', t('rollback_pending')), h('span.small', rb.title || ''), h('div', { style: { flex: 1 } }),
    rollbackControls(rb, () => showRollbackBar(null)));
  mainEl.prepend(rbBar);
  rbTimer = setTimeout(refreshRollbacks, Math.max(1000, (rb.deadline - Date.now() / 1000 + 2) * 1000));
}
window.addEventListener('lac:rollback', e => showRollbackBar({ ...e.detail, title: '' }));
window.addEventListener('lac:rollback-cleared', () => showRollbackBar(null));

// ---------------------------------------------------------------- router
async function route() {
  const [path, qs] = (location.hash.slice(2) || 'dashboard').split('?');
  const id = path.split('/')[0] || 'dashboard';
  const params = Object.fromEntries(new URLSearchParams(qs || ''));
  const pg = PAGE[id] || { section: '', icon: 'info' };
  navEl.querySelectorAll('a').forEach(a => a.classList.toggle('active', a.dataset.id === id));
  clear(crumbEl, pg.section ? [h('span.hide-sm', t(pg.section)), h('span.sep.hide-sm', '/')] : null, h('b', t('nav.' + id)));
  setPageContext(pg.section ? t(pg.section) : '', pg.icon);
  if (state.page && state.page.destroy) state.page.destroy();
  state.page = null;
  clear(mainEl, h('div.loading', h('span.spinner'), ' ', t('loading')));
  document.title = `${t('nav.' + id)} · LAC`;
  try {
    const mod = await import(`./pages/${id}.js`);
    const container = h('div');
    clear(mainEl, helperNotice(), container);
    mainEl.scrollTop = 0;
    state.page = (await mod.render(container, { meta: state.meta, params, refreshMeta })) || {};
    refreshRollbacks();
  } catch (e) {
    console.error(e);
    clear(mainEl, h('div', h('div.card', h('div.card-body', h('div.empty', icon('alert'), h('div', t('page_error')), h('pre.code.plain', { style: { textAlign: 'left', marginTop: '10px' } }, String(e.stack || e)))))));
  }
}
async function refreshMeta() { state.meta = await api.get('/api/meta'); renderHelperBadge(); return state.meta; }
window.addEventListener('hashchange', route);
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') app?.classList.remove('nav-open');
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && state.meta) { e.preventDefault(); palette(); }
});
window.addEventListener('lac:action-done', e => {
  if (e.detail && e.detail.status) renderLast(e.detail);
  if (state.page && state.page.refresh) state.page.refresh();
});
window.addEventListener('lac:logout', () => { if (state.user) { state.user = null; toast(t('session_expired'), '', 'warn'); boot(); } });

// ---------------------------------------------------------------- boot
async function boot() {
  document.documentElement.lang = getLang();
  let s;
  try { s = await api.get('/api/session'); } catch (e) { clear(root, h('div.loading', icon('alert'), t('server_unreachable'))); return; }
  if (s.setup_required) return authScreen(true);
  if (!s.authenticated) return authScreen(false);
  setCsrf(s.csrf); state.user = s.user;
  state.meta = await api.get('/api/meta');
  shell();
  route();
}
boot();
export { state, history };
