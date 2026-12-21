# This Python file uses the following encoding: utf-8
"""日程配置：游戏内固定日程库 + 每个账号的启用/自定义设置。

内置日程对应到 OAS 任务；寮活动（宴会、首领退治、狭间暗域、道馆）默认
为“自行设置”，用户可以在详细设置里指定星期和时间。
"""
import re
from pydantic import BaseModel, Field, field_validator


# 游戏内固定日程（初稿）。days 为空表示每天；1=周一 ... 7=周日。
SCHEDULE_PRESETS = [
    {
        'id': 'demon_encounter',
        'name': '逢魔之时',
        'category': 'daily',
        'period': 'daily',
        'count': 2,
        'icon': 'demon',
        'task': 'DemonEncounter',
        'start': '17:00',
        'end': '23:00',
        'days': [],
        'all_day': False,
        'lead_minutes': 2,
        'custom': False,
        'description': '入口 17:00-23:00，现世逢魔与逢魔首领',
    },
    {
        'id': 'duel',
        'name': '斗技',
        'category': 'weekly',
        'period': 'weekly',
        'count': 1,
        'icon': 'duel',
        'task': 'Duel',
        'start': '12:00',
        'end': '23:00',
        'days': [],
        'all_day': False,
        'lead_minutes': 2,
        'custom': False,
        'description': '当前赛年 12:00-23:00（以游戏内日程为准）',
    },
    {
        'id': 'other_world_twilight',
        'name': '彼世逢魔',
        'category': 'daily',
        'period': 'daily',
        'count': 1,
        'icon': 'twilight',
        'task': 'OtherWorldTwilight',
        'start': '00:00',
        'end': '23:59',
        'days': [],
        'all_day': True,
        'lead_minutes': 2,
        'custom': False,
        'description': '全天开放',
    },
    {
        'id': 'baigui_chess',
        'name': '百鬼棋局',
        'category': 'daily',
        'period': 'daily',
        'count': 0,
        'icon': 'chess',
        'task': '',
        'start': '00:00',
        'end': '23:59',
        'days': [],
        'all_day': True,
        'lead_minutes': 0,
        'custom': False,
        'description': '全天开放 · 仅日程提醒',
    },
    {
        'id': 'coop_duel',
        'name': '协同对弈',
        'category': 'daily',
        'period': 'daily',
        'count': 0,
        'icon': 'coop',
        'task': '',
        'start': '10:00',
        'end': '23:00',
        'days': [],
        'all_day': False,
        'lead_minutes': 2,
        'custom': False,
        'description': '10:00-23:00 · 仅日程提醒',
    },
    {
        'id': 'hyakki_duel',
        'name': '百鬼弈',
        'category': 'daily',
        'period': 'daily',
        'count': 0,
        'icon': 'hyakki',
        'task': '',
        'start': '10:00',
        'end': '23:00',
        'days': [],
        'all_day': False,
        'lead_minutes': 2,
        'custom': False,
        'description': '10:00-23:00 · 仅日程提醒',
    },
    {
        'id': 'area_boss',
        'name': '地域鬼王',
        'category': 'daily',
        'period': 'daily',
        'count': 1,
        'icon': 'area',
        'task': 'AreaBoss',
        'start': '06:00',
        'end': '23:59',
        'days': [],
        'all_day': False,
        'lead_minutes': 2,
        'custom': False,
        'description': '06:00 刷新，24:00 结算',
    },
    {
        'id': 'hunt',
        'name': '狩猎战',
        'category': 'weekly',
        'period': 'weekly',
        'count': 1,
        'icon': 'hunt',
        'task': 'Hunt',
        'start': '06:00',
        'end': '23:00',
        'days': [1, 2, 3, 4],
        'all_day': False,
        'lead_minutes': 2,
        'custom': False,
        'description': '周一-周四 06:00-23:00（寮开启）',
    },
    {
        'id': 'hunt_gate',
        'name': '阴界之门',
        'category': 'weekly',
        'period': 'weekly',
        'count': 1,
        'icon': 'gate',
        'task': 'Hunt',
        'start': '17:00',
        'end': '23:00',
        'days': [5, 6, 7],
        'all_day': False,
        'lead_minutes': 2,
        'custom': False,
        'description': '周五-周日 17:00-23:00',
    },
    {
        'id': 'guild_banquet',
        'name': '阴阳寮宴会',
        'category': 'guild',
        'period': 'weekly',
        'count': 1,
        'icon': 'banquet',
        'task': 'GuildBanquet',
        'start': '00:00',
        'end': '23:59',
        'days': [],
        'all_day': True,
        'lead_minutes': 2,
        'custom': True,
        'description': '全天开放 · 需（副）会长开启，可详细设置时间',
    },
    {
        'id': 'abyss_shadows',
        'name': '狭间暗域',
        'category': 'guild',
        'period': 'weekly',
        'count': 1,
        'icon': 'abyss',
        'task': 'AbyssShadows',
        'start': '00:00',
        'end': '23:59',
        'days': [5, 6, 7],
        'all_day': True,
        'lead_minutes': 2,
        'custom': True,
        'description': '周五-周日开放 · 由寮自行设置时间',
    },
    {
        'id': 'dokan',
        'name': '道馆',
        'category': 'guild',
        'period': 'daily',
        'count': 1,
        'icon': 'dokan',
        'task': 'Dokan',
        'start': '00:00',
        'end': '23:59',
        'days': [],
        'all_day': True,
        'lead_minutes': 2,
        'custom': True,
        'description': '由寮自行设置时间',
    },
    {
        'id': 'demon_retreat',
        'name': '首领退治',
        'category': 'guild',
        'period': 'weekly',
        'count': 1,
        'icon': 'retreat',
        'task': 'DemonRetreat',
        'start': '00:00',
        'end': '23:59',
        'days': [6],
        'all_day': True,
        'lead_minutes': 2,
        'custom': True,
        'description': '周六 · 由寮自行设置时间',
    },
]
PRESET_BY_ID = {item['id']: item for item in SCHEDULE_PRESETS}


