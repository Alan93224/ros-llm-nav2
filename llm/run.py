"""命令列入口。

    python3 -m llm.run "去廚房然後轉一圈"                 # mock 機器人
    python3 -m llm.run --adapter nav2 "去臥室"           # 真 Nav2（要先 start_sim.sh、source ROS）
    python3 -m llm.run -i                                 # 互動模式（會記得先前的指令，輸入「清除」重來）
"""
from __future__ import annotations

import argparse
import sys

from adapter import make_adapter
from llm.agent import PROMPTS, Agent
from validation.validator import ValidatedRobot


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('instruction', nargs='*')
    ap.add_argument('--adapter', default='mock', choices=['mock', 'nav2'])
    ap.add_argument('--model', default='qwen3:8b-q8_0')
    ap.add_argument('--max-steps', type=int, default=12)
    ap.add_argument('--prompt', default='v3', choices=['v1', 'v2', 'v3'])
    ap.add_argument('-i', '--interactive', action='store_true')
    a = ap.parse_args(argv)

    adapter = make_adapter(a.adapter)
    agent = Agent(ValidatedRobot(adapter), model=a.model, max_steps=a.max_steps,
                  system_prompt=PROMPTS[a.prompt], memory=a.interactive)
    try:
        if a.interactive:
            while True:
                try:
                    line = input('\n指令> ').strip()
                except EOFError:
                    break
                if line in ('', 'q', 'exit', 'quit'):
                    break
                if line in ('清除', 'reset'):
                    agent.reset_memory()
                    print('已清除對話記憶，下一句重新從指令 1 開始')
                    continue
                agent.run(line)
        else:
            if not a.instruction:
                ap.error('請給一句指令，或用 -i')
            r = agent.run(' '.join(a.instruction))
            return 0 if r.stopped_reason == 'answered' else 1
    finally:
        adapter.close()


if __name__ == '__main__':
    sys.exit(main())
