// GUI ⇄ CLI: every change goes through this dialog.
//   1. will run (live preview from the registry)   2. what really ran   3. output + exit code
//   4. success/failure   5. verification commands + results   6. copy buttons
import { api } from './api.js';
import { t } from './i18n.js';
import { h, clear, icon, modal, cmdLine, debounce, toast, statusBadge, fmt } from './ui.js';
import { pickPath } from './files.js';

export const history = [];   // this browser session's results (CLI History drawer)

// ---------------------------------------------------------------- form builder
export function buildForm(fields, initial = {}, onChange = () => {}) {
  const vals = { ...initial };
  const rows = {};
  const errs = {};
  const el = h('div.form-grid');
  const set = (k, v) => { vals[k] = v; refreshVisibility(); onChange(vals, k); };
  for (const f of fields) {
    if (vals[f.name] === undefined && f.default !== undefined) vals[f.name] = f.default;
    const input = control(f, vals, set);
    const err = h('div.err');
    errs[f.name] = err;
    const label = f.type === 'checkbox' ? null : h('label', f.label, f.required ? h('span.req', '*') : null);
    const row = f.type === 'checkbox'
      ? h('div.field.check', { class: f.full ? 'full' : '' }, input, h('label', { htmlFor: input.id }, f.label), f.help ? h('span.help', ' — ', f.help) : null)
      : h('div.field', { class: (f.full || ['multi', 'textarea', 'custom', 'path', 'paths'].includes(f.type) ? 'full' : '') }, label, input, f.help ? h('div.help', f.help) : null, err);
    rows[f.name] = row;
    el.append(row);
  }
  function refreshVisibility() { for (const f of fields) if (f.show) rows[f.name].classList.toggle('hidden', !f.show(vals)); }
  refreshVisibility();
  return {
    el, values: () => vals, fields,
    setError(name, msg) {
      Object.entries(errs).forEach(([k, e]) => { e.textContent = ''; rows[k].classList.remove('invalid'); });
      if (name && errs[name]) { errs[name].textContent = msg; rows[name].classList.add('invalid'); return true; }
      return false;
    },
  };
}

let uid = 0;
function control(f, vals, set) {
  const id = `f${++uid}`;
  const v = vals[f.name];
  switch (f.type) {
    case 'select':
      return h('select', { id, onchange: e => set(f.name, e.target.value) },
        f.options.map(o => h('option', { value: o.value, selected: String(o.value) === String(v ?? '') }, o.label)));
    case 'checkbox':
      return h('input', { id, type: 'checkbox', checked: !!v, onchange: e => set(f.name, e.target.checked) });
    case 'number':
      return h('input', { id, type: 'number', value: v ?? '', placeholder: f.placeholder || '', min: f.min, max: f.max,
        oninput: e => set(f.name, e.target.value === '' ? null : Number(e.target.value)) });
    case 'range': {
      const out = h('b', String(v ?? f.default ?? ''));
      return h('div.slider-row', h('input', { id, type: 'range', min: f.min, max: f.max, value: v ?? f.default,
        oninput: e => { out.textContent = e.target.value; set(f.name, Number(e.target.value)); } }), out, f.suffix ? h('span.muted.small', f.suffix) : null);
    }
    case 'textarea':
      return h('textarea', { id, rows: f.rows || 4, value: v ?? '', placeholder: f.placeholder || '', oninput: e => set(f.name, e.target.value) });
    case 'list':
      return h('input', { id, type: 'text', value: (v || []).join(', '), placeholder: f.placeholder || '',
        oninput: e => set(f.name, e.target.value.split(f.sep || /[,\s]+/).map(s => s.trim()).filter(Boolean)) });
    case 'multi': {
      const chosen = new Set(v || []);
      const list = h('div');
      const filter = h('input.filter', { type: 'search', placeholder: t('filter') + '…', oninput: () => draw() });
      const draw = () => clear(list, (f.options || []).filter(o => !filter.value || o.label.toLowerCase().includes(filter.value.toLowerCase()))
        .map(o => h('label', h('input', { type: 'checkbox', checked: chosen.has(o.value),
          onchange: e => { e.target.checked ? chosen.add(o.value) : chosen.delete(o.value); set(f.name, [...chosen]); } }), o.label,
          o.hint ? h('span.muted.tiny', o.hint) : null)));
      draw();
      return h('div.multi', (f.options || []).length > 8 ? filter : null, list);
    }
    case 'path': case 'paths': {
      const multiple = f.type === 'paths';
      const inp = h('input', { id, type: 'text', value: multiple ? (v || []).join('\n') : (v ?? ''), placeholder: f.placeholder || '/',
        oninput: e => set(f.name, multiple ? e.target.value.split('\n').map(s => s.trim()).filter(Boolean) : e.target.value) });
      if (multiple) {
        const ta = h('textarea', { id, rows: Math.min(5, Math.max(2, (v || []).length)), value: (v || []).join('\n'),
          oninput: e => set(f.name, e.target.value.split('\n').map(s => s.trim()).filter(Boolean)) });
        return h('div.stack', { style: { gap: '6px' } }, ta, h('div', h('button.btn.sm', { type: 'button', onclick: async () => {
          const p = await pickPath({ mode: f.mode || 'any', multiple: true, start: (vals[f.name] || [])[0] });
          if (p) { ta.value = p.join('\n'); set(f.name, p); } } }, icon('folder', 'sm'), t('browse'))));
      }
      return h('div.input-group', inp, h('button.btn', { type: 'button', onclick: async () => {
        const p = await pickPath({ mode: f.mode || 'any', start: inp.value || f.start });
        if (p) { inp.value = p[0]; set(f.name, p[0]); } } }, icon('folder', 'sm'), t('browse')));
    }
    case 'custom':
      return f.render(vals, set);
    case 'password':
      return h('input', { id, type: 'password', value: v ?? '', autocomplete: 'new-password', placeholder: f.placeholder || '', oninput: e => set(f.name, e.target.value) });
    default:
      return h('input', { id, type: 'text', value: v ?? '', placeholder: f.placeholder || '', autocomplete: 'off', spellcheck: false,
        oninput: e => set(f.name, e.target.value) });
  }
}

