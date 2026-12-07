// i18n: every UI string is a key. scripts/check_i18n.py verifies both languages cover all keys.
const D = { en: {}, ko: {} };
const add = (obj) => { for (const [k, [en, ko]] of Object.entries(obj)) { D.en[k] = en; D.ko[k] = ko; } };

add({
  // ---- common
  ok: ['OK', '확인'], toggle_nav: ['Toggle navigation', '메뉴 펼치기/접기'], server_unreachable: ['Server unreachable', '서버에 연결할 수 없습니다'], cancel: ['Cancel', '취소'], close: ['Close', '닫기'], save: ['Save', '저장'], apply: ['Apply', '적용'], create: ['Create', '생성'],
  edit: ['Edit', '편집'], delete: ['Delete', '삭제'], remove: ['Remove', '제거'], add: ['Add', '추가'], refresh: ['Refresh', '새로고침'], run: ['Run', '실행'],
  running: ['Running…', '실행 중…'], search: ['Search', '검색'], filter: ['Filter', '필터'], all: ['All', '전체'], none: ['None', '없음'], details: ['Details', '상세'],
  loading: ['Loading…', '불러오는 중…'], copy: ['Copy', '복사'], copied: ['Copied', '복사됨'], browse: ['Browse', '찾아보기'], select: ['Select', '선택'],
  name: ['Name', '이름'], size: ['Size', '크기'], type: ['Type', '유형'], status: ['Status', '상태'], owner: ['Owner', '소유자'], group: ['Group', '그룹'],
  modified: ['Modified', '수정 시각'], permissions: ['Permissions', '권한'], yes: ['Yes', '예'], no: ['No', '아니오'], auto: ['auto', '자동'],
  no_items: ['No items', '항목이 없습니다'], showing_n: ['{n} of {total}', '{total}개 중 {n}개 표시'], show_more: ['Show more', '더 보기'],
  n_selected: ['{n} selected', '{n}개 선택됨'], n_items: ['{n} items', '{n}개 항목'], clear_selection: ['Clear selection', '선택 해제'],
  target: ['Target', '대상'], page_error: ['This page failed to load.', '페이지를 불러오지 못했습니다.'], session_expired: ['Session expired — please sign in again', '세션이 만료되었습니다. 다시 로그인하세요'],
  data_source: ['Data source', '데이터 출처'], encrypted: ['encrypted', '암호화됨'], method: ['Method', '방식'], format: ['Format', '형식'],
  file_name: ['File name', '파일 이름'], save_to: ['Save to', '저장 위치'], password: ['Password', '비밀번호'], password_repeat: ['Repeat password', '비밀번호 확인'],
  username: ['Username', '사용자 이름'], pw_mismatch: ['Passwords do not match', '비밀번호가 일치하지 않습니다'], privileged: ['privileged', '특권'],
  'u.d': ['d', '일'], 'u.h': ['h', '시간'], 'u.m': ['m', '분'], 'u.s': ['s', '초'], theme: ['Theme', '테마'], logout: ['Sign out', '로그아웃'],
  enabled: ['Enabled', '사용'], disabled: ['Disabled', '사용 안 함'], active: ['Active', '활성'], inactive: ['Inactive', '비활성'], description: ['Description', '설명'],
  user: ['User', '사용자'], command: ['Command', '명령'], time: ['Time', '시간'], result: ['Result', '결과'], open: ['Open', '열기'], view: ['View', '보기'],
  device: ['Device', '장치'], path: ['Path', '경로'], label: ['Label', '레이블'], options: ['Options', '옵션'], unknown: ['unknown', '알 수 없음'],
  // ---- status
  'status.success': ['Success', '성공'], 'status.failed': ['Failed', '실패'], 'status.no_change': ['No change', '변경 없음'],
  'status.permission_required': ['Permission required', '권한 필요'], 'status.unsupported': ['Unsupported', '지원 안 됨'],
  'status.confirmation_required': ['Confirmation required', '확인 필요'], 'status.invalid': ['Invalid input', '입력 오류'],
  passed: ['passed', '통과'], failed: ['failed', '실패'],
  // ---- auth
  login: ['Sign in', '로그인'], sign_in: ['Sign in to manage this server', '서버 관리를 위해 로그인하세요'], first_setup: ['First-time setup', '최초 설정'],
  create_admin: ['Create admin account', '관리자 계정 만들기'], login_failed: ['Wrong username or password', '사용자 이름 또는 비밀번호가 틀렸습니다'],
  login_locked: ['Too many attempts. Try again in {s} s.', '시도가 너무 많습니다. {s}초 후 다시 시도하세요.'],
  setup_user_hint: ['Use 3–32 letters, digits, periods, underscores or hyphens.', '아이디는 영문·숫자·점·밑줄·하이픈으로 3~32자를 입력하세요.'],
  setup_pw_hint: ['Use a password of 8–256 characters.', '비밀번호는 8~256자로 입력하세요.'],
  setup_hint: ['This is the LAC administrator (stored as a scrypt hash in the LAC data directory), separate from Linux accounts. Minimum 8 characters.',
    'LAC 전용 관리자 계정입니다 (LAC 데이터 폴더에 scrypt 해시로 저장, Linux 계정과 별개). 8자 이상.'],
  // ---- nav
  'nav.s.overview': ['Overview', '개요'], 'nav.s.identity': ['Identity & Access', '계정과 권한'], 'nav.s.network': ['Network', '네트워크'],
  'nav.s.system': ['System', '시스템'], 'nav.s.data': ['Storage & Data', '저장소와 데이터'], 'nav.s.learn': ['Learn & Audit', '학습과 감사'], 'nav.s.tools': ['Tools', '도구'],
  'nav.dashboard': ['Dashboard', '대시보드'], 'nav.users': ['Users', '사용자'], 'nav.groups': ['Groups', '그룹'], 'nav.permissions': ['Files & Permissions', '파일과 권한'],
  'nav.network': ['Network', '네트워크'], 'nav.firewall': ['Firewall', '방화벽'], 'nav.processes': ['Processes & Ports', '프로세스와 포트'], 'nav.services': ['Services', '서비스'],
  'nav.logs': ['Logs', '로그'], 'nav.packages': ['Packages', '패키지'], 'nav.scheduler': ['Scheduler', '작업 스케줄러'], 'nav.storage': ['Storage', '스토리지'],
  'nav.encryption': ['Encryption', '암호화'], 'nav.compression': ['Compression', '압축'], 'nav.backup': ['Backup', '백업'], 'nav.integrity': ['Integrity', '무결성'],
  'nav.guide': ['Command Guide', '명령어 가이드'], 'nav.audit': ['Audit & History', '감사 이력'], 'nav.terminal': ['Web Terminal', '웹 터미널'], 'nav.settings': ['Settings', '설정'],
  // ---- helper
  helper_ok: ['Privileged helper ready', '권한 헬퍼 준비됨'], helper_ok_tip: ['Root-owned LAC helper is installed and matches this version.', 'root 소유 LAC 헬퍼가 설치되어 있고 현재 버전과 일치합니다.'],
  helper_missing: ['Helper not installed', '헬퍼 미설치'], helper_missing_tip: ['Administrative actions (users, services, firewall…) need the root-owned LAC helper. Run once:', '관리 작업(사용자, 서비스, 방화벽 등)에는 root 소유 LAC 헬퍼가 필요합니다. 한 번 실행하세요:'],
  helper_outdated: ['Helper outdated', '헬퍼 갱신 필요'], helper_outdated_tip: ['The installed helper is from an older LAC version. Reinstall it:', '설치된 헬퍼가 이전 버전입니다. 다시 설치하세요:'],
  helper_explain: ['Runs as root through /usr/local/libexec/lac/lac-helper (sudo rule for this helper only). The helper re-validates the action.', '/usr/local/libexec/lac/lac-helper 를 통해 root 로 실행됩니다 (이 헬퍼 전용 sudo 규칙). 헬퍼가 다시 검증합니다.'],
  // ---- action dialog
  will_run: ['Will run', '실행 예정'], as_root_helper: ['root via LAC helper', 'LAC 헬퍼로 root 실행'], as_user: ['as LAC user', 'LAC 계정 권한'],
  nothing_to_run: ['Nothing to run.', '실행할 명령이 없습니다.'], preview_loading: ['Building command preview…', '명령어 미리보기 생성 중…'],
  cli_equiv_title: ['Educational CLI equivalent (not executed)', '교육용 CLI 대응 예시 (실행되지 않음)'],
  cli_equiv_note: ['LAC performed this step with an internal API. These commands show how you would do it by hand.', 'LAC 는 이 단계를 내부 API 로 수행했습니다. 아래는 직접 할 때의 명령입니다.'],
  will_verify: ['Will verify with', '검증 명령'], executed: ['Actually executed', '실제 실행됨'], not_executed: ['Not executed', '실행되지 않음'],
  verification: ['Verification', '검증 결과'], output: ['Output', '출력'], internal_api: ['internal API', '내부 API'], via_helper: ['via helper (root)', '헬퍼(root) 경유'],
  i_understand: ['I understand the impact', '영향을 이해했습니다'], retype_to_confirm: ['Type "{name}" to confirm', '확인하려면 "{name}" 을(를) 입력하세요'],
  result_file: ['Result file', '결과 파일'], audit: ['Audit', '감사'],
  auto_rollback_in: ['Auto rollback in', '자동 롤백까지'], keep_changes: ['Keep changes', '변경 유지'], revert_now: ['Revert now', '지금 되돌리기'],
  change_kept: ['Change kept', '변경을 유지합니다'], rolled_back: ['Rolled back', '되돌렸습니다'], rollback_pending: ['Change pending confirmation', '확인 대기 중인 변경'],
  cli_history: ['CLI History', 'CLI 기록'], cli_history_desc: ['Commands LAC really executed (newest first). API steps are shown separately from shell commands.', 'LAC 가 실제로 실행한 명령 (최신순). API 단계는 셸 명령과 구분해 표시합니다.'],
  no_history: ['No actions yet', '아직 작업이 없습니다'],
  // ---- files
  up: ['Up', '상위 폴더'], home: ['Home', '홈'], show_hidden: ['Hidden', '숨김 파일'], edit_path: ['Type a path', '경로 입력'], cannot_open: ['Cannot open', '열 수 없음'],
  empty_folder: ['This folder is empty', '빈 폴더입니다'], dir_no_permission: ['You have no permission to list this folder', '이 폴더를 볼 권한이 없습니다'],
  dir_no_permission_hint: ['Directory listing needs r and x on the folder for the LAC account.', '폴더 목록에는 LAC 계정의 r, x 권한이 필요합니다.'],
  not_readable: ['Not readable by the LAC account', 'LAC 계정이 읽을 수 없음'], this_folder: ['This folder', '현재 폴더'], writable: ['writable', '쓰기 가능'], read_only: ['read-only', '읽기 전용'],
  choose_folder: ['Choose folder', '폴더 선택'], choose_files: ['Choose files', '파일 선택'], use_this_folder: ['Use current folder', '현재 폴더 사용'],
  'err.not_found': ['not found', '찾을 수 없음'], 'err.permission_denied': ['permission denied', '권한 없음'], 'err.not_a_directory': ['not a directory', '폴더가 아님'],
  // ---- users / groups
  'users.desc': ['Local accounts from the passwd database (getent passwd). Create, edit, lock and manage group membership.', 'passwd 데이터베이스(getent passwd)의 로컬 계정입니다. 생성·수정·잠금과 그룹 소속을 관리합니다.'],
  create_user: ['Create user', '사용자 생성'], edit_user: ['Edit user', '사용자 수정'], delete_user: ['Delete user', '사용자 삭제'],
  primary_group: ['Primary group', '기본 그룹'], supp_groups: ['Supplementary groups', '보조 그룹'], home_dir: ['Home', '홈 디렉터리'], shell: ['Shell', '셸'],
  full_name: ['Full name / comment', '이름 / 설명'], create_home: ['Create home directory', '홈 디렉터리 생성'], system_account: ['System account (UID < 1000)', '시스템 계정 (UID < 1000)'],
  same_name_group: ['(new group with the same name)', '(같은 이름의 새 그룹)'], move_home: ['Move home contents when changing home', '홈 변경 시 내용 이동'],
  supp_groups_help: ['This list replaces the current supplementary groups (usermod -G).', '이 목록이 현재 보조 그룹을 대체합니다 (usermod -G).'],
  set_password: ['Set password', '비밀번호 설정'], new_password: ['New password', '새 비밀번호'],
  pw_stdin_help: ['The password is sent to chpasswd on stdin — it never appears on a command line or in the audit log.', '비밀번호는 chpasswd 의 stdin 으로 전달되어 명령줄이나 감사 기록에 남지 않습니다.'],
  lock: ['Lock', '잠금'], unlock: ['Unlock', '잠금 해제'], lock_intro: ['Prefixes the password hash with "!" so password logins fail (SSH keys may still work).', '비밀번호 해시 앞에 "!" 를 붙여 비밀번호 로그인을 막습니다 (SSH 키 로그인은 가능할 수 있음).'],
  unlock_intro: ['Removes the "!" prefix from the password hash.', '비밀번호 해시 앞의 "!" 를 제거합니다.'], remove_home: ['Also delete the home directory and mail spool (userdel -r)', '홈 디렉터리와 메일 스풀도 삭제 (userdel -r)'],
  'u.locked': ['locked', '잠김'], 'u.active': ['active', '활성'], 'u.no_password': ['no password', '비밀번호 없음'], 'u.status_unknown_tip': ['Reading the status needs the privileged helper (passwd -S reads /etc/shadow).', '상태 조회에는 권한 헬퍼가 필요합니다 (passwd -S 는 /etc/shadow 를 읽음).'],
  'u.regular': ['Regular', '일반'], 'u.system': ['System', '시스템'], add_to_group: ['Add to group', '그룹에 추가'], remove_from_group: ['Remove from group', '그룹에서 제거'],
  bulk_group_intro: ['{n} users selected. The first runs here; the others follow in a batch with the same group.', '{n}명 선택됨. 첫 번째를 여기서 실행하고 나머지는 같은 그룹으로 일괄 실행합니다.'],
  group_membership: ['Group membership', '그룹 소속'], primary: ['primary', '기본'], primary_tip: ['Primary group = GID field in /etc/passwd', '기본 그룹 = /etc/passwd 의 GID 필드'],
  choose_group: ['Choose a group…', '그룹 선택…'], check_with_cli: ['Check it yourself', '직접 확인하는 명령'],
  'groups.desc': ['Groups from getent group, plus primary members derived from each user\'s passwd GID.', 'getent group 의 그룹과, 사용자 passwd GID 에서 계산한 기본 그룹 멤버를 함께 보여줍니다.'],
  create_group: ['Create group', '그룹 생성'], edit_group: ['Edit group', '그룹 수정'], delete_group: ['Delete group', '그룹 삭제'], group_name: ['Group name', '그룹 이름'],
  system_group: ['System group', '시스템 그룹'], initial_members: ['Initial members', '초기 멤버'], new_name: ['New name', '새 이름'], members: ['Members', '멤버'],
  no_members: ['no members', '멤버 없음'], primary_member_tip: ['Primary member: this group is the user\'s primary group (passwd GID). It does NOT appear in /etc/group.', '기본 멤버: 이 그룹이 사용자의 기본 그룹입니다 (passwd GID). /etc/group 에는 나타나지 않습니다.'],
  primary_members: ['Primary members (from /etc/passwd)', '기본 멤버 (/etc/passwd 기준)'], supp_members: ['Supplementary members (from /etc/group)', '보조 멤버 (/etc/group 기준)'],
  add_member: ['Add member', '멤버 추가'], choose_user: ['Choose a user…', '사용자 선택…'], change_primary_group: ['Change primary group', '기본 그룹 변경'],
  change_primary_help: ['Makes this group the primary group of a user (usermod -g).', '이 그룹을 사용자의 기본 그룹으로 지정합니다 (usermod -g).'], make_primary_for: ['Make primary group for a user…', '사용자의 기본 그룹으로 지정…'],
  add_user_to_selected: ['Add a user to selected groups', '선택한 그룹에 사용자 추가'], bulk_user_intro: ['{n} groups selected. The first runs here; the rest follow as a batch.', '{n}개 그룹 선택됨. 첫 번째를 여기서 실행하고 나머지는 일괄 실행합니다.'],
  primary_group_explain: ['Why two kinds of members? /etc/group lists only supplementary members. A user whose primary group (GID in /etc/passwd) is this group is also a member — LAC shows both (blue = primary).',
    '멤버가 두 종류인 이유: /etc/group 에는 보조 멤버만 나옵니다. /etc/passwd 의 GID 가 이 그룹인 사용자(기본 그룹)도 멤버이므로 LAC 는 둘 다 표시합니다 (파란색 = 기본).'],
  // ---- permissions
  'perm.desc': ['Real file explorer. Select a file to view and change mode, owner and group. Items owned by other accounts are changed through the privileged helper.', '실제 파일 탐색기입니다. 파일을 선택해 권한, 소유자, 그룹을 보고 바꿉니다. 다른 계정 소유 항목은 권한 헬퍼로 변경합니다.'],
  new_folder: ['New folder', '새 폴더'], new_file: ['New file', '새 파일'], rename: ['Rename', '이름 변경'], can_read: ['LAC account can read', 'LAC 계정 읽기 가능'],
  can_write: ['LAC account can write', 'LAC 계정 쓰기 가능'], can_create_here: ['Can create files here', '여기에 파일 생성 가능'], recursive: ['Recursive (-R)', '하위 포함 (-R)'],
  'perm.howto': ['Permission basics', '권한 기초'], 'perm.howto_text': ['Select a file or folder on the left. Each of owner, group and others has read, write and execute bits.', '왼쪽에서 파일이나 폴더를 선택하세요. 소유자·그룹·기타 각각에 읽기·쓰기·실행 비트가 있습니다.'],
  'perm.file': ['File', '파일'], 'perm.dir': ['Folder', '폴더'], 'perm.read_file': ['read content', '내용 읽기'], 'perm.write_file': ['modify content', '내용 수정'], 'perm.exec_file': ['run as program', '프로그램 실행'],
  'perm.read_dir': ['list names', '이름 목록'], 'perm.write_dir': ['create/delete entries', '항목 생성/삭제'], 'perm.exec_dir': ['enter / access', '진입 / 접근'],
  'perm.special_text': ['Special bits: SetUID (4) runs a program as its owner, SetGID (2) as its group (on folders: new files inherit the group), Sticky (1) on folders lets only owners delete their files (/tmp).',
    '특수 비트: SetUID(4)는 소유자 권한으로, SetGID(2)는 그룹 권한으로 실행합니다 (폴더에서는 새 파일이 그룹을 상속). Sticky(1)는 폴더에서 소유자만 자기 파일을 삭제하게 합니다 (/tmp).'],
  'perm.mode': ['Mode (chmod)', '권한 (chmod)'], 'perm.read': ['Read', '읽기'], 'perm.write': ['Write', '쓰기'], 'perm.exec': ['Execute', '실행'],
  'perm.owner': ['Owner (u)', '소유자 (u)'], 'perm.group': ['Group (g)', '그룹 (g)'], 'perm.others': ['Others (o)', '기타 (o)'], 'perm.special': ['Special', '특수'],
  'perm.manual_tip': ['Or type a mode: octal 0750 or symbolic u+x,g-w', '또는 직접 입력: 8진수 0750 또는 문자 u+x,g-w'],
  'perm.ownership': ['Ownership (chown / chgrp)', '소유권 (chown / chgrp)'], 'perm.owner_help': ['Changing the owner needs root; changing only the group uses chgrp.', '소유자 변경은 root 가 필요합니다. 그룹만 바꾸면 chgrp 를 사용합니다.'],
  'perm.change_how': ['Change method', '변경 방식'], 'perm.direct': ['directly (you own it)', '직접 (소유자)'], 'perm.via_helper': ['via privileged helper', '권한 헬퍼 경유'], 'perm.protected': ['protected by LAC', 'LAC 보호 경로'],
  bulk_note: ['Each item runs as its own action with its own verification.', '각 항목이 개별 작업으로 실행되고 각각 검증됩니다.'],
  // ---- compression
  'comp.desc': ['Select files and folders, then compress — or select an archive to view and extract it. Encrypted ZIP is real AES-256.', '파일과 폴더를 선택해 압축하거나, 압축 파일을 선택해 내용을 보고 해제합니다. 암호화 ZIP 은 실제 AES-256 입니다.'],
  'comp.add_to_archive': ['Add to archive', '압축하기'], 'comp.select_hint': ['Select one or more items in the explorer (Ctrl/Shift for multiple).', '탐색기에서 항목을 선택하세요 (Ctrl/Shift 로 여러 개).'],
  'comp.level': ['Compression level', '압축 수준'], 'comp.fast': ['fast', '빠름'], 'comp.small': ['small', '작게'], 'comp.output': ['Output', '결과 파일'],
  'comp.create': ['Create archive', '압축 파일 만들기'], compress: ['Compress', '압축'], extract: ['Extract', '압축 해제'], extract_to: ['Extract to', '해제 위치'],
  'comp.contents': ['Contents', '내용'], 'comp.encrypted_headers': ['File names are encrypted (7z header encryption). Enter the password to extract.', '파일 이름까지 암호화되어 있습니다 (7z 헤더 암호화). 비밀번호를 입력해 해제하세요.'],
  'comp.aes_note': ['WinZip AES-256 via pyzipper (zip -e would only give weak ZipCrypto). Verified after creation.', 'pyzipper 로 WinZip AES-256 생성 (zip -e 는 약한 ZipCrypto). 생성 후 검증합니다.'],
  'comp.7z_note': ['AES-256 with encrypted file names via py7zr — the password never appears in the process list.', 'py7zr 로 AES-256 + 파일 이름 암호화 — 비밀번호가 프로세스 목록에 노출되지 않습니다.'],
});

let lang = localStorage.getItem('lac.lang') || ((navigator.language || 'en').startsWith('ko') ? 'ko' : 'en');
export const getLang = () => lang;
export const setLang = l => { lang = l; localStorage.setItem('lac.lang', l); };
export function t(key, params) {
  let s = (D[lang] && D[lang][key]) ?? D.en[key] ?? key;
  if (params) for (const [k, v] of Object.entries(params)) s = s.replaceAll(`{${k}}`, v);
  return s;
}
export { add as addStrings };
