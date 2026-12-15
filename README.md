# ros-llm-nav2 — 用中文指令控制 Nav2 TurtleBot（LLM tool calling）

一句中文指令（例如「我想喝水」）→ 本機 LLM（Ollama，qwen3:8b-q8_0）用 tool calling 拆成動作
→ 參數驗證層（擋掉不存在的地點、不合理的角度）→ ROS 2 Nav2 → Gazebo 模擬中的 TurtleBot3。

## 結果

**瀏覽器裡看到的畫面**：左邊 RViz 俯視地圖（彩色圓圈是 6 個地點），右上是機器人攝影機。

![GUI](docs/images/gui_screenshot.png)

**機器人到達各地點後，攝影機看到的畫面**（`--world home` 場地，每個房間的牆上有圖卡）：

![camera views](docs/images/camera_views.png)

**Nav2 模擬中 4 句指令的實際軌跡**（綠點起點、紅點終點）：
1. 「我想喝水，幫我去拿」→ 去廚房；接著想去「冰箱」被驗證層擋下（冰箱不是地點）
2. 「先去書房，再到門口看看有沒有快遞」→ 書房 → 門口
3. 「繞一圈：廚房、臥室、客廳，最後回充電座」→ 依序 4 個地點
4. 「去浴室」→ 沒有這個地點，不移動、直接回答

![demo trace](docs/images/demo_trace.png)

**評估**（held-out 3：40 題寫好後沒拿來調整過，temperature 0）

| 設定 | 假機器人 | Nav2 模擬 |
|---|---|---|
| qwen3:8b-q8_0 + prompt v3（附地點表）+ 驗證層 | **95.0%** | **94.7%**（36/38） |
| qwen3:8b-q8_0 + prompt v2（沒有地點表） | 92.5% | — |
| qwen2.5:7b q8_0 + prompt v2 | 85.0% | — |

加了圖卡和攝影機的 home 場地重跑 Nav2：同樣 94.7%（36/38），失敗的也是同樣兩題。
失敗的兩題：「到入口那邊」（模型不知道入口＝門口）、「打開冰箱」（走去廚房，應該直接回答做不到）。

<p>
<img src="docs/images/fig_prompt_ablation.png" width="48%">
<img src="docs/images/fig_nav2_ho3_category.png" width="48%">
</p>

## 實作步驟

以下是從零開始架起來的步驟。`$` 是在 ROS 主機上執行，`PS>` 是在自己電腦（Windows PowerShell）執行。

### 0. 環境需求

- Ubuntu 24.04（noble），可以是沒有螢幕的伺服器或 container
- NVIDIA GPU，約 10 GB 顯示記憶體（給 qwen3:8b-q8_0）
- 可以連到 packages.ros.org、ollama.com、github.com

### 1. 安裝 ROS 2 Jazzy + Nav2 + Gazebo Harmonic

```bash
$ export DEBIAN_FRONTEND=noninteractive
$ sudo apt-get update
$ sudo apt-get install -y software-properties-common curl gnupg lsb-release locales
$ sudo add-apt-repository -y universe
$ V=$(curl -s https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | grep -F tag_name | awk -F\" '{print $4}')
$ curl -L -o /tmp/ros2-apt-source.deb \
    "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${V}/ros2-apt-source_${V}.$(. /etc/os-release && echo $VERSION_CODENAME)_all.deb"
$ sudo dpkg -i /tmp/ros2-apt-source.deb
$ sudo apt-get update
$ sudo apt-get install -y \
    ros-jazzy-ros-base ros-jazzy-navigation2 ros-jazzy-nav2-bringup \
    ros-jazzy-nav2-minimal-tb3-sim ros-jazzy-ros-gz ros-jazzy-turtlebot3-msgs \
    ros-jazzy-rviz2 ros-jazzy-rqt-image-view \
    python3-yaml python3-requests python3-numpy python3-matplotlib
```
下載約 650 MB、安裝後約 3.3 GB，大約 10 分鐘。

### 2. 安裝 Ollama 和模型

```bash
$ curl -fsSL https://ollama.com/install.sh | sh        # 一般情況
$ ./scripts/start_ollama.sh                           # 只綁 127.0.0.1:11434（clone 完第 4 步再跑）
$ OLLAMA_HOST=127.0.0.1:11434 ollama pull qwen3:8b-q8_0   # 約 8.9 GB
```
- NVIDIA driver 比較舊（例如 535 / CUDA 12.2）時，新版 Ollama 會退回用 CPU。改用 0.12.6 版：
  ```bash
  $ mkdir -p ~/opt/ollama-0.12.6
  $ curl -L https://github.com/ollama/ollama/releases/download/v0.12.6/ollama-linux-amd64.tgz | tar -xz -C ~/opt/ollama-0.12.6
  $ export OLLAMA_BIN=~/opt/ollama-0.12.6/bin/ollama     # start_ollama.sh 會用這個
  ```
- 模型想放在別的地方：啟動前 `export OLLAMA_MODELS=/路徑`。

### 3. 安裝看畫面用的套件（主機沒有螢幕時）

```bash
$ sudo apt-get install -y --no-install-recommends xvfb x11vnc novnc python3-websockify openbox xterm
```
約 92 MB。用途：主機上開虛擬桌面跑 RViz，再用瀏覽器透過 ssh 通道看。

### 4. 下載程式

