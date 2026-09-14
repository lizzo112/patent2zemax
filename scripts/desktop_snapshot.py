"""Render our own native UI for layout QA; no interaction with other apps."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFontDatabase
from patent2zemax.desktop import Window, apply_theme
from patent2zemax.config import ROOT

app=QApplication([]); apply_theme(app)
QFontDatabase.addApplicationFont(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'msyh.ttc'))
w=Window(); w.resize(1480,940); w.show()
w.load_example('cn112859299a-embodiment1-reviewed.json')
w.tabs.setCurrentWidget(w.surface_tab)
def capture():
    dest=ROOT/'output'/'desktop-preview.png'; dest.parent.mkdir(parents=True,exist_ok=True)
    w.grab().save(str(dest))
    print(dest)
    app.quit()
QTimer.singleShot(1500,capture)
app.exec()
