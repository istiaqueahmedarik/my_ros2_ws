"""Launch the lerobot publisher node."""

from launch import LaunchDescription
from launch_ros.actions import Node
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "config_path",
                default_value="config/rarm5_lerobot.yaml",
                description="Path to the arm YAML config file",
            ),
            DeclareLaunchArgument(
                "calibration_path",
                default_value="config/leader_calibration.json",
                description="Path to calibration JSON file",
            ),
            DeclareLaunchArgument(
                "port",
                default_value="/dev/lerobot",
                description="Serial port override (e.g. /dev/ttyACM0). Empty = use config YAML value.",
            ),
            DeclareLaunchArgument(
                "rate_hz",
                default_value="30.0",
                description="Publishing rate in Hz",
            ),
            Node(
                package="lerobot_ros2",
                executable="lerobot_publisher",
                name="lerobot_publisher",
                output="screen",
                parameters=[
                    {
                        "config_path": LaunchConfiguration("config_path"),
                        "calibration_path": LaunchConfiguration("calibration_path"),
                        "port": LaunchConfiguration("port"),
                        "rate_hz": LaunchConfiguration("rate_hz"),
                    }
                ],
            ),
        ]
    )
