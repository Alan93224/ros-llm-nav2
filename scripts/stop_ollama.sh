#!/usr/bin/env bash
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"; cd "$ROOT"   # 專案根目錄（clone 到哪裡都可以）
[ -f logs/ollama.pid ] && kill -TERM $(cat logs/ollama.pid) 2>/dev/null; rm -f logs/ollama.pid
sleep 2; pgrep -af "ollama serve" || echo "ollama stopped"
