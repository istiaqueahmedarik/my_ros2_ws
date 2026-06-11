"""
discovery.py
~~~~~~~~~~~~
UDP-based camera presence announcements.

Streamer side  – :class:`DiscoveryBroadcaster`
  Sends a JSON heartbeat to one or more destination IPs (or the subnet
  broadcast address) so that receiver GUIs can detect available streams
  without manual URL entry.

Receiver side  – :class:`DiscoveryListener`
  Listens on a UDP port, coalesces packets arriving within a short window,
  merges camera lists from multiple streamers, and fires a callback on
  the GLib / Qt main thread when the list changes.

Both sides are networking-only; no GStreamer or ROS2 dependency.
"""
from __future__ import annotations

import json
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional


# ---------------------------------------------------------------------------
# Shared data types
# ---------------------------------------------------------------------------

@dataclass
class CameraEntry:
    rtsp_url:  str
    label:     str
    codec:     str = "H264"
    source_ip: str = ""


@dataclass
class _SourceRecord:
    cameras:   List[CameraEntry]
    last_seen: float = field(default_factory=time.monotonic)


# ---------------------------------------------------------------------------
# Broadcaster (streamer side)
# ---------------------------------------------------------------------------

class DiscoveryBroadcaster:
    """
    Periodically sends a JSON status packet to every configured destination.

    Parameters
    ----------
    dest_ips:
        List of unicast receiver IPs *or* ``['<broadcast>']`` for subnet-wide
        broadcast.  Both modes can coexist in the same list.
    port:
        UDP destination port (must match :class:`DiscoveryListener`).
    interval:
        Heartbeat interval in seconds.
    rtsp_port:
        Port the local RTSP server is listening on.
    """

    def __init__(
        self,
        dest_ips:  List[str],
        port:      int = 5000,
        interval:  float = 2.0,
        rtsp_port: str = "8554",
    ):
        self._dest_ips = dest_ips if dest_ips else ["<broadcast>"]
        self._port = port
        self._interval = interval
        self._rtsp_port = rtsp_port
        self._streams:  List[Dict] = []          # populated by rtsp_server
        self._running = False
        self._thread:   Optional[threading.Thread] = None
        self._lock = threading.Lock()

        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

        self._local_ip = self._detect_local_ip()

    # -- public API ----------------------------------------------------------

    def register_stream(self, route: str, label: str, codec: str) -> None:
        """Called by the RTSP server when a new mount point is registered."""
        url = f"rtsp://{self._local_ip}:{self._rtsp_port}{route}"
        with self._lock:
            self._streams.append({"route": route, "url": url,
                                  "label": label, "codec": codec})

    def clear_streams(self) -> None:
        with self._lock:
            self._streams.clear()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
        try:
            self._sock.close()
        except Exception:
            pass

    # -- internals -----------------------------------------------------------

    @staticmethod
    def _detect_local_ip() -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    def _build_packet(self) -> bytes:
        with self._lock:
            cams = [
                {"u": s["url"], "l": s["label"], "c": s["codec"]}
                for s in self._streams
            ]
        payload = {
            "t":    "cam",
            "ip":   self._local_ip,
            "p":    self._rtsp_port,
            "cams": cams,
        }
        return json.dumps(payload, separators=(",", ":")).encode()

    def _loop(self) -> None:
        while self._running:
            try:
                packet = self._build_packet()
                for dest in self._dest_ips:
                    self._sock.sendto(packet, (dest, self._port))
            except Exception as exc:
                print(f"[Discovery/Broadcaster] send error: {exc}")
            time.sleep(self._interval)


# ---------------------------------------------------------------------------
# Listener (receiver side)
# ---------------------------------------------------------------------------

UpdateCallback = Callable[[List[CameraEntry]], None]


