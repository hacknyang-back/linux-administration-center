// Infrastructure services: per service the real chain package → systemd unit → processes → listening ports, read on the
// selected server. A port is green only when a process of that unit owns the socket (ss -p as root); a port held by
// another program is shown with that program's name. The config check runs the program's own checker (sshd -t, nginx -t…).
import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, icon, pageHead, card, loading, sourceLine } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'inf.desc': ['Network services on the selected server, read live: package (dpkg-query) → systemd unit (systemctl show) → processes → listening ports (ss -p as root). A port counts as the service\'s only when one of the unit\'s processes owns the socket.',
    '선택한 서버의 네트워크 서비스를 실시간으로 읽습니다: 패키지(dpkg-query) → systemd 유닛(systemctl show) → 프로세스 → LISTEN 포트(root 로 ss -p). 유닛의 프로세스가 소켓을 가진 경우에만 그 서비스의 포트로 봅니다.'],
  'inf.not_installed': ['Not installed', '미설치'], 'inf.running': ['Running', '실행 중'], 'inf.stopped': ['Stopped', '중지됨'], 'inf.failed': ['Failed', '실패'],
  'inf.pkg': ['Package', '패키지'], 'inf.unit': ['Unit', '유닛'], 'inf.ports': ['Ports', '포트'], 'inf.config': ['Config', '설정 파일'],
  'inf.p.listening': ['listening', 'LISTEN'], 'inf.p.closed': ['not listening', 'LISTEN 안 함'], 'inf.p.other': ['used by {p}', '{p} 가 사용 중'], 'inf.p.unknown': ['in use (owner unknown)', '사용 중 (소유자 모름)'],
  'inf.check': ['Config check', '설정 검사'], 'inf.install': ['Install', '설치'], 'inf.logs': ['Logs', '로그'], 'inf.start': ['Start', '시작'], 'inf.stop': ['Stop', '중지'], 'inf.restart': ['Restart', '재시작'],
  'inf.owners_unknown': ['Socket owners could not be read as root (helper / sudo -n); ports are shown as "in use" only.', 'root 로 소켓 소유자를 읽지 못했습니다(헬퍼 / sudo -n). 포트는 "사용 중"으로만 표시합니다.'],
  'inf.nfs': ['NFS exports & mounts', 'NFS 공유와 마운트'], 'inf.nfs_desc': ['Configured exports come from /etc/exports and /etc/exports.d/*.exports (LAC writes only its own blocks in lac.exports); "exported" means exportfs -v (root) lists it right now. Connected clients = established TCP sessions on port 2049.',
    '설정된 공유는 /etc/exports 와 /etc/exports.d/*.exports 에서 읽습니다(LAC 는 lac.exports 의 자기 블록만 씀). "공유 중" 은 exportfs -v(root)에 지금 나타난다는 뜻입니다. 연결된 클라이언트 = 2049 포트의 TCP 연결.'],
  'inf.nfs_add': ['Add export', '공유 추가'], 'inf.nfs_remove': ['Remove', '삭제'], 'inf.nfs_manual': ['edit by hand', '직접 편집한 항목'], 'inf.nfs_path': ['Directory', '디렉터리'],
  'inf.nfs_clients': ['Allowed clients (host, IP, network/prefix, *)', '허용 클라이언트 (호스트, IP, 네트워크/접두어, *)'], 'inf.nfs_exported': ['exported', '공유 중'], 'inf.nfs_not_exported': ['configured, not exported', '설정됨, 공유 안 됨'],
  'inf.nfs_server': ['Server directory', '서버 디렉터리'], 'inf.nfs_allowed': ['Allowed clients (options)', '허용 클라이언트 (옵션)'], 'inf.nfs_peers': ['Connected now (2049/tcp)', '지금 연결됨 (2049/tcp)'],
  'inf.nfs_none': ['No exports configured.', '설정된 공유가 없습니다.'], 'inf.nfs_extra': ['Exported but not in the files (exportfs -o / etab):', '파일에 없지만 공유 중 (exportfs -o / etab):'],
  'inf.nfs_mounts': ['NFS mounts on this server (client side)', '이 서버의 NFS 마운트 (클라이언트)'], 'inf.nfs_mount': ['Mount NFS', 'NFS 마운트'], 'inf.nfs_srv': ['NFS server (host or IP)', 'NFS 서버 (호스트 또는 IP)'],
  'inf.smb': ['Samba shares & users', 'Samba 공유와 사용자'], 'inf.smb_desc': ['Shares are read from testparm -s (the effective smb.conf with defaults); LAC writes only its own [share] blocks, checked with testparm before the file is replaced. Samba users have their own password database (pdbedit -L); open connections come from smbstatus -S.',
    '공유는 testparm -s(기본값이 합쳐진 실제 smb.conf)에서 읽습니다. LAC 는 자기 [공유] 블록만 쓰며 파일을 바꾸기 전에 testparm 으로 검사합니다. Samba 사용자는 별도 비밀번호 DB(pdbedit -L), 열린 연결은 smbstatus -S 입니다.'],
  'inf.smb_add': ['Add share', '공유 추가'], 'inf.smb_name': ['Share name', '공유 이름'], 'inf.smb_valid': ['Allowed users / @groups (empty = any Samba user)', '허용 사용자 / @그룹 (비우면 모든 Samba 사용자)'],
  'inf.smb_writable': ['Writable', '쓰기 허용'], 'inf.smb_unc': ['Client path', '클라이언트 경로'], 'inf.smb_who': ['valid users', '허용 사용자'], 'inf.smb_any': ['any Samba user', '모든 Samba 사용자'],
  'inf.smb_open': ['Open now (smbstatus)', '지금 연결 (smbstatus)'], 'inf.smb_users': ['Samba users (pdbedit -L)', 'Samba 사용자 (pdbedit -L)'], 'inf.smb_user_add': ['Add Samba user', 'Samba 사용자 추가'],
  'inf.smb_linux_user': ['Existing Linux user', '기존 Linux 사용자'], 'inf.smb_pw': ['Samba password', 'Samba 비밀번호'],
  'inf.dns': ['DNS zones & records', 'DNS 영역과 레코드'], 'inf.dns_desc': ['Zones come from named-checkconf -p (the whole effective configuration) and records from named-checkzone -D (the zone exactly as BIND loads it), so zones written by hand show up too. LAC adds records as marked blocks, raises the SOA serial and reloads the zone; dig asks the server itself.',
    '영역은 named-checkconf -p(실제 적용 설정 전체), 레코드는 named-checkzone -D(BIND 가 읽는 그대로)에서 읽으므로 직접 작성한 영역도 보입니다. LAC 는 표시된 블록으로 레코드를 추가하고 SOA serial 을 올린 뒤 영역을 다시 읽습니다. dig 로 서버에 직접 질의합니다.'],
  'inf.dns_zone_add': ['Add zone', '영역 추가'], 'inf.dns_zone': ['Zone (e.g. example.lan or 111.168.192.in-addr.arpa)', '영역 (예: example.lan 또는 111.168.192.in-addr.arpa)'],
  'inf.dns_ns': ['Name server host', '네임 서버 호스트'], 'inf.dns_ns_ip': ['Its IPv4 (glue A record, optional)', '그 IPv4 (glue A 레코드, 선택)'], 'inf.dns_rr_add': ['Add record', '레코드 추가'],
  'inf.dns_name': ['Name', '이름'], 'inf.dns_type': ['Type', '형식'], 'inf.dns_value': ['Value', '값'], 'inf.dns_none': ['No zones of your own (only the built-in ones).', '직접 만든 영역이 없습니다 (기본 영역만 있음).'],
  'inf.dns_builtin': ['Built-in / non-primary zones', '기본 / primary 가 아닌 영역'], 'inf.dns_query': ['Ask a DNS server (dig, run on the selected server)', 'DNS 서버에 질의 (dig, 선택한 서버에서 실행)'],
  'inf.dns_ask': ['Query', '질의'], 'inf.dns_answers': ['{n} answer record(s)', '응답 레코드 {n}개'], 'inf.dns_no_answer': ['no answer records', '응답 레코드 없음'],
  'inf.time': ['Time synchronisation', '시간 동기화'], 'inf.time_desc': ['Read live: timedatectl show, and for chrony chronyc -N sources / tracking (state * = selected, reach = last 8 polls), for systemd-timesyncd timedatectl timesync-status. Upstream sources → this server → clients it serves (chrony allow, 123/udp).',
    '실시간 조회: timedatectl show, chrony 는 chronyc -N sources / tracking (상태 * = 선택됨, reach = 최근 8번 폴링), systemd-timesyncd 는 timedatectl timesync-status. 상위 소스 → 이 서버 → 이 서버가 시간을 주는 클라이언트(chrony allow, 123/udp).'],
  'inf.time_synced': ['synchronised', '동기화됨'], 'inf.time_not_synced': ['not synchronised', '동기화 안 됨'], 'inf.time_none': ['no NTP service', 'NTP 서비스 없음'],
  'inf.time_up': ['Upstream sources', '상위 소스'], 'inf.time_me': ['This server', '이 서버'], 'inf.time_clients': ['Serves clients', '클라이언트에 제공'],
  'inf.time_client_only': ['client only (timesyncd cannot serve time)', '클라이언트 전용 (timesyncd 는 시간 제공 불가)'], 'inf.time_src_add': ['Add NTP source', 'NTP 소스 추가'],
  'inf.time_host': ['NTP server (host or IP)', 'NTP 서버 (호스트 또는 IP)'], 'inf.time_allow_add': ['Serve a network', '네트워크에 시간 제공'], 'inf.time_net': ['Network (e.g. 192.168.111.0/24)', '네트워크 (예: 192.168.111.0/24)'],
  'inf.time_install_chrony': ['Install chrony (replaces timesyncd)', 'chrony 설치 (timesyncd 대체)'],
  'inf.dhcp': ['DHCP subnets & leases', 'DHCP 서브넷과 임대'], 'inf.dhcp_desc': ['Read live: dhcpd.conf (subnets, ranges, reservations), INTERFACESv4, dhcpd -t and the lease database (/var/lib/dhcp/dhcpd.leases, active leases). A subnet only serves clients when the server has an address in it and its interface is listed in INTERFACESv4.',
    '실시간 조회: dhcpd.conf(서브넷, 범위, 고정 할당), INTERFACESv4, dhcpd -t, 임대 DB(/var/lib/dhcp/dhcpd.leases 의 활성 임대). 서버가 그 네트워크의 주소를 갖고 그 인터페이스가 INTERFACESv4 에 있어야 클라이언트에게 주소를 줍니다.'],
  'inf.dhcp_add': ['Serve DHCP on an interface', '인터페이스에 DHCP 제공'], 'inf.dhcp_iface': ['Interface (its IPv4 network becomes the subnet)', '인터페이스 (그 IPv4 네트워크가 서브넷이 됨)'],
  'inf.dhcp_start': ['Range start', '범위 시작'], 'inf.dhcp_end': ['Range end', '범위 끝'], 'inf.dhcp_no_iface': ['no interface in this network', '이 네트워크의 인터페이스 없음'],
  'inf.dhcp_not_listening': ['not in INTERFACESv4', 'INTERFACESv4 에 없음'], 'inf.dhcp_pool': ['Address pool', '주소 풀'], 'inf.dhcp_in_use': ['leased', '임대 중'],
  'inf.dhcp_opts': ['Options given to clients', '클라이언트에 주는 옵션'], 'inf.dhcp_leases': ['Active leases', '활성 임대'], 'inf.dhcp_none': ['No subnets declared.', '선언된 서브넷이 없습니다.'],
  'inf.dhcp_hosts': ['Reservations (host … fixed-address)', '고정 할당 (host … fixed-address)'], 'inf.dhcp_host_add': ['Add reservation', '고정 할당 추가'], 'inf.dhcp_host_name': ['Host name', '호스트 이름'],
  'inf.ngx': ['Nginx sites', 'Nginx 사이트'], 'inf.ngx_desc': ['Server blocks from nginx -T (root): the whole configuration nginx really loads, with the file each one comes from. LAC sites are sites-available/lac-NAME + a link in sites-enabled; nginx -t checks the whole configuration before the reload and a failed change is undone.',
    'nginx -T(root)의 server 블록 — nginx 가 실제로 읽는 전체 설정과 각 블록의 파일입니다. LAC 사이트는 sites-available/lac-이름 + sites-enabled 링크이며, reload 전에 nginx -t 로 전체 설정을 검사하고 실패한 변경은 되돌립니다.'],
  'inf.ngx_add': ['Add site', '사이트 추가'], 'inf.ngx_name': ['Site name (file lac-NAME)', '사이트 이름 (파일 lac-이름)'], 'inf.ngx_mode': ['Type', '종류'], 'inf.ngx_client': ['Client → port', '클라이언트 → 포트'],
  'inf.http': ['HTTP request from the selected server (curl)', '선택한 서버에서 HTTP 요청 (curl)'], 'inf.http_fail': ['no HTTP answer', 'HTTP 응답 없음'],
  'inf.mdb': ['MariaDB', 'MariaDB'], 'inf.mdb_desc': ['As root over the unix socket: version, bind address/port, connections, databases, accounts and — when wsrep is on — the Galera cluster state (Primary, size, local state).',
    'root 로 unix 소켓 접속: 버전, bind 주소/포트, 연결 수, 데이터베이스, 계정, 그리고 wsrep 가 켜져 있으면 Galera 클러스터 상태(Primary, 노드 수, 로컬 상태).'],
  'inf.mdb_conns': ['connections', '연결'], 'inf.mdb_nodes': ['nodes', '노드'], 'inf.mdb_dbs': ['Databases', '데이터베이스'], 'inf.mdb_users': ['Accounts', '계정'],
  'inf.tc': ['Tomcat webapps', 'Tomcat 웹앱'], 'inf.tc_desc': ['Deployed applications in /var/lib/tomcat9/webapps (ROOT = /). Use the HTTP request to see what Tomcat really answers.', '/var/lib/tomcat9/webapps 에 배포된 앱 (ROOT = /). HTTP 요청으로 Tomcat 의 실제 응답을 확인하세요.'],
  'inf.sftp_set': ['SFTP-only group', 'SFTP 전용 그룹'], 'inf.sftp_group': ['Group (members: SFTP only)', '그룹 (멤버: SFTP 만 허용)'],
  'inf.sftp_chroot_help': ['%u = user name. The folder and every parent must be root-owned and not group/other-writable (checked below); give the user a writable subfolder, e.g. /srv/sftp/%u/upload.',
    '%u = 사용자 이름. 폴더와 모든 상위 폴더는 root 소유이며 그룹/기타 쓰기 권한이 없어야 합니다(아래에서 검사). 사용자에게는 /srv/sftp/%u/upload 같은 쓰기 가능한 하위 폴더를 주세요.'],
  'inf.mdb_grants': ['Database grants (mysql.db)', '데이터베이스 권한 (mysql.db)'], 'inf.mdb_revoke': ['Revoke', '회수'],
  'inf.mdb_db_add': ['Create database', '데이터베이스 생성'], 'inf.mdb_user_add': ['Account / password', '계정 / 비밀번호'], 'inf.mdb_grant': ['Grant', '권한 부여'],
  'inf.mdb_user': ['Account (user)', '계정 (사용자)'], 'inf.mdb_host': ['From host', '접속 허용 호스트'], 'inf.mdb_privs': ['Privileges', '권한'],
  'inf.mdb_host_help': ["localhost = this server only; an IP or a pattern like 192.168.111.% = the WAS server(s) that connect over the network. The account is 'user'@'host': the same user name from another host is a different account.",
    "localhost = 이 서버에서만, IP 나 192.168.111.% 같은 패턴 = 네트워크로 접속하는 WAS 서버. 계정은 '사용자'@'호스트' 이며, 같은 이름이라도 호스트가 다르면 다른 계정입니다."],
  'inf.tc_deploy': ['Deploy .war', '.war 배포'], 'inf.tc_undeploy': ['Undeploy', '배포 해제'], 'inf.tc_unpacked': ['unpacked', '압축 해제됨'],
  'inf.tc_pending': ['not unpacked yet', '아직 압축 해제 전'], 'inf.tc_none': ['tomcat9 is not installed on this server (Packages → tomcat9).', '이 서버에 tomcat9 가 설치되어 있지 않습니다 (패키지 → tomcat9).'],
  'inf.tc_war': ['.war file on the selected server', '선택한 서버의 .war 파일'], 'inf.tc_app': ['Context name', '컨텍스트 이름'],
  'inf.tc_war_help': ['Absolute path of a .war already on that server (copy it with SFTP or the file manager first).', '그 서버에 이미 있는 .war 의 절대 경로 (SFTP 나 파일 관리로 먼저 복사).'],
  'inf.tc_app_help': ['NAME → served at /NAME/; ROOT → served at /.', 'NAME → /NAME/ 으로 제공, ROOT → / 로 제공.'],
  'inf.ap': ['Apache sites', 'Apache 사이트'], 'inf.ap_add': ['Add Apache site', 'Apache 사이트 추가'],
  'inf.ap_desc': ['Virtual hosts from apache2ctl -S (root): what Apache really loaded, with the file and line each comes from. LAC sites are sites-available/lac-NAME.conf enabled with a2ensite; apache2ctl configtest checks the whole configuration before the reload and a failed change is undone. A port other than 80 gets its own Listen line.',
    'apache2ctl -S(root)로 읽은 가상 호스트: Apache 가 실제로 읽은 설정과 그 파일·줄. LAC 사이트는 sites-available/lac-이름.conf 를 a2ensite 로 활성화하며, reload 전에 apache2ctl configtest 로 전체 설정을 검사하고 실패하면 되돌립니다. 80 이 아닌 포트는 Listen 줄을 따로 추가합니다.'],
  'inf.ngx_tls_off': ['off (HTTP)', '사용 안 함 (HTTP)'], 'inf.ngx_tls_self': ['self-signed certificate', '자체 서명 인증서'],
  'inf.ngx_tls_help': ['Self-signed: openssl makes /etc/ssl/lac/nginx-NAME.crt/.key (CN = first server_name, 365 days); browsers warn because no CA signed it. Use port 443 or another free port.', '자체 서명: openssl 로 /etc/ssl/lac/nginx-이름.crt/.key 를 만듭니다 (CN = 첫 server_name, 365일). CA 서명이 없어 브라우저가 경고합니다. 443 또는 비어 있는 다른 포트를 쓰세요.'],
  'inf.ssh_set': ['Change sshd setting', 'sshd 설정 변경'], 'inf.ssh_key': ['Setting', '설정 항목'], 'inf.ssh_value': ['Value', '값'],
  'inf.ssh_change': ['Change', '변경'], 'inf.ssh_reset': ['Reset', '되돌리기'],
  'inf.ssh_value_help': ['Allowed: {v}. Written to /etc/ssh/sshd_config.d/10-lac.conf; the table shows what sshd -T reports afterwards.', '허용 값: {v}. /etc/ssh/sshd_config.d/10-lac.conf 에 기록되며, 표에는 그 뒤 sshd -T 결과가 표시됩니다.'],
  'inf.ssh': ['SSH / SFTP details', 'SSH / SFTP 상세'], 'inf.ssh_desc': ['Effective settings from sshd -T (what sshd really uses: defaults, sshd_config and sshd_config.d — the first value wins) and the Match blocks. ChrootDirectory paths are checked as sshd requires: every component owned by root and not writable by group/others.',
    'sshd -T 의 실제 적용 설정(기본값, sshd_config, sshd_config.d — 먼저 나온 값 우선)과 Match 블록입니다. ChrootDirectory 는 sshd 요구대로 모든 경로가 root 소유이고 그룹/기타 쓰기 불가인지 검사합니다.'],
  'inf.ssh_user': ['Evaluate for user (sshd -T -C user=…)', '사용자 기준 평가 (sshd -T -C user=…)'], 'inf.match': ['Match blocks', 'Match 블록'], 'inf.no_match': ['No Match blocks.', 'Match 블록 없음.'],
  'inf.chroot_ok': ['chroot path OK', 'chroot 경로 정상'], 'inf.sftp_on': ['SFTP subsystem enabled', 'SFTP 서브시스템 사용'], 'inf.sftp_off': ['No SFTP subsystem', 'SFTP 서브시스템 없음'],
  'inf.files': ['Files read', '읽은 파일'], 'inf.show': ['Show', '보기'],
});

