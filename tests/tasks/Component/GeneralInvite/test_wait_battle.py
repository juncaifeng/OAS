from datetime import time

from tasks.Component.GeneralInvite.general_invite import GeneralInvite


def _make_task(states, appear=None):
    """states[0] 只是占位：wait_battle 每轮先 screenshot()，然后读取下一帧。"""
    task = object.__new__(GeneralInvite)
    cursor = {"i": 0}

    def screenshot():
        cursor["i"] += 1

    def current():
        return states[min(cursor["i"], len(states) - 1)]

    task.screenshot = screenshot
    task.appear = appear or (lambda *args, **kwargs: False)
    task.appear_then_click = lambda *args, **kwargs: False
    task.is_in_room = lambda is_screenshot=True: current()["room"]
    task.is_in_battle = lambda is_screenshot=True: current()["battle"]
    task.is_in_prepare = lambda is_screenshot=True: current()["prepare"]
    task.check_then_accept = lambda: False
    task.exit_room = lambda: None
    return task, cursor


ROOM = {"room": True, "battle": False, "prepare": False}
TRANSITION = {"room": False, "battle": False, "prepare": False}
BATTLE = {"room": False, "battle": True, "prepare": False}


def test_wait_battle_does_not_treat_transition_frame_as_battle_start():
    # 在房间等待 -> 结算后的转场（既不在房间也还没进战斗）-> 真正进入战斗
    task, cursor = _make_task([None, ROOM, TRANSITION, BATTLE])

    assert task.wait_battle(time(0, 0, 5)) is True
    assert cursor["i"] == 3


def test_wait_battle_accepts_reinvite_while_waiting_in_room():
    task, cursor = _make_task([None, ROOM, ROOM, BATTLE])
    calls = {"accept": 0}

    def accept():
        calls["accept"] += 1
        return calls["accept"] <= 2

    task.check_then_accept = accept

    assert task.wait_battle(time(0, 0, 5)) is True
    assert calls["accept"] >= 2
    assert cursor["i"] == 3


def test_wait_battle_returns_false_when_room_is_destroyed():
    task, _ = _make_task([None, ROOM])
    task.appear = lambda target, *args, **kwargs: target is GeneralInvite.I_GI_HOME

    assert task.wait_battle(time(0, 0, 5)) is False


def test_is_in_room_rejects_waiting_for_leader_invite_lobby():
    task = object.__new__(GeneralInvite)
    task.screenshot = lambda: None
    task.appear = lambda target, *args, **kwargs: target is GeneralInvite.I_GI_WAIT_INVITE

    assert task.is_in_room() is False
