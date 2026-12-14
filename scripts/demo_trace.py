"""Demo：在 Nav2 模擬上跑幾句中文指令，記錄機器人軌跡（TF map→base_link），輸出
docs/demo/demo_trace.png（地圖 + 每句指令的路徑）與 docs/demo/demo_transcript.md（LLM 呼叫紀錄）。

    source /opt/ros/jazzy/setup.bash; export ROS_DOMAIN_ID=42
    ./scripts/start_sim.sh
    python3 -m scripts.demo_trace                       # 預設 4 句
    python3 -m scripts.demo_trace "去廚房" "回充電座"     # 自訂
    python3 -m scripts.demo_trace --plot-only           # 只用 docs/demo/demo_runs.json 重畫圖
"""
from __future__ import annotations

import json
import textwrap
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapter.nav2_adapter import Nav2Adapter  # noqa: E402
from llm.agent import PROMPTS, Agent  # noqa: E402
from validation.validator import ValidatedRobot  # noqa: E402

MAP_YAML = Path('/opt/ros/jazzy/share/nav2_bringup/maps/tb3_sandbox.yaml')
OUT = ROOT / 'docs' / 'demo'
EN = {'充電座': 'Dock', '廚房': 'Kitchen', '臥室': 'Bedroom', '客廳': 'Living room',
      '門口': 'Door', '書房': 'Study'}   # 主機沒有中文字型，圖上用英文
DEFAULT = ['我想喝水，幫我去拿', '先去書房，再到門口看看有沒有快遞', '繞一圈：廚房、臥室、客廳，最後回充電座',
           '去浴室']


def load_map():
    meta = yaml.safe_load(MAP_YAML.read_text())
    img = np.array(Image.open(MAP_YAML.parent / meta['image']))
    res, (ox, oy, _) = meta['resolution'], meta['origin']
    h, w = img.shape
    return img, [ox, ox + w * res, oy, oy + h * res]


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    locs = yaml.safe_load((ROOT / 'maps' / 'locations.yaml').read_text())['locations']
    if '--plot-only' in argv:
        plot(json.loads((OUT / 'demo_runs.json').read_text()), locs)
        return
    instrs = argv or DEFAULT
    OUT.mkdir(parents=True, exist_ok=True)
    adapter = Nav2Adapter(verbose=False)
    adapter.record_trace = True
    agent = Agent(ValidatedRobot(adapter), system_prompt=PROMPTS['v3'], verbose=False)
    adapter.reset_to('充電座')
    runs = []
    for ins in instrs:
        adapter.trace = []
        p0 = adapter._current_xyyaw()
        t0 = time.time()
        r = agent.run(ins)
        runs.append({'instruction': ins, 'answer': r.final_answer, 'wall_s': round(time.time() - t0, 1),
                     'llm_calls': r.llm_calls, 'llm_s': round(r.llm_time_s, 1),
                     'steps': [{'tool': s.tool, 'args': s.args, 'status': s.result.get('status'),
                                'reason': s.result.get('reason')} for s in r.steps],
                     'start': p0[:2] if p0 else None, 'trace': [(x, y) for _, x, y in adapter.trace]})
        print(f'{ins} → {[(s.tool, s.args) for s in r.steps]}  ({runs[-1]["wall_s"]} s)', flush=True)
    adapter.close()

    (OUT / 'demo_runs.json').write_text(json.dumps(runs, ensure_ascii=False, indent=1))
    md = ['# Demo 紀錄（Nav2 + Gazebo headless，qwen3:8b-q8_0，prompt v3）', '']
    for k, run in enumerate(runs, 1):
        md += [f'## {k}. 「{run["instruction"]}」', '',
               f'耗時 {run["wall_s"]} s（LLM {run["llm_calls"]} 次 / {run["llm_s"]} s）', '']
        for s in run['steps']:
            md.append(f'- `{s["tool"]}({json.dumps(s["args"], ensure_ascii=False)})` → **{s["status"]}**：{s["reason"]}')
        md += ['', f'> {run["answer"]}', '']
    (OUT / 'demo_transcript.md').write_text('\n'.join(md))

    plot(runs, locs)


def _call_label(s):
    args = ','.join(EN.get(str(v), str(v) if str(v).isascii() else '<unknown>') for v in s['args'].values())
    mark = '' if s['status'] == 'success' else f' [{s["status"]}]'
    return f'{s["tool"]}({args}){mark}'


def plot(runs, locs):
    img, ext = load_map()
    n = len(runs)
    fig, axes = plt.subplots(1, n, figsize=(4.2 * n, 4.9))
    axes = np.atleast_1d(axes)
    for k, (ax, run) in enumerate(zip(axes, runs), 1):
        ax.imshow(img, cmap='gray', extent=ext, origin='upper', vmin=0, vmax=255)
        for L in locs:
            ax.plot(L['x'], L['y'], 's', color='#888', ms=6)
            ax.annotate(EN.get(L['name'], L['name']), (L['x'], L['y']), xytext=(4, 4),
                        textcoords='offset points', fontsize=8, color='#333')
        tr = np.array(run['trace'])
        if len(tr):
            ax.plot(tr[:, 0], tr[:, 1], '-', color='#1f6fd1', lw=2)
            ax.plot(tr[-1, 0], tr[-1, 1], 'o', color='#d1361f', ms=7)
        if run['start']:
            ax.plot(*run['start'], 'o', color='#2a9d3a', ms=7)
        calls = ', '.join(_call_label(st) for st in run['steps'])
        ax.set_title(textwrap.fill(f'#{k}  {calls or "(no action: rejected in reply)"}', 52), fontsize=8)
        ax.set_xlim(-2.8, 2.8); ax.set_ylim(-2.6, 2.6); ax.set_aspect('equal')
        ax.tick_params(labelsize=7)
    fig.suptitle('LLM -> Nav2 demo (green = start, red = end; instructions in demo_transcript.md)', fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / 'demo_trace.png', dpi=130)
    print('→', OUT / 'demo_trace.png')


if __name__ == '__main__':
    main()
