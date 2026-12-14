"""假機器人：不需要 ROS，用來開發/測試 LLM 規劃層。

- 位置會依指令更新（直接跳到目標點），可選擇模擬移動時間。
- fail_rate / fail_locations 可注入失敗，用來測 LLM 的錯誤處理（eval 用）。
"""
from __future__ import annotations

import math
import random
import time

from adapter.base import LocationTable, RobotAdapter, result


class MockAdapter(RobotAdapter):
    def __init__(self, locations: LocationTable | None = None, *, speed_mps: float = 0.0,
                 fail_rate: float = 0.0, fail_locations: tuple[str, ...] = (), seed: int | None = 0):
        super().__init__(locations)
        start = self.locations.resolve(self.locations.start) if self.locations.start else None
        start = start or self.locations.locations[0]
        self.x, self.y, self.yaw = start.x, start.y, start.yaw
        self.speed_mps = speed_mps          # >0 時會 sleep(距離/速度) 模擬移動時間
        self.fail_rate = fail_rate
        self.fail_locations = set(fail_locations)
        self.rng = random.Random(seed)
        self.history: list[tuple[str, dict, dict]] = []  # (tool, args, result) 給 eval 用

    def _log(self, tool, args, res):
        self.history.append((tool, args, res))
        return res

    def navigate_to(self, location: str) -> dict:
        loc = self.locations.resolve(location)
        if loc is None:  # validator 應該已擋掉，這裡是保險
            return self._log('navigate_to', {'location': location},
                             result('rejected', f'未知地點「{location}」'))
        dist = math.hypot(loc.x - self.x, loc.y - self.y)
        if loc.name in self.fail_locations or self.rng.random() < self.fail_rate:
            return self._log('navigate_to', {'location': location},
                             result('failed', f'前往「{loc.name}」途中路徑被擋住，導航中止（模擬失敗）'))
        if self.speed_mps > 0:
            time.sleep(dist / self.speed_mps)
        self.x, self.y, self.yaw = loc.x, loc.y, loc.yaw
        return self._log('navigate_to', {'location': location},
                         result('success', f'已抵達「{loc.name}」(x={loc.x:.2f}, y={loc.y:.2f})，移動 {dist:.2f} m'))

    def spin(self, degrees: float) -> dict:
        self.yaw = (self.yaw + degrees + 180) % 360 - 180
        return self._log('spin', {'degrees': degrees},
                         result('success', f'已旋轉 {degrees:.0f}°，目前朝向 {self.yaw:.0f}°'))

    def get_pose(self) -> dict:
        return self._log('get_pose', {}, self._pose_result(self.x, self.y, self.yaw))

    def list_locations(self) -> dict:
        return self._log('list_locations', {}, super().list_locations())

    def stop(self) -> dict:
        return self._log('stop', {}, result('success', '已停止（目前沒有進行中的任務）'))
