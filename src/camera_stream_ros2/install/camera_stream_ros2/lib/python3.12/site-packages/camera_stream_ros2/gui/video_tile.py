"""
video_tile.py
~~~~~~~~~~~~~
VideoTile – a self-contained PyQt6 widget that plays one RTSP stream using
GStreamer.  Video is rendered into a QWidget via the GStreamer VideoOverlay
interface (XOverlay on X11 / WaylandSurface on Wayland).

Each tile is independent: it manages its own pipeline lifecycle, bus polling,
and settings controls.
"""
from __future__ import annotations

import sys
from typing import List, Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QSize
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

import gi
gi.require_version("Gst", "1.0")
gi.require_version("GstVideo", "1.0")
from gi.repository import Gst, GstVideo  # noqa: E402

from ..modules.discovery import CameraEntry

# Detect X11 / Wayland overlay support
_HAS_X11_OVERLAY = False
try:
    gi.require_version("GdkX11", "3.0")
    from gi.repository import GdkX11  # noqa: F401
    _HAS_X11_OVERLAY = True
except Exception:
    pass


# ---------------------------------------------------------------------------
# Probe: which video sink works on this display?
# ---------------------------------------------------------------------------

def _probe_video_sink() -> str:
    """Return the best available GStreamer video sink name."""
    for name in ("xvimagesink", "ximagesink", "glimagesink", "autovideosink"):
        factory = Gst.ElementFactory.find(name)
        if not factory:
            continue
        el = Gst.ElementFactory.make(name, "probe")
        if el is None:
            continue
        ret = el.set_state(Gst.State.READY)
        el.set_state(Gst.State.NULL)
        if ret != Gst.StateChangeReturn.FAILURE:
            return name
    return "fakesink"   # last resort – no display


_PREFERRED_SINK: Optional[str] = None


def get_preferred_sink() -> str:
    global _PREFERRED_SINK
    if _PREFERRED_SINK is None:
        _PREFERRED_SINK = _probe_video_sink()
    return _PREFERRED_SINK


# ---------------------------------------------------------------------------
# VideoDisplay – inner widget that receives GStreamer frames
# ---------------------------------------------------------------------------

