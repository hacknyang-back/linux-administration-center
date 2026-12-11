# Reference mapping — official documentation ↔ LAC implementation

Purpose: tie every LAC management area to the official behaviour of the underlying Linux tool, list what LAC really
implements, what is missing or was wrong, and how it is verified on a real Ubuntu 22.04 machine. The documentation is a
means to build and check real features; it is not the product.

**Source rule.** Only URLs that were actually fetched and read (2026-12-09) are listed. Where a fact was *not* in the
fetched page it is marked **NSF** ("not stated in fetched source") instead of being assumed. Several sources describe a
newer release than jammy (Ubuntu Server docs = current release, docs.ansible.com `latest`, samba.org `current`,
mariadb.com/kb, freedesktop `latest`); where 22.04 differs it is noted. URLs that failed to load are listed at the end.

Legend for the matrix: ✅ verified on a real Ubuntu VM · 🧪 automated test only · ⬜ not implemented · — not applicable.
"CLI→GUI" = an object created directly on the command line shows up in LAC after refresh. "Fail/recover" = a failure
state and its recovery are shown and can be handled.

## Feature verification matrix

| Area | Read (local / remote) | Change (local / remote) | CLI→GUI | Visualization | Fail / recover | Notes |
|---|---|---|---|---|---|---|
| Users / groups | ✅ / ✅ DB-01 | ✅ / ✅ DB-01 (Ansible user/group) | ✅ (live getent read) | table + membership | permission shortage ✅ | remote passwords via a 0600 file (never argv) ✅ DB-01 |
| Files & permissions | ✅ / ✅ | ✅ chmod/chown/chgrp/mkdir/touch/rename/delete, local + DB-01 | ✅ | explorer + rwx | — | recursive chown/chgrp/chmod remote ✅ DB-01 (find checks the whole tree) |
| **ACL (setfacl/getfacl)** | ✅ / ✅ | set/remove/clear, default ACL ✅ DB-01 | ✅ CLI setfacl discovered | entry table with effective (mask) | access granted/limited/revoked checked as the user ✅ | local run pending helper reinstall |
| Processes & ports | ✅ / ✅ | kill ✅ / ✅ | ✅ | — | — | |
| Services (systemd) | ✅ / ✅ | ✅ / ✅ start/stop/restart/enable/disable | ✅ | — | failed state shown | |
| Logs (journal) | ✅ / ✅ | — | ✅ | — | — | |
| Packages (apt) | ✅ / ✅ | ✅ / ✅ install/remove/update | ✅ | — | unknown package → failed ✅ | upgrade remote ✅ DB-01 (held kept back) |
| Scheduler (cron) | ✅ / ✅ | ✅ / ✅ | ✅ | next-run preview | — | |
| Network (nmcli) | ✅ / ✅ | ✅ (dummy) / ✅ DB-01 dummy with on-target rollback | ✅ | — | auto-rollback ✅ | real interface change deliberately not tested |
| Firewall (ufw/nft) | ✅ / ✅ | ✅ / ✅ with on-target rollback | ✅ | — | SSH cut → self-recovery ✅ | |
| Storage (lsblk/mount/loop/mkfs) | ✅ / ✅ | ✅ / ✅ | ✅ | device tree | deny on mounted/OS disk ✅ | |
| **RAID (mdadm)** | ✅ local / ✅ DB-01 | create/fail/remove/add/stop/zero ✅ local + DB-01 | ✅ CLI-made md90 discovered | members + state + rebuild progress | fail → degraded → remove → add → rebuild ✅ | mdadm.conf ARRAY line ✅ DB-01 (reboot not tested); --replace + RAID 1 grow ✅ DB-01 |
| **LVM** | ✅ local / ✅ DB-01 | pv/vg/lv create, lvextend --resizefs, lv/vg/pv remove ✅ local + DB-01 | ✅ CLI-made LV discovered | PV → VG → LV → fs/mount chain | mounted LV removal refused ✅ | lvreduce not offered (data loss risk); snapshot + merge ✅ DB-01 |
| Encryption (LUKS) | ✅ / ✅ DB-01 | format/open/close local + DB-01 (passphrase via 0600 key file) | ✅ | — | wrong passphrase ✅ | GPG file encryption remote ✅ DB-01 (passphrase via 0600 file) |
| Compression / backup / integrity | ✅ local / ✅ DB-01 | ✅ local / ✅ DB-01 | — | — | zip-slip refused ✅ | encrypted zip / 7z remote refused |
| Topology (WEB→WAS→DB) | ✅ | — | — | configured vs tested links | refused port shown red ✅ | TCP + application answer (HTTP status, MariaDB greeting) |
| Quota | 🧪 local / ✅ DB-01 | enable/set/disable ✅ DB-01 | ✅ CLI setquota discovered | per-user/group usage bars, grace | soft → grace → hard stop → raise ✅ | ext4 only (xfs needs mount-time options) |
| SSH server / SFTP | ✅ sshd -T, Match, chroot check / ✅ DB-01 | SFTP chroot per group; global settings via sshd_config.d/10-lac.conf + `sshd -t` ✅ DB-01 | ✅ CLI drop-in discovered | package → unit → PID → port; Match/chroot | bad chroot mode → real login failure → fixed ✅ | |
| NFS | ✅ exports files + `exportfs -v` + 2049 peers + client mounts | ✅ export add/change/remove (managed block), client mount | ✅ CLI export discovered | export → clients(options) → connected | ro switch → client write fails ✅ | second machine as client: not yet |
| Samba | ✅ testparm -s, pdbedit -L, smbstatus -S | ✅ share add/change/remove, user add (local) / remove | ✅ hand-written share discovered | UNC → valid users → dir → open sessions | read-only → upload denied; user removed → login denied ✅ | remote Samba password ✅ DB-01; Windows client: not yet |
| DNS (BIND9) | ✅ named-checkconf -p, named-checkzone -D, dig | ✅ zone add/remove, record add/remove (serial, rndc reload) | ✅ hand-written zone + its records | zone → records; dig answer | broken zone file → change refused, file untouched, server keeps answering ✅ | secondary/DNSSEC: not yet |
| NTP (timesyncd / chrony) | ✅ timedatectl, chronyc -N sources / tracking | ✅ chrony sources, allow (serve), set-ntp (CanNTP) | ✅ hand-written source | upstream → this server → clients | allow removed → real NTP request unanswered ✅ | |
| DHCP (isc-dhcp-server) | ✅ dhcpd.conf, INTERFACESv4, dhcpd -t, dhcpd.leases | ✅ serve subnet on an interface, reservations | ✅ hand-written conf parsed | pool (usage) → options → active leases | broken conf → change refused; real client lease + reservation ✅ | |
| Nginx / Tomcat / MariaDB (+ Apache status) | ✅ nginx -T servers, webapps, MariaDB status + Galera | ✅ nginx sites (static / proxy) with undo; service start/stop | ✅ hand site from nginx -T | client → nginx → proxy_pass (WAS) / root; HTTP check | WAS stopped → 502 → recovered; nginx -t failure undone ✅ | Apache vhosts, Tomcat .war deploy, MariaDB db/user/grant ✅ DB-01 |

