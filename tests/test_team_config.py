import json
from datetime import datetime, timedelta

import module.team.state as team_state
from module.config.config_model import ConfigModel
from module.team.roles import apply_role_to_task, extend_invite_wait
from module.team.state import find_leader, read_team, resolve_team_code, write_state
from tasks.Script.config_team import TeamConfig, TeamRole


def test_template_has_team_defaults_and_hides_from_script_params():
    model = ConfigModel(config_name="template")
    team = model.team_config()

    assert team["role"] == "none"
    assert team["follow_leader"] is True
    assert team["sync_break"] is True
    assert team["invite_wait_minutes"] == 30

    groups = model.script_task("Script")
    assert "team" not in groups


def test_resolve_team_code_defaults():
    leader = TeamConfig(role=TeamRole.LEADER)
    member = TeamConfig(role=TeamRole.MEMBER, leader_config="oas2")
    explicit = TeamConfig(role=TeamRole.MEMBER, leader_config="oas2", team_code="night")

    assert resolve_team_code("oas2", leader) == "oas2"
    assert resolve_team_code("oas1", member) == "oas2"
    assert resolve_team_code("oas1", explicit) == "night"


def test_team_state_roundtrip_and_find_leader(monkeypatch, tmp_path):
    monkeypatch.setattr(team_state, "data_path", lambda *parts: tmp_path.joinpath(*parts))

    write_state("oas2", "oas2", {"role": "leader", "status": "running", "task": "Orochi", "task_started": "2026-12-16T10:00:00"})
    write_state("oas2", "oas1", {"role": "member", "status": "following", "task": "Orochi", "task_started": ""})

    states = read_team("oas2")
    assert set(states) == {"oas1", "oas2"}
    assert states["oas2"]["task"] == "Orochi"
    assert not states["oas2"].get("stale")

    leader = find_leader(states, "oas2")
    assert leader is not None and leader["config"] == "oas2"
    assert find_leader(states, "missing")["config"] == "oas2"


def test_team_state_marks_stale(monkeypatch, tmp_path):
    monkeypatch.setattr(team_state, "data_path", lambda *parts: tmp_path.joinpath(*parts))
    write_state("solo", "oas1", {"role": "leader", "status": "running", "task": "Orochi"})
    path = team_state.state_path("solo", "oas1")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["updated"] = (datetime.now() - timedelta(minutes=10)).isoformat(timespec="seconds")
    path.write_text(json.dumps(payload), encoding="utf-8")

    states = read_team("solo")
    assert states["oas1"].get("stale") is True
    assert find_leader(states, "oas1") is None


def test_member_stands_by_when_leader_is_offline_or_resting(monkeypatch):
    import script as script_module
    from script import Script

    class Fake:
        config_name = "oas1"

        def __init__(self):
            self.calls = []
            self._team_state = {"status": "standby"}

        def _team_role(self):
            return "member"

        def _team_cfg(self):
            return TeamConfig(role=TeamRole.MEMBER, leader_config="oas2")

        def _team_code(self):
            return "oas2"

        def _team_write(self, status=None, task=None, task_started=None):
            self.calls.append(("write", status))

        def _loop_sleep(self, seconds):
            self.calls.append(("sleep", seconds))

        def _loop_run_task(self, task):
            self.calls.append(("run", task))
            return True

        def _loop_write_state(self, **kwargs):
            pass

    fake = Fake()
    monkeypatch.setattr(script_module, "read_team", lambda code: {})
    assert Script._team_follow(fake) is True
    assert ("sleep", 5) in fake.calls

    fake2 = Fake()
    resting = {"oas2": {"config": "oas2", "role": "leader", "status": "resting", "task": "", "task_started": ""}}
    monkeypatch.setattr(script_module, "read_team", lambda code: resting)
    assert Script._team_follow(fake2) is True
    assert ("sleep", 5) in fake2.calls


def test_member_waits_for_invite_instead_of_starting_team_task(monkeypatch):
    import script as script_module
    from script import Script

    class Fake:
        config_name = "oas1"

        def __init__(self):
            self.calls = []

        def _team_role(self):
            return "member"

        def _team_cfg(self):
            return TeamConfig(role=TeamRole.MEMBER, leader_config="oas2")

        def _team_code(self):
            return "oas2"

        def _loop_sleep(self, seconds):
            self.calls.append(("sleep", seconds))

        def _loop_run_task(self, task):
            self.calls.append(("run", task))
            return True

        def _team_watch_joined(self, leader_name, epoch):
            self.calls.append(("watch", leader_name))
            return False

    from types import SimpleNamespace
    fake = Fake()
    fake.config = SimpleNamespace(model=SimpleNamespace(orochi=object()))
    leader = {"oas2": {"config": "oas2", "role": "leader", "status": "running", "task": "Orochi", "task_started": "t1"}}
    monkeypatch.setattr(script_module, "read_team", lambda code: leader)
    assert Script._team_follow(fake) is True
    assert fake.calls == [("watch", "oas2"), ("sleep", 2)]


