"""Portable browser source, approved by content on the local GEX installation."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from PySide6 import QtWidgets

from gremlin.config import Configuration

LIMIT = 256 * 1024
TRUSTED = "overlay_trusted_web_sources"


@lru_cache(maxsize=32)
def _digest(kind, source):
    return sha256((kind + "\0" + source).encode("utf-8")).hexdigest()


@lru_cache(maxsize=2)
def _bundled_source(kind):
    # Only the exact source shipped with the application is trusted automatically.
    if kind not in ("js", "css"):
        return None
    try:
        return (Path(__file__).parent / "web" / f"sc-cockpit.{kind}").read_text(encoding="utf-8")
    except OSError:
        return None


def approved(kind, source):
    if not isinstance(source, str) or not source or len(source) > LIMIT:
        return False
    return source == _bundled_source(kind) or _digest(kind, source) in (Configuration()._get_data(TRUSTED, []) or [])


def approve(kind, source):
    config = Configuration()
    keys = config._get_data(TRUSTED, []) or []
    if source and not approved(kind, source):
        config._set_data(TRUSTED, [*keys, _digest(kind, source)])


def edit_source(parent, kind, source):
    title = "JavaScript" if kind == "js" else "CSS"
    dialog = QtWidgets.QDialog(parent)
    dialog.setWindowTitle(f"Web page · {title}")
    dialog.resize(760, 540)
    layout = QtWidgets.QVBoxLayout(dialog)
    note = QtWidgets.QLabel(
        "Load a file or edit the embedded copy. Apply only trusted code. It runs in browsers opening this page "
        "and can access GEX web services. Imported code stays inactive until approved on this PC."
    )
    note.setWordWrap(True)
    layout.addWidget(note)
    editor = QtWidgets.QPlainTextEdit()
    editor.setPlainText(source)
    editor.setPlaceholderText("window.gexOverlay.components" if kind == "js" else "#gex-components { }")
    layout.addWidget(editor)
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
    role = QtWidgets.QDialogButtonBox.ButtonRole
    load = buttons.addButton("Load file…", role.ActionRole)
    save = buttons.addButton("Save file…", role.ActionRole)
    apply = buttons.addButton("Trust and apply", role.AcceptRole)
    buttons.addButton("Clear", role.ActionRole).clicked.connect(editor.clear)
    buttons.rejected.connect(dialog.reject)

    def transfer(write):
        choose = QtWidgets.QFileDialog.getSaveFileName if write else QtWidgets.QFileDialog.getOpenFileName
        path, _ = choose(dialog, title, "", f"{title} (*.{kind})")
        if not path:
            return
        try:
            if write:
                Path(path).write_text(editor.toPlainText(), encoding="utf-8")
            else:
                if Path(path).stat().st_size > LIMIT:
                    raise ValueError("Choose a file of at most 256 KiB.")
                editor.setPlainText(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            QtWidgets.QMessageBox.warning(dialog, title, str(error))

    def accept():
        if len(editor.toPlainText().encode("utf-8")) > LIMIT:
            QtWidgets.QMessageBox.warning(dialog, title, "Page code must be at most 256 KiB.")
            return
        dialog.accept()

    load.clicked.connect(lambda: transfer(False))
    save.clicked.connect(lambda: transfer(True))
    apply.clicked.connect(accept)
    layout.addWidget(buttons)
    if dialog.exec():
        result = editor.toPlainText()
        approve(kind, result)
        return result
