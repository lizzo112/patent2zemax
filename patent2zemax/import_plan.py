"""Prepare an export copy; never turn defaults into patent source evidence."""
from dataclasses import dataclass

from .catalogs import decide
from .models import Prescription, Source, ValidationReport
from .validation import validate


@dataclass
class ImportPlan:
    prescription: Prescription
    changes: list[dict]
    report: ValidationReport
    requires_confirmation: bool
    skipped: dict


def prepare_import(original: Prescription, glasses=(), overrides=None) -> ImportPlan:
    data = original.model_dump()
    spec = data['system']
    changes = []

    def set_default(key, value, reason):
        spec[key] = value
        changes.append(dict(path='system.'+key, before=original.system.model_dump()[key],
                            after=value, reason=reason))

    if spec['object_distance'] is None:
        set_default('object_distance', 'Infinity', '未提供物距，采用无穷远')
    if overrides:
        raise ValueError('导入时不再补填外部参数，请在处方编辑页修改已知数据')
    stops = [s for s in original.surfaces if s.is_stop]
    if spec['aperture_type'] is None and len(stops)==1 and stops[0].semi_diameter is not None and stops[0].semi_diameter>0:
        set_default('aperture_type', 'float_stop', '已知光阑半口径，使用光阑尺寸定义系统孔径')
    for change in changes:
        key = change['path'].split('.')[1]
        spec['sources'][key] = Source(origin='derived' if key=='aperture_type' else 'assumption', raw=change['reason']).model_dump()

    for i, surface in enumerate(original.surfaces):
        decision = decide(surface.material, list(glasses))
        if decision['mode'] == 'model' and surface.material.dpgf is None:
            data['surfaces'][i]['material']['dpgf'] = 0
            data['surfaces'][i]['sources']['material.dpgf'] = Source(
                origin='assumption', raw='Model 材料未提供 dPgF，采用 0').model_dump()
            changes.append(dict(path=f'surfaces.{i}.material.dpgf', before=None, after=0,
                                reason=f'面 {surface.source_id}：直接输入折射率和阿贝数，dPgF 采用 0'))
    p = Prescription.model_validate(data)
    report = validate(p, glasses, for_import=True)
    skipped = skipped_parameters(p)
    return ImportPlan(p, changes, report, bool(skipped or changes or not original.review_complete
        or (original.assumptions and not original.assumptions_accepted)), skipped)


def skipped_parameters(p):
    system = p.system
    skipped = {}
    if system.aperture_type is None or (system.aperture_type != 'float_stop' and system.aperture_value is None) or (system.aperture_type == 'float_stop' and any(s.is_stop and s.semi_diameter is None for s in p.surfaces)):
        skipped['aperture'] = ['aperture_type', 'aperture_value']
    if not system.fields or system.field_type is None:
        skipped['fields'] = ['field_type', 'fields']
    if not system.wavelengths:
        skipped['wavelengths'] = ['wavelengths', 'primary_wave']
    return skipped
