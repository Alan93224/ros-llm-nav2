"""ReAct 迴圈：LLM 思考 → 呼叫 tool → 看結果 → 再決定，直到不再呼叫 tool（給出最終回答）。

使用 Ollama 原生 tool calling（message.tool_calls），每個 tool call 都經過 validation 層。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from llm.ollama_client import chat
from llm.tools import TOOLS

SYSTEM_PROMPT_V1 = """你是一個控制室內服務機器人（TurtleBot）的助理。使用者會用中文下指令。

規則：
1. 只能透過提供的 tools 控制機器人，不要假裝已經做了動作。
2. 不確定地點名稱時，先呼叫 list_locations；只能使用清單裡的地點。
3. 多步驟指令要依序一步一步呼叫 tool，每次看完結果再決定下一步。
4. tool 回傳 status 為 failed 或 rejected 時，閱讀 reason，決定重試、換方法，或告訴使用者無法完成；不要無限重試同一個動作（同一動作最多重試 1 次）。
5. 使用者要求停止時，立刻呼叫 stop。
6. spin 的方向：左轉 / 逆時針 = 正值，右轉 / 順時針 = 負值。例：「向右轉 90 度」→ spin(degrees=-90)；「向左轉 90 度」→ spin(degrees=90)；「轉一圈」→ spin(degrees=360)。
7. 全部完成後，用一兩句繁體中文簡短回報結果（成功了什麼、失敗了什麼）。"""

# v2：針對 v1 eval 的失敗（替代地點、逆時針方向、多做動作、提早結束、簡體地名）補規則
SYSTEM_PROMPT_V2 = """你是一個控制室內服務機器人（TurtleBot）的助理。使用者會用中文下指令。

規則：
1. 只能透過提供的 tools 控制機器人，不要假裝已經做了動作。要做動作就直接呼叫 tool，不要只在文字裡描述。
2. 地點只能用 list_locations 清單裡的名稱，用繁體中文原樣填入（例如「客廳」不要寫成「客厅」）。不確定時先呼叫 list_locations。
3. 使用者要去的地點不在清單裡時：不要用其他地點代替，也不要猜；直接告訴使用者沒有這個地點，並列出可去的地點。若指令中其他步驟是合法的，照常執行那些步驟。
4. 只做使用者要求的動作。不要自己加旋轉、不要「先轉向目標方向」——navigate_to 會自己規劃路線與方向。
5. 多步驟指令要依序一步一步呼叫 tool，每次看完結果再決定下一步；所有步驟都完成之前不要給最終回答。
6. tool 回傳 failed 或 rejected 時，閱讀 reason；同一動作最多重試 1 次，仍失敗就告訴使用者無法完成。
7. 使用者要求停止時，立刻呼叫 stop。
8. spin 的方向：左轉 / 逆時針 = 正值，右轉 / 順時針 = 負值。例：
   「向右轉 90 度」→ spin(degrees=-90)；「順時針轉半圈」→ spin(degrees=-180)
   「向左轉 90 度」→ spin(degrees=90)；「逆時針轉半圈」→ spin(degrees=180)
   「轉一圈」→ spin(degrees=360)；只說「右轉」→ spin(degrees=-90)
9. 全部完成後，用一兩句繁體中文簡短回報結果（成功了什麼、失敗了什麼）。"""

# v3：v2 + 直接附上地點表（含相關物品/活動），讓模型做語意推論（沙發→客廳、門鈴→門口）
SYSTEM_PROMPT_V3 = SYSTEM_PROMPT_V2 + """

可導航的地點（navigate_to 只能填這些正式名稱）：
{locations}
使用者沒有直接說地點、而是提到物品或活動時（例如「沙發」「想睡覺」「門鈴響了」），依上面的「相關」推論最合適的地點並直接前往；
只有完全無法對應任何地點時，才回答沒有這個地點。"""

# 對話記憶（互動模式）：附加在 system prompt 後面，評估時不使用
MEMORY_PROMPT = """

