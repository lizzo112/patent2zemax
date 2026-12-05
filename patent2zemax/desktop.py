"""Native Qt desktop workbench; directly calls the extraction and optical layers."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import traceback

from PySide6.QtCore import Qt, QThread, Signal, QUrl, QPointF, QTimer
from PySide6.QtGui import QDesktopServices, QFont, QColor, QPalette
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QLabel, QPushButton, QFileDialog, QMessageBox, QComboBox, QLineEdit,
    QCheckBox, QSpinBox, QTabWidget, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QPlainTextEdit, QFormLayout, QGroupBox,
    QDialog, QDialogButtonBox, QProgressBar, QScrollArea,
)

from .config import ROOT, resource_path, settings
from .catalogs import read_catalogs
from .models import Prescription, Surface, number
from .validation import validate
from .import_plan import prepare_import
from .import_dialog import ImportDialog
from .ray_aiming import ray_aiming_settings
from .desktop_service import parse_pages, save_prescription, extract_pdf, run_isolated, unique_output


ASPHERE_COLUMNS = list(range(2,17,2)) + list(range(1,17,2))


STYLE = '''
QMainWindow, QDialog {background:#f2f5f9; color:#172a43;}
QWidget {font-family:"Microsoft YaHei UI"; font-size:12px; color:#172a43;}
QWidget:disabled {color:#64748b;}
QLabel#brand {font-size:23px; font-weight:700; color:#163556;}
QLabel#sub {color:#64748b; font-size:12px;}
QLabel#status {color:#166b65; font-weight:600; padding:5px;}
QPushButton {background:white; border:1px solid #cbd5e1; border-radius:5px; padding:7px 12px; color:#243b55;}
QPushButton:hover {background:#e9f1f8; border-color:#7e9abb;}
QPushButton:disabled {color:#a5afbe; background:#eef1f5;}
QPushButton#primary {background:#157b75; color:white; border:1px solid #157b75; font-weight:600;}
QPushButton#primary:disabled {background:#d6e4e3; border-color:#b3c9c7; color:#465e61;}
QPushButton:checked {background:#d6efeb; border-color:#157b75; color:#0b635e;}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {background:white; border:1px solid #cbd5e1; border-radius:4px; padding:5px; selection-background-color:#d4e8f7; selection-color:#172a43;}
QTableWidget {background:white; gridline-color:#e2e8f0; border:1px solid #d5dde8; selection-background-color:#dbeafe; selection-color:#172a43; alternate-background-color:#f8fafc;}
QTableWidget QLineEdit {padding:0px; border:1px solid #157b75;}
QComboBox QAbstractItemView {background:white; color:#172a43; selection-background-color:#dbeafe; selection-color:#172a43;}
QHeaderView::section {background:#eaf0f6; color:#334963; padding:7px; border:0; border-right:1px solid #d5dde8; font-weight:600;}
QTabWidget::pane {border:1px solid #d5dde8; background:white;}
QTabBar::tab {padding:10px 15px; background:#e7edf4; color:#53657b; border-right:2px solid #f2f5f9;}
QTabBar::tab:selected {background:white; color:#08766c; font-weight:600;}
QGroupBox {border:1px solid #d5dde8; border-radius:5px; margin-top:13px; padding:12px; background:white; font-weight:600;}
QGroupBox::title {subcontrol-origin:margin; left:12px; padding:0 4px;}
QCheckBox {padding:3px;}
QSplitter::handle {background:#dce4ee;}
QProgressBar {border:0; background:#dce5ee; max-height:5px;}
QProgressBar::chunk {background:#157b75;}
'''


def apply_theme(app):
    """Use a complete light palette, including popups and disabled controls."""
    app.setStyle('Fusion')
    palette = QPalette()
    colors = {
        'Window':'#f2f5f9', 'WindowText':'#172a43', 'Base':'#ffffff',
        'AlternateBase':'#f8fafc', 'Text':'#172a43', 'Button':'#ffffff',
        'ButtonText':'#243b55', 'ToolTipBase':'#ffffff', 'ToolTipText':'#172a43',
        'Highlight':'#dbeafe', 'HighlightedText':'#172a43', 'PlaceholderText':'#64748b',
        'Link':'#08766c', 'LinkVisited':'#465e81',
    }
    for role, value in colors.items():
        palette.setColor(getattr(QPalette.ColorRole,role), QColor(value))
    for role in ('WindowText','Text','ButtonText'):
        palette.setColor(QPalette.ColorGroup.Disabled,getattr(QPalette.ColorRole,role),QColor('#64748b'))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)


class PageSpinBox(QSpinBox):
    """Match the page controls to the vertical reading direction."""

    def stepBy(self, steps):
        super().stepBy(-steps)

    def stepEnabled(self):
        flags = QSpinBox.StepEnabledFlag.StepNone
        if self.value() > self.minimum():
            flags |= QSpinBox.StepEnabledFlag.StepUpEnabled
        if self.value() < self.maximum():
            flags |= QSpinBox.StepEnabledFlag.StepDownEnabled
        return flags


class Task(QThread):
    progress = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.succeeded.emit(self.fn(self.progress.emit))
        except Exception as exc:
            self.failed.emit(str(exc))


def button(text, callback, primary=False):
    widget = QPushButton(text)
    if primary:
        widget.setObjectName('primary')
    widget.clicked.connect(callback)
    return widget


def combo(options):
    widget = QComboBox()
    for key, label in options:
        widget.addItem(label, key)
    return widget


def text(value):
    return '' if value is None else str(value)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('光学专利 → Zemax · 桌面版 0.2.15')
        self.resize(1480, 940)
        self.setMinimumSize(1080, 730)
        self.config = settings()
        self.glasses = read_catalogs(self.config['catalog_dirs'])
        self.current = None
        self.prescriptions = []
        self.documents = {}
        self.pdf_path = None
        self.loading = False
        self.dirty = False
        self.busy = False
        self.task = None
        self.last_output = None
        self.ready = False
        self._build()
        self._load_library()
        self.status.setText(f'就绪 · 已读取 {len(self.glasses):,} 条材料记录 · 本地离线识别')

    def _build(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(22, 16, 22, 12)
        heading = QHBoxLayout()
        brand = QLabel('光学专利 → Zemax'); brand.setObjectName('brand')
        heading.addWidget(brand)
        sub = QLabel('桌面版  /  定焦镜头处方重建'); sub.setObjectName('sub')
        heading.addWidget(sub); heading.addStretch()
        self.settings_btn = button('Zemax 设置', self.configure)
        self.doctor_btn = button('检测连接', self.doctor)
        heading.addWidget(self.settings_btn); heading.addWidget(self.doctor_btn)
        layout.addLayout(heading)
        toolbar = QHBoxLayout()
        self.open_btn = button('打开 PDF', self.open_pdf_dialog, True)
        self.json_open_btn = button('打开处方 JSON', self.open_json_dialog)
        self.demo_btn = button('接口演示', lambda: self.load_example('demo.json'))
        self.reference_btn = button('已核对专利示例', lambda: self.load_example('cn112859299a-embodiment1-reviewed.json'))
        for b in (self.open_btn, self.json_open_btn, self.demo_btn, self.reference_btn): toolbar.addWidget(b)
        toolbar.addStretch()
        self.save_btn = button('保存处方', self.save)
        self.validate_btn = button('校验处方', self.validate_current)
        self.export_btn = button('导入 Zemax', self.export, True)
        self.export_btn.setToolTip('缺少外部参数时先确认默认设置，随后生成 lens.zmx 并回读核对。')
        for b in (self.save_btn, self.validate_btn, self.export_btn): toolbar.addWidget(b)
        layout.addLayout(toolbar)

        split = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(split, 1)
        left = QWidget(); ll = QVBoxLayout(left); ll.setContentsMargins(0, 4, 10, 0)
        ll.addWidget(QLabel('01  原文与识别'))
        self.library = QComboBox(); self.library.setMinimumWidth(260)
        self.library.addItem('选择本地专利…', None)
        self.library.activated.connect(self.open_library)
        ll.addWidget(self.library)
        self.pdf_label = QLabel('打开中英文 PDF，或先加载示例处方'); self.pdf_label.setWordWrap(True)
        ll.addWidget(self.pdf_label)
        extract_row = QHBoxLayout()
        self.pages = QLineEdit(); self.pages.setPlaceholderText('识别页码：8-10,12；留空为全部')
        extract_row.addWidget(self.pages)
        self.ocr = QCheckBox('离线 OCR'); self.ocr.setChecked(True)
        extract_row.addWidget(self.ocr)
        ll.addLayout(extract_row)
        self.extract_btn = button('识别镜头处方', self.extract, True); ll.addWidget(self.extract_btn)
        navigation = QHBoxLayout()
        navigation.addWidget(QLabel('PDF 页'))
        self.page = PageSpinBox(); self.page.setRange(1, 1)
        self.page.setToolTip('上箭头：上一页；下箭头：下一页；可直接输入页码')
        self.page.valueChanged.connect(self.show_page)
        navigation.addWidget(self.page)
        self.page_count = QLabel('/ —'); navigation.addWidget(self.page_count)
        navigation.addStretch()
        ll.addLayout(navigation)
        zoom_row = QHBoxLayout()
        self.zoom_out_btn = button('−',lambda: self.change_zoom(1/1.25))
        self.zoom_in_btn = button('＋',lambda: self.change_zoom(1.25))
        self.zoom_out_btn.setToolTip('缩小 PDF'); self.zoom_in_btn.setToolTip('放大 PDF')
        self.zoom_label = QLabel('整页'); self.zoom_label.setMinimumWidth(42)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fit_page_btn = button('整页',lambda: self.fit_pdf(QPdfView.ZoomMode.FitInView))
        self.fit_width_btn = button('适合宽度',lambda: self.fit_pdf(QPdfView.ZoomMode.FitToWidth))
        for b in (self.fit_page_btn,self.fit_width_btn): b.setCheckable(True)
        for w in (self.zoom_out_btn,self.zoom_label,self.zoom_in_btn): zoom_row.addWidget(w)
        zoom_row.addStretch()
        zoom_row.addWidget(self.fit_page_btn); zoom_row.addWidget(self.fit_width_btn)
        ll.addLayout(zoom_row)
        self.pdf_document = QPdfDocument(self)
        self.pdf_document.statusChanged.connect(self.pdf_status_changed)
        self.pdf_view = QPdfView()
        self.pdf_view.setDocument(self.pdf_document)
        self.pdf_view.setPageMode(QPdfView.PageMode.MultiPage)
        self.pdf_view.pageNavigator().currentPageChanged.connect(self.sync_pdf_page)
        self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitInView)
        self.pdf_view.zoomModeChanged.connect(self.update_zoom_controls)
        self.pdf_view.zoomFactorChanged.connect(self.update_zoom_controls)
        self.update_zoom_controls()
        ll.addWidget(self.pdf_view, 1)
        self.source_label = QPlainTextEdit(); self.source_label.setReadOnly(True)
        self.source_label.setPlaceholderText('点击参数单元格，查看来源页码与原文。')
        self.source_label.setMaximumHeight(105)
        ll.addWidget(self.source_label)
        split.addWidget(left)

        right = QWidget(); rl = QVBoxLayout(right); rl.setContentsMargins(10, 4, 0, 0)
        top = QHBoxLayout(); top.addWidget(QLabel('02  处方编辑'))
        self.candidates = QComboBox(); self.candidates.setMinimumWidth(220)
        self.candidates.activated.connect(self.select_candidate)
        top.addWidget(self.candidates, 1)
        self.count_label = QLabel('尚未加载处方'); top.addWidget(self.count_label)
        rl.addLayout(top)
        self.tabs = QTabWidget(); rl.addWidget(self.tabs, 1)
        self._system_tab()
        self.surfaces = self.make_table(['面号', '面型', 'STOP', '半径 R', '厚度 T', '半口径', 'k', '备注'])
        self.surface_tab = QWidget(); sl = QVBoxLayout(self.surface_tab)
        sl.addWidget(QLabel('厚度是到下一面（末面到像面）的间隔；平面半径填 Infinity。'))
        sl.addWidget(self.surfaces, 1)
        sr = QHBoxLayout(); sr.addWidget(button('添加面', self.add_surface)); sr.addWidget(button('删除选中面', self.remove_surface)); sr.addStretch(); sl.addLayout(sr)
        self.tabs.addTab(self.surface_tab, '面数据')
        self.surfaces.cellClicked.connect(lambda row, col: self.show_source(row, ['source_id','kind','is_stop','radius','thickness','semi_diameter','conic','comment'][col]))

        material_tab = QWidget(); ml = QVBoxLayout(material_tab)
        hint = QLabel('材料表示该面之后的介质。牌号精确匹配使用 Fixed；折射率和阿贝数直接输入 Model，无须确认谱线。dPgF 留空采用 0，三个 Vary 均关闭。'); hint.setWordWrap(True)
        ml.addWidget(hint)
        self.materials = self.make_table(['面号','材料求解','牌号','目录','折射率 n','阿贝数 V','基准谱线','dPgF'])
        self.materials.setColumnHidden(6, True)  # Preserve legacy JSON metadata without requiring spectral review.
        ml.addWidget(self.materials); self.tabs.addTab(material_tab, '材料')
        self.materials.cellClicked.connect(lambda row, col: self.show_source(row, 'material'))

        asphere_tab = QWidget(); al = QVBoxLayout(asphere_tab)
        hint = QLabel('支持非归一化偶次和含奇次项 sag；奇次系数列位于表格右侧。幂次用逗号分隔；未给出的系数保持空白，不自动置零。'); hint.setWordWrap(True)
        al.addWidget(hint)
        self.aspheres = self.make_table(['面号','公式','明确幂次']+[f'A{n}' for n in ASPHERE_COLUMNS])
        al.addWidget(self.aspheres); self.tabs.addTab(asphere_tab, '非球面')
        self.aspheres.cellClicked.connect(lambda row, col: self.show_source(row, f'a{ASPHERE_COLUMNS[col-3]}' if col >= 3 else 'formula'))

        review_tab = QWidget(); vl = QVBoxLayout(review_tab)
        vl.addWidget(QLabel('建模假设（每行一项）'))
        self.assumptions = QPlainTextEdit(); vl.addWidget(self.assumptions, 1)
        vl.addWidget(QLabel('识别冲突：对照原文解决后，手动移除对应行；未清空会阻止导入。'))
        self.conflicts = QPlainTextEdit(); self.conflicts.setMaximumHeight(90); vl.addWidget(self.conflicts)
        vl.addWidget(QLabel('识别备注 / 核对记录'))
        self.notes = QPlainTextEdit(); vl.addWidget(self.notes, 1)
        for w in (self.assumptions, self.conflicts, self.notes): w.textChanged.connect(self.mark_dirty)
        self.tabs.addTab(review_tab, '核对与假设')

        report_tab = QWidget(); rpt = QVBoxLayout(report_tab)
        self.report = QPlainTextEdit(); self.report.setReadOnly(True)
        self.report.setPlaceholderText('校验结果、材料决策和 Zemax 回读结果显示在这里。')
        rpt.addWidget(self.report)
        self.output_btn = button('打开导出文件夹', self.open_output); self.output_btn.setEnabled(False)
        rpt.addWidget(self.output_btn); self.report_tab = report_tab
        self.tabs.addTab(report_tab, '校验与导入结果')

        json_tab = QWidget(); jl = QVBoxLayout(json_tab)
        self.json_editor = QPlainTextEdit(); self.json_editor.setFont(QFont('Consolas', 10)); jl.addWidget(self.json_editor)
        jr = QHBoxLayout(); jr.addWidget(button('从表格生成 JSON', self.refresh_json)); jr.addWidget(button('应用 JSON 修改', self.apply_json)); jl.addLayout(jr)
        self.tabs.addTab(json_tab, '高级 JSON')
        self.json_editor.textChanged.connect(self.json_changed)
        self.json_pending = False
        self.review_check = QCheckBox('已逐项核对原文、面号、数值符号和非球面公式')
        self.assumptions_check = QCheckBox('已检查并接受建模假设')
        self.review_check.toggled.connect(self.review_changed)
        self.assumptions_check.toggled.connect(self.review_changed)
        rl.addWidget(self.review_check); rl.addWidget(self.assumptions_check)
        split.addWidget(right); split.setSizes([490, 940])
        bottom = QHBoxLayout()
        self.status = QLabel('就绪'); self.status.setObjectName('status'); bottom.addWidget(self.status, 1)
        self.progress = QProgressBar(); self.progress.setTextVisible(False); self.progress.setFixedWidth(180); self.progress.hide()
        bottom.addWidget(self.progress); layout.addLayout(bottom)
        self.update_actions()

    def _system_tab(self):
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        content = QWidget(); layout = QVBoxLayout(content)
        self.parameter_summary = QLabel(); self.parameter_summary.setWordWrap(True)
        self.parameter_summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.parameter_summary)
        form = QFormLayout()
        self.system_widgets = {}
        self.system_source_labels = {}
        fields = [
            ('title','处方名称',None), ('embodiment','实施例',None),
            ('units','长度单位',[(None,'待确认'),('mm','mm'),('cm','cm'),('m','m'),('inch','inch')]),
            ('object_distance','物距（无限远填 Infinity）',None),
            ('aperture_type','系统孔径类型',[(None,'待确认'),('epd','入瞳直径 EPD'),('image_fno','像方 F/#'),('object_na','物方 NA'),('float_stop','光阑尺寸')]),
            ('aperture_value','系统孔径值',None),
            ('field_type','视场类型',[(None,'待确认'),('angle','角度（°）'),('image_height','像高'),('object_height','物高')]),
            ('primary_wave','主波长序号（从 1 开始）',None),
            ('efl','目标焦距 EFL',None), ('ttl','目标总长 TTL',None),
            ('image_diameter','目标像圈直径',None), ('full_fov','原文全视场角（°）',None),
            ('image_semi_diameter','像面半口径',None),
        ]
        for key, label, options in fields:
            w = combo(options) if options else QLineEdit()
            (w.currentIndexChanged if options else w.textChanged).connect(self.mark_dirty)
            self.system_widgets[key] = w
            row = QHBoxLayout(); row.addWidget(w, 1)
            badge = QLabel(); badge.setMinimumWidth(110)
            self.system_source_labels[key] = badge; row.addWidget(badge)
            form.addRow(label, row)
        layout.addLayout(form)
        wave_box = QGroupBox('工作波长 · μm'); wl = QVBoxLayout(wave_box)
        self.waves = self.make_table(['波长 (μm)', '权重']); self.waves.setMinimumHeight(130); wl.addWidget(self.waves)
        self.waves.cellClicked.connect(lambda *_: self.show_system_source('wavelengths'))
        self.wave_source = QLabel(); self.wave_source.setWordWrap(True); wl.addWidget(self.wave_source)
        wr = QHBoxLayout(); wr.addWidget(button('添加波长', lambda: self.add_row(self.waves, ['', '1']))); wr.addWidget(button('删除选中', lambda: self.delete_row(self.waves))); wl.addLayout(wr)
        layout.addWidget(wave_box)
        field_box = QGroupBox('视场 · X / Y / 权重'); fl = QVBoxLayout(field_box)
        self.fields = self.make_table(['X', 'Y', '权重']); self.fields.setMinimumHeight(130); fl.addWidget(self.fields)
        self.fields.cellClicked.connect(lambda *_: self.show_system_source('fields'))
        self.field_source = QLabel(); self.field_source.setWordWrap(True); fl.addWidget(self.field_source)
        fr = QHBoxLayout(); fr.addWidget(button('添加视场', lambda: self.add_row(self.fields, ['0','','1']))); fr.addWidget(button('删除选中', lambda: self.delete_row(self.fields))); fl.addLayout(fr)
        layout.addWidget(field_box)
        scroll.setWidget(content); self.tabs.addTab(scroll, '系统参数')

    def make_table(self, headers):
        table = QTableWidget(0, len(headers)); table.setHorizontalHeaderLabels(headers)
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        table.horizontalHeader().setDefaultSectionSize(112)
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setDefaultSectionSize(37)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        table.itemChanged.connect(self.mark_dirty)
        return table

    def set_cell(self, table, row, col, value, readonly=False):
        item = QTableWidgetItem(text(value))
        if readonly: item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        table.setItem(row, col, item)

    def set_combo(self, table, row, col, options, value):
        widget = combo(options); widget.setCurrentIndex(max(0, widget.findData(value)))
        widget.currentIndexChanged.connect(self.mark_dirty); table.setCellWidget(row, col, widget)

    def cell(self, table, row, col):
        widget = table.cellWidget(row, col)
        if isinstance(widget, QComboBox): return widget.currentData()
        item = table.item(row, col)
        return item.text().strip() if item else ''

    def numeric_cell(self, table, row, col, infinity=False):
        try:
            value = number(self.cell(table, row, col), infinity=infinity)
            item = table.item(row, col)
            if item: item.setBackground(QColor('transparent'))
            return value
        except ValueError as exc:
            item = table.item(row, col)
            if item: item.setBackground(QColor('#ffe3e3'))
            raise ValueError(f'第 {row+1} 行「{table.horizontalHeaderItem(col).text()}」：{exc}') from exc

    def add_row(self, table, values):
        row = table.rowCount(); table.insertRow(row)
        for col, value in enumerate(values): self.set_cell(table, row, col, value)
        self.mark_dirty()

    def delete_row(self, table):
        if table.currentRow() >= 0:
            table.removeRow(table.currentRow()); self.mark_dirty()

    def _load_library(self):
        for folder in [ROOT/'专利'] + [Path(p) for p in self.config.get('patent_dirs', [])]:
            if folder.is_dir():
                for path in sorted(folder.rglob('*.pdf')):
                    self.register_pdf(path)

    def register_pdf(self, path):
        path = Path(path).resolve()
        if str(path) not in self.documents:
            self.documents[str(path)] = path
            self.library.addItem(path.name, str(path))

    def open_library(self, index):
        path = self.library.itemData(index)
        if path: self.open_pdf(Path(path))

    def open_pdf_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, '选择光学设计专利', str(ROOT/'专利' if (ROOT/'专利').is_dir() else ROOT), 'PDF 文档 (*.pdf)')
        if path: self.open_pdf(Path(path))

    def open_pdf(self, path):
        self.register_pdf(path)
        self.pdf_document.close()
        self.pdf_path = path
        self.pdf_label.setText(path.name)
        self.pdf_label.setToolTip(str(path))
        self.library.setCurrentIndex(self.library.findData(str(path.resolve())))
        self.pdf_document.load(str(path))
        self.update_actions()

    def pdf_status_changed(self, status):
        if status == QPdfDocument.Status.Ready:
            count = self.pdf_document.pageCount()
            self.page.setRange(1, max(1, count)); self.page.setValue(1)
            self.page_count.setText(f'/ {count}'); self.show_page(1)
            self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitInView)
        elif status == QPdfDocument.Status.Error:
            self.status.setText('PDF 预览失败：可能加密或文件损坏，请检查原文件。')
        self.update_zoom_controls()

    def update_zoom_controls(self, *_):
        ready = self.pdf_document.status() == QPdfDocument.Status.Ready
        mode = self.pdf_view.zoomMode()
        for b in (self.zoom_out_btn,self.zoom_in_btn,self.fit_page_btn,self.fit_width_btn): b.setEnabled(ready)
        self.fit_page_btn.setChecked(mode == QPdfView.ZoomMode.FitInView)
        self.fit_width_btn.setChecked(mode == QPdfView.ZoomMode.FitToWidth)
        self.zoom_label.setText('整页' if mode == QPdfView.ZoomMode.FitInView else
                                '宽度' if mode == QPdfView.ZoomMode.FitToWidth else
                                f'{self.pdf_view.zoomFactor()*100:.0f}%')

    def fit_pdf(self, mode):
        if self.pdf_document.status() != QPdfDocument.Status.Ready: return
        # Recompute even if already fitted; restore horizontal alignment after panning.
        self.pdf_view.setZoomMode(QPdfView.ZoomMode.Custom)
        self.pdf_view.setZoomMode(mode)
        self.pdf_view.horizontalScrollBar().setValue(0)
        self.update_zoom_controls()
        self.status.setText('PDF 已适合预览区域宽度；需要更大文字可点击 ＋。' if mode == QPdfView.ZoomMode.FitToWidth else 'PDF 已显示整页。')

    def change_zoom(self, multiplier):
        if self.pdf_document.status() != QPdfDocument.Status.Ready: return
        view = self.pdf_view
        factor = view.zoomFactor()
        if view.zoomMode() != QPdfView.ZoomMode.Custom:
            size = self.pdf_document.pagePointSize(self.page.value()-1)
            dpi_scale = QApplication.primaryScreen().logicalDotsPerInch()/72
            margins = view.documentMargins()
            width = view.viewport().width()-margins.left()-margins.right()
            factor = width/(size.width()*dpi_scale)
            if view.zoomMode() == QPdfView.ZoomMode.FitInView:
                factor = min(factor,(view.viewport().height()-view.pageSpacing())/(size.height()*dpi_scale))
        view.setZoomMode(QPdfView.ZoomMode.Custom)
        view.setZoomFactor(max(.1,min(5.,factor*multiplier)))
        self.update_zoom_controls()

    def show_page(self, value):
        self.pdf_view.pageNavigator().jump(value-1, QPointF(0,0))

    def sync_pdf_page(self, index):
        # Scrolling updates the number without jumping back to the page top.
        blocked = self.page.blockSignals(True)
        self.page.setValue(index + 1)
        self.page.blockSignals(blocked)

    def show_source(self, row, field):
        if not self.current or row >= len(self.current.surfaces): return
        surface = self.current.surfaces[row]
        source = surface.sources.get(field)
        if source is None and field == 'material':
            source = next((v for k,v in surface.sources.items() if k.startswith('material')), None)
        if source is None:
            self.source_label.setPlainText(f'面 {surface.source_id} · {field}\n此字段没有独立来源记录，请对照 PDF 核对。')
            return
        self.source_label.setPlainText(f'面 {surface.source_id} · {field} · PDF 第 {source.page or "?"} 页 · {source.origin}\n{source.raw}')
        if source.page and self.pdf_path:
            from .document import document_id
            if self.current.document_id == document_id(self.pdf_path): self.page.setValue(source.page)

    def show_system_source(self, field):
        if not self.current: return
        source = self.current.system.sources.get(field)
        if source is None:
            self.source_label.setPlainText(self.current.system.parameter_status.get(field,'此字段未记录来源，请核对原文。'))
            return
        self.source_label.setPlainText(f'{field} · PDF 第 {source.page or "?"} 页 · {source.origin}\n{source.raw}')
        if source.page and self.pdf_path:
            from .document import document_id
            if self.current.document_id == document_id(self.pdf_path): self.page.setValue(source.page)

    def confirm_discard(self):
        if not self.dirty and not self.json_pending: return True
        answer = QMessageBox.question(self, '尚未保存', '当前处方有未保存的修改。是否保存后继续？',
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        if answer == QMessageBox.StandardButton.Cancel: return False
        if answer == QMessageBox.StandardButton.Save: return self.save()
        return True

    def load_example(self, filename):
        if not self.confirm_discard(): return
        p = Prescription.model_validate_json(resource_path('examples/'+filename).read_text(encoding='utf-8'))
        self.set_prescriptions([p])
        if p.document_id:
            from .document import document_id
            for path in self.documents.values():
                if document_id(path) == p.document_id:
                    self.open_pdf(path); self.page.setValue(9); break
        self.status.setText('已加载示例，可编辑、校验并导入 Zemax。')

    def open_json_dialog(self):
        if not self.confirm_discard(): return
        filename, _ = QFileDialog.getOpenFileName(self, '打开处方或识别结果', str(ROOT), 'JSON (*.json)')
        if not filename: return
        try:
            obj = json.loads(Path(filename).read_text(encoding='utf-8-sig'))
            values = obj['prescriptions'] if 'prescriptions' in obj else [obj]
            self.set_prescriptions([Prescription.model_validate(v) for v in values])
            self.status.setText(f'已打开 {Path(filename).name}')
        except Exception as exc: self.error(str(exc))

    def set_prescriptions(self, values):
        self.prescriptions = values
        self.candidates.clear()
        for i,p in enumerate(values): self.candidates.addItem(f'{i+1}. {p.embodiment or p.title} · {len(p.surfaces)} 面')
        if values:
            self.populate(values[0])
        else:
            self.current = None; self.ready = False; self.update_actions()
            self.report.setPlainText('未识别到完整处方候选。请缩小到数据表页码、启用 OCR，或从 JSON 补录。')
            self.tabs.setCurrentWidget(self.report_tab)

    def select_candidate(self, index):
        previous = next((i for i,p in enumerate(self.prescriptions) if p is self.current), None)
        if previous == index: return
        if self.dirty or self.json_pending:
            if not self.confirm_discard():
                self.candidates.setCurrentIndex(previous if previous is not None else 0)
                return
            # Discard means restore the last loaded candidate; Save commits below.
            if self.dirty or self.json_pending:
                self.populate(self.prescriptions[index])
                return
        if self.current is not None:
            try:
                p = self.collect()
                if previous is not None: self.prescriptions[previous] = p
            except Exception as exc:
                old = next((i for i,p in enumerate(self.prescriptions) if p is self.current), 0)
                self.candidates.setCurrentIndex(old); self.error('请先修正或保存当前实施例：'+str(exc)); return
        self.populate(self.prescriptions[index])

    def populate(self, p):
        self.loading = True
        self.current = p
        data = p.model_dump(); spec = data['system']
        statuses = p.system.parameter_status
        messages = [statuses[k] for k in ('aperture','fields','wavelengths') if k in statuses]
        messages.append(ray_aiming_settings(p)['reason'])
        if 'reported_fov' in p.system.targets:
            messages.append(f'原文最大 FOV 约 {p.system.targets["reported_fov"]:g}°，全角/半角未明示；未直接填入角度视场。')
        self.parameter_summary.setText('\n'.join(messages))
        for key, w in self.system_widgets.items():
            value = data.get(key) if key in ('title','embodiment') else spec['targets'].get(key) if key in ('efl','ttl','image_diameter','full_fov') else spec.get(key)
            if isinstance(w, QComboBox): w.setCurrentIndex(max(0, w.findData(value)))
            else: w.setText(text(value))
            source = p.system.sources.get(key)
            badge = self.system_source_labels[key]
            badge.setText(self.source_status(source) if source else ('未识别' if value is None else '已填写'))
            badge.setToolTip(source.raw if source else '')
            w.setToolTip(source.raw if source else '')
        self.wave_source.setText(self.source_status(p.system.sources.get('wavelengths')) + '；' +
                                 (p.system.sources['primary_wave'].raw if 'primary_wave' in p.system.sources else '主波长及权重见上表'))
        self.field_source.setText(self.source_status(p.system.sources.get('fields')) + '；' +
                                  (p.system.sources['fields'].raw if 'fields' in p.system.sources else '视场采样见上表'))
        for table, values, keys in ((self.waves,spec['wavelengths'],['value','weight']), (self.fields,spec['fields'],['x','y','weight'])):
            table.setRowCount(len(values))
            for row,value in enumerate(values):
                for col,key in enumerate(keys): self.set_cell(table,row,col,value[key])
        for table in (self.surfaces, self.materials, self.aspheres): table.setRowCount(len(p.surfaces))
        for row,s in enumerate(p.surfaces):
            for col,key in enumerate(['source_id','kind','is_stop','radius','thickness','semi_diameter','conic','comment']):
                if col == 1:
                    self.set_combo(self.surfaces,row,col,[('unknown','待确认'),('standard','球面 / 平面'),('even_asphere','偶次非球面'),('odd_asphere','含奇次项非球面')],s.kind)
                elif col == 2:
                    self.set_combo(self.surfaces,row,col,[(False,'—'),(True,'STOP')],s.is_stop)
                else: self.set_cell(self.surfaces,row,col,getattr(s,key))
            self.set_cell(self.materials,row,0,s.source_id,True)
            self.set_combo(self.materials,row,1,[('unresolved','待确认'),('auto','自动判断'),('air','空气'),('fixed','Fixed 固定'),('model','Model 模型')],s.material.mode)
            for col,key in [(2,'name'),(3,'catalog'),(4,'nd'),(5,'vd'),(7,'dpgf')]: self.set_cell(self.materials,row,col,getattr(s.material,key))
            self.set_combo(self.materials,row,6,[('unknown','不适用' if s.material.mode == 'air' else '待确认'),('d','d 线'),('e','e 线')],s.material.basis)
            self.set_cell(self.aspheres,row,0,s.source_id,True)
            self.set_combo(self.aspheres,row,1,[('unknown','不适用' if s.kind == 'standard' else '待确认'),('even_sag','偶次 sag'),('odd_sag','含奇次项 sag')],s.formula)
            self.set_cell(self.aspheres,row,2,','.join(map(str,s.expected_orders)))
            for col,order in enumerate(ASPHERE_COLUMNS,3): self.set_cell(self.aspheres,row,col,s.coefficients.get(order))
        self.assumptions.setPlainText('\n'.join(p.assumptions))
        self.conflicts.setPlainText('\n'.join(p.source_conflicts))
        self.notes.setPlainText('\n'.join(p.notes))
        self.review_check.setChecked(p.review_complete)
        self.assumptions_check.setChecked(p.assumptions_accepted)
        self.json_editor.setPlainText(p.model_dump_json(indent=2)); self.json_pending = False
        self.count_label.setText(f'{len(p.surfaces)} 面 · {sum(s.kind in ("even_asphere","odd_asphere") for s in p.surfaces)} 非球面')
        self.report.clear(); self.ready = False; self.dirty = False
        self.loading = False; self.update_actions()

    def collect(self):
        if self.current is None: raise ValueError('请先识别或打开处方')
        if self.json_pending: raise ValueError('高级 JSON 有未应用的修改，请先应用 JSON 修改')
        # Reading table values may color invalid cells; that is not a data edit.
        previous_loading = self.loading; self.loading = True
        try:
            data = self.current.model_dump(); spec = data['system']
            for key,w in self.system_widgets.items():
                value = w.currentData() if isinstance(w,QComboBox) else w.text().strip()
                if key in ('title','embodiment'): data[key] = value
                elif key in ('efl','ttl','image_diameter','full_fov'):
                    if value: spec['targets'][key] = number(value)
                    else: spec['targets'].pop(key,None)
                elif key == 'primary_wave':
                    n = number(value)
                    if n is None or not n.is_integer(): raise ValueError('主波长序号必须是整数')
                    spec[key] = int(n)
                elif key in ('aperture_value','object_distance','image_semi_diameter'): spec[key] = number(value, infinity=key=='object_distance')
                else: spec[key] = value
            spec['wavelengths'] = [{key:self.numeric_cell(self.waves,r,c) for c,key in enumerate(['value','weight'])} for r in range(self.waves.rowCount())]
            spec['fields'] = [{key:self.numeric_cell(self.fields,r,c) for c,key in enumerate(['x','y','weight'])} for r in range(self.fields.rowCount())]
            original = self.current.system.model_dump()
            for key in [*self.system_widgets, 'fields', 'wavelengths']:
                target = key in ('efl','ttl','image_diameter','full_fov')
                before = original['targets'].get(key) if target else original.get(key)
                after = spec['targets'].get(key) if target else spec.get(key)
                if before != after:
                    old = spec['sources'].get(key, {})
                    spec['sources'][key] = {**old, 'origin': 'manual',
                        'raw': f'人工修改为 {after}；原记录：{old.get("raw", "无")}' }
            for row,s in enumerate(data['surfaces']):
                s.update(source_id=self.cell(self.surfaces,row,0), kind=self.cell(self.surfaces,row,1),is_stop=self.cell(self.surfaces,row,2),comment=self.cell(self.surfaces,row,7))
                for col,key in [(3,'radius'),(4,'thickness'),(5,'semi_diameter'),(6,'conic')]: s[key] = self.numeric_cell(self.surfaces,row,col,infinity=key=='radius')
                m = s['material']; m['mode'] = self.cell(self.materials,row,1); m['basis'] = self.cell(self.materials,row,6)
                for col,key in [(2,'name'),(3,'catalog')]: m[key] = self.cell(self.materials,row,col) or None
                for col,key in [(4,'nd'),(5,'vd'),(7,'dpgf')]: m[key] = self.numeric_cell(self.materials,row,col)
                s['formula'] = self.cell(self.aspheres,row,1)
                orders = self.cell(self.aspheres,row,2).replace('，',',')
                try: s['expected_orders'] = [int(x.strip()) for x in orders.split(',') if x.strip()]
                except ValueError: raise ValueError(f'面 {s["source_id"]} 的幂次应为逗号分隔的整数')
                s['coefficients'] = {}
                for col,order in enumerate(ASPHERE_COLUMNS,3):
                    value = self.numeric_cell(self.aspheres,row,col)
                    if value is not None: s['coefficients'][order] = value
            for key,w in [('assumptions',self.assumptions),('source_conflicts',self.conflicts),('notes',self.notes)]: data[key] = [x.strip() for x in w.toPlainText().splitlines() if x.strip()]
            data['review_complete'] = self.review_check.isChecked(); data['assumptions_accepted'] = self.assumptions_check.isChecked()
            return Prescription.model_validate(data)
        finally:
            self.loading = previous_loading

    def mark_dirty(self, *_):
        if self.loading or self.current is None: return
        for key, widget in self.system_widgets.items():
            if self.sender() is widget:
                self.system_source_labels[key].setText('人工修改')
        self.dirty = True; self.ready = False
        self.review_check.setChecked(False); self.assumptions_check.setChecked(False)
        self.status.setText('处方已修改 · 请重新核对并校验')
        self.update_actions()

    @staticmethod
    def source_status(source):
        if source is None:
            return '未记录来源'
        label = {'pdf_text': '原文识别', 'ocr': 'OCR 识别', 'assumption': '建模默认',
                 'derived': '换算 / 推定', 'manual': '人工填写'}[source.origin]
        return label + (f' · 第 {source.page} 页' if source.page else '')

    def review_changed(self, *_):
        if self.loading: return
        self.dirty = True; self.ready = False; self.update_actions()

    def json_changed(self):
        if not self.loading:
            self.json_pending = True; self.mark_dirty()

    def update_actions(self):
        if not hasattr(self,'export_btn'): return
        for b in (self.open_btn,self.json_open_btn,self.demo_btn,self.reference_btn,self.settings_btn,self.doctor_btn): b.setEnabled(not self.busy)
        for b in (self.save_btn,self.validate_btn): b.setEnabled(self.current is not None and not self.busy)
        # The action itself validates; a disabled button cannot explain missing inputs.
        self.export_btn.setEnabled(self.current is not None and not self.busy)
        self.extract_btn.setEnabled(self.pdf_path is not None and not self.busy)
        self.candidates.setEnabled(not self.busy)
        self.library.setEnabled(not self.busy)
        self.tabs.setEnabled(self.current is not None and not self.busy)
        self.review_check.setEnabled(self.current is not None and not self.busy)
        self.assumptions_check.setEnabled(self.current is not None and not self.busy)

    def validate_current(self):
        try:
            p = self.collect(); result = validate(p,self.glasses)
            lines = ['校验通过：可导入 Zemax。' if result.ready else '校验未通过：请处理以下问题。', '']
            for issue in result.issues: lines.append(f'[{issue.severity.upper()}] {issue.path}\n{issue.message}\n')
            if any(i.code in ('SOURCE_REVIEW', 'ASSUMPTIONS') for i in result.issues):
                lines.insert(1, '这是完整核对校验；可直接点击“导入 Zemax”，在提示框确认默认设置和未完成核对的状态后继续。\n')
            lines.append('\n材料决策')
            for d in result.material_decisions: lines.append(f'面 {d["surface"]} · {d["mode"]} · {d["reason"]}')
            self.report.setPlainText('\n'.join(lines)); self.tabs.setCurrentWidget(self.report_tab)
            self.ready = result.ready; self.update_actions()
            self.status.setText('校验通过，可以导入 Zemax。' if result.ready else '校验未通过，请核对缺失或冲突的数据。')
            return p if result.ready else None
        except Exception as exc:
            self.ready = False; self.update_actions(); self.error(str(exc)); return None

    def save(self):
        try: p = self.collect()
        except Exception as exc: self.error(str(exc)); return False
        path, _ = QFileDialog.getSaveFileName(self,'保存标准处方',str(ROOT/'output'/'drafts'/'prescription.json'),'JSON (*.json)')
        if not path: return False
        try:
            save_prescription(p,Path(path)); self.dirty = False
            self.status.setText('已保存：'+path); return True
        except Exception as exc: self.error(str(exc)); return False

    def add_surface(self):
        try:
            p = self.collect(); p.surfaces.append(Surface(source_id=str(len(p.surfaces)+1)))
            self.replace_current(p); self.mark_dirty()
        except Exception as exc: self.error(str(exc))

    def remove_surface(self):
        row = self.surfaces.currentRow()
        if row < 0: return
        try:
            p = self.collect(); del p.surfaces[row]
            self.replace_current(p); self.mark_dirty()
        except Exception as exc: self.error(str(exc))

    def replace_current(self,p):
        index = self.candidates.currentIndex()
        if 0 <= index < len(self.prescriptions): self.prescriptions[index] = p
        self.populate(p)

    def refresh_json(self):
        if self.json_pending:
            self.error('请先应用 JSON 修改，或手动恢复 JSON 内容；不会覆盖未应用的编辑。'); return
        try:
            p = self.collect(); self.loading = True
            self.json_editor.setPlainText(p.model_dump_json(indent=2))
        except Exception as exc: self.error(str(exc))
        finally: self.loading = False

    def apply_json(self):
        try:
            p = Prescription.model_validate_json(self.json_editor.toPlainText())
            p.review_complete = False; p.assumptions_accepted = False
            self.replace_current(p); self.mark_dirty(); self.status.setText('JSON 修改已应用，请重新核对。')
        except Exception as exc: self.error(str(exc))

    def start_task(self, fn, callback):
        if self.busy: return
        self.busy = True; self.update_actions(); self.progress.setRange(0,0); self.progress.show()
        self.task = Task(fn,self)
        self.task.progress.connect(self.status.setText)
        self.task.succeeded.connect(callback)
        self.task.failed.connect(self.error)
        self.task.finished.connect(self.task_finished)
        self.task.start()

    def task_finished(self):
        self.busy = False; self.progress.hide(); self.update_actions()
        if self.task: self.task.deleteLater(); self.task = None

    def extract(self):
        if not self.pdf_path or not self.confirm_discard(): return
        try: pages = parse_pages(self.pages.text())
        except ValueError as exc: self.error(str(exc)); return
        path, ocr = self.pdf_path, self.ocr.isChecked()
        self.status.setText('正在读取 PDF…')
        def complete(result):
            ps = [Prescription.model_validate(p) for p in result['prescriptions']]
            self.set_prescriptions(ps)
            self.status.setText(f'识别完成 · {len(ps)} 个候选实施例 · 请逐项核对原文')
        self.start_task(lambda progress: extract_pdf(path,pages,ocr,progress),complete)

    def export(self):
        try:
            p = self.collect()
            plan = prepare_import(p, self.glasses)
            if not plan.report.ready:
                self.report.setPlainText('以下数据问题需修正后才能建立镜头：\n\n'+'\n\n'.join(
                    i.message for i in plan.report.issues if i.severity=='error'))
                self.tabs.setCurrentWidget(self.report_tab)
                self.status.setText('请修正镜头数据；未识别的口径、视场和波长会跳过写入。')
                return
            import_settings = {'confirmed':False, 'overrides':{}}
            if plan.requires_confirmation:
                import_settings = self.confirm_import(p)
                if import_settings is None: return
        except Exception as exc:
            self.error(str(exc)); return
        directory = QFileDialog.getExistingDirectory(self,'选择 .zmx 导出目录（将在其中创建独立子文件夹）',str(ROOT))
        if not directory: return
        output = Path(directory)/unique_output('zemax').name
        def complete(result):
            self.last_output = Path(result['output_directory']); self.output_btn.setEnabled(True)
            ok = result.get('write_verified',False)
            trace = result.get('optical_checks', {})
            optical_warning = ok and not trace.get('skipped') and not trace.get('ray_trace_passed', False)
            message = 'Zemax .zmx 写入完成，保存后回读一致。' if ok else '已生成结果，但回读有差异，请检查报告。'
            provisional = result.get('import_settings',{}).get('has_provisional_settings',False)
            if provisional:
                message += '\n已导入。缺失外部参数跳过写入；采用值与跳过项见 import_settings.json，原始数据见 original.json。'
            if result.get('lens_file'):
                message += '\n镜头文件：' + result['lens_file']
            if trace.get('skipped'):
                message += '\n外部参数不完整，光学检查已跳过。'
            if optical_warning:
                message += '\n光学检查未通过：存在追迹错误、遮拦或检查未完成。写入一致不代表已复现全视场像质，请查看下方 optical_checks。'
            self.report.setPlainText(message+'\n\n'+json.dumps(result,ensure_ascii=False,indent=2))
            self.tabs.setCurrentWidget(self.report_tab)
            self.status.setText(('写入一致 · 光学检查需复核' if optical_warning else '导入完成' if ok else '导入需要检查')+(' · 详见导入记录' if provisional else '')+' · '+str(self.last_output))
        self.start_task(lambda progress: run_isolated('export',{'prescription':p.model_dump(),
            'import_settings':import_settings,'output':str(output)},progress),complete)

    def confirm_import(self, p):
        dialog = ImportDialog(p, self.glasses, self)
        if dialog.exec() != QDialog.DialogCode.Accepted: return None
        return {'confirmed':True, 'overrides':dialog.overrides}

    def doctor(self):
        def complete(result):
            QMessageBox.information(self,'Zemax 连接成功',f'API 许可证有效。\nOpticStudio 版本：{result["version"]}\n材料记录：{len(self.glasses):,}')
            self.status.setText('Zemax API 连接成功')
        self.start_task(lambda progress: run_isolated('doctor',{},progress),complete)

    def configure(self):
        dialog = QDialog(self); dialog.setWindowTitle('Zemax 与材料目录'); dialog.resize(620,300)
        layout = QVBoxLayout(dialog); form = QFormLayout()
        install = QLineEdit(self.config['zemax_install']); row = QHBoxLayout(); row.addWidget(install)
        def choose():
            path = QFileDialog.getExistingDirectory(dialog,'选择包含 ZOSAPI.dll 的安装目录',install.text())
            if path: install.setText(path)
        row.addWidget(button('浏览',choose)); form.addRow('OpticStudio 安装目录',row)
        catalogs = QPlainTextEdit('\n'.join(self.config['catalog_dirs'])); form.addRow('AGF 材料目录\n（每行一个）',catalogs)
        layout.addLayout(form); layout.addWidget(QLabel('留空材料目录时自动发现。识别功能可在没有 Zemax 的电脑上使用。'))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted: return
        try:
            values = dict(self.config,zemax_install=install.text().strip(),catalog_dirs=[x.strip() for x in catalogs.toPlainText().splitlines() if x.strip()])
            (ROOT/'config.local.json').write_text(json.dumps(values,ensure_ascii=False,indent=2),encoding='utf-8')
            self.config = settings(); self.glasses = read_catalogs(self.config['catalog_dirs']); self.ready=False; self.update_actions()
            self.status.setText(f'配置已保存 · {len(self.glasses):,} 条材料记录')
        except Exception as exc: self.error(str(exc))

    def open_output(self):
        if self.last_output: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_output)))

    def error(self,message):
        self.status.setText('操作未完成 · '+message.splitlines()[0][:100])
        QMessageBox.warning(self,'请检查',message)

    def closeEvent(self,event):
        if self.busy:
            QMessageBox.information(self,'任务进行中','请等待当前识别或导入任务结束后关闭软件。')
            event.ignore(); return
        if self.confirm_discard(): event.accept()
        else: event.ignore()


def launch():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('Patent2Zemax'); app.setOrganizationName('Patent2Zemax')
    apply_theme(app)
    window = Window(); window.show()
    def exception_handler(kind,value,tb):
        log = ROOT/'output'/'desktop-error.log'; log.parent.mkdir(parents=True,exist_ok=True)
        with log.open('a',encoding='utf-8') as stream: traceback.print_exception(kind,value,tb,file=stream)
        window.error(f'{value}\n日志：{log}')
    sys.excepthook = exception_handler
    return app.exec()
