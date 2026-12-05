import copy
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from patent2zemax.ocr import ruled_rows
from patent2zemax.parser import parse_document

ROOT=Path(__file__).parent/'fixtures'


def document():
    return json.loads((ROOT/'cn218158525-extracted.json').read_text(encoding='utf-8'))


def test_five_complete_examples_and_original_conics():
    ps=parse_document(document())
    expected=[[-1.45,-1.83,-.73,-.37,-7.21,-17.62,-38.88,-20.35,1.44,94.07],
              [-1.26,-1.76,-.79,-.39,-6.75,-17.03,-30.03,-17.48,1.58,72.31],
              [-1.20,-1.77,-.80,-.39,-6.75,-17.36,-26.75,-16.76,1.67,80.37],
              [-2.44,-1.96,-.59,-.40,-7.77,-17.84,-36.55,-29.01,1.32,100],
              [-1.33,-1.78,-.71,-.38,-6.61,-17.83,-34.81,-17.89,1.43,68.07]]
    assert len(ps)==5
    for p,ks in zip(ps,expected):
        assert [s.source_id for s in p.surfaces]==list(map(str,range(1,19)))
        assert [s.conic for s in p.surfaces if s.coefficients]==ks
        assert sum(s.is_stop for s in p.surfaces)==1 and p.surfaces[6].is_stop
        assert all(set(s.coefficients)=={4,6,8,10,12,14,16} for s in p.surfaces if s.coefficients)
        assert 'image_surface' in p.system.sources and not p.source_conflicts


def test_first_two_examples_full_radii_and_distances():
    expected=[
        ([5.43,2.53,-4.64,-4.67,6.81,7.53,'Infinity',22.23,6.13,-15.94,20.94,-15.55,-10.75,60.61,7.79,-64.30,'Infinity','Infinity'],
         [1.67,4.82,2.69,.10,1.71,1.07,1.80,1.00,4.19,.10,1.38,.49,.81,.10,3.72,3.65,.80,.20]),
        ([5.48,2.50,-4.55,-4.68,6.79,7.59,'Infinity',22.81,6.10,-16.30,18.55,-13.57,-10.70,63.45,7.79,-82.35,'Infinity','Infinity'],
         [1.63,4.76,2.65,.10,1.79,1.31,1.11,1.24,4.19,.10,1.44,.36,1.40,.10,3.37,3.70,.80,.20])]
    for p,(r,t) in zip(parse_document(document()),expected):
        assert [s.radius for s in p.surfaces]==r
        assert [s.thickness for s in p.surfaces]==t


def test_real_ocr_grid_has_no_false_columns_or_merged_image_row():
    rec=json.loads((ROOT/'cn218158525-continuation.ocr.json').read_text(encoding='utf-8'))
    rgb=np.array(Image.open(ROOT/'cn218158525-continuation.png').convert('RGB'))
    rows=ruled_rows(rgb,[w for line in rec['lines'] for w in line['words']])
    assert len(rows)==15 and all(len(row)==6 for row in rows)
    assert rows[2][0]=='S7(STO)'
    assert rows[0][0]=='S5' and rows[-2][0]=='S18' and rows[-1][0]=='S19(IMA)'
    assert rows[-2][3]=='0.20'


@pytest.mark.parametrize('label',['K 值','圆锥常数','Conic Constant'])
def test_generic_labels_and_renamed_patent(label):
    d=document();d['name']='another-patent.pdf';d['document_id']='another'
    for page in d['pages']:
        for b in page['blocks']:
            if 'rows' in b:
                b['rows']=[[label if c=='K值' else c for c in r] for r in b['rows']]
    assert parse_document(d)[0].surfaces[0].conic==-1.45


def test_empty_leading_rows_and_repeated_header():
    d=document();first=[b for b in d['pages'][0]['blocks'] if b.get('extraction')=='ruled_grid'][-1]['rows'][0]
    continuation=next(b for b in d['pages'][1]['blocks'] if b.get('extraction')=='ruled_grid')
    continuation['rows']=[['']*6,first]+continuation['rows']
    assert len(parse_document(d)[0].surfaces)==18


def test_incompatible_continuation_is_not_silently_mapped():
    d=document();b=next(b for b in d['pages'][1]['blocks'] if b.get('extraction')=='ruled_grid')
    b['rows']=[r[:2]+['']+r[2:] for r in b['rows']]
    assert any('疑似续表' in c for c in parse_document(d)[0].source_conflicts)
