from datetime import datetime

from module.base.window import (
    next_schedule_window_start,
    schedule_prelude_active,
    schedule_window_contains,
)
from tasks.Script.config_schedule import (
    PRESET_BY_ID,
    SCHEDULE_PRESETS,
    ScheduleWindow,
    build_schedule_cards,
    cards_to_windows,
    effective_schedule_windows,
)


def test_schedule_presets_match_confirmed_game_times():
    presets = {item['id']: item for item in SCHEDULE_PRESETS}

    assert presets['demon_encounter']['start'] == '17:00'
    assert presets['demon_encounter']['end'] == '23:00'
    assert presets['demon_encounter']['category'] == 'daily'
    assert presets['demon_encounter']['period'] == 'daily'
    assert presets['demon_encounter']['count'] == 2

    assert presets['duel']['category'] == 'weekly'
    assert presets['duel']['period'] == 'weekly'
    assert presets['duel']['count'] >= 1

    gate = presets['hunt_gate']
    assert gate['days'] == [5, 6, 7]
    assert (gate['start'], gate['end']) == ('17:00', '23:00')

    assert presets['hunt']['days'] == [1, 2, 3, 4]
    assert presets['hunt']['start'] == '06:00'

    for preset_id in ('guild_banquet', 'abyss_shadows', 'dokan', 'demon_retreat'):
        assert presets[preset_id]['custom'] is True


def test_default_cards_are_disabled_and_cover_game_schedule():
    cards = build_schedule_cards([])
    by_id = {card['id']: card for card in cards}

    assert set(by_id) == {item['id'] for item in SCHEDULE_PRESETS}
    assert all(card['enable'] is False for card in cards)
    assert by_id['demon_encounter']['start'] == '17:00'
    assert by_id['demon_encounter']['end'] == '23:00'
    assert by_id['hunt_gate']['days'] == [5, 6, 7]
    assert by_id['baigui_chess']['supported'] is False
    assert by_id['guild_banquet']['custom'] is True


def test_legacy_windows_migrate_to_new_preset_times_but_keep_enable():
    legacy = [
        ScheduleWindow(task='DemonEncounter', enable=True, start='17:00', end='21:00', lead_minutes=5),
        ScheduleWindow(task='Hunt', enable=True, start='19:00', end='21:00'),
    ]
    cards = {card['id']: card for card in build_schedule_cards(legacy)}

    assert cards['demon_encounter']['enable'] is True
    assert cards['demon_encounter']['end'] == '23:00'
    assert cards['demon_encounter']['lead_minutes'] == 5
    assert cards['hunt']['enable'] is True
    assert cards['hunt']['start'] == '06:00'
    assert cards['hunt_gate']['enable'] is False


def test_cards_roundtrip_and_preserve_days_and_enable():
    cards = build_schedule_cards([])
    target = next(card for card in cards if card['id'] == 'hunt_gate')
    target['enable'] = True
    target['lead_minutes'] = 8
    target['note'] = '周五晚'

    windows = cards_to_windows(cards)
    saved = next(item for item in windows if item.preset_id == 'hunt_gate')
    assert saved.enable is True
    assert saved.task == 'Hunt'
    assert saved.days == [5, 6, 7]
    assert saved.start == '17:00'
    assert saved.end == '23:00'
    assert saved.lead_minutes == 8

    rebuilt = {card['id']: card for card in build_schedule_cards(windows)}
    assert rebuilt['hunt_gate']['enable'] is True
    assert rebuilt['hunt_gate']['note'] == '周五晚'
    assert rebuilt['hunt_gate']['period'] == 'weekly'
    assert rebuilt['hunt_gate']['count'] == 1
    assert rebuilt['hunt']['enable'] is False

    effective = effective_schedule_windows(windows)
    assert {item.preset_id for item in effective if item.enable} == {'hunt_gate'}


