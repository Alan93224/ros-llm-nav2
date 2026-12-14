#!/usr/bin/env bash
# 停止 start_sim.sh 啟動的模擬（整個 process group）
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"; cd "$ROOT"   # 專案根目錄（clone 到哪裡都可以）
pkill -TERM -f "parameter_bridge /camera/image_raw" 2>/dev/null; rm -f logs/camera_bridge.pid   # start_sim.sh --world home 的攝影機 bridge
[ -f logs/sim.pid ] && kill -TERM -- -$(ps -o pgid= $(cat logs/sim.pid) | tr -d ' ') 2>/dev/null
sleep 5
pkill -TERM -f "gz sim -r -s /tmp/nav2_" 2>/dev/null
pkill -TERM -f "nav2_container" 2>/dev/null
pkill -TERM -f "ros2 launch nav2_bringup tb3_simulation_launch.py" 2>/dev/null
sleep 2; ps -eo pid,args | grep -E "gz sim|component_container|ros2 launch|parameter_bridge|robot_state_pub" | grep -v grep || echo "sim stopped"
rm -f logs/sim.pid