// ---------------------------------------------------------------- planned commands (preview)
function renderPreview(p) {
  if (!p) return h('div.muted.small', h('span.spinner'), ' ', t('preview_loading'));
  if (!p.ok) return h('div.guard.deny', icon('alert'), h('div', h('b', p.field ? `${p.field}: ` : ''), p.error));
  const remote = p.target && p.target !== 'local';
  const prompt = p.privileged && !remote ? '#' : '$';
  return h('div', [
    p.no_change ? h('div.guard.confirm', icon('info'), h('div', p.no_change)) : null,
    h('h4', icon('terminal', 'sm'), t('will_run'), remote ? [h('span.badge.accent', icon('globe', 'sm'), p.target), h('span.badge', p.via === 'ssh' ? 'SSH' : 'Ansible'), p.privileged ? h('span.badge.warn', icon('shield', 'sm'), p.via === 'ssh' ? 'sudo -n' : 'sudo (--become)') : null]
      : p.privileged ? h('span.badge.warn', { title: t('helper_explain') }, icon('shield', 'sm'), t('as_root_helper')) : h('span.badge', t('as_user'))),
    p.planned.length ? p.planned.map(s => [cmdLine(s.kind === 'api' ? s.display.replace('[internal API] ', '') : s.display, s.kind, s.kind === 'api' ? 'API' : prompt),
      s.note ? h('div.note', s.note) : null]) : h('div.muted.small', t('nothing_to_run')),
    p.cli_equivalent && p.cli_equivalent.length ? [h('h4', { style: { marginTop: '12px' } }, icon('book', 'sm'), t('cli_equiv_title')),
      h('div.note', t(remote && p.via !== 'ssh' ? 'cli_equiv_remote' : 'cli_equiv_note')), p.cli_equivalent.map(c => cmdLine(c, 'edu'))] : null,
    p.checks.length ? [h('h4', { style: { marginTop: '12px' } }, icon('shieldcheck', 'sm'), t('will_verify')),
      p.checks.map(c => h('div.check-line', icon('check', 'sm'), h('div', c.description, ' ', h('code', c.display))))] : null,
  ]);
}