class ScheduleWindow(BaseModel):
    # 对应 OAS 任务名，例如 RealmRaid；仅提醒日程可为空
    task: str = Field(default='', description='schedule_window_task_help')
    # 内置日程 id；旧版手动窗口为空
    preset_id: str = Field(default='', description='schedule_window_preset_help')
    enable: bool = Field(default=True, description='schedule_window_enable_help')
    start: str = Field(default='19:00', description='schedule_window_start_help')
    end: str = Field(default='21:00', description='schedule_window_end_help')
    # 1=周一 ... 7=周日；空列表表示每天
    days: list[int] = Field(default_factory=list, description='schedule_window_days_help')
    # 全天开放，不受 start/end 限制（仍受 days 限制）
    all_day: bool = Field(default=False, description='schedule_window_all_day_help')
    # 次数统计周期：daily=每天重置，weekly=每周重置
    period: str = Field(default='daily', description='schedule_window_period_help')
    # 每个周期内允许执行的次数，0 表示不限次数
    count: int = Field(default=1, ge=0, le=999, description='schedule_window_count_help')
    # 窗口开始前 N 分钟内暂停轮询，给定时任务让路
    lead_minutes: int = Field(default=2, ge=0, le=60, description='schedule_window_lead_help')
    note: str = Field(default='', description='schedule_window_note_help')

    @field_validator('start', 'end')
    @classmethod
    def validate_hhmm(cls, value: str) -> str:
        value = str(value).strip()
        if not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', value):
            raise ValueError('time must be HH:MM')
        return value

    @field_validator('days')
    @classmethod
    def validate_days(cls, value):
        days = sorted({int(item) for item in (value or [])})
        if any(day < 1 or day > 7 for day in days):
            raise ValueError('days must be 1-7')
        return days

    @field_validator('period')
    @classmethod
    def validate_period(cls, value: str) -> str:
        value = str(value or 'daily').strip().lower()
        if value not in ('daily', 'weekly'):
            raise ValueError('period must be daily or weekly')
        return value


class ScheduledTasks(BaseModel):
    windows: list[ScheduleWindow] = Field(default_factory=list, description='schedule_windows_help')


def _window_to_dict(window: ScheduleWindow) -> dict:
    return window.model_dump(mode='json')


def effective_schedule_windows(windows) -> list[ScheduleWindow]:
    """合并内置日程与保存的窗口，并兼容旧版没有 preset_id 的窗口。

    旧版窗口（按 task 匹配）保留启用状态和提前量，时间/星期采用新版固定日程默认值，
    这样旧配置升级后自动获得修正后的游戏日程时间。
    """
    saved = list(windows or [])
    by_preset: dict[str, ScheduleWindow] = {}
    legacy: dict[str, ScheduleWindow] = {}
    extras: list[ScheduleWindow] = []
    used_presets: set[str] = set()
    for window in saved:
        if not isinstance(window, ScheduleWindow):
            try:
                window = ScheduleWindow(**window)
            except Exception:
                continue
        if window.preset_id:
            if window.preset_id in PRESET_BY_ID:
                by_preset[window.preset_id] = window
            else:
                extras.append(window)
            continue
        matched = None
        task_key = str(window.task or '').strip().lower()
        if task_key:
            for preset in SCHEDULE_PRESETS:
                if not preset['task']:
                    continue
                if preset['id'] in used_presets:
                    continue
                if preset['task'].lower() == task_key:
                    matched = preset
                    break
        if matched:
            used_presets.add(matched['id'])
            legacy[matched['id']] = window
        else:
            extras.append(window)

    result: list[ScheduleWindow] = []
    for preset in SCHEDULE_PRESETS:
        preset_id = preset['id']
        if preset_id in by_preset:
            window = by_preset[preset_id].model_copy(deep=True)
            window.preset_id = preset_id
            if not window.task and preset['task']:
                window.task = preset['task']
        elif preset_id in legacy:
            old = legacy[preset_id]
            window = ScheduleWindow(
                task=preset['task'],
                preset_id=preset_id,
                enable=old.enable,
                start=preset['start'],
                end=preset['end'],
                days=list(preset['days']),
                all_day=preset['all_day'],
                period=preset['period'],
                count=preset['count'],
                lead_minutes=old.lead_minutes,
                note=old.note or preset['description'],
            )
        else:
            continue
        result.append(window)
    result.extend(extras)
    return result


