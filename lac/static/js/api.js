// API client: session cookie + CSRF header + language header.
import { getLang } from './i18n.js';

let csrf = null;
export const setCsrf = v => { csrf = v; };
export class ApiError extends Error { constructor(status, detail) { super(detail); this.status = status; this.detail = detail; } }

async function req(method, url, body) {
  const headers = { 'X-LAC-Lang': getLang() };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (method !== 'GET' && csrf) headers['X-CSRF-Token'] = csrf;
  const r = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), credentials: 'same-origin' });
  let data = null;
  try { data = await r.json(); } catch { data = null; }
  if (r.status === 401 && !url.startsWith('/api/login')) { window.dispatchEvent(new CustomEvent('lac:logout')); }
  if (!r.ok) throw new ApiError(r.status, (data && data.detail) || r.statusText);
  return data;
}
export const api = {
  get: (url, params) => {
    if (params) { const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '')); url += (url.includes('?') ? '&' : '?') + q; }
    return req('GET', url);
  },
  post: (url, body = {}) => req('POST', url, body),
  preview: (action, args) => req('POST', `/api/actions/${action}/preview`, { args }),
  run: (action, args, opts = {}) => req('POST', `/api/actions/${action}/run`, { args, ...opts }),
};
