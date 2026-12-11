import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, card, loading, dataTable, fmt, sourceLine } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'bk.mirror': ['Mirror folder (rsync)', '폴더 미러링 (rsync)'], 'bk.mirror_src': ['Source folder (its contents are copied)', '원본 폴더 (내용이 복사됨)'], 'bk.mirror_dest': ['Mirror folder', '미러 폴더'],
  'bk.dry_run': ['Dry run first (--dry-run): only list what would change', '먼저 시험 실행 (--dry-run): 바뀔 내용만 보기'], 'bk.delete': ['--delete: also remove files that are gone from the source', '--delete: 원본에서 사라진 파일도 지우기'],
  'bk.mirror_intro': ['rsync copies only what differs. In the itemized output >f+++++++++ is a new file, >f.st…… a changed one (size, time), *deleting a removal. Run with the dry run first, then again without it.',
    'rsync 는 달라진 부분만 복사합니다. 출력에서 >f+++++++++ 는 새 파일, >f.st…… 는 바뀐 파일(크기·시각), *deleting 은 삭제입니다. 먼저 시험 실행 후 해제하고 다시 실행하세요.'],
  'bk.incremental': ['Incremental (tar --listed-incremental)', '증분 (tar --listed-incremental)'], 'bk.new_chain': ['Start a new chain (level 0)', '새 체인 시작 (레벨 0)'],
  'bk.full': ['full', '전체'], 'bk.inc': ['changes only', '변경분만'],
  'bk.inc_help': ['LABEL.snar in the backup folder records what was saved: the first backup is level 0 (everything), each next one holds only what changed since the previous one. Restore level 0, then each level in order.',
    '백업 폴더의 라벨.snar 가 저장 내역을 기록합니다: 첫 백업은 레벨 0 (전체), 다음부터는 이전 백업 이후 바뀐 것만 담습니다. 복원은 레벨 0 부터 순서대로 합니다.'],
  'bk.desc': ['tar backups (full, or incremental with tar --listed-incremental) with a SHA-256 checksum file and a manifest. Every backup is verified after creation (sha256sum -c, tar -tf); restores re-check the checksum first.',
    'SHA-256 체크섬 파일과 매니페스트를 포함한 tar 백업(전체, 또는 tar --listed-incremental 증분)입니다. 생성 후 sha256sum -c, tar -tf 로 검증하고, 복원 전에도 체크섬을 다시 확인합니다.'],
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
  root.append(pageHead('save', t('nav.backup'), t('bk.desc'), [h('button.btn', { onclick: mirror }, icon('refresh', 'sm'), t('bk.mirror')), h('button.btn.primary', { onclick: create }, icon('plus', 'sm'), t('bk.create'))]), list);

  async function load() {
    clear(list, loading());
    const d = await api.get('/api/backups', dir ? { dir } : {});
    dir = d.dir;
    const tbl = dataTable({ key: 'archive_path', rows: d.backups, empty: t('bk.empty'), columns: [
      { key: 'label', label: t('bk.label'), sort: true, render: b => h('div', h('div.name', b.label, b.incremental ? h('span.badge', { class: b.level ? '' : 'info', style: { marginLeft: '6px' }, title: `tar --listed-incremental=${b.snar}` }, `L${b.level} · ${t(b.level ? 'bk.inc' : 'bk.full')}`) : null), h('div.sub.mono', b.archive_path)) },
      { key: 'created', label: t('bk.created'), sort: true, render: b => h('span.small', { style: { whiteSpace: 'nowrap' } }, (b.created || '').replace('T', ' ')) },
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
  function mirror() {
    runAction({ action: 'backup.sync', title: t('bk.mirror'), iconName: 'refresh', intro: t('bk.mirror_intro'),
      values: { source: '', dest: `${dir}/mirror`, delete: false, dry_run: true },
      fields: [{ name: 'source', label: t('bk.mirror_src'), type: 'path', mode: 'dir', required: true, full: true }, { name: 'dest', label: t('bk.mirror_dest'), type: 'path', mode: 'dir', required: true, full: true },
        { name: 'dry_run', label: t('bk.dry_run'), type: 'checkbox' }, { name: 'delete', label: t('bk.delete'), type: 'checkbox' }] });
  }
  function create() {
    runAction({ action: 'backup.create', title: t('bk.create'), iconName: 'save', submitLabel: t('create'),
      values: { sources: [], dest_dir: dir, label: 'lac-test-backup', compression: 'gz' },
      fields: [{ name: 'sources', label: t('bk.sources'), type: 'paths', required: true }, { name: 'dest_dir', label: t('bk.dest'), type: 'path', mode: 'dir' },
        { name: 'label', label: t('bk.label'), required: true }, { name: 'compression', label: t('bk.compression'), type: 'select', options: [{ value: 'none', label: 'tar' }, { value: 'gz', label: 'tar.gz' }, { value: 'xz', label: 'tar.xz' }] },
        { name: 'incremental', label: t('bk.incremental'), type: 'checkbox', help: t('bk.inc_help') }, { name: 'new_chain', label: t('bk.new_chain'), type: 'checkbox' }] });
  }
  await load();
  return { refresh: load };
}
