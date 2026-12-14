#!/usr/bin/env python3
"""把 maps/locations.yaml 的地點畫到 RViz：地板色塊 + 英文名稱 + 朝向箭頭（topic /location_markers，transient_local）。
RViz 的文字字型沒有中文，所以標籤用英文；顏色和 sim/signs 的圖卡、home 世界的地板顏色一致。"""
import math, os
import yaml, rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy
from visualization_msgs.msg import Marker, MarkerArray

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INFO = {'充電座': ('Dock', (46,160,67)), '廚房': ('Kitchen', (230,120,20)), '臥室': ('Bedroom', (130,80,200)),
        '客廳': ('Living', (40,110,220)), '門口': ('Entrance', (150,95,50)), '書房': ('Study', (20,150,150))}

def main():
    rclpy.init(); n = Node('location_markers')
    pub = n.create_publisher(MarkerArray, '/location_markers', QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    arr = MarkerArray()
    for i, L in enumerate(yaml.safe_load(open(os.path.join(ROOT, 'maps', 'locations.yaml')))['locations']):
        eng, (r, g, b) = INFO.get(L['name'], (L['name'], (200, 200, 200)))
        for k, typ in enumerate((Marker.CYLINDER, Marker.TEXT_VIEW_FACING, Marker.ARROW)):
            m = Marker(); m.header.frame_id = 'map'; m.ns = 'locations'; m.id = i*3 + k; m.type = typ
            m.pose.position.x, m.pose.position.y = float(L['x']), float(L['y'])
            m.color.r, m.color.g, m.color.b, m.color.a = r/255, g/255, b/255, 0.45
            if typ == Marker.CYLINDER:
                m.scale.x = m.scale.y = 0.64; m.scale.z = 0.01
            elif typ == Marker.TEXT_VIEW_FACING:
                m.text = eng; m.scale.z = 0.18; m.pose.position.z = 0.35
                m.color.r = m.color.g = m.color.b = 1.0; m.color.a = 1.0
            else:
                yaw = math.radians(L.get('yaw', 0))
                m.pose.orientation.z, m.pose.orientation.w = math.sin(yaw/2), math.cos(yaw/2)
                m.scale.x, m.scale.y, m.scale.z = 0.3, 0.05, 0.05; m.color.a = 0.9
            arr.markers.append(m)
    pub.publish(arr); n.get_logger().info(f'published {len(arr.markers)} markers')
    n.create_timer(2.0, lambda: pub.publish(arr))   # 定期重發：模擬重開（時間倒退）後 RViz 會清掉舊的 marker
    rclpy.spin(n)

if __name__ == '__main__':
    main()
