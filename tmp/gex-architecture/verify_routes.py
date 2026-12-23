import json,threading,os
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from PySide6 import QtCore,QtWidgets,QtWebEngineWidgets
import sys
sys.path.insert(0,str(Path.cwd()))
from gremlin import shared_state
from gremlin.ui.obs_overlay.model import WEB_COMPONENTS
components=[dict(id=k,component=c,x=0,y=0,w=size[0],h=size[1],z=i,rotation=0) for i,(k,(title,c,size,icon)) in enumerate(WEB_COMPONENTS.items())]
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):super().__init__(*a,directory="gremlin/ui/obs_overlay/web",**kw)
    def do_GET(self):
        if self.path.startswith("/api/session"):
            data=json.dumps(dict(visible=True,design_mode=True,components=components,canvas_w=1024,canvas_h=640,pages=[dict(name="Star Citizen Cockpit",href="/cockpit/")])).encode()
            mime="application/json"
        elif self.path.startswith("/cockpit/"):
            data=b"<!doctype html><title>Component routing test</title>"
            mime="text/html"
        elif self.path.startswith("/frame.jpg"):
            data=Path("docs/assets/sc-flight-limits.png").read_bytes()
            mime="image/png"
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
results=[]
def done(data):
    print(data)
    results.append(data)
    app.quit()
def capture():
    view.page().runJavaScript("""JSON.stringify(window.gexOverlay.components.map(x=>x.element.querySelector('iframe')?.getAttribute('src') || x.element.textContent))""",0,done)
view.loadFinished.connect(lambda ok:QtCore.QTimer.singleShot(1200,capture))
view.load(QtCore.QUrl("http://127.0.0.1:%s/"%server.server_port))
QtCore.QTimer.singleShot(9000,app.quit)
app.exec()
server.shutdown()

values=json.loads(results[0])
assert len(values)==16 and ':' in values[0] and values[1]=='/sc-shields-demo.html'
from urllib.parse import urlsplit,parse_qs
for href,spec in zip(values[2:],components[2:],strict=True):
    u=urlsplit(href)
    assert u.path=="/cockpit/" and spec["component"]=="sc:"+u.fragment+":"+parse_qs(u.query)["component"][0]
print("All 14 Star Citizen component routes verified")
