#!/usr/bin/env bash
# 關掉 start_gui.sh 開的東西（不影響模擬 / Nav2 / Ollama）
P=("^rviz2 -d" "^python3 sim/location_markers.py" "rqt_image_view /camera/image_raw" "websockify --web /usr/share/novnc 127" "^x11vnc -display :1" "^openbox" "^Xvfb :1")
for p in "${P[@]}"; do pkill -f "$p"; done
sleep 3
for p in "${P[@]}"; do pkill -9 -f "$p"; done   # RViz 有時收到 SIGTERM 卡住不結束
echo "GUI stopped"