const UNIT_ST = u => u.ActiveState === 'active' ? ['ok', 'inf.running'] : u.ActiveState === 'failed' ? ['err', 'inf.failed'] : ['warn', 'inf.stopped'];

export async function render(root, ctx) {
  const body = h('div', loading());
  const sshBox = h('div', { style: { marginTop: '16px' } });
  root.append(pageHead('database', t('nav.infra'), t('inf.desc'), [h('button.btn', { onclick: load }, icon('refresh', 'sm'), t('refresh'))]), body, sshBox);

  async function load() {
    clear(body, loading());
    const d = await api.get('/api/infra');
    clear(body, h('div.stack', { style: { gap: '14px' } },
      d.owners_known ? null : h('div.guard.warn', icon('alert'), h('div', t('inf.owners_unknown'))),
      h('div.infra-grid', d.services.map(svcCard)), sourceLine(d._source)));
  }

  function svcCard(s) {
    const pkgs = Object.entries(s.packages), installed = pkgs.filter(([, v]) => v);
    const units = s.units.filter(u => u.LoadState === 'loaded');
    const main = units.find(u => u.ActiveState === 'active') || units[0];
    const st = !installed.length ? ['', 'inf.not_installed'] : main ? UNIT_ST(main) : ['warn', 'inf.stopped'];
    const svcBtn = (verb, u) => h('button.btn.sm', { onclick: () => runAction({ action: `service.${verb}`, title: `systemctl ${verb} ${u}`, iconName: 'server', fixed: { unit: u } }).then(load) }, t('inf.' + verb));
    const portBadge = p => h('span.badge', { class: p.state === 'listening' ? 'ok' : p.state === 'closed' ? '' : 'warn', title: p.addrs.join(', '), style: { height: 'auto', minHeight: '22px', flexWrap: 'wrap', whiteSpace: 'normal', padding: '3px 8px', rowGap: '2px' } },
      h('b.mono', { style: { whiteSpace: 'nowrap' } }, p.port), ' ', p.state === 'other' ? t('inf.p.other', { p: p.others.join(', ') || '?' }) : t('inf.p.' + p.state));
    return card(h('span', s.title), h('div.stack', { style: { gap: '8px' } },
      h('div.infra-chain',
        h('div.infra-step', h('div.tiny.muted', t('inf.pkg')), pkgs.map(([p, v]) => h('div', h('div.mono.small', { class: v ? '' : 'muted' }, p, v ? null : ' —'), v ? h('div.mono.tiny.muted', v) : null))),
        h('div.infra-arrow', '→'),
        h('div.infra-step', h('div.tiny.muted', t('inf.unit')), s.units.map(u => h('div.small', h('span.mono', u.unit + '.service'), ' ',
          u.LoadState === 'loaded' ? h('span.badge', { class: UNIT_ST(u)[0] }, `${u.ActiveState}/${u.SubState}`) : h('span.muted', '—'),
          u.UnitFileState ? h('span.muted.tiny', ` ${u.UnitFileState}`) : null, u.MainPID && u.MainPID !== '0' ? h('span.mono.tiny', ` PID ${u.MainPID}`) : null))),
        h('div.infra-arrow', '→'),
        h('div.infra-step', h('div.tiny.muted', t('inf.ports')), h('div.row', { style: { gap: '4px', flexWrap: 'wrap' } }, s.ports.map(portBadge)))),
      h('div.small', h('span.muted', t('inf.config') + ': '), s.configs.map(c => h('span.mono', c + '  '))),
      h('div.row', { style: { gap: '6px', flexWrap: 'wrap' } },
        !installed.length ? h('button.btn.sm.primary', { onclick: () => runAction({ action: 'package.install', title: `${t('inf.install')}: ${pkgs[0][0]}`, iconName: 'package', fixed: { packages: [pkgs[0][0]] } }).then(load) }, icon('package', 'sm'), `${t('inf.install')} ${pkgs[0][0]}`) : null,
        installed.length && s.check ? h('button.btn.sm', { onclick: () => runAction({ action: 'infra.check', title: s.check, iconName: 'check', fixed: { service: s.id }, submitLabel: t('inf.check') }) }, icon('check', 'sm'), t('inf.check'), h('span.mono.tiny.muted', ` ${s.check}`)) : null,
        ...units.flatMap(u => u.ActiveState === 'active' ? [svcBtn('restart', u.unit), svcBtn('stop', u.unit)] : [svcBtn('start', u.unit)]),
        units.length ? h('a.btn.sm', { href: `#/logs?unit=${units[0].unit}.service` }, icon('logs', 'sm'), t('inf.logs')) : null,
        s.id === 'ssh' && installed.length ? h('button.btn.sm', { onclick: () => ssh('') }, icon('key', 'sm'), t('inf.ssh')) : null,
        s.id === 'nfs' ? h('button.btn.sm', { onclick: nfs }, icon('folder', 'sm'), t('inf.nfs')) : null,
        s.id === 'samba' && installed.length ? h('button.btn.sm', { onclick: samba }, icon('folder', 'sm'), t('inf.smb')) : null,
        s.id === 'dns' && installed.length ? h('button.btn.sm', { onclick: dns }, icon('network', 'sm'), t('inf.dns')) : null,
        s.id === 'time' ? h('button.btn.sm', { onclick: time }, icon('clock', 'sm'), t('inf.time')) : null,
        s.id === 'dhcp' && installed.length ? h('button.btn.sm', { onclick: dhcp }, icon('network', 'sm'), t('inf.dhcp')) : null,
        s.id === 'nginx' && installed.length ? h('button.btn.sm', { onclick: nginx }, icon('server', 'sm'), t('inf.ngx')) : null,
        s.id === 'apache' && installed.length ? h('button.btn.sm', { onclick: apache }, icon('server', 'sm'), t('inf.ap')) : null,
        s.id === 'mariadb' && installed.length ? h('button.btn.sm', { onclick: mariadb }, icon('database', 'sm'), t('inf.mdb')) : null,
        s.id === 'tomcat' && installed.length ? h('button.btn.sm', { onclick: tomcat }, icon('server', 'sm'), t('inf.tc')) : null)),
      { iconName: 'server', actions: [h('span.badge', { class: st[0] }, t(st[1]))] });
  }

  async function nfs() {
    clear(sshBox, loading());
    const d = await api.get('/api/infra/nfs');
    const add = (e = {}) => runAction({ action: 'nfs.export_add', title: t('inf.nfs_add'), iconName: 'folder',
      values: { path: e.path || '/srv/lac-test-nfs', clients: e.clients || ['192.168.0.0/16'], access: 'rw', sync: true, squash: 'root_squash' },
      fields: [{ name: 'path', label: t('inf.nfs_path'), required: true, full: true }, { name: 'clients', label: t('inf.nfs_clients'), type: 'list', full: true },
        { name: 'access', label: 'ro / rw', type: 'select', options: ['ro', 'rw'].map(x => ({ value: x, label: x })) }, { name: 'sync', label: 'sync', type: 'checkbox' },
        { name: 'squash', label: 'squash', type: 'select', options: ['root_squash', 'no_root_squash', 'all_squash'].map(x => ({ value: x, label: x })) }] }).then(nfs);
    const byPath = {};
    d.active.forEach(e => (byPath[e.path] = byPath[e.path] || []).push(e));
    const confPaths = new Set(d.configured.map(c => c.path));
    const exportRow = c => { const act = byPath[c.path] || [];
      return h('div.vol-raid', h('div.row', { style: { gap: '8px', alignItems: 'center', flexWrap: 'wrap' } },
          icon('folder'), h('b.mono', c.path), h('span.badge', { class: act.length ? 'ok' : 'warn' }, t(act.length ? 'inf.nfs_exported' : 'inf.nfs_not_exported')),
          h('span.tiny.muted.mono', c.file), c.lac ? h('span.badge.info', 'LAC') : null, h('div', { style: { flex: 1 } }),
          c.lac ? h('button.btn.sm.danger', { onclick: () => runAction({ action: 'nfs.export_remove', title: `${t('inf.nfs_remove')}: ${c.path}`, iconName: 'x', fixed: { path: c.path } }).then(nfs) }, t('inf.nfs_remove')) : h('span.tiny.muted', t('inf.nfs_manual'))),
        h('div.infra-chain', { style: { marginTop: '8px' } },
          h('div.infra-step', h('div.tiny.muted', t('inf.nfs_server')), h('div.mono.small', c.path)),
          h('div.infra-arrow', '→'),
          h('div.infra-step', h('div.tiny.muted', t('inf.nfs_allowed')), (act.length ? act : c.clients.map(x => ({ client: x.split('(')[0], options: [(x.match(/\((.*)\)/) || [, ''])[1]] }))).map(e =>
            h('div.small', h('b.mono', e.client), ' ', h('span.mono.tiny.muted', e.options.filter(o => /^(rw|ro|sync|async|\w+_squash)$/.test(o)).join(','))))),
          h('div.infra-arrow', '→'),
          h('div.infra-step', h('div.tiny.muted', t('inf.nfs_peers')), d.peers.length ? d.peers.map(p => h('div.mono.small', p)) : h('span.muted.small', '—'))));
    };
    const extra = d.active.filter(e => !confPaths.has(e.path));
    clear(sshBox, card(t('inf.nfs'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.nfs_desc')),
      d.error ? h('div.guard.deny', icon('alert'), h('div', `${d.error.status}: ${d.error.message || ''}`)) : null,
      d.configured.length ? d.configured.map(exportRow) : h('div.muted.small', t('inf.nfs_none')),
      extra.length ? h('div.small', t('inf.nfs_extra'), ' ', extra.map(e => h('span.mono', `${e.path} ${e.client}  `))) : null,
      h('div.vol-h', t('inf.nfs_mounts')),
      d.mounts.length ? d.mounts.map(m => h('div.vol-lv', h('b.mono', m.target), h('span.mono.small', m.source), h('span.badge', m.fstype), h('div', { style: { flex: 1 } }),
        h('button.btn.sm', { onclick: () => runAction({ action: 'storage.umount', title: `umount ${m.target}`, iconName: 'eject', fixed: { mountpoint: m.target } }).then(nfs) }, 'umount'))) : h('div.muted.small', '—'),
      sourceLine(d._source)),
      { iconName: 'folder', actions: [h('button.btn.sm.primary', { disabled: !d.installed, onclick: () => add() }, icon('plus', 'sm'), t('inf.nfs_add')),
        h('button.btn.sm', { onclick: () => runAction({ action: 'nfs.mount', title: t('inf.nfs_mount'), iconName: 'link', values: { server: '', export: '/srv/lac-test-nfs', mountpoint: '/mnt/lac-test-nfs', version: '4', readonly: false },
          fields: [{ name: 'server', label: t('inf.nfs_srv'), required: true }, { name: 'export', label: t('inf.nfs_path'), required: true }, { name: 'mountpoint', label: t('sto.mountpoint'), required: true },
            { name: 'version', label: 'NFS', type: 'select', options: ['4', '3'].map(x => ({ value: x, label: 'v' + x })) }, { name: 'readonly', label: 'ro', type: 'checkbox' }] }).then(nfs) }, icon('link', 'sm'), t('inf.nfs_mount'))] }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function samba() {
    clear(sshBox, loading());
    const d = await api.get('/api/infra/samba');
    const lac = new Set(d.lac);
    const yes = v => /^(yes|true|1)$/i.test(v || '');
    const add = () => runAction({ action: 'samba.share_add', title: t('inf.smb_add'), iconName: 'folder',
      values: { name: 'lac-test-share', path: '/srv/lac-test-share', writable: true, browseable: true, guest: false, valid_users: [], comment: '' },
      fields: [{ name: 'name', label: t('inf.smb_name'), required: true }, { name: 'path', label: t('inf.nfs_path'), required: true },
        { name: 'valid_users', label: t('inf.smb_valid'), type: 'list', full: true }, { name: 'writable', label: t('inf.smb_writable'), type: 'checkbox' },
        { name: 'browseable', label: 'browseable', type: 'checkbox' }, { name: 'guest', label: 'guest ok', type: 'checkbox' }, { name: 'comment', label: 'comment', full: true }] }).then(samba);
    const conns = n => d.connections.filter(c => c.share === n);
    const shareRow = sh => h('div.vol-raid', h('div.row', { style: { gap: '8px', alignItems: 'center', flexWrap: 'wrap' } },
        icon('folder'), h('b.mono', `[${sh.name}]`), lac.has(sh.name) ? h('span.badge.info', 'LAC') : h('span.tiny.muted', t('inf.nfs_manual')),
        h('span.badge', { class: yes(sh['read only'] ?? 'yes') ? '' : 'warn' }, yes(sh['read only'] ?? 'yes') ? 'read only' : 'writable'),
        yes(sh['guest ok']) ? h('span.badge.warn', 'guest ok') : null, h('div', { style: { flex: 1 } }),
        lac.has(sh.name) ? h('button.btn.sm.danger', { onclick: () => runAction({ action: 'samba.share_remove', title: `${t('inf.nfs_remove')}: ${sh.name}`, iconName: 'x', fixed: { name: sh.name } }).then(samba) }, t('inf.nfs_remove')) : null),
      h('div.infra-chain', { style: { marginTop: '8px' } },
        h('div.infra-step', h('div.tiny.muted', t('inf.smb_unc')), h('div.mono.small', `\\\\server\\${sh.name}`)),
        h('div.infra-arrow', '→'),
        h('div.infra-step', h('div.tiny.muted', t('inf.smb_who')), h('div.mono.small', sh['valid users'] || t('inf.smb_any'))),
        h('div.infra-arrow', '→'),
        h('div.infra-step', h('div.tiny.muted', t('inf.nfs_server')), h('div.mono.small', sh.path || '—')),
        h('div.infra-arrow', '→'),
        h('div.infra-step', h('div.tiny.muted', t('inf.smb_open')), conns(sh.name).length ? conns(sh.name).map(c => h('div.mono.small', `${c.machine} (pid ${c.pid})`)) : h('span.muted.small', '—'))));
    clear(sshBox, card(t('inf.smb'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.smb_desc')),
      d.error ? h('div.guard.deny', icon('alert'), h('div', `${d.error.status}: ${d.error.message || ''}`)) : null,
      h('div.small', h('span.muted', 'server role: '), h('span.mono', d.global['server role'] || '—'), h('span.muted', '  · workgroup: '), h('span.mono', d.global.workgroup || '—')),
      d.shares.length ? d.shares.map(shareRow) : h('div.muted.small', t('inf.nfs_none')),
      h('div.vol-h', t('inf.smb_users')),
      h('div.row', { style: { gap: '6px', flexWrap: 'wrap', alignItems: 'center' } },
        d.users.length ? d.users.map(u => h('span.badge', h('span.mono', u), h('button.btn.sm.ghost', { title: 'smbpasswd -x', onclick: () => runAction({ action: 'samba.user_remove', title: `smbpasswd -x ${u}`, iconName: 'x', fixed: { username: u } }).then(samba) }, '×'))) : h('span.muted.small', '—'),
        h('button.btn.sm', { onclick: () => runAction({ action: 'samba.user_add', title: t('inf.smb_user_add'), iconName: 'user',
          fields: [{ name: 'username', label: t('inf.smb_linux_user'), required: true }, { name: 'password', label: t('inf.smb_pw'), type: 'password', required: true }] }).then(samba) }, icon('plus', 'sm'), t('inf.smb_user_add'))),
      sourceLine(d._source)),
      { iconName: 'folder', actions: [h('button.btn.sm.primary', { onclick: add }, icon('plus', 'sm'), t('inf.smb_add'))] }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function dns() {
    clear(sshBox, loading());
    const d = await api.get('/api/infra/dns');
    const TYPES = ['A', 'AAAA', 'CNAME', 'MX', 'TXT', 'PTR', 'NS'];
    const short = (n, z) => n === z + '.' ? '@' : n.endsWith('.' + z + '.') ? n.slice(0, -(z.length + 2)) : n;
    const rrFields = [{ name: 'name', label: t('inf.dns_name'), required: true }, { name: 'type', label: t('inf.dns_type'), type: 'select', options: TYPES.map(x => ({ value: x, label: x })) },
      { name: 'value', label: t('inf.dns_value'), required: true, full: true }, { name: 'ttl', label: 'TTL (0 = $TTL)', type: 'number' }];
    const addRR = z => runAction({ action: 'dns.record_add', title: `${t('inf.dns_rr_add')}: ${z}`, iconName: 'plus', fixed: { zone: z }, values: { name: 'www', type: 'A', value: '', ttl: 0 }, fields: rrFields }).then(dns);
    const lacKey = (r, z) => `${short(r.name, z)} ${r.type}`;
    const zoneCard = z => { const lacSet = new Set((z.lac_records || []).map(k => k.split(' ').slice(0, 2).join(' ')));
      return h('div.vol-raid',
        h('div.row', { style: { gap: '8px', alignItems: 'center', flexWrap: 'wrap' } }, icon('network'), h('b.mono', z.zone), h('span.badge', z.type), h('span.mono.tiny.muted', z.file),
          z.lac ? h('span.badge.info', 'LAC') : h('span.tiny.muted', t('inf.nfs_manual')),
          z.check ? h('span.badge', { class: z.check.ok ? 'ok' : 'err' }, z.check.ok ? 'named-checkzone OK' : 'named-checkzone ✗') : null, h('div', { style: { flex: 1 } }),
          h('button.btn.sm', { onclick: () => addRR(z.zone) }, icon('plus', 'sm'), t('inf.dns_rr_add')),
          z.lac ? h('button.btn.sm.danger', { onclick: () => runAction({ action: 'dns.zone_remove', title: `${t('inf.nfs_remove')}: ${z.zone}`, iconName: 'x', fixed: { zone: z.zone } }).then(dns) }, t('inf.nfs_remove')) : null),
        z.check && !z.check.ok ? h('pre.mono.small', z.check.output) : null,
        h('div.table-wrap', h('table.acl', h('thead', h('tr', h('th', t('inf.dns_name')), h('th', 'TTL'), h('th', t('inf.dns_type')), h('th', t('inf.dns_value')), h('th', ''))),
          h('tbody', (z.records || []).map(r => { const mine = lacSet.has(lacKey(r, z.zone));
            return h('tr', h('td.mono', short(r.name, z.zone)), h('td.mono.tiny', r.ttl), h('td', h('span.badge', r.type)), h('td.mono.small', r.value),
              h('td', mine ? h('button.btn.sm.ghost', { title: t('inf.nfs_remove'), onclick: () => runAction({ action: 'dns.record_remove', title: `${t('inf.nfs_remove')}: ${short(r.name, z.zone)} ${r.type}`, iconName: 'x',
                fixed: { zone: z.zone, name: short(r.name, z.zone), type: r.type, value: r.type === 'TXT' ? r.value.replace(/^"|"$/g, '') : r.type === 'MX' ? r.value.replace(/\.$/, '') : r.value.replace(new RegExp(`\\.${z.zone.replace(/\./g, '\\.')}\\.$`), ''), ttl: 0 } }).then(dns) }, '×') : null)); })))));
    };
    const qName = h('input.input', { value: '', placeholder: 'www.example.lan', style: { width: '220px' } });
    const qType = h('select.input', TYPES.concat(['SOA']).map(x => h('option', { value: x }, x)));
    const qSrv = h('input.input', { value: '127.0.0.1', style: { width: '140px' } });
    const qOut = h('div');
    const query = async () => { clear(qOut, loading()); const r = await api.get('/api/infra/dns/query', { name: qName.value.trim(), type: qType.value, server: qSrv.value.trim() });
      clear(qOut, h('div.stack', { style: { gap: '6px' } }, h('div.row', { style: { gap: '8px' } }, h('span.badge', { class: r.status === 'NOERROR' && r.answer.length ? 'ok' : r.status === 'NOERROR' ? 'warn' : 'err' }, r.status || `rc ${r.returncode}`),
        h('span.small.muted', r.answer.length ? t('inf.dns_answers', { n: r.answer.length }) : t('inf.dns_no_answer'))),
        r.answer.length ? h('pre.mono.small', r.answer.join('\n')) : null, sourceLine(r._source))); };
    const zones = d.zones.filter(z => !z.builtin);
    clear(sshBox, card(t('inf.dns'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.dns_desc')),
      d.error ? h('div.guard.deny', icon('alert'), h('pre.mono.small', d.error)) : null,
      zones.length ? zones.map(zoneCard) : h('div.muted.small', t('inf.dns_none')),
      h('div.tiny.muted', t('inf.dns_builtin'), ': ', d.zones.filter(z => z.builtin).map(z => z.zone).join(', ') || '—'),
      h('div.vol-h', t('inf.dns_query')),
      h('div.row', { style: { gap: '8px', flexWrap: 'wrap', alignItems: 'center' } }, h('span.mono.small', 'dig @'), qSrv, qName, qType, h('button.btn.sm.primary', { onclick: query }, t('inf.dns_ask'))),
      qOut, sourceLine(d._source)),
      { iconName: 'network', actions: [h('button.btn.sm.primary', { onclick: () => runAction({ action: 'dns.zone_add', title: t('inf.dns_zone_add'), iconName: 'plus',
        values: { zone: 'lac-test.lan', ns: 'ns', ns_ip: '' }, fields: [{ name: 'zone', label: t('inf.dns_zone'), required: true }, { name: 'ns', label: t('inf.dns_ns') }, { name: 'ns_ip', label: t('inf.dns_ns_ip') }] }).then(dns) }, icon('plus', 'sm'), t('inf.dns_zone_add'))] }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function time() {
    clear(sshBox, loading());
    const d = await api.get('/api/infra/time');
    const ms = x => `${(x * 1000).toFixed(3)} ms`;
    const sync = d.show.NTPSynchronized === 'yes';
    const lacSrc = new Set(d.lac_sources || []), lacAllow = new Set(d.lac_allow || []);
    const reachBits = r => h('span.mono.tiny', { title: `reach ${r.toString(8)} (octal): last 8 polls` }, r.toString(2).padStart(8, '0').replace(/1/g, '●').replace(/0/g, '○'));
    const upstream = d.daemon === 'chrony' ? (d.sources || []).map(x => h('div.small', h('span.badge', { class: x.state === '*' ? 'ok' : x.state === '?' || x.state === 'x' ? 'err' : '' }, `${x.state} ${x.state_text}`), ' ',
        h('b.mono', x.name), h('span.muted.tiny', ` stratum ${x.stratum} · `), reachBits(x.reach), h('span.mono.tiny', ` ${ms(x.offset)}`),
        lacSrc.has(x.name) ? h('button.btn.sm.ghost', { title: t('inf.nfs_remove'), onclick: () => runAction({ action: 'time.source_remove', title: `${t('inf.nfs_remove')}: ${x.name}`, iconName: 'x', fixed: { host: x.name } }).then(time) }, '×') : null))
      : d.timesync ? [h('div.small', h('b.mono', d.timesync.Server || '—'), h('span.muted.tiny', ` stratum ${d.timesync.Stratum || '?'} · poll ${d.timesync['Poll interval'] || '?'}`))] : [h('span.muted.small', '—')];
    const me = d.daemon === 'chrony' && d.tracking ? [h('div.mono.small', `stratum ${d.tracking.stratum}`), h('div.mono.small', `offset ${ms(d.tracking.system_offset)}`), h('div.mono.tiny.muted', `ref ${d.tracking.ref_name} · ${d.tracking.leap}`)]
      : d.timesync ? [h('div.mono.small', `offset ${d.timesync.Offset || '?'}`), h('div.mono.tiny.muted', `delay ${d.timesync.Delay || '?'}`)] : [h('span.muted.small', '—')];
    const clients = d.daemon === 'chrony' ? [h('span.badge', { class: d.port123 ? 'ok' : '' }, d.port123 ? '123/udp open' : '123/udp closed'),
      ...(d.allow || []).map(n => h('div.small', h('span.mono', `allow ${n}`), lacAllow.has(n) ? h('button.btn.sm.ghost', { onclick: () => runAction({ action: 'time.allow_remove', title: `${t('inf.nfs_remove')}: allow ${n}`, iconName: 'x', fixed: { network: n } }).then(time) }, '×') : null))]
      : [h('span.muted.small', t('inf.time_client_only'))];
    clear(sshBox, card(t('inf.time'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.time_desc')),
      h('div.row', { style: { gap: '8px', flexWrap: 'wrap', alignItems: 'center' } },
        h('span.badge', { class: sync ? 'ok' : 'warn' }, sync ? t('inf.time_synced') : t('inf.time_not_synced')), h('span.mono.small', d.show.TimeUSec || ''), h('span.muted.small', d.show.Timezone || ''),
        h('span.badge', d.daemon || t('inf.time_none')), h('span.muted.small', `NTP=${d.show.NTP || '?'}`)),
      h('div.infra-chain',
        h('div.infra-step', h('div.tiny.muted', t('inf.time_up')), upstream),
        h('div.infra-arrow', '→'),
        h('div.infra-step', h('div.tiny.muted', t('inf.time_me')), me),
        h('div.infra-arrow', '→'),
        h('div.infra-step', h('div.tiny.muted', t('inf.time_clients')), clients)),
      h('div.row', { style: { gap: '6px', flexWrap: 'wrap' } },
        d.show.CanNTP !== 'yes' ? null : h('button.btn.sm', { onclick: () => runAction({ action: 'time.set_ntp', title: `timedatectl set-ntp ${d.show.NTP === 'yes' ? 'false' : 'true'}`, iconName: 'clock', fixed: { enabled: d.show.NTP !== 'yes' } }).then(time) }, `set-ntp ${d.show.NTP === 'yes' ? 'false' : 'true'}`),
        d.chrony_installed ? h('button.btn.sm', { onclick: () => runAction({ action: 'time.source_add', title: t('inf.time_src_add'), iconName: 'plus', values: { host: '', kind: 'server', iburst: true },
          fields: [{ name: 'host', label: t('inf.time_host'), required: true }, { name: 'kind', label: 'server / pool', type: 'select', options: ['server', 'pool'].map(x => ({ value: x, label: x })) }, { name: 'iburst', label: 'iburst', type: 'checkbox' }] }).then(time) }, icon('plus', 'sm'), t('inf.time_src_add')) : null,
        d.chrony_installed ? h('button.btn.sm', { onclick: () => runAction({ action: 'time.allow_add', title: t('inf.time_allow_add'), iconName: 'plus', values: { network: '' },
          fields: [{ name: 'network', label: t('inf.time_net'), required: true }] }).then(time) }, icon('plus', 'sm'), t('inf.time_allow_add')) : h('button.btn.sm', { onclick: () => runAction({ action: 'package.install', title: 'chrony', iconName: 'package', fixed: { packages: ['chrony'] } }).then(time) }, icon('package', 'sm'), t('inf.time_install_chrony'))),
      sourceLine(d._source)), { iconName: 'clock' }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function dhcp() {
    clear(sshBox, loading());
    const d = await api.get('/api/infra/dhcp');
    const ipNum = ip => ip.split('.').reduce((a, b) => a * 256 + +b, 0);
    const inSubnet = (ip, cidr) => { const [n, p] = cidr.split('/'); const m = p === '0' ? 0 : (~0 << (32 - p)) >>> 0; return ((ipNum(ip) & m) >>> 0) === ((ipNum(n) & m) >>> 0); };
    const leases = d.leases.filter(l => l.state === 'active');
    const setSubnet = (iface = '') => runAction({ action: 'dhcp.subnet_set', title: t('inf.dhcp_add'), iconName: 'network', values: { interface: iface, range_start: '', range_end: '', routers: '', dns: [], lease_time: 600 },
      fields: [{ name: 'interface', label: t('inf.dhcp_iface'), type: 'select', options: d.ifaces.filter(i => i.name !== 'lo').map(i => ({ value: i.name, label: `${i.name} ${i.cidr}${d.default_ifaces.includes(i.name) ? ' (default route)' : ''}` })) },
        { name: 'range_start', label: t('inf.dhcp_start'), required: true }, { name: 'range_end', label: t('inf.dhcp_end'), required: true },
        { name: 'routers', label: 'option routers' }, { name: 'dns', label: 'option domain-name-servers', type: 'list' }, { name: 'lease_time', label: 'default-lease-time (s)', type: 'number' }] }).then(dhcp);
    const subnetRow = sn => { const ls = leases.filter(l => inSubnet(l.ip, sn.subnet));
      const used = sn.range ? ls.filter(l => ipNum(l.ip) >= ipNum(sn.range[0]) && ipNum(l.ip) <= ipNum(sn.range[1])).length : 0;
      const size = sn.range ? ipNum(sn.range[1]) - ipNum(sn.range[0]) + 1 : 0;
      return h('div.vol-raid', h('div.row', { style: { gap: '8px', alignItems: 'center', flexWrap: 'wrap' } }, icon('network'), h('b.mono', sn.subnet),
          sn.iface ? h('span.badge', sn.iface) : h('span.badge.warn', t('inf.dhcp_no_iface')), d.interfaces.includes(sn.iface) ? h('span.badge.ok', 'INTERFACESv4') : h('span.badge', { title: 'INTERFACESv4' }, t('inf.dhcp_not_listening')),
          sn.lac ? h('span.badge.info', 'LAC') : h('span.tiny.muted', t('inf.nfs_manual')), h('div', { style: { flex: 1 } }),
          sn.lac ? h('button.btn.sm.danger', { onclick: () => runAction({ action: 'dhcp.subnet_remove', title: `${t('inf.nfs_remove')}: ${sn.iface}`, iconName: 'x', fixed: { interface: sn.iface } }).then(dhcp) }, t('inf.nfs_remove')) : null),
        h('div.infra-chain', { style: { marginTop: '8px' } },
          h('div.infra-step', h('div.tiny.muted', t('inf.dhcp_pool')), h('div.mono.small', sn.range ? `${sn.range[0]} – ${sn.range[1]}` : '—'),
            sn.range ? h('div.bar', { title: `${used}/${size}` }, h('span', { style: { width: `${Math.min(100, used / size * 100)}%` } })) : null, h('div.tiny.muted', `${used} / ${size} ${t('inf.dhcp_in_use')}`)),
          h('div.infra-arrow', '→'),
          h('div.infra-step', h('div.tiny.muted', t('inf.dhcp_opts')), h('div.mono.small', `routers ${sn.routers || '—'}`), h('div.mono.small', `dns ${sn.dns || '—'}`), h('div.mono.tiny.muted', `lease ${sn.lease_time || '?'} s`)),
          h('div.infra-arrow', '→'),
          h('div.infra-step', h('div.tiny.muted', t('inf.dhcp_leases')), ls.length ? ls.map(l => h('div.small', h('b.mono', l.ip), h('span.mono.tiny.muted', ` ${l.mac} ${l.hostname || ''}`), h('div.tiny.muted', `→ ${l.ends || '?'} UTC`))) : h('span.muted.small', '—')))); };
    clear(sshBox, card(t('inf.dhcp'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.dhcp_desc')),
      h('div.row', { style: { gap: '8px', flexWrap: 'wrap', alignItems: 'center' } }, h('span.badge', { class: d.active === 'active' ? 'ok' : 'warn' }, `isc-dhcp-server ${d.active}`),
        d.check ? h('span.badge', { class: d.check.ok ? 'ok' : 'err' }, d.check.ok ? 'dhcpd -t OK' : 'dhcpd -t ✗') : null, h('span.mono.small', `INTERFACESv4="${d.interfaces.join(' ')}"`)),
      d.check && !d.check.ok ? h('pre.mono.small', d.check.output) : null,
      d.subnets.length ? d.subnets.map(subnetRow) : h('div.muted.small', t('inf.dhcp_none')),
      h('div.vol-h', t('inf.dhcp_hosts')),
      d.hosts.length ? h('div.table-wrap', h('table.acl', h('tbody', d.hosts.map(x => h('tr', h('td.mono', x.name), h('td.mono', x.mac || '—'), h('td.mono', x.ip || '—'),
        h('td', x.lac ? h('button.btn.sm.ghost', { onclick: () => runAction({ action: 'dhcp.host_remove', title: `${t('inf.nfs_remove')}: ${x.name}`, iconName: 'x', fixed: { name: x.name } }).then(dhcp) }, '×') : h('span.tiny.muted', t('inf.nfs_manual')))))))) : h('div.muted.small', '—'),
      sourceLine(d._source)),
      { iconName: 'network', actions: [h('button.btn.sm.primary', { onclick: () => setSubnet() }, icon('plus', 'sm'), t('inf.dhcp_add')),
        h('button.btn.sm', { onclick: () => runAction({ action: 'dhcp.host_set', title: t('inf.dhcp_host_add'), iconName: 'plus', values: { name: '', mac: '', ip: '' },
          fields: [{ name: 'name', label: t('inf.dhcp_host_name'), required: true }, { name: 'mac', label: 'MAC', required: true }, { name: 'ip', label: 'fixed-address', required: true }] }).then(dhcp) }, icon('plus', 'sm'), t('inf.dhcp_host_add'))] }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function httpBox(url = 'http://127.0.0.1/', host = '') {
    const u = h('input.input', { value: url, style: { width: '260px' } }), hh = h('input.input', { value: host, placeholder: 'Host header', style: { width: '160px' } });
    const out = h('div');
    const go = async () => { clear(out, loading()); const r = await api.get('/api/infra/http', { url: u.value.trim(), host: hh.value.trim() });
      clear(out, h('div.row', { style: { gap: '8px', flexWrap: 'wrap', alignItems: 'center' } },
        h('span.badge', { class: !r.ok ? 'err' : r.code < 400 ? 'ok' : 'warn' }, r.ok ? `HTTP ${r.code}` : t('inf.http_fail')),
        r.ok ? h('span.mono.small', `${r.seconds}s · ${r.connected} · ${r.server || ''}`) : h('span.mono.small', r.error), sourceLine(r._source))); };
    return h('div.stack', { style: { gap: '6px' } }, h('div.vol-h', t('inf.http')),
      h('div.row', { style: { gap: '8px', flexWrap: 'wrap', alignItems: 'center' } }, h('span.mono.small', 'curl'), u, hh, h('button.btn.sm.primary', { onclick: go }, t('inf.dns_ask'))), out);
  }

  async function nginx() {
    clear(sshBox, loading());
    const d = await api.get('/api/infra/nginx');
    const site = (e = {}) => runAction({ action: 'web.site_set', title: t('inf.ngx_add'), iconName: 'server',
      values: { name: e.name || 'test', port: e.port || 8081, server_names: e.server_names || ['_'], mode: e.mode || 'proxy', root: e.root || '', upstream: e.upstream || 'http://127.0.0.1:8080', tls: 'off' },
      fields: [{ name: 'name', label: t('inf.ngx_name'), required: true }, { name: 'port', label: 'listen', type: 'number' }, { name: 'server_names', label: 'server_name', type: 'list' },
        { name: 'mode', label: t('inf.ngx_mode'), type: 'select', options: [{ value: 'proxy', label: 'reverse proxy (proxy_pass)' }, { value: 'static', label: 'static (root)' }] },
        { name: 'tls', label: 'HTTPS', type: 'select', options: [{ value: 'off', label: t('inf.ngx_tls_off') }, { value: 'self-signed', label: t('inf.ngx_tls_self') }], help: t('inf.ngx_tls_help') },
        { name: 'upstream', label: 'proxy_pass', full: true }, { name: 'root', label: 'root', full: true }] }).then(nginx);
    const lacName = f => (f.match(/\/lac-([a-z0-9-]+)$/) || [])[1];
    const row = sv => { const nm = lacName(sv.file);
      return h('div.vol-raid', h('div.row', { style: { gap: '8px', alignItems: 'center', flexWrap: 'wrap' } }, icon('server'),
          h('b.mono', sv.server_name.join(' ') || '_'), sv.listen.map(l => h('span.badge', l)), h('span.mono.tiny.muted', sv.file), nm ? h('span.badge.info', 'LAC') : h('span.tiny.muted', t('inf.nfs_manual')),
          h('div', { style: { flex: 1 } }), nm ? h('button.btn.sm.danger', { onclick: () => runAction({ action: 'web.site_remove', title: `${t('inf.nfs_remove')}: lac-${nm}`, iconName: 'x', fixed: { name: nm } }).then(nginx) }, t('inf.nfs_remove')) : null),
        h('div.infra-chain', { style: { marginTop: '8px' } },
          h('div.infra-step', h('div.tiny.muted', t('inf.ngx_client')), h('div.mono.small', `:${(sv.listen[0] || '80').replace(/^.*:/, '').split(' ')[0]}`)),
          h('div.infra-arrow', '→'),
          h('div.infra-step', h('div.tiny.muted', 'nginx'), h('div.mono.small', sv.server_name.join(' ') || '_')),
          h('div.infra-arrow', '→'),
          h('div.infra-step', h('div.tiny.muted', sv.proxy_pass.length ? 'proxy_pass (WAS)' : 'root'), sv.proxy_pass.length ? sv.proxy_pass.map(p => h('div.mono.small', p)) : h('div.mono.small', sv.root || '—')))); };
    clear(sshBox, card(t('inf.ngx'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.ngx_desc')),
      d.error ? h('div.guard.deny', icon('alert'), h('div', `${d.error.status}: ${d.error.message || ''}`)) : null,
      d.check ? h('div.row', { style: { gap: '8px' } }, h('span.badge', { class: d.check.ok ? 'ok' : 'err' }, d.check.ok ? 'nginx -t OK' : 'nginx -t ✗'), d.check.ok ? null : h('pre.mono.small', d.check.output)) : null,
      d.servers.length ? d.servers.map(row) : h('div.muted.small', '—'),
      h('div.tiny.muted', `sites-available: ${d.available.join(', ') || '—'} · sites-enabled: ${d.enabled.join(', ') || '—'}`),
      httpBox(), sourceLine(d._source)),
      { iconName: 'server', actions: [h('button.btn.sm.primary', { onclick: () => site() }, icon('plus', 'sm'), t('inf.ngx_add'))] }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function apache() {
    clear(sshBox, loading());
    const d = await api.get('/api/infra/apache');
    const site = () => runAction({ action: 'apache.site_set', title: t('inf.ap_add'), iconName: 'server',
      values: { name: 'test', port: 8083, server_names: ['_'], mode: 'proxy', root: '', upstream: 'http://127.0.0.1:8080' },
      fields: [{ name: 'name', label: t('inf.ngx_name'), required: true }, { name: 'port', label: 'Listen / <VirtualHost *:port>', type: 'number' },
        { name: 'server_names', label: 'ServerName / ServerAlias', type: 'list' },
        { name: 'mode', label: t('inf.ngx_mode'), type: 'select', options: [{ value: 'proxy', label: 'reverse proxy (ProxyPass)' }, { value: 'static', label: 'static (DocumentRoot)' }] },
        { name: 'upstream', label: 'ProxyPass', full: true }, { name: 'root', label: 'DocumentRoot', full: true }] }).then(apache);
    const lacName = f => (f.match(/\/lac-([a-z0-9-]+)\.conf$/) || [])[1];
    const row = v => { const nm = v.lac && lacName(v.file);
      return h('div.vol-raid', h('div.row', { style: { gap: '8px', alignItems: 'center', flexWrap: 'wrap' } }, icon('server'),
          h('b.mono', [v.name, ...v.aliases].join(' ')), h('span.badge', v.addr), h('span.mono.tiny.muted', `${v.file}:${v.line}`), nm ? h('span.badge.info', 'LAC') : h('span.tiny.muted', t('inf.nfs_manual')),
          h('div', { style: { flex: 1 } }), nm ? h('button.btn.sm.danger', { onclick: () => runAction({ action: 'apache.site_remove', title: `${t('inf.nfs_remove')}: lac-${nm}`, iconName: 'x', fixed: { name: nm } }).then(apache) }, t('inf.nfs_remove')) : null),
        h('div.infra-chain', { style: { marginTop: '8px' } },
          h('div.infra-step', h('div.tiny.muted', t('inf.ngx_client')), h('div.mono.small', `:${v.addr.split(':').pop()}`)),
          h('div.infra-arrow', '→'),
          h('div.infra-step', h('div.tiny.muted', 'apache2'), h('div.mono.small', v.name)),
          h('div.infra-arrow', '→'),
          h('div.infra-step', h('div.tiny.muted', v.proxy.length ? 'ProxyPass (WAS)' : 'DocumentRoot'), v.proxy.length ? v.proxy.map(p => h('div.mono.small', p)) : h('div.mono.small', v.root || '—')))); };
    clear(sshBox, card(t('inf.ap'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.ap_desc')),
      d.error ? h('div.guard.deny', icon('alert'), h('div', `${d.error.status}: ${d.error.message || ''}`)) : null,
      d.check ? h('div.row', { style: { gap: '8px' } }, h('span.badge', { class: d.check.ok ? 'ok' : 'err' }, d.check.ok ? 'apache2ctl -S OK' : 'apache2ctl -S ✗'), d.check.ok ? null : h('pre.mono.small', d.check.output)) : null,
      d.vhosts.length ? d.vhosts.map(row) : h('div.muted.small', '—'),
      h('div.tiny.muted', `sites-available: ${d.available.join(', ') || '—'} · sites-enabled: ${d.enabled.join(', ') || '—'}`),
      httpBox(), sourceLine(d._source)),
      { iconName: 'server', actions: d.installed ? [h('button.btn.sm.primary', { onclick: site }, icon('plus', 'sm'), t('inf.ap_add'))] : null }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function mariadb() {
    const SYS_DB = new Set(['mysql', 'information_schema', 'performance_schema', 'sys']), SYS_USER = new Set(['root', 'mariadb.sys', 'mysql', 'debian-sys-maint']);
    const run = (action, title, o) => runAction({ action, title, iconName: 'database', ...o }).then(mariadb);
    clear(sshBox, loading());
    const d = await api.get('/api/infra/mariadb');
    const v = d.variables || {}, st = d.status || {};
    const galera = v.wsrep_on === 'ON';
    clear(sshBox, card(t('inf.mdb'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.mdb_desc')),
      d.error ? h('div.guard.deny', icon('alert'), h('div', `${d.error.status}: ${d.error.message || ''}`)) : null,
      d.version ? h('div.row', { style: { gap: '8px', flexWrap: 'wrap' } }, h('span.badge.ok', d.version), h('span.mono.small', `bind ${v.bind_address || '?'}:${v.port || '?'}`),
        h('span.muted.small', `uptime ${st.Uptime || '?'} s · ${st.Threads_connected || 0} ${t('inf.mdb_conns')}`)) : null,
      galera ? h('div.vol-raid', h('div.row', { style: { gap: '8px', flexWrap: 'wrap', alignItems: 'center' } }, h('b', 'Galera'), h('span.mono.small', v.wsrep_cluster_name || ''),
          h('span.badge', { class: st.wsrep_cluster_status === 'Primary' ? 'ok' : 'err' }, st.wsrep_cluster_status || '?'), h('span.badge', { class: st.wsrep_ready === 'ON' ? 'ok' : 'warn' }, `ready ${st.wsrep_ready || '?'}`),
          h('span.badge', `${t('inf.mdb_nodes')} ${st.wsrep_cluster_size || '?'}`), h('span.badge', st.wsrep_local_state_comment || '?')),
        h('div.tiny.muted.mono', `wsrep_cluster_address ${v.wsrep_cluster_address || ''} · incoming ${st.wsrep_incoming_addresses || ''}`)) : v.wsrep_on ? h('div.small.muted', 'Galera (wsrep) off') : null,
      d.databases ? h('div', h('div.vol-h', t('inf.mdb_dbs')), h('div.row', { style: { gap: '6px', flexWrap: 'wrap' } }, d.databases.map(x => SYS_DB.has(x)
        ? h('span.badge', h('span.mono', x)) : h('span.badge', h('span.mono', x), h('button.btn.ghost.icon.sm', { title: t('inf.nfs_remove'), onclick: () => run('db.mariadb_db_drop', `${t('inf.nfs_remove')}: ${x}`, { fixed: { database: x } }) }, icon('x', 'sm')))))) : null,
      d.users ? h('div', h('div.vol-h', t('inf.mdb_users')), h('div.row', { style: { gap: '6px', flexWrap: 'wrap' } }, d.users.map(u => SYS_USER.has(u.user)
        ? h('span.badge', h('span.mono', `'${u.user}'@'${u.host}'`))
        : h('span.badge', h('span.mono', `'${u.user}'@'${u.host}'`), h('button.btn.ghost.icon.sm', { title: t('inf.nfs_remove'), onclick: () => run('db.mariadb_user_drop', `${t('inf.nfs_remove')}: '${u.user}'@'${u.host}'`, { fixed: { user: u.user, host: u.host } }) }, icon('x', 'sm')))))) : null,
      d.grants ? h('div', h('div.vol-h', t('inf.mdb_grants')), d.grants.length ? h('div.stack', { style: { gap: '4px' } }, d.grants.map(g => h('div.row', { style: { gap: '8px', alignItems: 'center', flexWrap: 'wrap' } },
          h('span.mono.small', `'${g.user}'@'${g.host}'`), h('span.infra-arrow', '→'), h('span.badge', h('span.mono', g.db)), h('span.badge', { class: g.level === 'all' ? 'warn' : 'info' }, g.level),
          h('button.btn.ghost.sm', { onclick: () => run('db.mariadb_revoke', `REVOKE: ${g.db}`, { fixed: { user: g.user, host: g.host, database: g.db } }) }, t('inf.mdb_revoke')))))
        : h('div.muted.small', '—')) : null,
      sourceLine(d._source)), { iconName: 'database', actions: d.version ? [
        h('button.btn.sm', { onclick: () => run('db.mariadb_db_create', t('inf.mdb_db_add'), { values: { database: 'lac_test_app' }, fields: [{ name: 'database', label: t('inf.mdb_dbs'), required: true }] }) }, icon('plus', 'sm'), t('inf.mdb_db_add')),
        h('button.btn.sm', { onclick: () => run('db.mariadb_user_set', t('inf.mdb_user_add'), { values: { user: 'lac_test_app', host: 'localhost' }, fields: [{ name: 'user', label: t('inf.mdb_user'), required: true },
          { name: 'host', label: t('inf.mdb_host'), help: t('inf.mdb_host_help'), full: true }, { name: 'password', label: t('password'), type: 'password', required: true }] }) }, icon('plus', 'sm'), t('inf.mdb_user_add')),
        h('button.btn.sm.primary', { onclick: () => run('db.mariadb_grant', t('inf.mdb_grant'), { values: { host: 'localhost', privileges: 'readwrite' }, fields: [{ name: 'user', label: t('inf.mdb_user'), required: true },
          { name: 'host', label: t('inf.mdb_host') }, { name: 'database', label: t('inf.mdb_dbs'), required: true },
          { name: 'privileges', label: t('inf.mdb_privs'), type: 'select', options: [{ value: 'readwrite', label: 'SELECT, INSERT, UPDATE, DELETE' }, { value: 'read', label: 'SELECT' }, { value: 'all', label: 'ALL PRIVILEGES' }] }] }) }, t('inf.mdb_grant'))] : null }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function tomcat() {
    clear(sshBox, loading());
    const d = await api.get('/api/infra/tomcat');
    const run = (action, title, o) => runAction({ action, title, iconName: 'server', ...o }).then(tomcat);
    const path = n => `/${n === 'ROOT' ? '' : n + '/'}`;
    clear(sshBox, card(t('inf.tc'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.tc_desc')),
      !d.installed ? h('div.muted.small', t('inf.tc_none'))
        : h('div.row', { style: { gap: '8px', alignItems: 'center' } }, h('span.small', 'tomcat9.service'), h('span.badge', { class: d.active === 'active' ? 'ok' : 'err' }, d.active || '—')),
      d.webapps.length ? h('table.acl', h('tbody', d.webapps.map(w => h('tr',
        h('td.mono', path(w.name)),
        h('td', w.war ? h('span.badge', h('span.mono', `${w.name}.war`)) : null, ' ', w.unpacked ? h('span.badge.ok', t('inf.tc_unpacked')) : h('span.badge.warn', t('inf.tc_pending'))),
        h('td', { style: { textAlign: 'right' } }, w.war ? h('button.btn.ghost.sm', { onclick: () => run('tomcat.undeploy', `${t('inf.tc_undeploy')}: ${path(w.name)}`, { fixed: { app: w.name } }) }, t('inf.tc_undeploy')) : null)))))
        : h('span.muted.small', '—'),
      httpBox('http://127.0.0.1:8080/'), sourceLine(d._source)), { iconName: 'server', actions: d.installed ? [
        h('button.btn.sm.primary', { onclick: () => run('tomcat.deploy', t('inf.tc_deploy'), { fields: [{ name: 'war', label: t('inf.tc_war'), required: true, full: true, help: t('inf.tc_war_help') },
          { name: 'app', label: t('inf.tc_app'), required: true, help: t('inf.tc_app_help') }] }) }, icon('plus', 'sm'), t('inf.tc_deploy'))] : null }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function ssh(user) {
    clear(sshBox, loading());
    const d = await api.get('/api/infra/ssh', user ? { user } : {});
    const userIn = h('input.input', { value: user, placeholder: 'username', style: { width: '160px' } });
    const eff = d.effective || {};
    const lacSet = d.lac_settings || {}, choices = d.setting_choices || {};
    const byLower = Object.fromEntries(Object.keys(choices).map(k => [k.toLowerCase(), k]));
    const setForm = key => runAction({ action: 'ssh.setting_set', title: t('inf.ssh_set'), iconName: 'key', values: { key: key || 'PasswordAuthentication', value: '' },
      fields: [{ name: 'key', label: t('inf.ssh_key'), type: 'select', options: Object.keys(choices).map(k => ({ value: k, label: k })) },
        { name: 'value', label: t('inf.ssh_value'), required: true, help: t('inf.ssh_value_help', { v: Object.entries(choices).map(([k, c]) => `${k}: ${c.join(c.length === 2 && /^\d+$/.test(c[0]) ? '–' : ' / ')}`).join(' · ') }) }] }).then(() => ssh(userIn.value.trim()));
    const rows = Object.entries(eff).map(([k, v]) => { const key = byLower[k];
      return h('tr', h('td.mono', k), h('td', h('div.row', { style: { gap: '6px', alignItems: 'center', flexWrap: 'wrap' } },
        h('span.mono', { style: { flex: '1 1 auto' } }, Array.isArray(v) ? v.join(', ') : v), key && lacSet[key] ? h('span.badge.info', `LAC: ${lacSet[key]}`) : null,
          key ? h('button.btn.ghost.sm', { onclick: () => setForm(key) }, t('inf.ssh_change')) : null,
          key && lacSet[key] ? h('button.btn.ghost.sm', { onclick: () => runAction({ action: 'ssh.setting_reset', title: `${t('inf.ssh_reset')}: ${key}`, iconName: 'key', fixed: { key } }).then(() => ssh(userIn.value.trim())) }, t('inf.ssh_reset')) : null))); });
    const chroot = p => { const probs = (d.chroot || {})[p]; if (!probs) return null;
      return probs.length ? h('div.guard.deny', icon('alert'), h('div', probs.map(x => h('div.mono.small', x)))) : h('span.badge.ok', t('inf.chroot_ok')); };
    clear(sshBox, card(t('inf.ssh'), h('div.stack', { style: { gap: '10px' } },
      h('p.small.muted', t('inf.ssh_desc')),
      d.error ? h('div.guard.deny', icon('alert'), h('div', `${d.error.status}: ${d.error.message || ''}`)) : null,
      h('div.row', { style: { gap: '8px', alignItems: 'center' } }, h('span.small', t('inf.ssh_user')), userIn, h('button.btn.sm', { onclick: () => ssh(userIn.value.trim()) }, t('inf.show')),
        h('span.badge', { class: d.sftp ? 'ok' : '' }, t(d.sftp ? 'inf.sftp_on' : 'inf.sftp_off'))),
      h('table.acl', h('tbody', rows)),
      eff.chrootdirectory && eff.chrootdirectory !== 'none' ? h('div.row', { style: { gap: '8px' } }, h('span.mono.small', `ChrootDirectory ${eff.chrootdirectory}`), chroot(eff.chrootdirectory)) : null,
      h('div.row', { style: { gap: '8px', alignItems: 'center' } }, h('div.vol-h', t('inf.match')), h('div', { style: { flex: 1 } }),
        h('button.btn.sm.primary', { onclick: () => runAction({ action: 'ssh.sftp_jail_set', title: t('inf.sftp_set'), iconName: 'key',
          values: { group: 'sftpusers', chroot: '/srv/sftp/%u' }, fields: [{ name: 'group', label: t('inf.sftp_group'), required: true },
            { name: 'chroot', label: 'ChrootDirectory', full: true, help: t('inf.sftp_chroot_help') }] }).then(() => ssh(userIn.value.trim())) }, icon('plus', 'sm'), t('inf.sftp_set'))),
      d.match.length ? d.match.map(b => h('div.vol-raid', h('div.row', { style: { gap: '8px', alignItems: 'center' } }, h('div.mono.small', h('b', 'Match '), b.criteria),
          (() => { const g = (b.criteria.match(/^Group (\S+)$/) || [])[1]; return g && (d.lac || {})[g] ? [h('span.badge.info', 'LAC'), h('div', { style: { flex: 1 } }),
            h('button.btn.sm.danger', { onclick: () => runAction({ action: 'ssh.sftp_jail_remove', title: `${t('inf.nfs_remove')}: Match Group ${g}`, iconName: 'x', fixed: { group: g } }).then(() => ssh(userIn.value.trim())) }, t('inf.nfs_remove'))] : null; })()),
        Object.entries(b.settings).map(([k, v]) => h('div.row', { style: { gap: '8px' } }, h('span.mono.small', `  ${k} ${v}`), k === 'ChrootDirectory' ? chroot(v) : null)))) : h('div.muted.small', t('inf.no_match')),
      h('div.tiny.muted', t('inf.files'), ': ', d.files.join(', ')), sourceLine(d._source)), { iconName: 'key' }));
    sshBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  await load();
  return { refresh: load };
}
