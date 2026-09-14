import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from patent2zemax.catalogs import Glass, decide, read_catalogs
from patent2zemax.models import Material, Prescription, number
from patent2zemax.validation import normalized_mm, validate
from patent2zemax.zemax import compare

ROOT=Path(__file__).resolve().parent.parent


@pytest.fixture
def demo():
    return Prescription.model_validate_json((ROOT/'examples/demo.json').read_text(encoding='utf-8'))


@pytest.fixture
def glasses():
    return [Glass('N-BK7','SCHOTT',1.5168,64.17,'test.agf')]


@pytest.mark.parametrize('text,value', [('‑2.76786E‑008',-2.76786e-8),('−1.25×10^−4',-1.25e-4),('1.2D-03',.0012),('０．１２３',.123),('.5',.5),('1E+3',1000)])
def test_numeric_normalization(text,value):
    assert number(text)==pytest.approx(value)


@pytest.mark.parametrize('text',['1.7440O2','S.OO','1/2','1.0±5%','1.2mm','NaN','1E999',True])
def test_ambiguous_numbers_never_guessed(text):
    with pytest.raises(ValueError):
        number(text)


def test_infinity_is_explicit():
    assert number('∞',infinity=True)=='Infinity'
    with pytest.raises(ValueError):
        number('Infinity')


def test_demo_ready(demo,glasses):
    report=validate(demo,glasses)
    assert report.ready
    assert [x['mode'] for x in report.material_decisions]==['fixed','air','model','air']


def test_catalog_duplicate_blocks(glasses):
    m=Material(mode='auto',name='N-BK7')
    assert decide(m,glasses+[Glass('N-BK7','OTHER',1.5168,64.17,'other.agf')])['mode']=='unresolved'
    m.catalog='SCHOTT'
    assert decide(m,glasses)['mode']=='fixed'


def test_catalog_conflict_no_nearest_match(glasses):
    assert decide(Material(mode='auto',name='N-BK7',nd=1.62),glasses)['mode']=='unresolved'
    assert decide(Material(mode='auto',name='BK7-N'),glasses)['mode']=='unresolved'


def test_agf_encodings(tmp_path):
    for enc,name in [('utf-8','CAT1'),('utf-16','CAT2')]:
        (tmp_path/f'{name}.AGF').write_text('NM TEST 2 0 1.51 61.2 0 1\n',encoding=enc)
    assert len(read_catalogs([str(tmp_path)]))==2


@pytest.mark.parametrize('change,code', [
    (lambda p:setattr(p,'review_complete',False),'SOURCE_REVIEW'),
    (lambda p:setattr(p.system,'units',None),'UNITS'),
    (lambda p:setattr(p.system,'object_distance',None),'OBJECT'),
    (lambda p:setattr(p.surfaces[0],'is_stop',False),'STOP_COUNT'),
    (lambda p:setattr(p.surfaces[1],'is_stop',True),'STOP_COUNT'),
    (lambda p:setattr(p.surfaces[1],'radius',0),'ZERO_RADIUS'),
    (lambda p:setattr(p.surfaces[1],'thickness',None),'THICKNESS'),
    (lambda p:setattr(p.surfaces[2],'conic',None),'CONIC'),
    (lambda p:p.surfaces[2].coefficients.pop(6),'COEFFICIENTS'),
    (lambda p:p.surfaces[2].coefficients.update({18:1e-18}),'UNSUPPORTED_ORDER'),
    (lambda p:setattr(p.surfaces[2],'formula','unknown'),'FORMULA'),
    (lambda p:setattr(p.surfaces[2].material,'basis','e'),'MATERIAL'),
    (lambda p:setattr(p.surfaces[2].material,'dpgf',None),'DPGF'),
    (lambda p:setattr(p.system.wavelengths[0],'value',10),'MODEL_SPECTRUM'),
])
def test_missing_or_unsupported_blocks(demo,glasses,change,code):
    change(demo)
    report=validate(demo,glasses)
    assert not report.ready
    assert code in [x.code for x in report.issues]


def test_unit_scaling_preserves_sag(demo):
    demo.system.units='cm'
    q=normalized_mm(demo)
    assert q.surfaces[0].radius==300
    assert q.system.aperture_value==40
    assert q.surfaces[2].coefficients[4]==pytest.approx(1e-9)
    assert q.surfaces[2].coefficients[6]==pytest.approx(-2e-14)
    r_cm=.2
    original=sum(a*r_cm**n for n,a in demo.surfaces[2].coefficients.items())
    actual=sum(a*(r_cm*10)**n for n,a in q.surfaces[2].coefficients.items())
    assert actual==pytest.approx(original*10)
    assert demo.system.units=='cm'


def test_readback_detects_small_coefficient_and_solve_changes():
    expected={'coefficients':{'14':1e-16},'material':{'solve':'MaterialModel','vary':[False,False,False]}}
    actual={'coefficients':{'14':-1e-16},'material':{'solve':'Fixed','vary':[False,True,False]}}
    assert len(compare(expected,actual))==3


def test_json_rejects_nonfinite_and_unknown_fields(demo):
    data=demo.model_dump()
    data['surfaces'][0]['radius']=float('nan')
    with pytest.raises(ValidationError):
        Prescription.model_validate(data)
    data=demo.model_dump()
    data['run_shell']='anything'
    with pytest.raises(ValidationError):
        Prescription.model_validate(data)
