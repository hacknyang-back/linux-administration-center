import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, card, loading, dataTable, fmt, sourceLine } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'bk.desc': ['tar backups with a SHA-256 checksum file and a manifest. Every backup is verified after creation (sha256sum -c, tar -tf); restores re-check the checksum first.',
    'SHA-256 체크섬 파일과 매니페스트를 포함한 tar 백업입니다. 생성 후 sha256sum -c, tar -tf 로 검증하고, 복원 전에도 체크섬을 다시 확인합니다.'],
  'bk.create': ['New backup', '새 백업'], 'bk.sources': ['Files and folders to back up', '백업할 파일과 폴더'], 'bk.dest': ['Backup folder', '백업 폴더'],
  'bk.label': ['Label', '레이블'], 'bk.compression': ['Compression', '압축'], 'bk.list': ['Backups', '백업 목록'], 'bk.verify': ['Verify', '검증'], 'bk.restore': ['Restore', '복원'],
  'bk.restore_to': ['Restore into folder', '복원할 폴더'], 'bk.created': ['Created', '생성 시각'], 'bk.files': ['Files', '파일 수'], 'bk.missing': ['archive missing', '아카이브 없음'],
  'bk.restore_note': ['Files are extracted below the target folder with their original absolute paths (e.g. target/home/…). Restoring into "/" overwrites live files and needs retyping.',
    '파일은 원래 절대 경로 구조로 대상 폴더 아래에 풀립니다 (예: 대상/home/…). "/" 로 복원하면 현재 파일을 덮어쓰므로 다시 입력해야 합니다.'],
  'bk.empty': ['No backups in this folder yet', '이 폴더에 아직 백업이 없습니다'],
});

export async function render(root, ctx) {
  const list = h('div');
  let dir = '';
  root.append(pageHead('save', t('nav.backup'), t('bk.desc'), [h('button.btn.primary', { onclick: create }, icon('plus', 'sm'), t('bk.create'))]), list);

  async function load() {
    clear(list, loading());
    const d = await api.get('/api/backups', dir ? { dir } : {});
    dir = d.dir;
    const tbl = dataTable({ key: 'archive_path', rows: d.backups, empty: t('bk.empty'), columns: [
      { key: 'label', label: t('bk.label'), sort: true, render: b => h('div', h('div.name', b.label), h('div.sub.mono', b.archive_path)) },
      { key: 'created', label: t('bk.created'), sort: true, render: b => h('span.small', b.created) },
      { key: 'sources', label: t('bk.sources'), render: b => h('div.mono.tiny', (b.sources || []).map(s => h('div', s))) },
      { key: 'size', label: t('size'), num: true, sort: true, render: b => b.archive_exists ? fmt.bytes(b.size || 0) : h('span.badge.err', t('bk.missing')) },
      { key: 'sha256', label: 'SHA-256', render: b => h('span.mono.tiny', { title: b.sha256 }, (b.sha256 || '').slice(0, 16) + '…') },
      { key: '', label: '', cls: 'actions', render: b => b.archive_exists ? h('div.row', { style: { gap: '4px', flexWrap: 'nowrap', justifyContent: 'flex-end' } },
        h('button.btn.sm', { onclick: () => runAction({ action: 'backup.verify', title: `${t('bk.verify')}: ${b.label}`, iconName: 'shieldcheck', fixed: { archive: b.archive_path }, submitLabel: t('bk.verify') }) }, icon('shieldcheck', 'sm'), t('bk.verify')),
        h('button.btn.sm', { onclick: () => runAction({ action: 'backup.restore', title: `${t('bk.restore')}: ${b.label}`, iconName: 'undo', submitLabel: t('bk.restore'), intro: t('bk.restore_note'),
          fixed: { archive: b.archive_path }, values: { target: `/tmp/lac-test-restore` }, fields: [{ name: 'target', label: t('bk.restore_to'), type: 'path', mode: 'dir', full: true }] }) }, icon('undo', 'sm'), t('bk.restore'))) : '' }],
      toolbar: [h('span.small.muted', t('bk.dest'), ': '), h('code.small', dir), h('button.btn.sm', { onclick: load }, icon('refresh', 'sm'))] });
    clear(list, h('div.card', tbl.el), sourceLine(d._source));
  }
  function create() {
    runAction({ action: 'backup.create', title: t('bk.create'), iconName: 'save', submitLabel: t('create'),
      values: { sources: [], dest_dir: dir, label: 'lac-test-backup', compression: 'gz' },
      fields: [{ name: 'sources', label: t('bk.sources'), type: 'paths', required: true }, { name: 'dest_dir', label: t('bk.dest'), type: 'path', mode: 'dir' },
        { name: 'label', label: t('bk.label'), required: true }, { name: 'compression', label: t('bk.compression'), type: 'select', options: [{ value: 'none', label: 'tar' }, { value: 'gz', label: 'tar.gz' }, { value: 'xz', label: 'tar.xz' }] }] });
  }
  await load();
  return { refresh: load };
}
