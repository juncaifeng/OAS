from tasks.Component.GeneralInvite.general_invite import GeneralInvite


class _InRoom:
    def is_in_room(self, is_screenshot=True):
        return True

    def appear(self, *args, **kwargs):
        raise AssertionError("already in room should not process invite popup again")


def test_check_then_accept_ignores_duplicate_invite_in_room():
    assert GeneralInvite.check_then_accept(_InRoom()) is False
