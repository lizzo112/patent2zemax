# Build with: .venv\Scripts\python.exe -m PyInstaller Patent2Zemax.spec --noconfirm
from pathlib import Path
import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_data_files, copy_metadata

base = Path(SPECPATH)
# Do not collect Poppler/other tools' ICU DLLs from the developer shell's PATH.
# Qt 6.11 uses the Windows ICU API; unrelated builds export versioned symbols.
site = Path(sys.prefix)/'Lib'/'site-packages'
windows = Path(os.environ.get('WINDIR', 'C:/Windows'))
os.environ['PATH'] = os.pathsep.join(map(str, [site/'PySide6', site/'shiboken6',
    Path(sys.prefix)/'Scripts', Path(sys.base_prefix), windows/'System32', windows]))
ocr_data, ocr_bins, ocr_hidden = collect_all('rapidocr_onnxruntime')
datas = ocr_data + collect_data_files('pythonnet')
datas += [(str(base/'examples'), 'examples'), (str(base/'patent2zemax'/'assets'), 'patent2zemax/assets')]
for package in ['PySide6','shiboken6','pyinstaller','rapidocr_onnxruntime','onnxruntime','pythonnet','pdfplumber','pydantic']:
    datas += copy_metadata(package)
a = Analysis([str(base/'patent2zemax'/'desktop_entry.py')], pathex=[str(base)],
             binaries=ocr_bins, datas=datas,
             hiddenimports=ocr_hidden+['clr','pythonnet'],
             excludes=['tkinter','pytest','PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets','PySide6.QtQml','PySide6.QtQuick'],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Patent2Zemax',
          debug=False, strip=False, upx=False, console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Patent2Zemax')
