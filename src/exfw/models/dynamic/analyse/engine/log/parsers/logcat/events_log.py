"""从 EventsLog 提取每次 Activity 启动耗时，执行场景在报告中关联。"""

import re

from ...base.base_analyser import BaseLogAnalyse
from .time_util import parse_log_time


class EventsLogAnalyser(BaseLogAnalyse):
    """wm_activity_launch_time 的最后两列为组件名和启动耗时（ms）。"""

    PATTERN = re.compile(
        r"^(\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d+).*\bwm_activity_launch_time\s*:"
        r"\s*\[[^,]*,[^,]*,([^,]+),\s*(\d+)\s*\]$"
    )

    def analyse(self, **kwargs):
        events = []
        for line in self.context.iter_lines():
            if "wm_activity_launch_time" not in line:
                continue
            match = self.PATTERN.match(line.strip())
            if not match:
                continue
            time, activity, value = match.groups()
            activity = activity.strip()
            if activity:
                events.append({
                    "log_time": parse_log_time(time),
                    "Package": activity.partition("/")[0],
                    "Activity": activity,
                    "Value": int(value),
                })
        return self.success(events)
