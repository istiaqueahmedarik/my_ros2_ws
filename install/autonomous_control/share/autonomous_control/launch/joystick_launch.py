"""
Launch file for the autonomous_control package.

Usage examples
--------------
# Default IP (192.168.2.117) and port (8888):
  ros2 launch autonomous_control joystick_launch.py

# Override target IP:
  ros2 launch autonomous_control joystick_launch.py target_ip:=10.0.0.50

# Override both IP and port:
  ros2 launch autonomous_control joystick_launch.py target_ip:=10.0.0.50 target_port:=6000
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description() -> LaunchDescription:

    # ---- Declare launch arguments (overridable from CLI) --------------------
    target_ip_arg = DeclareLaunchArgument(
        'target_ip',
        default_value='192.168.2.155',
        description='Target IP address for UDP packets',
    )

    target_port_arg = DeclareLaunchArgument(
        'target_port',
        default_value='5010',
        description='Target UDP port number',
    )

    # ---- Joy driver node (publishes /joy) -----------------------------------
    # joy_node = Node(
    #     package='joy',
    #     executable='joy_node',
    #     name='joy_node',
    #     output='screen',
    #     respawn=True,
    #     respawn_delay=3.0,
    #     parameters=[{
    #         'dev': '/dev/main',
    #         'device_id': '0',
    #         'deadzone': 0.05,
    #         'autorepeat_rate': 20.0,
    #     }],
    # )

    # ---- Joystick-to-UDP bridge node ----------------------------------------
    joystick_node = Node(
        package='autonomous_control',
        executable='joystick_node',
        name='joystick_node',
        output='screen',
        respawn=True,
        respawn_delay=3.0,
        parameters=[{
            'target_ip': LaunchConfiguration('target_ip'),
            'target_port': LaunchConfiguration('target_port'),
        }],
    )

    return LaunchDescription([
        target_ip_arg,
        target_port_arg,
       # joy_node,
        joystick_node,
    ])
