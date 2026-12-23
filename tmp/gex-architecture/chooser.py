import json,threading,os
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from PySide6 import QtCore,QtWidgets,QtWebEngineWidgets
pages=json.loads(Path("examples/Overlay Demo Profile/Overlay Demo.json").read_text(encoding="utf8"))["obs_overlay"]["pages"]
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):super().__init__(*a,directory="gremlin/ui/obs_overlay/web",**kw)
    def do_GET(self):
        if self.path.startswith("/api/session"):
            data=json.dumps(dict(visible=False,design_mode=True,pages=[dict(name=p["name"],page_id=p["id"],visible=i==0) for i,p in enumerate(pages)])).encode()
            mime="application/json"
        elif self.path=="/made-with-gex.png":
            data=Path("docs/assets/made-with-gex.png").read_bytes()
            mime="image/png"
        else:return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type",mime)
        self.end_headers()
        self.wfile.write(data)
server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
app=QtWidgets.QApplication([])
view=QtWebEngineWidgets.QWebEngineView()
view.setAttribute(QtCore.Qt.WA_DontShowOnScreen)
view.resize(1160,740)
view.show()
def capture():
    view.grab().save("docs/assets/web-panel-index.png")
    app.quit()
view.loadFinished.connect(lambda ok:QtCore.QTimer.singleShot(1200,capture))
view.load(QtCore.QUrl("http://127.0.0.1:%s/"%server.server_port))
QtCore.QTimer.singleShot(9000,app.quit)
app.exec()
server.shutdown()
