"""
receiver_node.py
~~~~~~~~~~~~~~~~
Standalone PyQt6 receiver GUI entry point.

Usage
-----
  # Standalone (no ROS2 needed for display):
  python -m camera_stream_ros2.nodes.receiver_node

  # Via ROS2:
  ros2 run camera_stream_ros2 receiver \\
      --ros-args -p config:=/path/to/receiver.yaml
"""
from __future__ import annotations

import os
import sys


def main(args=None) -> None:
    # Honour GDK_BACKEND=x11 for compatibility with older GStreamer video sinks
    if "WAYLAND_DISPLAY" in os.environ and "GDK_BACKEND" not in os.environ:
        os.environ["GDK_BACKEND"] = "x11"

    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt

    # High-DPI scaling
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("Camera Stream Receiver")
    app.setOrganizationName("camera_stream_ros2")

    # Resolve config path
    config_path: str | None = None

    # 1. From ROS2 parameter (when launched via ros2 run)
    try:
        import rclpy
        from rclpy.node import Node

        rclpy.init(args=args)
        _node = Node("receiver_gui")
        _node.declare_parameter(
            "config",
            os.path.join(
                os.path.dirname(__file__),
                "..", "..", "..", "config", "receiver.yaml",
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

    # 2. Fallback: look for receiver.yaml next to this file / in the package
    if not config_path:
        candidates = [
            os.path.join(os.path.dirname(__file__), "..", "..", "..", "config", "receiver.yaml"),
            os.path.expanduser("~/.config/camera_stream_ros2/receiver.yaml"),
            os.path.join(os.getcwd(), "receiver.yaml"),
        ]
        for c in candidates:
            if os.path.exists(c):
                config_path = c
                break

    from ..gui.app import ReceiverApp

    window = ReceiverApp(config_path=config_path)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
