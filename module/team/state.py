"""跨实例队伍状态：每个实例写自己的状态文件，其他实例只读汇总。

文件位置：`log/team/<team_code>/<config>.json`。写入使用临时文件 + 替换，避免读到半截 JSON。
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from module.logger import logger
from module.runtime import data_path


def team_dir(team_code: str) -> Path:
    safe = ''.join(ch for ch in (team_code or 'default') if ch.isalnum() or ch in ('-', '_')) or 'default'
    return data_path('log', 'team', safe)


def state_path(team_code: str, config_name: str) -> Path:
    return team_dir(team_code) / f'{config_name}.json'


def write_state(team_code: str, config_name: str, payload: dict) -> None:
    try:
        directory = team_dir(team_code)
        directory.mkdir(parents=True, exist_ok=True)
        payload = dict(payload)
        payload['config'] = config_name
        payload['updated'] = datetime.now().isoformat(timespec='seconds')
        target = directory / f'{config_name}.json'
        temp = directory / f'.{config_name}.tmp'
        temp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        os.replace(temp, target)
    except Exception as error:
        logger.warning(f'Team state write failed: {error}')


def read_team(team_code: str, stale_seconds: int = 120) -> dict:
    """返回 {config: state}，只包含未过期的状态。"""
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
    """找出队长状态：优先按配置名，其次按 role=leader。"""
    if leader_config and leader_config in states and not states[leader_config].get('stale'):
        return states[leader_config]
    for data in states.values():
        if data.get('role') == 'leader' and not data.get('stale'):
            return data
    return None
