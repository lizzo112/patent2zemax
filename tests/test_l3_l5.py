import json
from pathlib import Path

import numpy as np
import pytest

from patent2zemax.catalogs import Glass, decide
from patent2zemax.models import Material
from patent2zemax.parameters import formula_notation
from patent2zemax.parser import parse_document
from patent2zemax.validation import validate
from test_parser import doc, table


def recorded(name):
    return json.loads((Path(__file__).parent/'fixtures/l3-l5'/f'{name}.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('name,counts',[
    ('CN115437126A',[19,19,19]),('CN217385963U',[13,13,13,12]),
    ('CN223078536U',[11,11,11]),('CN109856785A',[6]),
    ('CN210090811U',[6]),('JP2012137563A',[15,15,14,17]),
    ('CN109188656A',[15,15]),('CN217606168U',[0])])
def test_all_real_embodiments_and_faces(name,counts):
    assert [len(p.surfaces) for p in parse_document(recorded(name))]==counts


@pytest.mark.parametrize('name,aspheres,orders',[
    ('CN115437126A',[14,14,14],list(range(4,17,2))),
    ('CN217385963U',[8,8,8,7],list(range(4,15,2))),
    ('CN223078536U',[4,4,4],list(range(4,15,2))),
    ('CN109856785A',[1],[2,4,6,8]),
    ('JP2012137563A',[2,2,4,2],[4,6,8,10]),
    ('CN109188656A',[1,0],[4,6,8])])
def test_real_non_spherical_data_complete(name,aspheres,orders):
    for p,count in zip(parse_document(recorded(name)),aspheres):
        surfaces=[s for s in p.surfaces if s.kind=='even_asphere']
        assert len(surfaces)==count
        for s in surfaces:
            assert s.expected_orders==orders
            assert set(s.coefficients)==set(orders)
            assert s.conic is not None and s.formula=='even_sag'
        assert not p.source_conflicts


def test_focus_and_scientific_values_match_source():
    p=parse_document(recorded('JP2012137563A'))[0]
    assert p.surfaces[10].thickness==1.5
    assert p.surfaces[12].thickness==3.795
    assert p.surfaces[14].thickness==17.5
    assert p.surfaces[7].coefficients[4]==1.29983e-7
    assert p.system.object_distance=='Infinity'
    assert p.system.fields[-1].y==13.56
    p=parse_document(recorded('CN109188656A'))[0]
    assert p.surfaces[7].coefficients=={4:6.259e-7,6:-2.495e-10,8:1.249e-13}
    p=parse_document(recorded('CN115437126A'))[0]
    assert p.surfaces[14].conic==21.323
    assert p.surfaces[16].conic==-4.051
    assert p.surfaces[0].coefficients[4]==-1.0425e-3


def test_missing_original_k_is_not_invented():
    p=parse_document(recorded('CN210090811U'))[0]
    for index in (1,3):
        assert p.surfaces[index].conic is None
        assert set(p.surfaces[index].coefficients)=={4,6,8,10,12}
    assert 'CONIC' in {i.code for i in validate(p,for_import=True).issues}


def test_missing_cell_is_not_zeroed_by_table_extent():
    d=doc([table([['Surface','Radius','Thickness'],['1','20','1']]),
           table([['Surface','K','A4','A6','A8'],['1','0','1E-6','','2E-9']])], '1-(1+k) 四阶、六阶、八阶、十阶')
    p=parse_document(d)[0]
    assert p.surfaces[0].expected_orders==[4,6,8]
    assert 6 not in p.surfaces[0].coefficients
    assert 'COEFFICIENTS' in {i.code for i in validate(p).issues}


def test_formula_mapping_needs_explicit_nonconflicting_powers():
    assert formula_notation('AY2+BY4+CY6')[2]=={'a':2,'b':4,'c':6}
    assert formula_notation('AY4+BY+CY8\nAY+BY6+CY')[2]=={'a':4,'b':6,'c':8}
    assert not formula_notation('A B C D')[2]
    assert not formula_notation('AY4+BY6+CY8\nAY2+BY6+CY8')[2]
    assert not formula_notation('Lh\n4\nBY\n6')[2]


def test_negative_thickness_keeps_sign_and_warns():
    p=parse_document(recorded('CN217385963U'))[0]
    assert p.surfaces[3].thickness==-0.163
    issues=[i for i in validate(p,for_import=True).issues if i.code=='NEGATIVE_THICKNESS']
    assert issues and all(i.severity=='warning' for i in issues)


def test_material_alias_does_not_choose_between_catalogs():
    glasses=[Glass('GERMANIUM','A',4,10,'a.agf'),Glass('GERMANIUM','B',4,10,'b.agf')]
    assert decide(Material(mode='auto',name='锗'),glasses)['mode']=='unresolved'
    result=decide(Material(mode='auto',name='锗',catalog='B'),glasses)
    assert result['mode']=='fixed' and result['name']=='GERMANIUM' and result['catalog']=='B'


def test_grid_keeps_missing_id_stop_and_open_top(monkeypatch):
    from patent2zemax import ocr
    rgb=np.full((150,240,3),255,dtype=np.uint8)
    # A continuation without a top border, followed by an unrecognized ID.
    for x in (2,80,160,237):rgb[:,x:x+2]=0
    for y in (48,98,147):rgb[y:y+2,:]=0
    regions=[dict(text=text,x=x,y=y,width=20,height=10) for text,x,y in
             [('2',10,15),('40',90,15),('1',170,15),('STOP',10,115),('Infinity',90,115),('3',170,115)]]
    monkeypatch.setattr(ocr,'recognize_cell',lambda cell:'')
    rows=ocr.ruled_rows(rgb,regions)
    assert len(rows)==3 and rows[0][0]=='2' and rows[-1][0]=='STOP'
