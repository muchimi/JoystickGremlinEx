# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
# Module created by Lolo350 for GremlinEx
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""LAN HTTP + WebSocket hybrid overlay stream for tablet/phone/web clients"""

from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import math
import mimetypes
import os
import socket
import statistics
import struct
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from itertools import chain
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse
from uuid import uuid4

from PySide6 import QtCore, QtGui, QtNetwork, QtWebSockets
from shiboken6 import Shiboken

import gremlin.util
from gremlin.config import OVERLAY_WEB_DEFAULT_PORT
from gremlin.version import APPLICATION_VERSION

from .blink import OverlayBlinkTracker, normalize_blink, widget_blink_is_armed
from .gauges import NEEDLE_FRAME_MS
from .model import (
    SCENE_VERSION,
    SVG_CONTROL_TYPES,
    annunciator_button_mode,
    WS_RESERVED_PORTS,
    is_interactive_overlay,
    normalize_ws_fit_mode,
    profile_display_name,
    web_button_target,
)
from .overlay_window import OverlayView
from .widget_outputs import browser_navigation
from .web_controls import WebControl
from .widgets import (annunciator_windows, canvas_fill_color, widget_dirty_rect, paint_annunciator_legend,
                      _annunciator_color, _label_text, _opacity, qcolor)
from .bindings import widget_is_live_visible, widget_is_enabled, read_widget_value
from .segments import segment_count, segment_decimals, segment_min_digits, web_segment_geometry

syslog = logging.getLogger("system")

WEB_ROOT = os.path.join(os.path.dirname(__file__), "web")
WATERMARK_PATH = Path(__file__).resolve().parents[3] / "docs" / "assets" / "made-with-gex.png"
FRAME_CAP_FPS = 30.0
JPEG_QUALITY = 70
INPUT_METRIC_WINDOW = 64
_http_get_mounts = {}

if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
    _winsock_bind = ctypes.WinDLL("ws2_32").bind
    _winsock_bind.argtypes = (ctypes.c_size_t, ctypes.c_char_p, ctypes.c_int)
    _winsock_bind.restype = ctypes.c_int


def _bind_windows_tcp(sock: socket.socket, host: str, port: int) -> bool:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    ip = socket.gethostbyname(host or "0.0.0.0")
    address = struct.pack("=HH4s8x", socket.AF_INET, socket.htons(port), socket.inet_aton(ip))
    # Winsock reports a busy port as a return code, even under a Python debugger.
    return _winsock_bind(sock.fileno(), address, len(address)) == 0


def register_http_get_mount(prefix, handler, *, page_name=None, post_handler=None, replace=True):
    """Serve an extension under a prefix such as /my-plugin/.

    The GET handler receives the relative path. The optional POST handler
    receives the path and a same-origin JSON object. Both run on HTTP worker
    threads and return (status, body_bytes, content_type). Set page_name to
    list the mount in the web page index.
    """
    segment = prefix[1:-1]
    if prefix != f"/{segment}/" or not segment or not all(
        char.isalnum() or char in "-_" for char in segment
    ):
        raise ValueError("An overlay HTTP mount needs one directory segment")
    if not replace and prefix in _http_get_mounts:
        return False
    _http_get_mounts[prefix] = (handler, page_name, post_handler)
    return True


def unregister_http_get_mount(prefix, handler):
    """Remove the mount if handler is the registered GET handler."""
    registration = _http_get_mounts.get(prefix)
    if registration is not None and registration[0] is handler:
        _http_get_mounts.pop(prefix)


def lan_ipv4_addresses() -> list[str]:
    """Best-effort LAN IPv4 list for inspector URL display (excludes loopback)."""
    found: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET, socket.SOCK_DGRAM):
            addr = info[4][0]
            if addr and not addr.startswith("127.") and addr not in found:
                found.append(addr)
    except Exception:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            addr = probe.getsockname()[0]
            if addr and not addr.startswith("127.") and addr not in found:
                found.insert(0, addr)
        finally:
            probe.close()
    except Exception:
        pass
    return found or ["127.0.0.1"]


def overlay_web_url(host: str, port: int, page_id: str | None = None) -> str:
    url = f"http://{host}:{port}/"
    return f"{url}?{urlencode({'page': page_id})}" if page_id else url


def port_is_bindable(port: int, host: str = "0.0.0.0") -> bool:
    """Probe a TCP bind without claiming a port already in use."""
    if port in WS_RESERVED_PORTS or not 1024 <= port <= 65535:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                return _bind_windows_tcp(sock, host, port)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
        except OSError:
            return False
    return True


def find_free_http_ws_ports(preferred: int | None = None) -> tuple[int, int]:
    """Suggest an available HTTP port with room for WebSocket on the next port."""
    start = max(1024, min(65534, int(preferred if preferred is not None else OVERLAY_WEB_DEFAULT_PORT)))
    for http_port in chain(range(start, 65535), range(1024, start)):
        if port_is_bindable(http_port) and port_is_bindable(http_port + 1):
            return http_port, http_port + 1
    raise RuntimeError("No free HTTP/WebSocket port pair available")


def wait_for_released_ports(ports: set[int], timeout: float = 5.0) -> tuple[int, ...]:
    """Return the listener ports that still cannot be rebound after shutdown."""
    deadline = time.monotonic() + timeout
    while ports:
        ports = {port for port in ports if not port_is_bindable(port)}
        remaining = deadline - time.monotonic()
        if not ports or remaining <= 0:
            break
        time.sleep(min(0.05, remaining))
    return tuple(sorted(ports))


class _OverlayHttpHandler(SimpleHTTPRequestHandler):
    """Serves static web/ assets, session JSON, JPEG frames, and input POSTs."""

    listener: OverlayWebListener

    def __init__(self, *args, directory: str | None = None, **kwargs):
        super().__init__(*args, directory=directory or WEB_ROOT, **kwargs)

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # A browser can leave during headers or body, including a partial response.
            # Never attempt a second response on the disconnected socket.
            self.close_connection = True

    def translate_path(self, path):
        if urlparse(path).path == "/made-with-gex.png":
            return str(WATERMARK_PATH)
        return super().translate_path(path)

    def log_message(self, format: str, *args):
        # Frame polling hits ~30/s — keep those out of syslog.
        verbose = gremlin.config.Configuration().verbose_mode_overlay
        if verbose:
            syslog.debug("OBS OVERLAY WS HTTP: " + (format % args))
        try:
            path = urlparse(self.path).path
        except Exception:
            path = ""
        if path in ("/frame.jpg", "/frame.jpeg"):
            return
        if path in ("/api/input", "/api/input/", "/api/hit", "/api/hit/"):
            return


    def _send_bytes(self, code: int, body: bytes, content_type: str, *, extension=False):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extension:
            self.send_header("X-Content-Type-Options", "nosniff")
        else:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        if body and not self.server._closing.is_set():
            self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if _http_get_mounts:
            segment, separator, relative_path = path[1:].partition("/")
            mount = f"/{segment}/"
            registration = _http_get_mounts.get(mount) if separator else None
            if registration is not None:
                self._extension_request = True
                try:
                    code, body, content_type = registration[0](relative_path)
                except Exception:
                    syslog.exception("Overlay HTTP mount failed: %s", mount)
                    code, body, content_type = 500, b"Overlay extension error", "text/plain; charset=utf-8"
                self._send_bytes(code, body, content_type, extension=True)
                return
        qs = parse_qs(parsed.query)
        page_id = qs.get("page", [None])[0]
        owner = self.listener.page_session(page_id)
        info = self.listener.session_info(owner)
        if path == "/api/readouts":
            data = owner._readout_states if owner and owner.visible else "[]"
            self._send_bytes(200, (data or "[]").encode("ascii"), "application/json")
            return
        if path == "/api/layer.png":
            layer = owner._layer_images.get(qs.get("layer", [""])[0]) if owner and owner.visible else None
            if not layer:
                self.send_error(404)
                return
            self._send_bytes(200, layer[1], "image/png", extension=True)
            return
        if path == "/api/widget.svg":
            data = owner._svg_assets.get(qs.get("v", [""])[0]) if owner else None
            if data is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "private, max-age=31536000, immutable")
            self.end_headers()
            self.wfile.write(data)
            return
        if path in ("/api/session", "/api/session/"):
            mounted_pages = [
                {"id": f"mount:{prefix}", "name": name, "href": prefix}
                for prefix, (_, name, _) in _http_get_mounts.copy().items() if name
            ]
            if mounted_pages:
                info = {**info, "pages": [*info.get("pages", []), *mounted_pages]}
            elif not info.get("pages"):
                info = {**info, "profile_name": profile_display_name()}
            body = json.dumps({
                **info,
                "listener_id": self.listener.id,
                "gex_version": APPLICATION_VERSION,
                "panel_layout_version": SCENE_VERSION,
            }).encode("utf-8")
            self._send_bytes(200, body, "application/json; charset=utf-8")
            return
        if path in ("/api/hit", "/api/hit/"):
            try:
                x = float((qs.get("x") or ["0"])[0])
                y = float((qs.get("y") or ["0"])[0])
                start = (float(qs["start_x"][0]), float(qs["start_y"][0])) if "start_x" in qs or "start_y" in qs else None
            except KeyError, TypeError, ValueError:
                self._send_bytes(400, b'{"empty":true}', "application/json")
                return
            if start is None:
                result = {"empty": owner is None or owner.query_point_empty(x, y)}
            else:
                result = {"page": owner.query_page_link(x, y, start) if owner is not None else None}
            body = json.dumps(result).encode("utf-8")
            self._send_bytes(200, body, "application/json; charset=utf-8")
            return
        if path in ("/frame.jpg", "/frame.jpeg"):
            client = (self.client_address[0], qs.get("client", [""])[0])
            destination = owner.take_browser_destination(client) if owner is not None else None
            if destination:
                self.send_response(204)
                self.send_header("X-Gex-Switch-Page", quote(destination, safe=""))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            if owner is None or not owner.visible:
                self._send_bytes(204, b"", "text/plain")
                return
            jpeg = owner.latest_jpeg()
            if not jpeg:
                self._send_bytes(503, b"no frame", "text/plain; charset=utf-8")
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpeg)))
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Access-Control-Allow-Origin", "*")
            seq = getattr(owner, "_frame_seq", 0) if owner is not None else 0
            self.send_header("X-Gex-Frame-Seq", str(seq))
            if owner._control_states:
                self.send_header("X-Gex-Controls", owner._control_states)
            if owner._lamp_states:
                self.send_header("X-Gex-Lamps", owner._lamp_states)
            if owner._readout_states:
                samples = owner._readout_states
                self.send_header("X-Gex-Readouts", samples if len(samples) <= 4096 else "fetch")
            if owner._layer_images:
                self.send_header("X-Gex-Layers", ",".join(str(v) for v, _ in owner._layer_images.values()))
            self.send_header("X-Gex-Web-Revision", str(info.get("web_revision", 0)))
            self.send_header("X-Gex-Design-Mode", "1" if info.get("design_mode") else "0")
            self.end_headers()
            if not self.server._closing.is_set():
                self.wfile.write(jpeg)  # @IgnoreException
            return
        if path in ("/", "/index.html"):
            self.path = "/index.html"
        return SimpleHTTPRequestHandler.do_GET(self)

    def do_POST(self):
        parsed = urlparse(self.path)
        segment, separator, relative_path = parsed.path[1:].partition("/")
        registration = _http_get_mounts.get(f"/{segment}/") if separator else None
        if registration is not None and registration[2] is not None:
            self._post_to_mount(registration[2], relative_path)
            return
        show = parsed.path == "/api/show"
        if not show and parsed.path not in ("/api/input", "/api/input/"):
            self.send_error(404)
            return
        page_id = parse_qs(parsed.query).get("page", [None])[0]
        owner = self.listener.page_session(page_id)
        if show and owner is None:
            owner = self.listener.directory_session()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= 16384:
            self._send_bytes(400, b'{"ok":false}', "application/json")
            return
        if show:
            origin = self.headers.get("Origin")
            if self.headers.get_content_type() != "application/json" or (
                origin and urlparse(origin).netloc.casefold() != self.headers.get("Host", "").casefold()
            ):
                self._send_bytes(403, b'{"ok":false}', "application/json")
                return
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            self._send_bytes(400, b'{"ok":false}', "application/json")
            return
        if owner is None or not owner.running:
            self._send_bytes(503, b'{"ok":false}', "application/json")
            return
        if show:
            page_id = payload.get("page_id") if isinstance(payload, dict) else None
            page = next((page for page in owner.session_info["pages"] if page["id"] == page_id), None)
            if page is None:
                self._send_bytes(404, b'{"ok":false}', "application/json")
                return
            owner.queue_show(page_id)
            body = json.dumps({"http_port": page["http_port"]}).encode("utf-8")
            self._send_bytes(202, body, "application/json")
            return
        if not owner.visible:
            self._send_bytes(409, b'{"ok":false}', "application/json")
            return
        data = dict(payload) if isinstance(payload, dict) else {}
        data["_http_input_source"] = self.client_address[0]
        owner.queue_input(data)
        self._send_bytes(200, b'{"ok":true}', "application/json")

    def _post_to_mount(self, handler, path):
        self._extension_request = True
        content_type = "application/json; charset=utf-8"
        host = self.headers.get("Host", "").casefold()
        origin = self.headers.get("Origin", "").casefold()
        if not host or origin not in (f"http://{host}", f"https://{host}"):
            self._send_bytes(403, b'{"error":"Same-origin request required."}', content_type, extension=True)
            return
        if self.headers.get_content_type() != "application/json":
            self._send_bytes(415, b'{"error":"JSON request required."}', content_type, extension=True)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, RecursionError):
            self._send_bytes(400, b'{"error":"Invalid JSON request."}', content_type, extension=True)
            return
        try:
            code, body, content_type = handler(path, payload)
        except Exception:
            syslog.exception("Overlay HTTP mount POST failed: %s", path)
            code, body = 500, b'{"error":"Overlay extension error."}'
        self._send_bytes(code, body, content_type, extension=True)

    def end_headers(self):
        # server_close shuts down accepted sockets while frame polls may still run.
        if self.server._closing.is_set():
            self.close_connection = True
            return
        if not getattr(self, "_extension_request", False):
            self.send_header("Access-Control-Allow-Origin", "*")
        # Keep the shell fresh so Home Screen / Safari pick up Apple meta + manifest.
        try:
            path = urlparse(self.path).path
        except Exception:
            path = ""
        if path in (
            "/",
            "/index.html",
            "/manifest.webmanifest",
            "/branding.css",
            "/annunciator-cover.svg",
            "/styles.css",
            "/app.js",
            "/readouts.js",
            "/sc-shields.js",
            "/sc-shields.css",
            "/sc-shields-demo.html",
        ):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        super().end_headers()


class _OverlayHttpServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR can allow a second listener to claim the same port.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def __init__(self, *args, **kwargs):
        self._requests = set()
        self._requests_lock = threading.Lock()
        self._closing = threading.Event()
        super().__init__(*args, **kwargs)

    def get_request(self):
        request, address = super().get_request()
        with self._requests_lock:
            self._requests.add(request)
        return request, address

    def close_request(self, request):
        with self._requests_lock:
            super().close_request(request)
            self._requests.discard(request)

    def shutdown_request(self, request):
        if not hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            super().shutdown_request(request)
            return
        # An exclusive Winsock bind can remain unavailable while the peer is
        # still closing. Give the browser a short chance to acknowledge EOF.
        deadline = time.monotonic() + 0.25
        try:
            request.shutdown(socket.SHUT_WR)
            try:
                while not self._closing.is_set():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    request.settimeout(remaining)
                    if not request.recv(4096): # @IgnoreException
                        return
            except TimeoutError:
                pass
            request.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH", 1, 0))
        except OSError:
            pass
        finally:
            self.close_request(request)

    def handle_error(self, request, client_address):
        if self._closing.is_set() and isinstance(sys.exception(), ConnectionError):
            return
        super().handle_error(request, client_address)

    def server_close(self):
        self._closing.set()
        with self._requests_lock:
            for request in self._requests:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    try:
                        # Active requests are being interrupted. Reset the connection
                        # so Windows can release the exclusive port immediately.
                        request.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH", 1, 0))
                    except OSError:
                        pass
                try:
                    request.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        super().server_close()

    def try_bind(self) -> bool:
        if not hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.server_bind()
            return True
        if not _bind_windows_tcp(self.socket, *self.server_address):
            return False
        self.server_address = self.socket.getsockname()
        host, self.server_port = self.server_address
        self.server_name = socket.getfqdn(host)
        return True


def _try_listen_http(http_port: int, handler_cls, *, host: str = "0.0.0.0") -> ThreadingHTTPServer | None:
    if not 1024 <= http_port <= 65534:
        return None
    server = _OverlayHttpServer((host, http_port), handler_cls, bind_and_activate=False)
    listening = False
    try:
        if not server.try_bind():
            return None
        server.server_activate()
        listening = True
        return server
    except OSError:
        return None
    finally:
        if not listening:
            server.server_close()


def _try_listen_ws(ws_port: int) -> QtWebSockets.QWebSocketServer | None:
    if not port_is_bindable(ws_port):
        return None
    server = QtWebSockets.QWebSocketServer(
        "GremlinEx-Overlay",
        QtWebSockets.QWebSocketServer.SslMode.NonSecureMode,
    )
    if not server.listen(QtNetwork.QHostAddress.Any, ws_port):
        try:
            server.close()
        except Exception:
            pass
        return None
    return server


def _try_listen_pair(
    http_port: int,
    handler_cls,
) -> tuple[ThreadingHTTPServer, QtWebSockets.QWebSocketServer | None, int, int] | None:
    """Bind HTTP on http_port; WS on http_port+1 when possible (HTTP-only is OK)."""
    http = _try_listen_http(http_port, handler_cls)
    if http is None:
        return None
    try:
        ws = _try_listen_ws(http_port + 1)
    except (OSError, RuntimeError) as err:
        syslog.warning(f"WEB: using HTTP only: {err}")
        ws = None
    ws_port = (http_port + 1) if ws is not None else 0
    return http, ws, http_port, ws_port


class OverlayWebListener:
    """Share one fixed HTTP/WebSocket listener between pages using the same port."""

    def __init__(self):
        self.id = uuid4().hex
        self._sessions: tuple[OverlayWebsocketSession, ...] = ()

    @classmethod
    def open(cls, port: int) -> OverlayWebListener | None:
        listener = cls()
        handler = type("OverlayHttpHandlerBound", (_OverlayHttpHandler,), {"listener": listener})
        bound = _try_listen_pair(port, handler)
        if bound is None:
            return None
        listener._start(bound)
        return listener

    def _start(self, bound):
        self._http, self._ws_server, self.http_port, self.ws_port = bound
        if self._ws_server is not None:
            self._ws_server.newConnection.connect(self._on_new_connection)
        self._http_stopping = threading.Event()
        self._http.timeout = 0.1
        self._http_thread = threading.Thread(
            target=self._serve_http,
            name=f"overlay-web-http-{self.http_port}",
            daemon=True,
        )
        self._http_thread.start()

    def _serve_http(self):
        while not self._http_stopping.is_set():
            self._http.handle_request()

    def attach(self, session: OverlayWebsocketSession):
        self._sessions = (*self._sessions, session)

    def detach(self, session: OverlayWebsocketSession):
        self._sessions = tuple(page for page in self._sessions if page is not session)
        if self._sessions:
            return
        if self._ws_server is not None:
            self._ws_server.close()
            self._ws_server.deleteLater()
            self._ws_server = None
        self._http_stopping.set()
        self._http_thread.join(timeout=1)
        self._http.server_close()
        if self._http_thread.is_alive():
            syslog.warning("WEB: HTTP thread on port %s did not stop", self.http_port)
        else:
            syslog.info("WEB: listener on port %s stopped", self.http_port)

    def page_session(self, page_id: str | None) -> OverlayWebsocketSession | None:
        return next(
            (session for session in self._sessions if session.running and session.page_id and (page_id is None or session.page_id == page_id)),
            None,
        )

    def directory_session(self) -> OverlayWebsocketSession | None:
        return next((session for session in self._sessions if session.running), None)

    def session_info(self, session: OverlayWebsocketSession | None) -> dict[str, Any]:
        if session is not None:
            return session.session_info
        directory = self.directory_session()
        info = directory.session_info if directory is not None else {}
        return {**info, "page_id": "", "visible": False, "interactive": False, "page_links": False}

    def _on_new_connection(self):
        while self._ws_server is not None and self._ws_server.hasPendingConnections():
            sock = self._ws_server.nextPendingConnection()
            if sock is None:
                continue
            page_id = QtCore.QUrlQuery(sock.requestUrl()).queryItemValue("page") or None
            session = self.page_session(page_id)
            if session is not None and session.visible:
                session.accept_client(sock)
            else:
                sock.close()
                sock.deleteLater()


def _web_svg(path, previous, now):
    """Cache immutable image bytes on the Qt thread. HTTP clients never supply a path."""
    if previous and now < previous[0]:
        return previous
    stamp = asset = None
    limit = 4 * 1024 * 1024
    try:
        stat = os.stat(path)
        stamp = (stat.st_mtime_ns, stat.st_size)
        if previous and previous[1] == stamp:
            return now + 1, stamp, previous[2]
        if stat.st_size > limit:
            raise ValueError("SVG exceeds 4 MiB")
        with open(path, "rb") as stream:
            data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError("SVG exceeds 4 MiB")
        from lxml import etree
        root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True))
        if root.tag != "{http://www.w3.org/2000/svg}svg":
            raise ValueError("Expected an SVG root with the SVG namespace")
        asset = (hashlib.sha256(data).hexdigest(), data)
    except (OSError, ValueError, SyntaxError) as error:
        if not previous or previous[1] != stamp:
            syslog.warning("WEB: cannot serve SVG %s: %s", path, error)
    return now + 1, stamp, asset


def _lamp_legend(item, previous):
    """Outline the GEX font once so tablets need no matching font installation."""
    from PySide6.QtSvg import QSvgGenerator

    w, h = max(1, int(item["w"])), max(1, int(item["h"]))
    style = item["style"]
    if style.get("annunciator_round"):
        w = h = min(w, h)
    key = (w, h, _label_text(item), tuple((k, v) for k, v in style.items()
                                        if k.startswith("font_") or k in ("image_path", "show_label", "auto_scale_font",
                                                                         "annunciator_round", "annunciator_effect",
                                                                         "annunciator_icon_scale", "annunciator_icon_position",
                                                                         "annunciator_icon_opacity")))
    if previous and previous[0] == key:
        return previous
    inset = min(w, h) * .075
    lens = QtCore.QRectF(0, 0, w - 2 * inset, h - 2 * inset)
    buffer = QtCore.QBuffer()
    buffer.open(QtCore.QIODevice.WriteOnly)
    svg = QSvgGenerator()
    svg.setOutputDevice(buffer)
    svg.setSize(lens.size().toSize())
    svg.setViewBox(lens)
    with QtGui.QPainter(svg) as painter:
        paint_annunciator_legend(painter, item, lens, outlines=True)
    data = bytes(buffer.data())
    return key, hashlib.sha256(data).hexdigest(), data


class OverlayWebsocketSession(QtCore.QObject):
    """Offscreen rendering, browser clients and input for one Web server page."""

    clients_changed = QtCore.Signal(int)
    status_changed = QtCore.Signal()
    page_requested = QtCore.Signal(str)

    def __init__(self, scene, page_id: str, parent=None):
        super().__init__(parent)
        self.scene = scene
        self.page_id = str(page_id)
        self.listener: OverlayWebListener | None = None
        self.session_info: dict[str, Any] = {"pages": []}
        self._web_revision = 0
        self._web_layout = None
        self._svg_cache = {}
        self._svg_assets = {}
        self._layer_groups = []
        self._layer_images = {}
        self._layer_seq = 0
        self._legends = {}
        self._control_art = {}
        self._controls = []
        self._control_states = ""
        self._lamps = []
        self._lamp_states = ""
        self._readout_states = ""
        self._lamp_holds = {}
        self._clients: list[QtWebSockets.QWebSocket] = []
        self._view: OverlayView | None = None
        self._http_port = 0
        self._ws_port = 0
        self._running = False
        self._design_mode = False
        self._pages = []
        self._frame_seq = 0
        self._frame_timer = QtCore.QTimer(self)
        self._frame_timer.setInterval(int(1000.0 / FRAME_CAP_FPS))
        self._frame_timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self._frame_timer.timeout.connect(self._on_frame_tick)
        self._last_jpeg: bytes | None = None
        self._jpeg_lock = threading.Lock()
        self._browser_destinations = {}
        self._browser_destinations_lock = threading.Lock()
        self._last_frame_key: tuple | None = None
        self._encode_ms_samples: list[float] = []
        self._input_ms_samples: list[float] = []
        self._frames_sent = 0
        self._inputs_handled = 0
        self._last_error = ""
        self._verbose = False

    def latest_jpeg(self) -> bytes | None:
        with self._jpeg_lock:
            return self._last_jpeg

    def _point_is_empty(self, x: float, y: float) -> bool:
        """True when (x,y) is not on an interactive control."""
        from .bindings import widget_accepts_touch, widget_is_enabled
        from .widgets import value_from_point

        view = self._view
        if view is None or not Shiboken.isValid(view):
            return True
        item = self.scene.hit_test(float(x), float(y), self.page_id, live=True)
        if widget_is_enabled(item) and web_button_target(item):
            return False
        if not item or not widget_accepts_touch(item):
            return True
        # Keyboard/mouse pad: only keycaps count as occupied (gaps are empty).
        if item.get("type") == "input_display":
            return value_from_point(item, float(x), float(y)) is None
        return False

    def query_point_empty(self, x: float, y: float) -> bool:
        """Thread-safe hit probe for the HTTP long-press toolbar gesture."""
        return self._run_hit_probe(lambda: self._point_is_empty(x, y), True)

    def _page_link_at(self, x: float, y: float, start: tuple[float, float]):
        from .bindings import widget_is_enabled

        if self._view is None or not is_interactive_overlay(self.scene.canvas_for(self.page_id)):
            return None
        item = self.scene.hit_test(x, y, self.page_id, live=True)
        if not widget_is_enabled(item) or not (target := web_button_target(item)):
            return None
        started_on = self.scene.hit_test(*start, self.page_id, live=True)
        if started_on is None or started_on["id"] != item["id"]:
            return None
        return next((page for page in self._pages if page["id"] == target and target != self.page_id), None)

    def query_page_link(self, x: float, y: float, start: tuple[float, float]):
        return self._run_hit_probe(lambda: self._page_link_at(x, y, start), None)

    def _run_hit_probe(self, probe, default):
        if QtCore.QThread.currentThread() is self.thread():
            return probe()
        result = default
        done = threading.Event()

        def _run():
            nonlocal result
            try:
                result = probe()
            except Exception:
                result = default
            finally:
                done.set()

        QtCore.QTimer.singleShot(0, self, _run)
        if not done.wait(0.2):
            return default
        return result

    def queue_input(self, payload: dict):
        """Marshal pointer input from the HTTP thread onto the UI thread."""
        view = self._view
        QtCore.QTimer.singleShot(0, self, lambda: self._handle_input(None, payload) if self._view is view else None)

    def take_browser_destination(self, client):
        with self._browser_destinations_lock:
            destination = self._browser_destinations.pop(client, None)
        if destination and destination[1] > time.monotonic():
            return destination[0]

    def queue_show(self, page_id: str):
        QtCore.QTimer.singleShot(0, self, lambda: self.page_requested.emit(page_id) if self.running else None)

    def set_available_pages(self, pages: list[dict]):
        if self._pages != pages:
            self._pages = pages
            self._refresh_session_info()

    def set_page(self, page_id: str):
        """Reuse the session for a new page, or keep its listener as a chooser."""
        self.set_visible(False)
        self.page_id = page_id
        self._refresh_session_info()

    def set_design_mode(self, enabled: bool):
        if enabled != self._design_mode:
            self._design_mode = enabled
            self._refresh_session_info()

    @property
    def running(self) -> bool:
        return self._running

    @property
    def visible(self) -> bool:
        return self._view is not None

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @property
    def http_port(self) -> int:
        return self._http_port

    @property
    def ws_port(self) -> int:
        return self._ws_port

    @property
    def urls(self) -> list[str]:
        if not self._http_port:
            return []
        return [overlay_web_url(ip, self._http_port, self.page_id) for ip in lan_ipv4_addresses()]

    def status_text(self) -> str:
        if not self._running:
            return "Web: stopped"
        if not self.visible:
            return "Web: page chooser ready"
        n = self.client_count
        label = "client" if n == 1 else "clients"
        return f"Web: {n} {label}"

    def metrics_snapshot(self) -> dict[str, Any]:
        def _pct(samples: list[float], p: float) -> float | None:
            if not samples:
                return None
            ordered = sorted(samples)
            idx = min(len(ordered) - 1, max(0, round((p / 100.0) * (len(ordered) - 1))))
            return ordered[idx]

        return {
            "clients": self.client_count,
            "frames_sent": self._frames_sent,
            "inputs": self._inputs_handled,
            "encode_ms_p50": _pct(self._encode_ms_samples, 50),
            "encode_ms_p95": _pct(self._encode_ms_samples, 95),
            "input_ms_p50": _pct(self._input_ms_samples, 50),
            "input_ms_p95": _pct(self._input_ms_samples, 95),
            "last_error": self._last_error,
            "http_port": self._http_port,
            "ws_port": self._ws_port,
        }

    def start(
        self, port: int, *, visible: bool = True,
        listener: OverlayWebListener | None = None, report_error: bool = True,
    ) -> bool:
        if self._running:
            if visible:
                self.set_visible(True)
            return True
        if listener is None:
            error = f"Could not open Web server port {port}. Choose another port in Overlay/Web settings."
            try:
                listener = OverlayWebListener.open(port)
            except (OSError, RuntimeError) as err:
                error = str(err)
            if listener is None:
                if report_error:
                    self._last_error = error
                    syslog.error(f"WEB: {error}")
                    self.status_changed.emit()
                return False

        self.listener = listener
        self._http_port = listener.http_port
        self._ws_port = listener.ws_port
        self._running = True
        self._last_error = ""
        self._refresh_session_info()
        listener.attach(self)
        if visible:
            self.set_visible(True)
        verbose = gremlin.config.Configuration().verbose_mode_overlay
        if verbose:
            syslog.info(f"WEB: page {self.page_id} starting on HTTP :{self._http_port} (WS :{self._ws_port})")
        self.status_changed.emit()
        self.clients_changed.emit(0)
        return True

    def set_visible(self, visible: bool):
        if not self.running or visible == self.visible:
            return
        if visible:
            self._view = OverlayView(self.scene, interactive=False, touch_output=True, page_id=self.page_id)
            self._view.setAttribute(QtCore.Qt.WA_DontShowOnScreen, True)
            self._view.resize(*self._view.canvas_size())
            self._view.attach_bus()
            self._frame_timer.start()
            QtCore.QTimer.singleShot(0, self, lambda: self._on_frame_tick(force=True))
        else:
            self._frame_timer.stop()
            self._teardown_view()
            with self._jpeg_lock:
                self._last_jpeg = None
            self._last_frame_key = None
            for sock in list(self._clients):
                self._silence_socket(sock)
            self._clients.clear()
            self.clients_changed.emit(0)
        self._refresh_session_info()
        self.status_changed.emit()

    def stop(self):
        if not self._running and self._view is None and self.listener is None:
            return
        verbose = gremlin.config.Configuration().verbose_mode_overlay
        self._running = False
        self._frame_timer.stop()
        for sock in list(self._clients):
            self._silence_socket(sock, abort=True)
        self._clients.clear()
        listener = self.listener
        self.listener = None
        if listener is not None:
            listener.detach(self)
        self._teardown_view()
        self._http_port = 0
        self._ws_port = 0
        self._last_jpeg = None
        self._last_frame_key = None
        if verbose:
            syslog.info(f"WEB: page {self.page_id} stopped")
        self.clients_changed.emit(0)
        self.status_changed.emit()

    def _refresh_session_info(self):
        if self.listener is None:
            return
        canvas = self.scene.canvas_for(self.page_id) if self.page_id else {}
        cw = max(64, int(canvas.get("width") or 1280))
        ch = max(64, int(canvas.get("height") or 720))
        page_query = f"?{urlencode({'page': self.page_id})}" if self.page_id else ""
        widgets = self._view.page_widgets if self._view is not None else (self.scene.widgets_for(self.page_id) if self.page_id else ())
        info = {
            "page_id": self.page_id,
            "http_port": self._http_port,
            "ws_port": self._ws_port,
            "ws_path": "/" + page_query,
            "frame_url": "/frame.jpg" + page_query,
            "input_url": "/api/input" + page_query,
            "canvas_w": cw,
            "canvas_h": ch,
            "fit": normalize_ws_fit_mode(canvas.get("ws_fit_mode")),
            "device_preset": str(canvas.get("ws_device_preset") or "custom"),
            "visible": self.visible,
            "interactive": self.visible and is_interactive_overlay(canvas),
            "page_links": bool(self.page_id) and (bool(canvas.get("custom_module_path")) or any(web_button_target(item) for item in widgets)),
            "design_mode": self._design_mode,
            "pages": self._pages,
            "urls": self.urls,
        }
        components = []
        cache, assets, svg_ids = {}, {}, set()
        legends, lamps = {}, []
        control_art, controls = {}, []
        readouts = []
        now = time.monotonic()
        for item in widgets:
            lamp = (item.get("type") == "gps_button" and item["style"].get("svg_annunciator", True)
                    and annunciator_button_mode(item))
            control = (item.get("style", {}).get("web_svg") and item.get("type") in SVG_CONTROL_TYPES
                       and not annunciator_button_mode(item))
            style = item.get("style", {})
            readout = (item.get("type") in ("segment_display", "sys_stats") and not style.get("segment_bitmask")
                       and (style.get("web_smooth") or style.get("web_whole")))
            if control or lamp or readout or item.get("type") == "svg":
                if not widget_is_live_visible(item):
                    continue
            elif not item.get("visible", True):
                continue
            name = style.get("web_component")
            extra = {}
            if readout:
                value = self._view.bus.value_for(item) if self._view is not None else read_widget_value(item)
            if readout and item["type"] == "sys_stats":
                name = name or "counter"
                svg_ids.add(item["id"])
                rows = value or ()
                extra = dict(counter=len(readouts), smooth=bool(style.get("web_smooth")), whole=bool(style.get("web_whole")),
                             horizontal=style.get("orientation") == "horizontal", opacity=_opacity(style),
                             background=qcolor(style.get("fill"), "#121826").name(),
                             border=qcolor(style.get("border"), "#2c3a52").name(),
                             borderWidth=style.get("border_width", 2), radius=style.get("corner_radius", 8),
                             size=style.get("font_size", 22), captionSize=style.get("caption_font_size", 9),
                             font=style.get("font_family"), captionColor=style.get("caption_font_color"),
                             rows=[(row[2], row[3] if style.get("show_caption", True) else "") for row in rows])
                readouts.append([row[4] if len(row) > 4 else (row[1], "", "", 2) for row in rows])
            elif readout:
                layout = "7" if style.get("segment_layout") == "7" else "14"
                info.setdefault("segment_geometry", {})[layout] = web_segment_geometry(layout == "14")
                name = name or "segment-display"
                svg_ids.add(item["id"])
                extra = dict(readout=len(readouts), layout=layout, count=segment_count(style),
                             decimals=segment_decimals(style), digits=segment_min_digits(style),
                             smooth=bool(style.get("web_smooth")), whole=bool(style.get("web_whole")),
                             color=qcolor(style.get("fill_on"), "#00ff66").name(),
                             background=qcolor(style.get("fill"), "#09100f").name(), opacity=_opacity(style))
                readouts.append(value[:2 * extra["count"] + 1] if isinstance(value, str) else value)
            elif control:
                wid = item["id"]
                art = self._control_art.get(wid)
                if art is None or not art.matches(item):
                    art = WebControl(item)
                control_art[wid] = art
                assets.update(art.assets)
                svg_ids.add(wid)
                name = name or "svg-control"
                extra = dict(control=len(controls), **art.description)
                controls.append((item, art))
            elif lamp:
                wid = item["id"]
                legends[wid] = _lamp_legend(item, self._legends.get(wid))
                _, digest, data = legends[wid]
                assets[digest] = data
                svg_ids.add(wid)
                name = name or "svg-annunciator"
                lens = _annunciator_color(style, False)
                extra = dict(lamp=len(lamps), mode=lamp, bezel=qcolor(style.get("fill"), "#272622").name(),
                             legend_url="/api/widget.svg?" + urlencode({"page": self.page_id, "v": digest}),
                             circular=bool(style.get("annunciator_round")), effect=style.get("annunciator_effect", "classic"),
                             off_color=lens.name(), dim_color=lens.darker(220).name(),
                             flash_hz=normalize_blink(item.get("blink"))["hz"], opacity=_opacity(style))
                side = min(item["w"], item["h"])
                w, h = (side, side) if extra["circular"] else (item["w"], item["h"])
                lens = QtCore.QRectF(0, 0, w - side * .15, h - side * .15)
                extra["windows"] = [rect.getRect() for rect in annunciator_windows(extra["effect"], lens)]
                lamps.append(item)
            elif item.get("type") == "svg":
                path = str(style.get("image_path") or "")
                if not path.lower().endswith(".svg"):
                    continue
                if path not in cache:
                    cache[path] = _web_svg(path, self._svg_cache.get(path), now)
                asset = cache[path][2]
                if not asset:
                    continue
                digest, data = asset
                assets[digest] = data
                svg_ids.add(item["id"])
                name = name or "svg"
                extra = dict(svg_url="/api/widget.svg?" + urlencode({"page": self.page_id, "v": digest}),
                             opacity=style.get("opacity", 1), keep_aspect=style.get("image_keep_aspect", True))
            elif not isinstance(name, str) or not name:
                continue
            elif name.endswith((":shields", ":readings")) or name == "sc-shields-demo":
                shield = not name.endswith(":readings")
                extra.update(smooth=bool(style.get("web_smooth", shield)), whole=bool(style.get("web_whole", shield)))
            rect = {key: item[key] for key in ("x", "y", "w", "h")}
            if lamp and extra["circular"]:
                side = min(rect["w"], rect["h"])
                rect.update(x=rect["x"] + (rect["w"] - side) / 2, y=rect["y"] + (rect["h"] - side) / 2,
                            w=side, h=side)
            if name == "sc-shields-demo":
                info.setdefault("shield_demo", rect)
            components.append(dict(rect, component=name, id=item["id"], label=item.get("label", ""),
                                   rotation=item.get("rotation", 0), z=item.get("z", 0), **extra))
        if self._lamp_holds:
            self._lamp_holds = {wid: hold for wid, hold in self._lamp_holds.items()
                                if wid in legends}
        encoded = json.dumps(readouts, separators=(",", ":")) if readouts else ""
        if encoded != self._readout_states:
            self._readout_states = encoded
            if self._clients:
                self._broadcast_json({"type": "readouts", "states": readouts})
        self._control_art, self._controls = control_art, controls
        self._update_controls(now)
        self._legends, self._lamps = legends, lamps
        self._update_lamps(now)
        self._svg_cache, self._svg_assets = cache, assets
        layer_ids = svg_ids.copy()
        self._layer_groups = []
        if svg_ids:
            # Insert transparent GEX paint layers between native SVGs in designer order.
            by_id = {c["id"]: c for c in components}
            components = []
            above_svg = False
            group = None
            for item in sorted(widgets, key=lambda w: w.get("z", 0)):
                wid = item["id"]
                if wid in svg_ids:
                    above_svg = True
                    group = None
                elif above_svg:
                    if group is None:
                        group = []
                        index = len(self._layer_groups)
                        self._layer_groups.append(group)
                        components.append(dict(layer=index, z=item.get("z", 0), rotation=0))
                    group.append(item)
                    layer_ids.add(wid)
                if wid in by_id:
                    components.append(by_id[wid])
                    group = None
            for layer in components:
                if "layer" in layer:
                    bounds = QtCore.QRect()
                    for item in self._layer_groups[layer["layer"]]:
                        bounds = bounds.united(widget_dirty_rect(item))
                    bounds = bounds.intersected(QtCore.QRect(0, 0, cw, ch))
                    layer.update(x=bounds.x(), y=bounds.y(), w=bounds.width(), h=bounds.height())
        if self._view is not None and layer_ids != self._view.web_layer_ids:
            self._view.web_layer_ids = layer_ids
            self._view._invalidate_static_layer()
        if components:
            info["components"] = components
        for kind in ("js", "css"):
            source = canvas.get("web_" + kind)
            if source:
                from .web_extensions import approved
                if approved(kind, source):
                    info["web_" + kind] = source
        layout = (cw, ch, components, info.get("web_js"), info.get("web_css"))
        if layout != self._web_layout:
            self._web_layout = layout
            self._web_revision += 1
        info["web_revision"] = self._web_revision
        self.session_info = info

    def _teardown_view(self):
        view = self._view
        self._view = None
        self._lamp_holds.clear()
        with self._browser_destinations_lock:
            self._browser_destinations.clear()
        if view is None:
            return
        try:
            view.detach_from_scene()
        except Exception:
            pass
        try:
            gremlin.util.delete_widget(view)
        except Exception:
            pass

    def accept_client(self, sock: QtWebSockets.QWebSocket):
        sock.textMessageReceived.connect(lambda msg, s=sock: self._on_text_message(s, msg))
        sock.disconnected.connect(lambda s=sock: self._on_disconnected(s))
        self._clients.append(sock)
        peer = sock.peerAddress().toString()
        verbose = gremlin.config.Configuration().verbose_mode_overlay
        if verbose:
            syslog.info(f"WEB: client connected from {peer} (n={len(self._clients)})")
        self._send_json(
            sock,
            {
                "type": "hello",
                "page_id": self.page_id,
                "canvas_w": self._view.canvas_size()[0] if self._view else 1280,
                "canvas_h": self._view.canvas_size()[1] if self._view else 720,
                "interactive": is_interactive_overlay(self.scene.canvas_for(self.page_id)),
            },
        )
        self.clients_changed.emit(len(self._clients))
        self.status_changed.emit()
        # Force a fresh frame for the new client.
        self._last_frame_key = None
        self._on_frame_tick(force=True)
        if self._readout_states:
            self._send_json(sock, {"type": "readouts", "states": json.loads(self._readout_states)})

    def _silence_socket(self, sock: QtWebSockets.QWebSocket, *, abort: bool = False) -> None:
        """Close a client without letting it call back into this session."""
        try:
            sock.blockSignals(True)
        except Exception:
            pass
        for signal in (sock.disconnected, sock.textMessageReceived):
            try:
                signal.disconnect()
            except Exception:
                pass
        try:
            if abort:
                sock.abort()
            else:
                sock.close()
            sock.deleteLater()
        except Exception:
            pass

    def _on_disconnected(self, sock: QtWebSockets.QWebSocket):
        if not Shiboken.isValid(self):
            return
        if sock in self._clients:
            self._clients.remove(sock)
        try:
            sock.deleteLater()
        except Exception:
            pass

        verbose = gremlin.config.Configuration().verbose_mode_overlay
        if verbose:
            syslog.info(f"WEB: client disconnected (n={len(self._clients)})")
        if self._view is not None and self._view._touch is not None:
            try:
                self._view._touch.release_gesture_source(("ws", id(sock)))
            except Exception:
                pass
        try:
            self.clients_changed.emit(len(self._clients))
            self.status_changed.emit()
        except RuntimeError:
            return

    def _send_json(self, sock: QtWebSockets.QWebSocket, payload: dict):
        try:
            sock.sendTextMessage(json.dumps(payload, separators=(",", ":")))
        except Exception as err:
            self._last_error = str(err)

    def _broadcast_json(self, payload: dict):
        raw = json.dumps(payload, separators=(",", ":"))
        for sock in list(self._clients):
            try:
                sock.sendTextMessage(raw)
            except Exception:
                pass

    def _broadcast_binary(self, data: bytes):
        ba = QtCore.QByteArray(data)
        for sock in list(self._clients):
            try:
                sock.sendBinaryMessage(ba)
            except Exception:
                pass

    def _on_text_message(self, sock: QtWebSockets.QWebSocket, message: str):
        try:
            payload = json.loads(message)
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        msg_type = str(payload.get("type") or "").casefold()
        if msg_type in ("hello", "ready", "auth"):
            # Open LAN: no PIN gate. Ack ready so the client can start input.
            self._send_json(
                sock,
                {
                    "type": "ready",
                    "interactive": is_interactive_overlay(self.scene.canvas_for(self.page_id)),
                    "fit": normalize_ws_fit_mode(self.scene.canvas_for(self.page_id).get("ws_fit_mode")),
                },
            )
            return
        if msg_type == "input":
            self._handle_input(sock, payload)
            return
        if msg_type == "ping":
            self._send_json(sock, {"type": "pong", "t_server": time.monotonic()})

    def _handle_input(self, sock: QtWebSockets.QWebSocket | None, payload: dict):
        t0 = time.perf_counter()
        view = self._view
        if view is None or not Shiboken.isValid(view) or view._touch is None:
            return
        event = str(payload.get("event") or payload.get("action") or "down").casefold()
        try:
            x = float(payload.get("x"))
            y = float(payload.get("y"))
        except TypeError, ValueError:
            return
        pointer_id = payload.get("pointerId", payload.get("pointer_id", "ws0"))
        client_id = payload.get("clientId")
        source = (
            ("ws", id(sock))
            if sock is not None
            else (
                "http",
                payload.get("_http_input_source"),
                client_id if isinstance(client_id, str) else "",
            )
        )
        pointer = (source, str(pointer_id))
        pos = QtCore.QPointF(x, y)
        handled = False
        pending_page = None
        handling = True

        def navigate(page_id):
            nonlocal pending_page
            page = next((page for page in self._pages if page["id"] == page_id and page_id != self.page_id), None)
            if page is None or view is not self._view:
                return
            if handling:
                pending_page = page_id
                return
            view._touch.release(pointer)
            if sock is not None and sock in self._clients:
                self._send_json(sock, {"type": "switch_page", "page": page})
            elif sock is None and source[2]:
                # HTTP-only clients receive the command with their next frame poll,
                # including commands that run after the input request has returned.
                with self._browser_destinations_lock:
                    self._browser_destinations[source[1:]] = (page_id, time.monotonic() + 10)
                    if len(self._browser_destinations) > 128:
                        self._browser_destinations.pop(next(iter(self._browser_destinations)))

        token = browser_navigation.set(navigate)
        try:
            if event in ("down", "press", "pointerdown"):
                handled = bool(
                    view._touch.press(
                        pointer,
                        pos,
                        pull=payload.get("button") == 2,
                        gesture_source=source,
                    )
                )
            elif event in ("move", "pointermove"):
                handled = bool(view._touch.move(pointer, pos))
            elif event == "wheel":
                steps = payload.get("steps")
                if type(steps) is int and 0 < abs(steps) <= 8 and math.isfinite(x) and math.isfinite(y):
                    handled = view._touch.wheel(pos, steps)
            elif event in ("up", "release", "pointerup"):
                handled = bool(view._touch.release(pointer, pos))
            elif event in ("cancel", "pointercancel"):
                handled = bool(view._touch.release(pointer))
        except Exception as err:
            self._last_error = f"input: {err}"
            syslog.debug(f"WEB: input error: {err}")
            return
        finally:
            browser_navigation.reset(token)
            handling = False
        if handled and self._controls and event not in ("move", "pointermove"):
            self._update_controls(time.monotonic())
        if handled and self._lamps and event not in ("move", "pointermove"):
            self._update_lamps(time.monotonic())
        if pending_page is not None:
            navigate(pending_page)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self._inputs_handled += 1
        self._input_ms_samples.append(elapsed_ms)
        if len(self._input_ms_samples) > INPUT_METRIC_WINDOW:
            self._input_ms_samples = self._input_ms_samples[-INPUT_METRIC_WINDOW:]
        if self._verbose or elapsed_ms >= 15.0:
            syslog.info(f"WEB: input {event} handled={handled} {elapsed_ms:.2f}ms (p50={statistics.median(self._input_ms_samples):.2f})")
        if sock is not None:
            ack = {
                "type": "input_ack",
                "pointerId": pointer_id,
                "t_server": time.monotonic(),
                "t_client": payload.get("t_client"),
                "ms": round(elapsed_ms, 3),
                "ok": handled,
            }
            self._send_json(sock, ack)

    def _update_controls(self, now):
        if not self._controls or self._view is None:
            self._control_states = ""
            return
        states = [art.feedback(item, self._view.bus.paint_value_for(item), now) for item, art in self._controls]
        encoded = json.dumps(states, separators=(",", ":"))
        if self._control_states != encoded:
            self._control_states = encoded
            if self._clients:
                self._broadcast_json({"type": "controls", "states": states})

    def _update_lamps(self, now):
        # Keep live feedback out of web_revision so a press never remounts the panel.
        states = []
        if self._view is not None:
            for item in self._lamps:
                value = self._view.bus.paint_value_for(item)
                down, light = value if isinstance(value, tuple) and len(value) == 2 else (False, bool(value))
                style = item["style"]
                flashing = widget_blink_is_armed(item) and OverlayBlinkTracker().is_active(item, value)
                color = _annunciator_color(style, light, True if flashing else None)
                enabled = widget_is_enabled(item)
                mode = annunciator_button_mode(item)
                flags = int(bool(down) and mode != "indicator") | (2 if light else 0) | (0 if enabled else 4)
                # One hexadecimal digit for depressed, lit, disabled and flashing, then RGB.
                state = format(flags | (8 if flashing else 0), "x") + color.name()[1:]
                wid = item["id"]
                if mode == "momentary" and enabled:
                    # A tap shorter than one HTTP poll must still visibly depress the cover.
                    if down and wid not in self._lamp_holds:
                        self._lamp_holds[wid] = (now + .10, state)
                    elif not down and wid in self._lamp_holds:
                        until, held = self._lamp_holds[wid]
                        if now < until:
                            state = held
                        else:
                            del self._lamp_holds[wid]
                else:
                    self._lamp_holds.pop(wid, None)
                states.append(state)
        current = "".join(states)
        if current != self._lamp_states:
            self._lamp_states = current
            if self._clients:
                self._broadcast_json({"type": "lamps", "states": current})

    def _paint_web_layers(self, dirty):
        images = {}
        for layer in self.session_info.get("components", ()):
            if "layer" not in layer:
                continue
            index = layer["layer"]
            key = str(index)
            items = self._layer_groups[index]
            if key in self._layer_images and dirty is not None and not any(i["id"] in dirty for i in items):
                images[key] = self._layer_images[key]
                continue
            image = QtGui.QImage(max(1, layer["w"]), max(1, layer["h"]), QtGui.QImage.Format_ARGB32_Premultiplied)
            image.fill(QtCore.Qt.transparent)
            with QtGui.QPainter(image) as painter:
                painter.translate(-layer["x"], -layer["y"])
                self._view._paint_live_bodies(painter, items, draw_shadow=True)
            buffer = QtCore.QBuffer()
            buffer.open(QtCore.QIODevice.WriteOnly)
            if not image.save(buffer, "PNG"):
                raise RuntimeError("Could not encode overlay layer")
            self._layer_seq += 1
            images[key] = (self._layer_seq, bytes(buffer.data()))
        self._layer_images = images

    def _on_frame_tick(self, force: bool = False):
        # Always encode while the LAN server is up so /frame.jpg works without a WS client.
        if not self._running:
            return
        view = self._view
        if view is None or not Shiboken.isValid(view):
            return
        frame_interval = NEEDLE_FRAME_MS if view.bus.gauges_animating(item["id"] for item in view.page_widgets) else int(1000.0 / FRAME_CAP_FPS)
        if self._frame_timer.interval() != frame_interval:
            self._frame_timer.setInterval(frame_interval)
        self._refresh_session_info()
        dirty = getattr(view, "_dirty_body_ids", None)
        if not force and self._last_jpeg is not None and dirty is not None and len(dirty) == 0:
            return
        t0 = time.perf_counter()
        try:
            self._paint_web_layers(None if force else dirty)
            # Foreground controls can change while the entire JPEG stays static.
            if not force and self._last_jpeg is not None and dirty and dirty <= view.web_layer_ids:
                view._dirty_body_ids = set()
                if self._clients:
                    self._broadcast_json({"type": "frame", "layers": [v for v, _ in self._layer_images.values()]})
                return
            frame = view._ensure_frame_pm()
        except Exception as err:
            self._last_error = f"frame: {err}"
            syslog.warning(f"WEB: frame encode failed: {err}")
            return
        if frame is None or frame.isNull():
            self._last_error = "frame: empty pixmap"
            return
        image = frame.toImage()
        if image.isNull():
            return
        # JPEG has no alpha. Composite any transparent regions onto the page background.
        canvas = self.scene.canvas_for(self.page_id)
        background = canvas_fill_color(canvas)
        flat = QtGui.QImage(image.size(), QtGui.QImage.Format.Format_RGB32)
        flat.fill(background.rgb())
        painter = QtGui.QPainter(flat)
        try:
            painter.setCompositionMode(QtGui.QPainter.CompositionMode_SourceOver)
            painter.drawImage(0, 0, image)
        finally:
            if painter.isActive():
                painter.end()
        image = flat.convertToFormat(QtGui.QImage.Format.Format_RGB888)
        buffer = QtCore.QBuffer()
        buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        ok = image.save(buffer, "JPG", JPEG_QUALITY)
        buffer.close()
        if not ok:
            self._last_error = "frame: JPEG encode failed"
            return
        jpeg = bytes(buffer.data())
        if not jpeg:
            return
        encode_ms = (time.perf_counter() - t0) * 1000.0
        self._encode_ms_samples.append(encode_ms)
        if len(self._encode_ms_samples) > INPUT_METRIC_WINDOW:
            self._encode_ms_samples = self._encode_ms_samples[-INPUT_METRIC_WINDOW:]
        self._frame_seq += 1
        self._frames_sent += 1
        with self._jpeg_lock:
            self._last_jpeg = jpeg
        if self._clients:
            meta = {
                "type": "frame",
                "seq": self._frame_seq,
                "layers": [v for v, _ in self._layer_images.values()],
                "w": frame.width(),
                "h": frame.height(),
                "t_encode_ms": round(encode_ms, 3),
                "bytes": len(jpeg),
            }
            self._broadcast_json(meta)
            self._broadcast_binary(jpeg)
        if self._verbose and self._frames_sent % 60 == 0:
            snap = self.metrics_snapshot()
            syslog.info(f"WEB: metrics clients={snap['clients']} encode_p50={snap['encode_ms_p50']} input_p95={snap['input_ms_p95']}")


# Silence unused mimetypes import warning by ensuring common types are registered.
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/manifest+json", ".webmanifest")
