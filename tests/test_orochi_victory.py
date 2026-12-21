from types import SimpleNamespace

from tasks.Orochi.script_task import ScriptTask


class _Device:
    def stuck_record_add(self, *args):
        pass

    def click_record_clear(self):
        pass


class _FakeTask:
    def __init__(self):
        self.device = _Device()
        self.screenshots = 0
        self.victory_visible = True
        self.ghost_visible = False
        self.victory_clicks = []
        self.reward_clicks = []
        for attr in (
            "I_WIN", "I_VICTORY", "I_GREED_GHOST", "I_REWARD", "I_OVER_GHOST", "I_FALSE",
        ):
            setattr(self, attr, SimpleNamespace(name=attr))
        for attr in ("C_WIN_1", "C_WIN_2", "C_WIN_3", "C_REWARD_1", "C_REWARD_2", "C_REWARD_3"):
            setattr(self, attr, SimpleNamespace(name=attr))

    def screenshot(self):
        self.screenshots += 1
        if self.screenshots > 50:
            raise AssertionError("battle_wait stuck: victory screen was not clicked")

    def appear(self, rule, **kwargs):
        name = rule.name
        if name == "I_GREED_GHOST":
            return self.ghost_visible
        if name == "I_VICTORY":
            return self.victory_visible
        return False

    def appear_then_click(self, rule, action=None, **kwargs):
        name = rule.name
        if name == "I_VICTORY" and self.victory_visible:
            self.victory_clicks.append((action.name, kwargs))
            self.victory_visible = False
            self.ghost_visible = True
            return True
        return False

    def wait_until_appear(self, rule, **kwargs):
        return self.ghost_visible

    def click(self, rule, **kwargs):
        self.reward_clicks.append(rule.name)
        self.ghost_visible = False
        return True

    def random_click_swipt(self):
        pass

    def ui_click_until_disappear(self, rule):
        pass


def test_orochi_battle_wait_clicks_victory_screen():
    task = _FakeTask()

    assert ScriptTask.battle_wait(task, False) is True
    assert task.victory_clicks
    assert task.victory_clicks[0][0].lower().startswith("c_win_")
    assert task.victory_clicks[0][1]["interval"] == 0.8
    assert task.reward_clicks
