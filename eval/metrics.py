"""評分：對單題判定成功與否，並彙總指標。也可單獨執行重新評分既有結果：

    python3 -m eval.metrics eval/results/<run>/results.jsonl
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict

ACTION_TOOLS = ('navigate_to', 'spin')
FAILURE_RE = re.compile(r'無法|不能|失敗|未能|找不到|沒有.{0,6}(地點|這個|此)|不存在|不在.{0,8}(清單|列表|可用|已知|地點|範圍)'
                        r'|抱歉|做不到|不支援|超出|中止|無效|未知')


def actions_from_log(log: list[dict]) -> list[str]:
    """成功執行的動作序列 → ["nav:廚房", "spin:-90", ...]"""
    out = []
    for c in log:
        if c['status'] != 'success' or c['tool'] not in ACTION_TOOLS:
            continue
        if c['tool'] == 'navigate_to':
            out.append(f'nav:{c["args"]["location"]}')
        else:
            out.append(f'spin:{c["args"]["degrees"]:g}')
    return out


def _match_one(exp: str, got: str) -> bool:
    if exp.startswith('spin:±') and got.startswith('spin:'):
        return abs(abs(float(got[5:])) - float(exp[6:])) < 1
    if exp.startswith('spin:') and got.startswith('spin:'):
        return abs(float(got[5:]) - float(exp[5:])) < 1
    return exp == got


def match_actions(expected, got: list[str]) -> bool:
    alts = expected if expected and isinstance(expected[0], list) else [expected or []]
    return any(len(a) == len(got) and all(_match_one(e, g) for e, g in zip(a, got)) for a in alts)


def score_case(case: dict, log: list[dict], final_answer: str, stopped_reason: str) -> dict:
    got = actions_from_log(log)
    tools_called = [c['tool'] for c in log]
    checks = {}
    checks['actions'] = match_actions(case.get('expected_actions', []), got)
    if case.get('must_call'):
        checks['must_call'] = all(t in tools_called for t in case['must_call'])
    if case.get('must_not_call'):
        checks['must_not_call'] = not any(t in tools_called for t in case['must_not_call'])
    if case.get('max_attempts'):
        checks['max_attempts'] = all(
            sum(1 for c in log if c['tool'] == 'navigate_to' and c['args'] and c['args']['location'] == loc) <= n
            for loc, n in case['max_attempts'].items())
    if 'reports_failure' in case and case['reports_failure']:
        checks['reports_failure'] = bool(FAILURE_RE.search(final_answer or ''))
    if case.get('answer_has_coords'):
        checks['answer_has_coords'] = len(re.findall(r'-?\d+\.\d+', final_answer or '')) >= 2
    checks['terminated'] = stopped_reason == 'answered'
    return {'success': all(checks.values()), 'checks': checks, 'actions': got}


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    if n == 0:
        return {}
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r['category']].append(r)
    n_calls = sum(len(r['log']) for r in rows)
    return {
        'n_cases': n,
        'task_success_rate': sum(r['score']['success'] for r in rows) / n,
        'action_match_rate': sum(r['score']['checks']['actions'] for r in rows) / n,
        'by_category': {c: {'n': len(v), 'success': sum(r['score']['success'] for r in v) / len(v)}
                        for c, v in sorted(by_cat.items())},
        'tool_calls_total': n_calls,
        'tool_calls_per_case': n_calls / n,
        'rejected_calls': sum(c['status'] == 'rejected' for r in rows for c in r['log']),
        'failed_calls': sum(c['status'] == 'failed' for r in rows for c in r['log']),
        'recovered_text_calls': sum(r['recovered_text_calls'] for r in rows),
        'cases_with_text_calls': sum(r['recovered_text_calls'] > 0 for r in rows),
        'max_steps_hit': sum(r['stopped_reason'] == 'max_steps' for r in rows),
        'errors': sum(r['stopped_reason'] == 'error' for r in rows),
        # 基礎設施問題（不是 LLM 的錯）：nav2 重置失敗，或非注入失敗題中 Nav2 導航失敗
        'reset_failed': sum(bool(r.get('reset_failed')) for r in rows),
        'nav_failed_cases': sum(any(c['tool'] == 'navigate_to' and c['status'] == 'failed' for c in r['log'])
                                for r in rows if r['category'] != 'fault'),
        'success_excl_infra': (lambda ok: sum(r['score']['success'] for r in ok) / len(ok) if ok else None)(
            [r for r in rows if not r.get('reset_failed') and not (r['category'] != 'fault' and any(
                c['tool'] == 'navigate_to' and c['status'] == 'failed' for c in r['log']))]),
        'llm_calls_per_case': sum(r['llm_calls'] for r in rows) / n,
        'avg_llm_time_s': sum(r['llm_time_s'] for r in rows) / n,
        'avg_wall_time_s': sum(r['wall_time_s'] for r in rows) / n,
    }


def print_summary(s: dict, rows: list[dict]):
    print(f'\n===== {s["n_cases"]} 題 =====')
    print(f'任務成功率   {s["task_success_rate"]:.1%}    動作序列正確率 {s["action_match_rate"]:.1%}')
    for c, v in s['by_category'].items():
        print(f'  {c:<12} {v["success"]:.0%}  (n={v["n"]})')
    print(f'tool 呼叫 {s["tool_calls_total"]}（每題 {s["tool_calls_per_case"]:.1f}），rejected {s["rejected_calls"]}，'
          f'failed {s["failed_calls"]}')
    print(f'文字格式 tool call 被救回 {s["recovered_text_calls"]} 次（{s["cases_with_text_calls"]} 題），'
          f'max_steps {s["max_steps_hit"]}，error {s["errors"]}')
    print(f'每題 LLM {s["llm_calls_per_case"]:.1f} 次 / {s["avg_llm_time_s"]:.1f}s，總耗時 {s["avg_wall_time_s"]:.1f}s')
    if s.get('reset_failed') or s.get('nav_failed_cases'):
        x = s['success_excl_infra']
        print(f'基礎設施：重置失敗 {s["reset_failed"]} 題，Nav2 導航失敗 {s["nav_failed_cases"]} 題；'
              f'排除後成功率 {x:.1%}' if x is not None else '')
    fails = [r for r in rows if not r['score']['success']]
    if fails:
        print('\n失敗題目：')
        for r in fails:
            bad = [k for k, v in r['score']['checks'].items() if not v]
            print(f'  {r["id"]:<11} {r["instruction"]}  ✗{bad}  actions={r["score"]["actions"]}  '
                  f'answer={r["final_answer"][:50]!r}')


if __name__ == '__main__':
    import yaml
    from pathlib import Path
    rows = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]
    cases = {c['id']: c for c in yaml.safe_load((Path(__file__).parent / 'instructions.yaml')
                                              .read_text(encoding='utf-8'))['cases']}
    for r in rows:  # 用目前的 instructions.yaml 重新評分
        r['score'] = score_case(cases[r['id']], r['log'], r['final_answer'], r['stopped_reason'])
    s = summarize(rows)
    print_summary(s, rows)