## A. Areas already implemented

### Accounts — shadow (useradd, usermod, userdel, groupadd, groupmod, gpasswd, passwd)
Sources: <https://manpages.ubuntu.com/manpages/jammy/man8/useradd.8.html>,
<https://manpages.ubuntu.com/manpages/jammy/man8/userdel.8.html>, <https://manpages.ubuntu.com/manpages/jammy/man1/gpasswd.1.html>,
<https://man7.org/linux/man-pages/man8/usermod.8.html>, <https://man7.org/linux/man-pages/man8/groupadd.8.html>,
<https://man7.org/linux/man-pages/man8/groupmod.8.html>, <https://man7.org/linux/man-pages/man1/passwd.1.html>
- Facts used: `useradd -m` creates home (`-d` alone does not); `-p` discouraged (visible in process list) → LAC sets
  passwords via `chpasswd` stdin locally and refuses remote passwords. `usermod -G` replaces, `-aG` appends. `userdel`
  exit 8 = user logged in / has processes (seen on DB-01 with ControlMaster sessions). `groupmod -g` does not re-own
  files. `passwd -S` 7 fields (L/NP/P) → LAC lock status.
- Ansible: <https://docs.ansible.com/ansible/latest/collections/ansible/builtin/user_module.html>,
  <https://docs.ansible.com/ansible/latest/collections/ansible/builtin/group_module.html> — `password` must be a hash,
  `password_lock`, `remove` with `state=absent`. (`append` default changes in 2.21; LAC uses 2.17 and passes it explicitly.)
- Verification: `getent passwd|group`, `passwd -S` (via helper / `sudo -n`).

### Permissions — GNU coreutils chmod / chown / chgrp
Sources: <https://man7.org/linux/man-pages/man1/chmod.1.html>, <https://man7.org/linux/man-pages/man1/chown.1.html>,
<https://www.gnu.org/software/coreutils/manual/html_node/chgrp-invocation.html>,
<https://docs.ansible.com/ansible/latest/collections/ansible/builtin/file_module.html>
- Facts: `--no-preserve-root` is the default (LAC guards `/` and critical paths itself); directories keep setuid/setgid
  unless cleared explicitly; chmod ignores symlinks. Ansible `file`: quote octal modes, `recurse` only for directories.
