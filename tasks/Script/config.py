# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
from pydantic import BaseModel, Field

from tasks.Script.config_device import Device
from tasks.Script.config_desktop import Desktop
from tasks.Script.config_error import Error
from tasks.Script.config_optimization import Optimization
from tasks.Script.config_antiban import AntiBan
from tasks.Script.config_loop import Loop
from tasks.Script.config_rest import RestSchedule
from tasks.Script.config_schedule import ScheduledTasks
from tasks.Script.config_team import TeamConfig


class Script(BaseModel):
    device: Device = Field(default_factory=Device)
    desktop: Desktop = Field(default_factory=Desktop)
    error: Error = Field(default_factory=Error)
    optimization: Optimization = Field(default_factory=Optimization)
    anti_ban: AntiBan = Field(default_factory=AntiBan)
    loop: Loop = Field(default_factory=Loop)
    rest: RestSchedule = Field(default_factory=RestSchedule)
    scheduled: ScheduledTasks = Field(default_factory=ScheduledTasks)
    team: TeamConfig = Field(default_factory=TeamConfig)
