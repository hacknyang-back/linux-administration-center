import { api, getTarget } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, card, toast } from '../ui.js';

addStrings({
  'term.desc': ['A real shell (PTY over WebSocket) running as the LAC account — not root. Use sudo inside it as you normally would. Opening it requires your LAC password again.',
    'LAC 계정으로 실행되는 실제 셸(WebSocket 위의 PTY)입니다 — root 가 아닙니다. 필요하면 평소처럼 sudo 를 사용하세요. 열 때 LAC 비밀번호를 다시 입력해야 합니다.'],
  'term.reauth': ['Confirm your password to open a terminal', '터미널을 열려면 비밀번호를 다시 확인하세요'], 'term.open': ['Open terminal', '터미널 열기'],
  'term.closed': ['Terminal session closed', '터미널 세션이 종료되었습니다'], 'term.reconnect': ['New session', '새 세션'], 'term.as': ['Runs as', '실행 계정'],
  'term.bad_pw': ['Wrong password', '비밀번호가 틀렸습니다'], 'term.locked': ['Too many attempts — try later', '시도가 너무 많습니다 — 나중에 다시 시도하세요'],
  'term.connected': ['Connected', '연결됨'], 'term.notes': ['Session notes', '세션 안내'], 'term.note1': ['Idle sessions close automatically; start and end are recorded in Audit.', '유휴 세션은 자동 종료되며 시작·종료가 감사 기록에 남습니다.'],
  'term.remote': ['Remote: the terminal runs `ssh` from the manager to {name} as {user}, with LAC\'s key and trusted host keys only.', '원격: 관리 서버에서 {name} 으로 {user} 계정으로 `ssh` 를 실행합니다 (LAC 키, 신뢰한 호스트 키만 사용).'],
  'term.note2': ['Commands typed here are not parsed or logged by LAC (just like SSH).', '여기서 입력한 명령은 LAC 가 해석하거나 기록하지 않습니다 (SSH 와 동일).'],
});

const cssVar = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
let libs = null;
function loadLibs() {
  if (libs) return libs;
  const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = '/static/vendor/xterm.css'; document.head.append(css);
  const script = src => new Promise((res, rej) => { const s = document.createElement('script'); s.src = src; s.onload = res; s.onerror = rej; document.head.append(s); });
  libs = script('/static/vendor/xterm.js').then(() => script('/static/vendor/addon-fit.js'));
  return libs;
}

export async function render(root, ctx) {
  const area = h('div');
  root.append(pageHead('terminal', t('nav.terminal'), t('term.desc')), area);
  let ws = null, term = null, ro = null;

  function gate() {
    const pw = h('input', { type: 'password', autocomplete: 'current-password', placeholder: t('password') });
    const btn = h('button.btn.primary', { type: 'submit' }, icon('terminal', 'sm'), t('term.open'));
    const form = h('form.stack', { style: { maxWidth: '360px' }, onsubmit: async e => {
      e.preventDefault(); btn.disabled = true;
      try { const r = await api.post('/api/terminal/ticket', { password: pw.value }); pw.value = ''; await open(r.ticket); }
      catch (err) { toast(err.status === 429 ? t('term.locked') : t('term.bad_pw'), '', 'error'); btn.disabled = false; pw.select(); }
    } }, h('label', t('term.reauth')), pw, h('div', btn));
    clear(area, h('div.grid.side', card(null, form), card(t('term.notes'), h('ul.small', h('li', `${t('term.as')}: `, h('b', ctx.target ? `${ctx.target.user}@${ctx.target.name}` : ctx.meta.app_user)), ctx.target ? h('li', t('term.remote', { name: ctx.target.name, user: ctx.target.user })) : null, h('li', t('term.note1')), h('li', t('term.note2'))), { iconName: 'info' })));
    setTimeout(() => pw.focus(), 50);
  }
  async function open(ticket) {
    await loadLibs();
    const box = h('div.term-wrap');
    const status = h('span.badge.ok', h('span.dot.ok'), t('term.connected'));
    clear(area, h('div.card', h('div.card-head', h('h3', icon(ctx.target ? 'globe' : 'terminal', 'sm'), ctx.target ? `${ctx.target.user}@${ctx.target.name} (ssh ${ctx.target.host}:${ctx.target.port})` : `${ctx.meta.app_user}@${ctx.meta.host}`), h('div.actions', status,
      h('button.btn.sm', { onclick: () => { ws && ws.close(); } }, icon('x', 'sm'), t('close')))), box));
    term = new window.Terminal({ fontFamily: 'JetBrains Mono, D2Coding, ui-monospace, monospace', fontSize: 14, cursorBlink: true, scrollback: 5000,
      theme: { background: cssVar('--term-bg'), foreground: cssVar('--term-fg'), cursor: cssVar('--term-cursor'), selectionBackground: cssVar('--term-sel') } });
    const fit = new window.FitAddon.FitAddon();
    term.loadAddon(fit); term.open(box); fit.fit(); term.focus();
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}/ws/terminal?target=${encodeURIComponent(getTarget())}`);
    ws.binaryType = 'arraybuffer';
    const send = o => ws.readyState === 1 && ws.send(JSON.stringify(o));
    ws.onopen = () => { ws.send(ticket); send({ t: 'r', c: term.cols, r: term.rows }); };
    ws.onmessage = e => term.write(typeof e.data === 'string' ? e.data : new Uint8Array(e.data));
    ws.onclose = () => {
      status.className = 'badge'; status.replaceChildren(t('term.closed'));
      term.write(`\r\n\x1b[90m[${t('term.closed')}]\x1b[0m\r\n`);
      status.after(h('button.btn.sm.primary', { onclick: gate }, icon('refresh', 'sm'), t('term.reconnect')));
    };
    term.onData(d => send({ t: 'i', d }));
    term.onResize(({ cols, rows }) => send({ t: 'r', c: cols, r: rows }));
    ro = new ResizeObserver(() => { try { fit.fit(); } catch { /* hidden */ } });
    ro.observe(box);
  }
  gate();
  return { destroy() { ro && ro.disconnect(); ws && ws.close(); term && term.dispose(); } };
}