- Verification: `stat -c '%a %U %G'`.

### Services and logs — systemd
Sources: <https://www.freedesktop.org/software/systemd/man/latest/systemctl.html>,
<https://www.freedesktop.org/software/systemd/man/latest/journalctl.html>,
<https://docs.ansible.com/ansible/latest/collections/ansible/builtin/systemd_service_module.html>
- Facts: `reload` = service re-reads its config (not unit files); `daemon-reload` for unit files; `is-enabled` exit codes;
  journal readable by root and `systemd-journal`/`adm`. Ansible: `started`/`stopped` idempotent, `restarted` always acts.
- Verification: `systemctl is-active` / `is-enabled`.

### Scheduler — cron (Debian Vixie cron)
Sources: <https://manpages.ubuntu.com/manpages/jammy/man1/crontab.1.html>, <https://manpages.ubuntu.com/manpages/jammy/man5/crontab.5.html>
(the man7.org pages are cronie and do not match Ubuntu)
- Facts: `crontab -` reads stdin, `-r` removes; `/etc/cron.allow` wins over `cron.deny`; `%` becomes newline;
  day-of-month and day-of-week restricted together = OR. LAC: empty crontab is written as `crontab -r` (an empty stdin
  through Ansible hung `crontab -` on DB-01).
- Verification: `crontab -l [-u USER]`.

### Network — NetworkManager nmcli
Source: <https://networkmanager.dev/docs/api/latest/nmcli.html>
- Facts: `connection up` default timeout 90 s; exit codes 3 timeout, 4 activation failed, 10 not found.
- Verification: `nmcli -g … connection show`, `ip -4 addr`.

### Firewall — ufw, nftables
Sources: <https://manpages.ubuntu.com/manpages/jammy/man8/ufw.8.html>, <https://manpages.ubuntu.com/manpages/jammy/man8/nft.8.html>
- Facts: `ufw enable` can drop SSH — add the SSH rule first (LAC: management-port guard + on-target rollback,
  verified on DB-01); `--dry-run` exists; nft `-a` handles, `-c` check, `flush ruleset` accepts everything.
- Verification: `ufw status`, `ufw show added`, `nft -a list table`.

### Storage — util-linux (lsblk, findmnt, losetup, mkfs), LUKS
Sources: <https://man7.org/linux/man-pages/man8/lsblk.8.html>, <https://man7.org/linux/man-pages/man8/findmnt.8.html>,
<https://man7.org/linux/man-pages/man8/losetup.8.html>, <https://man7.org/linux/man-pages/man8/mkfs.8.html>,
<https://man7.org/linux/man-pages/man8/cryptsetup.8.html>
- Facts: `findmnt --verify` checks fstab (candidate for an fstab feature); `mkfs` front-end deprecated → LAC calls
  `mkfs.<type>`; cryptsetup exit 2 = bad passphrase; LUKS header backup is the only recovery for a damaged header (not
  yet offered by LAC).
- Verification: `lsblk -J`, `findmnt`, `losetup -j`, `blkid -o export`.

### Packages — apt
Source: <https://manpages.ubuntu.com/manpages/jammy/man8/apt.8.html>,
<https://docs.ansible.com/ansible/latest/collections/ansible/builtin/apt_module.html>
- Facts: `apt` CLI is not stable for scripts → LAC uses `apt-get`/`dpkg-query`; exit 100 on error.

### Remote execution — Ansible command module
Source: <https://docs.ansible.com/ansible/latest/collections/ansible/builtin/command_module.html>
- Facts: `argv` list, no shell; `stdin` + `stdin_add_newline`. LAC: the command module is used for argv steps that have
  no dedicated module (mdadm, LVM, nmcli, ufw, crontab). LAC labels these as "Ansible command module", the matching CLI
  separately.

## B. Areas added or still missing

### Software RAID — mdadm, /proc/mdstat  (added 2026-12-09)
Sources: <https://manpages.ubuntu.com/manpages/jammy/man8/mdadm.8.html>, <https://docs.kernel.org/admin-guide/md.html>,
<https://archive.kernel.org/oldwiki/raid.wiki.kernel.org/index.php/Mdstat.html>
- Structure: md driver assembles member devices (superblock 1.2) into `/dev/mdN`; `/proc/mdstat` shows `[n/m]`
  (wanted/in use), `[UU_]` (`_` = missing), `(F)` failed, recovery line with % / ETA / speed.