class VideoDisplay(QWidget):
    """Black canvas that the GStreamer sink renders into."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("video_display")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_PaintOnScreen)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet("background-color: #000000;")

    def paintEngine(self):  # type: ignore[override]
        # Suppress Qt painting on X11 – GStreamer draws directly
        return None


# ---------------------------------------------------------------------------
# VideoTile
# ---------------------------------------------------------------------------

class VideoTile(QFrame):
    """
    One camera tile: video area + control bar.

    Signals
    -------
    close_requested: emitted when the user clicks ✕
    """

    close_requested = pyqtSignal(object)  # passes self

    # Settings options
    _PROTOCOLS  = ["UDP", "TCP", "UDP+TCP"]
    _LATENCIES  = ["0 ms (min)", "50 ms", "100 ms", "200 ms", "500 ms"]
    _LAT_VALUES = [0, 50, 100, 200, 500]

    def __init__(
        self,
        tile_id: int,
        parent:  Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.tile_id    = tile_id
        self.setObjectName("video_tile")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(200, 160)

        self._pipeline: Optional[Gst.Element]  = None
        self._sink:     Optional[Gst.Element]  = None
        self._current_url: Optional[str]       = None
        self._cameras: List[CameraEntry]        = []
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._retry)

        self._build_ui()

    # ────────────────────────── UI construction ────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(3)

        # Video canvas
        self._display = VideoDisplay(self)
        self._no_signal = QLabel("NO SIGNAL", self._display)
        self._no_signal.setObjectName("no_signal")
        self._no_signal.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._no_signal.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        root.addWidget(self._display, stretch=1)

        # Overlay label (camera name)
        self._overlay = QLabel(f"CAM {self.tile_id}", self._display)
        self._overlay.setObjectName("cam_overlay")
        self._overlay.move(4, 4)
        self._overlay.adjustSize()

        # ── Control bar ────────────────────────────────────────────────────
        ctrl = QVBoxLayout()
        ctrl.setSpacing(2)

        # Row 0: header
        hdr = QHBoxLayout()
        self._title = QLabel(f"Camera {self.tile_id}")
        self._title.setStyleSheet("font-weight: bold; font-size: 12px;")
        hdr.addWidget(self._title, stretch=1)

        self._fs_btn = QPushButton("⛶")
        self._fs_btn.setObjectName("fs_btn")
        self._fs_btn.setFixedSize(24, 24)
        self._fs_btn.setToolTip("Toggle fullscreen")
        self._fs_btn.clicked.connect(self._toggle_fullscreen)
        hdr.addWidget(self._fs_btn)

        close_btn = QPushButton("✕")
        close_btn.setObjectName("close_btn")
        close_btn.setFixedSize(24, 24)
        close_btn.setToolTip("Remove tile")
        close_btn.clicked.connect(lambda: self.close_requested.emit(self))
        hdr.addWidget(close_btn)
        ctrl.addLayout(hdr)

        # Row 1: stream selector + play/stop
        sel = QHBoxLayout()
        self._combo = QComboBox()
        self._combo.addItem("── Select stream ──")
        self._combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        sel.addWidget(self._combo, stretch=1)

        self._play_btn = QPushButton("▶")
        self._play_btn.setObjectName("play_btn")
        self._play_btn.setFixedSize(28, 28)
        self._play_btn.setToolTip("Play")
        self._play_btn.clicked.connect(self._on_play)
        sel.addWidget(self._play_btn)

        self._stop_btn = QPushButton("⏹")
        self._stop_btn.setObjectName("stop_btn")
        self._stop_btn.setFixedSize(28, 28)
        self._stop_btn.setToolTip("Stop")
        self._stop_btn.setEnabled(False)
        self._stop_btn.clicked.connect(self._on_stop)
        sel.addWidget(self._stop_btn)
        ctrl.addLayout(sel)

        # Row 2: quick options
        opts = QHBoxLayout()
        self._low_lat_cb = QCheckBox("Low latency")
        self._low_lat_cb.setChecked(True)
        opts.addWidget(self._low_lat_cb)

        self._proto_combo = QComboBox()
        for p in self._PROTOCOLS:
            self._proto_combo.addItem(p)
        self._proto_combo.setFixedWidth(90)
        opts.addWidget(self._proto_combo)

        self._lat_combo = QComboBox()
        for l in self._LATENCIES:
            self._lat_combo.addItem(l)
        self._lat_combo.setFixedWidth(110)
        opts.addWidget(self._lat_combo)
        ctrl.addLayout(opts)

        # Row 3: status
        self._status = QLabel("Ready")
        self._status.setObjectName("status_label")
        ctrl.addWidget(self._status)

        root.addLayout(ctrl)

    # ────────────────────────── Public API ─────────────────────────────────

    def update_camera_list(self, cameras: List[CameraEntry]) -> None:
        """Called by the main window when the discovery list changes."""
        self._cameras = cameras
        current_url = self._current_url
        self._combo.blockSignals(True)
        self._combo.clear()
        self._combo.addItem("── Select stream ──")
        restore_idx = 0
        for i, cam in enumerate(cameras):
            self._combo.addItem(f"{cam.label}  [{cam.source_ip}]", userData=cam)
            if cam.rtsp_url == current_url:
                restore_idx = i + 1
        self._combo.setCurrentIndex(restore_idx)
        self._combo.blockSignals(False)

    # ────────────────────────── Play / Stop ────────────────────────────────

    def _on_play(self) -> None:
        idx = self._combo.currentIndex()
        if idx <= 0:
            self._set_status("Select a stream first", "error")
            return
        cam: CameraEntry = self._combo.itemData(idx)
        self.play_url(cam.rtsp_url, cam.codec)

    def play_url(self, url: str, codec: str = "H264") -> None:
        self.stop()
        self._current_url = url
        try:
            disp_host = url.split("://")[1].split(":")[0]
        except Exception:
            disp_host = url
        self._overlay.setText(disp_host)
        self._overlay.adjustSize()
        self._set_status("Connecting…", "connecting")

        pipeline_str = self._build_pipeline(url, codec)
        try:
            self._pipeline = Gst.parse_launch(pipeline_str)
        except Exception as exc:
            self._set_status(f"Pipeline error: {exc}", "error")
            return

        self._sink = self._pipeline.get_by_name("vsink")
        self._embed_sink()

        bus = self._pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self._on_bus_msg)
        bus.enable_sync_message_emission()
        bus.connect("sync-message::element", self._on_sync_msg)

        ret = self._pipeline.set_state(Gst.State.PLAYING)
        if ret == Gst.StateChangeReturn.FAILURE:
            self._set_status("Failed to start pipeline", "error")
            self._pipeline = None
        else:
            self._play_btn.setEnabled(False)
            self._stop_btn.setEnabled(True)
            self._no_signal.hide()
            self._set_status("Playing", "")

    def _on_stop(self) -> None:
        self.stop()

    def stop(self) -> None:
        self._retry_timer.stop()
        if self._pipeline:
            self._pipeline.set_state(Gst.State.NULL)
            self._pipeline = None
            self._sink = None
        self._play_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._no_signal.show()
        self._no_signal.raise_()
        self._no_signal.resize(self._display.size())
        self._set_status("Stopped", "stopped")

    # ────────────────────────── Pipeline ───────────────────────────────────

    def _build_pipeline(self, url: str, codec: str) -> str:
        lat   = self._LAT_VALUES[self._lat_combo.currentIndex()]
        proto = self._PROTOCOLS[self._proto_combo.currentIndex()].lower().replace("+", "+")

        src = (
            f'rtspsrc location="{url}" latency={lat} '
            f'protocols={proto} buffer-mode=0'
        )

        codec_up = codec.upper()
        if codec_up in ("H264", "AVC"):
            decode = "rtph264depay ! h264parse ! avdec_h264"
        elif codec_up in ("H265", "HEVC"):
            decode = "rtph265depay ! h265parse ! avdec_h265"
        elif codec_up in ("MJPEG", "JPEG"):
            decode = "rtpjpegdepay ! jpegdec"
        elif codec_up == "VP8":
            decode = "rtpvp8depay ! vp8dec"
        elif codec_up == "VP9":
            decode = "rtpvp9depay ! vp9dec"
        else:
            decode = "decodebin"

        sync  = "false" if self._low_lat_cb.isChecked() else "true"
        sink  = get_preferred_sink()
        vsink = f"{sink} name=vsink sync={sync} force-aspect-ratio=true"

        return (
            f"{src} ! {decode} "
            f"! queue max-size-buffers=2 leaky=downstream "
            f"! videoconvert ! videoscale ! {vsink}"
        )

    def _embed_sink(self) -> None:
        if self._sink is None:
            return
        # Ask the display widget for its native window ID and hand it to GStreamer
        win_id = self._display.winId()
        if win_id and _HAS_X11_OVERLAY:
            # Done via sync-message::element ("prepare-window-handle")
            pass
        # For gtksink / autovideosink that create their own window:
        factory_name = ""
        f = self._sink.get_factory()
        if f:
            factory_name = f.get_name()
        if "gtk" in factory_name:
            widget = self._sink.get_property("widget")
            if widget:
                # Embed GTK widget into the display area is non-trivial; skip
                pass

    # ────────────────────────── Bus messages ───────────────────────────────

    def _on_sync_msg(self, _bus, msg) -> None:
        """Sync message: prepare-window-handle – embed video into display QWidget."""
        if msg.get_structure() and \
                msg.get_structure().get_name() == "prepare-window-handle":
            sink = msg.src
            win_id = int(self._display.winId())
            sink.set_window_handle(win_id)

    def _on_bus_msg(self, _bus, msg) -> None:
        t = msg.type
        if t == Gst.MessageType.ERROR:
            err, dbg = msg.parse_error()
            self._set_status(f"Error: {err.message}", "error")
            self.stop()
            # Auto-retry after 3 s
            if self._current_url:
                self._retry_timer.start(3000)
        elif t == Gst.MessageType.EOS:
            self._set_status("Stream ended", "stopped")
            self.stop()
        elif t == Gst.MessageType.STATE_CHANGED:
            if msg.src == self._pipeline:
                _old, new, _pend = msg.parse_state_changed()
                if new == Gst.State.PLAYING:
                    self._set_status("Playing", "")
                    self._no_signal.hide()

    def _retry(self) -> None:
        if self._current_url:
            cam_idx = self._combo.currentIndex()
            codec = "H264"
            if cam_idx > 0:
                cam: CameraEntry = self._combo.itemData(cam_idx)
                codec = cam.codec
            self.play_url(self._current_url, codec)

    # ────────────────────────── Status helper ──────────────────────────────

    def _set_status(self, text: str, status: str) -> None:
        self._status.setText(text)
        self._status.setProperty("status", status)
        self._status.style().unpolish(self._status)
        self._status.style().polish(self._status)

    # ────────────────────────── Resize / Fullscreen ────────────────────────

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._no_signal.resize(self._display.size())

    def _toggle_fullscreen(self) -> None:
        # Delegate to parent app
        parent = self.parent()
        while parent:
            if hasattr(parent, "toggle_fullscreen_tile"):
                parent.toggle_fullscreen_tile(self)
                return
            parent = parent.parent()