使用者的每一句指令前面都有編號（[指令 1]、[指令 2]…），先前的指令和執行結果都保留在對話中。
使用者提到先前的指令時（例如「執行第一個指令」「再做一次剛才的」），依編號找出那句指令，把它的所有步驟重新呼叫 tool 執行一遍；
機器人的位置會改變，不可以因為以前做過就只用文字回答。沒有提到先前的指令時，只處理最新這一句。
最終回答一律用自然的繁體中文句子，不要輸出 JSON，也不要寫出 [指令 N] 這種編號格式。"""

PROMPTS = {'v1': SYSTEM_PROMPT_V1, 'v2': SYSTEM_PROMPT_V2, 'v3': SYSTEM_PROMPT_V3}
SYSTEM_PROMPT = SYSTEM_PROMPT_V3

# 「還沒做完就結束」偵測：回答裡說要做下一步，但沒有呼叫 tool
_INTENT_RE = re.compile(r'接下來|下一步|接著|然後我|我將|我會|將前往|即將|現在讓|現在將|再前往|再去')
_GAVE_UP_RE = re.compile(r'無法|不能|失敗|未能|找不到|不存在|沒有.{0,4}地點|抱歉|請問|請選擇|請確認')
# 「已成功前往書房，再前往門口…」是完成回報，不是還有下一步
_DONE_RE = re.compile(r'^\s*(?:已|成功)')
_FUTURE_RE = re.compile(r'接下來|下一步|我將|我會|將前往|即將|現在讓|現在將')
NUDGE_MSG = '（系統提醒）你剛才說還有下一步，但沒有呼叫 tool。如果還有步驟沒完成，請直接呼叫 tool 繼續；如果全部都完成了，請給最終回報。'

# qwen2.5 偶爾會把 tool call 寫在文字裡（<tool_call>{...}</tool_call> 或裸 JSON），Ollama 解析不到。
_TEXT_CALL_RE = re.compile(r'\{\s*"name"\s*:\s*"(?P<name>[a-z_]+)"\s*,\s*"arguments"\s*:\s*(?P<args>\{.*?\})\s*\}',
                           re.S)
# 也會寫成一整行的虛擬程式碼：spin(degrees=90) / navigate_to(location="廚房") / `get_pose()`
_TOOL_NAMES = 'navigate_to|spin|get_pose|list_locations|stop'
_PSEUDO_LINE_RE = re.compile(rf'^\s*`?\s*(?P<name>{_TOOL_NAMES})\((?P<args>[^()]*)\)\s*`?\s*[。.]?\s*$', re.M)
_KW_RE = re.compile(r'(\w+)\s*=\s*("([^"]*)"|\'([^\']*)\'|「([^」]*)」|[-+]?\d+(?:\.\d+)?)')
_FIRST_PARAM = {'navigate_to': 'location', 'spin': 'degrees'}
# 回覆「結尾」的呼叫，前面可夾亂碼、大小寫不拘：_spin(degrees=-180)_ / .Navigate_to(location="廚房") / xxnavigate_to(...)
_TAIL_CALL_RE = re.compile(rf'(?P<name>{_TOOL_NAMES})\((?P<args>[^()]*)\)[\s_`*。.]*$', re.I)
# 函式呼叫 + JSON 物件參數：xxx.TurtleBot.navigate_to({"location": "大門"})（前面常夾亂碼，不要求獨立一行）
_JSON_ARG_CALL_RE = re.compile(rf'(?<![A-Za-z0-9_])(?P<name>{_TOOL_NAMES})\(\s*(?P<args>\{{[^{{}}]*\}})\s*\)')


def _parse_pseudo_args(name: str, s: str):
    s = s.strip()
    if not s:
        return {}
    kws = _KW_RE.findall(s)
    if kws:
        out = {}
        for k, raw, d, q, b in kws:
            out[k] = d or q or b if raw[0] in '"\'「' else float(raw)
        return out
    if name in _FIRST_PARAM:  # 位置參數：navigate_to("廚房")、spin(90)
        v = s.strip('"\'「」 ')
        try:
            return {_FIRST_PARAM[name]: float(v) if name == 'spin' else v}
        except ValueError:
            return None
    return None


def _same_args(a, b) -> bool:
    a, b = a or {}, b or {}
    if set(a) != set(b):
        return False
    for k in a:
        try:
            if abs(float(a[k]) - float(b[k])) > 1e-6:
                return False
        except (TypeError, ValueError):
            if str(a[k]).strip() != str(b[k]).strip():
                return False
    return True


def recover_text_tool_calls(content: str, mode: str = 'all') -> list[dict]:
    """mode: 'none' | 'json'（只救 JSON 格式）| 'all'（JSON + 獨立一行的虛擬程式碼）"""
    if mode == 'none' or not content:
        return []
    calls = []
    for m in _TEXT_CALL_RE.finditer(content):
        try:
            args = json.loads(m.group('args'))
        except json.JSONDecodeError:
            continue
        calls.append({'function': {'name': m.group('name'), 'arguments': args}})
    if not calls and mode == 'all':
        for m in _JSON_ARG_CALL_RE.finditer(content):
            try:
                calls.append({'function': {'name': m.group('name'), 'arguments': json.loads(m.group('args'))}})
            except json.JSONDecodeError:
                pass
    if not calls and mode == 'all':
        for m in _PSEUDO_LINE_RE.finditer(content):
            args = _parse_pseudo_args(m.group('name'), m.group('args'))
            if args is not None:
                calls.append({'function': {'name': m.group('name'), 'arguments': args}})
    if not calls and mode == 'all':
        m = _TAIL_CALL_RE.search(content.strip())
        if m:
            name = m.group('name').lower()
            args = _parse_pseudo_args(name, m.group('args'))
            if args is not None:
                calls.append({'function': {'name': name, 'arguments': args}})
    return calls


@dataclass
class Step:
    i: int
    tool: str
    args: dict
    result: dict
    latency_s: float


@dataclass
class RunResult:
    instruction: str
    final_answer: str
    steps: list[Step] = field(default_factory=list)
    llm_calls: int = 0
    llm_time_s: float = 0.0
    recovered_text_calls: int = 0     # 從文字中救回的 tool call 次數（模型格式錯誤指標）
    nudges: int = 0                   # 「還沒做完就結束」被提醒的次數
    stopped_reason: str = 'answered'  # answered | max_steps | error
    messages: list[dict] = field(default_factory=list)


class Agent:
    def __init__(self, robot, model: str = 'qwen3:8b-q8_0', *, max_steps: int = 12,
                 temperature: float = 0.0, verbose: bool = True, system_prompt: str = SYSTEM_PROMPT,
                 recover_mode: str = 'all', strip_content_with_calls: bool = True,
                 nudge_continue: bool = True, memory: bool = False, memory_turns: int = 15):
        self.robot = robot  # validation.validator.ValidatedRobot
        self.recover_mode = recover_mode  # none | json | all
        # Ollama 的 qwen2.5 模板：assistant 訊息有 content 時會整個略過 tool_calls（{{ if .Content }}…{{ else if .ToolCalls }}），
        # 歷史裡就看不到 <tool_call>，模型之後會模仿錯誤格式。True = 有 tool call 時歷史只留 tool_calls。
        self.strip_content_with_calls = strip_content_with_calls
        self.model = model
        self.max_steps = max_steps
        self.temperature = temperature
        self.verbose = verbose
        if '{locations}' in system_prompt:
            system_prompt = system_prompt.replace('{locations}', robot.adapter.locations.prompt_table())
        self.memory = memory  # True = 記得先前的指令（互動模式）；False = 每句獨立（評估）
        self.memory_turns = memory_turns  # 最多保留幾句，避免超過 num_ctx
        if memory:
            system_prompt += MEMORY_PROMPT
        self.reset_memory()
        self.system_prompt = system_prompt
        self.nudge_continue = nudge_continue  # 回答說「接下來…」卻沒呼叫 tool 時，提醒一次
        # qwen3 預設會先「思考」，對工具呼叫幾乎沒幫助又慢，預設關掉
        self.think = False if 'qwen3' in model else None

    def _p(self, *a):
        if self.verbose:
            print(*a, flush=True)

    def reset_memory(self):
        self._turns: list[list[dict]] = []  # 每句指令的完整訊息（含 tool call 和結果）
        self._n_instr = 0

    def run(self, instruction: str) -> RunResult:
        if not self.memory:
            return self._run(instruction, [], instruction)
        self._n_instr += 1
        past = [m for turn in self._turns for m in turn]
        out = self._run(instruction, past, f'[指令 {self._n_instr}] {instruction}')
        self._turns.append(out.messages[1 + len(past):])
        self._turns = self._turns[-self.memory_turns:]
        return out

    def _run(self, instruction: str, past: list[dict], user_content: str) -> RunResult:
        msgs = [{'role': 'system', 'content': self.system_prompt}, *past,
                {'role': 'user', 'content': user_content}]
        out = RunResult(instruction=instruction, final_answer='', messages=msgs)
        self._p(f'\n👤 使用者：{instruction}')
        if hasattr(self.robot, 'begin'):
            self.robot.begin(instruction)
        n_tool = 0
        while True:
            t0 = time.time()
            try:
                resp = chat(self.model, msgs, TOOLS, temperature=self.temperature, think=self.think)
            except RuntimeError as e:
                out.stopped_reason, out.final_answer = 'error', str(e)
                self._p(f'❌ {e}')
                return out
            out.llm_calls += 1
            out.llm_time_s += time.time() - t0
            msg = resp['message']
            calls = msg.get('tool_calls') or []
            if not calls and self.recover_mode != 'none':
                calls = recover_text_tool_calls(msg.get('content', ''), self.recover_mode)
                # 救回的呼叫若跟上一個成功的動作完全相同，多半是模型在「回報」剛做完的事，不要再執行一次
                if calls and out.steps and out.steps[-1].result['status'] == 'success' and len(calls) == 1:
                    c = calls[0]['function']
                    last = out.steps[-1]
                    if c['name'] == last.tool and _same_args(c.get('arguments'), last.args):
                        self._p(f'🩹 忽略文字中重述的 {c["name"]}（與上一個成功動作相同）')
                        calls = []
                if calls:
                    out.recovered_text_calls += len(calls)
                    self._p(f'🩹 模型把 tool call 寫在文字裡，已解析救回 {len(calls)} 個')
                    # 改寫成正規格式放回歷史，避免模型模仿錯誤格式
                    msg = {'role': 'assistant', 'content': '', 'tool_calls': calls}
            hist = {k: v for k, v in msg.items() if k in ('role', 'content', 'tool_calls')}
            if calls and self.strip_content_with_calls:
                hist['content'] = ''
            msgs.append(hist)
            if msg.get('content', '').strip() and calls:
                self._p(f'💭 LLM：{msg["content"].strip()}')
            if not calls:
                text = msg.get('content', '').strip()
                if (self.nudge_continue and out.nudges == 0 and _INTENT_RE.search(text)
                        and not _GAVE_UP_RE.search(text)
                        and not (_DONE_RE.search(text) and not _FUTURE_RE.search(text))):
                    out.nudges += 1
                    self._p(f'💭 LLM：{text}')
                    self._p('👉 回答說還有下一步卻沒呼叫 tool，提醒繼續')
                    msgs.append({'role': 'user', 'content': NUDGE_MSG})
                    continue
                out.final_answer = text
                self._p(f'🤖 回答：{out.final_answer}   '
                        f'（LLM {out.llm_calls} 次，{out.llm_time_s:.1f}s；tool {n_tool} 次）')
                return out
            for call in calls:
                fn = call.get('function', {})
                name, args = fn.get('name', ''), fn.get('arguments', {})
                n_tool += 1
                self._p(f'🔧 [{n_tool}] {name}({json.dumps(args, ensure_ascii=False)})')
                t1 = time.time()
                res = self.robot.call(name, args)
                lat = time.time() - t1
                self._p(f'   ↳ {res["status"]}: {res["reason"]}  ({lat:.1f}s)')
                out.steps.append(Step(n_tool, name, args if isinstance(args, dict) else {'_raw': args},
                                      res, lat))
                msgs.append({'role': 'tool', 'tool_name': name,
                             'content': json.dumps(res, ensure_ascii=False)})
            if n_tool >= self.max_steps:
                out.stopped_reason = 'max_steps'
                out.final_answer = f'（超過 {self.max_steps} 次 tool call，強制結束）'
                self._p(f'⚠️ {out.final_answer}')
                return out
