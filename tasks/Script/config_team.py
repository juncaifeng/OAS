# This Python file uses the following encoding: utf-8
"""多账号队伍协同配置。

一个实例可以标记为队长或队员：
- 队长：定时/轮询执行队伍任务时按队长模式组队，并持续邀请队员直到进队；
- 队员：跟随队长的当前任务；队长打单人突破（RealmRaid）时队员也去打突破，
  队长回到组队任务时队员接受邀请并跟队。
"""
from enum import Enum

from pydantic import BaseModel, Field


class TeamRole(str, Enum):
    NONE = 'none'
    LEADER = 'leader'
    MEMBER = 'member'


class TeamConfig(BaseModel):
    role: TeamRole = Field(default=TeamRole.NONE, description='team_role_help')
    # 同一队伍的标识；留空时：队长用自己的配置名，队员用队长的配置名
    team_code: str = Field(default='', description='team_code_help')
    # 队员：队长所在实例的配置名（例如 oas2）
    leader_config: str = Field(default='', description='team_leader_config_help')
    # 队员：跟随队长当前任务（组队任务、单人突破等）
    follow_leader: bool = Field(default=True, description='team_follow_leader_help')
    # 队员：队长打单人突破时也去打突破
    sync_break: bool = Field(default=True, description='team_sync_break_help')
    # 队员：轮询期间自动接受邀请
    auto_accept_invite: bool = Field(default=True, description='team_auto_accept_help')
    # 队长：组队时持续邀请的总等待时间（分钟）
    invite_wait_minutes: int = Field(default=30, ge=1, le=240, description='team_invite_wait_help')
