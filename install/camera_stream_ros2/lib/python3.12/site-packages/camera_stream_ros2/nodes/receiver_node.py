"""
receiver_node.py
~~~~~~~~~~~~~~~~
Tkinter receiver GUI entry point.

Usage
-----
  # Via ROS2:
  ros2 run camera_stream_ros2 receiver \\
      --ros-args -p config:=/path/to/receiver.yaml

  # Standalone:
  python -m camera_stream_ros2.nodes.receiver_node
"""
from __future__ import annotations

import os
import sys


def main(args=None) -> None:
    # Resolve config path
    config_path: str | None = None

    # 1. From ROS2 parameter (when launched via ros2 run)
    try:
        import rclpy
        from rclpy.node import Node
        from ament_index_python.packages import get_package_share_directory

        rclpy.init(args=args)
        _node = Node("receiver_gui")
        _node.declare_parameter(
            "config",
            os.path.join(
                get_package_share_directory("camera_stream_ros2"),
                "config", "receiver.yaml",
            ),
        )
        config_path = (
            _node.get_parameter("config")
            .get_parameter_value()
            .string_value
        )
        _node.destroy_node()
        rclpy.try_shutdown()
    except Exception:
        pass

    # 2. Fallback: look for receiver.yaml in common locations
    if not config_path or not os.path.exists(config_path):
        candidates = [
            os.path.join(os.path.dirname(__file__), "..", "..",
                         "..", "config", "receiver.yaml"),
            os.path.expanduser("~/.config/camera_stream_ros2/receiver.yaml"),
            os.path.join(os.getcwd(), "receiver.yaml"),
        ]
        for c in candidates:
            if os.path.exists(c):
                config_path = c
                break

    from ..gui.app import ReceiverApp

    app = ReceiverApp(config_path=config_path)
    app.run()


if __name__ == "__main__":
    main()
