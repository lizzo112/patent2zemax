import copy
import json
from pathlib import Path

import pytest

from patent2zemax.parser import parse_document
from patent2zemax.import_plan import prepare_import
from patent2zemax.curvature_tables import assignment_number_image


def recorded():
    return json.loads((Path(__file__).parent/'fixtures/us3489488-curvature.json').read_text(encoding='utf-8'))


CURVES=[[1.7433,.5899,3.2451,0,4.9275,-4.7600,-2.2715,-3.0594,0,-2.3640],
        [1.9474,.6907,3.3762,0,4.7964,-4.9244,0,-3.0554,0,-2.1105]]
THICKNESSES=[[.045,.002,.0954,.085,.0393,.2062,.0347,.055,.002,.045,.5604],
             [.037,.002,.080,.0785,.0629,.2107,.0469,.0528,.002,.042,.5204]]
MATERIALS=[[(1.62041,60.29),(1.62041,60.29),(1.62004,36.10),(1.62004,36.10),(1.62041,60.29),(1.62041,60.29)],
           [(1.62041,60.29),(1.62041,60.29),(1.62004,36.10),(1.60562,43.92),(1.6228,56.88),(1.6228,56.88)]]


def test_original_patent_two_examples_every_value_and_stop():
    ps=parse_document(recorded())
    assert len(ps)==2
    for i,p in enumerate(ps):
        assert len(p.surfaces)==11 and not p.source_conflicts
        assert [j for j,s in enumerate(p.surfaces) if s.is_stop]==[5]
        assert [s.radius for s in p.surfaces if not s.is_stop]==[
            'Infinity' if c==0 else pytest.approx(1/c) for c in CURVES[i]]
        assert [s.thickness for s in p.surfaces]==THICKNESSES[i]
        assert [(s.material.nd,s.material.vd) for s in p.surfaces if s.material.nd]==MATERIALS[i]
        assert p.system.aperture_type=='image_fno' and p.system.aperture_value==4
        assert p.system.fields[-1].y==[10,15][i]
        assert p.system.units=='mm' and p.system.targets['efl']==1
        assert any('归一化' in a for a in p.assumptions)
        assert not p.review_complete and prepare_import(p).report.ready


def test_renamed_patent_changed_values_and_locations():
    d=recorded();d['name']='different-optics.pdf';d['document_id']='independent'
    for pg in d['pages']:
        for b in pg['blocks']:
            b['bbox']=[v+3 for v in b['bbox']]
            for group in ('curves','media'):
                for row in b[group]:row['y']+=3
            if any(c['value']==1.7433 for c in b['curves']):
                b['curves'][0]['value']=2.5
    ps=parse_document(d)
    assert ps[0].surfaces[0].radius==.4
    assert ps[1].surfaces[0].radius==pytest.approx(1/1.9474)


def test_repeated_table_conflict_is_not_silently_overwritten():
    d=recorded()
    b=d['pages'][2]['blocks'][1]
    b['curves'][0]['value']=3.0
    ps=parse_document(d)
    assert any('不一致' in c for p in ps for c in p.source_conflicts)
    assert not prepare_import(ps[0]).report.ready


def test_missing_first_interface_blocks_instead_of_shifting_materials():
    d=recorded()
    for pg in d['pages']:
        for b in pg['blocks']:b['curves'].pop(0)
    assert all(not prepare_import(p).report.ready for p in parse_document(d))


def test_missing_curvature_not_a_plane():
    d=recorded()
    for pg in d['pages']:
        for b in pg['blocks']:b['curves'][0]['value']=None
    for p in parse_document(d):
        assert p.surfaces[0].radius is None
        assert not prepare_import(p).report.ready


def test_no_diagram_or_diagram_text_does_not_invent_stop():
    d=recorded()
    for pg in d['pages']:pg['text']=''
    for p in parse_document(d):
        assert not any(s.is_stop for s in p.surfaces)
        assert p.source_conflicts


def test_four_interfaces_not_hardcoded_six_elements():
    d=recorded();d['pages']=d['pages'][1:2]
    b=d['pages'][0]['blocks'][0]
    b['curves']=[dict(y=y,value=c,raw=f'c={c}') for y,c in [(10,2),(30,-2),(60,1),(80,-1)]]
    b['media']=[dict(y=y,value=v,air=air,nd=None if air else 1.5,vd=None if air else 60,
        raw=f'd={v}',material_raw='Air' if air else '1.5 / 60') for y,v,air in [(20,.1,False),(40,.2,True),(50,.3,True),(70,.1,False)]]
    p=parse_document(d)[0]
    assert len(p.surfaces)==5 and p.surfaces[2].is_stop
    assert p.surfaces[0].radius==.5
    assert p.surfaces[1].thickness==.2 and p.surfaces[2].thickness==.3


def test_image_minus_must_not_become_positive_number():
    from PIL import Image
    import numpy as np
    rgb=np.array(Image.open(Path(__file__).parent/'fixtures/curvature-negative-cell.png').convert('RGB'))
    assert assignment_number_image(rgb,'C10=2.3640') not in ('2.3640','+2.3640')
