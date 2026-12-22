from datetime import datetime, timedelta
from types import SimpleNamespace

from script import Script


class _FakeModel:
    def __init__(self, next_run):
        self.hunt = SimpleNamespace(
            scheduler=SimpleNamespace(enable=True, next_run=next_run)
        )


def _script(next_run):
    script = Script.__new__(Script)
    script.config = SimpleNamespace(model=_FakeModel(next_run))
    script._effective_schedule_windows = lambda: [
        SimpleNamespace(
            preset_id="hunt",
            task="Hunt",
            enable=True,
            start="06:00",
            end="23:00",
            days=[1, 2, 3, 4],
            all_day=False,
        )
    ]
    script._schedule_remaining = lambda item: None
    script._due_guard = {}
    return script


def test_pending_schedule_waits_for_next_run(monkeypatch):
    import script as script_module

    fixed_now = datetime(2026, 12, 22, 13, 0, 0)

    class _FakeDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now

    monkeypatch.setattr(script_module, "datetime", _FakeDateTime)
    monkeypatch.setattr(
        script_module,
        "schedule_window_contains",
        lambda *args, **kwargs: True,
    )

    due = _script(fixed_now - timedelta(minutes=1))
    future = _script(fixed_now + timedelta(hours=1))

    assert due._pending_schedule_task() == "Hunt"
    assert future._pending_schedule_task() == ""
