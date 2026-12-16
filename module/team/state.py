"""跨实例队伍状态：每个实例写自己的状态文件，其他实例只读汇总。

文件位置：`log/team/<team_code>/<config>.json`。
写入使用 pid+线程唯一的临时文件再原子替换，避免同进程双写或读到半截 JSON。
状态带进程 pid 和心跳时间：进程退出或超过 120 秒未续期即视为离线。
"""
from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

from module.logger import logger
from module.runtime import data_path

# 合法状态（协议白名单）
VALID_STATUSES = {
    'leader': {'idle', 'resting', 'running', 'break_done', 'waiting'},
    'member': {'standby', 'ready', 'running', 'idle', 'following'},
}


def team_dir(team_code: str) -> Path:
    safe = ''.join(ch for ch in (team_code or 'default') if ch.isalnum() or ch in ('-', '_')) or 'default'
    return data_path('log', 'team', safe)


def state_path(team_code: str, config_name: str) -> Path:
    return team_dir(team_code) / f'{config_name}.json'


def _pid_alive(pid) -> bool:
    """同机检查进程是否存活；pid 缺失或异常时按存活处理（交给心跳超时兜底）。"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return True
    if pid <= 0:
        return True
    if sys.platform.startswith('win'):
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True


def write_state(team_code: str, config_name: str, payload: dict) -> None:
    try:
        directory = team_dir(team_code)
        directory.mkdir(parents=True, exist_ok=True)
        payload = dict(payload)
        payload['config'] = config_name
        payload['pid'] = os.getpid()
        payload['updated'] = datetime.now().isoformat(timespec='seconds')
        target = directory / f'{config_name}.json'
        temp = directory / f'.{config_name}.{os.getpid()}.{threading.get_ident()}.tmp'
        temp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        os.replace(temp, target)
    except Exception as error:
        logger.warning(f'Team state write failed: {error}')


def read_team(team_code: str, stale_seconds: int = 120) -> dict:
    """返回 {config: state}，附带 stale / valid 标记。"""
    directory = team_dir(team_code)
    result = {}
    if not directory.is_dir():
        return result
    now = datetime.now()
    for path in directory.glob('*.json'):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            updated = datetime.fromisoformat(str(data.get('updated', '')))
        except Exception:
            continue
        if now - updated > timedelta(seconds=stale_seconds):
            data['stale'] = True
        if not _pid_alive(data.get('pid')):
            data['stale'] = True
            data['dead_pid'] = True
        role = str(data.get('role', ''))
        allowed = VALID_STATUSES.get(role)
        data['valid'] = bool(allowed and str(data.get('status', '')) in allowed)
        result[data.get('config', path.stem)] = data
    return result


def resolve_team_code(config_name: str, team) -> str:
    """确定实例所属队伍码：显式 team_code 优先；队员默认跟队长配置同名。"""
    code = str(getattr(team, 'team_code', '') or '').strip()
    if code:
        return code
    role = getattr(getattr(team, 'role', ''), 'value', getattr(team, 'role', ''))
    if role == 'member':
        leader = str(getattr(team, 'leader_config', '') or '').strip()
        if leader:
            return leader
    return config_name


def find_leader(states: dict, leader_config: str = '') -> dict | None:
    """找出队长状态：优先按配置名，其次按 role=leader；忽略过期/非法状态。"""
    def usable(data: dict) -> bool:
        return data.get('role') == 'leader' and not data.get('stale') and data.get('valid', True)

    if leader_config and leader_config in states and usable(states[leader_config]):
        return states[leader_config]
    for data in states.values():
        if usable(data):
            return data
    return None


def fresh_members(states: dict, leader_config: str = '') -> list[dict]:
    """同队在线（未过期且合法）的队员状态列表。"""
    return [
        data for config, data in states.items()
        if config != leader_config
        and data.get('role') == 'member'
        and not data.get('stale')
        and data.get('valid', True)
    ]
