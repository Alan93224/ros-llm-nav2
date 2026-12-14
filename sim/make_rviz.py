# 由 Nav2 預設 RViz 設定產生 config/rviz_home.rviz：加地點標籤 (MarkerArray) + 機器人攝影機 (Image)
import os
import yaml
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = '/opt/ros/jazzy/share/nav2_bringup/rviz/nav2_default_view.rviz'
c = yaml.safe_load(open(src))
disp = c['Visualization Manager']['Displays']
disp.append({'Class': 'rviz_default_plugins/MarkerArray', 'Enabled': True, 'Name': 'Locations',
             'Namespaces': {'locations': True},
             'Topic': {'Depth': 1, 'Durability Policy': 'Transient Local', 'History Policy': 'Keep Last',
                       'Reliability Policy': 'Reliable', 'Value': '/location_markers'}, 'Value': True})
# 機器人攝影機不放在 RViz 裡（面板太小），由 start_gui.sh 另開 rqt_image_view 視窗
# 拿掉用不到的面板（Views / Selector / Docking），讓攝影機畫面有空間；版面交給 RViz 重新排
c['Panels'] = [p for p in c['Panels'] if p['Name'] not in ('Views', 'Selector', 'Docking', 'Selection', 'Tool Properties')]
wg = c['Window Geometry']
for k in ('QMainWindow State', 'Views', 'Selector', 'Docking', 'Selection', 'Tool Properties', 'RealsenseCamera'):
    wg.pop(k, None)
# 視角：地圖置中、放大
for v in [c['Visualization Manager']['Views']['Current']]:
    v['X'] = 0.0; v['Y'] = 0.0; v['Scale'] = 130
yaml.safe_dump(c, open(os.path.join(ROOT, 'config', 'rviz_home.rviz'), 'w'), sort_keys=False, allow_unicode=True)
print('ok')