// ---------------------------------------------------------------- result
export function renderResult(res, { compact = false } = {}) {
  const ok = res.status === 'success';
  const iconFor = { success: 'check', failed: 'x', invalid: 'x', no_change: 'info', permission_required: 'lock', confirmation_required: 'alert', unsupported: 'alert' };
  const stepsDone = res.steps || [];
  const rm = res.data && res.data.remote;
  const out = h('div');
  out.append(h('div.result-banner', { class: res.status },
    h('div.big', icon(iconFor[res.status] || 'info', 'lg')),
    h('div', h('h3', res.title || res.action, ' — ', t('status.' + res.status)),
      res.message ? h('p', res.message) : null,
      h('p.tiny.muted', fmt.ms(res.duration_ms || 0), res.audit_id ? ` · ${t('audit')} #${res.audit_id}` : '', rm ? ` · ${rm.via} → ${rm.server} (${rm.address})${res.privileged ? ' · sudo --become' : ''}` : res.privileged ? ` · ${t('via_helper')}` : ''))));
  if (stepsDone.length) {
    out.append(h('div.section-title', icon('terminal', 'sm'), t('executed')));
    const tl = h('div.timeline'); out.append(tl);
    stepsDone.forEach(s => {
      const okStep = s.ok !== undefined ? s.ok : s.returncode === 0;
      const text = s.kind === 'api' ? (s.api || s.display.replace('[internal API] ', '')) : s.display;
      const hasOut = (s.stdout || '').trim() || (s.stderr || '').trim();
      tl.append(h('div.step', { class: okStep ? 'good' : 'bad' },
        h('div.step-head', h('span.badge', { class: okStep ? 'ok' : 'err' }, okStep ? icon('check', 'sm') : icon('x', 'sm'), s.kind === 'api' ? t('internal_api') : `exit ${s.returncode}`),
          rm ? h('span.badge.accent', icon('globe', 'sm'), rm.server) : s.privileged ? h('span.badge.warn', icon('shield', 'sm'), 'root (lac-helper)') : h('span.badge', t('as_user')),
          s.stdin_display ? h('span.badge.outline', 'stdin: ', s.stdin_display) : null,
          h('span.muted.tiny', fmt.ms(s.duration_ms || 0))),
        cmdLine(text, s.kind === 'api' ? 'api' : 'exec', s.kind === 'api' ? 'API' : (s.privileged ? '#' : '$')),
        hasOut ? h('details.out', { open: !okStep || (!compact && (s.stdout || '').length < 600) },
          h('summary', t('output')), s.stdout ? h('pre.code', s.stdout) : null, s.stderr ? h('pre.code', { style: { color: 'var(--code-err)' } }, s.stderr) : null) : null));
    });
  } else if (res.planned && res.planned.length && res.status !== 'success') {
    out.append(h('div.section-title', icon('terminal', 'sm'), t('not_executed')));
    res.planned.forEach(s => out.append(cmdLine(s.display, 'edu')));
  }
  if ((res.checks || []).length) {
    out.append(h('div.section-title', icon('shieldcheck', 'sm'), t('verification'), res.verified ? h('span.badge.ok', t('passed')) : h('span.badge.err', t('failed'))));
    out.append(h('div.card', res.checks.map(c => h('div.check', h('div.ico', { class: c.passed ? 'ok' : 'err' }, icon(c.passed ? 'check' : 'x', 'sm')),
      h('div.body', h('div', h('b', c.description)), h('div.row', { style: { gap: '6px' } }, h('code', c.display),
        c.display.startsWith('[internal API]') ? null : h('button.btn.ghost.icon.sm', { title: t('copy'), onclick: () => navigator.clipboard && navigator.clipboard.writeText(c.display) }, icon('copy', 'sm'))),
        c.output ? h('pre.code.plain', c.output) : null)))));
  }
  if ((res.cli_equivalent || []).length) {
    out.append(h('div.section-title', icon('book', 'sm'), t('cli_equiv_title')));
    out.append(h('div.note.small.muted', t(rm && rm.via !== 'ssh' ? 'cli_equiv_remote' : 'cli_equiv_note')));
    res.cli_equivalent.forEach(c => out.append(cmdLine(c, 'edu')));
  }
  if (ok && res.data && res.data.output) out.append(h('div.section-title', icon('file', 'sm'), t('result_file')), h('div.mono.small', res.data.output, res.data.size !== undefined ? ` (${fmt.bytes(res.data.size)})` : ''));
  return out;
}

