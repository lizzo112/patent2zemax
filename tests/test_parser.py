from patent2zemax.parser import parse_document


def table(rows,y=10):
    return {'type':'table','bbox':[0,y,500,y+100],'rows':rows,'origin':'pdf_text'}


def doc(blocks,text=''):
    return {'name':'CN-test.pdf','document_id':'test','notes':[],
            'pages':[{'page':1,'text':text,'blocks':blocks}]}


HEADER=['表面序号','表面类型','曲率半径','厚度','折射率','阿贝数']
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