- LAC: `raid.create` (`--create … --metadata=1.2 --run`), `raid.fail`/`remove`/`add` (`--manage`), `raid.stop`,
  `raid.zero_superblock`, read `raid.detail` (`--detail`). Parser for `/proc/mdstat` incl. `(auto-read-only)`.
  Guards: member must exist, not mounted, not on the OS disk, not already a RAID/LVM member; create/stop/zero need retype.
- Implemented 2026-12-10: ARRAY line in `/etc/mdadm/mdadm.conf` (+ initramfs) via raid.persist/unpersist. `--replace` and RAID 1 `--grow --raid-devices` implemented 2026-12-10 (DB-01 18/18). Not implemented: RAID 5/6/10 reshape, monitoring.
- Verified on DB-01 (scripts/verify_volumes.py): CLI-made RAID1 discovered; fail → degraded `[2/1] [U_]` shown →
  remove → add → recovery % shown → healthy `[2/2] [UU]`; OS disk refused; member re-add refused.

### LVM2  (added 2026-12-09)
Sources: <https://manpages.ubuntu.com/manpages/jammy/man8/lvm.8.html>, <https://manpages.ubuntu.com/manpages/jammy/man8/lvcreate.8.html>,
<https://manpages.ubuntu.com/manpages/jammy/man8/lvextend.8.html>, <https://manpages.ubuntu.com/manpages/jammy/man8/pvs.8.html>,
<https://manpages.ubuntu.com/manpages/jammy/man8/vgcfgrestore.8.html>
- Structure: PV (label on a block device) → VG (pool) → LV (`/dev/VG/LV`, device-mapper `/dev/mapper/VG-LV` with `-`
  doubled) → filesystem. `--reportformat json --units b --nosuffix` for machine reading. `lvextend -r` grows the fs.
- LAC: `lvm.read` (pvs/vgs/lvs JSON as root), `pv_create`, `vg_create`, `lv_create`, `lv_extend [--resizefs]`,
  `lv_remove`, `vg_remove`, `pv_remove`. Bug found on DB-01 and fixed: the "mounted LV" guard looked up `/dev/VG/LV`,
  which lsblk never lists — it now uses the device-mapper path.
- Not implemented: `lvreduce`/`lvresize` shrink (data loss), snapshots, thin pools, `vgcfgrestore` recovery.
- Verified on DB-01: RAID1 → PV → VG → LV → ext4 → mount; online `lvextend +24M --resizefs` (df 35 MB → 60 MB, file intact);
  CLI-made LV discovered; mounted LV removal refused.

### Quota (added 2026-12-09)
Sources: <https://manpages.ubuntu.com/manpages/jammy/man8/quotacheck.8.html>, <https://manpages.ubuntu.com/manpages/jammy/man8/quotaon.8.html>,
<https://manpages.ubuntu.com/manpages/jammy/man8/repquota.8.html>, <https://manpages.ubuntu.com/manpages/jammy/man8/setquota.8.html>
- Package `quota`. Read: `repquota -a -u -g -s`, `quotaon -p`. Change: `setquota -u NAME bsoft bhard isoft ihard FS`
  (1 KiB blocks). quotacheck must run with quotas off. fstab `usrquota`/`grpquota` and the ext4 quota feature: NSF.
- LAC: `quota.read|enable|disable|set`. Facts used: setquota blocks in 1 KiB with K/M/G/T; quotacheck with quotas off
  (`-m` = no read-only remount); repquota `-O csv -p` (grace = epoch). Found on DB-01: `quotaon -p` exit status is the number
  of quota types that are on (not in the fetched man page text) — treated as normal.

### OpenSSH server / SFTP (missing beyond the generic service)
Sources: <https://manpages.ubuntu.com/manpages/jammy/man8/sshd.8.html>, <https://manpages.ubuntu.com/manpages/jammy/man5/sshd_config.5.html>,
<https://ubuntu.com/server/docs/how-to/security/openssh-server/>
- Package `openssh-server`, unit `ssh.service`. Read: `sshd -T` (effective config), `sshd -T -C user=…` (Match result),
  `sshd -t` (syntax + host keys). First obtained value wins (drop-ins in `sshd_config.d` override). ChrootDirectory path
  must be root-owned and not group/other-writable; `ForceCommand internal-sftp`.
- Plan: read-only effective config + chroot path check first; any change gets `sshd -t` before reload.

