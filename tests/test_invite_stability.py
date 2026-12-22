import tasks.Component.GeneralInvite.general_invite as gi
from tasks.Component.GeneralInvite.general_invite import GeneralInvite


class _NeverReachedTimer:
    def __init__(self, *_args, **_kwargs):
        pass

    def start(self):
        pass

    def reached(self):
        return False


class _ReachedTimer:
    def __init__(self, *_args, **_kwargs):
        self.calls = 0

    def start(self):
        pass

    def reached(self):
        self.calls += 1
        return self.calls >= 1


def test_invite_friend_exits_when_room_full_and_invite_dialog_closed(monkeypatch):
    monkeypatch.setattr(gi, "Timer", _ReachedTimer)
    task = object.__new__(GeneralInvite)
    task.screenshot = lambda: None
    task.appear = lambda target, *args, **kwargs: False
    task.appear_then_click = lambda target, *args, **kwargs: False

    assert task.invite_friend("oas1") is False


def test_exit_room_stops_after_leaving_without_extra_back_click(monkeypatch):
    monkeypatch.setattr(gi, "Timer", _NeverReachedTimer)
    frames = [
        {"room": True, "confirm": False, "back": True},
        {"room": True, "confirm": True, "back": False},
        {"room": False, "confirm": False, "back": True},
    ]
    state = {"index": -1, "back_clicks": 0, "confirm_clicks": 0}
    task = object.__new__(GeneralInvite)

    def screenshot():
        state["index"] = min(state["index"] + 1, len(frames) - 1)

    def current():
        if state["index"] < 0:
            return {"room": True, "confirm": False, "back": False}
        return frames[state["index"]]

    def appear(target, *args, **kwargs):
        frame = current()
        if target is GeneralInvite.I_UI_CONFIRM:
            return frame["confirm"]
        if target is GeneralInvite.I_BACK_YELLOW:
            return frame["back"]
        return False

    def appear_then_click(target, *args, **kwargs):
        if target is GeneralInvite.I_UI_CONFIRM and current()["confirm"]:
            state["confirm_clicks"] += 1
            return True
        if target is GeneralInvite.I_BACK_YELLOW and current()["back"]:
            state["back_clicks"] += 1
            return True
        return False

    task.screenshot = screenshot
    task.is_in_room = lambda is_screenshot=True: current()["room"]
    task.appear = appear
    task.appear_then_click = appear_then_click
    task.wait_until_appear = lambda *args, **kwargs: None

    assert task.exit_room() is True
    assert state["confirm_clicks"] == 1
    assert state["back_clicks"] == 1


def test_exit_room_times_out_instead_of_looping_forever(monkeypatch):
    class _TimeoutTimer:
        def __init__(self, *_args, **_kwargs):
            self.calls = 0

        def start(self):
            pass

        def reached(self):
            self.calls += 1
            return self.calls >= 3

    monkeypatch.setattr(gi, "Timer", _TimeoutTimer)
    task = object.__new__(GeneralInvite)
    task.screenshot = lambda: None
    task.is_in_room = lambda is_screenshot=True: True
    task.appear = lambda target, *args, **kwargs: False
    task.appear_then_click = lambda target, *args, **kwargs: False
    task.wait_until_appear = lambda *args, **kwargs: None

    assert task.exit_room() is True