class DiscoveryListener:
    """
    Listens on UDP for broadcaster packets.  Multiple streamers are supported
    simultaneously – their camera lists are merged and deduplicated by URL.

    Parameters
    ----------
    listen_ip:
        Local IP to bind.  ``"0.0.0.0"`` receives both unicast and broadcast.
    port:
        UDP port to bind (must match :class:`DiscoveryBroadcaster`).
    allowed_ips:
        Optional whitelist of sender IPs.  Empty list = accept all.
    expiry_sec:
        Seconds of silence before a streamer is considered gone.
    coalesce_ms:
        Milliseconds to wait after the first packet before firing the callback,
        so that simultaneous packets from multiple sources are batched.
    on_update:
        Callable receiving a merged ``List[CameraEntry]`` on every change.
        It is called on the **GLib main thread** if GLib is available,
        otherwise on the listener thread.
    """

    _COALESCE_DEFAULT_MS = 400
    _EXPIRY_DEFAULT_SEC = 12.0

    def __init__(
        self,
        listen_ip:    str = "0.0.0.0",
        port:         int = 5000,
        allowed_ips:  Optional[List[str]] = None,
        expiry_sec:   float = _EXPIRY_DEFAULT_SEC,
        coalesce_ms:  int = _COALESCE_DEFAULT_MS,
        on_update:    Optional[UpdateCallback] = None,
        use_glib:     bool = False,
    ):
        self._listen_ip = listen_ip
        self._port = port
        self._allowed = set(allowed_ips) if allowed_ips else set()
        self._expiry = expiry_sec
        self._coalesce_ms = coalesce_ms
        self.on_update = on_update

        self._sources: Dict[str, _SourceRecord] = {}
        self._lock = threading.Lock()
        self._pending = False

        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.settimeout(1.0)

        self._running = False
        self._thread:  Optional[threading.Thread] = None
        self.cameras:  List[CameraEntry] = []
        self._last_emitted_signature: tuple[tuple[str, str, str, str], ...] = (
        )

        # Only use GLib scheduling when the caller explicitly requests it
        # (i.e. the caller runs a GLib main loop).  The tkinter receiver
        # uses threading.Timer + root.after() instead.
        self._has_glib = False
        if use_glib:
            try:
                import gi  # noqa: F401
                gi.require_version("GLib", "2.0")
                from gi.repository import GLib as _GLib  # noqa: F401
                self._has_glib = True
            except Exception:
                pass

    # -- public API ----------------------------------------------------------

    def start(self) -> None:
        if self._running:
            return
        try:
            self._sock.bind((self._listen_ip, self._port))
        except OSError as exc:
            raise RuntimeError(
                f"[Discovery/Listener] Cannot bind {self._listen_ip}:{self._port}: {exc}"
            ) from exc
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
        try:
            self._sock.close()
        except Exception:
            pass

    # -- internals -----------------------------------------------------------

    @staticmethod
    def _source_key(sender_ip: str, msg: Dict) -> str:
        ip = msg.get("ip") or sender_ip
        port = msg.get("p") or msg.get("port", "8554")
        return f"{ip}:{port}"

    def _merge(self) -> List[CameraEntry]:
        """Build a deduplicated merged list from all non-expired sources."""
        now = time.monotonic()
        seen = set()
        out = []
        dead = []

        for key, rec in self._sources.items():
            if now - rec.last_seen > self._expiry:
                dead.append(key)
                continue
            for cam in rec.cameras:
                if cam.rtsp_url not in seen:
                    seen.add(cam.rtsp_url)
                    out.append(cam)

        for k in dead:
            del self._sources[k]

        self.cameras = out
        return out

    def _schedule_update(self) -> None:
        if self._pending:
            return
        self._pending = True

        if self._has_glib:
            from gi.repository import GLib
            GLib.timeout_add(self._coalesce_ms, self._fire_glib)
        else:
            t = threading.Timer(self._coalesce_ms / 1000.0, self._fire_thread)
            t.daemon = True
            t.start()

    def _fire_glib(self) -> bool:
        with self._lock:
            self._pending = False
            cameras = self._merge()
        signature = tuple(
            sorted(
                (cam.rtsp_url, cam.label, cam.codec, cam.source_ip)
                for cam in cameras
            )
        )
        if signature == self._last_emitted_signature:
            return False
        self._last_emitted_signature = signature
        if self.on_update:
            self.on_update(list(cameras))
        return False   # don't repeat

    def _fire_thread(self) -> None:
        with self._lock:
            self._pending = False
            cameras = self._merge()
        signature = tuple(
            sorted(
                (cam.rtsp_url, cam.label, cam.codec, cam.source_ip)
                for cam in cameras
            )
        )
        if signature == self._last_emitted_signature:
            return
        self._last_emitted_signature = signature
        if self.on_update:
            self.on_update(list(cameras))

    def _loop(self) -> None:
        while self._running:
            try:
                data, addr = self._sock.recvfrom(65535)
            except socket.timeout:
                continue
            except Exception:
                continue

            sender_ip = addr[0]
            if self._allowed and sender_ip not in self._allowed:
                continue

            try:
                msg = json.loads(data.decode("utf-8"))
            except Exception:
                continue

            msg_type = msg.get("t") or msg.get("type", "")
            if msg_type not in ("cam", "camera_status"):
                continue

            raw_cams = msg.get("cams") or msg.get("cameras", [])
            cam_list: List[CameraEntry] = []
            for c in raw_cams:
                url = c.get("u") or c.get("rtsp_url", "")
                label = c.get("l") or c.get("label", "unknown")
                codec = (c.get("c") or c.get("codec", "H264")).upper()
                if url:
                    cam_list.append(CameraEntry(
                        rtsp_url=url, label=label,
                        codec=codec, source_ip=sender_ip,
                    ))

            key = self._source_key(sender_ip, msg)
            with self._lock:
                self._sources[key] = _SourceRecord(
                    cameras=cam_list,
                    last_seen=time.monotonic(),
                )
                self._schedule_update()
