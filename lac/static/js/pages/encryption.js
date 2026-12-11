import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, card, loading, tabs, toast, dataTable, cmdLine } from '../ui.js';
import { runAction } from '../actions.js';
import { explorer, pickPath } from '../files.js';

addStrings({
  'enc.desc': ['GPG symmetric encryption for files and folders (folders are packed with tar first), and LUKS disk encryption. Passphrases go through stdin (--passphrase-fd 0) — on a remote server through a 0600 root file (--passphrase-file) that is deleted afterwards — never on a command line, and are not cached by gpg-agent.',
    '파일과 폴더의 GPG 대칭 암호화(폴더는 먼저 tar 로 묶음)와 LUKS 디스크 암호화입니다. 패스프레이즈는 stdin(--passphrase-fd 0)으로 — 원격 서버에서는 작업 후 지워지는 root 전용 0600 파일(--passphrase-file)로 — 전달되며 명령줄에 나타나지 않고 gpg-agent 에 캐시되지 않습니다.'],
  'enc.gpg': ['GPG files', 'GPG 파일'], 'enc.luks': ['LUKS volumes', 'LUKS 볼륨'], 'enc.encrypt': ['Encrypt', '암호화'], 'enc.decrypt': ['Decrypt', '복호화'],
  'enc.passphrase': ['Passphrase', '패스프레이즈'], 'enc.cipher': ['Cipher', '암호 알고리즘'], 'enc.armor': ['ASCII armor (.asc text)', 'ASCII armor (.asc 텍스트)'],
  'enc.extract_tar': ['Unpack folder archives after decrypting', '복호화 후 폴더 아카이브 풀기'], 'enc.select': ['Select files or folders to encrypt, or a .gpg file to decrypt.', '암호화할 파일이나 폴더, 또는 복호화할 .gpg 파일을 선택하세요.'],
  'enc.verify_note': ['After encrypting, LAC verifies: the packet is symmetric-key encrypted, decrypting gives the same SHA-256, and a wrong passphrase is rejected.', '암호화 후 LAC 는 대칭키 암호화 패킷인지, 복호화 결과 SHA-256 이 같은지, 틀린 패스프레이즈가 거부되는지 검증합니다.'],
  'enc.luks_format': ['Create LUKS volume', 'LUKS 볼륨 만들기'], 'enc.close': ['Close', '닫기'], 'enc.open': ['Open', '열기'], 'enc.dump': ['Header (luksDump)', '헤더 (luksDump)'],
  'enc.opened_as': ['Opened as', '열린 이름'], 'enc.luks_hint': ['Practice: Storage → create image → attach as loop, then create a LUKS volume on that loop device.', '연습: 스토리지 → 이미지 생성 → 루프 연결 후, 그 루프 장치에 LUKS 볼륨을 만드세요.'],
  'enc.mapper': ['Mapper name', '매퍼 이름'], 'enc.no_luks': ['No LUKS devices found', 'LUKS 장치가 없습니다'],
});

