#!/usr/bin/env bash
# 啟動 Ollama 0.12.6（container 沒有 systemd，用 nohup）。只綁 127.0.0.1，外部用 SSH port forwarding 連。
# 模型目錄：有設 OLLAMA_MODELS 就用；否則若有 /root/ollama_models（原本的開發機）就用它；都沒有就用 Ollama 預設 ~/.ollama/models
if [ -z "$OLLAMA_MODELS" ] && [ -d /root/ollama_models ]; then export OLLAMA_MODELS=/root/ollama_models; fi
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_KEEP_ALIVE=${OLLAMA_KEEP_ALIVE:-5m}   # 閒置 5 分鐘自動把模型移出 GPU
export CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0}
# ollama 執行檔：OLLAMA_BIN > PATH 上的 ollama > /root/opt/ollama-0.12.6（driver 535 只能用 0.12.x，見 README）
OLLAMA=${OLLAMA_BIN:-$(command -v ollama || echo /root/opt/ollama-0.12.6/bin/ollama)}
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"; cd "$ROOT"   # 專案根目錄（clone 到哪裡都可以）
if curl -s -m 2 http://127.0.0.1:11434/api/version >/dev/null; then echo "ollama already running"; exit 0; fi
mkdir -p $ROOT/logs
setsid nohup $OLLAMA serve > $ROOT/logs/ollama.log 2>&1 &
echo $! > $ROOT/logs/ollama.pid
for i in $(seq 1 30); do curl -s -m 1 http://127.0.0.1:11434/api/version && { echo; echo "ollama up, pid $(cat $ROOT/logs/ollama.pid)"; exit 0; }; sleep 1; done
echo "ollama failed to start, see logs/ollama.log"; exit 1
