"""Adapter 共用介面與工具函式。

每個 tool 都回傳 dict：{"status": "success"|"failed"|"rejected", "reason": str, ["data": dict]}
tool 定義見 llm/tools.py。
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOCATIONS = PROJECT_ROOT / 'maps' / 'locations.yaml'


def result(status: str, reason: str, data: dict | None = None) -> dict:
    assert status in ('success', 'failed', 'rejected'), status
    out = {'status': status, 'reason': reason}
    if data is not None:
        out['data'] = data
    return out


@dataclass
class Location:
    name: str
    x: float
    y: float
    yaw: float = 0.0  # deg
    aliases: list[str] = field(default_factory=list)
    description: str = ''
    keywords: list[str] = field(default_factory=list)


class LocationTable:
    def __init__(self, path: str | Path = DEFAULT_LOCATIONS):
        cfg = yaml.safe_load(Path(path).read_text(encoding='utf-8'))
        self.map_name = cfg.get('map', '')
        self.start = cfg.get('start')
        self.locations = [Location(**loc) for loc in cfg['locations']]
        self._index = {}
        for loc in self.locations:
            for key in [loc.name, *loc.aliases]:
                self._index[self._norm(key)] = loc

    # qwen 常輸出簡體字（客厅、卧室…），地點比對前先轉成繁體。只收地點名稱會用到的字。
    _S2T = str.maketrans('厅卧厨门书电处阳车库关', '廳臥廚門書電處陽車庫關')

    @classmethod
    def _norm(cls, s: str) -> str:
        return s.strip().lower().replace(' ', '').replace('「', '').replace('」', '').translate(cls._S2T)

    def resolve(self, name: str) -> Location | None:
        return self._index.get(self._norm(name)) if isinstance(name, str) else None

    def names(self) -> list[str]:
        return [loc.name for loc in self.locations]

    def prompt_table(self) -> str:
        """給 system prompt 用的地點表（名稱、別名、相關物品/活動）。"""
        lines = []
        for l in self.locations:
            al = f'（別名：{"、".join(l.aliases)}）' if l.aliases else ''
            kw = f'；相關：{"、".join(l.keywords)}' if l.keywords else ''
            lines.append(f'- {l.name}{al}{kw}')
        return '\n'.join(lines)

    def nearest(self, x: float, y: float) -> tuple[Location, float]:
        loc = min(self.locations, key=lambda l: math.hypot(l.x - x, l.y - y))
        return loc, math.hypot(loc.x - x, loc.y - y)

    def as_data(self) -> dict:
        return {'locations': [
            {'name': l.name, 'aliases': l.aliases, 'x': l.x, 'y': l.y, 'description': l.description,
             'keywords': l.keywords}
            for l in self.locations]}


class RobotAdapter(ABC):
    """所有 adapter 都實作這 5 個 tool。參數驗證由 validation 層負責，adapter 只管執行。"""

    def __init__(self, locations: LocationTable | None = None):
        self.locations = locations or LocationTable()

    @abstractmethod
    def navigate_to(self, location: str) -> dict: ...

    @abstractmethod
    def spin(self, degrees: float) -> dict: ...

    @abstractmethod
    def get_pose(self) -> dict: ...

    def list_locations(self) -> dict:
        return result('success', '可用地點：' + '、'.join(self.locations.names()),
                      self.locations.as_data())

    @abstractmethod
    def stop(self) -> dict: ...

    def close(self) -> None:
        pass

    # 共用：把 (x, y, yaw) 包成 get_pose 的回傳
    def _pose_result(self, x: float, y: float, yaw_deg: float) -> dict:
        loc, d = self.locations.nearest(x, y)
        yaw_deg = (yaw_deg + 180) % 360 - 180
        where = f'在「{loc.name}」' if d < 0.5 else f'離「{loc.name}」{d:.2f} m'
        return result('success', f'目前位置 x={x:.2f}, y={y:.2f}, 朝向 {yaw_deg:.0f}°，{where}',
                      {'x': round(x, 3), 'y': round(y, 3), 'yaw_deg': round(yaw_deg, 1),
                       'nearest_location': loc.name, 'distance_m': round(d, 3)})
