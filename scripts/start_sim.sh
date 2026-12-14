#!/usr/bin/env bash
# 啟動 headless TB3 + Nav2 模擬（背景），等兩個 lifecycle manager 都 active
# 用法: ./scripts/start_sim.sh               # 原本的空場地（評估都用這個）
#       ./scripts/start_sim.sh --world home  # 有房間圖卡 + 地板顏色 + 機器人彩色攝影機 (/camera/image_raw)
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"; cd "$ROOT"   # 專案根目錄（clone 到哪裡都可以）
source /opt/ros/jazzy/setup.bash; export ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-42}
mkdir -p logs
# 同時開兩個模擬會一起發 /clock，時間一直往回跳 → RViz 一直重設（地圖閃爍）、Nav2 起不來
if pgrep -f "^gz sim -r -s /tmp/nav2_" >/dev/null || pgrep -f "^/usr/bin/python3 /opt/ros/jazzy/bin/ros2 launch nav2_bringup" >/dev/null; then
  echo "已經有模擬在跑（同時開兩個會讓地圖閃爍）。要重開請先 ./scripts/stop_sim.sh"; exit 1
fi
EXTRA=()
WORLD=sandbox
if [ "$1" = "--world" ]; then WORLD=$2; shift 2; fi
if [ "$WORLD" = "home" ]; then
  [ -f sim/home_world.sdf.xacro ] || python3 sim/make_home_world.py
  EXTRA=(world:=$ROOT/sim/home_world.sdf.xacro robot_sdf:=$ROOT/sim/gz_waffle_cam.sdf.xacro)
elif [ "$WORLD" != "sandbox" ]; then
  echo "unknown world: $WORLD (sandbox | home)"; exit 1
fi
setsid nohup ros2 launch nav2_bringup tb3_simulation_launch.py headless:=True use_rviz:=False \
  params_file:=$ROOT/config/nav2_params.yaml "${EXTRA[@]}" "$@" > logs/sim.log 2>&1 &
echo $! > logs/sim.pid
for i in $(seq 1 60); do
  if [ "$(grep -c 'Managed nodes are active' logs/sim.log)" -ge 2 ]; then
    echo "Nav2 active (~$((i*2))s), pid $(cat logs/sim.pid), world $WORLD"
    if [ "$WORLD" = "home" ]; then
      setsid nohup ros2 run ros_gz_bridge parameter_bridge \
        "/camera/image_raw@sensor_msgs/msg/Image[gz.msgs.Image" --ros-args -p use_sim_time:=true \
        > logs/camera_bridge.log 2>&1 &
      echo $! > logs/camera_bridge.pid
      echo "camera bridge started: /camera/image_raw"
    fi
    exit 0
  fi
  sleep 2
done
echo "Nav2 not active after 120s, see logs/sim.log"; exit 1
