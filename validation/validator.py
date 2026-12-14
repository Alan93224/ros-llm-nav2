"""工具驗證層：LLM 產生的 tool call 在送進 adapter 前先檢查。

不合法 → 直接回 {"status": "rejected", ...}，不碰機器人。
合法 → 回 (True, 正規化後的 args)。
"""
from __future__ import annotations

import json
import math

from adapter.base import LocationTable, result

SPIN_LIMIT_DEG = 720.0

# tool 名稱 → {參數名: 型別}
SCHEMA = {
    'navigate_to': {'location': str},
    'spin': {'degrees': float},
    'get_pose': {},
    'list_locations': {},
    'stop': {},
}


class Validator:
    def __init__(self, locations: LocationTable):
        self.locations = locations

    def check(self, name: str, args) -> tuple[bool, dict]:
        """回傳 (ok, normalized_args 或 rejected 結果)。"""
        if name not in SCHEMA:
            return False, result('rejected', f'未知的 tool「{name}」，可用：{", ".join(SCHEMA)}')
        if isinstance(args, str):  # 有些模型會把 arguments 當 JSON 字串回傳
            try:
                args = json.loads(args) if args.strip() else {}
            except json.JSONDecodeError:
                return False, result('rejected', f'{name} 的參數不是合法 JSON：{args!r}')
        if args is None:
            args = {}
        if not isinstance(args, dict):
            return False, result('rejected', f'{name} 的參數必須是物件，收到 {type(args).__name__}')

        spec = SCHEMA[name]
        extra = set(args) - set(spec)
        if extra:
            return False, result('rejected', f'{name} 不接受參數 {sorted(extra)}')
        missing = set(spec) - set(args)
        if missing:
            return False, result('rejected', f'{name} 缺少參數 {sorted(missing)}')

        norm = {}
        for k, typ in spec.items():
            v = args[k]
            if typ is float:
                if isinstance(v, bool):
                    return False, result('rejected', f'{k} 必須是數字')
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    return False, result('rejected', f'{k} 必須是數字，收到 {v!r}')
                if not math.isfinite(v):
                    return False, result('rejected', f'{k} 必須是有限數字')
            elif typ is str:
                if not isinstance(v, str) or not v.strip():
                    return False, result('rejected', f'{k} 必須是非空字串，收到 {v!r}')
                v = v.strip()
            norm[k] = v

        # 語意檢查
        if name == 'navigate_to':
            loc = self.locations.resolve(norm['location'])
            if loc is None:
                return False, result('rejected', f'未知地點「{norm["location"]}」。可用地點：'
                                     + '、'.join(self.locations.names()))
            norm['location'] = loc.name  # 別名 → 正式名稱
        if name == 'spin':
            d = norm['degrees']
            if d == 0:
                return False, result('rejected', 'degrees 不能是 0')
            if abs(d) > SPIN_LIMIT_DEG:
                return False, result('rejected', f'旋轉角度 {d:.0f}° 超出限制 ±{SPIN_LIMIT_DEG:.0f}°')
        return True, norm


class ValidatedRobot:
    """把 adapter 包起來：所有呼叫都先過 Validator。agent 只跟這個互動。"""

    def __init__(self, adapter, guard_substitution: bool = True, guard_direction: bool = True):
        self.adapter = adapter
        self.validator = Validator(adapter.locations)
        # 替代地點防護：本次指令中某個地點被判定「不存在」後，再導航到「使用者句子裡沒提到」的地點一律擋下。
        # （LLM 常把不存在的「浴室」「車庫」偷偷換成別的地點。）
        self.guard_substitution = guard_substitution
        # 方向一致性：句子只提到「左/逆時針」卻送出負角度（或只提到「右/順時針」卻是正角度）→ 擋下並說明正負號。
        # 7B 模型在左右轉正負號上很不穩，這是可以用規則確定的部分。
        self.guard_direction = guard_direction
        self.instruction = ''
        self._unknown_seen = False
        self.log: list[dict] = []  # 每次呼叫：{tool, raw_args, args(正規化), status, reason}，eval 用

    def reset_log(self):
        self.log = []

    def begin(self, instruction: str):
        """agent 每收到一句新指令時呼叫。"""
        self.instruction = instruction
        self._unknown_seen = False

    def _mentioned(self, loc_name: str) -> bool:
        loc = self.adapter.locations.resolve(loc_name)
        norm = self.adapter.locations._norm
        text = norm(self.instruction)
        return any(norm(k) in text for k in [loc.name, *loc.aliases])

    _LEFT_WORDS = ('左', '逆時針', '逆时针')
    _RIGHT_WORDS = ('右', '順時針', '顺时针')

    def _direction_word(self):
        t = self.instruction
        has_l = any(w in t for w in self._LEFT_WORDS)
        has_r = any(w in t for w in self._RIGHT_WORDS)
        if has_l and not has_r:
            return 'left'
        if has_r and not has_l:
            return 'right'
        return None  # 沒提到方向，或左右都有（多步驟），不判斷

    def _direction_conflict(self, degrees: float) -> bool:
        d = self._direction_word()
        return (d == 'left' and degrees < 0) or (d == 'right' and degrees > 0)

    def call(self, name: str, args) -> dict:
        ok, payload = self.validator.check(name, args)
        if not ok:
            res, norm = payload, None
            if name == 'navigate_to' and '未知地點' in payload['reason']:
                self._unknown_seen = True
        elif self.guard_direction and name == 'spin' and self._direction_conflict(payload['degrees']):
            norm = payload
            want = '正值（左轉 / 逆時針）' if payload['degrees'] < 0 else '負值（右轉 / 順時針）'
            res = result('rejected', f'方向不符：使用者說的是「{"左轉/逆時針" if self._direction_word() == "left" else "右轉/順時針"}」，degrees 應為{want}，'
                                     f'請改用 spin(degrees={-payload["degrees"]:g})。')
        elif (self.guard_substitution and name == 'navigate_to' and self._unknown_seen
              and self.instruction and not self._mentioned(payload['location'])):
            norm = payload
            res = result('rejected', f'使用者沒有要求去「{payload["location"]}」。不存在的地點不能用其他地點代替，'
                                     '請直接告訴使用者該地點不存在。')
        else:
            norm = payload
            try:
                res = getattr(self.adapter, name)(**payload)
            except Exception as e:  # adapter 內部錯誤不要讓整個 agent 掛掉
                res = result('failed', f'{name} 執行時發生例外：{type(e).__name__}: {e}')
        self.log.append({'tool': name, 'raw_args': args, 'args': norm,
                         'status': res['status'], 'reason': res['reason']})
        return res
