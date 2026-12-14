"""批次執行測試指令集。

    python3 -m eval.run_batch                         # mock，全部題目
    python3 -m eval.run_batch --category spin,combo   # 只跑某些類別
    python3 -m eval.run_batch --ids nav-01,spin-02
    python3 -m eval.run_batch --adapter nav2          # 真 Nav2（先 start_sim.sh；fault 類自動跳過）
    python3 -m eval.run_batch --repeat 3 --temperature 0.7

結果存到 eval/results/<時間>_<adapter>_<model>/：results.jsonl（每題完整紀錄）、summary.json。
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import yaml

from adapter import make_adapter
from eval.metrics import print_summary, score_case, summarize
from llm.agent import PROMPTS, Agent
from validation.validator import ValidatedRobot

EVAL_DIR = Path(__file__).resolve().parent


def load_cases(path, ids=None, categories=None, adapter='mock'):
    cases = yaml.safe_load(Path(path).read_text(encoding='utf-8'))['cases']
    if ids:
        cases = [c for c in cases if c['id'] in ids]
    if categories:
        cases = [c for c in cases if c['category'] in categories]
    if adapter != 'mock':
        cases = [c for c in cases if 'fault' not in c]  # 注入失敗只有 mock 能做
    return cases


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--adapter', default='mock', choices=['mock', 'nav2'])
    ap.add_argument('--model', default='qwen3:8b-q8_0')
    ap.add_argument('--cases', default=str(EVAL_DIR / 'instructions.yaml'))
    ap.add_argument('--ids', default='')
    ap.add_argument('--category', default='')
    ap.add_argument('--repeat', type=int, default=1)
    ap.add_argument('--temperature', type=float, default=0.0)
    ap.add_argument('--max-steps', type=int, default=12)
    ap.add_argument('--prompt', default='v3', choices=['v1', 'v2', 'v3'])
    ap.add_argument('--no-nudge', action='store_true', help='關閉「還沒做完」提醒（ablation）')
    ap.add_argument('--recover', default='all', choices=['none', 'json', 'all'],
                    help='文字 tool call 救回：none（ablation）/ json / all（json + 虛擬程式碼）')
    ap.add_argument('--no-recover', action='store_true', help='= --recover none')
    ap.add_argument('--no-guard', action='store_true', help='關閉替代地點防護（ablation）')
    ap.add_argument('--no-dir-guard', action='store_true', help='關閉左右方向一致性檢查（ablation）')
    ap.add_argument('--keep-content', action='store_true',
                    help='歷史中保留 tool call 旁的文字（舊行為；Ollama qwen2.5 模板會因此丟掉 tool_calls）')
    ap.add_argument('--tag', default='')
    ap.add_argument('-v', '--verbose', action='store_true')
    a = ap.parse_args(argv)
    if a.no_recover:
        a.recover = 'none'

    cases = load_cases(a.cases, set(filter(None, a.ids.split(','))),
                       set(filter(None, a.category.split(','))), a.adapter)
    name = f'{datetime.now():%m%d_%H%M%S}_{a.adapter}_{a.model.replace(":", "-")}' + (f'_{a.tag}' if a.tag else '')
    out_dir = EVAL_DIR / 'results' / name
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f'{len(cases)} 題 × {a.repeat} 次，adapter={a.adapter} model={a.model} prompt={a.prompt} '
          f'recover={a.recover} T={a.temperature} → {out_dir}')

    nav2 = make_adapter('nav2', verbose=a.verbose) if a.adapter == 'nav2' else None
    rows = []
    with open(out_dir / 'results.jsonl', 'w', encoding='utf-8') as f:
        for rep in range(a.repeat):
            for case in cases:
                if nav2 is None:
                    adapter = make_adapter('mock', **case.get('fault', {}))
                else:
                    adapter = nav2
                    reset_ok = adapter.reset_to(adapter.locations.start)  # 直接回起點，不經過 LLM
                    if not reset_ok:
                        print(f'  ! 重置回{adapter.locations.start}失敗，本題標記為 reset_failed', flush=True)
                robot = ValidatedRobot(adapter, guard_substitution=not a.no_guard,
                                       guard_direction=not a.no_dir_guard)
                agent = Agent(robot, model=a.model, max_steps=a.max_steps, temperature=a.temperature,
                              verbose=a.verbose, recover_mode=a.recover,
                              strip_content_with_calls=not a.keep_content, nudge_continue=not a.no_nudge,
                              system_prompt=PROMPTS[a.prompt])
                t0 = time.time()
                run = agent.run(case['instruction'])
                wall = time.time() - t0
                score = score_case(case, robot.log, run.final_answer, run.stopped_reason)
                row = {'id': case['id'], 'category': case['category'], 'instruction': case['instruction'],
                       'rep': rep, 'final_answer': run.final_answer, 'stopped_reason': run.stopped_reason,
                       'llm_calls': run.llm_calls, 'llm_time_s': round(run.llm_time_s, 3),
                       'wall_time_s': round(wall, 3), 'recovered_text_calls': run.recovered_text_calls,
                       'nudges': run.nudges,
                       'log': robot.log, 'score': score}
                if nav2 is not None:
                    row['final_pose'] = nav2.get_pose().get('data')
                    row['reset_failed'] = not reset_ok
                rows.append(row)
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
                f.flush()
                mark = '✓' if score['success'] else '✗'
                print(f'{mark} {case["id"]:<11} {wall:5.1f}s  {case["instruction"]}  → {score["actions"]}', flush=True)

    s = summarize(rows)
    s.update({'adapter': a.adapter, 'model': a.model, 'temperature': a.temperature, 'repeat': a.repeat,
              'prompt': a.prompt, 'recover': a.recover, 'guard': not a.no_guard, 'dir_guard': not a.no_dir_guard, 'nudge': not a.no_nudge,
              'strip_content_with_calls': not a.keep_content})
    (out_dir / 'summary.json').write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding='utf-8')
    print_summary(s, rows)
    if nav2 is not None:
        nav2.close()


if __name__ == '__main__':
    main()
