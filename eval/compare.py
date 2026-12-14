"""把多個 eval 結果整理成一張表。

    python3 -m eval.compare                 # 全部結果
    python3 -m eval.compare MC_             # 只看 tag 含 MC_ 的
"""
import json
import sys
from pathlib import Path

RES = Path(__file__).resolve().parent / 'results'


def main():
    pat = sys.argv[1] if len(sys.argv) > 1 else ''
    rows = []
    for d in sorted(RES.iterdir()):
        f = d / 'summary.json'
        if not f.exists() or pat not in d.name:
            continue
        s = json.loads(f.read_text(encoding='utf-8'))
        rows.append((d.name, s))
    print(f'{"run":<58} {"n":>4} {"success":>8} {"actions":>8} {"txtcall":>8} {"llm_s":>6}')
    for name, s in rows:
        print(f'{name:<58} {s["n_cases"]:>4} {s["task_success_rate"]:>8.1%} {s["action_match_rate"]:>8.1%} '
              f'{s["cases_with_text_calls"] / s["n_cases"]:>8.1%} {s["avg_llm_time_s"]:>6.2f}')


if __name__ == '__main__':
    main()
