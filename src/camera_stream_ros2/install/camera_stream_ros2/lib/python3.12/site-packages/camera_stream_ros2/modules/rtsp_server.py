"""
rtsp_server.py
~~~~~~~~~~~~~~
Thin wrapper around GstRtspServer that:
  - Creates and manages one ``GstRtspServer.RTSPServer`` instance.
  - Provides ``register_v4l2_stream()`` and ``register_ros_stream()``
    to mount pipeline factories.
  - Notifies a :class:`DiscoveryBroadcaster` automatically.
  - Supports hot-plug: a ``pyudev`` monitor calls ``register_v4l2_stream``
    when a new V4L2 capture device appears.

This module has no ROS2 dependency.
"""
from __future__ import annotations

import threading
from typing import Dict, List, Optional, Set

import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstRtsp", "1.0")
gi.require_version("GstRtspServer", "1.0")
from gi.repository import GLib, Gst, GstRtsp, GstRtspServer  # noqa: E402

import pyudev  # noqa: E402

from .encoders import StreamProfile, build_v4l2_pipeline
from .v4l2_scanner import DeviceCaps, check_profile_compatibility, scan_device
from .discovery import DiscoveryBroadcaster  # noqa: E402


# ---------------------------------------------------------------------------
# RTSPStreamServer
# ---------------------------------------------------------------------------

class RTSPStreamServer:
    """
    Manages one GstRtspServer instance, multiple mount points, and one
    DiscoveryBroadcaster instance.

    Parameters
    ----------
    port:
        RTSP server listening port (default 8554 – the official IANA port).
    discovery:
        Pre-configured :class:`DiscoveryBroadcaster`.  Pass ``None`` to
        disable discovery announcements.
    """

    def __init__(
        self,
        port:       str = "8554",
        discovery:  Optional[DiscoveryBroadcaster] = None,
    ):
        Gst.init(None)

        self._port        = port
        self._discovery   = discovery
        self._server      = GstRtspServer.RTSPServer()
        self._server.set_service(port)
        self._mounts      = self._server.get_mount_points()
        self._routes: Set[str] = set()

        # Map  device-node → [route, ...] so we can un-register on hot-unplug
        self._device_routes: Dict[str, List[str]] = {}

        self._server.attach(None)
        if self._discovery:
            self._discovery.start()

        print(f"[RTSPServer] Listening on rtsp://0.0.0.0:{port}/")

    # -- V4L2 device streams -------------------------------------------------

    def register_v4l2_stream(
        self,
        device:   str,
        profiles: List[StreamProfile],
        dcaps:    Optional[DeviceCaps] = None,
    ) -> None:
        """
        Mount RTSP routes for every profile that the device physically
        supports.  Routes follow the pattern:
          /``<device-alias>``                 ← first/default profile
          /``<device-alias>``_``<name>``      ← remaining profiles

        Parameters
        ----------
        device:
            V4L2 device path (e.g. ``/dev/video0`` or a by-id symlink).
        profiles:
            List of :class:`StreamProfile` objects (already loaded from YAML).
        dcaps:
            Pre-scanned :class:`DeviceCaps`.  If *None*, the device will be
            scanned now.
        """
        import os
        if dcaps is None:
            dcaps = scan_device(device)

        alias = profiles[0].name.split("_")[0] if profiles else \
            os.path.basename(device)

        self._device_routes.setdefault(os.path.realpath(device), [])

        valid = [
            p for p in profiles
            if check_profile_compatibility(
                dcaps, p.encoder, p.width, p.height, p.fps
            )
        ]

        if not valid:
            print(f"[RTSPServer] Warning: no compatible profiles for {device}")
            # Fall back to first profile (let GStreamer fail gracefully)
            valid = profiles[:1]

        default_name = valid[0].name if valid else ""

        for idx, profile in enumerate(valid):
            route = self._make_route(alias, profile.name, default_name)
            if route in self._routes:
                continue

            pipeline_str = build_v4l2_pipeline(device, profile)
            if pipeline_str is None:
                print(f"[RTSPServer] Unknown encoder «{profile.encoder}» for {route}")
                continue

            self._mount(route, pipeline_str, shared=False,
                        label=f"{alias} {profile.name}", codec=profile.encoder)
            self._device_routes[os.path.realpath(device)].append(route)

    def register_ros_stream(
        self,
        route:    str,
        pipeline: str,
        label:    str,
        codec:    str,
    ) -> None:
        """
        Mount a pre-built appsrc pipeline string (produced by ros_bridge).
        ``shared=True`` is intentional here because multiple viewers may
        connect to the same live topic feed.
        """
        if route in self._routes:
            return
        self._mount(route, pipeline, shared=True, label=label, codec=codec)

    # -- Hot-plug ------------------------------------------------------------

    def start_hotplug_monitor(self) -> None:
        """Start a background thread that auto-registers newly attached V4L2 cameras."""
        t = threading.Thread(target=self._hotplug_loop, daemon=True)
        t.start()

    def _hotplug_loop(self) -> None:
        ctx     = pyudev.Context()
        monitor = pyudev.Monitor.from_netlink(ctx)
        monitor.filter_by(subsystem="video4linux")

        for udev_dev in iter(monitor.poll, None):
            if udev_dev.action != "add":
                continue
            caps_str = udev_dev.properties.get("ID_V4L_CAPABILITIES", "")
            if ":capture:" not in caps_str:
                continue

            node = udev_dev.device_node or ""
            by_id: Optional[str] = None
            for link in udev_dev.device_links:
                if "by-id" in link and "index0" in link:
                    by_id = link
                    break

            path = by_id or node
            print(f"[RTSPServer/Hotplug] New device: {path}")
            # Hotplug re-registration is handled by the streamer node which
            # holds the profile config.  We emit an idle callback so the
            # signal propagates there.
            GLib.idle_add(self._hotplug_callback, path)

    def set_hotplug_callback(self, cb) -> None:
        self._hotplug_callback = cb

    def _hotplug_callback(self, path: str) -> bool:
        # Default no-op; overridden via set_hotplug_callback
        return False

    # -- Lifecycle -----------------------------------------------------------

    def stop(self) -> None:
        if self._discovery:
            self._discovery.stop()

    # -- internal helpers ----------------------------------------------------

    @staticmethod
    def _make_route(alias: str, profile_name: str, default_profile: str) -> str:
        if profile_name == default_profile:
            return f"/{alias}"
        return f"/{alias}_{profile_name}"

    def _mount(
        self,
        route:    str,
        pipeline: str,
        shared:   bool,
        label:    str,
        codec:    str,
    ) -> None:
        factory = GstRtspServer.RTSPMediaFactory()
        factory.set_launch(pipeline)
        factory.set_shared(shared)
        factory.set_protocols(GstRtsp.RTSPLowerTrans.UDP)
        self._mounts.add_factory(route, factory)
        self._routes.add(route)
        print(f"[RTSPServer] + {route}  [{codec}]  pipeline: {pipeline[:80]}…")

        if self._discovery:
            self._discovery.register_stream(route, label, codec)
