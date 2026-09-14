from pathlib import Path

import pytest

from patent2zemax.document import extract_document
from patent2zemax.models import Prescription
from patent2zemax.parser import parse_document
from patent2zemax.validation import validate
from test_parser import doc

ROOT=Path(__file__).resolve().parent.parent


def test_described_scanned_rows_and_repeated_header_do_not_mix_examples():
    lines=['TABLE 1','Radius of Abbe','curvature Interval Refractive number',
           'Object description Surface (mm) (mm) Index (nd) (Vd)',
           'lens L1(meniscus)S1 20.49 1.04 1.77 49.6',
           'aperture stop 14 S2 inf. 0.10','image plane 18 S3 inf. 0.00',
           'Second Embodiment','Radius of Abbe','curvature Interval Refractive number',
           'Object description Surface (mm) (mm) Index (nd) (Vd)',
           'lens L1(meniscus)S1 14.69 0.87 1.77 49.6',
           'aperture stop 14 S2 inf. 0.10','image plane 18 S3 inf. 0.00']
    d=doc([{'type':'ocr','bbox':[0,0,500,700],'origin':'ocr','rows':[[line] for line in lines]}])
    ps=parse_document(d)
    assert len(ps)==2
    assert [len(p.surfaces) for p in ps]==[2,2]
    assert [p.surfaces[0].radius for p in ps]==[20.49,14.69]
    assert all(p.surfaces[1].is_stop for p in ps)


def test_explicit_external_parameters():
    lines=['First Embodiment','EPD: 8','object distance: Infinity','full field of view: 40',
           'wavelengths: 486.13, 587.56, 656.27 nm','Curvature Thickness Refractive Abbe',
           'Surface radius distance index number','1 30 3 1.5168 64.17','2 -30 40','IMG Infinity 0']
    blocks=[{'type':'text','bbox':[0,i*15,500,i*15+14],'origin':'pdf_text','text':x} for i,x in enumerate(lines)]
    p=parse_document(doc(blocks))[0]
    assert p.system.object_distance=='Infinity'
    assert p.system.aperture_type=='epd' and p.system.aperture_value==8
    assert p.system.fields[-1].y==20
    assert p.system.wavelengths[1].value==pytest.approx(.58756)


def test_real_cn_text_table_boundaries(tmp_path):
    paths=list((ROOT/'专利').rglob('CN112859299A.pdf'))
    if not paths:
        pytest.skip('本地专利测试样本未随代码分发')
    d=extract_document(paths[0],tmp_path,pages=[8,9,10,11,12,13,14])
    ps=parse_document(d)
    assert len(ps)==4
    assert [len(p.surfaces) for p in ps]==[13,13,13,13]
    assert ps[0].surfaces[3].radius==-3.869
    assert ps[0].surfaces[2].is_stop
    assert ps[1].surfaces[4].is_stop
    assert ps[0].surfaces[0].coefficients[12]==pytest.approx(-2.76786e-8)
    assert ps[1].surfaces[0].coefficients[12]==pytest.approx(-1.91588e-8)
    assert not validate(ps[0]).ready


def test_reviewed_real_example_is_complete():
    p=Prescription.model_validate_json((ROOT/'examples/cn112859299a-embodiment1-reviewed.json').read_text(encoding='utf-8'))
    assert validate(p).ready
    assert len(p.surfaces)==13
    assert sum(s.kind=='even_asphere' for s in p.surfaces)==8
    assert sum(s.thickness for s in p.surfaces)==pytest.approx(22.5)
    assert p.surfaces[8].coefficients[8]==pytest.approx(-1.57326e-4)


def test_ocr_multiline_exponent_stays_in_its_cell():
    np=pytest.importorskip('numpy')
    from patent2zemax.ocr import ruled_rows
    image=np.full((300,400,3),255,dtype=np.uint8)
    for x in [0,80,200,399]:
        image[:,x:x+1]=0
    for y in [0,60,180,299]:
        image[y:y+1,:]=0
    def region(text,x,y):
        return dict(text=text,x=x,y=y,width=30,height=20)
    regions=[region('面号',10,15),region('A4',110,15),region('A6',250,15),
             region('1',10,80),region('-1.2E-0',110,80),region('05',110,135),region('3E-6',250,80),
             region('2',10,220),region('4E-6',110,220),region('5E-8',250,220)]
    rows=ruled_rows(image,regions)
    assert rows[1][1]=='-1.2E-005'
    assert rows[2][1]=='4E-6'
