"""
streamer_node.py
~~~~~~~~~~~~~~~~
ROS2 node: reads ``cameras.yaml``, starts an RTSP server, registers V4L2
camera streams and ROS2 Image topic streams, and broadcasts their presence
via UDP discovery.

Usage
-----
  ros2 run camera_stream_ros2 streamer \\
      --ros-args -p config:=/path/to/cameras.yaml

Or via the launch file:
  ros2 launch camera_stream_ros2 streamer.launch.py
"""
from __future__ import annotations
from ..modules.v4l2_scanner import scan_device
from ..modules.ros_bridge import RosTopicBridge
from ..modules.rtsp_server import RTSPStreamServer
from ..modules.encoders import build_ros_pipeline
from ..modules.discovery import DiscoveryBroadcaster
from ..modules.config_loader import (
    AppConfig, CameraConfig, RosTopicConfig, load_config,
)
from ament_index_python.packages import get_package_share_directory
from rclpy.node import Node
import rclpy

import os
import sys
import threading

import gi
gi.require_version("Gst", "1.0")
gi.require_version("GstRtspServer", "1.0")
from gi.repository import Gst, GLib   # noqa: E402


class StreamerNode(Node):
    """
    ROS2 lifecycle node that manages the RTSP streaming server.
    """

    def __init__(self) -> None:
        super().__init__("camera_streamer")

        # Declare parameter
        default_config = os.path.join(
            get_package_share_directory("camera_stream_ros2"),
            "config",
            "cameras.yaml",
        )
        self.declare_parameter("config", default_config)

        config_path = self.get_parameter(
            "config").get_parameter_value().string_value
        self.get_logger().info(f"Loading config: {config_path}")

        try:
            self._cfg: AppConfig = load_config(config_path)
        except Exception as exc:
            self.get_logger().fatal(f"Failed to load config: {exc}")
            rclpy.shutdown()
            sys.exit(1)

        disc_cfg = self._cfg.rtsp_server.discovery

        # -- Discovery broadcaster -------------------------------------------
        if disc_cfg.mode == "broadcast":
            dest_ips = ["<broadcast>"]
        else:
            dest_ips = disc_cfg.receiver_ips or ["<broadcast>"]

        self._broadcaster = DiscoveryBroadcaster(
            dest_ips=dest_ips,
            port=disc_cfg.port,
            rtsp_port=self._cfg.rtsp_server.port,
        )

        # -- RTSP server -----------------------------------------------------
        self._server = RTSPStreamServer(
            port=self._cfg.rtsp_server.port,
            discovery=self._broadcaster,
        )

        # -- Register V4L2 cameras -------------------------------------------
        for cam in self._cfg.cameras:
            self._register_camera(cam)

        # -- Register ROS topic bridges --------------------------------------
        self._bridges: list[RosTopicBridge] = []
        for rt_cfg in self._cfg.ros_topics:
            self._register_ros_topic(rt_cfg)

        # -- Hot-plug callback so new cameras are auto-registered ------------
        self._server.set_hotplug_callback(self._on_hotplug)
        self._server.start_hotplug_monitor()

        # -- GLib main loop (drives GstRtspServer) in a background thread ----
        self._glib_loop = GLib.MainLoop()
        self._glib_thread = threading.Thread(
            target=self._glib_loop.run, daemon=True
        )
        self._glib_thread.start()

        self.get_logger().info(
            f"Streamer ready.  RTSP port={self._cfg.rtsp_server.port}  "
            f"Discovery mode={disc_cfg.mode}  port={disc_cfg.port}"
        )

    # -----------------------------------------------------------------------

    def _register_camera(self, cam: CameraConfig) -> None:
        device = cam.device
        if not os.path.exists(device):
            self.get_logger().warning(f"Device not found: {device} – skipping")
            return

        self.get_logger().info(
            f"Registering camera: {cam.name}  device={device}")
        dcaps = scan_device(device)
        self._server.register_v4l2_stream(device, cam.profiles, dcaps)

    def _register_ros_topic(self, rt_cfg: RosTopicConfig) -> None:
        self.get_logger().info(
            f"Registering ROS topic stream: {rt_cfg.name}  topic={rt_cfg.topic}"
        )
        for profile in rt_cfg.profiles:
            pipeline_str = build_ros_pipeline(profile)
            if pipeline_str is None:
                self.get_logger().warning(
                    f"Unsupported encoder '{profile.encoder}' for ROS topic "
                    f"'{rt_cfg.name}/{profile.name}' – skipping"
                )
                continue

            route = f"/{rt_cfg.name}" if profile == rt_cfg.profiles[0] \
                else f"/{rt_cfg.name}_{profile.name}"
            codec = "H264" if "h264" in profile.encoder else "MJPEG"

            self._server.register_ros_stream(
                route=route, pipeline=pipeline_str,
                label=f"{rt_cfg.name} {profile.name}", codec=codec,
            )

            # Get the appsrc element from the factory's pipeline so we can
            # feed frames into it from the ROS subscription.
            #
            # NOTE: GstRtspServer creates the pipeline lazily (on first
            # client connect).  We therefore build a *second* lightweight
            # Gst pipeline just to hold the appsrc that the bridge writes
            # into, then tee its output to the RTSP factory appsrc via a
            # shared GstBus.  The simpler approach used here: we let the
            # RTSP factory handle the pipeline and the bridge pushes
            # buffers directly into the named appsrc inside that pipeline
            # once it is created.  We hook into the media-configure signal.
            self._attach_ros_bridge(rt_cfg, profile, route)

    def _attach_ros_bridge(self, rt_cfg: RosTopicConfig, profile, route: str) -> None:
        """
        Hook to the RTSP factory's ``media-configure`` signal so we can
        retrieve the appsrc element and create a :class:`RosTopicBridge`.
        """
        # Retrieve the factory we just registered
        factory = self._server._mounts.match(route)
        if factory is None:
            self.get_logger().warning(f"Could not find factory for {route}")
            return

        node_ref = self  # capture for closure

        def on_media_configure(_factory, media):
            pipeline = media.get_element()
            appsrc = pipeline.get_by_name("src")
            if appsrc is None:
                node_ref.get_logger().warning(
                    f"appsrc 'src' not found in pipeline for {route}"
                )
                return
            bridge = RosTopicBridge(
                node=node_ref,
                topic=rt_cfg.topic,
                appsrc=appsrc,
                width=profile.width,
                height=profile.height,
                fps=profile.fps,
                compressed=rt_cfg.compressed,
            )
            node_ref._bridges.append(bridge)
            node_ref.get_logger().info(
                f"ROS bridge attached: {rt_cfg.topic} → {route}"
            )

        factory.connect("media-configure", on_media_configure)

    def _on_hotplug(self, device_path: str) -> bool:
        """Called by RTSPStreamServer on new V4L2 device."""
        # Look for a matching camera config by device path or name
        for cam in self._cfg.cameras:
            if cam.device == device_path or \
               os.path.realpath(cam.device) == os.path.realpath(device_path):
                self._register_camera(cam)
                return False  # GLib idle callback: return False to remove

        # Unknown device – try to register with a generated name
        self.get_logger().info(
            f"Hotplug: unrecognized device {device_path}, "
            "not in cameras.yaml – ignoring"
        )
        return False

    def destroy_node(self) -> None:
        self._glib_loop.quit()
        self._server.stop()
        super().destroy_node()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(args=None) -> None:
    rclpy.init(args=args)
    node = StreamerNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
