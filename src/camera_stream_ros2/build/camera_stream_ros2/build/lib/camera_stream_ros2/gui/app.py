"""
app.py
~~~~~~
Main PyQt6 application window for the RTSP stream receiver.

Layout
------
  ┌─────────────────────────────────────────────────────────────┐
  │  Toolbar: [+ Tile] [Cols: 1 2 3 4] [Config] [About]         │
  ├──────────────────────┬──────────────────────────────────────┤
  │  SIDEBAR             │  TILE GRID (scrollable)              │
  │  ─ Discovered cams ─ │  ┌──────┬──────┐                     │
  │  > front_cam high    │  │Tile 1│Tile 2│                     │
  │  > front_cam medium  │  ├──────┼──────┤                     │
  │  > side_cam high     │  │Tile 3│  +   │                     │
  │                      │  └──────┴──────┘                     │
  │  ─ Add streamer ──   │                                      │
  │  [IP:port ] [Add]    │                                      │
  ├──────────────────────┴──────────────────────────────────────┤
  │  Status bar                                                  │
  └─────────────────────────────────────────────────────────────┘
"""
from __future__ import annotations

import os
import sys
from typing import List, Optional

import yaml

from PyQt6.QtCore import Qt, QTimer, pyqtSlot
from PyQt6.QtGui import QAction, QIcon
from PyQt6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFrame,
    QGridLayout, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QPushButton, QScrollArea,
    QSplitter, QSpinBox, QStatusBar, QToolBar,
    QVBoxLayout, QWidget,
)

import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gst   # noqa: E402

from ..modules.discovery import CameraEntry, DiscoveryListener
from .video_tile import VideoTile, get_preferred_sink
from .styles import DARK_QSS


# ---------------------------------------------------------------------------
# ReceiverApp
# ---------------------------------------------------------------------------

