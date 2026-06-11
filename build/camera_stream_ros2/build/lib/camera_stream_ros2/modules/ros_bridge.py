"""
ros_bridge.py
~~~~~~~~~~~~~
Subscribe to ``sensor_msgs/Image`` (or ``sensor_msgs/CompressedImage``) ROS2
topics and feed frames into a GStreamer ``appsrc`` element so they can be
served over RTSP.

One :class:`RosTopicBridge` instance handles **one** topic → **one** appsrc.
The streamer node creates as many bridges as there are ``ros_topics`` entries
in cameras.yaml.

Dependencies: rclpy, sensor_msgs, cv_bridge, numpy.
"""
from __future__ import annotations

import time
import threading
from typing import Optional

import numpy as np

import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gst, GLib   # noqa: E402

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image, CompressedImage
from cv_bridge import CvBridge


class RosTopicBridge:
    """
    Subscribes to a ROS2 image topic and pushes resized/converted BGR frames
    into a GStreamer appsrc element.

    Parameters
    ----------
    node:
        An ``rclpy.Node`` to create the subscription on.
    topic:
        ROS2 image topic name (raw ``Image`` or ``CompressedImage``).
    appsrc:
        The ``appsrc`` GStreamer element from the already-constructed pipeline.
    width / height / fps:
        Target frame dimensions and rate.  Frames are resized if needed.
    compressed:
        Set True if the topic carries ``sensor_msgs/CompressedImage``.
    """

    def __init__(
        self,
        node:        Node,
        topic:       str,
        appsrc:      Gst.Element,
        width:       int,
        height:      int,
        fps:         int,
        compressed:  bool = False,
    ):
        self._appsrc  = appsrc
        self._width   = width
        self._height  = height
        self._fps     = fps
        self._bridge  = CvBridge()
        self._pts     = 0
        self._duration = Gst.util_uint64_scale_int(1, Gst.SECOND, fps)  # ns per frame
        self._lock    = threading.Lock()
        self._last_ts: Optional[float] = None

        if compressed:
            node.create_subscription(
                CompressedImage, topic, self._on_compressed, 10
            )
        else:
            node.create_subscription(
                Image, topic, self._on_raw, 10
            )

    # -- ROS callbacks -------------------------------------------------------

    def _on_raw(self, msg: Image) -> None:
        try:
            frame = self._bridge.imgmsg_to_cv2(msg, desired_encoding="bgr8")
            self._push(frame)
        except Exception as exc:
            print(f"[RosBridge] imgmsg_to_cv2 error: {exc}")

    def _on_compressed(self, msg: CompressedImage) -> None:
        try:
            frame = self._bridge.compressed_imgmsg_to_cv2(msg, desired_encoding="bgr8")
            self._push(frame)
        except Exception as exc:
            print(f"[RosBridge] CompressedImage error: {exc}")

    # -- Frame push ----------------------------------------------------------

    def _push(self, frame: np.ndarray) -> None:
        import cv2

        h, w = frame.shape[:2]
        if w != self._width or h != self._height:
            frame = cv2.resize(frame, (self._width, self._height))

        data  = frame.tobytes()
        buf   = Gst.Buffer.new_allocate(None, len(data), None)
        buf.fill(0, data)
        buf.pts      = self._pts
        buf.duration = self._duration
        self._pts   += self._duration

        ret = self._appsrc.emit("push-buffer", buf)
        if ret != Gst.FlowReturn.OK:
            print(f"[RosBridge] push-buffer: {ret}")
