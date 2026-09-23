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
        from PySide6.QtCore import QSize, QEventLoop, QTimer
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
            extraction=extract_pdf(sample,[8,9,10],True,lambda _:None)
            result['extracted_candidates']=len(extraction['prescriptions'])
            if not result['extracted_candidates']: raise RuntimeError('Packaged PDF extraction found no prescription')
            extracted=Prescription.model_validate(extraction['prescriptions'][0])
            assert [s.coefficients for s in extracted.surfaces]==[s.coefficients for s in p.surfaces]
            result['cn112859299a_coefficients_verified']=True
        window.tabs.setCurrentWidget(window.surface_tab); app.processEvents()
        window.grab().save(str(destination/'desktop.png'))
        target_patent = next(iter((ROOT/'专利').rglob('CN218848437U.pdf')), None)
        if target_patent:
            from .desktop_service import extract_pdf
            extraction = extract_pdf(target_patent, list(range(6,15)), True, lambda _: None)
            prescriptions = [Prescription.model_validate(p) for p in extraction['prescriptions']]
            assert len(prescriptions) == 3
            result['cn218848437u'] = []
            for p in prescriptions:
                window.set_prescriptions([p])
                assert window.collect() == p
                assert len(p.surfaces) == 10
                assert sum(len(s.coefficients) for s in p.surfaces) == 30
                assert [w.value for w in p.system.wavelengths] == [.436,.486,.546,.588,.656,.850]
                assert p.system.primary_wave == 4
                assert sum(s.material.mode == 'model' for s in p.surfaces) == 5
                window.review_check.setChecked(True); window.assumptions_check.setChecked(True)
                assert window.validate_current() is not None
                result['cn218848437u'].append({'embodiment':p.embodiment,'surfaces':10,'coefficients':30,'waves':6})
            window.open_pdf(target_patent); window.page.setValue(14); app.processEvents()
            for index, name in [(0,'system'),(2,'materials'),(3,'aspheres')]:
                window.tabs.setCurrentIndex(index)
                # Let PDF tiles render and Qt dispose of widgets from the previous example.
                loop = QEventLoop(); QTimer.singleShot(300, loop.quit); loop.exec()
                window.grab().save(str(destination/f'cn218848437u-{name}.png'))
        # Exercise the actual bundled OCR/model dependencies on a different layout.
        us_patent = next(iter((ROOT/'专利').rglob('US7423819.pdf')), None)
        if us_patent:
            from .desktop_service import extract_pdf
            extraction = extract_pdf(us_patent, [13,14,15,16,17], True, lambda _: None)
            prescriptions = [Prescription.model_validate(p) for p in extraction['prescriptions']]
            assert [len(p.surfaces) for p in prescriptions] == [25,27]
            assert [sum(len(s.coefficients) for s in p.surfaces) for p in prescriptions] == [8,20]
            assert all([w.value for w in p.system.wavelengths] == [.44,.46,.55,.62,.64] for p in prescriptions)
            assert all(p.system.primary_wave == 3 for p in prescriptions)
            assert [[f.y for f in p.system.fields] for p in prescriptions] == [[0,6,9.691],[0,1.5,3,4.5,6,8,9.691]]
            assert all(not p.source_conflicts for p in prescriptions)
            for p in prescriptions:
                window.set_prescriptions([p])
                assert window.collect() == p
                from .import_plan import prepare_import
                from .import_dialog import ImportDialog
                plan = prepare_import(p, window.glasses)
                assert plan.report.ready and plan.requires_confirmation
                assert 'aperture' in plan.skipped
                dialog = ImportDialog(p, window.glasses, window)
                dialog.show(); app.processEvents()
                dialog.grab().save(str(destination/'us7423819-import-confirmation.png'))
                dialog.accept()
                assert dialog.result() == 1
                assert not p.review_complete and p.system.aperture_type is None
                dialog.deleteLater()
            result['us7423819'] = {'surfaces':[25,27], 'coefficients':[8,20], 'reference_wave':.55,'waves':5,'fields':[3,7]}
            result['us7423819']['import_ready_with_confirmation'] = True
            window.open_pdf(us_patent); window.page.setValue(10); app.processEvents()
            window.tabs.setCurrentIndex(0); app.processEvents()
            window.grab().save(str(destination/'us7423819-system.png'))
            window.tabs.setCurrentIndex(3); app.processEvents()
            window.grab().save(str(destination/'us7423819-aspheres.png'))
        fno_patent = next(iter((ROOT/'专利').rglob('US20130063829A1.pdf')), None)
        if fno_patent:
            from .desktop_service import extract_pdf
            from .ray_aiming import ray_aiming_settings
            extraction = extract_pdf(fno_patent, [13,14,15], True, lambda _: None)
            prescriptions = [Prescription.model_validate(p) for p in extraction['prescriptions']]
            assert [len(p.surfaces) for p in prescriptions] == [13,13]
            assert [p.system.aperture_value for p in prescriptions] == [1.85,1.83]
            assert all(p.system.aperture_type=='image_fno' for p in prescriptions)
            result['us20130063829a1'] = {'fno':[1.85,1.83], 'surfaces':[13,13],
                'ray_aiming':[ray_aiming_settings(p) for p in prescriptions]}
            for p in prescriptions:
                window.set_prescriptions([p]); assert window.collect() == p
            window.open_pdf(fno_patent); window.page.setValue(14)
            window.tabs.setCurrentIndex(0); app.processEvents()
            window.grab().save(str(destination/'us20130063829a1-system.png'))
        curvature_patent=next(iter((ROOT/'专利').rglob('US3489488.pdf')),None)
        if curvature_patent:
            from .desktop_service import extract_pdf
            from .import_plan import prepare_import
            extraction=extract_pdf(curvature_patent,None,True,lambda _:None)
            prescriptions=[Prescription.model_validate(p) for p in extraction['prescriptions']]
            assert len(prescriptions)==2 and all(len(p.surfaces)==11 for p in prescriptions)
            assert [p.system.aperture_value for p in prescriptions]==[4,4]
            assert [p.system.targets['full_fov'] for p in prescriptions]==[20,30]
            assert all(prepare_import(p,window.glasses).report.ready for p in prescriptions)
            for p in prescriptions:
                window.set_prescriptions([p]);assert window.collect()==p
            window.open_pdf(curvature_patent);window.page.setValue(3)
            window.tabs.setCurrentWidget(window.surface_tab);app.processEvents()
            window.grab().save(str(destination/'us3489488-surfaces.png'))
            result['us3489488']={'surfaces':[11,11],'fno':[4,4],'full_fov':[20,30],'import_ready':True}
        window.dirty=False; window.close(); app.processEvents()
        result['passed']=True; code=0
    except Exception:
        result.update(passed=False,error=traceback.format_exc()); code=1
    (destination/'smoke.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return code