def build_schedule_cards(windows) -> list[dict]:
    """返回给前端的完整日程卡片列表（包含未启用的内置日程）。"""
    effective = effective_schedule_windows(windows)
    saved_by_preset = {item.preset_id: item for item in effective if item.preset_id in PRESET_BY_ID}
    cards: list[dict] = []
    for preset in SCHEDULE_PRESETS:
        window = saved_by_preset.get(preset['id'])
        if window is not None:
            enable = window.enable
            start, end = window.start, window.end
            days, all_day = list(window.days), window.all_day
            period, count = window.period, window.count
            lead_minutes, note = window.lead_minutes, window.note
        else:
            enable = False
            start, end = preset['start'], preset['end']
            days, all_day = list(preset['days']), preset['all_day']
            period, count = preset['period'], preset['count']
            lead_minutes, note = preset['lead_minutes'], preset['description']
        cards.append({
            'id': preset['id'],
            'name': preset['name'],
            'category': preset['category'],
            'icon': preset['icon'],
            'task': preset['task'],
            'supported': bool(preset['task']),
            'custom': bool(preset.get('custom', False)),
            'description': preset['description'],
            'enable': enable,
            'start': start,
            'end': end,
            'days': days,
            'all_day': all_day,
            'period': period,
            'count': count,
            'lead_minutes': lead_minutes,
            'note': note,
        })
    for window in effective:
        if window.preset_id in PRESET_BY_ID or not window.preset_id:
            continue
        cards.append({
            'id': window.preset_id,
            'name': window.note or window.task or '自定义日程',
            'category': 'custom',
            'icon': 'custom',
            'task': window.task,
            'supported': bool(window.task),
            'custom': True,
            'description': window.note,
            'enable': window.enable,
            'start': window.start,
            'end': window.end,
            'days': list(window.days),
            'all_day': window.all_day,
            'period': window.period,
            'count': window.count,
            'lead_minutes': window.lead_minutes,
            'note': window.note,
        })
    return cards


def cards_to_windows(cards) -> list[ScheduleWindow]:
    """把前端提交的日程卡片转换为 ScheduleWindow 列表。"""
    result: list[ScheduleWindow] = []
    if not isinstance(cards, list):
        raise ValueError('schedules must be a list')
    for item in cards:
        if not isinstance(item, dict):
            raise ValueError('schedule card must be an object')
        preset_id = str(item.get('id', '') or '').strip()
        if not preset_id:
            raise ValueError('schedule card id is required')
        preset = PRESET_BY_ID.get(preset_id, {})
        task = str(item.get('task', preset.get('task', '')) or '').strip()
        default_start = preset.get('start', '19:00')
        default_end = preset.get('end', '21:00')
        default_days = list(preset.get('days', []))
        default_all_day = bool(preset.get('all_day', False))
        default_period = str(preset.get('period', 'daily'))
        default_count = int(preset.get('count', 1))
        default_lead = int(preset.get('lead_minutes', 2))
        window = ScheduleWindow(
            task=task,
            preset_id=preset_id,
            enable=bool(item.get('enable', False)),
            start=str(item.get('start', default_start)),
            end=str(item.get('end', default_end)),
            days=item.get('days', default_days),
            all_day=bool(item.get('all_day', default_all_day)),
            period=str(item.get('period', default_period)),
            count=int(item.get('count', default_count)),
            lead_minutes=int(item.get('lead_minutes', default_lead)),
            note=str(item.get('note', '') or ''),
        )
        result.append(window)
    return result


def schedule_name_for_window(window: ScheduleWindow) -> str:
    preset = PRESET_BY_ID.get(str(window.preset_id or ''))
    if preset:
        return preset['name']
    return str(window.note or window.task or '自定义日程')
