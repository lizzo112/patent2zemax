"""Packaged-runtime smoke test; only runs with the explicit --self-test flag."""
import json
import os
from pathlib import Path
import traceback


def run(destination: Path):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    destination.mkdir(parents=True,exist_ok=True)
    result={}
    try:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QFontDatabase
        from PySide6.QtCore import QSize
        from .desktop import Window, apply_theme
        from .config import ROOT, resource_path
        from .models import Prescription
        app=QApplication([]); apply_theme(app)
        QFontDatabase.addApplicationFont(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'msyh.ttc'))
        window=Window(); window.show(); app.processEvents()
        p=Prescription.model_validate_json(resource_path('examples/cn112859299a-embodiment1-reviewed.json').read_text(encoding='utf-8'))
        window.set_prescriptions([p])
        assert window.collect() == p
        assert window.validate_current() is not None
        result.update(native_ui=True,validation_ready=window.ready,surfaces=len(p.surfaces),glass_count=len(window.glasses))
        # This is our own Qt widget rendering, not a capture of other programs.
        sample=next(iter((ROOT/'专利').rglob('CN112859299A.pdf')),None)
        if sample:
            window.open_pdf(sample); app.processEvents()
            window.page.setValue(9); app.processEvents()
            result['pdf_pages']=window.pdf_document.pageCount()
            page=window.pdf_document.render(8,QSize(1050,1500))
            if page.isNull(): raise RuntimeError('Qt PDF rendering failed')
            preview=destination/'pdf-render.png'; page.save(str(preview))
            from .ocr import recognize
            ocr=recognize(preview)
            if not ocr['text'].strip(): raise RuntimeError('Packaged OCR returned no text')
            result['ocr_regions']=len(ocr['lines'])
            from .desktop_service import extract_pdf
            extraction=extract_pdf(sample,[9,10],False,lambda _:None)
            result['extracted_candidates']=len(extraction['prescriptions'])
            if not result['extracted_candidates']: raise RuntimeError('Packaged PDF extraction found no prescription')
        window.tabs.setCurrentWidget(window.surface_tab); app.processEvents()
        window.grab().save(str(destination/'desktop.png'))
        window.dirty=False; window.close(); app.processEvents()
        result['passed']=True; code=0
    except Exception:
        result.update(passed=False,error=traceback.format_exc()); code=1
    (destination/'smoke.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return code
