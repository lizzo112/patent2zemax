"""Exercise the actual native widgets without opening a user-facing window."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')

import pytest
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication, QLineEdit, QFileDialog
from PySide6.QtCore import Qt, QEventLoop, QTimer
from PySide6.QtTest import QTest

from patent2zemax.desktop import Window, STYLE, apply_theme
from patent2zemax.models import Prescription
from patent2zemax.config import resource_path, ROOT
from patent2zemax.validation import validate
from patent2zemax.catalogs import Glass


@pytest.fixture(scope='module')
def app():
    application = QApplication.instance() or QApplication([])
    apply_theme(application)
    return application


@pytest.fixture
def window(app):
    w = Window()
    # Unit tests use an explicit catalog fixture, independent of Zemax installation.
    w.glasses = [Glass('N-BK7','SCHOTT',1.5168,64.17,'fixture/SCHOTT.agf')]
    w.errors=[]
    w.error=lambda message: w.errors.append(message)
    yield w
    w.dirty=False; w.json_pending=False
    w.close(); w.deleteLater(); app.processEvents()


def load(w, name='demo.json'):
    p = Prescription.model_validate_json(resource_path('examples/'+name).read_text(encoding='utf-8'))
    w.set_prescriptions([p]); return p


def test_native_table_roundtrip_preserves_all_optical_fields(window):
    for name in ['demo.json','cn112859299a-embodiment1-reviewed.json']:
        p=load(window,name)
        assert window.collect() == p
        assert window.validate_current() == p
        assert window.export_btn.isEnabled()


def test_cn218848437u_defaults_and_sources_survive_desktop_roundtrip(window):
    import json
    from pathlib import Path
    from patent2zemax.parser import parse_document
    fixture = Path(__file__).parent/'fixtures/cn218848437u-extracted.json'
    for p in parse_document(json.loads(fixture.read_text(encoding='utf-8'))):
        window.set_prescriptions([p])
        assert window.collect() == p
        assert '建模默认' in window.system_source_labels['object_distance'].text()
        assert '原文识别' in window.system_source_labels['aperture_value'].text()
        assert window.waves.rowCount() == 6
        assert window.cell(window.materials,0,1) == 'model'
        assert window.cell(window.aspheres,0,8)  # A12 from a continuation for examples 2/3
        window.review_check.setChecked(True)
        window.assumptions_check.setChecked(True)
        assert window.validate_current() is not None
        assert window.export_btn.isEnabled()
        window.system_widgets['object_distance'].setText('300')
        edited = window.collect()
        assert edited.system.object_distance == 300
        assert edited.system.sources['object_distance'].origin == 'manual'


def test_export_shows_optical_failure_separately_from_write_success(window, tmp_path, monkeypatch):
    load(window)
    monkeypatch.setattr(QFileDialog, 'getExistingDirectory', lambda *args: str(tmp_path))
    result = dict(output_directory=str(tmp_path), write_verified=True, optical_checks={'ray_trace_passed':False})
    window.start_task = lambda operation, complete: complete(result)
    window.export()
    assert '回读一致' in window.report.toPlainText()
    assert '光学检查未通过' in window.report.toPlainText()
    assert '光学检查需复核' in window.status.text()


def test_import_button_guides_draft_then_exports_without_separate_validation(window, tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from patent2zemax.parser import parse_document
    fixture = Path(__file__).parent/'fixtures/cn218848437u-extracted.json'
    p = parse_document(json.loads(fixture.read_text(encoding='utf-8')))[0]
    window.set_prescriptions([p])
    assert not window.ready and window.export_btn.isEnabled()
    requests = []
    window.start_task = lambda operation, complete: requests.append(operation)
    monkeypatch.setattr(QFileDialog, 'getExistingDirectory', lambda *args: str(tmp_path))
    window.confirm_import = lambda p: None
    window.export_btn.click()
    assert not requests
    window.confirm_import = lambda p: {'confirmed':True, 'overrides':{}}
    assert not window.ready and window.export_btn.isEnabled()
    window.export_btn.click()
    assert len(requests) == 1
    assert not window.collect().review_complete
    window.busy = True; window.update_actions()
    assert not window.export_btn.isEnabled()
    window.busy = False


def test_invalid_cell_cannot_export_stale_value(window):
    load(window); window.validate_current()
    window.surfaces.item(0,3).setText('3O')
    assert not window.review_check.isChecked()
    assert window.export_btn.isEnabled()
    window.start_task = lambda *args: pytest.fail('Invalid data must not start an export')
    window.export_btn.click()
    assert window.validate_current() is None
    assert window.errors and '3O' in window.errors[-1]
    # Repairing an invalid field does not implicitly accept source review.
    window.surfaces.item(0,3).setText('30')
    assert window.validate_current() is None
    window.review_check.setChecked(True); window.assumptions_check.setChecked(True)
    assert window.validate_current() is not None


def test_material_and_asphere_edits_are_not_lost(window):
    load(window)
    window.materials.item(2,4).setText('1.61')
    window.aspheres.item(2,4).setText('2.5e-6')  # A4
    p=window.collect()
    assert p.surfaces[2].material.nd == 1.61
    assert p.surfaces[2].coefficients[4] == 2.5e-6
    assert not p.review_complete


def test_native_keyboard_edit_is_committed_before_validation(window,app):
    load(window); window.show(); window.tabs.setCurrentWidget(window.surface_tab)
    item=window.surfaces.item(0,3)
    window.surfaces.setCurrentItem(item); window.surfaces.editItem(item)
    editor=window.surfaces.findChild(QLineEdit)
    assert editor is not None
    editor.selectAll(); QTest.keyClicks(editor,'31.25'); QTest.keyClick(editor,Qt.Key.Key_Tab)
    app.processEvents()
    assert window.collect().surfaces[0].radius == 31.25
    assert window.export_btn.isEnabled()
    assert window.validate_current() is None


def test_json_pending_edits_block_export_and_apply_clears_review(window):
    load(window)
    p=window.current.model_copy(deep=True); p.surfaces[0].radius=33.0
    window.json_editor.setPlainText(p.model_dump_json())
    assert window.json_pending
    assert window.validate_current() is None
    window.apply_json()
    assert not window.json_pending
    assert window.collect().surfaces[0].radius == 33
    assert not window.collect().review_complete


def test_surface_row_operations_keep_related_tables_aligned(window):
    load(window); window.add_surface()
    assert window.surfaces.rowCount() == window.materials.rowCount() == window.aspheres.rowCount() == 5
    window.surfaces.selectRow(4); window.remove_surface()
    assert len(window.collect().surfaces) == 4


def test_save_uses_native_destination_and_reopens(window,tmp_path,monkeypatch):
    p=load(window)
    dest=tmp_path/'处方.json'
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *args: (str(dest),'JSON (*.json)'))
    assert window.save()
    assert Prescription.model_validate_json(dest.read_text(encoding='utf-8')) == p


def test_background_result_delivered_to_gui_thread(window,app):
    values=[]
    loop=QEventLoop()
    def complete(value):
        assert window.thread() == __import__('PySide6.QtCore',fromlist=['QThread']).QThread.currentThread()
        values.append(value)
    window.start_task(lambda progress: {'surfaces':13},complete)
    window.task.finished.connect(loop.quit)
    QTimer.singleShot(5000,loop.quit); loop.exec()
    assert values == [{'surfaces':13}]
    assert not window.busy


def test_pdf_preview_and_reference_source(window,app):
    path=ROOT/'专利'/'非球面'/'CN112859299A.pdf'
    if not path.exists(): pytest.skip('Local patent sample unavailable')
    load(window,'cn112859299a-embodiment1-reviewed.json')
    window.open_pdf(path); app.processEvents()
    assert window.pdf_document.pageCount() == 22
    window.show_source(0,'radius'); app.processEvents()
    assert '2.545' in window.source_label.toPlainText()
    assert window.page.value() == 9


def test_empty_extraction_disables_previous_prescription(window):
    load(window); window.validate_current()
    window.set_prescriptions([])
    assert not window.export_btn.isEnabled()
    assert not window.save_btn.isEnabled()


def test_candidate_switch_cannot_silently_discard_edits(window):
    p=load(window)
    other=p.model_copy(deep=True); other.embodiment='另一实施例'
    window.set_prescriptions([p,other])
    window.surfaces.item(0,3).setText('31')
    window.confirm_discard=lambda: False
    window.candidates.setCurrentIndex(1); window.select_candidate(1)
    assert window.candidates.currentIndex() == 0
    assert window.collect().surfaces[0].radius == 31
    assert window.dirty


def test_pdf_zoom_buttons_change_view_and_reset_horizontal_scroll(window,app):
    from PySide6.QtPdfWidgets import QPdfView
    path=ROOT/'专利'/'非球面'/'CN112859299A.pdf'
    if not path.exists(): pytest.skip('Local patent sample unavailable')
    assert not window.fit_width_btn.isEnabled()
    window.show(); window.open_pdf(path); app.processEvents()
    assert window.fit_page_btn.isChecked()
    window.pdf_view.setZoomMode(QPdfView.ZoomMode.Custom)
    window.pdf_view.setZoomFactor(2)
    app.processEvents()
    bar=window.pdf_view.horizontalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    QTest.mouseClick(window.fit_width_btn,Qt.MouseButton.LeftButton); app.processEvents()
    assert window.pdf_view.zoomMode() == QPdfView.ZoomMode.FitToWidth
    assert bar.value() == 0 and bar.maximum() <= 1
    assert window.fit_width_btn.isChecked() and window.zoom_label.text() == '宽度'
    QTest.mouseClick(window.zoom_in_btn,Qt.MouseButton.LeftButton); app.processEvents()
    assert window.pdf_view.zoomMode() == QPdfView.ZoomMode.Custom
    assert bar.maximum() > 0
    assert window.zoom_label.text().endswith('%')
    QTest.mouseClick(window.fit_page_btn,Qt.MouseButton.LeftButton); app.processEvents()
    assert window.pdf_view.zoomMode() == QPdfView.ZoomMode.FitInView


def test_light_controls_stay_readable_after_dark_system_palette(app):
    from PySide6.QtGui import QPalette,QColor
    dark=QPalette()
    for role in (QPalette.ColorRole.Text,QPalette.ColorRole.WindowText,QPalette.ColorRole.ButtonText):
        dark.setColor(role,QColor('white'))
    dark.setColor(QPalette.ColorRole.Base,QColor('#202020'))
    app.setPalette(dark)
    apply_theme(app)
    w=Window(); load(w); w.show(); app.processEvents()
    for control,role in [(w.system_widgets['title'],QPalette.ColorRole.Text),
                         (w.surfaces,QPalette.ColorRole.Text),
                         (w.library.view(),QPalette.ColorRole.Text),
                         (w.review_check,QPalette.ColorRole.WindowText)]:
        for group in (QPalette.ColorGroup.Active,QPalette.ColorGroup.Inactive,QPalette.ColorGroup.Disabled):
            assert control.palette().color(group,role).lightnessF() < .55
    w.dirty=False; w.close(); w.deleteLater()


def test_odd_asphere_edit_round_trip(window):
    from test_scanned_patents import recorded
    from patent2zemax.parser import parse_document
    p = parse_document(recorded())[1]
    window.set_prescriptions([p])
    assert window.collect() == p


def test_figure_parameters_visible_with_diagnostics_and_sources(window):
    from test_figures import document_with_figures
    from patent2zemax.parser import parse_document
    p=parse_document(document_with_figures())[1]
    window.set_prescriptions([p])
    assert window.waves.rowCount()==5 and window.fields.rowCount()==7
    assert window.collect()==p
    assert '未发现明示口径数值' in window.parameter_summary.text()
    assert '实际/近轴' in window.parameter_summary.text()
    window.show_system_source('wavelengths')
    assert '第 9 页' in window.source_label.toPlainText()


def test_import_dialog_changes_values_and_keeps_original(window):
    from patent2zemax.import_dialog import ImportDialog
    from test_figures import document_with_figures
    from patent2zemax.parser import parse_document
    p=parse_document(document_with_figures())[1]
    window.set_prescriptions([p])
    before=p.model_dump()
    assert window.materials.isColumnHidden(6)
    dialog=ImportDialog(p,window.glasses,window)
    assert dialog.inputs=={}
    dialog.accept()
    assert dialog.result()==1
    assert dialog.plan.prescription.system.aperture_type is None
    assert 'aperture' in dialog.plan.skipped
    assert p.model_dump()==before and window.collect()==p
    dialog.deleteLater()


def test_us_import_sends_approval_and_original_to_worker(window,tmp_path,monkeypatch):
    from test_figures import document_with_figures
    from patent2zemax.parser import parse_document
    p=parse_document(document_with_figures())[0]
    window.set_prescriptions([p])
    window.confirm_import=lambda p: {'confirmed':True, 'overrides':{}}
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *args: str(tmp_path))
    sent=[]
    monkeypatch.setattr('patent2zemax.desktop.run_isolated',lambda op,payload,progress: sent.append((op,payload)))
    window.start_task=lambda operation,complete: operation(lambda _:None)
    window.export()
    assert len(sent)==1
    assert sent[0][1]['import_settings']=={'confirmed':True,'overrides':{}}
    assert sent[0][1]['prescription']==p.model_dump()
    assert not window.errors and not window.review_check.isChecked()


def test_cancel_import_does_not_choose_directory_or_start_worker(window,monkeypatch):
    p=load(window); p.system.aperture_type=None; window.set_prescriptions([p])
    window.confirm_import=lambda p: None
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *args: pytest.fail('Cancelled import'))
    window.start_task=lambda *args: pytest.fail('Cancelled import')
    window.export()
    assert window.collect()==p