def test_read_team_rejects_unknown_status_and_dead_pid(monkeypatch, tmp_path):
    monkeypatch.setattr(team_state, "data_path", lambda *parts: tmp_path.joinpath(*parts))
    write_state("oas2", "oas2", {"role": "leader", "status": "weird", "task": ""})
    states = read_team("oas2")
    assert states["oas2"]["valid"] is False
    assert find_leader(states, "oas2") is None

    write_state("oas2", "oas2", {"role": "leader", "status": "running", "task": "Orochi"})
    path = team_state.state_path("oas2", "oas2")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["pid"] = 999999
    path.write_text(json.dumps(payload), encoding="utf-8")
    states = read_team("oas2")
    assert states["oas2"]["stale"] is True
    assert states["oas2"].get("dead_pid") is True


def test_member_reports_ready_when_leader_is_waiting(monkeypatch):
    import script as script_module
    from script import Script

    class Fake:
        config_name = "oas1"

        def __init__(self):
            self.calls = []
            self._team_state = {"status": "running", "task": "RealmRaid", "task_started": "t1"}

        def _team_role(self):
            return "member"

        def _team_cfg(self):
            return TeamConfig(role=TeamRole.MEMBER, leader_config="oas2")

        def _team_code(self):
            return "oas2"

        def _team_write(self, status=None, task=None, task_started=None):
            self.calls.append(("write", status))

        def _loop_sleep(self, seconds):
            self.calls.append(("sleep", seconds))

    fake = Fake()
    leader = {"oas2": {"config": "oas2", "role": "leader", "status": "waiting", "task": "", "task_started": "", "valid": True}}
    monkeypatch.setattr(script_module, "read_team", lambda code: leader)
    assert Script._team_follow(fake) is True
    assert fake.calls == [("write", "ready"), ("sleep", 2)]


def test_leader_waits_until_member_is_ready(monkeypatch):
    import time as time_module
    from types import SimpleNamespace

    import script as script_module
    from script import Script

    states = {"oas1": {"config": "oas1", "role": "member", "status": "running", "task": "RealmRaid", "valid": True}}

    class Fake:
        config_name = "oas2"

        def __init__(self):
            self.writes = []
            self.config = SimpleNamespace(
                script=SimpleNamespace(optimization=SimpleNamespace(schedule_mode="loop"))
            )

        def _team_role(self):
            return "leader"

        def _team_code(self):
            return "oas2"

        def _team_write(self, status=None, task=None, task_started=None):
            self.writes.append(status)

        def _team_heartbeat(self):
            pass

    def fake_sleep(_seconds):
        states["oas1"]["status"] = "ready"

    monkeypatch.setattr(script_module, "read_team", lambda code: states)
    monkeypatch.setattr(script_module, "time", SimpleNamespace(sleep=fake_sleep, time=time_module.time))

    fake = Fake()
    Script._team_wait_members_ready(fake)
    assert fake.writes == ["waiting"]


def test_apply_role_to_task_overrides_user_status_and_invite_wait():
    model = ConfigModel(config_name="template")

    assert apply_role_to_task(model.orochi, "member") == 1
    assert str(model.orochi.orochi_config.user_status.value) == "member"

    assert apply_role_to_task(model.evo_zone, "leader") == 1
    assert str(model.evo_zone.evo_zone_config.user_status.value) == "leader"

    assert extend_invite_wait(model.orochi, 30) == 1
    assert model.orochi.invite_config.wait_time.minute + model.orochi.invite_config.wait_time.hour * 60 == 30
    # 已经足够长时不重复修改
    assert extend_invite_wait(model.orochi, 30) == 0


