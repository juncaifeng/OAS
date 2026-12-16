# This Python file uses the following encoding: utf-8
"""队员待命：等待队长邀请，只负责接受邀请并确认进队。

循环模式下的队员不会直接启动组队任务，而是先由这个隐藏任务轮询邀请，
避免队长休息/离线时队员在成员任务里空等，被设备卡死检测误判成游戏重启。
"""
import json
import time
from datetime import datetime

from module.exception import TaskEnd
from module.runtime import data_path
from tasks.Component.GeneralInvite.general_invite import GeneralInvite
from tasks.GameUi.game_ui import GameUi
from tasks.TeamWatch.assets import TeamWatchAssets


class ScriptTask(GeneralInvite, GameUi, TeamWatchAssets):
    # 单次待命时长（秒）；由调度器循环调用
    WATCH_SECONDS = 12

    def run(self):
        deadline = time.time() + self.WATCH_SECONDS
        joined = False
        try:
            while time.time() < deadline:
                self.screenshot()
                if self.is_in_room(is_screenshot=False):
                    joined = True
                    break
                if self.check_then_accept():
                    joined = True
                    break
                # 结算界面（点击屏幕继续）会挡住邀请弹窗：待命时顺手点掉
                if self.ocr_appear_click(self.O_CLICK_TO_CONTINUE, interval=2):
                    continue
                time.sleep(0.2)
        except Exception:
            joined = False
        marker = data_path('log', f'team_watch_{self.config.config_name}.json')
        try:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(json.dumps({
                'joined': joined,
                'time': datetime.now().isoformat(timespec='seconds'),
            }, ensure_ascii=False), encoding='utf-8')
        except Exception:
            pass
        raise TaskEnd
