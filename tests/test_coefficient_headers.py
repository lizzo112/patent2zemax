import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

from patent2zemax.coefficient_ocr import printed_order, refine_headers
from patent2zemax.models import Prescription, Surface
from patent2zemax.validation import validate

FIXTURES = Path(__file__).parent/'fixtures'


def test_real_printed_subscript_and_blank_image():
    rgb=np.array(Image.open(FIXTURES/'asphere-a8-header.png').convert('RGB'))
    assert printed_order(rgb)==8
    assert printed_order(np.full_like(rgb,255)) is None


def run_refinement(tmp_path, rows):
    class Page:
        def crop(self,box):
            return self
        def to_image(self,resolution):
            assert resolution==600
            return SimpleNamespace(original=Image.open(FIXTURES/'asphere-a8-header.png').convert('RGB'))
    image=Image.open(FIXTURES/'asphere-grid.png').convert('RGB')
    return refine_headers(Page(),[0,0,420,280],image,rows,tmp_path,'test')


def original_rows():
    return json.loads((FIXTURES/'asphere-grid.json').read_text(encoding='utf-8'))['table_rows']


def test_ambiguous_header_recovery_preserves_all_numeric_cells(tmp_path):
    rows=original_rows();values=[r[1:] for r in rows[1:]]
    repairs=run_refinement(tmp_path,rows)
    assert rows[0][4]=='A8' and repairs[0]['original']=='as'
    assert [r[1:] for r in rows[1:]]==values
    assert Path(repairs[0]['image']).exists()


def test_no_guess_from_neighboring_orders(tmp_path,monkeypatch):
    monkeypatch.setattr('patent2zemax.coefficient_ocr.printed_order',lambda rgb:None)
    rows=original_rows()
    assert run_refinement(tmp_path,rows)==[] and rows[0][4]=='as'


def test_duplicate_order_is_not_adopted(tmp_path):
    rows=original_rows();rows[0][2]='A8'
    assert run_refinement(tmp_path,rows)==[] and rows[0][4]=='as'


def test_missing_message_names_surface_and_order():
    p=Prescription(surfaces=[Surface(source_id='12',kind='even_asphere',expected_orders=[8])])
    messages=[i.message for i in validate(p,[]).issues if i.code=='COEFFICIENTS']
    assert len(messages)==1 and '第 12 面' in messages[0] and 'A8（8阶）' in messages[0]


def test_extracted_prescription_matches_reviewed_coefficients():
    from patent2zemax.parser import parse_document
    doc=json.loads((FIXTURES/'cn112859299a-a8-extracted.json').read_text(encoding='utf-8'))
    p=parse_document(doc)[0]
    reviewed=Prescription.model_validate_json((FIXTURES.parents[1]/'examples/cn112859299a-embodiment1-reviewed.json').read_text(encoding='utf-8'))
    for actual,expected in zip(p.surfaces,reviewed.surfaces):
        assert actual.source_id==expected.source_id
        assert actual.coefficients==expected.coefficients
        if actual.coefficients:
            assert 'as → A8' in actual.sources['a8'].raw
            assert actual.sources['a8_header'].page==9


def test_header_recovery_conflicting_with_formula_is_rejected():
    from patent2zemax.parser import parse_document
    doc=json.loads((FIXTURES/'cn112859299a-a8-extracted.json').read_text(encoding='utf-8'))
    for page in doc['pages']:
        for block in page['blocks']:
            for repair in block.get('header_repairs',[]):
                repair['corrected']='A7'
                block['rows'][0][repair['column']]='A7'
    p=parse_document(doc)[0]
    assert all(7 not in s.coefficients and 8 not in s.coefficients for s in p.surfaces)
    assert any('与公式阶次不符' in conflict for conflict in p.source_conflicts)
