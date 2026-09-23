"""Recorded OCR inputs plus layout variants; no patent IDs in production rules."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from patent2zemax.parser import parse_document
from patent2zemax.validation import validate, normalized_mm
from patent2zemax.scan_tables import regions
from test_parser import doc, table


def recorded(name='us7423819'):
    return json.loads((Path(__file__).parent/'fixtures'/f'{name}-extracted.json').read_text(encoding='utf-8'))


RADII = [
    [102.156,25.170,39.466,23.641,-114.239,28.205,89.823,-114.490,37.092,84.105,'Infinity',234.218,16.066,-14.087,5672.997,22.509,-24.653,104.440,-14.241,27.562,-30.500,75.145,-52.804,'Infinity','Infinity'],
    [57.078,20.487,35.994,22.325,-71.057,56.345,71.499,1182.076,33.168,61.950,'Infinity',77.971,-23.519,-24.486,24.529,-13.406,-54.686,47.120,-29.977,-232.955,-23.207,32.953,-34.539,52.754,-112.684,'Infinity','Infinity'],
]
THICKNESSES = [
    [5.43,6.63,3.39,16.55,2.53,76.75,6.10,19.30,3.73,19.16,3,1.20,8.17,1.20,.20,11.57,.20,7.81,1.20,7.51,.20,4.90,25.99,1.05,1.10],
    [7.41,7.18,3.98,23.79,4.66,84.37,2.38,1.41,2.90,26.09,4.79,4.21,.20,3.20,8.64,1.18,.93,5.69,2.06,11.95,5.42,9.67,9.52,6,26.90,1.05,1.10],
]
MATERIALS = [
    [(1.49,57.44),(1.76,40.10),(1.83,37.16),(1.65,33.79),(1.65,33.79),(1.83,42.71),(1.50,81.55),(1.83,37.16),(1.49,70.24),(1.49,70.24),(1.83,37.16),(1.50,81.55),(1.85,23.78),(1.52,64.14)],
    [(1.49,57.44),(1.72,47.96),(1.81,40.93),(1.74,28.30),(1.67,39.27),(1.49,70.24),(1.83,37.16),(1.49,70.21),(1.80,34.97),(1.50,81.55),(1.61,40.36),(1.83,37.35),(1.50,81.55),(1.76,26.52),(1.52,64.14)],
]
ODD = [
    [.001230589,-.0005951110,-.0001498910,2.076032e-6,6.650830e-8,-1.880886e-9,-4.235721e-12,3.896985e-13,1.438465e-15,-7.076699e-17],
    [.001303240,-.0009738936,-.0001725425,-5.135713e-7,4.444413e-8,-4.507613e-9,3.419737e-11,9.614580e-13,-6.467689e-15,-8.259126e-16],
]


def test_full_prescriptions_and_every_numeric_cell():
    ps = parse_document(recorded())
    assert [len(p.surfaces) for p in ps] == [25,27]
    for i,p in enumerate(ps):
        assert not p.source_conflicts
        assert [s.radius for s in p.surfaces] == RADII[i]
        assert [s.thickness for s in p.surfaces] == THICKNESSES[i]
        assert [(s.material.nd,s.material.vd) for s in p.surfaces if s.material.nd] == MATERIALS[i]
        assert [j for j,s in enumerate(p.surfaces,1) if s.is_stop] == [11]
        assert p.surfaces[10].material.mode == 'air'
        assert p.system.object_distance == 'Infinity'
        assert [w.value for w in p.system.wavelengths] == [.55]
        assert p.system.targets['spectral_min_nm'] == 440
        assert p.system.targets['spectral_max_nm'] == 640
        assert p.system.aperture_type is None  # Missing source data stays missing.
        assert all(s.material.basis == 'unknown' for s in p.surfaces if s.material.nd)
        assert 'SURFACE_SEQUENCE' not in {x.code for x in validate(p).issues}
    assert [s.source_id for s in ps[1].surfaces] == [str(x) for x in [*range(1,12),26,27,*range(12,26)]]
    for s,k,values in zip(ps[0].surfaces[:2],[4.381406,-.596964],
                         [[1.923978e-6,-1.119817e-9,5.066682e-13,-9.348261e-17],[-2.469959e-6,-5.289398e-9,1.430566e-12,-7.725140e-16]]):
        assert s.kind == 'even_asphere' and s.conic == k
        assert s.coefficients == dict(zip([4,6,8,10],values))
    for s,k,values in zip(ps[1].surfaces[:2],[.3923313,-.7410114],ODD):
        assert s.kind == 'odd_asphere' and s.formula == 'odd_sag' and s.conic == k
        assert s.coefficients == dict(enumerate(values,1))


def test_layout_and_numeric_variants_do_not_use_patent_identity():
    d = recorded()
    d.update(name='renamed-lens.pdf',document_id='different')
    for page in d['pages']:
        page['page'] += 30
        for b in page['blocks']:
            b['bbox'] = [v+7 for v in b['bbox']]
    t = next(b for p in d['pages'] for b in p['blocks'] if b['type']=='table')
    t['rows'][1][1] = '123.456'
    # Reorder numeric columns in a structured table and change header aliases.
    columns = [0,4,2,1,3,5]
    t['rows'] = [[r[i] for i in columns] for r in t['rows']]
    t['rows'][0] = ['Surface','Vd','Distance','Radius','nd','Description']
    ps = parse_document(d)
    assert [len(p.surfaces) for p in ps] == [25,27]
    assert ps[0].surfaces[0].radius == 123.456
    assert ps[0].surfaces[0].material.nd == 1.49


def test_missing_middle_coefficient_chunk_blocks_export():
    d = recorded()
    for p in d['pages']:
        p['blocks'] = [b for b in p['blocks'] if not (b['type']=='table' and b['rows'][0] == ['Surface','A4','A5','A6','A7'])]
    p = parse_document(d)[1]
    assert 'COEFFICIENTS' in {x.code for x in validate(p).issues}
    assert 4 not in p.surfaces[0].coefficients


def test_unreadable_order_is_a_blocking_conflict():
    d = recorded()
    t = next(b for p in d['pages'] for b in p['blocks'] if b['type']=='table' and 'A9' in b['rows'][0])
    t['rows'][0][2] = 'unresolved:Ag'
    assert 'SOURCE_CONFLICT' in {x.code for x in validate(parse_document(d)[1]).issues}


@pytest.mark.parametrize('damaged', ['', '7.OE-17'])
def test_missing_last_coefficient_is_not_defaulted_to_zero(damaged):
    d = recorded()
    t = next(b for p in d['pages'] for b in p['blocks'] if b['type']=='table' and b['rows'][0] == ['Surface','A8','A9','A10'])
    t['rows'][1][-1] = damaged
    p = parse_document(d)[1]
    assert 10 in p.surfaces[0].expected_orders
    assert 10 not in p.surfaces[0].coefficients
    assert 'COEFFICIENTS' in {x.code for x in validate(p).issues}


@pytest.mark.parametrize('origin', ['text','ocr'])
def test_numbered_prose_after_header_is_not_a_surface(origin):
    lines = ['Curvature Thickness Refractive index Abbe number', '1 a lens has a radius of 20', '2 where distance is defined']
    blocks = [dict(type='text',origin='pdf_text',bbox=[0,i*10,200,i*10+9],text=t) for i,t in enumerate(lines)]
    if origin == 'ocr':
        blocks = [dict(type='ocr',origin='ocr',bbox=b['bbox'],rows=[b['text'].split()]) for b in blocks]
    assert not parse_document(doc(blocks))[0].surfaces


@pytest.mark.parametrize('offset,width', [(35,180),(120,240),(300,230)])
def test_table_detection_follows_rules_at_different_positions(offset,width):
    scale = 200/72
    img = Image.new('RGB',(int(600*scale),int(800*scale)),'white')
    draw = ImageDraw.Draw(img)
    for y in [150,170,285]:
        draw.line((offset*scale,y*scale,(offset+width)*scale,y*scale),fill='black',width=3)
    page = SimpleNamespace(width=600,height=800,to_image=lambda **_:SimpleNamespace(original=img))
    found = regions(page)
    assert len(found) == 1
    assert found[0]['bbox'][0] == pytest.approx(offset-2,abs=1)
    assert found[0]['bbox'][2] == pytest.approx(offset+width+2,abs=1)


def test_odd_terms_dimension_conversion():
    p = parse_document(recorded())[1]
    p.system.units = 'cm'
    q = normalized_mm(p)
    for order,value in p.surfaces[0].coefficients.items():
        assert q.surfaces[0].coefficients[order] == pytest.approx(value*10**(1-order),abs=1e-40)


def test_another_patent_with_numeric_ids_and_five_columns():
    ps = parse_document(recorded('us20130063829a1'))
    assert [len(p.surfaces) for p in ps] == [13,13]
    expected = [[17.09,6,-42.73,5,29.55,-23.30,19.96,-8.36,9.064,-5.60,-13.13,'Infinity','Infinity'],
                [16.58,6,-63.99,5,23.71,-29.98,18.16,-8.43,8.60,-5.92,-15.48,'Infinity','Infinity']]
    for p,radii in zip(ps,expected):
        assert [s.radius for s in p.surfaces] == radii
        assert not p.source_conflicts
        assert sum(s.material.nd is not None for s in p.surfaces) == 7
