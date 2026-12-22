# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey

from functools import wraps

from module.runtime import ensure_runtime_data

ensure_runtime_data()

import zerorpc
import zmq
import msgpack
import random
import re
import cv2
import time
import os
import inflection
import asyncio
import json

from datetime import date
import threading
from typing import Callable
from datetime import datetime, timedelta
from pathlib import Path
from cached_property import cached_property
from pydantic import BaseModel, ValidationError
from threading import Thread
from multiprocessing.queues import Queue


from module.base.loop import compare_value, wait_after_poll
from module.base.rest import evaluate_rest, jitter_absolute, should_skip_rest_for_follow
from module.base.window import (
    in_window,
    in_window_prelude,
    next_window_start,
    schedule_window_contains,
    next_schedule_window_start,
    schedule_prelude_active,
)
from module.base.run_history import record_run, record_skip, trim_history
from module.team.state import write_state as write_team_state, read_team, resolve_team_code, find_leader, fresh_members
from module.team.roles import apply_role_to_task, extend_invite_wait, TEAM_TASK_KEYS
from module.config.utils import convert_to_underscore
from module.runtime import data_path
from module.config.config import Config
from module.config.config_model import ConfigModel
from module.config.instance_guard import InstanceGuard
from module.config.anti_ban import AntiBanGuard
from module.device.device import Device
from module.device.env import IS_WINDOWS
from module.base.utils import load_module
from module.base.decorator import del_cached_property
from module.logger import logger
from module.exception import *
from module.server.i18n import I18n
from module.ocr.rpc import ensure_ocr_server_started



_log_switch_lock = threading.Lock()#线程锁


