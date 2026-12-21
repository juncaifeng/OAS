"""定时任务执行窗口的纯函数判定。"""
from __future__ import annotations

from datetime import datetime, time, timedelta


def parse_hhmm(value: str) -> time:
    hour, minute = str(value).strip().split(':')
    return time(hour=int(hour), minute=int(minute))


def in_window(now: datetime, start: str, end: str) -> bool:
    """是否落在 HH:MM - HH:MM 内；end <= start 视为跨午夜。"""
    start_t = parse_hhmm(start)
    end_t = parse_hhmm(end)
    current = now.time()
    if end_t > start_t:
        return start_t <= current < end_t
    return current >= start_t or current < end_t


def next_window_start(now: datetime, start: str, end: str) -> datetime:
    """下一次进入窗口的时间（今天还没到就是今天，否则明天）。"""
    candidate = datetime.combine(now.date(), parse_hhmm(start))
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def window_bounds(day, start: str, end: str) -> tuple[datetime, datetime]:
    start_dt = datetime.combine(day, parse_hhmm(start))
    end_dt = datetime.combine(day, parse_hhmm(end))
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)
    return start_dt, end_dt


def in_window_prelude(now: datetime, start: str, end: str, lead_minutes: int) -> bool:
    """是否处于「窗口开始前 lead 分钟」的抢占区间。"""
    lead = timedelta(minutes=max(0, lead_minutes))
    if lead <= timedelta(0):
        return False
    for day in (now.date() - timedelta(days=1), now.date()):
        start_dt, _ = window_bounds(day, start, end)
        if start_dt - lead <= now < start_dt:
            return True
    return False


def weekday_matches(now: datetime, days=None) -> bool:
    """星期是否匹配；days 为空表示每天（1=周一 ... 7=周日）。"""
    if not days:
        return True
    return now.isoweekday() in {int(day) for day in days}


def schedule_window_contains(now: datetime, start: str, end: str, days=None, all_day: bool = False) -> bool:
    """日程窗口是否覆盖当前时间（支持星期、全天和跨夜窗口）。"""
    if all_day:
        return weekday_matches(now, days)
    if weekday_matches(now, days) and in_window(now, start, end):
        return True
    # 跨夜窗口：凌晨时段属于前一天开始的窗口
    start_t = parse_hhmm(start)
    end_t = parse_hhmm(end)
    if end_t <= start_t and now.time() < end_t:
        return weekday_matches(now - timedelta(days=1), days)
    return False


def next_schedule_window_start(now: datetime, start: str, end: str, days=None, all_day: bool = False) -> datetime:
    """下一次进入日程窗口的开始时间（考虑星期）。"""
    for offset in range(0, 9):
        day = now.date() + timedelta(days=offset)
        if days and day.isoweekday() not in {int(item) for item in days}:
            continue
        if all_day:
            candidate = datetime.combine(day, time(0, 0))
        else:
            candidate = datetime.combine(day, parse_hhmm(start))
        if candidate > now:
            return candidate
    return now + timedelta(days=1)


def schedule_prelude_active(now: datetime, start: str, end: str, days=None, lead_minutes: int = 2,
                            all_day: bool = False) -> bool:
    """是否在日程开始前 lead 分钟的抢占区间（全天日程无抢占）。"""
    if all_day:
        return False
    lead = timedelta(minutes=max(0, lead_minutes))
    if lead <= timedelta(0):
        return False
    for offset in (-1, 0, 1):
        day = now.date() + timedelta(days=offset)
        if days and day.isoweekday() not in {int(item) for item in days}:
            continue
        start_dt = datetime.combine(day, parse_hhmm(start))
        if start_dt - lead <= now < start_dt:
            return True
    return False

