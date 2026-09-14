"""Build the manually checked CN112859299A embodiment-1 regression fixture.

Source: PDF pages 8 (equation), 9 (prescription + K/A4-A10), 10 (A12/A14).
The A8 column header is OCR'd as 'as'; its eight values were checked visually.
This script preserves extraction provenance and explicitly records modeling assumptions.
"""
import json
from pathlib import Path

from patent2zemax.models import Prescription, Source, FieldPoint, Wavelength

ROOT=Path(__file__).resolve().parent.parent
data=json.loads((ROOT/'output/cn-rapid-upright.json').read_text(encoding='utf-8'))
p=Prescription.model_validate(data['prescriptions'][0])
expected_radii=[2.545,1.876,'Infinity',-3.869,-3.378,7.985,-8.226,-29.928,3.316,5.097,-7.427,'Infinity','Infinity']
expected_thicknesses=[1.111,3.713,1.317,1.764,.116,3.149,.115,.378,.155,3.692,5.99,.8,.2]
assert [s.radius for s in p.surfaces]==expected_radii
assert [s.thickness for s in p.surfaces]==expected_thicknesses
a8={'1':-5.21970e-5,'2':-2.15771e-4,'4':-1.16800e-5,'5':8.86885e-6,
    '8':1.20146e-5,'9':-1.57326e-4,'10':9.75244e-5,'11':1.16432e-6}
for s in p.surfaces:
    if s.source_id in a8:
        s.coefficients[8]=a8[s.source_id]
        s.sources['a8']=Source(page=9,origin='manual',raw=f'A8 = {a8[s.source_id]:.6E}；原文图片表格人工核对')
    if s.material.mode=='auto':
        s.material.mode='model'
        s.material.basis='d'
        s.material.dpgf=0
        s.sources['material.basis']=Source(page=9,origin='assumption',raw='表2折射率/阿贝数按 nd/Vd 解释')
        s.sources['material.dpgf']=Source(origin='assumption',raw='缺少部分色散资料，dPgF 采用 0')
p.system.units='mm'
p.system.object_distance='Infinity'
p.system.fields=[FieldPoint(x=0,y=0)]
p.system.field_type='angle'
p.system.wavelengths=[Wavelength(value=.4861327),Wavelength(value=.5875618),Wavelength(value=.6562725)]
p.system.primary_wave=2
p.system.aperture_type='image_fno'
p.system.aperture_value=1.45
p.system.targets={'efl':8.06,'ttl':22.5}
p.title='CN112859299A · 第一实施例（人工核对 + 明示假设）'
p.notes=['处方、K、A4–A14 已对照 PDF 第 9、10 页核对；A8 列名需要人工纠正。',
         '这是带明确假设的复现示例，不代表完整恢复原专利的波长、视场和真实材料色散。']
p.assumptions=['物距未在处方表中列出，本示例采用无穷远物方。',
               '工作波长采用 F/d/C 三波长，d 线为主波长；不验证近红外性能。',
               '仅建立轴上视场；不把 CRA 当作视场角。',
               '表2的折射率与阿贝数按 nd/Vd 解释，采用 Model，dPgF=0，所有 Vary 关闭。',
               '未给出的表面半口径由 Zemax 自动计算，不还原机械口径。']
p.assumptions_accepted=True
p.review_complete=True
p.source_conflicts=[]
(ROOT/'examples/cn112859299a-embodiment1-reviewed.json').write_text(p.model_dump_json(indent=2),encoding='utf-8')
print('Reviewed example created')
