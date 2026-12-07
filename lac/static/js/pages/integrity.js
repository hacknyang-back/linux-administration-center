import { t, addStrings } from '../i18n.js';
import { h, icon, pageHead, card } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'int.desc': ['Hash files with sha256sum (and friends), compare with a published checksum, or record a baseline of a folder and detect later changes.',
    'sha256sum 등으로 파일 해시를 계산하고, 공개된 체크섬과 비교하거나, 폴더의 기준선을 기록해 이후 변경을 탐지합니다.'],
  'int.hash': ['Compute hashes', '해시 계산'], 'int.hash_text': ['One "HASH  PATH" line per file. Optionally save a checksum file that sha256sum -c can verify later.', '파일마다 "해시  경로" 한 줄. 나중에 sha256sum -c 로 검증할 체크섬 파일을 저장할 수 있습니다.'],
  'int.compare': ['Compare with expected hash', '기대 해시와 비교'], 'int.compare_text': ['Paste the checksum from a download page to confirm the file was not corrupted or tampered with.', '다운로드 페이지의 체크섬을 붙여 넣어 파일이 손상·변조되지 않았는지 확인합니다.'],
  'int.baseline': ['Folder baseline', '폴더 기준선'], 'int.baseline_text': ['Record the SHA-256 of every file in a folder, then check later: OK, FAILED (modified), missing, or new files.', '폴더 안 모든 파일의 SHA-256 을 기록하고, 나중에 OK / FAILED(변경) / 누락 / 새 파일을 확인합니다.'],
  'int.algorithm': ['Algorithm', '알고리즘'], 'int.files': ['Files', '파일'], 'int.save_to': ['Save checksum file (optional)', '체크섬 파일 저장 (선택)'], 'int.expected': ['Expected hash', '기대 해시'],
  'int.file': ['File', '파일'], 'int.directory': ['Folder', '폴더'], 'int.baseline_file': ['Baseline file', '기준선 파일'], 'int.create_baseline': ['Create baseline', '기준선 생성'],
  'int.check_baseline': ['Check baseline', '기준선 확인'], 'int.md5_note': ['MD5 and SHA-1 are broken for security; use them only to compare with old published values.', 'MD5, SHA-1 은 보안상 취약합니다. 예전에 공개된 값과 비교할 때만 사용하세요.'],
});
const ALG = ['sha256', 'sha512', 'sha1', 'md5'].map(x => ({ value: x, label: x + 'sum' }));

export async function render(root, ctx) {
  const hash = () => runAction({ action: 'integrity.hash', title: t('int.hash'), iconName: 'hash', submitLabel: t('run'), values: { paths: [], algorithm: 'sha256', save_to: '' },
    fields: [{ name: 'paths', label: t('int.files'), type: 'paths', mode: 'file', required: true }, { name: 'algorithm', label: t('int.algorithm'), type: 'select', options: ALG, help: t('int.md5_note') },
      { name: 'save_to', label: t('int.save_to'), placeholder: '/tmp/lac-test-SHA256SUMS' }] });
  const compare = () => runAction({ action: 'integrity.compare', title: t('int.compare'), iconName: 'shieldcheck', submitLabel: t('run'), values: { algorithm: 'sha256' },
    fields: [{ name: 'path', label: t('int.file'), type: 'path', mode: 'file', required: true }, { name: 'expected', label: t('int.expected'), full: true, required: true, placeholder: 'e3b0c44298fc1c149afbf4c8996fb924…' },
      { name: 'algorithm', label: t('int.algorithm'), type: 'select', options: ALG }] });
  const bCreate = () => runAction({ action: 'integrity.baseline_create', title: t('int.create_baseline'), iconName: 'fingerprint', submitLabel: t('create'),
    toArgs: v => ({ ...v, baseline: v.baseline || (v.directory ? `${v.directory.replace(/\/$/, '')}.lac-baseline.sha256` : '') }),
    fields: [{ name: 'directory', label: t('int.directory'), type: 'path', mode: 'dir', required: true }, { name: 'baseline', label: t('int.baseline_file'), full: true, placeholder: '/tmp/lac-test-baseline.sha256' }] });
  const bCheck = () => runAction({ action: 'integrity.baseline_check', title: t('int.check_baseline'), iconName: 'fingerprint', submitLabel: t('run'),
    fields: [{ name: 'baseline', label: t('int.baseline_file'), type: 'path', mode: 'file', required: true }] });
  const tile = (ic, title, text, cmd, buttons) => card(title, h('div', h('p.small.muted', { style: { marginTop: 0 } }, text), h('pre.code.plain.small', cmd), h('div.row', { style: { marginTop: '12px' } }, buttons)), { iconName: ic });
  root.append(pageHead('fingerprint', t('nav.integrity'), t('int.desc')), h('div.grid.c3',
    tile('hash', t('int.hash'), t('int.hash_text'), 'sha256sum FILE… > SHA256SUMS', [h('button.btn.primary', { onclick: hash }, icon('hash', 'sm'), t('int.hash'))]),
    tile('shieldcheck', t('int.compare'), t('int.compare_text'), "echo 'HASH  FILE' | sha256sum -c", [h('button.btn.primary', { onclick: compare }, icon('shieldcheck', 'sm'), t('int.compare'))]),
    tile('fingerprint', t('int.baseline'), t('int.baseline_text'), 'find DIR -type f -exec sha256sum {} + > BASE\nsha256sum -c BASE', [
      h('button.btn.primary', { onclick: bCreate }, icon('plus', 'sm'), t('int.create_baseline')), h('button.btn', { onclick: bCheck }, icon('shieldcheck', 'sm'), t('int.check_baseline'))])));
  return {};
}