// ---------------------------------------------------------------- the dialog
export function runAction(opts) {
  return new Promise(resolve => {
    const { action, title, iconName = 'zap', fields = [], values = {}, fixed = {}, toArgs, submitLabel, intro, size = 'wide' } = opts;
    let preview = null, done = false, running = false, result = null;
    let revision = 0;
    const confirmBox = h('div');
    const previewBox = h('div.cli-panel');
    const touched = new Set();   // a field the user has not edited yet is "waiting", not "wrong"
    const form = buildForm(fields, values, (_, k) => { if (k) touched.add(k); refresh(); });
    const args = () => {
      const v = form.values();
      const a = toArgs ? toArgs(v) : { ...v };
      return Object.fromEntries(Object.entries({ ...a, ...fixed }).filter(([, x]) => x !== undefined && x !== '' && x !== null));
    };
    const runBtn = h('button.btn.primary', { disabled: true, onclick: () => go() }, icon('play', 'sm'), submitLabel || t('run'));
    const left = h('div', intro ? h('p', { style: { marginTop: 0, color: 'var(--text-2)' } }, intro) : null, fields.length ? form.el : null, confirmBox);
    const consolePane = h('div.console', h('div.console-head', h('span.lights', h('i'), h('i'), h('i')), h('span', action),
      h('span.live', h('span.dot.ok.live'), t('live_preview'))), previewBox);
    const body = h('div.action-layout', left, consolePane);
    const m = modal({ title, iconName, body, size: fields.length ? 'sheet' : 'sheet narrow', onClose: () => resolve(result),
      foot: [h('div.left', h('span.tiny.muted', h('kbd', 'Esc'), ' ', t('cancel'))), h('button.btn', { onclick: () => m.close() }, t('cancel')), runBtn] });
    void size;

    function refresh() {
      preview = null;
      runBtn.disabled = true;
      fetchPreview(++revision);
    }
    const fetchPreview = debounce(async expected => {
      if (done || running) return;
      let next;
      try { next = await api.preview(action, args()); }
      catch (e) { next = { ok: false, error: e.detail || e.message || String(e) }; }
      if (done || running || expected !== revision) return;
      preview = next;
      const waiting = !preview.ok && preview.field && !touched.has(preview.field) && (values[preview.field] ?? '') === '';
      form.setError(preview.ok || waiting ? null : preview.field, preview.error);
      clear(previewBox, waiting ? h('div.why', icon('edit', 'sm'), t('preview_waiting', { field: (fields.find(f => f.name === preview.field) || {}).label || preview.field })) : renderPreview(preview));
      renderGuards();
    }, 280);

    let confirmChk = null, retypeInp = null;
    function renderGuards() {
      const g = (preview && preview.guards) || [];
      confirmChk = null; retypeInp = null;
      clear(confirmBox, g.map(x => {
        const box = h('div.guard', { class: x.level }, icon(x.level === 'warn' ? 'info' : 'alert'), h('div', { style: { flex: 1 } }, x.message));
        if (x.level === 'confirm') { confirmChk = h('input', { type: 'checkbox', onchange: upd }); box.lastChild.append(h('label.row', { style: { marginTop: '8px', gap: '8px' } }, confirmChk, t('i_understand'))); }
        if (x.level === 'retype') { retypeInp = h('input', { type: 'text', placeholder: x.retype, oninput: upd }); box.lastChild.append(h('div.small', { style: { marginTop: '8px' } }, t('retype_to_confirm', { name: x.retype })), retypeInp); retypeInp.dataset.want = x.retype; }
        return box;
      }));
      upd();
    }
    function upd() {
      const g = (preview && preview.guards) || [];
      const deny = g.some(x => x.level === 'deny');
      const okConfirm = !confirmChk || confirmChk.checked;
      const okRetype = !retypeInp || retypeInp.value.trim() === retypeInp.dataset.want;
      runBtn.disabled = running || !preview || !preview.ok || deny || !okConfirm || !okRetype;
      runBtn.classList.toggle('danger', g.some(x => x.level === 'retype'));
      runBtn.classList.toggle('solid', g.some(x => x.level === 'retype'));
    }

    async function go() {
      if (running || !preview?.ok || runBtn.disabled) return;
      running = true;
      runBtn.disabled = true;
      clear(runBtn, h('span.spinner'), ' ', t('running'));
      const g = (preview && preview.guards) || [];
      try {
        result = await api.run(action, args(), { confirm: g.some(x => x.level === 'confirm' || x.level === 'retype'), confirm_text: retypeInp ? retypeInp.value.trim() : null });
      } catch (e) {
        result = { status: 'failed', action, title, message: e.detail || String(e), steps: [], checks: [] };
      }
      if (result.status === 'invalid') {
        form.setError(result.data && result.data.field, result.message);
        clear(runBtn, icon('play', 'sm'), submitLabel || t('run')); running = false; refresh();
        toast(t('status.invalid'), result.message, 'error');
        return;
      }
      done = true;
      history.unshift({ ...result, at: Date.now() });
      window.dispatchEvent(new CustomEvent('lac:action-done', { detail: result }));
      m.setTitle(`${title} — ${t('status.' + result.status)}`);
      clear(m.body, h('div.sheet-single', renderResult(result)));
      const foot = [h('div.left', result.audit_id ? h('a', { href: `#/audit?id=${result.audit_id}`, onclick: () => m.close() }, icon('history', 'sm'), ` ${t('audit')} #${result.audit_id}`) : null)];
      if (result.data && result.data.rollback) {
        foot.push(rollbackControls(result.data.rollback, () => m.close()));
        window.dispatchEvent(new CustomEvent('lac:rollback', { detail: result.data.rollback }));
      }
      foot.push(h('button.btn.primary', { onclick: () => m.close() }, t('close')));
      clear(m.foot, foot);
      toast(`${title}: ${t('status.' + result.status)}`, result.message || '', result.status === 'success' ? 'success' : result.status === 'no_change' ? 'info' : 'error');
    }
    refresh();
  });
}