class Script:
    def __init__(self, config_name: str ='oas') -> None:
        logger.hr('Start', level=0)
        self.server = None
        self.state_queue: Queue = None
        self._emulator_down = False
        self.gui_update_task: Callable = None  # 回调函数, gui进程注册当每次config更新任务的时候更新gui的信息
        self.config_name = config_name
        # Skip first restart
        self.is_first_task = True
        # Failure count of tasks
        # Key: str, task name, value: int, failure count
        self.failure_record = {}
        # 运行loop的线程
        self.loop_thread: Thread = None
        # 循环调度已完成的轮数（max_cycles 用）
        self._loop_cycle_index: int = 0
        # 循环模式下已优先执行过的定时任务，避免对方没有推进 next_run 时反复执行
        self._due_guard: dict[str, datetime] = {}
        # 跳过记录的去重表
        self._skip_guard: dict[tuple[str, str], datetime] = {}
        # 队伍协同状态
        self._team_state: dict = {'status': 'idle', 'task': '', 'task_started': ''}
        self._team_last_epoch: str = ''
        self._team_last_task: str = ''
        self._team_heartbeat_thread: Thread = None
        self._team_cache: dict = {'role': 'none', 'team_code': '', 'leader_config': ''}
        trim_history(config_name)
        # 跨进程排队管理器（仅在 queue_mode=True 时初始化）
        self.instance_guard: InstanceGuard = None
        self.anti_ban_guard: AntiBanGuard = AntiBanGuard()

    @cached_property
    def config(self) -> "Config":
        try:
            from module.config.config import Config
            config = Config(config_name=self.config_name)
            return config
        except RequestHumanTakeover:
            logger.critical('Request human takeover')
            exit(1)
        except Exception as e:
            logger.exception(e)
            exit(1)

    @cached_property
    def device(self) -> "Device":
        try:
            from module.device.device import Device
            device = Device(config=self.config)
            return device
        except RequestHumanTakeover:
            logger.critical('Request human takeover')
            exit(1)
        except Exception as e:
            logger.exception(e)
            exit(1)

    @cached_property
    def checker(self):
        """
        占位函数，在alas中是检查服务器是否正常的
        :return:
        """
        return None

    def save_error_log(self):
        """
        Save last 60 screenshots in ./log/error/<timestamp>
        Save logs to ./log/error/<timestamp>/log.txt
        """
        from module.base.utils import save_image
        from module.handler.sensitive_info import (handle_sensitive_image,
                                                   handle_sensitive_logs)
        if not self.config.script.error.save_error:
            return
        error_root = data_path('log', 'error')
        error_root.mkdir(parents=True, exist_ok=True)
        folder = error_root / str(int(time.time() * 1000))
        folder.mkdir()
        logger.warning(f'Saving error: {folder}')
        logger.info('保存详细错误的日志和截图到路径:')
        logger.info(str(folder))
        for data in self.device.screenshot_deque:
            image_time = datetime.strftime(data['time'], '%Y-%m-%d_%H-%M-%S-%f')
            image = handle_sensitive_image(data['image'])
            save_image(image, folder / f'{image_time}.png')
        with open(logger.log_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()
            start = 0
            for index, line in enumerate(lines):
                line = line.strip(' \r\t\n')
                if re.match('^═{15,}$', line):
                    start = index
            lines = lines[start - 2:]
            lines = handle_sensitive_logs(lines)
        with open(folder / 'log.txt', 'w', encoding='utf-8') as f:
            f.writelines(lines)

    def init_server(self, port: int) -> int:
        """
        初始化zerorpc服务，返回端口号
        :return:
        """
        self.server = zerorpc.Server(self)
        try:
            self.server.bind(f'tcp://127.0.0.1:{port}')
            return port
        except zmq.error.ZMQError:
            logger.error(f"Ocr server cannot bind on port {port}")
            return None

    def run_server(self) -> None:
        """
        启动zerorpc服务
        :return:
        """
        self.server.run()

    def gui_args(self, task: str) -> str:
        """
        获取给gui显示的参数
        :return:
        """
        return self.config.gui_args(task=task)

    def gui_menu(self) -> str:
        """
        获取给gui显示的菜单
        :return:
        """
        return self.config.gui_menu

    def gui_task(self, task: str) -> str:
        """
        获取给gui显示的任务 的参数的具体值
        :return:
        """
        return self.config.model.gui_task(task=task)

    def gui_set_task(self, task: str, group: str, argument: str, value) -> bool:
        """
        设置给gui显示的任务 的参数的具体值
        :return:
        """
        # 验证参数
        task = convert_to_underscore(task)
        group = convert_to_underscore(group)
        argument = convert_to_underscore(argument)
        # pandtic验证
        if isinstance(value, str):
            if len(value) == 8:
                try:
                    value = datetime.strptime(value, '%H:%M:%S').time()
                except ValueError:
                    pass


        path = f'{task}.{group}.{argument}'
        task_object = getattr(self.config.model, task, None)
        group_object = getattr(task_object, group, None)
        argument_object = getattr(group_object, argument, None)

        if argument_object is None:
            logger.error(f'Set arg {task}.{group}.{argument}.{value} failed')
            return False

        try:
            setattr(group_object, argument, value)
            argument_object = getattr(group_object, argument, None)
            logger.info(f'Set arg {task}.{group}.{argument}.{argument_object}')
            self.config.save()  # 我是没有想到什么方法可以使得属性改变自动保存的
            return True
        except ValidationError as e:
            logger.error(e)
            return False

    @zerorpc.stream
    def gui_mirror_image(self):
        """
        获取给gui显示的镜像
        :return: cv2的对象将 numpy 数组转换为字节串。接下来MsgPack 进行序列化发送方将图像数据转换为字节串
        """
        # return msgpack.packb(cv2.imencode('.jpg', self.device.screenshot())[1].tobytes())
        img = cv2.cvtColor(self.device.screenshot(), cv2.COLOR_RGB2BGR)
        self.device.stuck_record_clear()
        ret, buffer = cv2.imencode('.jpg', img)
        yield buffer.tobytes()

    def _gui_update_tasks(self) -> None:
        """
        获取更新任务后 pending waiting 的任务 和 当前的任务的数据。打包给gui显示
        :return:
        """
        data = {}
        pending = []
        waiting = []
        task = {}
        if self.config.task is not None and self.config.task.next_run < datetime.now():
            task["name"] = self.config.task.command
            task["next_run"] = str(self.config.task.next_run)
        data["task"] = task

        for p in self.config.pending_task[1:]:
            item = {"name": p.command, "next_run": str(p.next_run)}
            pending.append(item)

        for w in self.config.waiting_task:
            item = {"name": w.command, "next_run": str(w.next_run)}
            waiting.append(item)


        data["pending"] = pending
        data["waiting"] = waiting

        if self.gui_update_task is not None:
            self.gui_update_task(data)

    def _gui_set_status(self, status: str) -> None:
        """
        设置给gui显示的状态
        :param status: 可以在gui中显示的状态 有 "Init", "Empty"(不显示), "Run"(运行中), "Error", "Free"(空闲)
        :return:
        """
        data = {"status": status}
        if self.gui_update_task is not None:
            self.gui_update_task(data)

    def gui_task_list(self) -> str:
        """
        获取给gui显示的任务列表
        :return:
        """
        return json.dumps(self.config.model.task_summary())

    def _release_token_before_wait(func):
        @wraps(func)
        def wrapper(self, future):
            if self.instance_guard and self.instance_guard.should_release(
                pending_task=self.config.pending_task,
                waiting_task=self.config.waiting_task,
                idle_threshold_minutes=self.config.script.optimization.queue_idle_threshold
            ):
                self.instance_guard.release()
            return func(self, future)
        return wrapper

    @_release_token_before_wait
    def wait_until(self, future):
        """
        Wait until a specific time.

        Args:
            future (datetime):

        Returns:
            bool: True if wait finished, False if config changed.
        """
        future = future + timedelta(seconds=1)
        self.config.start_watching()
        while 1:
            if datetime.now() > future:
                return True
            # if self.stop_event is not None:
            #     if self.stop_event.is_set():
            #         logger.info("Update event detected")
            #         logger.info(f"[{self.config_name}] exited. Reason: Update")
            #         exit(0)

            time.sleep(5)

            if self.config.should_reload():
                return False

    def get_next_task(self) -> str:
        """
        获取下一个任务的名字, 大驼峰。
        :return:
        """
        while True:
            task = self.config.get_next()
            self.config.task = task
            if self.state_queue:
                self.state_queue.put({"schedule": self.config.get_schedule_data()})
            now = datetime.now()
            antiban_wake = self.anti_ban_guard.wake_time(now, self.config.script.anti_ban)
            if antiban_wake is not None:
                task.next_run = max(task.next_run, antiban_wake)
            if not self._try_acquire_queue_token():
                del_cached_property(self, "config")
                continue
            # 任务时间到了返回任务名称
            if task.next_run <= now:
                return task.command
            # 根据策略执行等待逻辑
            if not self._handle_wait_during_idle(task.next_run):
                # 若等待被打断, 则刷新配置
                del_cached_property(self, "config")

    def _try_acquire_queue_token(self) -> bool:
        """
        尝试获取排队执行权。
        如果排队模式未启用，返回 True。
        如果排队模式启用但未能获取到执行权，进入等待循环直到获取成功或配置变更。

        Returns:
            True: 获取得执行权，可以执行任务
            False: 等待被配置变更打断，调用方应重新加载配置后重试
        """
        # 是否开启排队模式
        if not self.config.script.optimization.queue_mode:
            if self.instance_guard:
                self.instance_guard.remove_from_queue()
                self.instance_guard = None
            return True

        # 懒加载instance_guard
        if self.instance_guard is None:
            try:
                self.instance_guard = InstanceGuard(self.config_name)
                logger.info(f"[Queue] Queue mode enabled for '{self.config_name}'")
            except Exception:
                self.instance_guard = None
                return True

        # 尝试获取执行权
        if self.instance_guard.try_acquire():
            return True

        # 执行权获取失败，关闭模拟器并进入等待循环
        logger.info(f"[Queue] '{self.config_name}' waiting for execution token...")
        if (self.config.script.optimization.when_task_queue_empty == 'close_game'
                and not self._emulator_down
                and 'device' in self.__dict__):
            try:
                self.device.emulator_stop()
                self._emulator_down = True
                logger.info(f"[Queue] Emulator closed during queue wait")
            except Exception:
                pass
        self.config.start_watching()
        while True:
            time.sleep(30)

            if self.config.should_reload():
                logger.info(f"[Queue] Config changed, re-evaluating")
                return False

            if self.instance_guard.try_acquire():
                return True

    def _handle_wait_during_idle(self, next_run: datetime) -> bool:
        """
        处理任务空闲期间的行为策略
        :param next_run: 下一个任务的时间
        :return: True 表示等待成功完成, False 表示等待被中断
        """
        method = self.config.script.optimization.when_task_queue_empty
        strategy_map = {
            "close_game": self._wait_close_game,
            "goto_main": self._wait_goto_main,
        }
        func = strategy_map.get(method)
        if func is None:
            logger.warning(f"Invalid Optimization_WhenTaskQueueEmpty: {method}, fallback to stay_there")
            func = self._wait_stay_there
        return func(next_run)

    @staticmethod
    def _time_to_timedelta(value) -> timedelta:
        if value is None:
            return timedelta(0)
        return timedelta(hours=value.hour, minutes=value.minute, seconds=value.second)

    def _wait_until_with_emulator_preheat(self, next_run: datetime) -> bool:
        """Wait until next_run; if emulator is down, preheat startup before next task."""
        if not self._emulator_down:
            return self.wait_until(next_run)

        startup_lead = self._time_to_timedelta(self.config.script.optimization.emulator_startup_lead_time)
        now = datetime.now()
        wake_time = next_run - startup_lead if startup_lead > timedelta(0) else next_run
        if wake_time < now:
            wake_time = now

        now = datetime.now()
        if wake_time > now:
            logger.info(f"Wait before wake emulator: {wake_time.strftime('%Y-%m-%d %H:%M:%S')}")
            if not self.wait_until(wake_time):
                return False

        if self._emulator_down:
            logger.info("Wake emulator before next task")
            if not self._try_acquire_queue_token():
                return False
            self.device = Device(self.config)
            self._emulator_down = False

        if wake_time < next_run:
            return self.wait_until(next_run)
        return True

    def _wait_close_game(self, next_run: datetime) -> bool:
        if self._emulator_down:
            logger.info("Emulator is down, skip close_game/goto_main action and wait with preheat")
            return self._wait_until_with_emulator_preheat(next_run)

        close_game_wait_duration = self.config.script.optimization.close_game_wait_duration
        close_game_wait = self._time_to_timedelta(close_game_wait_duration)
        close_emulator_wait_duration = self.config.script.optimization.close_emulator_wait_duration
        close_emulator_wait = self._time_to_timedelta(close_emulator_wait_duration)

        if close_emulator_wait > timedelta(0) and next_run > datetime.now() + close_emulator_wait:
            logger.info("Close emulator during wait")
            self.device.emulator_stop()
            self._emulator_down = True

            if not self._wait_until_with_emulator_preheat(next_run):
                return False

            self.run("Restart")
            return True

        if close_game_wait <= timedelta(0):
            logger.info("Close game during wait")
            self.device.app_stop()
            self.device.release_during_wait()
            if not self.wait_until(next_run):
                return False
            self.run("Restart")
            return True

        if next_run > datetime.now() + close_game_wait:
            logger.info("Close game during wait")
            self.device.app_stop()
            self.device.release_during_wait()
            if not self.wait_until(next_run):
                return False
            self.run("Restart")
            return True

        logger.info("Wait without closing game (close_game wait duration not reached)")
        self.device.release_during_wait()
        if not self.wait_until(next_run):
            return False
        return True

    def _wait_goto_main(self, next_run: datetime) -> bool:
        if self._emulator_down:
            logger.info("Emulator is down, skip goto_main and wait with preheat")
            return self._wait_until_with_emulator_preheat(next_run)

        close_emulator_wait_duration = self.config.script.optimization.close_emulator_wait_duration
        close_emulator_wait = self._time_to_timedelta(close_emulator_wait_duration)
        if close_emulator_wait > timedelta(0) and next_run > datetime.now() + close_emulator_wait:
            logger.info("Close emulator during wait")
            self.device.emulator_stop()
            self._emulator_down = True

            if not self._wait_until_with_emulator_preheat(next_run):
                return False

            self.run("Restart")
            return True

        logger.info("Goto main page during wait")
        self.run("GotoMain")
        self.device.release_during_wait()
        return self.wait_until(next_run)

    def _wait_stay_there(self, next_run: datetime) -> bool:
        if self._emulator_down:
            logger.info("Stay_there during wait (emulator is down, with preheat)")
            return self._wait_until_with_emulator_preheat(next_run)

        logger.info("Stay_there (no action) during wait")
        self.device.release_during_wait()
        return self.wait_until(next_run)

    def exception_handler(self, e: Exception, command: str) -> None:
        # 处理御魂溢出
        from tasks.Utils.post_diagnotor import PostDiagnotor, AnalyzeType
        image = getattr(self.device, 'image', None)
        # image为None则不做处理
        if image is None:
            return
        analyse_type = PostDiagnotor().handle(e=e, command=command, image=image)
        if analyse_type == AnalyzeType.SoulOverflow:
            self.config.task_call('SoulsTidy')
            time.sleep(1)

    # ------------------------------------------------------------------ rest schedule
    def _rest_write_state(self, state: dict) -> None:
        payload = {
            'updated': datetime.now().isoformat(timespec='seconds'),
            'allowed': bool(state.get('allowed')),
            'status': state.get('status'),
            'work_minutes': state.get('work_minutes', 0),
            'break_minutes': state.get('break_minutes', 0),
            'window_start': state.get('window_start').isoformat(timespec='seconds') if state.get('window_start') else None,
            'window_end': state.get('window_end').isoformat(timespec='seconds') if state.get('window_end') else None,
            'next_at': state.get('next_at').isoformat(timespec='seconds') if state.get('next_at') else None,
        }
        try:
            path = data_path('log', f'rest_state_{self.config_name}.json')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        except Exception as error:
            logger.warning(f'Rest state write failed: {error}')

    def _rest_sleep(self, until: datetime) -> None:
        """Sleep until the schedule allows work again, staying reload-friendly."""
        while True:
            remaining = (until - datetime.now()).total_seconds()
            if remaining <= 0:
                return
            time.sleep(min(30, remaining))
            if self.config.should_reload():
                del_cached_property(self, 'config')
            self._rest_write_state(evaluate_rest(datetime.now(), self.config.script.rest))

    def _rest_gate(self) -> bool:
        """Return True when the forced rest schedule allows running now."""
        state = evaluate_rest(datetime.now(), self.config.script.rest)
        if self._follows_leader():
            # 跟随队长的队员：作息由队长的状态驱动，避免队员在夜间被自己的作息锁死而错过邀请
            self._rest_write_state({**state, 'allowed': True, 'status': 'follow'})
            return True
        self._rest_write_state(state)
        if state['allowed']:
            return True
        self._team_write('standby' if self._team_role() == 'member' else 'resting', '', '')
        next_at = state.get('next_at')
        logger.info(f"Rest schedule: {state.get('status')}, next at {next_at}")
        if next_at is not None:
            self._rest_sleep(next_at)
        else:
            time.sleep(60)
        return False

    def _wait_rest(self) -> None:
        """Block until the rest schedule allows work again."""
        while not self._rest_gate():
            pass

    # ------------------------------------------------------------------ scheduled windows
    def _record_skip(self, task: str, reason: str) -> None:
        """跳过事件去重后写入运行历史（同一任务/原因 30 分钟内只记一次）。"""
        now = datetime.now()
        key = (task, reason)
        last = self._skip_guard.get(key)
        if last is not None and (now - last).total_seconds() < 1800:
            return
        self._skip_guard[key] = now
        mode = getattr(self.config.script.optimization.schedule_mode, 'value',
                       self.config.script.optimization.schedule_mode)
        record_skip(self.config_name, task, mode, reason)
        cutoff = now - timedelta(hours=6)
        self._skip_guard = {item: at for item, at in self._skip_guard.items() if at >= cutoff}

    def _effective_schedule_windows(self):
        try:
            from tasks.Script.config_schedule import effective_schedule_windows
            return effective_schedule_windows(self.config.script.scheduled.windows)
        except Exception:
            return []

    def _schedule_windows_for(self, task: str):
        key = convert_to_underscore(str(task or '').strip())
        if not key:
            return []
        return [
            item for item in self._effective_schedule_windows()
            if item.enable and convert_to_underscore(str(item.task or '').strip()) == key
        ]

    def _schedule_card_id(self, item) -> str:
        return str(getattr(item, 'preset_id', '') or f'{item.task}:{item.start}-{item.end}')

    def _schedule_remaining(self, item) -> int | None:
        """返回当前周期剩余次数；None 表示不限次数。"""
        try:
            count = int(getattr(item, 'count', 0) or 0)
            if count <= 0:
                return None
            from module.base.schedule_progress import used_count
            period = str(getattr(item, 'period', 'daily') or 'daily')
            used = used_count(self.config_name, self._schedule_card_id(item), period)
            return max(0, count - used)
        except Exception:
            return None

    def _pending_schedule_task(self) -> str:
        """返回当前窗口内待执行的个人日程任务（排除组队任务）。"""
        try:
            model = self.config.model
        except Exception:
            return ''
        now = datetime.now()
        for item in self._effective_schedule_windows():
            task = str(item.task or '').strip()
            if not item.enable or not task:
                continue
            if not schedule_window_contains(now, item.start, item.end, item.days, item.all_day):
                continue
            if self._schedule_remaining(item) == 0:
                continue
            key = convert_to_underscore(task)
            if key in TEAM_TASK_KEYS:
                continue
            task_model = getattr(model, key, None)
            if task_model is None:
                continue
            scheduler = getattr(task_model, 'scheduler', None)
            if scheduler is not None:
                if not getattr(scheduler, 'enable', False):
                    continue
                next_run = getattr(scheduler, 'next_run', None)
                if next_run is not None:
                    try:
                        if next_run > now:
                            continue
                    except TypeError:
                        pass
            if task in getattr(self, '_due_guard', {}):
                continue
            return task
        return ''

    def _schedule_ready_now(self, task: str) -> bool:
        """当前任务是否有已启用、在窗口内且还有次数的日程。"""
        now = datetime.now()
        for item in self._schedule_windows_for(task):
            if schedule_window_contains(now, item.start, item.end, item.days, item.all_day) \
                    and self._schedule_remaining(item) != 0:
                return True
        return False

    def _window_ready(self, task: str) -> bool:
        """窗口/次数不满足时不执行，并把 next_run 顺延到下一次可用时间。"""
        windows = self._schedule_windows_for(task)
        if not windows:
            return True
        now = datetime.now()
        available = [item for item in windows if self._schedule_remaining(item) != 0]
        if not available:
            from module.base.schedule_progress import next_period_reset
            periods = {str(getattr(item, 'period', 'daily') or 'daily') for item in windows}
            target = min(next_period_reset(period, now) for period in periods)
            logger.info(f'Schedule quota reached: `{task}` postponed to {target}')
            self._record_skip(task, '日程次数已用完')
            self.config.task_delay(task=task, success=True, target=target)
            return False
        if any(schedule_window_contains(now, item.start, item.end, item.days, item.all_day) for item in available):
            return True
        target = min(
            next_schedule_window_start(now, item.start, item.end, item.days, item.all_day)
            for item in available
        )
        label = '/'.join(f'{item.start}-{item.end}' for item in available)
        logger.info(f'Schedule window {label}: `{task}` postponed to {target}')
        self._record_skip(task, f'窗口外（{label}）')
        self.config.task_delay(task=task, success=True, target=target)
        return False

    def _schedule_record_run(self, task_name: str, success: bool) -> None:
        """成功执行日程任务后累计当前生效日程的次数。"""
        if not success:
            return
        try:
            from module.base.schedule_progress import record_success
            now = datetime.now()
            matched = [
                item for item in self._schedule_windows_for(task_name)
                if schedule_window_contains(now, item.start, item.end, item.days, item.all_day)
            ]
            for item in matched:
                if int(getattr(item, 'count', 0) or 0) <= 0:
                    continue
                record_success(self.config_name, self._schedule_card_id(item), item.period)
        except Exception as error:
            logger.warning(f'Schedule progress record failed: {error}')

    def _schedule_prepare_next_run(self, task_name: str) -> None:
        """当前日程还有剩余次数且仍在窗口内时，安排下一次执行。"""
        try:
            now = datetime.now()
            active = []
            for item in self._schedule_windows_for(task_name):
                if not schedule_window_contains(now, item.start, item.end, item.days, item.all_day):
                    continue
                remaining = self._schedule_remaining(item)
                if remaining is not None and remaining > 0:
                    active.append(item)
            if not active:
                return
            key = convert_to_underscore(str(task_name or ''))
            self._due_guard = {
                task: at for task, at in self._due_guard.items()
                if convert_to_underscore(str(task)) != key
            }
            self.config.task_delay(
                task=task_name,
                success=True,
                target=now + timedelta(seconds=30),
                server=False,
            )
        except Exception as error:
            logger.warning(f'Schedule prepare next run failed: {error}')

    def _scheduled_prelude_active(self) -> bool:
        """是否处于某个日程窗口开始前的抢占区间。"""
        now = datetime.now()
        for item in self._effective_schedule_windows():
            if not item.enable or not str(item.task or '').strip():
                continue
            if schedule_prelude_active(now, item.start, item.end, item.days, item.lead_minutes, item.all_day):
                return True
        return False

    def _due_scheduled_task(self) -> str | None:
        """循环模式下，返回已经到点、应当优先执行的定时任务。"""
        now = datetime.now()
        due = []
        for task, item in self.config.model.task_summary().items():
            if task == 'Restart' or not item.get('enable'):
                continue
            if task in self._due_guard:
                continue
            try:
                next_run = datetime.fromisoformat(str(item.get('next_run')))
            except ValueError:
                continue
            if next_run <= now:
                due.append((next_run, task))
        return sorted(due)[0][1] if due else None

    # ------------------------------------------------------------------ team coordination
    def _team_cfg(self):
        try:
            return self.config.script.team
        except Exception:
            return None

    def _team_role(self) -> str:
        cfg = self._team_cfg()
        if cfg is None:
            return 'none'
        return getattr(cfg.role, 'value', cfg.role) or 'none'

    def _follows_leader(self) -> bool:
        """是否作为队员跟随指定队长（此时自己的作息时间不生效）。"""
        cfg = self._team_cfg()
        if cfg is None:
            return False
        return should_skip_rest_for_follow(
            self._team_role(),
            getattr(cfg, 'follow_leader', True),
            getattr(cfg, 'leader_config', ''),
        )

    def _team_code(self) -> str:
        cfg = self._team_cfg()
        if cfg is None:
            return self.config_name
        return resolve_team_code(self.config_name, cfg)

    def _team_refresh_cache(self) -> None:
        cfg = self._team_cfg()
        if cfg is None:
            self._team_cache = {'role': 'none', 'team_code': self.config_name, 'leader_config': ''}
            return
        role = getattr(cfg.role, 'value', cfg.role) or 'none'
        self._team_cache = {
            'role': role,
            'team_code': resolve_team_code(self.config_name, cfg),
            'leader_config': str(getattr(cfg, 'leader_config', '') or ''),
        }

    def _team_refresh_schedule_cache(self) -> None:
        """在主线程根据当前配置缓存当前日程状态，心跳线程只读取该缓存。"""
        try:
            from tasks.Script.config_schedule import schedule_name_for_window
            now = datetime.now()
            active = None
            for item in self._effective_schedule_windows():
                if not item.enable or not str(item.task or '').strip():
                    continue
                if schedule_window_contains(now, item.start, item.end, item.days, item.all_day):
                    active = {
                        'id': item.preset_id or item.task,
                        'name': schedule_name_for_window(item),
                        'task': item.task,
                        'start': item.start,
                        'end': item.end,
                        'all_day': bool(item.all_day),
                    }
                    break
            running = convert_to_underscore(str(self._team_state.get('task', '') or '')) if self._team_state.get('task') else ''
            busy = bool(active and running and convert_to_underscore(str(active.get('task', ''))) == running)
            pending = ''
            try:
                pending = self._pending_schedule_task()
            except Exception:
                pending = ''
            if pending:
                busy = True
            self._team_state['schedule'] = active
            self._team_state['pending_schedule'] = pending
            self._team_state['schedule_busy'] = busy
        except Exception:
            self._team_state.setdefault('schedule', None)
            self._team_state.setdefault('schedule_busy', False)

    def _team_write(self, status: str = None, task: str = None, task_started: str = None) -> None:
        self._team_refresh_cache()
        cache = self._team_cache
        if cache.get('role') == 'none':
            return
        if status is not None:
            self._team_state['status'] = status
        if task is not None:
            self._team_state['task'] = task
        if task_started is not None:
            self._team_state['task_started'] = task_started
        self._team_refresh_schedule_cache()
        if self._team_heartbeat_thread is None:
            self._start_team_heartbeat()
        write_team_state(cache['team_code'], self.config_name, {
            'role': cache['role'],
            'status': self._team_state.get('status', 'idle'),
            'task': self._team_state.get('task', ''),
            'task_started': self._team_state.get('task_started', ''),
            'leader_config': cache.get('leader_config', ''),
            'schedule': self._team_state.get('schedule'),
            'pending_schedule': self._team_state.get('pending_schedule', ''),
            'schedule_busy': self._team_state.get('schedule_busy', False),
        })

    def _team_heartbeat(self) -> None:
        # 心跳线程只读主线程维护的缓存，不触碰 self.config，避免与配置重载竞态
        try:
            cache = self._team_cache or {}
            if cache.get('role', 'none') == 'none':
                return
            write_team_state(cache['team_code'], self.config_name, {
                'role': cache['role'],
                'status': self._team_state.get('status', 'idle'),
                'task': self._team_state.get('task', ''),
                'task_started': self._team_state.get('task_started', ''),
                'leader_config': cache.get('leader_config', ''),
                'schedule': self._team_state.get('schedule'),
                'pending_schedule': self._team_state.get('pending_schedule', ''),
                'schedule_busy': self._team_state.get('schedule_busy', False),
            })
        except Exception:
            pass

    def _team_wait_members_ready(self) -> None:
        """队长开组队任务前等待在线队员 ready（例如队员还在清个人突破）。"""
        if self._team_role() != 'leader':
            return
        try:
            members = fresh_members(read_team(self._team_code()), self.config_name)
        except Exception:
            return
        if not members:
            return
        self._team_write('waiting', '', '')
        logger.info(f"Team leader: waiting for members ready: {[m.get('config') for m in members]}")
        last_log = time.time()
        while True:
            mode = getattr(self.config.script.optimization.schedule_mode, 'value',
                           self.config.script.optimization.schedule_mode)
            if mode != 'loop':
                return
            time.sleep(2)
            self._team_heartbeat()
            try:
                members = fresh_members(read_team(self._team_code()), self.config_name)
            except Exception:
                members = []
            if not members:
                logger.warning('Team leader: no online members, continue')
                return
            pending = [
                m for m in members
                if str(m.get('status', '')) != 'ready' or m.get('schedule_busy')
            ]
            if not pending:
                logger.info('Team leader: all members ready, continue')
                return
            if time.time() - last_log >= 20:
                last_log = time.time()
                detail = ', '.join(
                    f"{m.get('config')}({m.get('status')}/{m.get('task') or '-'}"
                    + (f"/日程:{m.get('schedule', {}).get('name')}" if m.get('schedule') else '')
                    + ")" for m in pending
                )
                logger.info(f'Team leader: still waiting for {detail}')

    def _start_team_heartbeat(self) -> None:
        if self._team_heartbeat_thread is not None:
            return

        def beat():
            while True:
                time.sleep(10)
                self._team_heartbeat()

        self._team_heartbeat_thread = Thread(target=beat, name='TeamHeartbeat', daemon=True)
        self._team_heartbeat_thread.start()

    def _apply_team_role(self, command: str) -> None:
        role = self._team_role()
        if role not in ('leader', 'member'):
            return
        key = convert_to_underscore(command)
        task_model = getattr(self.config.model, key, None)
        if task_model is None:
            return
        changed = apply_role_to_task(task_model, role)
        if role == 'leader' and changed:
            cfg = self._team_cfg()
            extend_invite_wait(task_model, int(getattr(cfg, 'invite_wait_minutes', 30) or 30))

    def _team_watch_joined(self, leader_name: str, epoch: str) -> bool:
        """让队员进入安全待命，等待队长邀请；返回是否已进队。"""
        marker = data_path('log', f'team_watch_{self.config_name}.json')
        try:
            if marker.is_file():
                marker.unlink()
        except Exception:
            pass
        self._loop_run_task('TeamWatch')
        try:
            data = json.loads(marker.read_text(encoding='utf-8'))
        except Exception:
            return False
        if not data.get('joined'):
            return False
        # 确认队长还是同一个任务周期，防止旧邀请误导
        try:
            states = read_team(self._team_code())
            leader = find_leader(states, leader_name)
        except Exception:
            leader = None
        return bool(leader and str(leader.get('task_started', '') or '') == epoch)

    def _team_follow(self) -> bool:
        """队员跟随队长：队长在跑什么，队员就跑什么；队长休息/离线时原地待命。"""
        if self._team_role() != 'member':
            return False
        cfg = self._team_cfg()
        if not getattr(cfg, 'follow_leader', True):
            return False
        leader_config = str(getattr(cfg, 'leader_config', '') or '').strip()
        # 未配置队长实例时不接管队列，保持普通轮询行为
        if not leader_config:
            return False
        # 队员当前有处于窗口内且还有次数的个人日程（如狩猎战/斗技）时，先完成自己的日程
        pending = ''
        try:
            pending_fn = getattr(self, '_pending_schedule_task', None)
            pending = pending_fn() if pending_fn is not None else ''
        except Exception:
            pending = ''
        if pending:
            logger.info(f'Team follower: own schedule `{pending}` is active, run before following leader')
            self._loop_run_task(pending)
            self._loop_sleep(2)
            return True
        try:
            states = read_team(self._team_code())
            leader = find_leader(states, leader_config)
        except Exception as error:
            logger.warning(f'Team follower: read state failed: {error}')
            leader = None
        if not leader:
            # 队长休息/离线/心跳丢失：队员原地待命，不跑自己的队列，也不做 UI 操作
            if self._team_state.get('status') != 'standby':
                self._team_write('standby', '', '')
            self._loop_sleep(5)
            return True
        task = str(leader.get('task', '') or '').strip()
        status = str(leader.get('status', '') or '')
        if status in ('waiting', 'break_done'):
            # 队长突破结束/等待队员：上报 ready，让队长继续组队邀请
            if self._team_state.get('status') != 'ready':
                self._team_write('ready', '', '')
                logger.info(f"Team follower: leader `{leader.get('config')}` waits for ready, report ready")
            self._loop_sleep(2)
            return True
        if status != 'running' or not task:
            # 队长在线但空闲/休息：队员原地待命
            if self._team_state.get('status') != 'standby':
                self._team_write('standby', '', '')
            self._loop_sleep(5)
            return True
        key = convert_to_underscore(task)
        task_model = getattr(self.config.model, key, None)
        if task_model is None:
            self._loop_sleep(5)
            return True
        epoch = str(leader.get('task_started', '') or '')
        leader_name = str(leader.get('config', ''))

        if key in TEAM_TASK_KEYS:
            # 先在安全待命里等邀请，进队后才启动组队任务，避免空等触发 GameStuck -> Restart
            if self._team_watch_joined(leader_name, epoch):
                logger.info(f'Team follower: joined `{leader_name}` and run `{task}`')
                # 已经进队：跳过任务开头的导航/加成流程，直接从“队员在房间”开始，避免离开房间
                self._loop_run_task(task, joined_member=True)
                time.sleep(2)
            else:
                self._loop_sleep(2)
            return True

        if key == 'realm_raid' and getattr(cfg, 'sync_break', True):
            if self._team_last_task == task and self._team_last_epoch == epoch:
                self._loop_sleep(5)
                return True
            self._team_last_task = task
            self._team_last_epoch = epoch
            logger.info(f'Team follower: leader `{leader_name}` is doing `{task}`, sync break')
            self._loop_run_task(task)
            return True
        # 单人日程（例如斗技/逢魔）：队员不组队，但同一任务周期内并行完成自己的同名日程
        follow_key = f'solo:{key}'
        if self._schedule_ready_now(task):
            if getattr(self, '_team_last_task', '') == follow_key and getattr(self, '_team_last_epoch', '') == epoch:
                self._loop_sleep(5)
                return True
            self._team_last_task = follow_key
            self._team_last_epoch = epoch
            logger.info(f'Team follower: leader `{leader_name}` runs solo schedule `{task}`, run own `{task}` in parallel')
            self._loop_run_task(task)
            self._loop_sleep(2)
            return True
        # 没有同名日程时，也允许自己的其它到点日程执行，避免一直干等
        run_due = getattr(self, '_run_due_scheduled', None)
        if run_due is not None and run_due():
            self._loop_sleep(2)
            return True
        self._loop_sleep(5)
        return True

    # ------------------------------------------------------------------ loop scheduler
    def _loop_sleep(self, seconds: int) -> None:
        """Sleep in small steps so mode changes and config reloads are noticed."""
        deadline = time.time() + max(0, seconds)
        while time.time() < deadline:
            time.sleep(min(5, max(0, deadline - time.time())))
            self._team_refresh_schedule_cache()
            self._team_heartbeat()
            mode = getattr(self.config.script.optimization.schedule_mode, 'value',
                           self.config.script.optimization.schedule_mode)
            if mode != 'loop':
                return
            if self.config.should_reload():
                del_cached_property(self, 'config')

    def _loop_run_task(self, task: str, joined_member: bool = False) -> bool:
        task = (task or '').strip()
        if not task:
            return False
        command = inflection.camelize(convert_to_underscore(task))
        module_path = Path.cwd() / 'tasks' / command / 'script_task.py'
        if not module_path.is_file():
            logger.error(f'Loop task `{task}` not found: {module_path}')
            return False

        if self._emulator_down:
            self.device = Device(self.config)
            self._emulator_down = False
        else:
            _ = self.device

        self.device.stuck_record_clear()
        self.device.click_record_clear()
        logger.hr(command, level=0)
        logger.info(f'Loop scheduler: start task `{command}`')
        if command != 'TeamWatch':
            self._team_write('running', command, datetime.now().isoformat(timespec='seconds'))
        self.config.model.running_task = command
        try:
            restart_before = self.config.model.restart.scheduler.next_run
        except Exception:
            restart_before = None
        started = datetime.now()
        success = self.run(command, joined_member=joined_member)
        self.config.model.running_task = ''
        self.anti_ban_guard.record_active((datetime.now() - started).total_seconds())
        if command not in ('LoopProbe', 'Restart', 'GotoMain', 'TeamWatch'):
            record_run(self.config_name, command, 'loop', started, datetime.now(), success)
            self._schedule_record_run(command, success)
            self._schedule_prepare_next_run(command)

        # In time mode task_call('Restart') is picked up by next_run. Loop mode
        # has no next_run, so run it immediately when a task requested it.
        if command != 'Restart':
            try:
                restart_after = self.config.model.restart.scheduler.next_run
                if restart_before != restart_after and restart_after <= datetime.now() + timedelta(seconds=1):
                    logger.warning('Loop scheduler: task requested Restart, running it now')
                    self.run('Restart')
                    del_cached_property(self, 'config')
            except Exception:
                pass
        if command != 'TeamWatch':
            if self._team_role() == 'leader' and convert_to_underscore(command) == 'realm_raid':
                self._team_write('break_done', '', '')
            else:
                self._team_write('idle', '', '')
        return success

    def _loop_write_state(self, **payload) -> None:
        """Write loop progress to log/loop_state_<config>.json for the desktop UI."""
        state = {
            'updated': datetime.now().isoformat(timespec='seconds'),
            'cycle': self._loop_cycle_index,
            'task': '',
            'kind': '',
            'index': -1,
            'status': 'idle',
            'probe': None,
            'next_at': None,
        }
        state.update(payload)
        try:
            path = data_path('log', f'loop_state_{self.config_name}.json')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
        except Exception as error:
            logger.warning(f'Loop state write failed: {error}')

    def _loop_probe(self, probe: str) -> int | None:
        if probe == 'always':
            return 1

        request_path = data_path('log', f'loop_probe_request_{self.config_name}.json')
        state_path = data_path('log', f'loop_probe_{self.config_name}.json')
        try:
            request_path.parent.mkdir(parents=True, exist_ok=True)
            request_path.write_text(json.dumps({'probe': probe}, ensure_ascii=False), encoding='utf-8')
            if state_path.is_file():
                state_path.unlink()
            if not self._loop_run_task('LoopProbe'):
                return None
            data = json.loads(state_path.read_text(encoding='utf-8'))
            if not data.get('ok'):
                logger.warning(f"Loop probe failed: {data.get('error', 'unknown error')}")
                return None
            return int(data.get('value', 0))
        except Exception as error:
            logger.warning(f'Loop probe error: {error}')
            return None

    def _loop_wait_for_condition(self, step) -> bool:
        """Block on a probe step until its condition is satisfied."""
        loop = self.config.script.loop
        probe = (step.task or '').strip()
        deadline = time.time() + loop.timeout_minutes * 60 if loop.timeout_minutes > 0 else None
        polls = 0
        while True:
            mode = getattr(self.config.script.optimization.schedule_mode, 'value',
                           self.config.script.optimization.schedule_mode)
            if mode != 'loop':
                logger.info('Loop scheduler: mode changed, stop waiting')
                return False

            # 探针轮询期间也要让到点的定时任务插队
            if self._run_due_scheduled():
                continue

            # 休息期间不截图、不读取探针
            self._wait_rest()

            value = self._loop_probe(probe)
            condition = probe == 'always' or (
                value is not None and compare_value(value, step.operator, step.threshold)
            )
            logger.info(
                f'Loop probe {probe}: value={value}, condition={condition}, polls={polls}'
            )
            self._loop_write_state(
                status='waiting',
                probe={
                    'task': probe,
                    'value': value,
                    'condition': condition,
                    'polls': polls,
                },
            )
            if condition:
                return True

            polls += 1
            if step.max_polls > 0 and polls >= step.max_polls:
                logger.warning(f'Loop scheduler: probe `{probe}` reached max polls {step.max_polls}')
                return False
            if deadline is not None and time.time() >= deadline:
                logger.warning('Loop scheduler: polling timeout')
                return False

            sleep_for = wait_after_poll(
                polls,
                step.interval,
                jitter_absolute(loop.rest_every, loop.rest_every_jitter),
                jitter_absolute(loop.rest_duration, loop.rest_jitter),
            )
            logger.info(f'Loop scheduler: sleep {sleep_for}s (failed polls={polls})')
            self._loop_write_state(
                status='waiting',
                next_at=(datetime.now() + timedelta(seconds=sleep_for)).isoformat(timespec='seconds'),
                probe={'task': probe, 'value': value, 'condition': False, 'polls': polls},
            )
            self._loop_sleep(sleep_for)

    def _run_due_scheduled(self) -> bool:
        """执行一个到点的定时任务；返回是否执行过。"""
        due = self._due_scheduled_task()
        if not due:
            return False
        logger.info(f'Loop scheduler: scheduled task `{due}` is due, run it before the queue')
        self._due_guard[due] = datetime.now()
        if self._window_ready(due):
            self._loop_run_task(due)
        cutoff = datetime.now() - timedelta(minutes=10)
        self._due_guard = {task: at for task, at in self._due_guard.items() if at >= cutoff}
        return True

    def loop_cycle(self) -> bool:
        """Run the ordered step queue once: task -> probe gate -> task -> ...

        Returns True when every step finished, False when the cycle was
        interrupted (mode change, disabled, empty or failed gate).
        """
        from tasks.Script.config_loop import LoopStepKind

        # 队员：优先跟随队长（队长任务变化时立即切换），即使自己的队列为空也生效
        if self._team_follow():
            self._loop_write_state(status='following')
            return False

        loop = self.config.script.loop
        if not loop.enable:
            logger.error('Loop mode is selected but script.loop.enable is false, waiting 30s')
            self._loop_write_state(status='disabled')
            time.sleep(30)
            return False

        steps = list(loop.steps)
        if not steps:
            logger.warning('Loop scheduler: task list is empty, waiting for a plan')
            self._loop_write_state(status='empty')
            idle = 1800 if loop.idle_on_empty else loop.interval
            self._loop_write_state(
                status='empty',
                next_at=(datetime.now() + timedelta(seconds=idle)).isoformat(timespec='seconds'),
            )
            self._loop_sleep(idle)
            return False

        logger.hr('Loop scheduler', level=0)
        logger.info(f'Loop cycle #{self._loop_cycle_index + 1}: {len(steps)} step(s)')

        # 定时任务优先：到点的定时任务先执行，再继续轮询队列
        self._run_due_scheduled()

        # 定时窗口开始前的抢占区间：先停下轮询队列，给定时任务让路
        if self._scheduled_prelude_active():
            logger.info('Loop scheduler: scheduled window starts soon, pause the queue')
            self._loop_write_state(
                status='preempted',
                next_at=(datetime.now() + timedelta(minutes=1)).isoformat(timespec='seconds'),
            )
            self._loop_sleep(60)
            return False

        for index, step in enumerate(steps):
            mode = getattr(self.config.script.optimization.schedule_mode, 'value',
                           self.config.script.optimization.schedule_mode)
            if mode != 'loop':
                logger.info('Loop scheduler: mode changed, stop cycle')
                return False

            # 每个步骤前再检查一次到点的定时任务，尽量缩短定时任务等待
            self._run_due_scheduled()
            kind = getattr(step.kind, 'value', step.kind)
            # 每个步骤之前都重新检查作息时间（含连续运行后的强制休息）
            self._wait_rest()
            logger.info(f'Loop step {index + 1}/{len(steps)}: {kind} `{step.task}`')
            self._loop_write_state(
                status='running', index=index, task=step.task, kind=kind
            )

            if kind == LoopStepKind.PROBE.value:
                if not self._loop_wait_for_condition(step):
                    logger.warning(f'Loop scheduler: probe `{step.task}` not satisfied, end cycle')
                    self._record_skip(step.task, '探针未满足条件')
                    self._loop_write_state(status='blocked', index=index, task=step.task, kind=kind)
                    return False
                continue

            step_key = convert_to_underscore(step.task)
            if self._team_role() == 'leader' and step_key in TEAM_TASK_KEYS:
                # 队长开组队任务前等队员 ready，避免队员还在清突破时队长提前邀请超时
                self._team_wait_members_ready()

            if not self._loop_run_task(step.task):
                if loop.retry_on_failure:
                    logger.warning(f'Loop scheduler: task `{step.task}` failed, retrying once')
                    if not self._loop_run_task(step.task):
                        logger.warning(f'Loop scheduler: task `{step.task}` still failing, continuing')
                else:
                    logger.warning(f'Loop scheduler: task `{step.task}` failed, continuing')

        self._loop_write_state(status='idle', index=-1, task='', kind='')
        return True

    def run(self, command: str, joined_member: bool = False) -> bool:
        """
        :param command:  大写驼峰命名的任务名字
        :param joined_member: 队员已接受邀请在队长房间内，跳过任务开头的导航/加成流程
        :return:
        """
        if command == 'start' or command == 'goto_main':
            logger.error(f'Invalid command `{command}`')
        self._apply_team_role(command)

        if not self._try_acquire_queue_token():
            return False

        if self.instance_guard and self.instance_guard.token_lost:
            logger.warning(f'Token lost, stopping emulator and rejoining queue')
            try:
                self.device.emulator_stop()
            except Exception:
                pass
            self._emulator_down = True
            self.instance_guard.release()
            return False

        try:
            try:
                self.device.screenshot()
            except GameNotRunningError:
                # 桌面版窗口不在时预截图必抛；Restart 的职责就是拉起客户端，
                # 不能让它被这层拦住（实测恢复循环里 Restart 永远跑不到）
                if command != 'Restart':
                    raise
                logger.info('Client window gone, skip pre-screenshot and let Restart recover it')
            module_name = 'script_task'
            module_path = str(Path.cwd() / 'tasks' / command / (module_name+'.py'))
            logger.info(f'module_path: {module_path}, module_name: {module_name}')
            task_module = load_module(module_name, module_path)
            task = task_module.ScriptTask(config=self.config, device=self.device)
            if joined_member:
                task.team_joined_member = True
            task.run()
        except TaskEnd:
            return True
        except GameNotRunningError as e:
            logger.warning(e)
            self.exception_handler(e=e, command=command)
            self.config.task_call('Restart')
            return True
        except (GameStuckError, GameTooManyClickError) as e:
            logger.error(e)
            self.save_error_log()
            self.exception_handler(e=e, command=command)
            logger.warning(f'Game stuck, {self.device.package} will be restarted in 10 seconds')
            logger.warning('If you are playing by hand, please stop Alas')
            self.config.notifier.push(title=f'{I18n.trans_zh_cn(command)}{command}', content=f"<{self.config_name}> GameStuckError or GameTooManyClickError")
            self.config.task_call('Restart')
            self.device.sleep(10)
            return False
        except GameBugError as e:
            logger.warning(e)
            self.save_error_log()
            self.exception_handler(e=e, command=command)
            logger.warning('An error has occurred in Azur Lane game client, Alas is unable to handle')
            logger.warning(f'Restarting {self.device.package} to fix it')
            self.config.task_call('Restart')
            self.device.sleep(10)
            return False
        except GamePageUnknownError as e:
            logger.info('Game server may be under maintenance or network may be broken, check server status now')
            # 这个还不重要 留着坑填
            logger.critical('Game page unknown')
            self.save_error_log()
            self.exception_handler(e=e, command=command)
            self.config.notifier.push(title=f'{I18n.trans_zh_cn(command)}{command}', content=f"<{self.config_name}> GamePageUnknownError")
            self.config.task_call('Restart')
            self.device.sleep(10)
            return False
        except ScriptError as e:
            logger.critical(e)
            self.exception_handler(e=e, command=command)
            logger.critical('This is likely to be a mistake of developers, but sometimes just random issues')
            self.config.notifier.push(title=f'{I18n.trans_zh_cn(command)}{command}', content=f"<{self.config_name}> ScriptError")
            exit(1)
        except RequestHumanTakeover as e:
            logger.critical(e)
            self.exception_handler(e=e, command=command)
            logger.critical('Request human takeover')
            self.config.notifier.push(title=f'{I18n.trans_zh_cn(command)}{command}', content=f"<{self.config_name}> RequestHumanTakeover")
            exit(1)
        except Exception as e:
            logger.exception(e)
            self.exception_handler(e=e, command=command)
            self.save_error_log()
            self.config.notifier.push(title=f'{I18n.trans_zh_cn(command)}{command}', content=f"<{self.config_name}> Exception occured")
            exit(1)

    def loop(self):
        """
        Main loop of scheduler.
        :return:
        """
        with _log_switch_lock:
            logger.set_file_logger(self.config_name, do_cleanup=True)
        start_day = date.today()
        logger.info(f'Start scheduler loop: {self.config_name}')
        self.config.model.running_task = ''
        self.anti_ban_guard.reset()
        self._start_team_heartbeat()
        self._team_write('idle', '', '')

        # Update GUI 防呆, 读取设置并立刻显示后台模拟器到前台
        if not self.config.script.device.run_background_only and IS_WINDOWS:
            from module.device.platform2.platform_windows import minimize_by_name, show_window_by_name
            target_window_name = self.config.script.device.handle  # 在这里输入你的具体窗口名称
            if self.config.script.device.emulator_window_minimize:
                minimize_by_name(target_window_name)
                logger.info(f'重新显示: {target_window_name}')
            else:
                show_window_by_name(target_window_name)
                
        while 1:
            if date.today() > start_day:
                with _log_switch_lock:
                    logger.set_file_logger(self.config_name, do_cleanup=True)
                start_day = date.today()

            # 强制作息时间：与时间/轮询模式无关，始终生效
            self._wait_rest()

            # 循环调度与定时调度二选一：循环模式完全忽略 next_run。
            if getattr(self.config.script.optimization.schedule_mode, 'value',
                       self.config.script.optimization.schedule_mode) == 'loop':
                completed = self.loop_cycle()
                del_cached_property(self, 'config')
                if completed:
                    self._loop_cycle_index += 1
                    loop = self.config.script.loop
                    if loop.max_cycles > 0 and self._loop_cycle_index >= loop.max_cycles:
                        logger.info(
                            f'Loop scheduler: reached max cycles {loop.max_cycles}, waiting'
                        )
                        self._loop_write_state(
                            status='finished', index=-1,
                            next_at=(datetime.now() + timedelta(seconds=3600)).isoformat(timespec='seconds'),
                        )
                        self._loop_sleep(3600)
                        self._loop_cycle_index = 0
                    elif loop.cycle_interval > 0:
                        logger.info(f'Loop scheduler: cycle interval {loop.cycle_interval}s')
                        self._loop_write_state(
                            status='idle', index=-1,
                            next_at=(datetime.now() + timedelta(seconds=loop.cycle_interval)).isoformat(timespec='seconds'),
                        )
                        self._loop_sleep(loop.cycle_interval)
                continue

            # Check update event from GUI
            # if self.stop_event is not None:
            #     if self.stop_event.is_set():
            #         logger.info("Update event detected")
            #         logger.info(f"Alas [{self.config_name}] exited.")
            #         break

            # Check game server maintenance
            # self.checker.wait_until_available()
            # if self.checker.is_recovered():
            #     # There is an accidental bug hard to reproduce
            #     # Sometimes, config won't be updated due to blocking
            #     # even though it has been changed
            #     # So update it once recovered
            #     del_cached_property(self, 'config')
            #     logger.info('Server or network is recovered. Restart game client')
            #     self.config.task_call('Restart')

            # Get task
            task = self.get_next_task()
            # 定时任务窗口：窗口外顺延到下一次窗口开始
            if task != 'Restart' and not self._window_ready(task):
                del_cached_property(self, 'config')
                continue
            # Skip first restart
            if self.is_first_task and task == 'Restart':
                logger.info('Skip task `Restart` at scheduler start')
                self.config.task_delay(task='Restart', success=True, server=True)
                del_cached_property(self, 'config')
                continue

            if self._emulator_down:
                self.device = Device(self.config)
                self._emulator_down = False
            else:
                _ = self.device

            # 桌面模式：客户端刚被自动拉起时停在登录页（_desktop_login_done=False），
            # 此时 app_is_running() 返回 False。若下一个任务是 gameplay，先强制走 Restart
            # 登录流程把游戏带到庭院主界面，避免 gameplay 在登录页盲点后被迫重启。
            # 注意：不能只靠 task_call('Restart') 排队，因为 get_next_task 按 next_run 取最早
            # 到期的任务，Exploration 等的 next_run 是 2023 永远更优先，Restart 永远排不上去，
            # 所以这里直接把 task 改写成 Restart 并落进下方 Run 分支执行。
            if task != 'Restart' and getattr(self.device, 'is_desktop', False) \
                    and not self.device.app_is_running():
                logger.info('Desktop client not logged in, run `Restart` to login first')
                task = 'Restart'
                self.is_first_task = False

            # Run
            logger.info(f'Scheduler: Start task `{task}`')
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            logger.hr(task, level=0)
            self.config.model.running_task = task
            _task_start = datetime.now()
            success = self.run(inflection.camelize(task))
            self.config.model.running_task = ''
            logger.info(f'Scheduler: End task `{task}`')
            if task not in ('Restart', 'GotoMain'):
                record_run(self.config_name, task, 'time', _task_start, datetime.now(), success)
                self._schedule_record_run(task, success)
                self._schedule_prepare_next_run(task)
            self.is_first_task = False
            self.anti_ban_guard.record_active((datetime.now() - _task_start).total_seconds())

            # Check failures
            # failed = deep_get(self.failure_record, keys=task, default=0)
            failed = self.failure_record[task] if task in self.failure_record else 0
            failed = 0 if success else failed + 1
            # deep_set(self.failure_record, keys=task, value=failed)
            self.failure_record[task] = failed
            if failed >= 3:
                logger.critical(f"Task `{task}` failed 3 or more times.")
                logger.critical("Possible reason #1: You haven't used it correctly. "
                                "Please read the help text of the options.")
                logger.critical("Possible reason #2: There is a problem with this task. "
                                "Please contact developers or try to fix it yourself.")
                logger.critical('Request human takeover')
                # 添加失败三次的推送通知
                self.config.notifier.push(
                    title=f'{I18n.trans_zh_cn(task)}{task}',
                    content=f"<{self.config_name}> 任务连续失败三次，请上线查看"
                )
                # 关闭模拟器
                if self.config.script.error.error_repeated:
                    self.device.emulator_stop()
                exit(1)

            if success:
                del_cached_property(self, 'config')
                continue
            elif self.config.script.error.handle_error:
                # self.config.task_delay(success=False)
                del_cached_property(self, 'config')
                # self.checker.check_now()
                continue
            else:
                break

    def start_loop(self) -> None:
        """
        创建一个线程，运行loop
        :return:
        """
        if self.loop_thread is None:
            self.loop_thread = Thread(target=self.loop, name='Script_loop')
            self.loop_thread.start()


if __name__ == "__main__":
    ensure_ocr_server_started()
    script = Script("oas1")
    script.loop()
