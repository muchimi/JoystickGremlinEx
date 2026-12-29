"""Exercise the real panel client in Qt WebEngine across frame outages."""

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from PySide6 import QtCore, QtGui, QtWidgets
try:
    from PySide6.QtWebEngineCore import QWebEnginePage
except ImportError:
    QWebEnginePage = None


WEB = Path(__file__).resolve().parents[1] / "gremlin/ui/obs_overlay/web"


@unittest.skipIf(QWebEnginePage is None, "Qt WebEngine is required for browser tests")
class PanelReconnectTest(unittest.TestCase):
    def test_recovery_replaces_document_once(self):
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        buffer = QtCore.QBuffer()
        buffer.open(QtCore.QIODevice.WriteOnly)
        image = QtGui.QImage(32, 32, QtGui.QImage.Format_RGB32)
        image.fill(0)
        self.assertTrue(image.save(buffer, "JPEG"))
        frame = bytes(buffer.data())
        online = threading.Event()
        online.set()
        documents = []
        missed_frames = []
        session = json.dumps({
            "page_id": "demo", "visible": True, "pages": [
                {"id": "demo", "name": "Demo"},
                {"id": "mount:/cockpit/", "name": "Cockpit", "href": "/cockpit/"},
            ],
            "web_js": """setTimeout(() => {
                document.body.append(document.createElement("header"), document.createElement("footer"));
            }, 25);
            window.gexOverlay.signal.addEventListener("abort", () => setTimeout(() => {
                document.body.append(document.createElement("header"), document.createElement("footer"));
                window.lateCallbackRan = true;
            }, 25));""",
        }).encode()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = urlsplit(self.path).path
                status = 200
                if path == "/":
                    documents.append(self.path)
                    body, mime = (WEB / "index.html").read_bytes(), "text/html"
                elif path == "/host":
                    body, mime = b"""<script>
                        window.onmessage = event => window.destination = event.data.gexPage;
                    </script><iframe src="/?page=demo&embedded=1"></iframe>""", "text/html"
                elif path in ("/styles.css", "/branding.css"):
                    body, mime = (WEB / path[1:]).read_bytes(), "text/css"
                elif path in ("/app.js", "/readouts.js"):
                    body, mime = (WEB / path[1:]).read_bytes(), "text/javascript"
                    if path == "/readouts.js":
                        # Measure the shell before app.js gets a chance to run.
                        body += b"""\nwindow.initialControls = [...document.querySelectorAll(
                            '#toolbar, .gex-watermark')].filter(el => el.getClientRects().length).length;"""
                elif path == "/api/session":
                    body, mime = session, "application/json"
                elif path == "/frame.jpg" and online.is_set():
                    body, mime = frame, "image/jpeg"
                else:
                    if path == "/frame.jpg":
                        missed_frames.append(self.path)
                        status = 503
                    else:
                        status = 404
                    body, mime = b"", "text/plain"
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        page = QWebEnginePage()
        page.setVisible(True)
        address = f"http://127.0.0.1:{server.server_port}/?page=demo&schema=test#panel"
        page.load(QtCore.QUrl(address))

        def wait_for(expression):
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                results = []
                page.runJavaScript(expression, results.append)
                while not results and time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(0.005)
                if results and results[0]:
                    return
                time.sleep(0.02)
            self.fail(f"Timed out waiting for {expression}, requests {documents}")

        mounted = """window.gexOverlay !== undefined &&
            document.querySelectorAll("header").length === 1 &&
            document.querySelectorAll("footer").length === 1"""
        wait_for(mounted)
        wait_for("window.initialControls === 2")
        # Live page scripts can refresh their shell without a new document.
        page.runJavaScript("""for (let i = 1; i <= 3; ++i) {
            const header = document.createElement("header");
            const footer = document.createElement("footer");
            header.textContent = footer.textContent = String(i);
            document.body.prepend(header);
            document.body.append(footer);
        }""")
        wait_for(mounted + """ && document.querySelector('header').textContent === '3'
            && document.querySelector('footer').textContent === '3'""")
        for count in (1, 2):
            missed_frames.clear()
            online.clear()
            wait_for("document.getElementById('offline')?.hidden === false")
            wait_for("window.lateCallbackRan && !document.querySelector('header, footer')")
            # The session is already reachable. A retry with no frame must
            # leave the offline screen in place without reloading the tab.
            deadline = time.monotonic() + 6
            while len(missed_frames) < 2 and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.01)
            self.assertGreaterEqual(len(missed_frames), 2)
            self.assertEqual(len(documents), count)
            online.set()
            wait_for(mounted)
            self.assertEqual(len(documents), count + 1)
            self.assertEqual(page.url().toString(), address)

        for count in (4, 5):
            page.runJavaScript("window.reloading = true; location.reload()")
            wait_for("!window.reloading && " + mounted)
            self.assertEqual(len(documents), count)
            self.assertEqual(page.url().toString(), address)

        page.load(QtCore.QUrl(f"http://127.0.0.1:{server.server_port}/host"))
        wait_for("window.frames[0]?.initialControls === 0 && !!window.frames[0].gexOverlay")
        page.runJavaScript("window.frames[0].location.href = '/?embedded=1&index=1'")
        wait_for("window.frames[0]?.document.querySelectorAll('#chooser-pages button').length === 2")
        page.runJavaScript("window.frames[0].document.querySelectorAll('#chooser-pages button')[1].click()")
        wait_for("window.destination === 'mount:/cockpit/'")
