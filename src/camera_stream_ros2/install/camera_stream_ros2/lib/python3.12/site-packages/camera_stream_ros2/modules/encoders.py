"""
encoders.py
~~~~~~~~~~~
GStreamer pipeline fragment builders for every supported encoder backend.

Backends
--------
mjpeg          – Camera outputs MJPEG natively, re-pay with rtpjpegpay.
                 Fallback: transcode RAW → jpegenc → rtpjpegpay.
h264_native    – Camera outputs H.264 natively (some USB cams / CSI).
h264_software  – Software x264enc (universal, any Linux).
h264_v4l2m2m   – V4L2 Memory-to-Memory hardware encoder (RPi, AllWinner,
                 Rockchip, etc.) via v4l2h264enc.
h264_nvv4l2    – NVIDIA Jetson / Orin hardware encoder via nvv4l2h264enc.

Each builder function returns a complete ``( … )`` GStreamer launch string
that can be passed to RTSPMediaFactory.set_launch().
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


# ---------------------------------------------------------------------------
# Profile data-class (mirrors cameras.yaml structure)
# ---------------------------------------------------------------------------

@dataclass
class StreamProfile:
    name:        str
    width:       int
    height:      int
    fps:         int
    encoder:     str             # one of the backend names above
    # H264 options
    bitrate:     int   = 2000    # kbps
    key_int_max: int   = 30      # keyframe interval (frames)
    speed:       str   = "ultrafast"   # x264enc speed-preset
    # MJPEG options
    quality:     int   = 85      # 0-100


# ---------------------------------------------------------------------------
# Low-level pipeline fragment helpers
# ---------------------------------------------------------------------------

def _v4l2src(device: str, fmt_caps: str) -> str:
    return f"v4l2src device={device} ! {fmt_caps}"


def _appsrc_head() -> str:
    """Common appsrc fragment used for ROS Image topic sources."""
    return (
        "appsrc name=src is-live=true block=true format=time "
        "caps=video/x-raw,format=BGR"
    )


def _h264_pay() -> str:
    return "rtph264pay name=pay0 pt=96 config-interval=1"


def _jpeg_pay() -> str:
    return "rtpjpegpay name=pay0 pt=26"


# ---------------------------------------------------------------------------
# Per-backend pipeline builders
# ---------------------------------------------------------------------------

def build_mjpeg_v4l2(device: str, p: StreamProfile) -> str:
    """
    Camera delivers MJPEG natively.
    Pipeline: v4l2src → (image/jpeg caps) → rtpjpegpay
    """
    caps = f"image/jpeg,width={p.width},height={p.height},framerate={p.fps}/1"
    return f"( {_v4l2src(device, caps)} ! {_jpeg_pay()} )"


def build_mjpeg_transcode(device: str, p: StreamProfile) -> str:
    """
    Camera delivers RAW; transcode to JPEG in software.
    Pipeline: v4l2src → (raw caps) → videoconvert → jpegenc → rtpjpegpay
    """
    caps = f"video/x-raw,width={p.width},height={p.height},framerate={p.fps}/1"
    encoder = f"jpegenc quality={p.quality}"
    return f"( {_v4l2src(device, caps)} ! videoconvert ! {encoder} ! {_jpeg_pay()} )"


def build_h264_native(device: str, p: StreamProfile) -> str:
    """
    Camera delivers H.264 natively (e.g. Logitech C920 at high res).
    Pipeline: v4l2src → (video/x-h264 caps) → h264parse → rtph264pay
    """
    caps = f"video/x-h264,width={p.width},height={p.height},framerate={p.fps}/1"
    return f"( {_v4l2src(device, caps)} ! h264parse ! {_h264_pay()} )"


def build_h264_software(device: str, p: StreamProfile) -> str:
    """
    Software H.264 via x264enc.  Universal – works on any Linux machine.
    Pipeline: v4l2src → videoconvert → x264enc (zerolatency) → rtph264pay
    """
    caps = f"video/x-raw,width={p.width},height={p.height},framerate={p.fps}/1"
    enc = (
        f"x264enc tune=zerolatency speed-preset={p.speed} "
        f"bitrate={p.bitrate} key-int-max={p.key_int_max}"
    )
    return f"( {_v4l2src(device, caps)} ! videoconvert ! {enc} ! {_h264_pay()} )"


def build_h264_v4l2m2m(device: str, p: StreamProfile) -> str:
    """
    Hardware H.264 via V4L2 M2M encoder (v4l2h264enc).
    Found on Raspberry Pi 4/5, AllWinner, Rockchip, i.MX, etc.

    Pipeline:
      v4l2src → videoconvert → video/x-raw,format=I420
              → v4l2h264enc (extra-controls) → h264parse → rtph264pay

    The ``extra-controls`` string covers the standard V4L2 codec controls;
    not all SoCs honour every control but unknown ones are safely ignored.
    """
    caps_in  = f"video/x-raw,width={p.width},height={p.height},framerate={p.fps}/1"
    caps_yuv = "video/x-raw,format=I420"
    bitrate_bps = p.bitrate * 1000

    extra = (
        "extra-controls=\"controls,"
        f"h264_profile=4,"           # High profile
        f"video_bitrate={bitrate_bps},"
        f"video_gop_size={p.key_int_max}\""
    )
    enc = f"v4l2h264enc {extra}"
    return (
        f"( {_v4l2src(device, caps_in)} ! videoconvert ! {caps_yuv} ! "
        f"{enc} ! h264parse ! {_h264_pay()} )"
    )


def build_h264_nvv4l2(device: str, p: StreamProfile) -> str:
    """
    NVIDIA Jetson / Orin hardware H.264 via nvv4l2h264enc.

    Pipeline:
      v4l2src → videoconvert → video/x-raw,format=I420
              → nvv4l2h264enc → h264parse → rtph264pay

    Key nvv4l2h264enc properties used:
      - bitrate (bps)
      - iframeinterval (keyframe interval)
      - preset-level=1  → ultra-low latency preset on Orin
      - insert-sps-pps=1
    """
    caps_in  = f"video/x-raw,width={p.width},height={p.height},framerate={p.fps}/1"
    caps_yuv = "video/x-raw,format=I420"
    bitrate_bps = p.bitrate * 1000

    enc = (
        f"nvv4l2h264enc "
        f"bitrate={bitrate_bps} "
        f"iframeinterval={p.key_int_max} "
        f"preset-level=1 "
        f"insert-sps-pps=true"
    )
    return (
        f"( {_v4l2src(device, caps_in)} ! videoconvert ! {caps_yuv} ! "
        f"{enc} ! h264parse ! {_h264_pay()} )"
    )


# ---------------------------------------------------------------------------
# appsrc variants (for ROS 2 Image topic streaming)
# ---------------------------------------------------------------------------

def build_ros_topic_mjpeg(p: StreamProfile) -> str:
    """
    GStreamer pipeline for a ROS Image topic source encoded as MJPEG.
    The ros_bridge module feeds BGR frames into the appsrc element.
    """
    caps_in = (
        f"video/x-raw,format=BGR,"
        f"width={p.width},height={p.height},"
        f"framerate={p.fps}/1"
    )
    enc = f"jpegenc quality={p.quality}"
    return (
        f"( appsrc name=src is-live=true block=true format=time "
        f"caps={caps_in} ! videoconvert ! {enc} ! {_jpeg_pay()} )"
    )


def build_ros_topic_h264_software(p: StreamProfile) -> str:
    """Software H.264 from a ROS Image topic source."""
    caps_in = (
        f"video/x-raw,format=BGR,"
        f"width={p.width},height={p.height},"
        f"framerate={p.fps}/1"
    )
    enc = (
        f"x264enc tune=zerolatency speed-preset={p.speed} "
        f"bitrate={p.bitrate} key-int-max={p.key_int_max}"
    )
    return (
        f"( appsrc name=src is-live=true block=true format=time "
        f"caps={caps_in} ! videoconvert ! {enc} ! {_h264_pay()} )"
    )


def build_ros_topic_h264_nvv4l2(p: StreamProfile) -> str:
    """NVIDIA nvv4l2h264enc pipeline for a ROS Image topic source."""
    caps_in = (
        f"video/x-raw,format=BGR,"
        f"width={p.width},height={p.height},"
        f"framerate={p.fps}/1"
    )
    bitrate_bps = p.bitrate * 1000
    enc = (
        f"nvv4l2h264enc "
        f"bitrate={bitrate_bps} "
        f"iframeinterval={p.key_int_max} "
        f"preset-level=1 "
        f"insert-sps-pps=true"
    )
    return (
        f"( appsrc name=src is-live=true block=true format=time "
        f"caps={caps_in} ! videoconvert ! video/x-raw,format=I420 ! "
        f"{enc} ! h264parse ! {_h264_pay()} )"
    )


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

ENCODER_BACKENDS = (
    "mjpeg",
    "h264_native",
    "h264_software",
    "h264_v4l2m2m",
    "h264_nvv4l2",
)


def build_v4l2_pipeline(device: str, p: StreamProfile) -> Optional[str]:
    """
    Return the appropriate GStreamer pipeline string for a V4L2 device source,
    based on the encoder backend specified in *p*.

    Returns ``None`` if the backend name is unknown.
    """
    e = p.encoder.lower()
    if e == "mjpeg":
        return build_mjpeg_v4l2(device, p)
    if e == "mjpeg_transcode":
        return build_mjpeg_transcode(device, p)
    if e == "h264_native":
        return build_h264_native(device, p)
    if e == "h264_software":
        return build_h264_software(device, p)
    if e == "h264_v4l2m2m":
        return build_h264_v4l2m2m(device, p)
    if e == "h264_nvv4l2":
        return build_h264_nvv4l2(device, p)
    return None


def build_ros_pipeline(p: StreamProfile) -> Optional[str]:
    """
    Return the GStreamer pipeline string for a ROS 2 Image topic source.
    """
    e = p.encoder.lower()
    if e == "mjpeg":
        return build_ros_topic_mjpeg(p)
    if e in ("h264_software", "h264_v4l2m2m"):   # v4l2m2m not useful for appsrc
        return build_ros_topic_h264_software(p)
    if e == "h264_nvv4l2":
        return build_ros_topic_h264_nvv4l2(p)
    return None