export async function render(root, ctx) {
  const body = h('div');
  let tab = 'gpg';
  const tb = tabs([{ id: 'gpg', label: t('enc.gpg'), icon: 'lock' }, { id: 'luks', label: t('enc.luks'), icon: 'disk' }], id => { tab = id; draw(); });
  root.append(pageHead('lock', t('nav.encryption'), t('enc.desc')), tb, body);
  let ex = null;
  const side = h('div');

  function pwFields(confirm) {
    return [{ name: 'passphrase', label: t('enc.passphrase'), type: 'password', required: true }, confirm ? { name: 'passphrase2', label: t('password_repeat'), type: 'password', required: true } : null].filter(Boolean);
  }
  function panel(sel) {
    if (!sel.length) return clear(side, card(t('enc.encrypt') + ' / ' + t('enc.decrypt'), h('div.small.muted', t('enc.select'), h('p', t('enc.verify_note'))), { iconName: 'info' }));
    const allGpg = sel.every(e => /\.(gpg|asc|pgp)$/.test(e.name));
    const dir = ex.path();
    if (allGpg && sel.length === 1) {
      const e = sel[0];
      return clear(side, card(t('enc.decrypt'), h('div', h('div.mono.small', e.path), h('div', { style: { height: '10px' } }),
        h('button.btn.primary', { onclick: () => runAction({ action: 'gpg.decrypt', title: `${t('enc.decrypt')}: ${e.name}`, iconName: 'unlock', submitLabel: t('enc.decrypt'),
          fixed: { source: e.path }, values: { dest_dir: dir, extract_tar: true },
          fields: [...pwFields(false), { name: 'dest_dir', label: t('save_to'), type: 'path', mode: 'dir', full: true }, { name: 'extract_tar', label: t('enc.extract_tar'), type: 'checkbox', full: true }] }).then(() => ex.refresh()) },
          icon('unlock', 'sm'), t('enc.decrypt'))), { iconName: 'unlock' }));
    }
    clear(side, card(t('enc.encrypt'), h('div', h('div.small', t('n_selected', { n: sel.length })), h('div.mono.tiny.muted', sel.map(e => e.name).join(', ')), h('div', { style: { height: '10px' } }),
      h('button.btn.primary', { onclick: () => runAction({ action: 'gpg.encrypt', title: `${t('enc.encrypt')} (${sel.length})`, iconName: 'lock', submitLabel: t('enc.encrypt'),
        intro: t('enc.verify_note'), fixed: { sources: sel.map(e => e.path) }, values: { dest_dir: dir, cipher: 'AES256', armor: false },
        toArgs: v => { if (v.passphrase !== v.passphrase2) throw new Error(t('pw_mismatch')); const { passphrase2, ...rest } = v; return rest; },
        fields: [...pwFields(true), { name: 'cipher', label: t('enc.cipher'), type: 'select', options: ['AES256', 'AES192', 'AES', 'CAMELLIA256', 'TWOFISH'].map(x => ({ value: x, label: x })) },
          { name: 'armor', label: t('enc.armor'), type: 'checkbox' }, { name: 'dest_dir', label: t('save_to'), type: 'path', mode: 'dir', full: true }] }).then(() => ex.refresh()) },
        icon('lock', 'sm'), t('enc.encrypt')), h('p.small.muted', t('enc.verify_note'))), { iconName: 'lock' }));
  }

  async function draw() {
    if (tab === 'gpg') {
      ex = explorer({ path: ctx.params.path || '', multiple: true, onSelect: panel });
      clear(body, h('div.grid.side', ex.el, side));
      panel([]);
    } else {
      clear(body, loading());
      const d = await api.get('/api/storage');
      const dump = h('div');
      const tbl = dataTable({ key: 'path', rows: d.luks, search: false, empty: t('enc.no_luks'), columns: [
        { key: 'path', label: t('device'), render: x => h('b.mono', x.path) }, { key: 'size', label: t('size'), render: x => h('span.small', String(Math.round(x.size / 1048576)) + ' MiB') },
        { key: 'opened_as', label: t('enc.opened_as'), render: x => x.opened_as.length ? x.opened_as.map(p => h('span.chip.static', p)) : h('span.muted.small', '—') },
        { key: '', label: '', cls: 'actions', render: x => h('div.row', { style: { gap: '4px', justifyContent: 'flex-end', flexWrap: 'nowrap' } },
          h('button.btn.sm', { onclick: async () => { clear(dump, loading()); const r = await api.get('/api/luks/dump', { device: x.path });
            clear(dump, card(`${t('enc.dump')}: ${x.path}`, h('div', r.command ? cmdLine(r.command, 'exec', '#') : null, h('pre.code', r.output || r.message)), { iconName: 'info' })); } }, icon('info', 'sm'), t('enc.dump')),
          x.opened_as.length ? h('button.btn.sm', { onclick: () => runAction({ action: 'luks.close', title: `${t('enc.close')}: ${x.opened_as[0]}`, iconName: 'lock', fixed: { name: x.opened_as[0].replace('/dev/mapper/', '') }, submitLabel: t('enc.close') }) }, icon('lock', 'sm'), t('enc.close'))
            : h('button.btn.sm.primary', { onclick: () => runAction({ action: 'luks.open', title: `${t('enc.open')}: ${x.path}`, iconName: 'unlock', submitLabel: t('enc.open'), fixed: { device: x.path }, values: { name: 'lac-test-crypt' },
              fields: [{ name: 'name', label: t('enc.mapper'), required: true }, { name: 'passphrase', label: t('enc.passphrase'), type: 'password', required: true }] }) }, icon('unlock', 'sm'), t('enc.open'))) }],
        toolbar: [h('button.btn.sm.primary', { onclick: luksFormat }, icon('plus', 'sm'), t('enc.luks_format'))] });
      const mappers = d.mappers.length ? card('/dev/mapper', h('div', d.mappers.map(m => h('div.row', { style: { margin: '4px 0' } }, h('span.mono', m), d.mappers && /^lac-test-|^luks-/.test(m) ? null : null,
        h('button.btn.sm', { onclick: () => runAction({ action: 'luks.close', title: `${t('enc.close')}: ${m}`, iconName: 'lock', fixed: { name: m }, submitLabel: t('enc.close') }) }, t('enc.close'))))), { iconName: 'layers' }) : null;
      clear(body, h('div.card', tbl.el), h('div.small.muted', { style: { margin: '10px 2px' } }, icon('info', 'sm'), ' ', t('enc.luks_hint')), mappers, dump);
      async function luksFormat() {
        const devs = []; const walk = a => a.forEach(x => { if (['loop', 'part'].includes(x.type) && !x.mountpoint && !(x.children || []).length) devs.push(x.path); walk(x.children || []); }); walk(d.devices);
        runAction({ action: 'luks.format', title: t('enc.luks_format'), iconName: 'lock', submitLabel: t('create'), intro: h('span.badge.err', icon('alert', 'sm'), t('sto.format_warn')),
          values: { device: devs[0] || '' },
          toArgs: v => { if (v.passphrase !== v.passphrase2) throw new Error(t('pw_mismatch')); return { device: v.device, passphrase: v.passphrase }; },
          fields: [{ name: 'device', label: t('device'), type: 'select', full: true, options: devs.map(x => ({ value: x, label: x })) }, ...pwFields(true)] });
      }
    }
  }
  draw();
  return { refresh: () => tab === 'gpg' ? ex && ex.refresh() : draw() };
}