### BIND9 DNS (missing)
Sources: <https://manpages.ubuntu.com/manpages/jammy/man1/named-checkconf.1.html>, <https://manpages.ubuntu.com/manpages/jammy/man1/named-checkzone.1.html>,
<https://manpages.ubuntu.com/manpages/jammy/man8/rndc.8.html>, <https://manpages.ubuntu.com/manpages/jammy/man1/dig.1.html>,
<https://ubuntu.com/server/docs/how-to/networking/install-dns/>
- Package `bind9` (checkers in `bind9-utils`), unit `bind9.service` per Ubuntu docs (jammy unit name not separately
  confirmed). Checks: `named-checkconf -z`, `named-checkzone ZONE FILE`, query `dig @server name`.

### DHCP (missing)
Sources: <https://ubuntu.com/server/docs/how-to/networking/install-isc-dhcp-server/>, <https://ubuntu.com/server/docs/how-to/networking/install-isc-kea/>,
<https://packages.ubuntu.com/jammy/isc-dhcp-server>, <https://packages.ubuntu.com/jammy/kea-dhcp4-server>,
<https://manpages.debian.org/bookworm/isc-dhcp-server/dhcpd.8.en.html>, <https://kea.readthedocs.io/en/kea-2.0.2/arm/dhcp4-srv.html>
- 22.04: `isc-dhcp-server` in main (deprecated from 24.04), Kea only in universe. Config `/etc/dhcp/dhcpd.conf`,
  interfaces `/etc/default/isc-dhcp-server`, leases `/var/lib/dhcp/dhcpd.leases`; check `dhcpd -t`. Must not collide with
  the VMware network's DHCP — test only on an isolated dummy/host-only interface.

### Time sync (missing)
Sources: <https://www.freedesktop.org/software/systemd/man/latest/timedatectl.html>, <https://manpages.ubuntu.com/manpages/jammy/man5/timesyncd.conf.5.html>,
<https://ubuntu.com/server/docs/how-to/networking/timedatectl-and-timesyncd/>, <https://ubuntu.com/server/docs/how-to/networking/chrony-client/>,
<https://chrony-project.org/doc/4.2/chronyc.html>
- 22.04 default is `systemd-timesyncd` (chrony default only from 25.10). Read: `timedatectl show`, `timedatectl
  timesync-status`; chrony: `chronyc tracking`, `chronyc sources -v`.

### NFS (missing)
Sources: <https://ubuntu.com/server/docs/how-to/networking/install-nfs/>, <https://man7.org/linux/man-pages/man8/exportfs.8.html>,
<https://man7.org/linux/man-pages/man5/exports.5.html>, <https://man7.org/linux/man-pages/man8/showmount.8.html>
- `nfs-kernel-server`; `/etc/exports`; read `exportfs -v`, `showmount -e`; apply `exportfs -ra`. No whitespace between
  client and `(options)`; `no_root_squash` is a risk.

### Samba (missing)
Sources: <https://ubuntu.com/server/docs/how-to/samba/file-server/>, <https://www.samba.org/samba/docs/current/man-html/testparm.1.html>,
<https://www.samba.org/samba/docs/current/man-html/smbstatus.1.html>, <https://www.samba.org/samba/docs/current/man-html/smbpasswd.8.html>,
<https://www.samba.org/samba/docs/current/man-html/pdbedit.8.html>, <https://www.samba.org/samba/docs/current/man-html/smb.conf.5.html>
- `samba`, units `smbd`/`nmbd`; check `testparm -s`; sessions `smbstatus`; users `pdbedit -L`. testparm does not prove
  that access works — LAC must test a real client access separately.

### Web / application / database servers (missing beyond generic service)
Sources: <https://nginx.org/en/docs/switches.html>, <https://nginx.org/en/docs/control.html>,
<https://ubuntu.com/server/docs/how-to/web-services/install-nginx/>, <https://ubuntu.com/server/docs/how-to/web-services/configure-nginx/>,
<https://ubuntu.com/server/docs/how-to/web-services/install-apache2/>, <https://manpages.ubuntu.com/manpages/jammy/man8/apache2ctl.8.html>,
<https://manpages.ubuntu.com/manpages/jammy/man8/a2ensite.8.html>, <https://httpd.apache.org/docs/2.4/programs/apachectl.html>,
<https://packages.ubuntu.com/jammy/tomcat9>, <https://packages.ubuntu.com/jammy/all/tomcat9/filelist>,
<https://packages.ubuntu.com/jammy/all/tomcat9-common/filelist>, <https://tomcat.apache.org/tomcat-9.0-doc/config/http.html>,
<https://packages.ubuntu.com/jammy/mariadb-server>, <https://mariadb.com/kb/en/mariadb-admin/>,
<https://mariadb.com/kb/en/mariadb-command-line-client/>, <https://mariadb.com/kb/en/server-system-variables/>,
<https://mariadb.com/kb/en/configuring-mariadb-for-remote-client-access/>, <https://mariadb.com/kb/en/systemd/>
- Nginx: `nginx -t` / `-T`; reload keeps the old config if the new one fails. Apache: `apache2ctl configtest`
  (not exhaustive), `a2ensite`. Tomcat 9 (universe) unit file `tomcat9.service`, HTTP connector `port` in server.xml
  (location under /etc NSF). MariaDB 10.6: `mariadb-admin ping` exits 0 even when access is denied; `bind-address`
  needs a restart.
