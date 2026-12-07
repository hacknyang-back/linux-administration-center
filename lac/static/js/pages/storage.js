import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, card, loading, sourceLine, fmt, bar, tabs, dataTable } from '../ui.js';
import { runAction } from '../actions.js';
import { pickPath } from '../files.js';

addStrings({
  'sto.desc': ['Block devices (lsblk), mounts (findmnt) and loop devices (losetup). Practise safely with image files attached as loop devices; formatting needs you to retype the device name.',
    '블록 장치(lsblk), 마운트(findmnt), 루프 장치(losetup)를 보여줍니다. 이미지 파일을 루프 장치로 연결해 안전하게 연습하세요. 포맷은 장치 이름을 다시 입력해야 합니다.'],
  'sto.tree': ['Devices', '장치'], 'sto.mounts': ['Mounts', '마운트'], 'sto.loops': ['Loop devices', '루프 장치'], 'sto.mount': ['Mount', '마운트'], 'sto.umount': ['Unmount', '마운트 해제'],
  'sto.format': ['Format', '포맷'], 'sto.image': ['Create image file', '이미지 파일 생성'], 'sto.attach': ['Attach as loop', '루프 장치로 연결'], 'sto.detach': ['Detach', '분리'],
  'sto.mountpoint': ['Mount point', '마운트 위치'], 'sto.fstype': ['Filesystem', '파일시스템'], 'sto.readonly': ['Read-only', '읽기 전용'], 'sto.usage': ['Usage', '사용량'],
  'sto.size_mb': ['Size (MiB)', '크기 (MiB)'], 'sto.backing': ['Backing file', '원본 파일'], 'sto.image_path': ['Image file path', '이미지 파일 경로'],
  'sto.format_warn': ['Formatting destroys all data on the device.', '포맷하면 장치의 모든 데이터가 지워집니다.'], 'sto.practice': ['Practice workflow', '연습 순서'], 'sto.show_snap': ['Show snap loop devices', 'snap 루프 장치 표시'],
  'sto.practice_text': ['1. Create image file  →  2. Attach as loop  →  3. Format (ext4)  →  4. Mount  →  5. Unmount  →  6. Detach', '1. 이미지 파일 생성 → 2. 루프 장치 연결 → 3. 포맷 (ext4) → 4. 마운트 → 5. 마운트 해제 → 6. 분리'],
});

