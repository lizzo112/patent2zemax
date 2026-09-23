"""Native, per-export confirmation of provisional system settings."""
import json

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPlainTextEdit,
    QDialogButtonBox,
)

from .import_plan import prepare_import
from .ray_aiming import ray_aiming_settings


class ImportDialog(QDialog):
    def __init__(self, prescription, glasses, parent=None):
        super().__init__(parent)
        self.setWindowTitle('导入提示')
        self.resize(780, 620)
        self.original, self.glasses = prescription, glasses
        self.plan = prepare_import(prescription, glasses)
        self.overrides = {}
        self.inputs = {}
        layout = QVBoxLayout(self)
        intro = QLabel('已识别参数直接写入；缺少的口径、视场和波长不写入，无需补填。\n'
                       '材料直接使用折射率、阿贝数或材料牌号，无须确认谱线。')
        intro.setWordWrap(True); layout.addWidget(intro)
        details = QPlainTextEdit(); details.setReadOnly(True)
        lines = [ray_aiming_settings(self.plan.prescription)['reason']]
        if self.plan.skipped:
            names = {'aperture':'口径', 'fields':'视场', 'wavelengths':'波长'}
            lines.append('本次跳过：'+'、'.join(names[k] for k in self.plan.skipped)+'。Zemax 新建镜头自身的初始设置将保留，不代表专利参数。')
        model_defaults = []
        for change in self.plan.changes:
            if change['path'].startswith('surfaces.'):
                model_defaults.append(change['reason'].split('：')[0])
            else:
                lines.append(change['reason']+'\n原值：'+json.dumps(change['before'],ensure_ascii=False)
                             +' → 拟用值：'+json.dumps(change['after'],ensure_ascii=False))
        if model_defaults:
            lines.append('Model 材料 dPgF 统一采用 0：'+ '、'.join(model_defaults))
        if prescription.assumptions:
            lines.append('已有建模假设：\n'+'\n'.join(prescription.assumptions))
        messages = list(dict.fromkeys(i.message for i in self.plan.report.issues))
        lines.extend(messages)
        details.setPlainText('\n\n'.join(lines)); layout.addWidget(details, 1)
        self.error_label = QLabel(); self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet('color:#a12b2b;'); layout.addWidget(self.error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('继续导入')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('取消')
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        try:
            overrides = {}
            plan = prepare_import(self.original, self.glasses)
            errors = [i.message for i in plan.report.issues if i.severity=='error']
            if errors:
                raise ValueError('\n'.join(errors))
            self.plan, self.overrides = plan, overrides
        except Exception as exc:
            self.error_label.setText(str(exc)); return
        super().accept()
