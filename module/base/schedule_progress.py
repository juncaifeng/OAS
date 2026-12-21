"""日程次数进度：按自然日 / 自然周统计每个日程已成功执行的次数。"""
from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime, time, timedelta
from pathlib import Path

from module.runtime import data_path


_LOCK = threading.Lock()


def period_key(period: str, today: date | None = None) -> str:
    today = today or date.today()
    if str(period).lower() == 'weekly':
        iso = today.isocalendar()
        return f'{iso[0]}-W{iso[1]:02d}'
    return today.isoformat()


def next_period_reset(period: str, now: datetime | None = None) -> datetime:
    now = now or datetime.now()
    if str(period).lower() == 'weekly':
        days = 7 - now.weekday()  # 下一个周一
        return datetime.combine(now.date() + timedelta(days=days), time(0, 0))
    return datetime.combine(now.date() + timedelta(days=1), time(0, 0))


def progress_path(config_name: str) -> Path:
    return data_path('log', f'schedule_progress_{config_name}.json')


def load_progress(config_name: str) -> dict:
    path = progress_path(config_name)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def used_count(config_name: str, card_id: str, period: str) -> int:
    data = load_progress(config_name)
    entry = data.get(card_id)
    if not isinstance(entry, dict):
        return 0
    if str(entry.get('period_key', '')) != period_key(period):
        return 0
    try:
        return max(0, int(entry.get('count', 0)))
    except (TypeError, ValueError):
        return 0


def record_success(config_name: str, card_id: str, period: str) -> int:
    """记录一次成功执行，返回当前周期累计次数。"""
    key = period_key(period)
    with _LOCK:
        data = load_progress(config_name)
        entry = data.get(card_id)
        count = 0
        if isinstance(entry, dict) and str(entry.get('period_key', '')) == key:
            try:
                count = max(0, int(entry.get('count', 0)))
            except (TypeError, ValueError):
                count = 0
        count += 1
        data[card_id] = {'period_key': key, 'count': count, 'updated': datetime.now().isoformat(timespec='seconds')}
        path = progress_path(config_name)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(f'.{path.name}.{os.getpid()}.{threading.get_ident()}.tmp')
            temp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            os.replace(temp, path)
        except Exception:
            pass
        return count
