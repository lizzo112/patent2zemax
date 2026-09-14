from __future__ import annotations

import math

from .catalogs import decide
from .models import Issue, Prescription, ValidationReport


SCALE = {'mm': 1, 'cm': 10, 'm': 1000, 'inch': 25.4}


def validate(p: Prescription, glasses=()) -> ValidationReport:
    issues = []
    decisions = []

    def add(code, path, message, severity='error'):
        issues.append(Issue(code=code, path=path, message=message, severity=severity))

    sys = p.system
    for conflict in p.source_conflicts:
        add('SOURCE_CONFLICT','source_conflicts',conflict)
    if not p.review_complete:
        add('SOURCE_REVIEW', 'review_complete', '识别草稿需逐项核对原文；确认后勾选“已核对原文”')
    if p.assumptions and not p.assumptions_accepted:
        add('ASSUMPTIONS', 'assumptions_accepted', '请检查并接受列出的建模假设')
    if sys.units is None:
        add('UNITS', 'system.units', '缺少长度单位')
    if sys.object_distance is None:
        add('OBJECT', 'system.object_distance', '缺少物距，不能默认无穷远')
    elif sys.object_distance != 'Infinity' and sys.object_distance <= 0:
        add('OBJECT_RANGE', 'system.object_distance', '第一版支持正实物距或 Infinity')
    if not sys.wavelengths:
        add('WAVELENGTHS', 'system.wavelengths', '缺少工作波长（单位 μm）')
    if not 1 <= sys.primary_wave <= len(sys.wavelengths):
        add('PRIMARY', 'system.primary_wave', '主波长编号超出波长列表')
    for i, w in enumerate(sys.wavelengths):
        if w.value <= 0 or w.weight < 0:
            add('WAVE_RANGE', f'system.wavelengths.{i}', '波长必须大于零，权重不得为负')
    if sys.wavelengths and not any(w.weight > 0 for w in sys.wavelengths):
        add('WAVE_WEIGHT', 'system.wavelengths', '至少一个波长权重应大于零')
    if sys.field_type is None or not sys.fields:
        add('FIELDS', 'system.fields', '缺少明确的视场类型或视场数据')
    if sys.field_type == 'object_height' and sys.object_distance == 'Infinity':
        add('FIELD_OBJECT', 'system.field_type', '无穷远物距不能使用物高视场')
    for i, f in enumerate(sys.fields):
        if f.weight < 0 or (sys.field_type == 'angle' and (abs(f.x) >= 90 or abs(f.y) >= 90)):
            add('FIELD_RANGE', f'system.fields.{i}', '视场角应在 ±90° 内，权重不得为负')
    if sys.aperture_type is None:
        add('APERTURE', 'system.aperture_type', '缺少系统孔径类型')
    elif sys.aperture_type != 'float_stop' and (sys.aperture_value is None or sys.aperture_value <= 0):
        add('APERTURE_VALUE', 'system.aperture_value', '缺少有效的系统孔径值')
    if sys.aperture_type == 'object_na' and sys.aperture_value is not None and sys.aperture_value > 1:
        add('NA_RANGE', 'system.aperture_value', '当前支持空气物方，NA 不得大于 1')
    if not p.surfaces:
        add('NO_SURFACES', 'surfaces', '未识别到完整处方表')
    if sum(s.is_stop for s in p.surfaces) != 1:
        add('STOP_COUNT', 'surfaces', '必须明确且仅有一个光阑面')
    ids = [s.source_id for s in p.surfaces]
    if p.document_id and ids and all(x.isdigit() for x in ids):
        if [int(x) for x in ids] != list(range(1,len(ids)+1)):
            add('SURFACE_SEQUENCE','surfaces','识别出的面号不从 1 连续递增，可能漏行或混入另一实施例；请核对完整处方')
    if len(set(ids)) != len(ids):
        add('DUPLICATE_ID', 'surfaces', '原始面号重复，请检查跨页或实施例合并')
    for i, s in enumerate(p.surfaces):
        path = f'surfaces.{i}'
        if s.kind == 'unknown':
            add('SURFACE_TYPE', path+'.kind', f'面 {s.source_id} 的面型未确认')
        if s.radius is None:
            add('RADIUS', path+'.radius', '缺少曲率半径；平面请填 Infinity')
        elif s.radius == 0:
            add('ZERO_RADIUS', path+'.radius', '零半径有歧义；平面必须显式填 Infinity')
        if s.thickness is None:
            add('THICKNESS', path+'.thickness', '缺少到下一面（或像面）的厚度/间隔')
        elif s.thickness < 0:
            add('NEGATIVE_THICKNESS', path+'.thickness', '第一版不自动处理负间隔，请核对坐标和光阑位置')
        if s.semi_diameter is not None and s.semi_diameter <= 0:
            add('SEMI_DIAMETER', path+'.semi_diameter', '半口径必须大于零')
        if s.is_stop and sys.aperture_type == 'float_stop' and s.semi_diameter is None:
            add('STOP_DIAMETER', path+'.semi_diameter', '按光阑尺寸定义孔径时必须提供光阑半口径')
        if s.kind == 'standard' and (s.coefficients or s.conic not in (None, 0)):
            add('SPHERE_ASPHERE', path, '球面含有非球面系数或非零 k，不能丢弃这些参数')
        if s.kind == 'even_asphere':
            if s.formula != 'even_sag':
                add('FORMULA', path+'.formula', '非球面公式尚未确认是非归一化偶次 sag 公式')
            if s.conic is None:
                add('CONIC', path+'.conic', '非球面缺少 k，不能默认为零')
            if not s.expected_orders:
                add('ORDERS', path+'.expected_orders', '需明确公式的幂次，例如 [4,6,8,10,12,14]')
            missing = set(s.expected_orders)-s.coefficients.keys()
            if missing:
                add('COEFFICIENTS', path+'.coefficients', f'缺少系数: {sorted(missing)}，请勿把漏识别当成零')
            if any(n not in range(2, 17, 2) for n in set(s.expected_orders) | s.coefficients.keys()):
                add('UNSUPPORTED_ORDER', path+'.coefficients', '当前适配器支持 A2–A16；其他阶数需扩展面型，禁止截断')
            if s.radius not in (None, 'Infinity', 0) and s.conic is not None and s.semi_diameter:
                if 1-(1+s.conic)*(s.semi_diameter/s.radius)**2 < 0:
                    add('SAG_DOMAIN', path, '给定口径内非球面根号无实数值，请核对 R、k 和口径')
        d = decide(s.material, list(glasses))
        decisions.append({'surface': s.source_id, **d})
        if d['mode'] == 'unresolved':
            add('MATERIAL', path+'.material', d['reason'])
        if d['mode'] == 'model':
            if d['nd'] <= 1 or d['vd'] <= 0:
                add('MODEL_RANGE', path+'.material', 'Model 需要 nd > 1 且 Vd > 0')
            if d['dpgf'] is None:
                add('DPGF', path+'.material.dpgf', '缺少 dPgF；如采用 0，需显式输入并记录建模假设')
            if any(w.value < 0.365 or w.value > 1.014 for w in sys.wavelengths):
                add('MODEL_SPECTRUM', path+'.material', '当前版本不使用 nd/Vd 模型外推紫外或红外材料')
            else:
                add('MODEL_APPROXIMATION', path+'.material', 'Model 是色散近似，不能保证恢复真实材料的完整色散', 'warning')
    if p.surfaces and decisions[-1]['mode'] not in ('air', 'unresolved'):
        add('IMAGE_MEDIUM', 'surfaces', '当前版本仅支持空气像方；请补齐最后介质的出射面')
    if any(s.semi_diameter is None for s in p.surfaces):
        add('AUTO_APERTURES', 'surfaces', '未给定的表面半口径由 Zemax 自动计算，不能用于还原机械口径', 'warning')
    return ValidationReport(ready=not any(i.severity == 'error' for i in issues), issues=issues,
                            material_decisions=decisions,
                            summary={'surfaces': len(p.surfaces), 'aspheres': sum(s.kind == 'even_asphere' for s in p.surfaces),
                                     'stops': sum(s.is_stop for s in p.surfaces)})


def normalized_mm(p: Prescription) -> Prescription:
    """Scale sag coefficients with dimensions L^(1-order), not like radii."""
    q = p.model_copy(deep=True)
    scale = SCALE[q.system.units]
    q.system.units = 'mm'
    if q.system.object_distance not in (None, 'Infinity'):
        q.system.object_distance *= scale
    if q.system.aperture_type == 'epd' and q.system.aperture_value is not None:
        q.system.aperture_value *= scale
    if q.system.field_type in ('image_height', 'object_height'):
        for f in q.system.fields:
            f.x *= scale
            f.y *= scale
    for key in ('efl', 'bfl', 'ttl', 'image_height'):
        if key in q.system.targets:
            q.system.targets[key] *= scale
    for s in q.surfaces:
        if s.radius not in (None, 'Infinity'):
            s.radius *= scale
        if s.thickness is not None:
            s.thickness *= scale
        if s.semi_diameter is not None:
            s.semi_diameter *= scale
        s.coefficients = {n: a*scale**(1-n) for n, a in s.coefficients.items()}
    return q