- Plan: one "infrastructure services" view: installed / active / listening ports / official config check / recent log
  per service, plus the topology link test at HTTP level for WEB.

## URLs that failed to load (not used as sources)
manpages.ubuntu.com jammy: usermod.8, groupadd.8, passwd.1 (timeouts; man7.org used), dhcpd.8 and kea-dhcp4.8
(timeouts), timedatectl.1 (timeout), named-checkconf.8 (404; man1 works), named-checkzone.8 (503; man1 works);
man7.org nft.8 (404; jammy page used); bind9.readthedocs.io manpages (429);
ubuntu.com/server/docs/how-to/storage/install-and-configure-quota/ (404); ubuntu.com/server/docs/how-to/web-services/configure-apache2/ (404).

## Open points to confirm on a jammy machine (not from documentation)
Unit names `apache2.service` and `bind9` vs `named`; `/etc/tomcat9/server.xml`; MariaDB `50-server.cnf`; ext4 quota
setup. LAC will read these from the installed packages (`dpkg -L`, `systemctl list-unit-files`) instead of hard-coding.

### Remote data areas (2026-12-10)
Backup (tar + sha256sum + manifest), integrity (sha*sum, baseline), compression (zip / tar.gz / tar.bz2 / tar.xz) and
file touch / mv / rm now run on the selected server: changes through Ansible (`ansible.builtin.command`, `file`),
reads over SSH; archive listings are read on the node. Encrypted archives, 7z and GPG stay local-only on purpose
(their passwords would have to travel in Ansible arguments). Verified on DB-01 37/37.

### SSH/SFTP chroot (2026-12-10)
Implemented after sshd_config(5): Match (block lasts until the next Match / end of file → LAC appends at the end),
ChrootDirectory (all components root-owned, not group/other-writable; %u/%h tokens), ForceCommand internal-sftp;
sshd(8) `-t` (test), `-T -C user=…` (effective settings for a connection). Verified with real logins on DB-01 (21/21).

### MariaDB accounts and grants (2026-12-10)
Account = 'user'@'host' (the host part decides from where it may connect; same name + other host = other account);
CREATE USER IF NOT EXISTS / ALTER USER … IDENTIFIED BY; GRANT … ON db.* (database level, mysql.db) / REVOKE; DROP USER /
DROP DATABASE. "Host … is not allowed to connect" is sent instead of the greeting when no account matches the client's host.
Verified with real logins on DB-01 (29/29).

### sshd global settings (2026-12-10)
sshd_config(5): "for each keyword, the first obtained value will be used"; Ubuntu's sshd_config starts with
`Include /etc/ssh/sshd_config.d/*.conf` (files in lexical order) → LAC writes `10-lac.conf` (before e.g. 50-cloud-init.conf),
validates the whole configuration with `sshd -t`, reloads, and verifies with `sshd -T`. A drop-in read earlier still wins:
LAC warns and the verification shows the real value. Real effect checked from a client (`PreferredAuthentications=none`
lists the offered methods). Verified on DB-01 (24/24).

### mdadm.conf (2026-12-10)
mdadm.conf(5): ARRAY lines identify arrays by UUID for `mdadm --assemble --scan`; Ubuntu's boot assembles from the copy in
the initramfs, so `update-initramfs -u` follows each change. LAC writes the line in the `mdadm --detail --scan` form (raid.persist)
and removes only its own block (raid.unpersist). Verified on DB-01 (13/13); reboot not verified.

### Nginx TLS (2026-12-10)
nginx `ssl` module: `listen PORT ssl;` with `ssl_certificate` / `ssl_certificate_key`; certificate made with
`openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj /CN=HOST -addext subjectAltName=DNS:HOST` (OpenSSL req(1)).
Self-signed only: clients must trust it explicitly (curl -k / browser warning). Verified on DB-01 (16/16).

