#!/usr/bin/env python3
"""產生「有房間圖卡」的模擬世界 + 有彩色攝影機的機器人模型。
輸入：maps/locations.yaml、sim/signs/<key>.png、Nav2 內建的 tb3_sandbox 地圖與 world / robot xacro。
輸出：sim/home_world.sdf.xacro、sim/gz_waffle_cam.sdf.xacro
圖卡貼在每個地點「機器人抵達時面向的那面牆」前 4 cm（貼牆、不擋路）；地板畫一圈房間顏色（只有外觀、沒有碰撞）。
"""
import math, os, re
import numpy as np, yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARE = '/opt/ros/jazzy/share'
KEY = {'充電座': 'dock', '廚房': 'kitchen', '臥室': 'bedroom', '客廳': 'living', '門口': 'door', '書房': 'study'}
COLOR = {'dock': (46,160,67), 'kitchen': (230,120,20), 'bedroom': (130,80,200),
         'living': (40,110,220), 'door': (150,95,50), 'study': (20,150,150)}
# 圖卡方向（度）：預設 = 地點的 yaw（機器人抵達時面向的方向）；充電座前方是空地，改貼在背後的牆
FACE = {'dock': 180}
SHIFT = {'living': -0.27}   # 沿牆平移（m，正=朝向的左手邊）：客廳和門口同一面牆，客廳往右
SIGN_W, SIGN_H = 0.40, 0.30

def load_map():
    y = yaml.safe_load(open(f'{SHARE}/nav2_bringup/maps/tb3_sandbox.yaml'))
    raw = open(f'{SHARE}/nav2_bringup/maps/' + y['image'], 'rb').read()
    tok, pos = [], 0                            # P5 header：magic W H maxval（中間可能有 # 註解）
    while len(tok) < 4:
        while raw[pos:pos+1].isspace(): pos += 1
        if raw[pos:pos+1] == b'#':
            pos = raw.index(b'\n', pos) + 1; continue
        end = pos
        while not raw[end:end+1].isspace(): end += 1
        tok.append(raw[pos:end]); pos = end
    w, h = int(tok[1]), int(tok[2])
    img = np.frombuffer(raw[pos+1:pos+1+w*h], np.uint8).reshape(h, w)
    return img < 100, y['resolution'], y['origin'][0], y['origin'][1]

OCC, RES, OX, OY = load_map()
def ray(x, y, deg, maxd=4.0):
    for d in np.arange(0, maxd, 0.01):
        px, py = x + d*math.cos(math.radians(deg)), y + d*math.sin(math.radians(deg))
        c, r = int((px-OX)/RES), OCC.shape[0]-1-int((py-OY)/RES)
        if OCC[r, c]:
            return d
    return None

def sign_model(key, x, y, yaw):
    png = os.path.join(ROOT, 'sim', 'signs', key + '.png')
    return f'''
    <model name="sign_{key}">
      <static>true</static>
      <pose>{x:.3f} {y:.3f} {SIGN_H/2+0.05:.3f} 0 0 {yaw:.4f}</pose>
      <link name="link">
        <visual name="front">
          <pose>0.006 0 0 1.5708 0 1.5708</pose>
          <geometry><plane><normal>0 0 1</normal><size>{SIGN_W} {SIGN_H}</size></plane></geometry>
          <material><diffuse>1 1 1 1</diffuse><ambient>1 1 1 1</ambient>
            <pbr><metal><albedo_map>{png}</albedo_map><metalness>0</metalness><roughness>1</roughness></metal></pbr></material>
        </visual>
        <visual name="board">
          <geometry><box><size>0.01 {SIGN_W+0.02} {SIGN_H+0.02}</size></box></geometry>
          <material><diffuse>0.25 0.25 0.25 1</diffuse><ambient>0.25 0.25 0.25 1</ambient></material>
        </visual>
      </link>
    </model>'''