export async function render(root, ctx) {
  const body = h('div');
  let tab = 'tree', d = null, showSnap = false;
  const isSnap = x => x.type === 'loop' && (x.fstype === 'squashfs' || /^\/snap\//.test(x.mountpoint || ''));
  const userMount = mp => /^\/(mnt|media|tmp|srv)\//.test(mp || '');
  const tb = tabs([{ id: 'tree', label: t('sto.tree'), icon: 'disk' }, { id: 'mounts', label: t('sto.mounts'), icon: 'folder' }, { id: 'loops', label: t('sto.loops'), icon: 'layers' }], id => { tab = id; draw(); });
  root.append(pageHead('disk', t('nav.storage'), t('sto.desc'), [h('button.btn', { onclick: load }, icon('refresh', 'sm'), t('refresh')),
    h('button.btn.primary', { onclick: createImage }, icon('plus', 'sm'), t('sto.image'))]), tb, body);

  const mount = dev => runAction({ action: 'storage.mount', title: `${t('sto.mount')}: ${dev.path}`, iconName: 'folder', submitLabel: t('sto.mount'), fixed: { device: dev.path },
    values: { mountpoint: `/mnt/lac-test-${dev.name}`, fstype: 'auto', readonly: false },
    fields: [{ name: 'mountpoint', label: t('sto.mountpoint'), required: true, full: true }, { name: 'fstype', label: t('sto.fstype'), type: 'select', options: ['auto', 'ext4', 'vfat', 'xfs', 'btrfs', 'ntfs', 'exfat', 'iso9660'].map(x => ({ value: x, label: x })) },
      { name: 'readonly', label: t('sto.readonly'), type: 'checkbox' }] });
  const umount = mp => runAction({ action: 'storage.umount', title: `${t('sto.umount')}: ${mp}`, iconName: 'eject', submitLabel: t('sto.umount'), fixed: { mountpoint: mp } });
  const format = dev => runAction({ action: 'storage.format', title: `${t('sto.format')}: ${dev.path}`, iconName: 'alert', submitLabel: t('sto.format'), fixed: { device: dev.path },
    intro: h('span.badge.err', icon('alert', 'sm'), t('sto.format_warn')), values: { fstype: 'ext4', label: 'lactest' },
    fields: [{ name: 'fstype', label: t('sto.fstype'), type: 'select', options: ['ext4', 'vfat', 'xfs'].map(x => ({ value: x, label: x })) }, { name: 'label', label: t('label') }] });
  const luksOpen = dev => runAction({ action: 'luks.open', title: `LUKS open: ${dev.path}`, iconName: 'unlock', submitLabel: t('open'), fixed: { device: dev.path }, values: { name: `lac-test-${dev.name}` },
    fields: [{ name: 'name', label: '/dev/mapper/…', required: true }, { name: 'passphrase', label: t('password'), type: 'password', required: true }] });

  async function load() { clear(body, loading()); d = await api.get('/api/storage'); draw(); }
  function devActions(x) {
    const b = [];
    if (x.type === 'loop' || x.type === 'part' || x.type === 'disk' || x.type === 'crypt') {
      if (x.mountpoint && userMount(x.mountpoint)) b.push(h('button.btn.sm', { onclick: () => umount(x.mountpoint) }, icon('eject', 'sm'), t('sto.umount')));
      else if (!x.mountpoint && x.fstype && x.fstype !== 'crypto_LUKS' && x.fstype !== 'swap') b.push(h('button.btn.sm', { onclick: () => mount(x) }, icon('folder', 'sm'), t('sto.mount')));
      if (x.fstype === 'crypto_LUKS') b.push(h('button.btn.sm', { onclick: () => luksOpen(x) }, icon('unlock', 'sm'), 'LUKS open'));
      if (!x.mountpoint && !isSnap(x) && x.type !== 'disk' && !(x.children || []).length) b.push(h('button.btn.sm.danger', { onclick: () => format(x) }, icon('alert', 'sm'), t('sto.format')));
    }
    return b;
  }
  function node(x, depth) {
    const pct = x['fsuse%'] ? parseInt(x['fsuse%']) : null;
    return [h('div.tree-row', { style: { paddingLeft: `${8 + depth * 22}px` } },
      h('div.row', { style: { gap: '8px', flex: '1', minWidth: 0, flexWrap: 'nowrap' } }, depth ? h('span.muted', '└') : null, icon(x.type === 'disk' ? 'disk' : x.type === 'loop' ? 'layers' : x.type === 'crypt' ? 'lock' : 'database', 'sm'),
        h('b.mono', x.name), h('span.badge', x.type), x.fstype ? h('span.badge.info', x.fstype) : null, x.label ? h('span.muted.small', x.label) : null, x.model ? h('span.muted.small', x.model) : null),
      h('div.mono.small', { style: { width: '80px', textAlign: 'right' } }, fmt.bytes(x.size)),
      h('div', { style: { width: '220px' } }, x.mountpoint ? [h('div.mono.small', x.mountpoint), pct !== null && !isSnap(x) ? bar(pct) : null] : h('span.muted.small', '—')),
      h('div.row', { style: { gap: '4px', width: '230px', justifyContent: 'flex-end' } }, devActions(x))),
    ...(x.children || []).map(c => node(c, depth + 1))];
  }
  function draw() {
    if (!d) return;
    if (tab === 'tree') {
      const devs = d.devices.filter(x => showSnap || !isSnap(x)), hidden = d.devices.length - devs.length;
      clear(body, h('div.row.small', { style: { margin: '0 2px 10px' } }, h('label.row', { style: { gap: '6px' } }, h('input', { type: 'checkbox', checked: showSnap, onchange: e => { showSnap = e.target.checked; draw(); } }), t('sto.show_snap'), hidden ? h('span.muted', `(${hidden})`) : null)),
        h('div.card', h('div.tree', devs.map(x => node(x, 0)))), h('div', { style: { height: '14px' } }),
        card(t('sto.practice'), h('div.small', t('sto.practice_text')), { iconName: 'info' }), sourceLine(['lsblk -J -b -o NAME,PATH,TYPE,SIZE,FSTYPE,MOUNTPOINT,…', 'findmnt -J', 'losetup -J -l']));
    } else if (tab === 'mounts') {
      const flat = []; const walk = (a, dep) => a.forEach(m => { flat.push({ ...m, dep }); walk(m.children || [], dep + 1); }); walk(d.mounts, 0);
      clear(body, h('div.card', dataTable({ key: 'target', rows: flat, columns: [
        { key: 'target', label: t('sto.mountpoint'), sort: true, render: m => h('span.mono', { style: { paddingLeft: `${m.dep * 12}px` } }, m.target) },
        { key: 'source', label: t('device'), sort: true, render: m => h('span.mono.small', m.source) }, { key: 'fstype', label: t('sto.fstype'), sort: true },
        { key: 'use%', label: t('sto.usage'), render: m => m['use%'] ? h('div', { style: { width: '120px' } }, bar(parseInt(m['use%'])), h('div.sub', `${m.used || ''} / ${m.size || ''}`)) : '' },
        { key: 'options', label: t('options'), render: m => h('span.mono.tiny.muted', m.options) },
        { key: '', label: '', cls: 'actions', render: m => userMount(m.target) ? h('button.btn.sm', { onclick: () => umount(m.target) }, icon('eject', 'sm'), t('sto.umount')) : '' }] }).el));
    } else {
      clear(body, h('div.card', dataTable({ key: 'name', rows: d.loops, columns: [
        { key: 'name', label: t('device'), sort: true, render: l => h('b.mono', l.name) }, { key: 'back-file', label: t('sto.backing'), render: l => h('span.mono.small', l['back-file'] || '—') },
        { key: 'ro', label: 'RO', render: l => l.ro ? t('yes') : t('no') },
        { key: '', label: '', cls: 'actions', render: l => /\/snap\//.test(l['back-file'] || '') ? h('span.muted.tiny', 'snap') : h('button.btn.sm', { onclick: () => runAction({ action: 'storage.loop_detach', title: `${t('sto.detach')}: ${l.name}`, iconName: 'eject', fixed: { device: l.name }, submitLabel: t('sto.detach') }) }, icon('eject', 'sm'), t('sto.detach')) }],
        toolbar: [h('button.btn.sm.primary', { onclick: attach }, icon('link', 'sm'), t('sto.attach'))] }).el));
    }
  }
  function createImage() {
    runAction({ action: 'storage.image_create', title: t('sto.image'), iconName: 'disk', submitLabel: t('create'), values: { path: `/tmp/lac-test-disk.img`, size_mb: 64 },
      fields: [{ name: 'path', label: t('sto.image_path'), required: true, full: true }, { name: 'size_mb', label: t('sto.size_mb'), type: 'number' }] });
  }
  async function attach() {
    const p = await pickPath({ mode: 'file', start: '/tmp' });
    if (p && p[0]) runAction({ action: 'storage.loop_attach', title: `${t('sto.attach')}: ${p[0]}`, iconName: 'link', fixed: { image: p[0] }, submitLabel: t('sto.attach') });
  }
  await load();
  return { refresh: load };
}
