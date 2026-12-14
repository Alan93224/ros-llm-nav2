"""極簡 Ollama /api/chat 客戶端（只用標準函式庫，不需要額外套件）。"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

OLLAMA_HOST = os.environ.get('OLLAMA_HOST_URL', 'http://127.0.0.1:11434')


def chat(model: str, messages: list[dict], tools: list[dict] | None = None, *,
         temperature: float = 0.0, num_ctx: int = 8192, timeout: float = 300.0,
         host: str = OLLAMA_HOST, think: bool | None = None) -> dict:
    """呼叫一次 /api/chat（stream=False），回傳 response JSON（含 message.tool_calls）。"""
    body = {'model': model, 'messages': messages, 'stream': False,
            'options': {'temperature': temperature, 'num_ctx': num_ctx}}
    if tools:
        body['tools'] = tools
    if think is not None:  # qwen3 等推理模型：False = 關掉 thinking（不支援的模型不要送）
        body['think'] = think
    req = urllib.request.Request(f'{host}/api/chat', data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'Ollama HTTP {e.code}: {e.read().decode(errors="replace")}') from e
    except urllib.error.URLError as e:
        raise RuntimeError(f'連不到 Ollama ({host})：{e.reason}。ollama serve 有在跑嗎？') from e