class ReceiverApp(QMainWindow):
    """Main receiver window."""

    def __init__(self, config_path: Optional[str] = None) -> None:
        super().__init__()
        Gst.init(None)

        self._config_path = config_path
        self._cfg = self._load_config(config_path)

        self._cameras: List[CameraEntry] = []
        self._tiles:   List[VideoTile]   = []
        self._cols:    int               = self._cfg.get("ui", {}).get("initial_columns", 2)
        self._fullscreen_tile: Optional[VideoTile] = None

        self._listener: Optional[DiscoveryListener] = None

        self.setWindowTitle("Camera Stream Receiver")
        self.setMinimumSize(900, 600)
        self.resize(1400, 900)

        self._build_ui()
        self._start_discovery()

        # Status bar heartbeat timer
        self._hb_timer = QTimer(self)
        self._hb_timer.timeout.connect(self._update_statusbar)
        self._hb_timer.start(2000)

        # Probe best sink at startup  
        sink = get_preferred_sink()
        self.statusBar().showMessage(f"GStreamer sink: {sink}", 4000)

    # ───────────────────────────── Config ──────────────────────────────────

    @staticmethod
    def _load_config(path: Optional[str]) -> dict:
        if path and os.path.exists(path):
            with open(path) as fh:
                return yaml.safe_load(fh) or {}
        return {}

    # ───────────────────────────── UI Build ────────────────────────────────

    def _build_ui(self) -> None:
        self.setStyleSheet(DARK_QSS)

        # Toolbar
        self._build_toolbar()

        # Central splitter: sidebar | tile grid
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(2)

        splitter.addWidget(self._build_sidebar())
        splitter.addWidget(self._build_tile_area())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 1000])

        self.setCentralWidget(splitter)

        # Status bar
        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Ready")

    def _build_toolbar(self) -> QToolBar:
        tb = QToolBar("Main Toolbar", self)
        tb.setMovable(False)
        self.addToolBar(tb)

        # Add tile button
        add_btn = QPushButton("＋ Tile")
        add_btn.setObjectName("add_tile_btn")
        add_btn.setToolTip("Add a new video tile")
        add_btn.clicked.connect(self._add_tile)
        tb.addWidget(add_btn)

        tb.addSeparator()

        # Column count
        tb.addWidget(QLabel("  Grid cols: "))
        self._cols_spin = QSpinBox()
        self._cols_spin.setRange(1, 6)
        self._cols_spin.setValue(self._cols)
        self._cols_spin.setFixedWidth(50)
        self._cols_spin.setToolTip("Number of grid columns")
        self._cols_spin.valueChanged.connect(self._on_cols_changed)
        tb.addWidget(self._cols_spin)

        tb.addSeparator()

        # Reload config
        rel_act = QAction("⟳ Reload Config", self)
        rel_act.setToolTip("Reload receiver.yaml")
        rel_act.triggered.connect(self._reload_config)
        tb.addAction(rel_act)

        return tb

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(230)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(6)

        # Section: discovered streams
        lbl = QLabel("DISCOVERED STREAMS")
        lbl.setObjectName("section_title")
        layout.addWidget(lbl)

        self._cam_list = QListWidget()
        self._cam_list.setToolTip("Double-click to send stream to a tile")
        self._cam_list.itemDoubleClicked.connect(self._on_cam_double_click)
        layout.addWidget(self._cam_list, stretch=1)

        # Section: add manual streamer IP
        lbl2 = QLabel("MANUAL STREAMER IP")
        lbl2.setObjectName("section_title")
        layout.addWidget(lbl2)

        ip_row = QHBoxLayout()
        self._ip_edit = QLineEdit()
        self._ip_edit.setPlaceholderText("192.168.x.x:8554")
        self._ip_edit.returnPressed.connect(self._add_manual_ip)
        ip_row.addWidget(self._ip_edit, stretch=1)

        add_ip_btn = QPushButton("Add")
        add_ip_btn.setFixedWidth(40)
        add_ip_btn.clicked.connect(self._add_manual_ip)
        ip_row.addWidget(add_ip_btn)
        layout.addLayout(ip_row)

        # Discovery status chip
        self._disc_status = QLabel("Discovery: starting…")
        self._disc_status.setObjectName("status_label")
        self._disc_status.setWordWrap(True)
        layout.addWidget(self._disc_status)

        return sidebar

    def _build_tile_area(self) -> QScrollArea:
        """Scrollable area containing the tile grid."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        self._grid_container = QWidget()
        self._grid_container.setObjectName("tile_container")
        self._grid = QGridLayout(self._grid_container)
        self._grid.setSpacing(6)
        self._grid.setContentsMargins(8, 8, 8, 8)

        scroll.setWidget(self._grid_container)
        self._scroll_area = scroll

        # Add two default tiles
        self._add_tile()
        self._add_tile()

        return scroll

    # ───────────────────────────── Grid management ─────────────────────────

    def _add_tile(self) -> VideoTile:
        tile_id = len(self._tiles) + 1
        tile = VideoTile(tile_id, self._grid_container)
        tile.close_requested.connect(self._remove_tile)
        tile.update_camera_list(self._cameras)
        self._tiles.append(tile)
        self._relayout_grid()
        return tile

    @pyqtSlot(object)
    def _remove_tile(self, tile: VideoTile) -> None:
        tile.stop()
        self._grid.removeWidget(tile)
        tile.deleteLater()
        self._tiles.remove(tile)
        self._relayout_grid()

    def _relayout_grid(self) -> None:
        # Remove all from grid
        for t in self._tiles:
            self._grid.removeWidget(t)

        # Re-insert in column order
        for idx, tile in enumerate(self._tiles):
            row = idx // self._cols
            col = idx % self._cols
            self._grid.addWidget(tile, row, col)

        # Add-tile "+" button at the end
        next_idx = len(self._tiles)
        row = next_idx // self._cols
        col = next_idx % self._cols

        # Remove old placeholder if any
        if hasattr(self, "_add_placeholder"):
            self._grid.removeWidget(self._add_placeholder)
            self._add_placeholder.deleteLater()

        ph = QPushButton("+")
        ph.setObjectName("add_tile_btn")
        ph.setToolTip("Add tile")
        ph.setSizePolicy(
            ph.sizePolicy().horizontalPolicy(),
            ph.sizePolicy().verticalPolicy()
        )
        ph.setMinimumSize(80, 80)
        ph.clicked.connect(self._add_tile)
        self._add_placeholder = ph
        self._grid.addWidget(ph, row, col)

    def _on_cols_changed(self, value: int) -> None:
        self._cols = value
        self._relayout_grid()

    # ───────────────────────────── Discovery ───────────────────────────────

    def _start_discovery(self) -> None:
        disc_cfg = self._cfg.get("discovery", {})
        listen_ip   = disc_cfg.get("listen_ip", "0.0.0.0")
        port        = int(disc_cfg.get("port", 5000))
        allowed_ips = disc_cfg.get("allowed_ips", []) or []

        self._listener = DiscoveryListener(
            listen_ip   = listen_ip,
            port        = port,
            allowed_ips = allowed_ips if allowed_ips else None,
            on_update   = self._on_discovery_update,
        )
        try:
            self._listener.start()
            self._disc_status.setText(
                f"Discovery: listening\n{listen_ip}:{port}"
            )
            self._disc_status.setProperty("status", "")
        except RuntimeError as exc:
            self._disc_status.setText(f"Discovery error:\n{exc}")
            self._disc_status.setProperty("status", "error")

    def _on_discovery_update(self, cameras: List[CameraEntry]) -> None:
        """Called on main thread (via GLib timeout) when camera list changes."""
        self._cameras = cameras
        self._refresh_cam_list()
        for tile in self._tiles:
            tile.update_camera_list(cameras)
        count = len(cameras)
        self._disc_status.setText(
            f"Discovery: {count} stream{'s' if count != 1 else ''} found"
        )

    def _refresh_cam_list(self) -> None:
        self._cam_list.clear()
        for cam in self._cameras:
            item = QListWidgetItem(f"{cam.label}")
            item.setToolTip(cam.rtsp_url)
            item.setData(Qt.ItemDataRole.UserRole, cam)
            self._cam_list.addItem(item)

    @pyqtSlot(QListWidgetItem)
    def _on_cam_double_click(self, item: QListWidgetItem) -> None:
        """Double-click a camera in the list → send to first free tile."""
        cam: CameraEntry = item.data(Qt.ItemDataRole.UserRole)
        if not cam:
            return
        # Find first idle tile
        for tile in self._tiles:
            if tile._pipeline is None:
                tile.play_url(cam.rtsp_url, cam.codec)
                return
        # All tiles busy – add a new one
        new_tile = self._add_tile()
        new_tile.play_url(cam.rtsp_url, cam.codec)

    # ───────────────────────────── Manual IP ───────────────────────────────

    def _add_manual_ip(self) -> None:
        text = self._ip_edit.text().strip()
        if not text:
            return
        # Parse "host:port/path"  or  "host:port"
        if "://" not in text:
            url = f"rtsp://{text}"
        else:
            url = text
        label = text.split("/")[-1] or text
        cam = CameraEntry(rtsp_url=url, label=label, codec="H264")
        if cam not in self._cameras:
            self._cameras.append(cam)
            self._refresh_cam_list()
            for tile in self._tiles:
                tile.update_camera_list(self._cameras)
        self._ip_edit.clear()

    # ───────────────────────────── Fullscreen ──────────────────────────────

    def toggle_fullscreen_tile(self, tile: VideoTile) -> None:
        if self._fullscreen_tile is tile:
            # Restore
            tile.setWindowFlags(Qt.WindowType.Widget)
            tile.showNormal()
            self._relayout_grid()
            self._fullscreen_tile = None
        else:
            self._fullscreen_tile = tile
            tile.setWindowFlags(Qt.WindowType.Window)
            tile.showFullScreen()

    # ───────────────────────────── Reload / Status ─────────────────────────

    def _reload_config(self) -> None:
        if self._config_path:
            self._cfg = self._load_config(self._config_path)
            if self._listener:
                self._listener.stop()
            self._start_discovery()
            self.statusBar().showMessage("Config reloaded", 3000)

    def _update_statusbar(self) -> None:
        n_tiles    = len(self._tiles)
        n_playing  = sum(1 for t in self._tiles if t._pipeline is not None)
        n_cams     = len(self._cameras)
        self.statusBar().showMessage(
            f"Tiles: {n_tiles}  |  Playing: {n_playing}  |  "
            f"Discovered: {n_cams} streams"
        )

    # ───────────────────────────── Lifecycle ───────────────────────────────

    def closeEvent(self, event) -> None:  # type: ignore[override]
        for tile in self._tiles:
            tile.stop()
        if self._listener:
            self._listener.stop()
        super().closeEvent(event)
