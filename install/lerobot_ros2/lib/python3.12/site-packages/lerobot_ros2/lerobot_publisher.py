#!/usr/bin/env python3
"""
ROS2 node: reads SO101 leader arm joint positions and publishes them
as a JSON-formatted string on the /lerobot topic.

Published message example:
    "[12.34, -5.67, 89.01, 23.45, -67.89, 0.12]"

Parameters:
    config_path  (str):   Path to the YAML config file
    calibration_path (str): Path to calibration JSON (optional)
    rate_hz      (float): Publishing rate in Hz (default: 30.0)
"""

import os

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from ament_index_python.packages import get_package_share_directory

from lerobot_ros2.leader_arm import LeaderArm, LEROBOT_AVAILABLE

# Resolve default config from installed package share
_SHARE_DIR = get_package_share_directory("lerobot_ros2")
_DEFAULT_CONFIG = os.path.join(_SHARE_DIR, "config", "rarm5_lerobot.yaml")


class LerobotPublisher(Node):
    def __init__(self):
        super().__init__("lerobot_publisher")

        # Declare parameters
        self.declare_parameter("config_path", _DEFAULT_CONFIG)
        self.declare_parameter("calibration_path", "")
        self.declare_parameter("port", "")
        self.declare_parameter("rate_hz", 30.0)

        config_path = self.get_parameter(
            "config_path").get_parameter_value().string_value
        calibration_path = self.get_parameter(
            "calibration_path").get_parameter_value().string_value
        port = self.get_parameter(
            "port").get_parameter_value().string_value
        rate_hz = self.get_parameter(
            "rate_hz").get_parameter_value().double_value

        # Publisher
        self.publisher_ = self.create_publisher(String, "/lerobot", 10)

        # Connect to leader arm
        self.arm = None
        if LEROBOT_AVAILABLE:
            try:
                self.arm = LeaderArm(
                    config_path=config_path,
                    calibration_path=calibration_path,
                    port=port,
                )
                self.arm.connect()
                self.get_logger().info(
                    f"Connected to SO101 leader arm on {self.arm.port}")
            except Exception as e:
                self.get_logger().error(
                    f"Failed to connect to leader arm: {e}")
                self.arm = None
        else:
            self.get_logger().warn(
                "lerobot library not installed. Publishing dummy data. "
                "Install with: pip install lerobot"
            )

        # Timer
        timer_period = 1.0 / rate_hz
        # Cache last valid reading so transient read errors don't produce "[]"
        self._last_data = "[]"

        self.timer = self.create_timer(timer_period, self.timer_callback)
        self.get_logger().info(
            f"Publishing joint positions on /lerobot at {rate_hz} Hz")

    def timer_callback(self):
        msg = String()

        if self.arm is not None:
            try:
                positions = self.arm.read_position()
                values = [round(float(v), 4) for v in positions]
                self._last_data = str(values)
            except Exception as e:
                self.get_logger().warn(
                    f"Read error (using last value): {e}",
                    throttle_duration_sec=5.0)
            msg.data = self._last_data
        else:
            msg.data = "[]"

        self.publisher_.publish(msg)

    def destroy_node(self):
        if self.arm is not None:
            self.arm.disconnect()
            self.get_logger().info("Disconnected from leader arm")
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = LerobotPublisher()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