### /etc/fstab (2026-12-10)
fstab(5) fields `fs_spec fs_file fs_vfstype fs_mntops fs_freq fs_passno`; UUID= as fs_spec (stable across device renames);
`nofail` (mount(8)/systemd.mount(5)): a missing device does not fail the boot; `findmnt --verify` checks the table;
systemd-fstab-generator turns lines into .mount units after `systemctl daemon-reload`. Verified on DB-01 (17/17).

### renice / chage (2026-12-10)
renice(1): nice -20..19, unprivileged users may only raise the value of their own processes. chage(1)/shadow(5): fields
lastchg:min:max:warn:inactive:expire (days since 1970-01-01); `-E -1` removes the expiry. Verified on DB-01 (22/22).

### systemctl mask / set-default, at (2026-12-10)
systemctl(1): `mask` links the unit file to /dev/null in /etc/systemd/system (fails if a real file is there); `set-default`
changes the default.target link (next boot), `isolate` switches now. at(1): `at TIME` reads commands from stdin, `atq`, `atrm`,
`at -c N` prints the job script. Debian removes leave units masked until purge (deb-systemd-helper). Verified on DB-01 (23/23).

### hostnamectl, hosts(5), getent (2026-12-10)
hostnamectl(1) `set-hostname` writes /etc/hostname and the kernel name; Ubuntu maps the name to 127.0.1.1 in /etc/hosts.
hosts(5): `IP canonical [aliases]`, first match wins; nsswitch.conf decides files vs dns order. getent(1): `hosts` tries
IPv6 first, `ahostsv4`/`ahostsv6` ask one family. Verified on DB-01 (18/18).

### journald.conf, journalctl, logrotate, logger (2026-12-10)
journald.conf(5): Storage=persistent|volatile|auto, drop-ins in journald.conf.d. journalctl(1): --disk-usage, --vacuum-size/-time
(archived files only), --flush, --list-boots. logrotate(8): -d debug (no changes), -f force; /etc/logrotate.conf holds the
defaults (Ubuntu: su root adm) and includes /etc/logrotate.d — a single file alone lacks them. logger(1): -t tag, -p
facility.priority. Verified on DB-01 (27/27).

### nmcli ipv4.routes (2026-12-10)
nm-settings-nmcli(5): ipv4.routes = comma-separated "DEST/PREFIX [NEXT-HOP] [METRIC]"; applied to the kernel table when the
connection is activated (proto static). `nmcli -f all connection show` lists settings only; the default field set also shows
GENERAL/IP4 runtime values. Verified on DB-01 (14/14).

### apt-mark, dpkg --verify, dpkg -S (2026-12-10)
apt-mark(8) hold/unhold/showhold; dpkg-query db:Status-Abbrev first letter = selection (h = hold). dpkg(1) --verify: one line
per differing file, 9 attribute columns (5 = MD5), `c` for conffiles, `missing`. dpkg -S PATH → "pkg[, pkg]: path", diversions
reported as "diversion by …". apt-cache depends / rdepends --installed. Verified on DB-01 (17/17).

### systemd.timer / systemd.time / systemd-analyze calendar (2026-12-10)
systemd.timer(5): OnCalendar=, Persistent=, the timer activates the same-name .service; systemd.time(7) calendar events;
systemd-analyze calendar --iterations=N normalises and lists next elapses; systemd.service(5) ExecStart= has no shell and
needs %% for a literal %. Verified on DB-01 (15/15).

