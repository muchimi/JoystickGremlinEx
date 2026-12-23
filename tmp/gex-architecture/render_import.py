from pathlib import Path
import sys
sys.path.insert(0,str(Path.cwd()))
from unittest.mock import patch
from PySide6 import QtWidgets,QtCore
import gremlin.base_profile
from gremlin.bitfocus import Bitfocus,Designer,bitfocus_package
app=QtWidgets.QApplication([])
app.setStyle("Fusion")
with patch("gremlin.bitfocus.saved_companion_token",return_value=""), patch("gremlin.bitfocus.device_aliases",return_value={}):
    editor=Designer(Bitfocus())
    editor._populate_devices([("deck","Stream Deck XL","SDXL"),("aux","Stream Deck XL","AUX"),("ld","Loupedeck Live","LD")],{})
    pages,files=bitfocus_package.read_package(Path("plugins/starcitizen/panels/SC Stream Deck XL.gexbitfocus"))
    def capture():
        dialog=QtWidgets.QApplication.activeModalWidget()
        tree=dialog.findChild(QtWidgets.QTreeWidget)
        tree.itemWidget(tree.topLevelItem(1),2).setCurrentIndex(1)
        tree.clearFocus()
        dialog.grab().save("docs/assets/bitfocus-import-devices.png")
        dialog.reject()
    original=QtWidgets.QDialog.exec
    def hidden(dialog):
        dialog.setAttribute(QtCore.Qt.WA_DontShowOnScreen)
        QtCore.QTimer.singleShot(50,capture)
        return original(dialog)
    with patch.object(QtWidgets.QDialog,"exec",hidden):
        editor._choose_panels(pages,bitfocus_package.MODULE in files)
    editor.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
