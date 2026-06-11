# camera_stream_ros2

A clean ROS2 package for multi-camera RTSP streaming with support for multiple encoder backends, ROS2 Image topics, and a modern PyQt6 receiver GUI.

---

## Package Structure

```
camera_stream_ros2/
├── camera_stream_ros2/
│   ├── modules/
│   │   ├── v4l2_scanner.py      # V4L2 device capability enumeration
│   │   ├── encoders.py          # GStreamer pipeline builders (all backends)
│   │   ├── rtsp_server.py       # RTSP server + mount-point manager
│   │   ├── ros_bridge.py        # ROS2 Image topic → GStreamer appsrc
│   │   ├── discovery.py         # UDP discovery (broadcaster + listener)
│   │   └── config_loader.py     # cameras.yaml parser
│   ├── nodes/
│   │   ├── streamer_node.py     # ROS2 node: starts RTSP server
│   │   └── receiver_node.py     # PyQt6 GUI entry point
│   └── gui/
│       ├── app.py               # Main application window
│       ├── video_tile.py        # Per-stream video tile widget
│       └── styles.py            # Dark QSS stylesheet
├── config/
│   ├── cameras.yaml             # Camera / ROS topic configuration
│   └── receiver.yaml            # Receiver GUI configuration
├── launch/
│   └── streamer.launch.py
├── scripts/
│   └── setup_camera.sh          # Interactive camera setup tool
├── package.xml
└── setup.py
```

---

## Encoder Backends

| Backend | GStreamer element | Use case |
|---|---|---|
| `mjpeg` | native `image/jpeg` → `rtpjpegpay` | USB webcams with MJPEG output |
| `h264_native` | `video/x-h264` → `h264parse` | Logitech C920 / cams with built-in H.264 |
| `h264_software` | `videoconvert` → `x264enc` | Universal – any Linux x86/ARM |
| `h264_v4l2m2m` | `v4l2h264enc` | Raspberry Pi 4/5, Rockchip, AllWinner |
| `h264_nvv4l2` | `nvv4l2h264enc` | NVIDIA Jetson Nano / NX / AGX / **Orin** |

---

## Dependencies

```bash
# ROS2 (Humble / Iron / Jazzy)
sudo apt install ros-$ROS_DISTRO-rclpy ros-$ROS_DISTRO-sensor-msgs \
                 ros-$ROS_DISTRO-cv-bridge

# GStreamer
sudo apt install libgstreamer1.0-dev gstreamer1.0-plugins-base \
                 gstreamer1.0-plugins-good gstreamer1.0-plugins-bad \
                 gstreamer1.0-plugins-ugly gstreamer1.0-rtsp \
                 gir1.2-gst-rtsp-server-1.0 gir1.2-gstreamer-1.0 \
                 python3-gi

# V4L2
sudo apt install v4l-utils python3-pyudev

# GUI
pip install PyQt6
# or: sudo apt install python3-pyqt6

# Python YAML
pip install pyyaml
```

---

## Quick Start

### 1. Configure cameras

```bash
# Interactive setup wizard – detects cameras and asks for settings
./scripts/setup_camera.sh

# Or edit manually:
nano config/cameras.yaml
```

### 2. Build and source

```bash
cd ~/ros2_ws
colcon build --packages-select camera_stream_ros2
source install/setup.bash
```

### 3. Run the streamer

```bash
# Default config
ros2 run camera_stream_ros2 streamer

# Custom config path
ros2 run camera_stream_ros2 streamer \
    --ros-args -p config:=/path/to/cameras.yaml

# Via launch file
ros2 launch camera_stream_ros2 streamer.launch.py
```

### 4. Run the receiver GUI

```bash
# On any machine on the same LAN (or the same machine)
ros2 run camera_stream_ros2 receiver

# With custom receiver config
ros2 run camera_stream_ros2 receiver \
    --ros-args -p config:=/path/to/receiver.yaml
```

---

## Unicast Mode (no broadcast)

When your network blocks broadcast (managed switches, VLANs):

**Streamer** `cameras.yaml`:
```yaml
rtsp_server:
  discovery:
    mode: unicast
    receiver_ips:
      - 192.168.1.101
      - 192.168.1.102
```

**Receiver** `receiver.yaml`:
```yaml
discovery:
  mode: unicast
  allowed_ips:
    - 192.168.1.50   # your streamer IP
```

---

## Streaming ROS2 Image Topics

```yaml
# cameras.yaml
ros_topics:
  - name: thermal
    topic: /thermal_camera/image_raw
    encoder: h264_software
    compressed: false
    profiles:
      default:
        width: 640
        height: 480
        fps: 15
        bitrate: 1500
```

The stream appears at `rtsp://<host>:8554/thermal`.

---

## RTSP URL Pattern

```
rtsp://<streamer-ip>:8554/<camera-name>            ← first profile (default)
rtsp://<streamer-ip>:8554/<camera-name>_<profile>  ← other profiles
```

Example for `front_cam` with profiles `high`, `medium`, `low`:
```
rtsp://192.168.1.50:8554/front_cam          ← high (default)
rtsp://192.168.1.50:8554/front_cam_medium
rtsp://192.168.1.50:8554/front_cam_low
```

---

## Camera Setup Script

```bash
./scripts/setup_camera.sh
```

The script will:
1. Detect all `/dev/video*` capture nodes
2. Query capabilities via `v4l2-ctl`
3. Display a table of supported resolutions and formats
4. Ask for a friendly name, encoder backend, and high/medium/low quality settings
5. Output a ready-to-paste `cameras.yaml` snippet
