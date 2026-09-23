import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from patent2zemax.models import Prescription, FieldPoint
from patent2zemax.parameters import enrich_system
from patent2zemax.parameter_ocr import refine_parameter_rows
from patent2zemax.parser import parse_document
from patent2zemax.ray_aiming import ray_aiming_settings
from patent2zemax.zemax import canonical, compare


@pytest.mark.parametrize('label',['Fno','FNO','F No.','F.No.','F/#','F#','F-number','F number','光圈','F数'])
def test_fno_spellings_and_key_value_tables(label):
    p=Prescription()
    enrich_system(p,[(9,dict(type='table',rows=[['EFL','4.2'],[label,'2.35']],bbox=[0,0,90,40],origin='pdf_text'))])
    assert p.system.aperture_type=='image_fno' and p.system.aperture_value==2.35
    assert p.system.sources['aperture_value'].page==9


@pytest.mark.parametrize('text',['Fno≤1.85','Fno < 1.85','Fno 1.8.5','Fno 1.8S','Fno 1,85','Fno 1.85-2.8','Fno 1.85 to 2.8'])
def test_limits_ranges_and_damaged_numbers_do_not_become_fno(text):
    p=Prescription()
    enrich_system(p,[(9,dict(type='text',text=text,bbox=[0,0,90,40],origin='ocr'))])
    assert p.system.aperture_value is None


def test_conflicting_fno_values_are_not_silently_overwritten():
    p=Prescription()
    enrich_system(p,[(9,dict(type='text',text='Fno=1.85\nFno=2.0',bbox=[0,0,90,40],origin='ocr'))])
    assert p.system.aperture_value is None and p.source_conflicts


def test_high_resolution_parameter_row_recovers_decimal_from_image(tmp_path):
    from PIL import Image
    image=Image.open(Path(__file__).parent/'fixtures/us2013-fno-row.png').convert('RGB')
    class Page:
        width=600; height=800
        def crop(self,box): return self
        def to_image(self,resolution):
            assert resolution==600
            return SimpleNamespace(original=image)
    b=dict(type='ocr',rows=[['Fno','1.8.5']],bbox=[130,290,235,300],origin='ocr')
    refine_parameter_rows(Page(),[b],tmp_path,4)
    assert b['rows']==[['Fno','1.85']]
    assert b['parameter_ocr']['original']=='1.8.5'


def test_two_us2013_examples_keep_distinct_fno_values_after_refinement(tmp_path):
    import pdfplumber
    patent=Path(__file__).parents[1]/'专利/L1/US20130063829A1.pdf'
    if not patent.exists():pytest.skip('Local patent not distributed')
    doc=json.loads((Path(__file__).parent/'fixtures/us20130063829a1-extracted.json').read_text(encoding='utf-8'))
    with pdfplumber.open(patent) as pdf:
        for page in doc['pages']:
            refine_parameter_rows(pdf.pages[page['page']-1],page['blocks'],tmp_path,page['page'])
    ps=parse_document(doc)
    assert [p.system.aperture_value for p in ps]==[1.85,1.83]
    assert all(p.system.aperture_type=='image_fno' for p in ps)
    assert [len(p.surfaces) for p in ps]==[13,13]


@pytest.mark.parametrize('angle,mode',[(59.999,'Off'),(60,'Off'),(60.000001,'Real'),(127.88,'Real')])
def test_strict_full_angle_boundary(angle,mode):
    p=Prescription();p.system.targets['full_fov']=angle
    assert ray_aiming_settings(p)['mode']==mode


@pytest.mark.parametrize('angle,mode',[(30,'Off'),(-30,'Off'),(30.000001,'Real'),(-63.94,'Real')])
def test_angle_field_is_a_half_angle(angle,mode):
    p=Prescription();p.system.field_type='angle';p.system.fields=[FieldPoint(y=angle)]
    decision=ray_aiming_settings(p)
    assert decision['mode']==mode and decision['full_fov']==2*abs(angle)


def test_diagonal_angle_and_explicit_half_fov():
    p=Prescription();p.system.field_type='angle';p.system.fields=[FieldPoint(x=25,y=25)]
    assert ray_aiming_settings(p)['mode']=='Real'
    p=Prescription();p.system.targets['half_fov']=31
    assert ray_aiming_settings(p)['full_fov']==62


def test_image_height_and_ambiguous_reported_fov_are_not_angles():
    p=Prescription();p.system.field_type='image_height';p.system.fields=[FieldPoint(y=100)]
    p.system.targets['reported_fov']=115
    assert ray_aiming_settings(p)['mode']=='Off' and ray_aiming_settings(p)['full_fov'] is None
    p.system.targets['full_fov']=115
    assert ray_aiming_settings(p)['mode']=='Real'


def test_readback_includes_ray_aiming_and_detects_failure_to_enable():
    p=Prescription();p.system.targets['full_fov']=90
    expected=canonical(p,[])
    assert expected['system']['ray_aiming']=='Real'
    actual=json.loads(json.dumps(expected));actual['system']['ray_aiming']='Off'
    assert len(compare(expected,actual))==1
