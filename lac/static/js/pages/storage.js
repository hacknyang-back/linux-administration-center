import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, card, loading, sourceLine, fmt, bar, tabs, dataTable } from '../ui.js';
import { runAction } from '../actions.js';
import { pickPath } from '../files.js';

addStrings({
  'sto.swap': ['Swap', '스왑'], 'sto.swap_new': ['Create swap file', '스왑 파일 만들기'], 'sto.swap_persist': ['Also at boot (/etc/fstab)', '부팅 시에도 (/etc/fstab)'],
  'sto.swap_mem': ['Memory and swap (/proc/meminfo)', '메모리와 스왑 (/proc/meminfo)'], 'sto.swap_on': ['on', '사용 중'], 'sto.swap_off': ['off', '꺼짐'],
  'sto.swap_boot': ['at boot', '부팅 시 켜짐'], 'sto.swap_noboot': ['not in fstab', 'fstab 에 없음'], 'sto.swap_used': ['Used / size', '사용 / 크기'],
  'sto.swap_turn_on': ['swapon', 'swapon'], 'sto.swap_turn_off': ['swapoff', 'swapoff'],
  'sto.swappiness_help': ['0–200; higher means the kernel moves idle memory to swap sooner (sysctl vm.swappiness)', '0–200, 클수록 커널이 쓰지 않는 메모리를 더 일찍 스왑으로 옮깁니다 (sysctl vm.swappiness)'],
  'sto.swap_explain': ['"on" comes from swapon --show (what the kernel uses now); "at boot" from /etc/fstab. A swap partition: format a partition as swap on the devices tab, then swapon it here.',
    '"사용 중" 은 swapon --show (커널이 지금 쓰는 것), "부팅 시 켜짐" 은 /etc/fstab 기준입니다. 스왑 파티션은 장치 탭에서 파티션을 swap 으로 포맷한 뒤 여기서 swapon 합니다.'],
  'sto.part_table': ['Partition table', '파티션 테이블'], 'sto.part_label': ['Type', '형식'], 'sto.part_add': ['Partition', '파티션'], 'sto.part_rm': ['Delete partition', '파티션 삭제'],
  'sto.part_start': ['Start', '시작'], 'sto.part_end': ['End', '끝'], 'sto.part_end_help': ['e.g. 300MiB, 2GiB, or 100% for the rest of the disk', '예: 300MiB, 2GiB, 디스크 끝까지는 100%'],
  'sto.snapshot': ['Snapshot', '스냅숏'], 'sto.snap_of': ['snapshot of', '스냅숏 원본:'], 'sto.snap_merge': ['Roll back (merge)', '되돌리기 (병합)'], 'sto.snap_size': ['Room for changes (-L)', '변경분 공간 (-L)'],
  'sto.snap_help': ['Only blocks changed on the origin after now are stored here; when it fills up, the snapshot becomes invalid.', '지금 이후 원본에서 바뀌는 블록만 여기에 저장됩니다. 가득 차면 스냅숏은 무효가 됩니다.'],
  'sto.fstab_add': ['Mount at boot', '부팅 시 마운트'], 'sto.fstab_manual': ['not written by LAC', 'LAC 가 쓴 줄 아님'], 'sto.fstab_remove': ['Remove from fstab', 'fstab 에서 제거'], 'sto.ro': ['read-only (ro)', '읽기 전용 (ro)'],
  'sto.fstab_desc': ['Mounts made at boot (systemd reads /etc/fstab). LAC writes UUID=… lines with nofail and removes only its own lines.', '부팅 시 마운트되는 항목입니다 (systemd 가 /etc/fstab 을 읽음). LAC 는 nofail 이 붙은 UUID=… 줄을 쓰고 자기 줄만 지웁니다.'],
  'sto.replace': ['Replace', '교체'], 'sto.replace_with': ['New device (--with)', '새 장치 (--with)'], 'sto.grow': ['Add mirror', '미러 추가'],
  'sto.in_conf': ['in mdadm.conf', 'mdadm.conf 에 기록됨'], 'sto.not_in_conf': ['not in mdadm.conf (name may change at boot)', 'mdadm.conf 에 없음 (부팅 시 이름이 바뀔 수 있음)'],
  'sto.persist': ['Record in mdadm.conf', 'mdadm.conf 에 기록'], 'sto.unpersist': ['Remove from mdadm.conf', 'mdadm.conf 에서 제거'],
  'sto.desc': ['Block devices (lsblk), mounts (findmnt) and loop devices (losetup). Practise safely with image files attached as loop devices; formatting needs you to retype the device name.',
    '블록 장치(lsblk), 마운트(findmnt), 루프 장치(losetup)를 보여줍니다. 이미지 파일을 루프 장치로 연결해 안전하게 연습하세요. 포맷은 장치 이름을 다시 입력해야 합니다.'],
  'sto.tree': ['Devices', '장치'], 'sto.mounts': ['Mounts', '마운트'], 'sto.loops': ['Loop devices', '루프 장치'], 'sto.mount': ['Mount', '마운트'], 'sto.umount': ['Unmount', '마운트 해제'],
  'sto.format': ['Format', '포맷'], 'sto.image': ['Create image file', '이미지 파일 생성'], 'sto.attach': ['Attach as loop', '루프 장치로 연결'], 'sto.detach': ['Detach', '분리'],
  'sto.show_virt': ['Show virtual filesystems (proc, sysfs, cgroup, tmpfs without size…)', '가상 파일시스템 보기 (proc, sysfs, cgroup 등)'],
  'sto.virt': ['virtual', '가상'], 'sto.virt_tip': ['A kernel/virtual filesystem: df reports no size for it, so there is no disk usage to show.', '커널·가상 파일시스템이라 df 가 크기를 보고하지 않습니다. 표시할 디스크 사용량이 없습니다.'],
  'sto.why_raid': ['Creating an array needs at least 2 unused block devices (no filesystem, not mounted, not a member); {n} found. Attach image files as loop devices first (Loop devices tab).', 'RAID 생성에는 사용하지 않는 블록 장치(파일시스템·마운트·구성원 아님)가 2개 이상 필요합니다. 현재 {n}개. 먼저 "루프 장치" 탭에서 이미지 파일을 연결하세요.'],
  'sto.why_pv': ['No unused block device or md array to turn into a PV (pvcreate). Attach a loop device or create an array first.', 'PV 로 만들 사용하지 않는 블록 장치나 RAID 배열이 없습니다 (pvcreate). 먼저 루프 장치를 연결하거나 배열을 만드세요.'],
  'sto.why_vg': ['A VG needs a PV: create one with "Create PV" first (pvcreate → vgcreate → lvcreate).', 'VG 에는 PV 가 필요합니다: 먼저 "PV 생성" (pvcreate → vgcreate → lvcreate).'],
  'sto.no_free': ['None: every block device has a filesystem, is mounted or belongs to an array/VG.', '없음: 모든 블록 장치가 파일시스템이 있거나, 마운트되었거나, 배열·VG 에 속해 있습니다.'],
  'sto.sysdisk': ['system disk', '시스템 디스크'], 'sto.sysdisk_tip': ['Holds /, /boot or /boot/efi of the running OS: LAC offers no partition or format actions on it.', '실행 중인 OS 의 /, /boot, /boot/efi 가 있는 디스크입니다. LAC 는 이 디스크에 파티션·포맷 작업을 제공하지 않습니다.'],
  'sto.mountpoint': ['Mount point', '마운트 위치'], 'sto.fstype': ['Filesystem', '파일시스템'], 'sto.readonly': ['Read-only', '읽기 전용'], 'sto.usage': ['Usage', '사용량'],
  'sto.size_mb': ['Size (MiB)', '크기 (MiB)'], 'sto.backing': ['Backing file', '원본 파일'], 'sto.image_path': ['Image file path', '이미지 파일 경로'],
  'sto.format_warn': ['Formatting destroys all data on the device.', '포맷하면 장치의 모든 데이터가 지워집니다.'], 'sto.practice': ['Practice workflow', '연습 순서'], 'sto.show_snap': ['Show snap loop devices', 'snap 루프 장치 표시'],
  'sto.quota': ['Quota', '쿼터'], 'sto.q_desc': ['Disk quota per user and group (quota tools). Mount options from findmnt; enforcement state from quotaon -p; usage, soft/hard limits and grace from repquota. Usage = blocks used / soft / hard.', '사용자·그룹별 디스크 쿼터(quota 도구). 마운트 옵션은 findmnt, 적용 상태는 quotaon -p, 사용량·soft/hard 한도·유예 시간은 repquota 에서 읽습니다. 사용량 = 사용 / soft / hard.'],
  'sto.q_missing': ['The quota tools are not installed (package quota).', 'quota 도구가 설치되어 있지 않습니다 (패키지 quota).'], 'sto.q_none': ['No filesystem is mounted with usrquota/grpquota.', 'usrquota/grpquota 로 마운트된 파일시스템이 없습니다.'],
  'sto.q_fs': ['Filesystems without quota', '쿼터가 없는 파일시스템'], 'sto.q_enable': ['Enable quota', '쿼터 켜기'], 'sto.q_disable': ['Quota off', '쿼터 끄기'], 'sto.q_system': ['system mount', '시스템 마운트'],
  'sto.q_set': ['Set limit', '한도 설정'], 'sto.q_edit': ['Edit', '수정'], 'sto.q_kind': ['Applies to', '대상'], 'sto.q_user': ['User', '사용자'], 'sto.q_group': ['Group', '그룹'],
  'sto.q_users': ['User quotas', '사용자 쿼터'], 'sto.q_groups': ['Group quotas', '그룹 쿼터'], 'sto.q_blocks': ['Space used / soft / hard', '용량 사용 / soft / hard'], 'sto.q_files': ['Files used / soft / hard', '파일 수 사용 / soft / hard'],
  'sto.q_grace': ['Grace left', '남은 유예'], 'sto.q_expired': ['expired', '만료'], 'sto.q_ok': ['within limits', '한도 이내'], 'sto.q_soft': ['over soft limit', 'soft 초과'], 'sto.q_hard': ['at hard limit', 'hard 도달'],
  'sto.q_bsoft': ['Space soft limit (e.g. 100M, 0 = none)', '용량 soft 한도 (예: 100M, 0 = 없음)'], 'sto.q_bhard': ['Space hard limit (e.g. 120M)', '용량 hard 한도 (예: 120M)'],
  'sto.q_isoft': ['Files soft limit', '파일 수 soft 한도'], 'sto.q_ihard': ['Files hard limit', '파일 수 hard 한도'],
  'sto.vol': ['RAID & LVM', 'RAID · LVM'], 'sto.vol_desc': ['Discovered from the system: /proc/mdstat (md arrays), pvs/vgs/lvs (LVM) and lsblk. Arrays and volumes created on the command line appear here after Refresh.',
    '시스템에서 직접 읽습니다: /proc/mdstat (md 배열), pvs/vgs/lvs (LVM), lsblk. 명령줄에서 만든 배열과 볼륨도 새로 고침하면 여기에 나타납니다.'],
  'sto.raid': ['Software RAID (md)', '소프트웨어 RAID (md)'], 'sto.no_raid': ['No md arrays in /proc/mdstat.', '/proc/mdstat 에 md 배열이 없습니다.'],
  'sto.mdadm_missing': ['mdadm is not installed (package mdadm).', 'mdadm 이 설치되어 있지 않습니다 (패키지 mdadm).'], 'sto.lvm_missing': ['LVM tools are not installed (package lvm2).', 'LVM 도구가 설치되어 있지 않습니다 (패키지 lvm2).'],
  'sto.install': ['Install {p}', '{p} 설치'], 'sto.raid_create': ['Create RAID', 'RAID 생성'], 'sto.members': ['Members', '구성 장치'], 'sto.level': ['Level', '레벨'],
  'sto.degraded': ['Degraded', 'Degraded (성능 저하)'], 'sto.healthy': ['Healthy', '정상'], 'sto.rebuild': ['Rebuilding', '재구성 중'], 'sto.faulty': ['faulty', '실패'], 'sto.spare': ['spare', '예비'],
  'sto.fail': ['Mark failed', '실패 처리'], 'sto.remove': ['Remove', '제거'], 'sto.add_dev': ['Add device', '장치 추가'], 'sto.stop': ['Stop', '중지'], 'sto.detail': ['Detail', '상세'],
  'sto.lvm': ['LVM', 'LVM'], 'sto.no_vg': ['No volume groups.', '볼륨 그룹이 없습니다.'], 'sto.pv_create': ['Create PV', 'PV 생성'], 'sto.vg_create': ['Create VG', 'VG 생성'],
  'sto.lv_create': ['Create LV', 'LV 생성'], 'sto.extend': ['Extend', '확장'], 'sto.free_pvs': ['Physical volumes not in a VG', 'VG 에 속하지 않은 물리 볼륨'], 'sto.free_devs': ['Unused block devices (candidates)', '사용하지 않는 블록 장치 (후보)'],
  'sto.vg_name': ['Volume group', '볼륨 그룹'], 'sto.lv_name': ['LV name', 'LV 이름'], 'sto.size': ['Size (e.g. 100M, 1G)', '크기 (예: 100M, 1G)'], 'sto.add_size': ['Add (e.g. +50M)', '추가 크기 (예: +50M)'],
  'sto.resizefs': ['Grow the filesystem too (--resizefs)', '파일시스템도 늘리기 (--resizefs)'], 'sto.devices': ['Devices', '장치'], 'sto.array': ['Array (/dev/mdN)', '배열 (/dev/mdN)'],
  'sto.lvm_err': ['LVM could not be read: {m}', 'LVM 을 읽지 못했습니다: {m}'], 'sto.chain': ['Layers: device → RAID → PV → VG → LV → filesystem / mount', '계층: 장치 → RAID → PV → VG → LV → 파일시스템 / 마운트'],
  'sto.zero': ['Erase RAID superblock', 'RAID superblock 지우기'], 'sto.pv_remove': ['Remove PV label', 'PV 레이블 제거'],
  'sto.practice_text': ['1. Create image file  →  2. Attach as loop  →  3. Partition table (GPT)  →  4. Partition  →  5. Format (ext4)  →  6. Mount  →  7. Mount at boot (fstab)  →  8. Unmount  →  9. Detach. (Steps 3–4 are optional: a loop can also be formatted whole.)',
    '1. 이미지 파일 생성 → 2. 루프 장치 연결 → 3. 파티션 테이블 (GPT) → 4. 파티션 → 5. 포맷 (ext4) → 6. 마운트 → 7. 부팅 시 마운트 (fstab) → 8. 마운트 해제 → 9. 분리. (3–4 는 선택: 루프 전체를 바로 포맷할 수도 있음)'],
});

