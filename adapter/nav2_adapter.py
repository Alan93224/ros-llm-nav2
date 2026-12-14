"""真 Nav2 adapter：透過 nav2_simple_commander.BasicNavigator 控制 Gazebo 中的 TurtleBot3。

使用前：
    source /opt/ros/jazzy/setup.bash; export ROS_DOMAIN_ID=42
    ./scripts/start_sim.sh
"""
from __future__ import annotations

import math
import time

import rclpy
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.time import Time
from tf2_ros import Buffer, TransformListener

from adapter.base import LocationTable, RobotAdapter, result

_RESULT_NAME = {TaskResult.SUCCEEDED: 'SUCCEEDED', TaskResult.CANCELED: 'CANCELED',
                TaskResult.FAILED: 'FAILED', TaskResult.UNKNOWN: 'UNKNOWN'}


def _yaw_from_quat(q) -> float:
    return math.degrees(math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)))


class Nav2Adapter(RobotAdapter):
    def __init__(self, locations: LocationTable | None = None, *, nav_timeout_s: float = 120.0,
                 spin_timeout_s: float = 30.0, set_initial_pose: bool = False, verbose: bool = True):
        super().__init__(locations)
        if not rclpy.ok():
            rclpy.init()
        self.nav = BasicNavigator(node_name='llm_nav2_adapter')
        self.nav_timeout_s = nav_timeout_s
        self.spin_timeout_s = spin_timeout_s
        self.verbose = verbose
        self._pose = None
        qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                         reliability=ReliabilityPolicy.RELIABLE)
        self.nav.create_subscription(PoseWithCovarianceStamped, 'amcl_pose', self._on_pose, qos)
        # 位置優先用 TF map->base_link（odom 高頻更新）；/amcl_pose 只在移動一段距離後才發布、會落後
        self._tf = Buffer()
        self._tf_listener = TransformListener(self._tf, self.nav, spin_thread=False)
        self.trace: list[tuple[float, float, float]] = []   # (t, x, y)，給 demo 畫軌跡
        self.record_trace = False
        if set_initial_pose:  # config/nav2_params.yaml 已讓 AMCL 自動設定，通常不需要
            start = self.locations.resolve(self.locations.start)
            self.nav.setInitialPose(self._make_pose(start.x, start.y, start.yaw))
        self._wait_nav2_active()

    # ---------- helpers ----------
    def _wait_nav2_active(self, nodes=('amcl', 'bt_navigator'), timeout_s: float = 120.0):
        """取代 BasicNavigator.waitUntilNav2Active()：原版的 get_state 呼叫沒有逾時，偶爾會永遠卡住。
        這裡每次呼叫 5 s 逾時、失敗就重試，總共超過 timeout_s 才報錯。"""
        from lifecycle_msgs.srv import GetState
        t0 = time.time()
        for node in nodes:
            cli = self.nav.create_client(GetState, f'{node}/get_state')
            while True:
                if time.time() - t0 > timeout_s:
                    raise RuntimeError(f'Nav2 節點 {node} 在 {timeout_s:.0f}s 內沒有變成 active')
                if not cli.wait_for_service(timeout_sec=5.0):
                    continue
                fut = cli.call_async(GetState.Request())
                rclpy.spin_until_future_complete(self.nav, fut, timeout_sec=5.0)
                if fut.done() and fut.result() is not None and fut.result().current_state.label == 'active':
                    break
                time.sleep(1.0)
            self.nav.destroy_client(cli)
        if self.verbose:
            print(f'    [nav2] Nav2 active（{time.time() - t0:.1f}s）', flush=True)

    def _on_pose(self, msg):
        self._pose = msg.pose.pose

    def _make_pose(self, x, y, yaw_deg) -> PoseStamped:
        p = PoseStamped()
        p.header.frame_id = 'map'
        p.header.stamp = self.nav.get_clock().now().to_msg()
        p.pose.position.x, p.pose.position.y = float(x), float(y)
        p.pose.orientation.z = math.sin(math.radians(yaw_deg) / 2)
        p.pose.orientation.w = math.cos(math.radians(yaw_deg) / 2)
        return p

    def _tf_xyyaw(self):
        try:
            tr = self._tf.lookup_transform('map', 'base_link', Time())
        except Exception:
            return None
        t = tr.transform
        return t.translation.x, t.translation.y, _yaw_from_quat(t.rotation)

    def _current_xyyaw(self, wait_s: float = 2.0):
        t0 = time.time()
        rclpy.spin_once(self.nav, timeout_sec=0.1)
        while time.time() - t0 < wait_s:
            pose = self._tf_xyyaw()
            if pose is not None:
                return pose
            rclpy.spin_once(self.nav, timeout_sec=0.1)
        while self._pose is None and time.time() - t0 < wait_s:
            rclpy.spin_once(self.nav, timeout_sec=0.1)
        if self._pose is None:
            return None
        return self._pose.position.x, self._pose.position.y, _yaw_from_quat(self._pose.orientation)

    def _wait_task(self, timeout_s: float, label: str):
        t0 = time.time()
        last_print = 0.0
        last_trace = 0.0
        while not self.nav.isTaskComplete():
            el = time.time() - t0
            if self.record_trace and el - last_trace >= 0.3:
                p = self._tf_xyyaw()
                if p is not None:
                    self.trace.append((time.time(), p[0], p[1]))
                last_trace = el
            if el > timeout_s:
                self.nav.cancelTask()
                return 'TIMEOUT', el
            if self.verbose and el - last_print > 5:
                fb = self.nav.getFeedback()
                rem = getattr(fb, 'distance_remaining', None)
                print(f'    [nav2] {label} {el:.0f}s' + (f', 剩 {rem:.2f} m' if rem is not None else ''),
                      flush=True)
                last_print = el
        return _RESULT_NAME.get(self.nav.getResult(), str(self.nav.getResult())), time.time() - t0

    # ---------- tools ----------
    def navigate_to(self, location: str) -> dict:
        loc = self.locations.resolve(location)
        if loc is None:
            return result('rejected', f'未知地點「{location}」')
        if not self.nav.goToPose(self._make_pose(loc.x, loc.y, loc.yaw)):
            return result('failed', f'Nav2 拒絕了前往「{loc.name}」的目標')
        status, el = self._wait_task(self.nav_timeout_s, f'→{loc.name}')
        pose = self._current_xyyaw()
        where = f'，目前 x={pose[0]:.2f}, y={pose[1]:.2f}' if pose else ''
        if status == 'SUCCEEDED':
            return result('success', f'已抵達「{loc.name}」，花費 {el:.1f} s{where}')
        if status == 'TIMEOUT':
            return result('failed', f'前往「{loc.name}」超過 {self.nav_timeout_s:.0f} s 未抵達，已取消{where}')
        return result('failed', f'前往「{loc.name}」失敗（Nav2: {status}）{where}')

    def spin(self, degrees: float) -> dict:
        if not self.nav.spin(spin_dist=math.radians(degrees), time_allowance=int(self.spin_timeout_s)):
            return result('failed', 'Nav2 拒絕了旋轉指令')
        status, el = self._wait_task(self.spin_timeout_s + 5, f'spin {degrees:.0f}°')
        if status == 'SUCCEEDED':
            return result('success', f'已旋轉 {degrees:.0f}°，花費 {el:.1f} s')
        return result('failed', f'旋轉失敗（Nav2: {status}）')

    def get_pose(self) -> dict:
        pose = self._current_xyyaw()
        if pose is None:
            return result('failed', '讀不到機器人位置（TF map→base_link 與 /amcl_pose 都沒有，定位尚未初始化？）')
        return self._pose_result(*pose)

    def recover(self) -> None:
        """卡住時的復原（eval 重置用，不給 LLM）：清 costmap、後退 0.15 m。"""
        self.nav.clearAllCostmaps()
        if self.nav.backup(backup_dist=0.15, backup_speed=0.05, time_allowance=10):
            self._wait_task(15, 'backup')
        self.nav.clearAllCostmaps()

    def reset_to(self, location: str, tries: int = 3) -> bool:
        """回到指定地點（eval 每題開始前用），失敗會 recover 後重試。"""
        for i in range(tries):
            pose = self.get_pose().get('data', {})
            if pose.get('nearest_location') == location and pose.get('distance_m', 9) <= 0.4:
                return True
            r = self.navigate_to(location)
            if r['status'] == 'success':
                return True
            print(f'  ! 重置第 {i + 1} 次失敗：{r["reason"]}，清 costmap + 後退後重試', flush=True)
            self.recover()
        return False

    def stop(self) -> dict:
        # 目前 agent 是同步執行，stop 主要用在任務被中斷後；cancelTask 在沒有任務時也安全
        self.nav.cancelTask()
        return result('success', '已送出取消，機器人停止')

    def close(self) -> None:
        self.nav.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