```bash
$ git clone https://github.com/Alan93224/ros-llm-nav2.git
$ cd ros-llm-nav2
$ source /opt/ros/jazzy/setup.bash; export ROS_DOMAIN_ID=42     # 每個新開的終端機都要先跑這行
```

### 5. 先用假機器人試（不需要 ROS 模擬）

```bash
$ ./scripts/start_ollama.sh
$ python3 -m llm.run "去廚房然後向右轉90度"
$ python3 -m llm.run -i                      # 互動模式，空白行或 q 離開
```

### 6. 啟動 Nav2 模擬（同一時間只能開一個）

```bash
$ ./scripts/start_sim.sh --world home   # 有房間圖卡 + 地板顏色 + 機器人彩色攝影機
$ ./scripts/start_sim.sh                # 或：沒有裝飾的原始場地
```
約 15 秒後顯示 `Nav2 active (~14s), pid ..., world home`。第一次用 `--world home` 會自動產生
`sim/home_world.sdf.xacro` 和 `sim/gz_waffle_cam.sdf.xacro`。
已經有模擬在跑時 `start_sim.sh` 會拒絕（兩個模擬會讓時間互相打架、RViz 地圖一直閃）。

### 7. 開畫面（瀏覽器看 RViz 地圖 + 機器人攝影機）

```bash
$ ./scripts/start_gui.sh                # 一定要在模擬開好之後才開
```
自己電腦另開一個 PowerShell 建立通道（這個視窗要一直開著）：
```powershell
PS> ssh -L 6080:localhost:6080 <使用者>@<主機> -p <ssh port>
```
瀏覽器打開 `http://localhost:6080/vnc.html` → **Connect** → 左邊側邊欄齒輪 → Scaling mode 選 **Local scaling**。
- 左邊：RViz 俯視地圖，6 個彩色圓圈＋英文名稱是地點（Dock 充電座、Kitchen 廚房、Bedroom 臥室、Living 客廳、
  Entrance 門口、Study 書房），導航時會看到路徑和機器人移動。
- 右上：機器人攝影機，到達地點時會看到那個房間的牆上圖卡（只有 `--world home` 才有畫面）。

### 8. 用中文指令控制機器人

```bash
$ python3 -m llm.run --adapter nav2 -i
$ python3 -m llm.run --adapter nav2 "先去書房，再到門口看看有沒有快遞"
```
可以試：`我想喝水`、`有人按門鈴`、`我好睏`、`逆時針轉半圈`、`我現在在哪裡？`、`去浴室`（不存在 → 應該拒絕）。

互動模式（`-i`）會記得先前的指令，可以說 `執行第一個指令`、`再做一次剛才的`；輸入 `清除` 重新開始，輸入 `q` 離開。
單句模式和評估不使用記憶，每句獨立。

`python3 -u scripts/demo_trace.py` 會跑 4 句 demo 並畫出軌跡圖（輸出到 `docs/demo/`）。

### 9. 結束（照這個順序）

```bash
$ ./scripts/stop_gui.sh
$ ./scripts/stop_sim.sh
$ ./scripts/stop_ollama.sh              # 選用，閒置 5 分鐘後模型會自動移出 GPU
```
要重開模擬或換場地：`stop_gui.sh` → `stop_sim.sh` → `start_sim.sh [--world home]` → `start_gui.sh`。

### 10. 跑評估

```bash
$ python3 -m eval.run_batch --cases eval/instructions_heldout3.yaml --tag HO3                  # 假機器人，約 1 分鐘
$ python3 -u -m eval.run_batch --adapter nav2 --cases eval/instructions_heldout3.yaml --tag nav2_HO3   # Nav2，約 12–15 分鐘（要先開模擬）
$ python3 -m eval.compare HO3                                                                 # 比較表
```
結果存在 `eval/results/`。參考數字（V100）：held-out 3 假機器人 95.0%、Nav2 94.7%（36/38）。

### 11. 改地點或圖卡

1. 地點：改 `maps/locations.yaml`（名稱、別名、座標、相關物品／活動）。座標要在 tb3_sandbox 地圖的空地上。
2. 圖卡：在 Windows 上跑 `python sim/make_signs.py sim/signs`（需要 Pillow、Segoe UI Emoji 和微軟正黑體字型）。
3. 重新產生場地：`python3 sim/make_home_world.py`，再 `stop_sim.sh` → `start_sim.sh --world home`。

## 常見狀況

| 狀況 | 處理 |
|---|---|
| RViz 地圖一直閃 | 同時開了兩個模擬 → `./scripts/stop_sim.sh` 後重開一個，再 stop_gui / start_gui |
| RViz 的 Map 變黃色警告、地圖變暗 | 重開過模擬但沒重開畫面 → `./scripts/stop_gui.sh` 再 `./scripts/start_gui.sh` |
| 攝影機視窗空白 | 模擬不是用 `--world home` 開的 |
| 瀏覽器開 `localhost:6080` 連不上 | ssh 通道的 PowerShell 被關了，或主機上沒跑 `start_gui.sh` |
| `Nav2 not active after 120s` | `./scripts/stop_sim.sh` 後重開；還是不行看 `logs/sim.log` |
| LLM 呼叫連線錯誤 | Ollama 沒開 → `./scripts/start_ollama.sh`，看 `logs/ollama.log` |
| 模型跑在 CPU、很慢 | driver 太舊，改用第 2 步的 Ollama 0.12.6 |