def test_member_does_not_run_solo_schedule_while_leader_runs_it(monkeypatch):
    import script as script_module
    from script import Script
    from tasks.Script.config_team import TeamConfig, TeamRole

    class Fake:
        config_name = "oas1"

        def __init__(self):
            from types import SimpleNamespace
            self.calls = []
            self.config = SimpleNamespace(model=SimpleNamespace(duel=object()))
            self._team_state = {"status": "standby", "task": "", "task_started": ""}

        def _team_role(self):
            return "member"

        def _team_cfg(self):
            return TeamConfig(role=TeamRole.MEMBER, leader_config="oas2")

        def _team_code(self):
            return "oas2"

        def _schedule_ready_now(self, task):
            raise AssertionError("member should not check own solo schedule")

        def _run_due_scheduled(self):
            raise AssertionError("member should not run own due schedule")

        def _loop_run_task(self, task):
            self.calls.append(("run", task))
            return True

        def _loop_sleep(self, seconds):
            self.calls.append(("sleep", seconds))

    fake = Fake()
    leader = {"oas2": {"config": "oas2", "role": "leader", "status": "running", "task": "Duel", "task_started": "t1", "valid": True}}
    monkeypatch.setattr(script_module, "read_team", lambda code: leader)

    assert Script._team_follow(fake) is True
    assert fake.calls == [("sleep", 5)]


def test_member_reports_ready_without_running_own_pending_schedule(monkeypatch):
    import script as script_module
    from script import Script
    from tasks.Script.config_team import TeamConfig, TeamRole

    class Fake:
        config_name = "oas2"

        def __init__(self):
            self.calls = []
            self._team_state = {"status": "standby", "task": "", "task_started": ""}

        def _team_role(self):
            return "member"

        def _team_cfg(self):
            return TeamConfig(role=TeamRole.MEMBER, leader_config="oas3")

        def _team_code(self):
            return "oas2"

        def _team_write(self, status=None, task=None, task_started=None):
            self.calls.append(("write", status))

        def _pending_schedule_task(self):
            raise AssertionError("member should not run own pending schedule")

        def _loop_run_task(self, task):
            self.calls.append(("run", task))
            return True

        def _loop_sleep(self, seconds):
            self.calls.append(("sleep", seconds))

    fake = Fake()
    leader = {"oas3": {"config": "oas3", "role": "leader", "status": "waiting", "task": "", "task_started": "", "valid": True}}
    monkeypatch.setattr(script_module, "read_team", lambda code: leader)

    assert Script._team_follow(fake) is True
    assert fake.calls == [("write", "ready"), ("sleep", 2)]

def _realm_raid_fake(scheduler_enable=True):
    from types import SimpleNamespace
    from tasks.Script.config_team import TeamConfig, TeamRole

    class Fake:
        config_name = "oas1"

        def __init__(self):
            self.calls = []
            self.config = SimpleNamespace(
                model=SimpleNamespace(
                    realm_raid=SimpleNamespace(scheduler=SimpleNamespace(enable=scheduler_enable))
                )
            )
            self._team_state = {"status": "ready", "task": "", "task_started": ""}
            self._team_last_task = ""
            self._team_last_epoch = ""
            self._team_last_realm_run = 0.0

        def _team_role(self):
            return "member"

        def _team_cfg(self):
            return TeamConfig(role=TeamRole.MEMBER, leader_config="oas3", sync_break=True)

        def _team_code(self):
            return "oas2"

        def _team_write(self, status=None, task=None, task_started=None):
            self.calls.append(("write", status))
            if status is not None:
                self._team_state["status"] = status

        def _loop_run_task(self, task):
            self.calls.append(("run", task))
            self._team_state["status"] = "idle"
            return True

        def _loop_sleep(self, seconds):
            self.calls.append(("sleep", seconds))

    return Fake()


def test_member_runs_own_realm_raid_once_when_leader_runs_it(monkeypatch):
    import script as script_module
    from script import Script

    fake = _realm_raid_fake(scheduler_enable=True)
    leader = {"oas3": {"config": "oas3", "role": "leader", "status": "running",
                       "task": "RealmRaid", "task_started": "t1", "valid": True}}
    monkeypatch.setattr(script_module, "read_team", lambda code: leader)

    assert Script._team_follow(fake) is True
    assert fake.calls == [("run", "RealmRaid"), ("sleep", 2)]

    fake.calls.clear()
    assert Script._team_follow(fake) is True
    assert fake.calls == [("write", "standby"), ("sleep", 5)]

    # 新任务周期但仍在 5 分钟冷却内：不重复触发
    fake.calls.clear()
    leader["oas3"]["task_started"] = "t2"
    assert Script._team_follow(fake) is True
    assert fake.calls == [("sleep", 5)]


def test_member_skips_realm_raid_when_own_scheduler_disabled(monkeypatch):
    import script as script_module
    from script import Script

    fake = _realm_raid_fake(scheduler_enable=False)
    leader = {"oas3": {"config": "oas3", "role": "leader", "status": "running",
                       "task": "RealmRaid", "task_started": "t1", "valid": True}}
    monkeypatch.setattr(script_module, "read_team", lambda code: leader)

    assert Script._team_follow(fake) is True
    assert fake.calls == [("write", "standby"), ("sleep", 5)]
