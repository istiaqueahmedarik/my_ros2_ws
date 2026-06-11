"""
v4l2_scanner.py
~~~~~~~~~~~~~~~
Enumerate V4L2 capture devices and query their format/resolution/fps
capabilities using ``v4l2-ctl``.  No GStreamer or ROS2 dependency.
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pyudev


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

FormatKey = str                      # e.g. 'MJPG', 'H264', 'RAW'
Resolution = Tuple[int, int]         # (width, height)
Fps = float


@dataclass
class FormatCap:
    """All resolutions + max FPS for a single V4L2 pixel format group."""
    fmt: FormatKey
    resolutions: Dict[Resolution, Fps] = field(default_factory=dict)

    def supports(self, width: int, height: int, fps: float, tolerance: float = 0.5) -> bool:
        """Return True if this format can deliver the requested resolution at
        at least ``tolerance`` fraction of the requested fps."""
        max_fps = self.resolutions.get((width, height))
        if max_fps is None:
            return False
        return max_fps >= fps * tolerance

    def best_fps(self, width: int, height: int) -> Optional[Fps]:
        return self.resolutions.get((width, height))


@dataclass
class DeviceCaps:
    """Complete capability snapshot for one V4L2 device."""
    device_node: str                         # e.g. /dev/video0
    by_id_path:  Optional[str] = None        # stable symlink if available
    formats:     Dict[FormatKey, FormatCap] = field(default_factory=dict)

    @property
    def stable_path(self) -> str:
        return self.by_id_path or self.device_node

    def has_format(self, fmt: FormatKey) -> bool:
        return fmt in self.formats

    def get_fmt(self, fmt: FormatKey) -> Optional[FormatCap]:
        return self.formats.get(fmt)


# ---------------------------------------------------------------------------
# V4L2 pixel-format → internal constant mapping
# ---------------------------------------------------------------------------

_FMT_MAP: List[Tuple[List[str], FormatKey]] = [
    (["MJPG", "MJPEG"],              "MJPG"),
    (["H264", "AVC1", "AVC"],        "H264"),
    (["HEVC", "H265"],               "H265"),
    (["YUYV", "YUY2", "NV12",
      "I420", "YV12", "BGR3",
      "BA81", "GREY"],               "RAW"),
]


def _classify_fmt(token: str) -> Optional[FormatKey]:
    token = token.upper()
    for keywords, key in _FMT_MAP:
        if any(kw in token for kw in keywords):
            return key
    return None


# ---------------------------------------------------------------------------
# Core scanner
# ---------------------------------------------------------------------------

def scan_device(device_path: str) -> DeviceCaps:
    """
    Run ``v4l2-ctl --list-formats-ext`` on *device_path* and parse the output
    into a :class:`DeviceCaps` object.
    """
    real_node = os.path.realpath(device_path)
    caps = DeviceCaps(device_node=real_node)

    try:
        result = subprocess.run(
            ["v4l2-ctl", f"--device={real_node}", "--list-formats-ext"],
            capture_output=True, text=True, timeout=6,
        )
        if result.returncode != 0:
            return caps  # device exists but v4l2-ctl failed (e.g. metadata node)
    except FileNotFoundError:
        raise RuntimeError("v4l2-ctl not found – install v4l-utils")
    except subprocess.TimeoutExpired:
        return caps

    current_fmt: Optional[FormatKey] = None
    current_res: Optional[Resolution] = None

    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()

        # -- new pixel format block: "[0]: 'MJPG' (Motion-JPEG)"
        if line.startswith("[") and "'" in line:
            token = line.split("'")[1] if "'" in line else ""
            current_fmt = _classify_fmt(token)
            current_res = None
            if current_fmt and current_fmt not in caps.formats:
                caps.formats[current_fmt] = FormatCap(fmt=current_fmt)
            continue

        # -- resolution: "Size: Discrete 1280x720"
        m = re.search(r"Size:\s+Discrete\s+(\d+)x(\d+)", line)
        if m and current_fmt:
            current_res = (int(m.group(1)), int(m.group(2)))
            if current_res not in caps.formats[current_fmt].resolutions:
                caps.formats[current_fmt].resolutions[current_res] = 0.0
            continue

        # -- fps: "Interval: Discrete 0.033s (30.000 fps)"
        m = re.search(r"\((\d+\.\d+)\s*fps\)", line)
        if m and current_fmt and current_res:
            fps = float(m.group(1))
            existing = caps.formats[current_fmt].resolutions.get(current_res, 0.0)
            if fps > existing:
                caps.formats[current_fmt].resolutions[current_res] = fps

    return caps


# ---------------------------------------------------------------------------
# System-level enumeration
# ---------------------------------------------------------------------------

def enumerate_capture_devices() -> List[DeviceCaps]:
    """
    Use *pyudev* to list all V4L2 **capture** nodes on the system.
    Returns a list of :class:`DeviceCaps`, one per physical device
    (deduplication by by-id symlink).
    """
    ctx = pyudev.Context()
    seen_nodes: set[str] = set()
    results: List[DeviceCaps] = []

    for dev in ctx.list_devices(subsystem="video4linux"):
        caps_str = dev.properties.get("ID_V4L_CAPABILITIES", "")
        if ":capture:" not in caps_str:
            continue

        node = dev.device_node
        if not node:
            continue

        real = os.path.realpath(node)
        if real in seen_nodes:
            continue
        seen_nodes.add(real)

        # Prefer a stable by-id symlink (index0 avoids metadata nodes)
        by_id: Optional[str] = None
        for link in dev.device_links:
            if "by-id" in link and "index0" in link:
                by_id = link
                break

        dcaps = scan_device(node)
        dcaps.by_id_path = by_id
        results.append(dcaps)

    return results


# ---------------------------------------------------------------------------
# Capability filter helpers (used by rtsp_server)
# ---------------------------------------------------------------------------

def check_profile_compatibility(
    dcaps: DeviceCaps,
    codec: str,
    width: int,
    height: int,
    fps: float,
) -> bool:
    """
    Return True if *dcaps* can physically deliver this codec/res/fps combO.
    ``codec`` should be one of: ``mjpeg``, ``h264_native``, ``h264_software``,
    ``h264_v4l2m2m``, ``h264_nvv4l2``.
    """
    codec = codec.lower()

    # Map requested codec  → required V4L2 hardware format
    if codec == "mjpeg":
        req_fmt = "MJPG"
    elif codec == "h264_native":
        req_fmt = "H264"
    elif codec in ("h264_software", "h264_v4l2m2m", "h264_nvv4l2"):
        req_fmt = "RAW"   # software/HW encoders need raw YUV from camera
    else:
        return True   # unknown – don't block

    fmt_cap = dcaps.get_fmt(req_fmt)
    if fmt_cap is None:
        # RAW fallback: also accept YUYV cameras (same bucket)
        return False

    return fmt_cap.supports(width, height, fps)


# ---------------------------------------------------------------------------
# Pretty-print helper (used by the setup script)
# ---------------------------------------------------------------------------

def describe_device(dcaps: DeviceCaps) -> str:
    lines = [f"  Device : {dcaps.device_node}"]
    if dcaps.by_id_path:
        lines.append(f"  By-ID  : {dcaps.by_id_path}")
    for fmt_key, fmt_cap in dcaps.formats.items():
        lines.append(f"  [{fmt_key}]")
        for (w, h), fps in sorted(fmt_cap.resolutions.items()):
            lines.append(f"    {w:4d}x{h:<4d}  {fps:.1f} fps")
    return "\n".join(lines)
