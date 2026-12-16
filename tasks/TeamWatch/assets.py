# This Python file uses the following encoding: utf-8
"""Assets for the hidden TeamWatch standby task."""
from module.atom.ocr import RuleOcr


class TeamWatchAssets:
    # 战斗结束后的“点击屏幕继续”结算界面；待命时如果不点掉，邀请弹窗可能不会出现
    O_CLICK_TO_CONTINUE = RuleOcr(
        roi=(420, 655, 440, 60),
        area=(420, 655, 440, 60),
        mode="Full",
        method="Default",
        keyword="点击屏幕继续",
        name="click_to_continue",
    )
