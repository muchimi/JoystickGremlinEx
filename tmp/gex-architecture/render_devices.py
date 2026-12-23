import os,sys,zipfile
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from unittest.mock import patch
from PySide6 import QtCore,QtWidgets,QtGui
import gremlin.base_profile
from gremlin.bitfocus import Bitfocus,Designer,Page,Button,bitfocus_module
from gremlin.config import Configuration
doc=Path("docs")
example=doc/"examples/bitfocus_panel_feedback.py"
assets=Path("tmp/gex-architecture/gear-art")
assets.mkdir(exist_ok=True)
app=QtWidgets.QApplication([])
app.setStyle("Fusion")
images={}
with zipfile.ZipFile(assets/"gear.zip","w",zipfile.ZIP_DEFLATED) as bundle:
    for key,color,caption in [("up","#69c8ff","UP"),("moving","#ffc04c","MOVING"),("down","#64ebad","DOWN"),("unknown","#a6b3c6","NO DATA")]:
        f=assets/(key+".svg")
        mark={"up":"M48 58 L72 34 L96 58","down":"M48 37 L72 61 L96 37","moving":"M46 42 L72 22 L98 42 M46 55 L72 75 L98 55","unknown":"M55 38 Q55 20 72 20 Q99 20 86 42 L72 55 M72 68 V69"}[key]
        f.write_text(f'''<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144" viewBox="0 0 144 144">
<rect x="4" y="4" width="136" height="136" rx="16" fill="#101e2c" stroke="{color}" stroke-width="5"/>
<path d="{mark}" stroke="{color}" stroke-linecap="round" stroke-linejoin="round" stroke-width="8" fill="none"/>
<g text-anchor="middle" font-family="Arial" font-weight="bold"><text x="72" y="99" font-size="17" fill="#e8f4ff">GEAR</text>
<text x="72" y="125" font-size="23" fill="{color}">{caption}</text></g></svg>''',encoding="utf8")
        bundle.write(f,f.name)
        images[key]=str(f)
with patch.object(Configuration(),"_data",{}),patch.object(Configuration(),"save"),patch("gremlin.bitfocus.saved_companion_token",return_value=""),patch.dict(os.environ,{"GEX_COMPANION_TOKEN":""}):
    manager=Bitfocus()
    gear=Button(callback="gear_image",command="/gear_toggle",feedback="/star-citizen/gear",state_images=images)
    speed=Button(mode="Readout",label="{value}",span=3,decimals=0,feedback="/star-citizen/vehicle/flight/instruments/speed",callback="speed_kmh")
    page=Page("GEX Flight","Stream Deck",connection="osc",buttons={"0,0":gear,"0,1":speed,"0,4":Button(label="km/h",size=30)})
    page.number,page.identity,page.group=12,"flight","deck"
    manager.pages=[page]
    manager.module_path,_=bitfocus_module.approve(example)
    from gremlin import bitfocus_package

    d=Designer(manager)
    d.module_file.setText(r"C:\GEX\bitfocus_panel_feedback.py")
    records=[("deck","Stream Deck","Co Pilot","sd"),("group2","Stream Deck XL","Pilot","xl"),("group3","Loupedeck Live","Instruments","ld")]
    d.settings.records=records
    d.settings._populate({uid:(alias,model,name) for (group,model,name,uid),alias in zip(records,["SD","SDXL","LD"])})
    d.settings.models.setCurrentText("Stream Deck XL")
    d.settings.banner.setChecked(True)
    d._populate_devices([("deck","Stream Deck","SD")],{"osc":{"label":"osc","enabled":True,"moduleId":"generic-osc"}})
    d._select_device()
    d._pick("0,0")
    d.sample.setEditText("down")
    d.resize(1190,940)
    d.setAttribute(QtCore.Qt.WA_DontShowOnScreen)
    d.show()
    app.processEvents()
    d.grab().save(str(doc/"assets/bitfocus-callback-editor.png"))
    canvas=QtGui.QImage(4*160,160,QtGui.QImage.Format_RGB32)
    canvas.fill(QtGui.QColor("#10151e"))
    painter=QtGui.QPainter(canvas)
    for i,key in enumerate(images):
        painter.drawImage(8+160*i,8,gear.render(key))
    painter.end()
    canvas.save(str(doc/"assets/bitfocus-gear-states.png"))
    d.settings.setAttribute(QtCore.Qt.WA_DontShowOnScreen)
    d.settings.show()
    app.processEvents()
    d.settings.grab().save(str(doc/"assets/bitfocus-device-settings.png"))
    d.settings.close()
    d.close()
    d.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    app.processEvents()