export async function render(root, ctx) {
  const body = h('div');
  let tab = 'tree', d = null, showSnap = false, quota = null;
  const st = { virt: false };
  const isSnap = x => x.type === 'loop' && (x.fstype === 'squashfs' || /^\/snap\//.test(x.mountpoint || ''));
  const userMount = mp => /^\/(mnt|media|tmp|srv)\//.test(mp || '');
  const tb = tabs([{ id: 'tree', label: t('sto.tree'), icon: 'disk' }, { id: 'mounts', label: t('sto.mounts'), icon: 'folder' }, { id: 'loops', label: t('sto.loops'), icon: 'layers' }, { id: 'vol', label: t('sto.vol'), icon: 'database' }, { id: 'quota', label: t('sto.quota'), icon: 'user' }, { id: 'swap', label: t('sto.swap'), icon: 'memory' }], id => { tab = id; draw(); });
  root.append(pageHead('disk', t('nav.storage'), t('sto.desc'), [h('button.btn', { onclick: load }, icon('refresh', 'sm'), t('refresh')),
    h('button.btn.primary', { onclick: createImage }, icon('plus', 'sm'), t('sto.image'))]), tb, body);

  const mount = dev => runAction({ action: 'storage.mount', title: `${t('sto.mount')}: ${dev.path}`, iconName: 'folder', submitLabel: t('sto.mount'), fixed: { device: dev.path },
    values: { mountpoint: `/mnt/lac-test-${dev.name}`, fstype: 'auto', readonly: false },
    fields: [{ name: 'mountpoint', label: t('sto.mountpoint'), required: true, full: true }, { name: 'fstype', label: t('sto.fstype'), type: 'select', options: ['auto', 'ext4', 'vfat', 'xfs', 'btrfs', 'ntfs', 'exfat', 'iso9660'].map(x => ({ value: x, label: x })) },
      { name: 'readonly', label: t('sto.readonly'), type: 'checkbox' }] });
  const umount = mp => runAction({ action: 'storage.umount', title: `${t('sto.umount')}: ${mp}`, iconName: 'eject', submitLabel: t('sto.umount'), fixed: { mountpoint: mp } });
  const format = dev => runAction({ action: 'storage.format', title: `${t('sto.format')}: ${dev.path}`, iconName: 'alert', submitLabel: t('sto.format'), fixed: { device: dev.path },
    intro: h('span.badge.err', icon('alert', 'sm'), t('sto.format_warn')), values: { fstype: 'ext4', label: 'lactest' },
    fields: [{ name: 'fstype', label: t('sto.fstype'), type: 'select', options: ['ext4', 'vfat', 'xfs', 'swap'].map(x => ({ value: x, label: x })) }, { name: 'label', label: t('label') }] });
  const luksOpen = dev => runAction({ action: 'luks.open', title: `LUKS open: ${dev.path}`, iconName: 'unlock', submitLabel: t('open'), fixed: { device: dev.path }, values: { name: `lac-test-${dev.name}` },
    fields: [{ name: 'name', label: '/dev/mapper/…', required: true }, { name: 'passphrase', label: t('password'), type: 'password', required: true }] });

  let vol = null;
  async function load() { clear(body, loading()); d = await api.get('/api/storage'); vol = tab === 'vol' ? await api.get('/api/storage/volumes') : null; quota = tab === 'quota' ? await api.get('/api/storage/quota') : null; draw(); }
  const SYS = ['/', '/boot', '/boot/efi', '/usr', '/var', '/home', '[SWAP]'];
  const mountsBelow = x => [x.mountpoint, ...(x.children || []).flatMap(mountsBelow)].filter(Boolean);
  const nextStart = x => {   // MiB after the last partition (parted aligns it), 1MiB on an empty table
    const ends = (x.children || []).filter(c => c.type === 'part' && c.start != null).map(c => c.start + c.size);
    return ends.length ? `${Math.ceil(Math.max(...ends) / 1048576)}MiB` : '1MiB';
  };
  function partActions(x, sys) {
    if (sys || (!['disk', 'loop'].includes(x.type) && x.type !== 'part')) return [];
    if (x.type === 'part') return x.mountpoint || (x.children || []).length || ['linux_raid_member', 'LVM2_member', 'swap'].includes(x.fstype) ? []
      : [h('button.btn.sm', { title: `parted rm ${x.number}`, onclick: () => runAction({ action: 'part.remove', title: `${t('sto.part_rm')}: ${x.path}`, iconName: 'trash', fixed: { partition: x.path } }) }, icon('trash', 'sm'))];
    if (mountsBelow(x).some(m => SYS.includes(m)) || x.fstype || x.ro) return [];
    if (!x.pttype) return [h('button.btn.sm', { onclick: () => runAction({ action: 'part.mklabel', title: `${t('sto.part_table')}: ${x.path}`, iconName: 'layers', fixed: { device: x.path }, values: { label: 'gpt' },
      fields: [{ name: 'label', label: t('sto.part_label'), type: 'select', options: [{ value: 'gpt', label: 'GPT' }, { value: 'msdos', label: 'msdos (MBR)' }] }] }) }, t('sto.part_table'))];
    return [h('button.btn.sm', { onclick: () => runAction({ action: 'part.add', title: `${t('sto.part_add')}: ${x.path}`, iconName: 'plus', fixed: { device: x.path }, values: { start: nextStart(x), end: '100%' },
      fields: [{ name: 'start', label: t('sto.part_start'), help: '1MiB · 200MiB · 1GiB' }, { name: 'end', label: t('sto.part_end'), help: t('sto.part_end_help') }] }) }, icon('plus', 'sm'), t('sto.part_add'))];
  }
  function devActions(x, sys) {
    const b = partActions(x, sys);
    if (['loop', 'part', 'disk', 'crypt', 'lvm'].includes(x.type) || /^raid/.test(x.type || '')) {
      if (x.mountpoint && userMount(x.mountpoint)) b.push(h('button.btn.sm', { onclick: () => umount(x.mountpoint) }, icon('eject', 'sm'), t('sto.umount')));
      else if (!x.mountpoint && x.fstype && x.fstype !== 'crypto_LUKS' && x.fstype !== 'swap') b.push(h('button.btn.sm', { onclick: () => mount(x) }, icon('folder', 'sm'), t('sto.mount')));
      if (x.fstype === 'crypto_LUKS') b.push(h('button.btn.sm', { onclick: () => luksOpen(x) }, icon('unlock', 'sm'), 'LUKS open'));
      if (!sys && !x.mountpoint && !isSnap(x) && x.type !== 'disk' && !(x.children || []).length) b.push(h('button.btn.sm.danger', { onclick: () => format(x) }, icon('alert', 'sm'), t('sto.format')));
    }
    return b;
  }
  function node(x, depth, sys = mountsBelow(x).some(m => SYS.includes(m))) {   // sys: on the system disk — no format/partition buttons
    const pct = x['fsuse%'] ? parseInt(x['fsuse%']) : null;
    return [h('div.tree-row', { style: { paddingLeft: `${8 + depth * 22}px` } },
      h('div.row', { style: { gap: '8px', flex: '1', minWidth: 0, flexWrap: 'nowrap' } }, depth ? h('span.muted', '└') : null, icon(x.type === 'disk' ? 'disk' : x.type === 'loop' ? 'layers' : x.type === 'crypt' ? 'lock' : 'database', 'sm'),
        h('b.mono', x.name), h('span.badge', x.type), x.pttype && x.type !== 'part' ? h('span.badge', { title: 'partition table' }, x.pttype === 'dos' ? 'MBR' : x.pttype.toUpperCase()) : null, x.fstype ? h('span.badge.info', x.fstype) : null, x.label ? h('span.muted.small.ell', { title: x.label }, x.label) : null, x.model ? h('span.muted.small.ell', { title: x.model }, x.model) : null,
        x.type === 'disk' && sys ? h('span.badge.warn', { title: t('sto.sysdisk_tip') }, icon('lock', 'sm'), t('sto.sysdisk')) : null),
      h('div.mono.small', { style: { width: '80px', textAlign: 'right' } }, fmt.bytes(x.size)),
      h('div', { style: { width: '220px' } }, x.mountpoint ? [h('div.mono.small.ell', { title: x.mountpoint }, x.mountpoint), pct !== null && !isSnap(x) ? bar(pct, x.ro || x.type === 'rom' ? 'neutral' : '') : null] : h('span.muted.small', '—')),
      h('div.row', { style: { gap: '4px', width: '300px', justifyContent: 'flex-end' } }, devActions(x, sys))),
    ...(x.children || []).map(c => node(c, depth + 1, sys))];
  }
  function draw() {
    if (!d) return;
    if (tab === 'tree') {
      const devs = d.devices.filter(x => showSnap || !isSnap(x)), hidden = d.devices.length - devs.length;
      clear(body, h('div.row.small', { style: { margin: '0 2px 10px' } }, h('label.row', { style: { gap: '6px' } }, h('input', { type: 'checkbox', checked: showSnap, onchange: e => { showSnap = e.target.checked; draw(); } }), t('sto.show_snap'), hidden ? h('span.muted', `(${hidden})`) : null)),
        h('div.card', h('div.tree', devs.map(x => node(x, 0)))), h('div', { style: { height: '14px' } }),
        card(t('sto.practice'), h('div.small', t('sto.practice_text')), { iconName: 'info' }), sourceLine(d._source));
    } else if (tab === 'mounts') {
      const virt = m => !/^\d+%$/.test(m['use%'] || '');      // proc/sysfs/cgroup…: df has no size (use% "-") — not a full disk
      const flat = []; const walk = (a, dep) => a.forEach(m => { if (st.virt || !virt(m)) flat.push({ ...m, dep }); walk(m.children || [], dep + 1); }); walk(d.mounts, 0);
      clear(body, h('label.row.small', { style: { gap: '6px', marginBottom: '10px' } }, h('input', { type: 'checkbox', checked: !!st.virt, onchange: e => { st.virt = e.target.checked; draw(); } }), t('sto.show_virt')),
        h('div.card', dataTable({ key: 'target', rows: flat, columns: [
        { key: 'target', label: t('sto.mountpoint'), sort: true, render: m => h('span.mono', { style: { paddingLeft: `${m.dep * 12}px` } }, m.target) },
        { key: 'source', label: t('device'), sort: true, render: m => h('span.mono.small', m.source) }, { key: 'fstype', label: t('sto.fstype'), sort: true },
        { key: 'use%', label: t('sto.usage'), render: m => virt(m) ? h('span.muted.small', { title: t('sto.virt_tip') }, t('sto.virt')) : h('div', { style: { width: '120px' } }, bar(parseInt(m['use%'])), h('div.sub', `${m.used || ''} / ${m.size || ''}`)) },
        { key: 'options', label: t('options'), render: m => h('span.mono.tiny.muted', { style: { overflowWrap: 'anywhere' } }, (m.options || '').replaceAll(',', ',\u200b')) },
        { key: '', label: '', cls: 'actions', render: m => userMount(m.target) ? h('div.row', { style: { gap: '6px', justifyContent: 'flex-end', flexWrap: 'wrap' } },
          !(d.fstab || []).some(e => e.target === m.target) && m.source.startsWith('/dev/') ? h('button.btn.sm', { onclick: () => runAction({ action: 'storage.fstab_add', title: `${t('sto.fstab_add')}: ${m.target}`,
            iconName: 'save', fixed: { device: m.source.replace(/\[.*$/, ''), mountpoint: m.target }, fields: [{ name: 'readonly', label: t('sto.ro'), type: 'checkbox' }], values: { readonly: false } }).then(load) }, t('sto.fstab_add')) : null,
          h('button.btn.sm', { onclick: () => umount(m.target) }, icon('eject', 'sm'), t('sto.umount'))) : '' }] }).el),
        h('div', { style: { height: '14px' } }),
        card('/etc/fstab', h('div.stack', { style: { gap: '8px' } }, h('div.small.muted', t('sto.fstab_desc')),
          dataTable({ key: 'target', rows: d.fstab || [], columns: [
            { key: 'target', label: t('sto.mountpoint'), render: e => h('span.mono', e.target) }, { key: 'source', label: t('device'), render: e => h('span.mono.small', e.source) },
            { key: 'fstype', label: t('sto.fstype') }, { key: 'options', label: t('options'), render: e => h('span.mono.tiny', e.options) },
            { key: 'pass', label: 'dump / pass', render: e => h('span.mono.small', `${e.dump} ${e.pass}`) },
            { key: '', label: '', cls: 'actions', render: e => e.lac ? h('div.row', { style: { gap: '6px', justifyContent: 'flex-end' } }, h('span.badge.info', 'LAC'),
              h('button.btn.sm.danger', { onclick: () => runAction({ action: 'storage.fstab_remove', title: `${t('sto.fstab_remove')}: ${e.target}`, iconName: 'x', fixed: { mountpoint: e.target } }).then(load) }, t('sto.fstab_remove')))
              : h('span.tiny.muted', t('sto.fstab_manual')) }] }).el), { iconName: 'file' }));
    } else if (tab === 'quota') {
      if (!quota) { clear(body, loading()); api.get('/api/storage/quota').then(q => { quota = q; draw(); }); return; }
      clear(body, quotaView(quota));
    } else if (tab === 'swap') {
      api.get('/api/storage/swap').then(s => { if (tab === 'swap') clear(body, swapView(s)); });
      clear(body, loading());
    } else if (tab === 'vol') {
      if (!vol) { clear(body, loading()); api.get('/api/storage/volumes').then(v => { vol = v; draw(); }); return; }
      clear(body, volumes(vol));
    } else {
      clear(body, h('div.card', dataTable({ key: 'name', rows: d.loops, columns: [
        { key: 'name', label: t('device'), sort: true, render: l => h('b.mono', l.name) }, { key: 'back-file', label: t('sto.backing'), render: l => h('span.mono.small', l['back-file'] || '—') },
        { key: 'ro', label: 'RO', render: l => l.ro ? t('yes') : t('no') },
        { key: '', label: '', cls: 'actions', render: l => /\/snap\//.test(l['back-file'] || '') ? h('span.muted.tiny', 'snap') : h('button.btn.sm', { onclick: () => runAction({ action: 'storage.loop_detach', title: `${t('sto.detach')}: ${l.name}`, iconName: 'eject', fixed: { device: l.name }, submitLabel: t('sto.detach') }) }, icon('eject', 'sm'), t('sto.detach')) }],
        toolbar: [h('button.btn.sm.primary', { onclick: attach }, icon('link', 'sm'), t('sto.attach'))] }).el));
    }
  }
  // ------------------------------------------------------------ swap (swapon --show = kernel, /etc/fstab = boot)
  function swapView(s) {
    const m = s.mem || {}, boot = new Set(s.fstab.map(e => e.source)), act = new Set(s.active.map(a => a.name));
    const usePct = (u, tot) => tot ? 100 * u / tot : 0;
    const create = () => runAction({ action: 'swap.file_create', title: t('sto.swap_new'), iconName: 'plus', values: { path: '/lac-swapfile', size_mb: 256, persist: false },
      fields: [{ name: 'path', label: t('path'), required: true, full: true }, { name: 'size_mb', label: 'MiB', type: 'number' }, { name: 'persist', label: t('sto.swap_persist'), type: 'checkbox' }] });
    const btn = (action, path, label, ic, cls = '') => h(`button.btn.sm${cls}`, { onclick: () => runAction({ action, title: `${label}: ${path}`, iconName: ic, fixed: { path } }) }, icon(ic, 'sm'), label);
    const rows = [...s.active.map(a => ({ ...a, on: true })), ...s.fstab.filter(e => !act.has(e.source)).map(e => ({ name: e.source, type: '—', size: null, used: null, prio: null, on: false }))];
    return h('div.stack', { style: { gap: '14px' } },
      card(t('sto.swap_mem'), h('div.stack', { style: { gap: '10px' } },
        h('div', h('div.row.small', { style: { justifyContent: 'space-between' } }, h('span', 'RAM'), h('span.mono', `${fmt.bytes((m.MemTotal || 0) - (m.MemAvailable || 0))} / ${fmt.bytes(m.MemTotal || 0)}`)), bar(usePct((m.MemTotal || 0) - (m.MemAvailable || 0), m.MemTotal))),
        h('div', h('div.row.small', { style: { justifyContent: 'space-between' } }, h('span', 'Swap'), h('span.mono', `${fmt.bytes((m.SwapTotal || 0) - (m.SwapFree || 0))} / ${fmt.bytes(m.SwapTotal || 0)}`)), bar(usePct((m.SwapTotal || 0) - (m.SwapFree || 0), m.SwapTotal))),
        h('div.muted.small', `vm.swappiness = ${s.swappiness ?? '?'} — ${t('sto.swappiness_help')}`)), { iconName: 'activity' }),
      h('div.card', dataTable({ key: 'name', rows, columns: [
        { key: 'name', label: t('path'), render: r => h('b.mono', r.name) },
        { key: 'on', label: t('status'), render: r => h('div.row', { style: { gap: '4px', flexWrap: 'wrap' } }, h('span.badge', { class: r.on ? 'ok' : 'warn' }, r.on ? t('sto.swap_on') : t('sto.swap_off')),
            h('span.badge', { class: boot.has(r.name) ? 'info' : '', title: '/etc/fstab' }, boot.has(r.name) ? t('sto.swap_boot') : t('sto.swap_noboot'))) },
        { key: 'type', label: t('type'), render: r => h('span.small', r.type) },
        { key: 'used', label: t('sto.swap_used'), render: r => r.size == null ? h('span.muted', '—') : h('div', { style: { minWidth: '150px' } }, h('div.mono.small', `${fmt.bytes(r.used)} / ${fmt.bytes(r.size)}`), bar(usePct(r.used, r.size))) },
        { key: 'prio', label: 'PRIO', render: r => h('span.mono.small', r.prio ?? '—') },
        { key: '', label: '', cls: 'actions', render: r => h('div.row', { style: { gap: '4px', justifyContent: 'flex-end' } },
            r.on ? btn('swap.off', r.name, t('sto.swap_turn_off'), 'stop') : btn('swap.on', r.name, t('sto.swap_turn_on'), 'play'),
            !r.on && /\/lac-[^/]*$/.test(r.name) ? btn('swap.file_remove', r.name, t('delete'), 'trash', '.danger') : null) }],
        toolbar: [h('button.btn.sm.primary', { onclick: create }, icon('plus', 'sm'), t('sto.swap_new'))] }).el),
      h('div.muted.small', t('sto.swap_explain')));
  }
  // ------------------------------------------------------------ RAID & LVM (state from /proc/mdstat, pvs/vgs/lvs, lsblk)
  function quotaView(q) {
    const left = (end) => { if (!end || !q.now) return ''; const s = end - q.now; if (s <= 0) return t('sto.q_expired');
      const d = Math.floor(s / 86400), hh = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60); return d ? `${d}d ${hh}h` : hh ? `${hh}h ${m}m` : `${m}m`; };
    const kb = n => n ? fmt.bytes(n * 1024) : '∞';
    const status = r => r.block_status === 'hard' || r.file_status === 'hard' ? ['err', 'sto.q_hard'] : r.block_status === 'soft' || r.file_status === 'soft' ? ['warn', 'sto.q_soft'] : ['ok', 'sto.q_ok'];
    const setLimit = (mp, kind, r = {}) => runAction({ action: 'quota.set', title: `${t('sto.q_set')}: ${mp}`, iconName: 'user', fixed: { mountpoint: mp },
      values: { kind, name: r.name || '', block_soft: r.block_soft ? `${r.block_soft}K` : '0', block_hard: r.block_hard ? `${r.block_hard}K` : '0', inode_soft: r.file_soft || 0, inode_hard: r.file_hard || 0 },
      fields: [{ name: 'kind', label: t('sto.q_kind'), type: 'select', options: [{ value: 'user', label: t('sto.q_user') }, { value: 'group', label: t('sto.q_group') }] },
        { name: 'name', label: t('name'), required: true }, { name: 'block_soft', label: t('sto.q_bsoft') }, { name: 'block_hard', label: t('sto.q_bhard') },
        { name: 'inode_soft', label: t('sto.q_isoft'), type: 'number' }, { name: 'inode_hard', label: t('sto.q_ihard'), type: 'number' }] });
    const table = (mp, kind, rows) => rows.length ? dataTable({ key: 'name', rows, search: rows.length > 8, columns: [
      { key: 'name', label: t(kind === 'user' ? 'sto.q_user' : 'sto.q_group'), render: r => h('b.mono', r.name) },
      { key: 'block_status', label: t('status'), render: r => { const s = status(r); return h('span.badge', { class: s[0] }, t(s[1])); } },
      { key: 'block_used', label: t('sto.q_blocks'), render: r => { const lim = r.block_hard || r.block_soft; return h('div', { style: { minWidth: '180px' } },
          h('div.mono.small', `${fmt.bytes(r.block_used * 1024)} / ${kb(r.block_soft)} / ${kb(r.block_hard)}`), lim ? bar(100 * r.block_used / lim) : null); } },
      { key: 'file_used', label: t('sto.q_files'), render: r => h('span.mono.small', `${r.file_used} / ${r.file_soft || '∞'} / ${r.file_hard || '∞'}`) },
      { key: 'block_grace', label: t('sto.q_grace'), render: r => h('span.small', left(r.block_grace || r.file_grace)) },
      { key: '', label: '', cls: 'actions', render: r => h('button.btn.sm', { onclick: () => setLimit(mp, kind, r) }, t('sto.q_edit')) }] }).el
      : h('div.muted.small', '—');
    const on = q.mounts.filter(m => m.quota_opts.length), off = q.mounts.filter(m => !m.quota_opts.length);
    const mountCard = m => { const d = q.quota[m.target] || { state: {}, users: [], groups: [] };
      return card(h('span', h('span.mono', m.target), h('span.muted.small', `  ${m.source} · ${m.fstype}`)), h('div.stack', { style: { gap: '10px' } },
        h('div.row', { style: { gap: '6px', flexWrap: 'wrap' } }, ['user', 'group'].map(k => h('span.badge', { class: d.state[k] ? 'ok' : 'warn' }, `${t('sto.q_' + k)} quota: ${d.state[k] ? 'on' : 'off'}`)),
          h('span.mono.small.muted', m.quota_opts.join(','))),
        h('div.vol-h', t('sto.q_users')), table(m.target, 'user', d.users.filter(r => r.name !== 'root' || r.block_soft || r.block_hard)),
        h('div.vol-h', t('sto.q_groups')), table(m.target, 'group', d.groups.filter(r => r.name !== 'root' || r.block_soft || r.block_hard))),
        { iconName: 'user', actions: [h('button.btn.sm.primary', { onclick: () => setLimit(m.target, 'user') }, icon('plus', 'sm'), t('sto.q_set')),
          h('button.btn.sm', { onclick: () => runAction({ action: 'quota.disable', title: `${t('sto.q_disable')}: ${m.target}`, iconName: 'x', fixed: { mountpoint: m.target } }) }, t('sto.q_disable'))] }); };
    return h('div.stack', { style: { gap: '14px' } }, h('p.small.muted', t('sto.q_desc')),
      !q.installed ? h('div.row', { style: { gap: '8px' } }, h('span.badge.warn', t('sto.q_missing')),
        h('button.btn.sm', { onclick: () => runAction({ action: 'package.install', title: t('sto.install', { p: 'quota' }), iconName: 'package', fixed: { packages: ['quota'] } }) }, icon('package', 'sm'), t('sto.install', { p: 'quota' }))) : null,
      q.error ? h('div.guard.deny', icon('alert'), h('div', `${q.error.status}: ${q.error.message || ''}`)) : null,
      on.length ? on.map(mountCard) : h('div.card', h('div.card-body.muted.small', t('sto.q_none'))),
      card(t('sto.q_fs'), off.length ? h('div.stack', off.map(m => h('div.vol-lv', h('b.mono', m.target), h('span.small.muted', `${m.source} · ${m.fstype}`), m.system ? h('span.badge', t('sto.q_system')) : null,
        h('div', { style: { flex: 1 } }), h('button.btn.sm', { disabled: !q.installed || m.system || m.fstype === 'xfs', title: m.system ? t('sto.q_system') : '',
          onclick: () => runAction({ action: 'quota.enable', title: `${t('sto.q_enable')}: ${m.target}`, iconName: 'user', fixed: { mountpoint: m.target } }) }, t('sto.q_enable'))))) : h('span.muted.small', '—'), { iconName: 'disk' }),
      sourceLine(q._source));
  }
  function volumes(v) {
    const flat = []; const walk = (a, parent) => a.forEach(x => { flat.push({ ...x, parent }); walk(x.children || [], x.path); }); walk(v.devices, null);
    const byPath = Object.fromEntries(flat.map(x => [x.path, x]));
    const lvm = v.lvm || {}, pvs = lvm.pvs || [], vgs = lvm.vgs || [], lvs = lvm.lvs || [];
    const pvSet = new Set(pvs.map(p => p.pv_name)), mdMembers = new Set(v.raid.flatMap(a => a.members.map(m => m.dev)));
    // candidates come from the server: same rules as the actions' validators (never the OS disk, nothing mounted/in use)
    const free = (v.candidates || []).map(p => byPath[p]).filter(Boolean);
    const opts = list => list.map(x => ({ value: x.path, label: `${x.path}  (${fmt.bytes(x.size)})` }));
    const mountOf = path => { const x = byPath[path]; if (!x) return null; const sub = [x, ...(x.children || [])].find(y => y.mountpoint); return sub ? sub.mountpoint : null; };
    const fsOf = path => (byPath[path] || {}).fstype;
    const installBtn = pkg => h('button.btn.sm', { onclick: () => runAction({ action: 'package.install', title: t('sto.install', { p: pkg }), iconName: 'package', fixed: { packages: [pkg] } }) }, icon('package', 'sm'), t('sto.install', { p: pkg }));

    const raidCard = a => {
      const n = (a.status.match(/\[(\d+)\/(\d+)\]/) || []).slice(1).map(Number);
      const pct = (a.progress.match(/=\s*([\d.]+)%/) || [])[1];
      const state = a.progress ? ['warn', 'sto.rebuild'] : a.degraded ? ['err', 'sto.degraded'] : ['ok', 'sto.healthy'];
      return h('div.vol-raid', h('div.row', { style: { gap: '8px', alignItems: 'center', flexWrap: 'wrap' } },
          icon('layers'), h('b.mono', a.path), h('span.badge', a.level), h('span.badge', { class: state[0] }, t(state[1])), h('span.mono.small', a.status),
          h('span.muted.small', a.state + (a.ro ? ` (${a.ro})` : '')),
          a.uuid ? h('span.badge', { class: a.in_conf ? 'ok' : 'warn', title: `UUID=${a.uuid}` }, t(a.in_conf ? 'sto.in_conf' : 'sto.not_in_conf')) : null,
          h('div', { style: { flex: 1 } }),
          a.uuid ? h('button.btn.sm', { onclick: () => runAction({ action: a.in_conf ? 'raid.unpersist' : 'raid.persist', title: `${t(a.in_conf ? 'sto.unpersist' : 'sto.persist')}: ${a.path}`,
            iconName: 'save', fixed: { array: a.path } }) }, t(a.in_conf ? 'sto.unpersist' : 'sto.persist')) : null,
          h('button.btn.sm', { onclick: () => runAction({ action: 'raid.detail', title: `mdadm --detail ${a.path}`, iconName: 'info', fixed: { array: a.path }, submitLabel: t('sto.detail') }) }, t('sto.detail')),
          h('button.btn.sm', { disabled: !free.length, onclick: () => runAction({ action: 'raid.add', title: `${t('sto.add_dev')}: ${a.path}`, iconName: 'plus', fixed: { array: a.path },
            fields: [{ name: 'device', label: t('device'), type: 'select', options: opts(free) }], values: { device: free[0] && free[0].path } }) }, icon('plus', 'sm'), t('sto.add_dev')),
          a.level === 'raid1' && a.members.some(m => m.spare) ? h('button.btn.sm', { onclick: () => runAction({ action: 'raid.grow', title: `${t('sto.grow')}: ${a.path}`, iconName: 'plus',
            fixed: { array: a.path }, fields: [{ name: 'devices', label: '--raid-devices', type: 'number' }], values: { devices: a.members.filter(m => !m.faulty).length } }) }, t('sto.grow')) : null,
          h('button.btn.sm.danger', { onclick: () => runAction({ action: 'raid.stop', title: `${t('sto.stop')}: ${a.path}`, iconName: 'alert', fixed: { array: a.path } }) }, t('sto.stop'))),
        pct ? h('div', { style: { margin: '8px 0' } }, bar(Number(pct)), h('div.small.muted.mono', a.progress)) : null,
        h('div.vol-members', a.members.sort((x, y) => x.role - y.role).map(m => h('div.vol-member', { class: m.faulty ? 'err' : m.spare ? 'spare' : 'ok' },
          icon(m.faulty ? 'x' : 'disk', 'sm'), h('b.mono', m.dev), h('span.small.muted', `[${m.role}]`), m.faulty ? h('span.badge.err', t('sto.faulty')) : m.spare ? h('span.badge.info', t('sto.spare')) : null,
          h('div', { style: { flex: 1 } }),
          !m.faulty && !m.spare && free.length ? h('button.btn.sm', { onclick: () => runAction({ action: 'raid.replace', title: `${t('sto.replace')}: ${m.dev}`, iconName: 'refresh',
            fixed: { array: a.path, device: m.dev }, fields: [{ name: 'with', label: t('sto.replace_with'), type: 'select', options: opts(free) }], values: { with: free[0].path } }) }, t('sto.replace')) : null,
          !m.faulty ? h('button.btn.sm', { onclick: () => runAction({ action: 'raid.fail', title: `${t('sto.fail')}: ${m.dev}`, iconName: 'alert', fixed: { array: a.path, device: m.dev } }) }, t('sto.fail'))
            : h('button.btn.sm', { onclick: () => runAction({ action: 'raid.remove', title: `${t('sto.remove')}: ${m.dev}`, iconName: 'x', fixed: { array: a.path, device: m.dev } }) }, t('sto.remove'))))),
        h('div.small.muted', { style: { marginTop: '6px' } }, '→ ', pvSet.has(a.path) ? `PV of VG ${(pvs.find(p => p.pv_name === a.path) || {}).vg_name || '—'}` : fsOf(a.path) ? `${fsOf(a.path)} ${mountOf(a.path) || ''}` : '—'));
    };
    const raidSection = card(t('sto.raid'), h('div.stack', { style: { gap: '10px' } },
      !v.mdadm ? h('div.row', { style: { gap: '8px' } }, h('span.badge.warn', t('sto.mdadm_missing')), installBtn('mdadm')) : null,
      v.raid.length ? v.raid.map(raidCard) : h('div.muted.small', t('sto.no_raid')),
      v.mdadm && free.length < 2 ? h('div.why', icon('info', 'sm'), t('sto.why_raid', { n: free.length })) : null),
      { iconName: 'layers', actions: [h('button.btn.sm.primary', { disabled: !v.mdadm || free.length < 2, onclick: () => runAction({ action: 'raid.create', title: t('sto.raid_create'), iconName: 'layers',
        values: { array: `/dev/md${[...Array(128).keys()].find(i => !v.raid.some(a => a.name === 'md' + i))}`, level: '1', devices: [] },
        fields: [{ name: 'array', label: t('sto.array'), required: true }, { name: 'level', label: t('sto.level'), type: 'select', options: ['0', '1', '5', '6', '10'].map(x => ({ value: x, label: `RAID ${x}` })) },
          { name: 'devices', label: t('sto.devices'), type: 'multi', options: opts(free) }] }) }, icon('plus', 'sm'), t('sto.raid_create'))] });

    // lsblk names LVs only by their device-mapper path (VG-LV with '-' doubled), never /dev/VG/LV
    const dm = lv => `/dev/mapper/${lv.vg_name.replace(/-/g, '--')}-${lv.lv_name.replace(/-/g, '--')}`;
    const isSnap = lv => String(lv.lv_attr || '').startsWith('s');
    const lvRow = lv => h('div.vol-lv', { style: isSnap(lv) ? { marginLeft: '22px' } : null }, isSnap(lv) ? h('span.muted', '↳') : null, h('b.mono', lv.lv_name), h('span.mono.small', fmt.bytes(lv.lv_size)), h('span.mono.small.muted', lv.lv_path),
      isSnap(lv) ? h('span.badge', { class: Number(lv.data_percent) >= 80 ? 'warn' : 'info' }, `${t('sto.snap_of')} ${lv.origin} · Data ${Number(lv.data_percent || 0).toFixed(1)}%`) : null,
      fsOf(dm(lv)) ? h('span.badge.info', fsOf(dm(lv))) : null, mountOf(dm(lv)) ? h('span.mono.small', '→ ' + mountOf(dm(lv))) : null, h('div', { style: { flex: 1 } }),
      h('button.btn.sm', { onclick: () => runAction({ action: 'lvm.lv_extend', title: `${t('sto.extend')}: ${lv.vg_name}/${lv.lv_name}`, iconName: 'plus', fixed: { lv: `${lv.vg_name}/${lv.lv_name}` }, values: { size: '+50M', resizefs: true },
        fields: [{ name: 'size', label: t('sto.add_size'), required: true }, { name: 'resizefs', label: t('sto.resizefs'), type: 'checkbox' }] }) }, t('sto.extend')),
      isSnap(lv) ? h('button.btn.sm', { onclick: () => runAction({ action: 'lvm.snapshot_merge', title: `lvconvert --merge ${lv.vg_name}/${lv.lv_name}`, iconName: 'history', fixed: { lv: `${lv.vg_name}/${lv.lv_name}` } }) }, t('sto.snap_merge'))
        : h('button.btn.sm', { onclick: () => runAction({ action: 'lvm.snapshot', title: `${t('sto.snapshot')}: ${lv.vg_name}/${lv.lv_name}`, iconName: 'copy', fixed: { lv: `${lv.vg_name}/${lv.lv_name}` }, values: { name: `${lv.lv_name}-snap`, size: '20M' },
          fields: [{ name: 'name', label: t('name'), required: true }, { name: 'size', label: t('sto.snap_size'), required: true, help: t('sto.snap_help') }] }) }, t('sto.snapshot')),
      h('button.btn.sm.danger', { onclick: () => runAction({ action: 'lvm.lv_remove', title: `${t('sto.remove')}: ${lv.vg_name}/${lv.lv_name}`, iconName: 'alert', fixed: { lv: `${lv.vg_name}/${lv.lv_name}` } }) }, t('sto.remove')));
    const vgBlock = g => {
      const used = Number(g.vg_size) - Number(g.vg_free), pct = g.vg_size > 0 ? 100 * used / g.vg_size : 0;
      return h('div.vol-chain',
        h('div.vol-col', h('div.vol-h', 'PV'), pvs.filter(p => p.vg_name === g.vg_name).map(p => h('div.vol-box', h('b.mono', p.pv_name), h('div.small.muted', fmt.bytes(p.pv_size)),
          mdMembers.size && v.raid.some(a => a.path === p.pv_name) ? h('div.small', 'RAID: ', v.raid.find(a => a.path === p.pv_name).members.map(m => m.dev.replace('/dev/', '')).join(' + ')) : null))),
        h('div.vol-arrow', '→'),
        h('div.vol-col', h('div.vol-h', 'VG'), h('div.vol-box.vg', h('b.mono', g.vg_name), h('div.small', `${fmt.bytes(used)} / ${fmt.bytes(g.vg_size)}`), bar(pct),
          h('div.row', { style: { gap: '4px', marginTop: '6px' } },
            h('button.btn.sm', { disabled: Number(g.vg_free) <= 0, onclick: () => runAction({ action: 'lvm.lv_create', title: `${t('sto.lv_create')}: ${g.vg_name}`, iconName: 'plus', fixed: { vg: g.vg_name }, values: { name: 'lac-test-lv', size: '100M' },
              fields: [{ name: 'name', label: t('sto.lv_name'), required: true }, { name: 'size', label: t('sto.size'), required: true }] }) }, icon('plus', 'sm'), 'LV'),
            h('button.btn.sm.danger', { onclick: () => runAction({ action: 'lvm.vg_remove', title: `${t('sto.remove')}: ${g.vg_name}`, iconName: 'alert', fixed: { vg: g.vg_name } }) }, t('sto.remove'))))),
        h('div.vol-arrow', '→'),
        h('div.vol-col.wide', h('div.vol-h', 'LV → ' + t('sto.fstype') + ' / ' + t('sto.mountpoint')), lvs.filter(l => l.vg_name === g.vg_name).map(lvRow)));
    };
    const freePvs = pvs.filter(p => !p.vg_name);
    const lvmSection = card(t('sto.lvm'), h('div.stack', { style: { gap: '12px' } },
      !lvm.installed ? h('div.row', { style: { gap: '8px' } }, h('span.badge.warn', t('sto.lvm_missing')), installBtn('lvm2')) : null,
      lvm.error ? h('div.guard.deny', icon('alert'), h('div', t('sto.lvm_err', { m: lvm.message || lvm.error }))) : null,
      vgs.length ? vgs.map(vgBlock) : lvm.installed && !lvm.error ? h('div.muted.small', t('sto.no_vg')) : null,
      lvm.installed && !freePvs.length && !vgs.length ? h('div.why', icon('info', 'sm'), (free.length || v.raid.length) ? t('sto.why_vg') : t('sto.why_pv')) : null,
      freePvs.length ? h('div', h('div.vol-h', t('sto.free_pvs')), freePvs.map(p => h('div.vol-lv', h('b.mono', p.pv_name), h('span.small', fmt.bytes(p.pv_size)), h('div', { style: { flex: 1 } }),
        h('button.btn.sm', { onclick: () => runAction({ action: 'lvm.pv_remove', title: `${t('sto.pv_remove')}: ${p.pv_name}`, iconName: 'x', fixed: { device: p.pv_name } }) }, t('sto.pv_remove'))))) : null),
      { iconName: 'database', actions: [
        h('button.btn.sm', { disabled: !lvm.installed || !(free.length || v.raid.length), onclick: () => runAction({ action: 'lvm.pv_create', title: t('sto.pv_create'), iconName: 'plus',
          fields: [{ name: 'device', label: t('device'), type: 'select', options: opts([...free, ...flat.filter(x => /^raid/.test(x.type) && !pvSet.has(x.path) && !x.fstype)]) }],
          values: { device: (free[0] || {}).path } }) }, icon('plus', 'sm'), t('sto.pv_create')),
        h('button.btn.sm.primary', { disabled: !freePvs.length, onclick: () => runAction({ action: 'lvm.vg_create', title: t('sto.vg_create'), iconName: 'plus', values: { vg: 'lac-test-vg', devices: [] },
          fields: [{ name: 'vg', label: t('sto.vg_name'), required: true }, { name: 'devices', label: 'PV', type: 'multi', options: freePvs.map(p => ({ value: p.pv_name, label: `${p.pv_name} (${fmt.bytes(p.pv_size)})` })) }] }) }, icon('plus', 'sm'), t('sto.vg_create'))] });

    const stale = flat.filter(x => x.fstype === 'linux_raid_member' && !mdMembers.has(x.path) && !x.mountpoint);
    return h('div.stack', { style: { gap: '14px' } }, h('p.small.muted', t('sto.vol_desc'), ' ', h('b', t('sto.chain'))), raidSection, lvmSection,
      card(t('sto.free_devs'), h('div.stack', free.length ? free.map(x => h('div.vol-lv', h('b.mono', x.path), h('span.badge', x.type), h('span.small', fmt.bytes(x.size)))) : h('span.muted.small', t('sto.no_free')),
        stale.map(x => h('div.vol-lv', h('b.mono', x.path), h('span.badge.warn', 'linux_raid_member'), h('div', { style: { flex: 1 } }),
          h('button.btn.sm.danger', { onclick: () => runAction({ action: 'raid.zero_superblock', title: `${t('sto.zero')}: ${x.path}`, iconName: 'alert', fixed: { device: x.path } }) }, t('sto.zero'))))), { iconName: 'disk' }),
      sourceLine(v._source));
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
