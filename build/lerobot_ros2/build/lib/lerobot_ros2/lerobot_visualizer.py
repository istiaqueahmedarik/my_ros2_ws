#!/usr/bin/env python3
"""
ROS2 node: subscribes to /lerobot topic and visualizes the arm in PyBullet.

Receives joint positions as a JSON string from /lerobot, maps the 6 SO101
motor values to the 5-DOF rarm_5 URDF model, and renders in real time.

Usage:
    ros2 run lerobot_ros2 lerobot_visualizer
    ros2 run lerobot_ros2 lerobot_visualizer --ros-args -p config_path:=...
"""

import ast
import os
import time
import signal

import numpy as np
import yaml

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from ament_index_python.packages import get_package_share_directory

try:
    import pybullet as p
    import pybullet_data
    PYBULLET_AVAILABLE = True
except ImportError:
    PYBULLET_AVAILABLE = False

_SHARE_DIR = get_package_share_directory("lerobot_ros2")
_DEFAULT_CONFIG = os.path.join(_SHARE_DIR, "config", "rarm5_lerobot.yaml")
_DEFAULT_URDF = os.path.join(_SHARE_DIR, "urdf", "design.xacro")


class LerobotVisualizer(Node):
    """Subscribe to /lerobot and render arm in PyBullet."""

    JOINT_NAMES = ["joint_1", "joint_2", "joint_3", "joint_4", "joint_5"]

    def __init__(self):
        super().__init__("lerobot_visualizer")

        # Parameters
        self.declare_parameter("config_path", _DEFAULT_CONFIG)
        self.declare_parameter("urdf_path", "")
        self.declare_parameter("rate_hz", 60.0)

        config_path = self.get_parameter("config_path").get_parameter_value().string_value
        urdf_override = self.get_parameter("urdf_path").get_parameter_value().string_value
        self.rate_hz = self.get_parameter("rate_hz").get_parameter_value().double_value

        # Load mapping config
        with open(config_path, "r") as f:
            cfg = yaml.safe_load(f)

        self.joint_mapping = cfg.get("joint_mapping", {})
        self.joint_signs = cfg.get("joint_signs", {})
        self.joint_scales = cfg.get("joint_scales", {})
        self.joint_offsets_deg = cfg.get("joint_offsets_deg", {})
        self.joint_limits = cfg.get("joint_limits", {})

        # Resolve URDF path
        if urdf_override:
            self.urdf_path = urdf_override
        else:
            model_cfg = cfg.get("model", {})
            self.urdf_path = model_cfg.get("urdf_path", _DEFAULT_URDF)

        # State
        self._model_deg = np.array(
            [self.joint_offsets_deg.get(n, 0.0) for n in self.JOINT_NAMES],
            dtype=np.float64,
        )

        # PyBullet
        self.physics_client = None
        self.robot_id = None
        self._joint_indices = {}

        # Subscribe to /lerobot
        self.subscription = self.create_subscription(
            String, "/lerobot", self._lerobot_cb, 10
        )

        self.get_logger().info(f"Visualizer subscribing to /lerobot (URDF: {self.urdf_path})")

    # ------------------------------------------------------------------
    # Joint mapping (6 SO101 → 5 model)
    # ------------------------------------------------------------------
    def _map_leader_to_model(self, leader_pos: np.ndarray) -> np.ndarray:
        model = np.zeros(5)
        for leader_idx_str, joint_name in self.joint_mapping.items():
            li = int(leader_idx_str)
            if li >= len(leader_pos):
                continue
            mi = self.JOINT_NAMES.index(joint_name)
            sign = self.joint_signs.get(joint_name, 1)
            scale = self.joint_scales.get(joint_name, 1.0)
            offset = self.joint_offsets_deg.get(joint_name, 0.0)
            model[mi] = leader_pos[li] * sign * scale + offset
        # Clamp
        for i, name in enumerate(self.JOINT_NAMES):
            lim = self.joint_limits.get(name, {})
            model[i] = np.clip(
                model[i],
                lim.get("min_position", -180.0),
                lim.get("max_position", 180.0),
            )
        return model

    # ------------------------------------------------------------------
    # ROS2 callback
    # ------------------------------------------------------------------
    def _lerobot_cb(self, msg: String):
        try:
            values = ast.literal_eval(msg.data)
            if isinstance(values, list) and len(values) >= 5:
                leader_pos = np.array(values, dtype=np.float64)
                self._model_deg = self._map_leader_to_model(leader_pos)
        except (ValueError, SyntaxError):
            pass  # Ignore malformed messages

    # ------------------------------------------------------------------
    # PyBullet setup
    # ------------------------------------------------------------------
    def start_pybullet(self):
        if not PYBULLET_AVAILABLE:
            self.get_logger().error("pybullet not installed. pip install pybullet")
            return False

        self.physics_client = p.connect(p.GUI)
        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, 0, -9.81)
        p.setRealTimeSimulation(0)
        p.resetDebugVisualizerCamera(
            cameraDistance=0.8, cameraYaw=45, cameraPitch=-30,
            cameraTargetPosition=[0, 0, 0.2],
        )
        p.loadURDF("plane.urdf")

        self.robot_id = p.loadURDF(
            self.urdf_path,
            basePosition=[0, 0, 0],
            baseOrientation=p.getQuaternionFromEuler([0, 0, 0]),
            useFixedBase=True,
        )

        num_joints = p.getNumJoints(self.robot_id)
        for i in range(num_joints):
            info = p.getJointInfo(self.robot_id, i)
            self._joint_indices[info[1].decode("utf-8")] = i

        self._set_link_colors()
        self._update_viz()  # Show home pose
        self.get_logger().info(f"PyBullet loaded — {num_joints} joints")
        return True

    def _set_link_colors(self):
        colors = [
            [0.2, 0.2, 0.2, 1.0],
            [0.85, 0.33, 0.10, 1.0],
            [0.20, 0.60, 0.86, 1.0],
            [0.30, 0.75, 0.40, 1.0],
            [0.90, 0.75, 0.10, 1.0],
            [0.80, 0.20, 0.60, 1.0],
        ]
        for link_idx in range(-1, min(5, p.getNumJoints(self.robot_id))):
            ci = link_idx + 1
            if ci < len(colors):
                p.changeVisualShape(self.robot_id, link_idx, rgbaColor=colors[ci])

    def _update_viz(self):
        if self.robot_id is None:
            return
        rads = np.deg2rad(self._model_deg)
        for i, name in enumerate(self.JOINT_NAMES):
            if name in self._joint_indices:
                p.resetJointState(self.robot_id, self._joint_indices[name], rads[i])

    def is_alive(self) -> bool:
        try:
            return p.isConnected(self.physics_client)
        except Exception:
            return False

    def spin_with_viz(self):
        """Main loop: process ROS2 callbacks and update PyBullet."""
        dt = 1.0 / self.rate_hz

        while rclpy.ok() and self.is_alive():
            t0 = time.monotonic()
            rclpy.spin_once(self, timeout_sec=0)
            self._update_viz()
            p.stepSimulation()
            elapsed = time.monotonic() - t0
            if dt - elapsed > 0:
                time.sleep(dt - elapsed)

    def stop_pybullet(self):
        if self.physics_client is not None:
            p.disconnect(self.physics_client)
            self.physics_client = None
            self.robot_id = None


def main(args=None):
    rclpy.init(args=args)
    node = LerobotVisualizer()

    if not node.start_pybullet():
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
        return

    try:
        node.spin_with_viz()
    except KeyboardInterrupt:
        pass
    finally:
        node.stop_pybullet()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
