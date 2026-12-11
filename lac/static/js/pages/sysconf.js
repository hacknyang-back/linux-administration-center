import { api } from '../api.js';
import { t, addStrings } from '../i18n.js';
import { h, clear, pageHead, tabs, dataTable, card, loading, kv, sourceLine } from '../ui.js';
import { runAction } from '../actions.js';

addStrings({
  'sc.desc': ['Kernel parameters (sysctl: live value in /proc/sys and the files that set it at boot) and the time zone (timedatectl).',
    '커널 파라미터 (sysctl: /proc/sys 의 현재 값과 부팅 시 설정하는 파일) 와 시간대 (timedatectl) 입니다.'],
  'sc.sysctl': ['Kernel parameters', '커널 파라미터'], 'sc.time': ['Time zone', '시간대'], 'sc.key': ['Parameter', '파라미터'], 'sc.live': ['Now (/proc/sys)', '현재 값 (/proc/sys)'],
  'sc.boot': ['At boot (sysctl.d)', '부팅 시 (sysctl.d)'], 'sc.set': ['Set', '설정'], 'sc.persist': ['Also at boot (LAC file in /etc/sysctl.d)', '부팅 시에도 (/etc/sysctl.d 의 LAC 파일)'],
  'sc.unpersist': ['Remove from boot', '부팅 설정 삭제'], 'sc.search': ['Search all parameters (sysctl -a), e.g. ip_forward', '전체 파라미터 검색 (sysctl -a), 예: ip_forward'],
  'sc.differs': ['differs from the boot value', '부팅 값과 다름'], 'sc.winner': ['applied last at boot (wins)', '부팅 시 마지막 적용 (최종 값)'],
  'sc.help': ['Files are applied in file-name order across /usr/lib, /run and /etc/sysctl.d; the last one that sets a key wins. LAC writes /etc/sysctl.d/99-zz-lac.conf, which sorts last. sysctl -w alone is lost at reboot.',
    '파일은 /usr/lib, /run, /etc/sysctl.d 를 통틀어 파일 이름 순서로 적용되고, 같은 키는 마지막 파일이 이깁니다. LAC 는 맨 마지막에 오는 /etc/sysctl.d/99-zz-lac.conf 에 씁니다. sysctl -w 만 하면 재부팅 때 사라집니다.'],
  'sc.zone': ['Time zone', '시간대'], 'sc.local': ['Local time', '지역 시간'], 'sc.utc': ['UTC', 'UTC'], 'sc.rtc': ['RTC in local time', 'RTC 지역 시간 사용'], 'sc.ntp': ['NTP sync', 'NTP 동기화'],
  'sc.change_zone': ['Change time zone', '시간대 변경'],
  'sc.tz_help': ['The system clock runs in UTC; the time zone only changes how local time is shown (and logged). /etc/localtime is a link to /usr/share/zoneinfo/ZONE.',
    '시스템 시계는 UTC 로 동작하고, 시간대는 지역 시간 표시 (와 로그) 만 바꿉니다. /etc/localtime 은 /usr/share/zoneinfo/시간대 로의 링크입니다.'],
});

export async function render(root, ctx) {
  const body = h('div');
  let tab = 'sysctl', q = '';
  const tb = tabs([{ id: 'sysctl', label: t('sc.sysctl'), icon: 'sliders' }, { id: 'time', label: t('sc.time'), icon: 'clock' }], id => { tab = id; load(); });
  root.append(pageHead('sliders', t('nav.sysconf'), t('sc.desc')), tb, body);

  const setP = r => runAction({ action: 'sysctl.set', title: `sysctl: ${r.key}`, iconName: 'sliders', fixed: { key: r.key },
    values: { value: r.value ?? '', persist: r.boot.some(b => b.lac) }, fields: [{ name: 'value', label: 'VALUE', required: true }, { name: 'persist', label: t('sc.persist'), type: 'checkbox' }] }).then(load);
  const unP = r => runAction({ action: 'sysctl.unpersist', title: `${t('sc.unpersist')}: ${r.key}`, iconName: 'trash', fixed: { key: r.key } }).then(load);

  async function sysctl() {
    const d = await api.get(`/api/sysconf/sysctl${q ? `?q=${encodeURIComponent(q)}` : ''}`);
    const search = h('input', { type: 'search', placeholder: t('sc.search'), value: q, style: { width: '100%' },
      onkeydown: e => { if (e.key === 'Enter') { q = e.target.value.trim(); load(); } } });
    const boot = r => r.boot.length ? h('div.stack', { style: { gap: '2px' } }, r.boot.map((b, i) => h('div.small', { style: { opacity: i === r.boot.length - 1 ? 1 : 0.55 }, title: i === r.boot.length - 1 ? t('sc.winner') : '' },
        h('span.mono', b.value), ' ', h('span.muted', b.file), b.lac ? h('span.badge.info', { style: { marginLeft: '4px' } }, 'LAC') : null)))
      : h('span.muted', '—');
    clear(body, h('div.stack', { style: { gap: '12px' } }, search,
      h('div.card', dataTable({ key: 'key', rows: d.rows, columns: [
        { key: 'key', label: t('sc.key'), render: r => h('b.mono', { style: { overflowWrap: 'anywhere' } }, r.key) },
        { key: 'value', label: t('sc.live'), render: r => { const last = r.boot[r.boot.length - 1];
            return h('div', h('span.mono', r.value ?? '—'), last && r.value != null && last.value !== r.value ? h('div', h('span.badge.warn', t('sc.differs'))) : null); } },
        { key: 'boot', label: t('sc.boot'), render: boot },
        { key: '', label: '', cls: 'actions', render: r => h('div.row', { style: { gap: '4px', justifyContent: 'flex-end' } },
            h('button.btn.sm', { onclick: () => setP(r) }, t('sc.set')), r.boot.some(b => b.lac) ? h('button.btn.sm.danger', { onclick: () => unP(r) }, t('sc.unpersist')) : null) }] }).el),
      h('div.muted.small', t('sc.help')), sourceLine(d._source)));
  }

  async function time() {
    const d = await api.get('/api/sysconf/time');
    const change = () => runAction({ action: 'timezone.set', title: t('sc.change_zone'), iconName: 'clock', values: { timezone: d.timezone },
      fields: [{ name: 'timezone', label: t('sc.zone'), type: 'select', full: true, options: d.zones.map(z => ({ value: z, label: z })) }] }).then(load);
    clear(body, h('div.stack', { style: { gap: '12px' } },
      card(t('sc.time'), kv([[t('sc.zone'), h('b.mono', d.timezone || '—')], [t('sc.local'), h('span.mono', d.now)], [t('sc.utc'), h('span.mono', d.utc)],
        [t('sc.rtc'), d.local_rtc], [t('sc.ntp'), `${d.ntp} (synchronized: ${d.synced})`]]),
        { iconName: 'clock', actions: [h('button.btn.sm.primary', { onclick: change }, t('sc.change_zone'))] }),
      h('div.muted.small', t('sc.tz_help')), sourceLine(d._source)));
  }

  async function load() { clear(body, loading()); tab === 'sysctl' ? await sysctl() : await time(); }
  await load();
  return { refresh: load };
}
