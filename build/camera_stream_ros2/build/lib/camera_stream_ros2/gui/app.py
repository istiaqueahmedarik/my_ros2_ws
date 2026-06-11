"""
app.py
~~~~~~
Tkinter-based receiver GUI for camera_stream_ros2.

Uses VLC (python-vlc) for RTSP playback embedded in tkinter frames.
Falls back to subprocess + ffplay when python-vlc is not available.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Dict, List, Optional

import yaml

from ..modules.discovery import CameraEntry, DiscoveryListener

# ---------------------------------------------------------------------------
# Try to import VLC bindings for embedded playback
# ---------------------------------------------------------------------------
_vlc = None
try:
    import vlc as _vlc_mod
    _vlc = _vlc_mod
except ImportError:
    pass


# ---------------------------------------------------------------------------
# Dark theme colours
# ---------------------------------------------------------------------------
BG = "#1a1a2e"
BG_DARK = "#0f0f1a"
BG_PANEL = "#16213e"
FG = "#e0e0e0"
FG_DIM = "#a0a0c0"
ACCENT = "#0f3460"
ACCENT_HI = "#1a4f8a"
PURPLE = "#533483"
GREEN = "#1b6b4a"
GREEN_HI = "#23885e"
RED = "#6b1b1b"
RED_HI = "#882323"
BORDER = "#0f3460"


# ---------------------------------------------------------------------------
# VideoTile – one stream playback widget
# ---------------------------------------------------------------------------

class VideoTile(tk.Frame):
    """A single tile that can play an RTSP stream."""

    def __init__(self, master: tk.Widget, tile_id: int, app: "ReceiverApp"):
        super().__init__(master, bg=BG_DARK, highlightbackground=BORDER,
                         highlightthickness=1, padx=4, pady=4)
        self.tile_id = tile_id
        self._app = app
        self._vlc_instance: Optional[object] = None
        self._vlc_player: Optional[object] = None
        self._process: Optional[subprocess.Popen] = None
        self._current_url: Optional[str] = None

        self._build_ui()

    def _build_ui(self) -> None:
        # Video area
        self._video_frame = tk.Frame(self, bg="black", width=320, height=240)
        self._video_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 4))
        self._video_frame.pack_propagate(False)

        self._no_signal = tk.Label(
            self._video_frame, text="NO SIGNAL", bg="black",
            fg="#2a2a4a", font=("sans-serif", 14, "bold"),
        )
        self._no_signal.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

        # Controls
        ctrl = tk.Frame(self, bg=BG_DARK)
        ctrl.pack(fill=tk.X)

        # Title row
        title_row = tk.Frame(ctrl, bg=BG_DARK)
        title_row.pack(fill=tk.X, pady=(0, 2))
        self._title = tk.Label(
            title_row, text=f"Camera {self.tile_id}",
            bg=BG_DARK, fg=FG, font=("sans-serif", 10, "bold"),
        )
        self._title.pack(side=tk.LEFT)

        close_btn = tk.Button(
            title_row, text="✕", bg=BG_DARK, fg="#888",
            font=("sans-serif", 10), bd=0, activebackground=RED,
            activeforeground=FG, cursor="hand2",
            command=lambda: self._app.remove_tile(self),
        )
        close_btn.pack(side=tk.RIGHT)

        # Stream selector row
        sel_row = tk.Frame(ctrl, bg=BG_DARK)
        sel_row.pack(fill=tk.X, pady=(0, 2))

        self._combo_var = tk.StringVar(value="── Select stream ──")
        self._combo = ttk.Combobox(
            sel_row, textvariable=self._combo_var, state="readonly",
        )
        self._combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        self._play_btn = tk.Button(
            sel_row, text="▶", bg=GREEN, fg=FG, width=3,
            activebackground=GREEN_HI, activeforeground=FG,
            bd=0, cursor="hand2", command=self._on_play,
        )
        self._play_btn.pack(side=tk.LEFT, padx=(0, 2))

        self._stop_btn = tk.Button(
            sel_row, text="⏹", bg=RED, fg=FG, width=3,
            activebackground=RED_HI, activeforeground=FG,
            bd=0, cursor="hand2", state=tk.DISABLED, command=self._on_stop,
        )
        self._stop_btn.pack(side=tk.LEFT)

        # Status
        self._status = tk.Label(
            ctrl, text="Ready", bg=BG_DARK, fg="#6aaf6a",
            font=("sans-serif", 9), anchor=tk.W,
        )
        self._status.pack(fill=tk.X)

    # --- Camera list -------------------------------------------------------

    def update_camera_list(self, cameras: List[CameraEntry]) -> None:
        values = [f"{c.label}  [{c.source_ip}]" for c in cameras]
        self._combo["values"] = values
        # Try to keep current selection
        current = self._combo_var.get()
        if current not in values:
            self._combo_var.set("── Select stream ──")

    # --- Play / Stop -------------------------------------------------------

    def _on_play(self) -> None:
        idx = self._combo.current()
        if idx < 0:
            self._set_status("Select a stream first", "#c05050")
            return
        cameras = self._app.cameras
        if idx >= len(cameras):
            return
        cam = cameras[idx]
        self.play_url(cam.rtsp_url)

    def play_url(self, url: str) -> None:
        self.stop()
        self._current_url = url
        self._no_signal.place_forget()
        self._set_status("Connecting…", "#c0a000")

        if _vlc is not None:
            self._play_vlc(url)
        else:
            self._play_ffplay(url)

    def _play_vlc(self, url: str) -> None:
        self._vlc_instance = _vlc.Instance(
            "--no-xlib", "--quiet", "--no-video-title-show",
            "--network-caching=150",
        )
        self._vlc_player = self._vlc_instance.media_player_new()
        media = self._vlc_instance.media_new(url)
        media.add_option(":rtsp-tcp")
        self._vlc_player.set_media(media)

        # Embed into tkinter frame
        win_id = self._video_frame.winfo_id()
        if sys.platform.startswith("linux"):
            self._vlc_player.set_xwindow(win_id)
        elif sys.platform == "darwin":
            self._vlc_player.set_nsobject(win_id)
        else:
            self._vlc_player.set_hwnd(win_id)

        self._vlc_player.play()
        self._play_btn.config(state=tk.DISABLED)
        self._stop_btn.config(state=tk.NORMAL)
        self._set_status("Playing", "#6aaf6a")

    def _play_ffplay(self, url: str) -> None:
        """Fallback: spawn ffplay in the tkinter frame via SDL_WINDOWID."""
        win_id = self._video_frame.winfo_id()
        env = os.environ.copy()
        env["SDL_WINDOWID"] = str(win_id)
        try:
            self._process = subprocess.Popen(
                [
                    "ffplay", "-rtsp_transport", "tcp",
                    "-fflags", "nobuffer",
                    "-flags", "low_delay",
                    "-framedrop",
                    "-an", "-sn",
                    "-window_title", f"Tile {self.tile_id}",
                    url,
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._play_btn.config(state=tk.DISABLED)
            self._stop_btn.config(state=tk.NORMAL)
            self._set_status("Playing (ffplay)", "#6aaf6a")
        except FileNotFoundError:
            self._set_status("ffplay not found – install ffmpeg", "#c05050")

    def _on_stop(self) -> None:
        self.stop()

    def stop(self) -> None:
        if self._vlc_player is not None:
            try:
                self._vlc_player.stop()
            except Exception:
                pass
            self._vlc_player = None
            self._vlc_instance = None
        if self._process is not None:
            try:
                self._process.terminate()
                self._process.wait(timeout=2)
            except Exception:
                try:
                    self._process.kill()
                except Exception:
                    pass
            self._process = None
        self._current_url = None
        self._play_btn.config(state=tk.NORMAL)
        self._stop_btn.config(state=tk.DISABLED)
        self._no_signal.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        self._set_status("Stopped", "#808080")

    def _set_status(self, text: str, color: str = "#6aaf6a") -> None:
        self._status.config(text=text, fg=color)

    def destroy(self) -> None:
        self.stop()
        super().destroy()


# ---------------------------------------------------------------------------
# ReceiverApp – main window
# ---------------------------------------------------------------------------

class ReceiverApp:
    """Main receiver window using tkinter."""

    def __init__(self, config_path: Optional[str] = None) -> None:
        self._config_path = config_path
        self._cfg = self._load_config(config_path)

        self._cameras: List[CameraEntry] = []
        self._tiles: List[VideoTile] = []
        self._cols: int = self._cfg.get("ui", {}).get("initial_columns", 2)
        self._listener: Optional[DiscoveryListener] = None

        self._root = tk.Tk()
        self._root.title("Camera Stream Receiver")
        self._root.geometry("1200x800")
        self._root.minsize(800, 500)
        self._root.configure(bg=BG)
        self._root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._configure_styles()
        self._build_ui()
        self._start_discovery()

        # Periodic statusbar update
        self._update_statusbar()

    @property
    def cameras(self) -> List[CameraEntry]:
        return self._cameras

    # ── Config ─────────────────────────────────────────────────────────────

    @staticmethod
    def _load_config(path: Optional[str]) -> dict:
        if path and os.path.exists(path):
            with open(path) as fh:
                return yaml.safe_load(fh) or {}
        return {}

    # ── Styles ─────────────────────────────────────────────────────────────

    def _configure_styles(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox",
                        fieldbackground=ACCENT, background=ACCENT,
                        foreground=FG, borderwidth=0)
        style.map("TCombobox",
                  fieldbackground=[("readonly", ACCENT)],
                  foreground=[("readonly", FG)])

    # ── UI Build ───────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        # Toolbar
        toolbar = tk.Frame(self._root, bg=BG_PANEL, pady=6, padx=8)
        toolbar.pack(fill=tk.X)

        tk.Button(
            toolbar, text="＋ Tile", bg=ACCENT_HI, fg=FG,
            activebackground=PURPLE, activeforeground=FG,
            bd=0, padx=10, pady=4, cursor="hand2",
            command=self._add_tile,
        ).pack(side=tk.LEFT, padx=(0, 12))

        tk.Label(toolbar, text="Grid cols:", bg=BG_PANEL, fg=FG,
                 font=("sans-serif", 10)).pack(side=tk.LEFT)
        self._cols_var = tk.IntVar(value=self._cols)
        cols_spin = tk.Spinbox(
            toolbar, from_=1, to=6, textvariable=self._cols_var,
            width=3, bg=ACCENT, fg=FG, buttonbackground=ACCENT_HI,
            bd=0, command=self._relayout_grid,
        )
        cols_spin.pack(side=tk.LEFT, padx=(4, 12))

        tk.Button(
            toolbar, text="⟳ Reload", bg=ACCENT, fg=FG,
            activebackground=ACCENT_HI, activeforeground=FG,
            bd=0, padx=8, pady=4, cursor="hand2",
            command=self._reload_config,
        ).pack(side=tk.LEFT)

        # Main paned: sidebar | tile grid
        paned = tk.PanedWindow(
            self._root, orient=tk.HORIZONTAL, bg=BORDER,
            sashwidth=3, sashrelief=tk.FLAT,
        )
        paned.pack(fill=tk.BOTH, expand=True)

        # Sidebar
        sidebar = tk.Frame(paned, bg=BG_PANEL, width=220)
        sidebar.pack_propagate(False)
        paned.add(sidebar, minsize=180)

        tk.Label(sidebar, text="DISCOVERED STREAMS", bg=BG_PANEL,
                 fg=FG_DIM, font=("sans-serif", 9, "bold"),
                 anchor=tk.W).pack(fill=tk.X, padx=8, pady=(10, 4))

        self._cam_listbox = tk.Listbox(
            sidebar, bg=BG_DARK, fg=FG, selectbackground=PURPLE,
            selectforeground=FG, highlightthickness=0, bd=0,
            font=("sans-serif", 10),
        )
        self._cam_listbox.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))
        self._cam_listbox.bind("<Double-Button-1>", self._on_cam_double_click)

        tk.Label(sidebar, text="MANUAL STREAMER IP", bg=BG_PANEL,
                 fg=FG_DIM, font=("sans-serif", 9, "bold"),
                 anchor=tk.W).pack(fill=tk.X, padx=8, pady=(6, 2))

        ip_row = tk.Frame(sidebar, bg=BG_PANEL)
        ip_row.pack(fill=tk.X, padx=8, pady=(0, 6))
        self._ip_entry = tk.Entry(
            ip_row, bg=ACCENT, fg=FG, insertbackground=FG, bd=0)
        self._ip_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self._ip_entry.bind("<Return>", lambda _: self._add_manual_ip())
        tk.Button(
            ip_row, text="Add", bg=ACCENT, fg=FG, bd=0, padx=6,
            activebackground=ACCENT_HI, cursor="hand2",
            command=self._add_manual_ip,
        ).pack(side=tk.LEFT)

        self._disc_label = tk.Label(
            sidebar, text="Discovery: starting…", bg=BG_PANEL,
            fg="#6aaf6a", font=("sans-serif", 9), anchor=tk.W,
            wraplength=200, justify=tk.LEFT,
        )
        self._disc_label.pack(fill=tk.X, padx=8, pady=(0, 10))

        # Tile grid area
        grid_outer = tk.Frame(paned, bg=BG_DARK)
        paned.add(grid_outer, minsize=400)

        # Header
        hdr = tk.Frame(grid_outer, bg=BG_DARK)
        hdr.pack(fill=tk.X, padx=8, pady=(8, 2))
        tk.Label(hdr, text="LIVE VIEW", bg=BG_DARK, fg=FG,
                 font=("sans-serif", 12, "bold")).pack(side=tk.LEFT)
        self._status_chip = tk.Label(
            hdr, text="", bg=ACCENT, fg=FG,
            font=("sans-serif", 9), padx=6, pady=2,
        )
        self._status_chip.pack(side=tk.RIGHT)

        self._tile_frame = tk.Frame(grid_outer, bg=BG_DARK)
        self._tile_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # Default tiles
        self._add_tile()
        self._add_tile()

    # ── Grid management ────────────────────────────────────────────────────

    def _add_tile(self) -> VideoTile:
        tile_id = len(self._tiles) + 1
        tile = VideoTile(self._tile_frame, tile_id, self)
        tile.update_camera_list(self._cameras)
        self._tiles.append(tile)
        self._relayout_grid()
        return tile

    def remove_tile(self, tile: VideoTile) -> None:
        tile.destroy()
        self._tiles.remove(tile)
        self._relayout_grid()

    def _relayout_grid(self) -> None:
        cols = self._cols_var.get() if hasattr(self, "_cols_var") else self._cols
        self._cols = cols

        for t in self._tiles:
            t.grid_forget()

        for idx, tile in enumerate(self._tiles):
            r = idx // cols
            c = idx % cols
            tile.grid(row=r, column=c, sticky="nsew", padx=3, pady=3)

        # Configure uniform grid weights
        max_rows = (len(self._tiles) // cols) + 1
        for r in range(max_rows):
            self._tile_frame.rowconfigure(r, weight=1)
        for c in range(cols):
            self._tile_frame.columnconfigure(c, weight=1)

    # ── Discovery ──────────────────────────────────────────────────────────

    def _start_discovery(self) -> None:
        disc_cfg = self._cfg.get("discovery", {})
        listen_ip = disc_cfg.get("listen_ip", "0.0.0.0")
        port = int(disc_cfg.get("port", 5000))
        allowed_ips = disc_cfg.get("allowed_ips", []) or []

        self._listener = DiscoveryListener(
            listen_ip=listen_ip,
            port=port,
            allowed_ips=allowed_ips if allowed_ips else None,
            on_update=self._on_discovery_update,
        )
        try:
            self._listener.start()
            self._disc_label.config(
                text=f"Discovery: listening\n{listen_ip}:{port}",
                fg="#6aaf6a",
            )
        except RuntimeError as exc:
            self._disc_label.config(
                text=f"Discovery error:\n{exc}", fg="#c05050")

    def _on_discovery_update(self, cameras: List[CameraEntry]) -> None:
        """Called from the listener thread – schedule UI update on main thread."""
        self._root.after(0, self._apply_discovery, cameras)

    def _apply_discovery(self, cameras: List[CameraEntry]) -> None:
        self._cameras = sorted(cameras, key=lambda c: (c.label, c.rtsp_url))
        self._refresh_cam_list()
        for tile in self._tiles:
            tile.update_camera_list(self._cameras)
        n = len(self._cameras)
        self._disc_label.config(
            text=f"Discovery: {n} stream{'s' if n != 1 else ''} found"
        )

    def _refresh_cam_list(self) -> None:
        self._cam_listbox.delete(0, tk.END)
        for cam in self._cameras:
            self._cam_listbox.insert(tk.END, f"{cam.label}  [{cam.source_ip}]")

    def _on_cam_double_click(self, event) -> None:
        sel = self._cam_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx >= len(self._cameras):
            return
        cam = self._cameras[idx]
        # Find first idle tile
        for tile in self._tiles:
            if tile._current_url is None:
                tile.play_url(cam.rtsp_url)
                return
        # All busy – add a new one
        new_tile = self._add_tile()
        new_tile.play_url(cam.rtsp_url)

    # ── Manual IP ──────────────────────────────────────────────────────────

    def _add_manual_ip(self) -> None:
        text = self._ip_entry.get().strip()
        if not text:
            return
        url = text if "://" in text else f"rtsp://{text}"
        label = text.split("/")[-1] or text
        cam = CameraEntry(rtsp_url=url, label=label, codec="H264")
        if not any(c.rtsp_url == cam.rtsp_url for c in self._cameras):
            self._cameras.append(cam)
            self._refresh_cam_list()
            for tile in self._tiles:
                tile.update_camera_list(self._cameras)
        self._ip_entry.delete(0, tk.END)

    # ── Config reload ──────────────────────────────────────────────────────

    def _reload_config(self) -> None:
        if self._config_path:
            self._cfg = self._load_config(self._config_path)
            if self._listener:
                self._listener.stop()
            self._start_discovery()

    # ── Statusbar ──────────────────────────────────────────────────────────

    def _update_statusbar(self) -> None:
        n_tiles = len(self._tiles)
        n_playing = sum(1 for t in self._tiles if t._current_url is not None)
        n_cams = len(self._cameras)
        self._status_chip.config(
            text=f"{n_cams} streams · {n_playing}/{n_tiles} live · {self._cols} cols"
        )
        self._root.after(2000, self._update_statusbar)

    # ── Lifecycle ──────────────────────────────────────────────────────────

    def _on_close(self) -> None:
        for tile in self._tiles:
            tile.stop()
        if self._listener:
            self._listener.stop()
        self._root.destroy()

    def run(self) -> None:
        self._root.mainloop()
