"""Recorded image extraction, verified against Tables 1–6, plus layout variants."""
import json
from pathlib import Path

import pytest

from patent2zemax.parser import parse_document
from patent2zemax.parameters import enrich_system, formula_notation
from patent2zemax.models import Prescription
from patent2zemax.validation import validate


def recorded():
    return json.loads((Path(__file__).parent/'fixtures/us20250004256-extracted.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('index,count,aspheres,fno,stop',[(0,16,9,1.9,7),(1,16,11,2,7),(2,18,11,1.9,9)])
def test_three_prescriptions(index,count,aspheres,fno,stop):
    ps=parse_document(recorded())
    assert len(ps)==3
    p=ps[index]
    assert len(p.surfaces)==count
    assert [s.source_id for s in p.surfaces]==list(map(str,range(1,count+1)))
    assert p.system.aperture_type=='image_fno' and p.system.aperture_value==fno
    assert [s.source_id for s in p.surfaces if s.is_stop]==[str(stop)]
    assert len([s for s in p.surfaces if s.kind=='even_asphere'])==aspheres
    assert not p.source_conflicts
    assert validate(p,for_import=True).ready
    for s in p.surfaces:
        if s.kind=='even_asphere':
            assert s.formula=='even_sag' and s.conic is not None
            assert s.expected_orders==[4,6,8,10,12,14]
            assert set(s.coefficients)==set(s.expected_orders)


def test_cross_column_coefficients_and_negative_radii():
    a,b,c=parse_document(recorded())
    assert a.surfaces[2].radius==-12.83
    assert b.surfaces[5].radius==-25.96
    assert c.surfaces[15].radius==-14.05
    assert b.surfaces[8].coefficients==dict(zip([4,6,8,10,12,14],[-9.49e-5,-1.67e-5,4.53e-6,0,0,0]))
    assert b.surfaces[13].coefficients==dict(zip([4,6,8,10,12,14],[2.05e-4,1.09e-5,9.05e-7,7.99e-9,-9.25e-10,0]))
    assert c.surfaces[15].coefficients==dict(zip([4,6,8,10,12,14],[-1.17e-3,-2.48e-5,5.98e-6,-8.26e-7,4.76e-8,-1.37e-9]))
    assert [s.conic for s in a.surfaces if s.coefficients]==[0,-3.97,-40.54,3.32,0,1.14,1.3,-6.52,7.84]
    assert [s.conic for s in c.surfaces if s.coefficients]==[0,-5.65,-20.33,-12.32,-1.11,4.53,0,.47,1.16,-6.42,5.49]


@pytest.mark.parametrize('statement,value',[
    ('An F-number of the fixed-focus imaging lens 10a is 1.9.',1.9),
    ('IMH/LT=0.21,andF#=2.0.',2),
    ('and F # = 1.9.',1.9),
    ('F-number ranges from 1.9 to 2.0.',None),
    ('F#=1.9 to 2.0',None),
    ('entrance pupil diameter is greater than 2 mm.',None),
])
def test_narrative_aperture_exact_values_only(statement,value):
    p=Prescription()
    enrich_system(p,[(1,dict(type='text',bbox=[0,0,100,20],origin='ocr',text=statement))])
    assert p.system.aperture_value==value


def test_english_letter_mapping_is_explicit_not_alphabetical_guess():
    text='parameters A-G are 4th, 6th, 8th, 10th, 12th, 14th and 16th order aspheric coefficients. 1-(1+k)'
    known,orders,mapping=formula_notation(text)
    assert known and orders==[4,6,8,10,12,14,16]
    assert mapping==dict(zip('abcdefg',orders))
    assert not formula_notation('K A B C D E F G')[2]
    assert not formula_notation(text.replace('16th','14th'))[2]


def test_ab_subfigures_merge_within_same_figure():
    ps=parse_document(recorded())
    assert [f.y for f in ps[1].system.fields]==[0,15,30,45,60,80]
    assert '5A,5B' in ps[1].system.sources['fields'].raw


def test_missing_ocr_numeric_cell_is_not_zero():
    d=recorded()
    table=next(b for b in d['pages'][1]['blocks'] if b.get('complete_coefficients'))
    table['rows'][2][1]='unresolved:visible ink'
    p=parse_document(d)[0]
    assert 4 not in p.surfaces[2].coefficients
    assert not validate(p,for_import=True).ready


@pytest.mark.parametrize('name,sep,expected',[
    ('19-0',(176.04-157.84)*400/72,[-3.38e-3,-2.92e-3,-1.66e-4,2.01e-4,-1.23e-3]),
    ('20-1',(431.28-413.44)*400/72,[-4.09e-3,-4.15e-3,1.02e-3,-4.60e-4,2.38e-4,-9.49e-5]),
])
def test_real_cells_with_left_aligned_and_centered_headers(name,sep,expected):
    from PIL import Image
    from patent2zemax.scan_matrix import extract_matrix
    from patent2zemax.models import number
    folder=Path(__file__).parent/'fixtures/scanned-matrix'
    rec=json.loads((folder/(name+'.json')).read_text(encoding='utf-8'))
    words=[w for line in rec['lines'] for w in line['words']]
    block=extract_matrix(Image.open(folder/(name+'.png')).convert('RGB'),words,sep,[75,0,345,100],612)
    assert [number(v) for v in block['rows'][2][1:]]==expected
    assert block['layout_column']==0
    assert block['zero_cells']
