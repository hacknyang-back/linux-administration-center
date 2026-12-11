// UI toolkit: hyperscript, icons, modal, drawer, toast, data table, tabs, formatters.
import { t } from './i18n.js';

// ---------------------------------------------------------------- hyperscript
export function h(tag, props, ...children) {
  const m = tag.match(/^([a-z0-9]+)?((?:[.#][\w-]+)*)$/i);
  const el = document.createElement(m[1] || 'div');
  (m[2].match(/[.#][\w-]+/g) || []).forEach(s => s[0] === '.' ? el.classList.add(s.slice(1)) : (el.id = s.slice(1)));
  if (props && (typeof props !== 'object' || props instanceof Node || Array.isArray(props))) { children.unshift(props); props = null; }
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'class') el.className += ' ' + v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k in el && !['list', 'form', 'type'].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  append(el, children);
  return el;
}
function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}
export const clear = (el, ...children) => { el.replaceChildren(); append(el, children); return el; };

// ---------------------------------------------------------------- icons (24x24 stroke)
const P = {
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  eject: '<path d="m12 4 8 10H4z"/><path d="M4 19h16"/>',
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v1"/>',
  users: '<circle cx="9" cy="8" r="4"/><path d="M2 21v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1"/><path d="M16 3.1a4 4 0 0 1 0 7.8"/><path d="M22 21v-1a6 6 0 0 0-4-5.7"/>',
  group: '<circle cx="12" cy="7" r="3"/><circle cx="5" cy="10" r="2.2"/><circle cx="19" cy="10" r="2.2"/><path d="M7 20v-1a5 5 0 0 1 10 0v1"/><path d="M1.5 19v-.5A3.5 3.5 0 0 1 5 15h1"/><path d="M22.5 19v-.5A3.5 3.5 0 0 0 19 15h-1"/>',
  key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 9.8-9.8"/><path d="m16 7 3 3"/><path d="m19 4 2 2"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  unlock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.8-1.2"/>',
  network: '<rect x="9" y="2" width="6" height="6" rx="1"/><rect x="2" y="16" width="6" height="6" rx="1"/><rect x="16" y="16" width="6" height="6" rx="1"/><path d="M5 16v-3h14v3"/><path d="M12 8v5"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  shieldcheck: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4"/>',
  server: '<rect x="3" y="3" width="18" height="7" rx="2"/><rect x="3" y="14" width="18" height="7" rx="2"/><path d="M7 6.5h.01M7 17.5h.01"/>',
  cog: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  logs: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h8M8 9h2"/>',
  package: '<path d="m7.5 4.3 9 5.2"/><path d="M21 8a2 2 0 0 0-1-1.7l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.7l7 4a2 2 0 0 0 2 0l7-4a2 2 0 0 0 1-1.7z"/><path d="M3.3 7 12 12l8.7-5"/><path d="M12 22V12"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  disk: '<path d="M22 12H2"/><path d="M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.1z"/><path d="M6 16h.01M10 16h.01"/>',
  archive: '<rect x="2" y="3" width="20" height="5" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8"/><path d="M10 12h4"/>',
  save: '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><path d="M17 21v-8H7v8M7 3v5h8"/>',
  fingerprint: '<path d="M12 10a2 2 0 0 0-2 2c0 1 0 4-1 6"/><path d="M14 13.1c0 2.5 0 5.4-1 7.9"/><path d="M17.3 21c.1-.6.6-3.3.7-4"/><path d="M2 12a10 10 0 0 1 18-6"/><path d="M2 16h.01"/><path d="M21.8 16c.2-2 .1-5.4 0-6"/><path d="M5 19.5c.5-1.5 1-3 1-7.5a6 6 0 0 1 .3-2"/><path d="M8.7 6.8A6 6 0 0 1 18 12v1"/><path d="M9 22c.2-.7.5-1.4.6-2"/>',
  book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
  terminal: '<path d="m4 17 6-6-6-6"/><path d="M12 19h8"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"/>',
  globe: '<circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 1 1 3 3L7 19l-4 1 1-4z"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M10 11v6M14 11v6"/>',
  refresh: '<path d="M21 12a9 9 0 0 1-15.5 6.2L3 16"/><path d="M3 12a9 9 0 0 1 15.5-6.2L21 8"/><path d="M21 3v5h-5M3 21v-5h5"/>',
  play: '<path d="m6 3 14 9-14 9z"/>',
  stop: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
  restart: '<path d="M3 12a9 9 0 1 0 9-9 9.8 9.8 0 0 0-6.7 2.7L3 8"/><path d="M3 3v5h5"/>',
  power: '<path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.8 0"/>',
  search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  alert: '<path d="m21.7 18-8-14a2 2 0 0 0-3.4 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3z"/><path d="M12 9v4M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  folder: '<path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.7-.9l-.8-1.2A2 2 0 0 0 7.9 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z"/>',
  folderplus: '<path d="M12 10v6M9 13h6"/><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.7-.9l-.8-1.2A2 2 0 0 0 7.9 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
  fileplus: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M12 18v-6M9 15h6"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  up: '<path d="m18 15-6-6-6 6"/>', down: '<path d="m6 9 6 6 6-6"/>', right: '<path d="m9 18 6-6-6-6"/>', left: '<path d="m15 18-6-6 6-6"/>',
  arrowup: '<path d="M12 19V5M5 12l7-7 7 7"/>', arrowright: '<path d="M5 12h14M12 5l7 7-7 7"/>',
  home: '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 22V12h6v10"/>',
  eye: '<path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5M21 12H9"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  filter: '<path d="M22 3H2l8 9.5V19l4 2v-8.5z"/>',
  zap: '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5M12 3v12"/>',
  hash: '<path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/>',
  undo: '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13"/>',
  wifi: '<path d="M5 12.6a10 10 0 0 1 14 0"/><path d="M1.4 9a15 15 0 0 1 21.2 0"/><path d="M8.5 16.1a5 5 0 0 1 7 0"/><path d="M12 20h.01"/>',
  cable: '<path d="M4 9a2 2 0 0 1-2-2V5h6v2a2 2 0 0 1-2 2Z"/><path d="M3 5V3M7 5V3M19 15V6.5a3.5 3.5 0 0 0-7 0v11a3.5 3.5 0 0 1-7 0V9"/><path d="M17 21v-2M21 21v-2M22 19h-6v-2a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2Z"/>',
  mount: '<path d="M12 2v13M7 10l5 5 5-5"/><rect x="3" y="17" width="18" height="5" rx="1"/>',
  sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  gauge: '<path d="m12 14 4-4"/><path d="M3.3 19a10 10 0 1 1 17.4 0"/>',
  memory: '<rect x="2" y="7" width="20" height="10" rx="1"/><path d="M6 7V5M10 7V5M14 7V5M18 7V5M6 17v2M10 17v2M14 17v2M18 17v2M6 11h2M11 11h2M16 11h2"/>',
  updown: '<path d="m7 15 5 5 5-5M7 9l5-5 5 5"/>',
  external: '<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  sidebar: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M9 3v18"/>',
  mark: '<path d="m5 8 5 4-5 4"/><path d="M13 16h6"/>',
  enter: '<path d="M9 10 4 15l5 5"/><path d="M20 4v7a4 4 0 0 1-4 4H4"/>',
  bolt: '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',
  pulse: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  chevrons: '<path d="m7 15 5 5 5-5M7 9l5-5 5 5"/>',
  more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
};
export function icon(name, cls = '') {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 24 24');
  s.setAttribute('class', `i ${cls}`);
  s.setAttribute('aria-hidden', 'true');
  s.innerHTML = P[name] || P.info;
  return s;
}

// ---------------------------------------------------------------- formatters
export const fmt = {
  bytes(n, d = 1) { if (n === null || n === undefined || isNaN(n)) return '—'; const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0; n = Number(n);
    while (Math.abs(n) >= 1024 && i < u.length - 1) { n /= 1024; i++; } return `${n.toFixed(i ? d : 0)} ${u[i]}`; },
  rate(n) { return fmt.bytes(n) + '/s'; },
  pct(n) { return n === null || n === undefined ? '—' : `${Number(n).toFixed(1)}%`; },
  dur(s) { s = Math.floor(s); const d = Math.floor(s / 86400), hh = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
    return d ? `${d}${t('u.d')} ${hh}${t('u.h')}` : hh ? `${hh}${t('u.h')} ${m}${t('u.m')}` : `${m}${t('u.m')} ${s % 60}${t('u.s')}`; },
  time(ts) {   // local time like `ls -l --time-style=long-iso`: short, one line, same in ko/en
    if (!ts) return '—'; const d = new Date(ts * 1000), p = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; },
  ms(n) { return n >= 1000 ? `${(n / 1000).toFixed(1)} s` : `${n} ms`; },
};

// ---------------------------------------------------------------- copy
export async function copyText(text) {
  try { await navigator.clipboard.writeText(text); }
  catch { const ta = h('textarea', { value: text, style: { position: 'fixed', opacity: 0 } }); document.body.append(ta); ta.select(); document.execCommand('copy'); ta.remove(); }
  toast(t('copied'), text.length > 80 ? text.slice(0, 80) + '…' : text, 'success', 1600);
}
export function cmdLine(text, kind = 'exec', prompt = null) {
  const p = prompt ?? (kind === 'api' ? 'API' : kind === 'edu' ? '#' : '$');
  return h('div.cmd', { class: kind === 'exec' ? '' : kind },
    h('span.prompt.mono', p), h('code', text),
    h('button.copy', { title: t('copy'), onclick: () => copyText(text) }, icon('copy', 'sm')));
}

// ---------------------------------------------------------------- toast
export function toast(title, msg = '', kind = 'info', ms = 4200) {
  let box = document.querySelector('.toasts');
  if (!box) { box = h('div.toasts'); document.body.append(box); }
  const ic = { success: 'check', error: 'x', warn: 'alert', info: 'info' }[kind];
  const el = h('div.toast', { class: kind }, icon(ic), h('div.t-body', h('div.t-title', title), msg ? h('div.t-msg', msg) : null),
    h('button.btn.ghost.icon.sm', { onclick: () => el.remove() }, icon('x', 'sm')));
  box.append(el);
  if (ms) setTimeout(() => el.remove(), ms);
}

// ---------------------------------------------------------------- modal & drawer
export function modal({ title, iconName, body, foot, size = '', onClose, closable = true }) {
  const close = () => { ov.remove(); document.removeEventListener('keydown', esc); onClose && onClose(); };
  const esc = e => { if (e.key === 'Escape' && closable) close(); };
  const bodyEl = h('div.modal-body', body);
  const footEl = h('div.modal-foot', foot || []);
  const box = h('div.modal', { class: size, role: 'dialog', 'aria-modal': 'true' },
    h('div.modal-head', h('h2', iconName ? icon(iconName) : null, title), closable ? h('button.btn.ghost.icon.sm', { onclick: close, title: t('close') }, icon('x')) : null),
    bodyEl, footEl);
  const ov = h('div.overlay', { class: /sheet/.test(size) ? 'sheet-ov' : '', onmousedown: e => { if (e.target === ov && closable) close(); } }, box);
  document.body.append(ov);
  document.addEventListener('keydown', esc);
  setTimeout(() => { const f = box.querySelector('input:not([type=checkbox]), select, textarea'); f && f.focus(); }, 30);
  return { close, body: bodyEl, foot: footEl, box, setTitle: x => { box.querySelector('h2').lastChild.textContent = x; } };
}
export function drawer({ title, iconName, body, foot }) {
  document.querySelectorAll('.drawer').forEach(d => d.remove());
  const close = () => { el.remove(); document.removeEventListener('keydown', esc); };
  const esc = e => { if (e.key === 'Escape' && !document.querySelector('.overlay')) close(); };
  const bodyEl = h('div.modal-body', body);
  const el = h('div.drawer', h('div.modal-head', h('h2', iconName ? icon(iconName) : null, title), h('button.btn.ghost.icon.sm', { onclick: close }, icon('x'))),
    bodyEl, foot ? h('div.modal-foot', foot) : null);
  document.body.append(el);
  document.addEventListener('keydown', esc);
  return { close, body: bodyEl, el };
}
export function confirmBox(title, message, okLabel, danger = false) {
  return new Promise(res => {
    let done = false;
    const m = modal({ title, iconName: danger ? 'alert' : 'info', body: h('p', message),
      onClose: () => { if (!done) res(false); },
      foot: [h('button.btn', { onclick: () => m.close() }, t('cancel')),
        h('button.btn', { class: danger ? 'danger solid' : 'primary', onclick: () => { done = true; m.close(); res(true); } }, okLabel || t('ok'))] });
  });
}
export function prompt(title, label, { type = 'text', value = '', placeholder = '', okLabel } = {}) {
  return new Promise(res => {
    let done = false;
    const inp = h('input', { type, value, placeholder, style: { width: '100%' } });
    const ok = () => { done = true; m.close(); res(inp.value); };
    inp.addEventListener('keydown', e => { if (e.key === 'Enter') ok(); });
    const m = modal({ title, body: h('div.field', h('label', label), inp), onClose: () => { if (!done) res(null); },
      foot: [h('button.btn', { onclick: () => m.close() }, t('cancel')), h('button.btn.primary', { onclick: ok }, okLabel || t('ok'))] });
  });
}

// ---------------------------------------------------------------- tabs
export function tabs(items, onChange, initial) {
  const bar = h('div.tabs', { role: 'tablist' });
  let cur = initial || items[0].id;
  const render = () => clear(bar, items.map(it => h('button', { class: it.id === cur ? 'on' : '', role: 'tab',
    onclick: () => { cur = it.id; render(); onChange(cur); } }, it.icon ? icon(it.icon, 'sm') : null, it.label, it.count !== undefined ? h('span.badge', it.count) : null)));
  render();
  bar.set = id => { cur = id; render(); };
  return bar;
}

// ---------------------------------------------------------------- data table
// columns: [{key, label, sort:true|fn, render:(row)=>Node|string, num, width, cls}]
export function dataTable({ columns, rows, key = 'id', selectable = false, onRow, search = true, searchKeys, filters = [],
  toolbar = [], empty, pageSize = 300, initialSort, selActions, rowClass }) {
  const state = { q: '', sort: initialSort || null, dir: 1, sel: new Set(), rows: rows || [], filter: {}, limit: pageSize, pending: rows === undefined };  // pending: built before its data arrived — show loading, not "no items"
  const root = h('div');
  const body = h('tbody');
  const head = h('thead');
  const foot = h('div.table-foot');
  const selBar = h('div.sel-bar.hidden');
  const searchInput = h('input', { type: 'search', placeholder: t('search') + '…', oninput: e => { state.q = e.target.value.toLowerCase(); state.limit = pageSize; render(); } });
  const tb = h('div.toolbar', search ? h('div.search', icon('search'), searchInput) : null,
    filters.map(f => {
      const sel = h('select', { onchange: e => { state.filter[f.key] = e.target.value; render(); } },
        f.options.map(o => h('option', { value: o.value }, o.label)));
      state.filter[f.key] = f.options[0].value;
      return sel;
    }), h('div.spacer'), toolbar);
  const table = h('table.t', head, body);
  root.append(tb, selBar, h('div.table-wrap', table), foot);

  const visible = () => {
    let r = state.rows;
    for (const f of filters) { const v = state.filter[f.key]; if (v !== undefined && v !== '' && v !== 'all') r = r.filter(x => f.test(x, v)); }
    if (state.q) {
      const keys = searchKeys || columns.map(c => c.key).filter(Boolean);
      r = r.filter(x => keys.some(k => String(typeof k === 'function' ? k(x) : x[k] ?? '').toLowerCase().includes(state.q)));
    }
    if (state.sort) {
      const col = columns.find(c => c.key === state.sort) || {};
      const get = typeof col.sort === 'function' ? col.sort : x => x[state.sort];
      r = [...r].sort((a, b) => { const A = get(a), B = get(b);
        return (typeof A === 'number' && typeof B === 'number' ? A - B : String(A ?? '').localeCompare(String(B ?? ''), undefined, { numeric: true })) * state.dir; });
    }
    return r;
  };
  function renderHead() {
    const all = h('input', { type: 'checkbox', onchange: e => { const v = visible(); if (e.target.checked) v.forEach(x => state.sel.add(x[key])); else state.sel.clear(); render(); } });
    clear(head, h('tr', selectable ? h('th.cb', all) : null, columns.map(c => {
      const th = h('th', { class: [c.sort ? 'sortable' : '', c.num ? 'num' : '', state.sort === c.key ? 'sorted' : ''].join(' '), style: c.width ? { width: c.width } : null,
        onclick: c.sort ? () => { state.dir = state.sort === c.key ? -state.dir : 1; state.sort = c.key; render(); } : null },
        c.label, c.sort ? h('span.arrow', state.sort === c.key ? (state.dir > 0 ? '▲' : '▼') : '↕') : null);
      return th;
    })));
    return all;
  }
  function render() {
    const all = renderHead();
    const v = visible();
    const shown = v.slice(0, state.limit);
    clear(body, shown.length ? shown.map(row => {
      const tr = h('tr', { class: [onRow ? 'clickable' : '', state.sel.has(row[key]) ? 'selected' : '', rowClass ? rowClass(row) : ''].join(' '),
        onclick: e => { if (onRow && !e.target.closest('button, input, a, select, label')) onRow(row, tr); } },
        selectable ? h('td.cb', h('input', { type: 'checkbox', checked: state.sel.has(row[key]),
          onchange: e => { e.target.checked ? state.sel.add(row[key]) : state.sel.delete(row[key]); render(); } })) : null,
        columns.map(c => h('td', { class: [c.num ? 'num' : '', c.cls || ''].join(' ') }, c.render ? c.render(row) : (row[c.key] ?? ''))));
      return tr;
    }) : h('tr', h('td', { colSpan: columns.length + (selectable ? 1 : 0) }, state.pending ? h('div.loading', h('span.spinner')) : h('div.empty', icon('search'), empty || t('no_items')))));
    all.checked = v.length > 0 && v.every(x => state.sel.has(x[key]));
    clear(foot, h('span', t('showing_n', { n: shown.length, total: v.length })),
      v.length > shown.length ? h('button.btn.sm', { onclick: () => { state.limit += pageSize; render(); } }, t('show_more')) : h('span'));
    const selRows = state.rows.filter(x => state.sel.has(x[key]));
    selBar.classList.toggle('hidden', !selectable || !selRows.length);
    if (selActions && selRows.length) clear(selBar, h('span', t('n_selected', { n: selRows.length })), selActions(selRows), h('div', { style: { flex: 1 } }),
      h('button.btn.sm.ghost', { onclick: () => { state.sel.clear(); render(); } }, t('clear_selection')));
  }
  render();
  return {
    el: root,
    setRows(r) { state.rows = r; state.pending = false; const keys = new Set(r.map(x => x[key])); state.sel = new Set([...state.sel].filter(k => keys.has(k))); render(); },
    selected: () => state.rows.filter(x => state.sel.has(x[key])),
    clearSelection() { state.sel.clear(); render(); },
    setQuery(q) { searchInput.value = q; state.q = q.toLowerCase(); render(); },
    render,
  };
}

// ---------------------------------------------------------------- small widgets
export function statusBadge(status) {
  const map = { success: 'ok', failed: 'err', invalid: 'err', no_change: 'info', permission_required: 'perm-req', unsupported: 'warn', confirmation_required: 'warn' };
  return h('span.badge', { class: map[status] || '' }, t('status.' + status));
}
export function bar(pct, extra = '') {
  const cls = pct >= 90 ? 'err' : pct >= 75 ? 'warn' : '';
  return h('div.bar', { class: cls + ' ' + extra }, h('span', { style: { width: Math.min(100, Math.max(0, pct)) + '%' } }));
}
export function sourceLine(cmds) {
  if (!cmds || !cmds.length) return null;
  const chip = c => h('code', { title: t('copy'), onclick: () => copyText(c.replace(/^\[api\] /, '')) }, c);
  const el = h('div.source', icon('terminal', 'sm'), t('data_source') + ':', cmds.slice(0, 4).map(chip));
  if (cmds.length > 4) {   // every command stays one click away; the page is not buried under them
    const more = h('button.linkish', { onclick: () => { more.replaceWith(...cmds.slice(4).map(chip)); } }, t('source_more', { n: cmds.length - 4 }));
    el.append(more);
  }
  return el;
}
export function card(title, body, { actions, iconName, flush = false, cls = '' } = {}) {
  return h('div.card', { class: cls }, title ? h('div.card-head', h('h3', iconName ? icon(iconName, 'sm') : null, title), actions ? h('div.actions', actions) : null) : null,
    h('div.card-body', { class: flush ? 'flush' : '' }, body));
}
// the router tells pages which nav section they belong to (eyebrow above the title)
const pageCtx = { section: '', icon: '' };
export function setPageContext(section, iconName) { pageCtx.section = section; pageCtx.icon = iconName; }
export function pageHead(iconName, title, desc, actions = []) {
  return h('div.page-head', h('div', pageCtx.section ? h('div.eyebrow', icon(iconName || pageCtx.icon), pageCtx.section) : null,
    h('h1', title), desc ? h('p', desc) : null), h('div.actions', actions));
}
export function loading() { return h('div.loading', h('span.spinner'), ' ', t('loading')); }
export function debounce(fn, ms = 300) { let id; return (...a) => { clearTimeout(id); id = setTimeout(() => fn(...a), ms); }; }
export function kv(pairs) { return h('dl.kv', pairs.filter(Boolean).map(([k, v]) => [h('dt', k), h('dd', v ?? '—')])); }