### apt upgrade with held packages (2026-12-10)
apt-get(8): held packages are kept back by upgrade; naming one with install --only-upgrade -y fails ("Held packages were
changed…") unless --allow-change-held-packages. Ubuntu phased updates can also stay "upgradable". Verified on DB-01 (13/13).

### LVM snapshots (2026-12-10)
lvcreate(8) -s: copy-on-write snapshot, -L is the space for changed blocks (Data% in lvs(8)); a full snapshot becomes invalid.
lvconvert(8) --merge: rolls the origin back and removes the snapshot; if the origin is open, the merge is deferred to its next
activation (LAC requires both unmounted). Verified on DB-01 (11/11).

### GNU tar incremental dumps (2026-12-10)
GNU tar manual, "Using tar to Perform Incremental Dumps": --listed-incremental=SNAPSHOT; a missing snapshot file means a level-0
dump; each later run stores only what changed and updates the snapshot; extract with --listed-incremental=/dev/null in order,
which also removes files deleted between dumps. Verified with tar 1.34 locally and on DB-01 (19/19).

### rsync (2026-12-10)
rsync(1): -a archive mode (-rlptgoD), a trailing slash on the source copies its contents, --delete removes extraneous files from
the destination, -n/--dry-run with -i/--itemize-changes lists the update codes (>f+++++++++ new file, *deleting). Verified on
DB-01 (16/16) and locally with rsync 3.2.8.

## Course-topic gap check (2026-12-10)
Compared the 169 registered actions and the pages with the topics a Linux administration course covers. Missing entirely
(no action, no read view), in the order they will be built:

| # | Topic | Commands | Status before |
|---|---|---|---|
| 1 | Disk partitioning | parted (mklabel gpt, mkpart, rm), lsblk | ✅ part.mklabel/add/remove, DB-01 18/18 |
| 2 | Swap | mkswap, swapon/swapoff, swap file, /proc/swaps | ✅ swap.file_create/on/off/file_remove, format fstype=swap, DB-01 20/20 |
| 3 | sudo rights | /etc/sudoers.d drop-ins, visudo -c | ✅ sudo.read/grant/revoke, DB-01 21/21 |
| 4 | SSH keys per user | ~/.ssh/authorized_keys | ✅ sshkey.read/add/remove, DB-01 15/15 (real key login) |
| 5 | Login history | last, lastlog, who | ✅ last + lastb (logs → Logins), DB-01 6/6; lastlog/who not shown (last covers current sessions) |
| 6 | Kernel parameters | sysctl, /etc/sysctl.d (net.ipv4.ip_forward) | ✅ sysctl.set/unpersist, Kernel & time page, DB-01 21/21 |
| 7 | Time zone | timedatectl set-timezone | ✅ timezone.set, Kernel & time page, DB-01 (in the 21/21 run) |
| 8 | APT sources | /etc/apt/sources.list(.d) | ✅ read view (Packages → Sources), checked against apt-get indextargets, DB-01 5/5 |

Each row is updated here when it is implemented and verified.

### parted (2026-12-10)
parted(8): -s script mode; mklabel gpt|msdos; mkpart PART-TYPE/NAME START END with unit suffixes (MiB, GiB, %); -a optimal
alignment; rm NUMBER. losetup(8) --partscan makes the kernel scan a loop device for partitions (/dev/loopNpM). Partition number
and start sector from sysfs (/sys/class/block/NAME/partition, start). Verified on DB-01 (18/18).

### swap (2026-12-10)
swapon(8): --show[=COLUMNS] with --bytes/--raw/--noheadings (note: -o is --options, so columns must be given to --show);
swapoff(8); mkswap(8); a swap file must be fully allocated (dd, not a sparse file) and mode 0600; /etc/fstab swap line
`FILE none swap sw 0 0` (fstab(5)); /proc/meminfo SwapTotal/SwapFree; vm.swappiness (proc(5)). Verified on DB-01 (20/20).

### sudo (2026-12-10)
sudoers(5): #includedir /etc/sudoers.d skips names containing '.' or ending in '~' (so the .lac-new candidate is inert);
`user ALL=(ALL:ALL) ALL`, `user ALL=(root) NOPASSWD: /cmd, /cmd`; visudo(8) -c / -cf FILE; sudo(8) -l -U USER (root). Verified
on DB-01 (21/21) including running sudo as the granted user.

### authorized_keys (2026-12-10)
sshd(8) AUTHORIZED_KEYS FILE FORMAT: [options] keytype base64-key comment; StrictModes requires ~/.ssh and the file not
writable by group/others and owned by the user (or root); ssh-keygen(1) -l -f prints SHA256 fingerprints = base64(sha256(blob)).
Verified on DB-01 (15/15) with a real key login before/after.

### last / lastb (2026-12-10)
last(1)/lastb(1) (util-linux): -i (IP numbers), -w (full names), --time-format iso, -n N; wtmp = logins/reboots, btmp = failed
logins (root-readable only). Verified on DB-01 (6/6) with a real failed and a real interactive login.

### sysctl / timedatectl (2026-12-10)
sysctl.d(5): files from /usr/lib, /run, /etc sysctl.d are sorted by file name (a name in /etc masks the same name elsewhere),
later settings win, a leading '-' ignores errors; Ubuntu's /etc/sysctl.d/99-sysctl.conf links /etc/sysctl.conf. sysctl(8) -w,
-n, -a -N, --system. timedatectl(1) show, set-timezone, list-timezones. Verified on DB-01 (21/21), including that
`sysctl --system` applies the LAC file last.

### APT sources (2026-12-10)
sources.list(5): one-line `deb [options] uri suite [component...]` and deb822 stanzas (Types, URIs, Suites, Components,
Enabled, Signed-By, Architectures); apt-get(8) indextargets lists the index targets apt actually has. Verified on DB-01 (5/5).
All 8 rows of the course-topic gap table are now implemented and verified on DB-01.
