"""
streamer.launch.py
~~~~~~~~~~~~~~~~~~
Launch the camera_stream_ros2 streamer node.

  ros2 launch camera_stream_ros2 streamer.launch.py
  ros2 launch camera_stream_ros2 streamer.launch.py config:=/abs/path/cameras.yaml
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description() -> LaunchDescription:
    pkg_share = FindPackageShare("camera_stream_ros2")

    default_config = PathJoinSubstitution([pkg_share, "config", "cameras.yaml"])

    config_arg = DeclareLaunchArgument(
        "config",
        default_value=default_config,
        description="Absolute path to cameras.yaml",
    )

    streamer_node = Node(
        package="camera_stream_ros2",
        executable="streamer",
        name="camera_streamer",
        output="screen",
        parameters=[{"config": LaunchConfiguration("config")}],
    )

    return LaunchDescription([config_arg, streamer_node])
