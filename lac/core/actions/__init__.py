"""Importing this package registers every action in lac.core.registry.REGISTRY."""
from . import users, groups, files, archive, services, network, firewall, scheduler, storage, crypto, backup, lvm_raid, quota, acl, infra, nfs, samba, dns, timesync, dhcp, web, sshd, mariadb, tomcat, apache, logs, timers, partition, swap, sudo, sshkeys, logins, sysconf  # noqa: F401
