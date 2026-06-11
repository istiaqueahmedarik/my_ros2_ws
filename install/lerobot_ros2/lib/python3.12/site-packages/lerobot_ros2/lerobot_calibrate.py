#!/usr/bin/env python3
"""
ROS2 node: interactive calibration for the SO101 leader arm.

Run this before using the publisher to set the arm's zero/home pose.
Saves calibration data to a JSON file.

Usage:
    ros2 run lerobot_ros2 lerobot_calibrate
    ros2 run lerobot_ros2 lerobot_calibrate --ros-args -p config_path:=path/to/config.yaml
"""

import json
import os
from pathlib import Path

import rclpy
from rclpy.node import Node
from ament_index_python.packages import get_package_share_directory

from lerobot_ros2.leader_arm import (
    LeaderArm,
    SO101_MOTOR_NAMES,
    LEROBOT_AVAILABLE,
)

# Resolve default config from installed package share
_SHARE_DIR = get_package_share_directory("lerobot_ros2")
_DEFAULT_CONFIG = os.path.join(_SHARE_DIR, "config", "rarm5_lerobot.yaml")

try:
    from lerobot.motors.motors_bus import MotorCalibration
except ImportError:
    MotorCalibration = None


class LerobotCalibrate(Node):
    def __init__(self):
        super().__init__("lerobot_calibrate")

        self.declare_parameter("config_path", _DEFAULT_CONFIG)
        self.declare_parameter(
            "calibration_path", "config/leader_calibration.json"
        )
        self.declare_parameter("port", "")

        self.config_path = (
            self.get_parameter(
                "config_path").get_parameter_value().string_value
        )
        self.calibration_path = (
            self.get_parameter("calibration_path")
            .get_parameter_value()
            .string_value
        )
        self.port = (
            self.get_parameter("port").get_parameter_value().string_value
        )

    def run_calibration(self):
        if not LEROBOT_AVAILABLE or MotorCalibration is None:
            self.get_logger().error(
                "lerobot library not installed. Install with: pip install lerobot"
            )
            return

        arm = LeaderArm(config_path=self.config_path, port=self.port)
        arm.connect()
        self.get_logger().info("Connected to SO101 leader arm for calibration")

        try:
            print("\n=== SO101 LEADER ARM CALIBRATION ===")
            print("Move the arm to its desired ZERO / HOME pose, then press Enter.")
            input(">>> ")

            # Read raw tick positions
            raw = arm.read_position_raw()
            print("\nRaw positions (ticks):")
            for name in SO101_MOTOR_NAMES:
                print(f"  {name:20s} = {raw[name]}")

            # Build calibration: current pose = 0 degrees
            calibration = {}
            for name in SO101_MOTOR_NAMES:
                mcfg = arm.motors_cfg[name]
                raw_val = int(raw[name])
                calibration[name] = MotorCalibration(
                    id=mcfg["id"],
                    drive_mode=0,
                    homing_offset=0,
                    range_min=raw_val - 2048,
                    range_max=raw_val + 2047,
                )

            # Apply and verify
            arm.bus.calibration = calibration
            pos = arm.read_position()
            print("\nNormalized positions after calibration:")
            for i, name in enumerate(SO101_MOTOR_NAMES):
                print(f"  {name:20s} = {pos[i]:8.2f} deg")

            save = input("\nSave this calibration? [Y/n]: ").strip().lower()
            if save != "n":
                cal_path = Path(self.calibration_path)
                arm.save_calibration(calibration, cal_path)
                self.get_logger().info(f"Calibration saved to {cal_path}")
            else:
                self.get_logger().info("Calibration NOT saved.")

        finally:
            arm.disconnect()
            self.get_logger().info("Disconnected from leader arm")


def main(args=None):
    rclpy.init(args=args)
    node = LerobotCalibrate()
    try:
        node.run_calibration()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
