"""Cron expression parsing, human description (en/ko) and next run times."""
from __future__ import annotations

import datetime as dt
import re

MACROS = {"@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *", "@monthly": "0 0 1 * *", "@weekly": "0 0 * * 0",
          "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@hourly": "0 * * * *"}
FIELDS = [("minute", 0, 59), ("hour", 0, 23), ("dom", 1, 31), ("month", 1, 12), ("dow", 0, 7)]
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DOWS = {d: i for i, d in enumerate(["sun", "mon", "tue", "wed", "thu", "fri", "sat"])}
DOW_EN = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
DOW_KO = ["일요일", "월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"]


class CronError(ValueError):
    pass


def _names(tok: str, idx: int) -> str:
    table = MONTHS if idx == 3 else DOWS if idx == 4 else {}
    return re.sub(r"[a-z]{3}", lambda m: str(table[m.group(0)]) if m.group(0) in table else m.group(0), tok.lower())


def parse_field(tok: str, idx: int) -> set[int]:
    name, lo, hi = FIELDS[idx]
    tok = _names(tok, idx)
    vals: set[int] = set()
    for part in tok.split(","):
        m = re.fullmatch(r"(\*|\d+(?:-\d+)?)(?:/(\d+))?", part)
        if not m:
            raise CronError(f"{name}: invalid '{part}'")
        rng, step = m.group(1), int(m.group(2) or 1)
        if step < 1:
            raise CronError(f"{name}: step must be >= 1")
        if rng == "*":
            a, b = lo, hi
        elif "-" in rng:
            a, b = map(int, rng.split("-"))
        else:
            a = b = int(rng)
            if m.group(2):
                b = hi
        if not (lo <= a <= hi and lo <= b <= hi and a <= b):
            raise CronError(f"{name}: {part} out of range {lo}-{hi}")
        vals.update(range(a, b + 1, step))
    if idx == 4 and 7 in vals:
        vals.discard(7)
        vals.add(0)
    return vals


def parse(expr: str) -> list[str]:
    expr = expr.strip()
    if expr == "@reboot":
        return ["@reboot"]
    expr = MACROS.get(expr, expr)
    fields = expr.split()
    if len(fields) != 5:
        raise CronError("need 5 fields: minute hour day-of-month month day-of-week")
    for i, f in enumerate(fields):
        parse_field(f, i)
    return fields


def validate(expr: str) -> str:
    parse(expr)
    return expr.strip()


def describe(expr: str, lang: str = "en") -> str:
    try:
        f = parse(expr)
    except CronError as e:
        return str(e)
    ko = lang == "ko"
    if f == ["@reboot"]:
        return "부팅할 때마다" if ko else "At every boot"
    mi, hr, dom, mon, dow = f
    parts = []
    # time
    if mi.isdigit() and hr.isdigit():
        parts.append(f"{int(hr):02d}:{int(mi):02d}" + ("에" if ko else "") if ko else f"At {int(hr):02d}:{int(mi):02d}")
    elif mi == "*" and hr == "*":
        parts.append("매분" if ko else "Every minute")
    elif mi.startswith("*/") and hr == "*":
        parts.append(f"{mi[2:]}분마다" if ko else f"Every {mi[2:]} minutes")
    elif mi.isdigit() and hr == "*":
        parts.append(f"매시 {mi}분에" if ko else f"At minute {mi} of every hour")
    elif mi.isdigit() and hr.startswith("*/"):
        parts.append(f"{hr[2:]}시간마다 {mi}분에" if ko else f"At minute {mi}, every {hr[2:]} hours")
    else:
        parts.append(f"분={mi}, 시={hr}" if ko else f"minute {mi}, hour {hr}")
    # days
    if dom != "*":
        parts.append(f"매월 {dom}일" if ko else f"on day {dom} of the month")
    if mon != "*":
        parts.append(f"{_names(mon, 3)}월" if ko else f"in month {_names(mon, 3)}")
    if dow != "*":
        days = sorted(parse_field(dow, 4))
        if days == [1, 2, 3, 4, 5]:
            parts.append("평일(월~금)" if ko else "on weekdays (Mon–Fri)")
        else:
            names = [(DOW_KO if ko else DOW_EN)[d] for d in days]
            parts.append(", ".join(names) + ("" if ko else "") if ko else "on " + ", ".join(names))
    if dom == "*" and dow == "*" and mon == "*" and not (mi == "*" or mi.startswith("*/") or hr == "*" or hr.startswith("*/")):
        parts.append("매일" if ko else "every day")
    if ko:
        # Korean reads better with day context first
        return " ".join(reversed(parts[1:])) + (" " if len(parts) > 1 else "") + parts[0] + " 실행"
    return " ".join(parts)


def next_runs(expr: str, count: int = 5, start: dt.datetime | None = None) -> list[str]:
    f = parse(expr)
    if f == ["@reboot"]:
        return []
    sets = [parse_field(x, i) for i, x in enumerate(f)]
    dom_star, dow_star = f[2] == "*", f[4] == "*"
    t = (start or dt.datetime.now()).replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
    out = []
    for _ in range(366 * 24 * 60):
        if t.month in sets[3] and t.hour in sets[1] and t.minute in sets[0]:
            dom_ok = t.day in sets[2]
            dow_ok = ((t.weekday() + 1) % 7) in sets[4]
            day_ok = (dom_ok and dow_ok) if (dom_star or dow_star) else (dom_ok or dow_ok)
            if day_ok:
                out.append(t.strftime("%Y-%m-%d %H:%M (%a)"))
                if len(out) >= count:
                    break
        t += dt.timedelta(minutes=1)
    return out
