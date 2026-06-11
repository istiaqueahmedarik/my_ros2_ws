import sys
if sys.prefix == '/usr':
    sys.real_prefix = sys.prefix
    sys.prefix = sys.exec_prefix = '/home/arik/ros2_ws/src/camera_stream_ros2/install/camera_stream_ros2'