def test_schedule_window_helpers_support_days_and_all_day():
    monday = datetime(2026, 12, 21, 18, 0)
    friday = datetime(2026, 12, 25, 17, 30)
    saturday = datetime(2026, 12, 26, 23, 30)

    assert schedule_window_contains(monday, '17:00', '23:00', [5, 6, 7]) is False
    assert schedule_window_contains(friday, '17:00', '23:00', [5, 6, 7]) is True
    assert schedule_window_contains(saturday, '17:00', '23:00', [5, 6, 7]) is False
    assert schedule_window_contains(saturday, '00:00', '23:59', [6], True) is True
    assert schedule_window_contains(monday, '00:00', '23:59', [6], True) is False

    target = next_schedule_window_start(datetime(2026, 12, 21, 12, 0), '17:00', '23:00', [5, 6, 7])
    assert target == datetime(2026, 12, 25, 17, 0)
    assert schedule_prelude_active(friday.replace(hour=16, minute=59),
                                   '17:00', '23:00', [5, 6, 7], 2) is True
    assert schedule_prelude_active(friday, '17:00', '23:00', [5, 6, 7], 2, all_day=True) is False


def test_schedule_cards_sync_task_scheduler_enable(monkeypatch):
    from module.config.config_model import ConfigModel

    monkeypatch.setattr(ConfigModel, 'save', lambda self: None)
    model = ConfigModel(config_name='template')
    cards = build_schedule_cards([])
    gate = next(card for card in cards if card['id'] == 'hunt_gate')
    gate['enable'] = True
    assert model.set_schedule_cards(cards) is True
    assert model.hunt.scheduler.enable is True
    # 另一张 Hunt 卡片（狩猎战）未启用，但同一任务仍应保持启用
    assert model.schedule_cards()['schedules'][next(i for i, c in enumerate(model.schedule_cards()['schedules']) if c['id'] == 'hunt_gate')]['enable'] is True

    gate['enable'] = False
    assert model.set_schedule_cards(cards) is True
    assert model.hunt.scheduler.enable is False


def test_team_heartbeat_includes_active_schedule():
    import script as script_module
    from script import Script

    class Fake:
        def __init__(self):
            self._team_state = {'status': 'running', 'task': 'Duel', 'task_started': 't1'}

        def _effective_schedule_windows(self):
            return [
                ScheduleWindow(
                    preset_id='duel', task='Duel', enable=True, all_day=True, start='12:00', end='23:00'
                )
            ]

    fake = Fake()
    Script._team_refresh_schedule_cache(fake)
    active = fake._team_state['schedule']
    assert active is not None
    assert active['name'] == PRESET_BY_ID['duel']['name']
    assert active['task'] == 'Duel'
    assert fake._team_state['schedule_busy'] is True


def test_duel_and_demon_quota_defaults_and_roundtrip():
    cards = {card['id']: card for card in build_schedule_cards([])}
    assert cards['duel']['category'] == 'weekly'
    assert cards['duel']['period'] == 'weekly'
    assert cards['demon_encounter']['period'] == 'daily'
    assert cards['demon_encounter']['count'] == 2

    cards['duel']['count'] = 3
    cards['demon_encounter']['count'] = 4
    windows = cards_to_windows(list(cards.values()))
    duel = next(item for item in windows if item.preset_id == 'duel')
    demon = next(item for item in windows if item.preset_id == 'demon_encounter')
    assert (duel.period, duel.count) == ('weekly', 3)
    assert (demon.period, demon.count) == ('daily', 4)
    rebuilt = {card['id']: card for card in build_schedule_cards(windows)}
    assert rebuilt['duel']['count'] == 3
    assert rebuilt['demon_encounter']['count'] == 4


def test_schedule_progress_counts_and_period_reset(monkeypatch, tmp_path):
    import module.base.schedule_progress as progress
    from datetime import date

    monkeypatch.setattr(progress, 'data_path', lambda *parts: tmp_path.joinpath(*parts))
    assert progress.period_key('daily', date(2026, 12, 21)) == '2026-12-21'
    assert progress.period_key('weekly', date(2026, 12, 21)) == '2026-W52'
    assert progress.next_period_reset('weekly', datetime(2026, 12, 21, 18, 0)) == datetime(2026, 12, 28, 0, 0)

    assert progress.record_success('oas1', 'demon_encounter', 'daily') == 1
    assert progress.record_success('oas1', 'demon_encounter', 'daily') == 2
    assert progress.used_count('oas1', 'demon_encounter', 'daily') == 2

    # 模拟进入下一个周期：旧的 period_key 不再计入
    data = progress.load_progress('oas1')
    data['demon_encounter']['period_key'] = '2000-01-01'
    progress.progress_path('oas1').write_text(__import__('json').dumps(data), encoding='utf-8')
    assert progress.used_count('oas1', 'demon_encounter', 'daily') == 0