def floor_patch(key, x, y):
    r, g, b = (c/255 for c in COLOR[key])
    return f'''
    <model name="floor_{key}">
      <static>true</static>
      <pose>{x:.3f} {y:.3f} 0.002 0 0 0</pose>
      <link name="link">
        <visual name="v">
          <geometry><cylinder><radius>0.32</radius><length>0.002</length></cylinder></geometry>
          <material><diffuse>{r:.2f} {g:.2f} {b:.2f} 1</diffuse><ambient>{r:.2f} {g:.2f} {b:.2f} 1</ambient></material>
        </visual>
      </link>
    </model>'''

def main():
    locs = yaml.safe_load(open(os.path.join(ROOT, 'maps', 'locations.yaml')))['locations']
    models = []
    for L in locs:
        key = KEY[L['name']]
        face = FACE.get(key, L['yaw'])
        a = math.radians(face)
        sx, sy = L['x'], L['y']
        s = SHIFT.get(key, 0.0)                  # 沿牆（face 的左手方向）平移
        sx, sy = sx - s*math.sin(a), sy + s*math.cos(a)
        # 圖卡整個寬度內最近的牆（牆角是 V 字形，只看中心會讓圖卡兩邊插進牆裡）
        ds = [ray(sx - t*math.sin(a), sy + t*math.cos(a), face) for t in np.linspace(-SIGN_W/2, SIGN_W/2, 9)]
        assert None not in ds, (key, '前方找不到牆')
        d = min(ds)
        wx, wy = sx + (d-0.04)*math.cos(a), sy + (d-0.04)*math.sin(a)
        # 圖卡正面（+x）朝向機器人
        models.append(sign_model(key, wx, wy, a + math.pi))
        models.append(floor_patch(key, L['x'], L['y']))
        print(f'{L["name"]:4s} {key:8s} 圖卡 ({wx:+.2f},{wy:+.2f}) 距離地點 {d-0.04:.2f} m')
    base = open(f'{SHARE}/nav2_minimal_tb3_sim/worlds/tb3_sandbox.sdf.xacro', encoding='utf-8').read()
    base = base.replace('<shadows>0</shadows>', '<shadows>0</shadows>\n      <ambient>0.9 0.9 0.9 1</ambient>', 1)   # 背光面不要太暗
    i = base.rindex('</world>')
    world = base[:i] + '\n    <!-- 以下由 sim/make_home_world.py 產生：房間圖卡 + 地板顏色 -->' + ''.join(models) + '\n  ' + base[i:]
    open(os.path.join(ROOT, 'sim', 'home_world.sdf.xacro'), 'w', encoding='utf-8').write(world)

    robot = open(f'{SHARE}/nav2_minimal_tb3_sim/urdf/gz_waffle.sdf.xacro', encoding='utf-8').read()
    cam = '''
        <!-- 加：彩色攝影機（ROS topic /camera/image_raw，由 start_sim.sh 的 world home 模式啟動 bridge 轉出） -->
        <sensor name="rgb_camera" type="camera">
          <always_on>1</always_on>
          <update_rate>10</update_rate>
          <topic>camera/image_raw</topic>
          <pose>0.064 -0.047 0.107 0 0 0</pose>
          <gz_frame_id>camera_rgb_optical_frame</gz_frame_id>
          <camera name="rgb">
            <horizontal_fov>1.2</horizontal_fov>
            <image><width>640</width><height>480</height></image>
            <clip><near>0.02</near><far>20</far></clip>
          </camera>
        </sensor>'''
    m = list(re.finditer(r'</sensor>', robot))
    j = [x for x in m if x.start() > robot.index('intel_realsense_r200_depth')][0].end()
    open(os.path.join(ROOT, 'sim', 'gz_waffle_cam.sdf.xacro'), 'w', encoding='utf-8').write(robot[:j] + cam + robot[j:])
    print('wrote sim/home_world.sdf.xacro, sim/gz_waffle_cam.sdf.xacro')

if __name__ == '__main__':
    main()