export function rollbackControls(rb, after) {
  const count = h('span.count', '');
  const tick = () => { const s = Math.max(0, Math.round(rb.deadline - Date.now() / 1000)); count.textContent = `${s}s`; if (s <= 0) clearInterval(iv); };
  const iv = setInterval(tick, 500); tick();
  // remote: the timer lives on the target (systemd); a failed keep (e.g. SSH cut) means the target WILL revert
  const failed = r => { if (r.ok) return false; toast(t('rollback_cmd_failed'), r.command || '', 'error'); return true; };
  return h('div.row', { style: { gap: '6px' } }, h('span.small', rb.remote ? `${rb.remote} · ${t('auto_rollback_on_target')}` : t('auto_rollback_in')), count,
    h('button.btn.ok.sm', { onclick: async () => { const r = await api.post(`/api/rollbacks/${rb.id}/confirm`); if (failed(r)) return; clearInterval(iv); toast(t('change_kept'), r.command || '', 'success'); window.dispatchEvent(new CustomEvent('lac:rollback-cleared')); after && after(); } }, icon('check', 'sm'), t('keep_changes')),
    h('button.btn.danger.sm', { onclick: async () => { const r = await api.post(`/api/rollbacks/${rb.id}/revert`); if (failed(r)) return; clearInterval(iv); toast(t('rolled_back'), r.command || '', 'warn'); window.dispatchEvent(new CustomEvent('lac:rollback-cleared')); window.dispatchEvent(new CustomEvent('lac:action-done', { detail: {} })); after && after(); } }, icon('undo', 'sm'), t('revert_now')));
}

// quick: run without a form (e.g. Start service) — still shows the preview first
export const quick = (action, args, title, iconName, submitLabel) => runAction({ action, title, iconName, fixed: args, submitLabel });

// sequential batch (multi-select) with one summary
export async function runBatch(title, items) {
  const list = h('div');
  const m = modal({ title, iconName: 'layers', size: 'sheet narrow', body: h('div.sheet-single', list), foot: [h('button.btn.primary', { onclick: () => m.close() }, t('close'))] });
  for (const it of items) {
    const row = h('div.step', h('div.step-head', h('span.spinner'), h('b', it.label)));
    list.append(row);
    let res;
    try { res = await api.run(it.action, it.args, { confirm: true, confirm_text: it.confirm_text }); }
    catch (e) { res = { status: 'failed', message: e.detail, steps: [], checks: [] }; }
    history.unshift({ ...res, at: Date.now() });
    clear(row, h('div.step-head', statusBadge(res.status), h('b', it.label), res.message ? h('span.muted.small', res.message) : null),
      h('details.out', h('summary', t('details')), renderResult(res, { compact: true })));
  }
  window.dispatchEvent(new CustomEvent('lac:action-done', { detail: {} }));
}
