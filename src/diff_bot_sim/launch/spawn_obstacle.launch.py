import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess
from launch.substitutions import LaunchConfiguration


def generate_launch_description():
    """Spawn a single obstacle into the running Gazebo simulation."""

    pkg_share = get_package_share_directory('diff_bot_sim')

    # Launch arguments
    obs_type = LaunchConfiguration('type')
    x = LaunchConfiguration('x')
    y = LaunchConfiguration('y')
    z = LaunchConfiguration('z')
    name = LaunchConfiguration('name')

    declare_type = DeclareLaunchArgument(
        'type', default_value='box',
        description='Obstacle type: box or cylinder')

    declare_x = DeclareLaunchArgument('x', default_value='2.0')
    declare_y = DeclareLaunchArgument('y', default_value='0.0')
    declare_z = DeclareLaunchArgument('z', default_value='0.5')
    declare_name = DeclareLaunchArgument(
        'name', default_value='dynamic_obstacle',
        description='Unique name for the spawned obstacle')

    # Use gz service to spawn model
    # The SDF file path is constructed from the type argument
    spawn = ExecuteProcess(
        cmd=[
            'gz', 'service',
            '-s', '/world/nav_test_world/create',
            '--reqtype', 'gz.msgs.EntityFactory',
            '--reptype', 'gz.msgs.Boolean',
            '--timeout', '5000',
            '--req',
            ['sdf_filename: "',
             os.path.join(pkg_share, 'models', 'obstacle_'),
             obs_type, '/model.sdf"',
             ' pose: {position: {x: ', x,
             ', y: ', y,
             ', z: ', z,
             '}} name: "', name, '"'],
        ],
        output='screen',
    )

    return LaunchDescription([
        declare_type,
        declare_x,
        declare_y,
        declare_z,
        declare_name,
        spawn,
    ])
