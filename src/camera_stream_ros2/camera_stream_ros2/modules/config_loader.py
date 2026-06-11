"""
config_loader.py
~~~~~~~~~~~~~~~~
Load and validate ``cameras.yaml`` into typed structures.

The YAML schema is documented in ``config/cameras.yaml``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import yaml

from .encoders import StreamProfile


# ---------------------------------------------------------------------------
# Top-level config structures
# ---------------------------------------------------------------------------

@dataclass
class DiscoveryConfig:
    mode:         str = "broadcast"   # broadcast | unicast
    port:         int = 5000
    listen_ip:    str = "0.0.0.0"     # receiver only
    receiver_ips: List[str] = field(default_factory=list)  # streamer only
    allowed_ips:  List[str] = field(default_factory=list)  # receiver only


@dataclass
class RtspServerConfig:
    port:      str = "8554"
    discovery: DiscoveryConfig = field(default_factory=DiscoveryConfig)


@dataclass
class CameraConfig:
    """One physical V4L2 camera entry."""
    name:     str
    device:   str
    encoder:  str
    profiles: List[StreamProfile]


@dataclass
class RosTopicConfig:
    """One ROS2 Image topic streamed over RTSP."""
    name:       str
    topic:      str
    encoder:    str
    compressed: bool
    profiles:   List[StreamProfile]


@dataclass
class AppConfig:
    rtsp_server: RtspServerConfig
    cameras:     List[CameraConfig]
    ros_topics:  List[RosTopicConfig]


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

_ENCODER_DEFAULTS: Dict[str, Dict] = {
    "mjpeg":         {"quality": 85},
    "h264_native":   {"bitrate": 4000, "key_int_max": 30, "speed": "ultrafast"},
    "h264_software": {"bitrate": 2000, "key_int_max": 30, "speed": "ultrafast"},
    "h264_v4l2m2m":  {"bitrate": 2000, "key_int_max": 30, "speed": "ultrafast"},
    "h264_nvv4l2":   {"bitrate": 4000, "key_int_max": 30, "speed": "ultrafast"},
}


def _parse_profile(
    cam_name: str,
    profile_name: str,
    raw: Dict,
    encoder: str,
) -> StreamProfile:
    defaults = _ENCODER_DEFAULTS.get(encoder.lower(), {})
    return StreamProfile(
        name=profile_name,
        width=int(raw.get("width",       640)),
        height=int(raw.get("height",      480)),
        fps=int(raw.get("fps",         30)),
        encoder=encoder,
        bitrate=int(raw.get("bitrate",     defaults.get("bitrate",     2000))),
        key_int_max=int(
            raw.get("key_int_max", defaults.get("key_int_max", 30))),
        speed=str(raw.get("speed",       defaults.get(
            "speed",       "ultrafast"))),
        quality=int(raw.get("quality",     defaults.get("quality",     85))),
    )


def load_config(path: str) -> AppConfig:
    """
    Parse *path* (absolute or relative) and return an :class:`AppConfig`.
    Raises ``FileNotFoundError`` or ``ValueError`` on bad input.
    """
    if not os.path.isabs(path):
        path = os.path.join(os.getcwd(), path)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Config not found: {path}")

    with open(path, "r") as fh:
        raw = yaml.safe_load(fh) or {}

    # -- rtsp_server ---------------------------------------------------------
    rs_raw = raw.get("rtsp_server", {})
    disc_raw = rs_raw.get("discovery", {})
    discovery = DiscoveryConfig(
        mode=disc_raw.get("mode",         "broadcast"),
        port=int(disc_raw.get("port",     5000)),
        listen_ip=disc_raw.get("listen_ip",    "0.0.0.0"),
        receiver_ips=disc_raw.get("receiver_ips", []),
        allowed_ips=disc_raw.get("allowed_ips",  []),
    )
    rtsp_cfg = RtspServerConfig(
        port=str(rs_raw.get("port", "8554")),
        discovery=discovery,
    )

    # -- cameras -------------------------------------------------------------
    cameras: List[CameraConfig] = []
    for cam in (raw.get("cameras") or []):
        name = cam["name"]
        device = cam["device"]
        encoder = cam.get("encoder", "h264_software").lower()
        profiles = [
            _parse_profile(name, pname, pdata, encoder)
            for pname, pdata in cam.get("profiles", {}).items()
        ]
        if not profiles:
            raise ValueError(f"Camera '{name}' has no profiles defined.")
        cameras.append(CameraConfig(name=name, device=device,
                                    encoder=encoder, profiles=profiles))

    # -- ros_topics ----------------------------------------------------------
    ros_topics: List[RosTopicConfig] = []
    for rt in (raw.get("ros_topics") or []):
        name = rt["name"]
        topic = rt["topic"]
        encoder = rt.get("encoder", "h264_software").lower()
        compressed = bool(rt.get("compressed", False))
        profiles = [
            _parse_profile(name, pname, pdata, encoder)
            for pname, pdata in rt.get("profiles", {}).items()
        ]
        if not profiles:
            raise ValueError(f"ROS topic '{name}' has no profiles defined.")
        ros_topics.append(RosTopicConfig(
            name=name, topic=topic, encoder=encoder,
            compressed=compressed, profiles=profiles,
        ))

    return AppConfig(
        rtsp_server=rtsp_cfg,
        cameras=cameras,
        ros_topics=ros_topics,
    )
