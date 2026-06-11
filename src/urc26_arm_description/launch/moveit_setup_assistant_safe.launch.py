from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription, SetEnvironmentVariable
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def generate_launch_description() -> LaunchDescription:
    moveit_setup_launch = PathJoinSubstitution(
        [FindPackageShare('moveit_setup_assistant'), 'launch', 'setup_assistant.launch.py']
    )

    return LaunchDescription(
        [
            # Force Qt5 apps to use XCB on Wayland sessions.
            SetEnvironmentVariable('QT_QPA_PLATFORM', 'xcb'),
            # Avoid problematic native GL integration in some Wayland/X11 bridge setups.
            SetEnvironmentVariable('QT_XCB_GL_INTEGRATION', 'none'),
            # Use software GL as a conservative workaround for RViz/OGRE segfaults.
            SetEnvironmentVariable('LIBGL_ALWAYS_SOFTWARE', '1'),
            IncludeLaunchDescription(PythonLaunchDescriptionSource(moveit_setup_launch)),
        ]
    )
