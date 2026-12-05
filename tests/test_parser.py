import pytest

from patent2zemax.parser import parse_document


def table(rows,y=10):
    return {'type':'table','bbox':[0,y,500,y+100],'rows':rows,'origin':'pdf_text'}


def doc(blocks,text=''):
    return {'name':'CN-test.pdf','document_id':'test','notes':[],
            'pages':[{'page':1,'text':text,'blocks':blocks}]}


HEADER=['表面序号','表面类型','曲率半径','厚度','折射率','阿贝数']


@pytest.mark.parametrize('label', ['STO/S10', 'Ｓ１０／ＳＴＯＰ', 'R10*/光阑', '光闌（S10）', '10(Stop)#'])
def test_cn_stop_shares_numbered_asphere_and_material_pair(label):
    rows = [['面序号', '表面类型', '曲率半径', '厚度', '材料'],
            ['S9', '非球面', '-5.8968', '0.070', ''],
            [label, '非球面', '4.7914', '3.709', '1.54/55.7'],
            ['S11', '非球面', '-18.2104', '1.197', '1.64/23.5']]
    coefficients = [['面序号', 'K', 'A4'], ['S10', '-4.7883', '1.13E-03']]
    p, = parse_document(doc([table(rows), table(coefficients, 120)]))
    assert [s.source_id for s in p.surfaces] == ['9', '10', '11']
    stop, = [s for s in p.surfaces if s.is_stop]
    assert (stop.radius, stop.thickness, stop.conic) == (4.7914, 3.709, -4.7883)
    assert stop.coefficients == {4: 0.00113}
    assert (stop.material.nd, stop.material.vd) == (1.54, 55.7)


@pytest.mark.parametrize('label', ['STOP / S1*', 'S1*(光阑)', '光闌／S1*'])
def test_stop_on_first_line_after_text_header(label):
    lines = ['Surface Radius Thickness Refractive Index Abbe', f'{label} 4.7 3.7 1.54 55.7', 'S2 8.2 0.5']
    blocks = [dict(type='text', bbox=[0,i,100,i+1], origin='pdf_text', text=line)
              for i,line in enumerate(lines)]
    p, = parse_document(doc(blocks))
    assert [(s.source_id, s.is_stop) for s in p.surfaces] == [('1', True), ('2', False)]
    assert p.surfaces[0].kind == 'even_asphere'


ROWS=[HEADER,['1','非球面','‑30.5','2','1.6','50'],['2(STO)','球面','Infinity','3','',''],['像面','球面','Infinity','-','','']]


def test_cn_scientific_notation_and_embodiment_boundary():
    blocks=[table(ROWS),table([['表面','k','A4','A6'],['1','-1','1E-6','‑2E‑8']],120),table(ROWS,250)]
    p=parse_document(doc(blocks,'mm 1-(1+k) 四阶、六阶、十二阶、十四阶'))
    assert len(p)==2
    assert p[0].surfaces[0].radius==-30.5
    assert p[0].surfaces[0].coefficients=={4:1e-6,6:-2e-8}
    assert p[1].surfaces[0].coefficients=={}
    assert p[0].surfaces[0].expected_orders==[4,6,12,14]
    assert p[0].surfaces[1].is_stop
    assert p[0].surfaces[1].material.mode=='air'
    assert not p[0].review_complete
    assert p[0].surfaces[0].material.basis=='unknown'


def test_transposed_aspheres():
    blocks=[table(ROWS),table([['表面','S1'],['k','-1'],['A4','2E-6'],['A6','3E-8']],120)]
    p=parse_document(doc(blocks))[0]
    assert p.surfaces[0].coefficients=={4:2e-6,6:3e-8}
    assert p.surfaces[0].conic==-1


def test_missing_material_not_air_when_ocr_failed():
    bad=[HEADER,['1','球面','30','2','1.6O0','5O']]
    p=parse_document(doc([table(bad)]))[0]
    assert p.surfaces[0].material.mode=='unresolved'
    assert any('无法解析' in n for n in p.notes)


def test_empty_document_returns_blocked_draft():
    p=parse_document(doc([]))[0]
    assert not p.surfaces and not p.review_complete


def test_english_unruled_table():
    lines=['First Embodiment','EFL 50.0','Fno 2.8','Curvature Thickness Refractive Abbe',
           'Surface radius distance index number','1 30 3 1.5168 64.17','2 -30 40','IMG Infinity 0']
    blocks=[{'type':'text','bbox':[0,i*15,500,i*15+14],'origin':'pdf_text','text':x} for i,x in enumerate(lines)]
    p=parse_document(doc(blocks))[0]
    assert len(p.surfaces)==2
    assert p.system.targets['efl']==50
    assert p.system.aperture_value==2.8
    assert p.surfaces[1].radius==-30
