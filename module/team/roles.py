"""把配置级队伍角色应用到具体任务（内存覆盖，不写回配置）。"""
from __future__ import annotations

from tasks.Component.config_base import Time

TEAM_TASK_KEYS = (
    'orochi',
    'fallen_sun',
    'eternity_sea',
    'evo_zone',
    'exploration',
    'other_world_twilight',
    'bondling_fairyland',
)


def apply_role_to_task(task_model, role: str) -> int:
    """把 *_config.user_status 覆盖为 leader/member；返回修改的字段数。"""
    if role not in ('leader', 'member') or task_model is None:
        return 0
    changed = 0
    for name in type(task_model).model_fields:
        sub = getattr(task_model, name, None)
        if sub is None or not hasattr(sub, 'user_status'):
            continue
        try:
            field = type(sub).model_fields.get('user_status')
            enum_cls = getattr(field, 'annotation', None)
            if enum_cls is None:
                continue
            sub.user_status = enum_cls(role)
            changed += 1
        except Exception:
            continue
    return changed


def extend_invite_wait(task_model, minutes: int) -> int:
    """队长组队时把 wait_time 至少提升到 minutes 分钟，持续邀请直到队员进队。"""
    if task_model is None or minutes <= 0:
        return 0
    invite = getattr(task_model, 'invite_config', None)
    if invite is None or not hasattr(invite, 'wait_time'):
        return 0
    try:
        current = invite.wait_time
        current_minutes = getattr(current, 'minute', 0) + getattr(current, 'hour', 0) * 60
        if current_minutes >= minutes:
            return 0
        invite.wait_time = Time(minute=minutes)
        return 1
    except Exception:
        return 0
