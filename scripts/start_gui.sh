#!/usr/bin/env bash
# 開虛擬桌面 + RViz，用瀏覽器 (noVNC) 看。只綁 127.0.0.1，要從自己電腦用 ssh -L 6080:localhost:6080 連。
# 用法: bash scripts/start_gui.sh   （先跑 start_sim.sh）
ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"; cd "$ROOT"   # 專案根目錄（clone 到哪裡都可以）
source /opt/ros/jazzy/setup.bash; export ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-42}
mkdir -p logs
export DISPLAY=:1 LIBGL_ALWAYS_SOFTWARE=1
if ! pgrep -f "^Xvfb :1" >/dev/null; then
  setsid nohup Xvfb :1 -screen 0 1920x1080x24 > logs/gui_xvfb.log 2>&1 &
  sleep 2
  setsid nohup openbox --config-file $ROOT/config/openbox_rc.xml > logs/gui_openbox.log 2>&1 &
  setsid nohup x11vnc -display :1 -localhost -rfbport 5901 -forever -shared -nopw -quiet > logs/gui_x11vnc.log 2>&1 &
  setsid nohup websockify --web /usr/share/novnc 127.0.0.1:6080 127.0.0.1:5901 > logs/gui_novnc.log 2>&1 &
  sleep 2
fi
if ! pgrep -f "^python3 sim/location_markers.py" >/dev/null; then
  setsid nohup python3 sim/location_markers.py > logs/gui_markers.log 2>&1 &   # 地點標籤
fi
# config/rviz_home.rviz = Nav2 預設畫面 + 地點標籤
[ -f config/rviz_home.rviz ] || python3 sim/make_rviz.py
if ! pgrep -f "^rviz2 -d" >/dev/null; then
  setsid nohup rviz2 -d $ROOT/config/rviz_home.rviz \
    --ros-args -p use_sim_time:=true > logs/gui_rviz.log 2>&1 &
fi
# 機器人攝影機視窗（右上角）；只有 start_sim.sh --world home 才有畫面，空場地時是空白
if ! pgrep -f "rqt_image_view /camera/image_raw" >/dev/null; then
  setsid nohup ros2 run rqt_image_view rqt_image_view /camera/image_raw > logs/gui_camera.log 2>&1 &
fi
sleep 3
echo "GUI ready: 在自己電腦跑  ssh -L 6080:localhost:6080 root@<主機> -p <port>"
echo "然後瀏覽器開  http://localhost:6080/vnc.html  按 Connect"
