"""Regression against the three published prescriptions, PDF pp. 9–14.

The fixture is recorded PDF text/tables plus formula OCR, not parser output.
Expected values below are the printed table values (including rounding).
"""
import json
from pathlib import Path

import pytest

from patent2zemax.parser import parse_document
from patent2zemax.validation import normalized_mm, validate
from patent2zemax.zemax import canonical
from test_parser import doc, table

FIXTURE = Path(__file__).parent / 'fixtures/cn218848437u-extracted.json'
ORDERS = [4, 6, 8, 10, 12, 14]
IDS = ['1', '2', '6', '7', '8']
# Rows: A, B, C, D, E, F. Columns: patent surfaces 1, 2, 6, 7, 8.
COEFFICIENTS = [
    [
        [-8.815551e-3, -8.851693e-3, 9.660786e-3, 9.461669e-3, 5.722531e-3],
        [1.961801e-4, 1.394854e-4, -1.000491e-3, -1.885758e-3, -1.160349e-3],
        [7.037969e-6, 5.177820e-5, 9.119163e-5, 4.539403e-4, 4.382615e-4],
        [-8.594992e-7, -2.877299e-6, -2.602132e-6, -7.537736e-5, -8.474274e-5],
        [2.911003e-8, -4.178491e-9, -2.292231e-7, 7.282108e-6, 8.664504e-6],
        [-3.856900e-10, 5.939858e-9, 1.511064e-8, -2.910436e-7, -3.484693e-7],
    ],
    [
        [-1.274359e-2, -2.491287e-3, 1.736450e-3, 1.766004e-2, 5.050440e-3],
        [8.746702e-4, 2.841032e-4, 2.070907e-4, 4.437301e-5, -1.421709e-4],
        [-4.547762e-5, 1.371530e-4, -5.446603e-5, -2.161086e-4, 4.661694e-5],
        [1.287493e-6, -2.821468e-5, 8.834468e-6, 6.189945e-5, -4.838897e-6],
        [-1.447985e-8, 2.342464e-6, -7.897799e-7, -6.007978e-6, 5.424370e-7],
        [-1.023512e-10, -7.215437e-8, 3.008612e-8, 2.150567e-7, -2.684930e-8],
    ],
    [
        [-1.086013e-2, 1.153043e-4, -1.347491e-4, 1.204814e-2, 6.587356e-4],
        [7.718907e-4, 4.335632e-5, 5.660208e-6, -1.498180e-3, -1.800643e-4],
        [-4.100655e-5, 1.450258e-4, -2.878980e-5, 5.110571e-4, 1.632208e-4],
        [1.334594e-6, -2.647687e-5, 3.834277e-6, -8.559958e-6, -3.463602e-5],
        [-2.414215e-8, 2.125356e-6, -3.106946e-7, -1.093503e-5, 3.474297e-6],
        [1.658601e-10, -6.324092e-8, 9.749196e-9, 1.297227e-6, -1.390019e-7],
    ],
]
CONICS = [
    [-.3654213, -.9246449, -10.30208, -1.732221, -499.9960],
    [.07992323, -1.551265, -1.507725, -.4646682, -299.9999],
    [.1061455, -1.711917, -7.662758, .1745038, -89.82679],
]
MATERIALS = [
    [(1.545, 55.7), (1.631, 63.3), (1.555, 55.7), (1.640, 24.6), (1.516, 64.2)],
    [(1.555, 55.7), (1.635, 62.3), (1.555, 55.7), (1.655, 24.6), (1.516, 64.2)],
    [(1.530, 53.0), (1.700, 55.0), (1.520, 53.0), (1.680, 18.0), (1.516, 64.2)],
]
RADII = [
    [4.4259, 1.8511, 'Infinity', 20.2767, -8.3327, 5.0797, -2.3913, -40.8565, 'Infinity', 'Infinity'],
    [5.3046, 1.9246, 14.7775, -9.0875, 'Infinity', 4.9288, -2.4276, -37.9094, 'Infinity', 'Infinity'],
    [5.9783, 1.9982, 6.2079, -18.8484, 'Infinity', 10.0405, -2.9166, -14.6471, 'Infinity', 'Infinity'],
]
THICKNESSES = [
    [1.278, 5.146, 1.791, 2.866, 2.235, 3.249, .963, .485, .700, 3.787],
    [1.054, 6.698, 2.420, 0, 3.030, 2.932, 1.228, .485, .700, 3.816],
    [1.207, 8.334, 2.841, 0, .486, 3.523, .843, .485, .700, 3.900],
]
SEMI_DIAMETERS = [
    [4.78, 3, 2.5, 4, 4, 2.75, 2.72, 2.64, 2.7, 2.79],
    [4.47, 2.85, 4.1, 4.1, 2.78, 2.5, 2.57, 2.58, 2.66, 2.76],
    [4.68, 2.9, 4.1, 4.1, 2.98, 2.7, 2.5, 2.4, 2.56, 2.66],
]


@pytest.fixture
def recorded_document():
    return json.loads(FIXTURE.read_text(encoding='utf-8'))


def assert_prescriptions(ps):
    assert len(ps) == 3
    for i, p in enumerate(ps):
        assert p.embodiment == ['实施例一', '实施例二', '实施例三'][i]
        assert len(p.surfaces) == 10
        assert [j for j, s in enumerate(p.surfaces, 1) if s.is_stop] == [[3], [5], [5]][i]
        assert [s.radius for s in p.surfaces] == RADII[i]
        assert [s.thickness for s in p.surfaces] == THICKNESSES[i]
        assert [s.semi_diameter for s in p.surfaces] == SEMI_DIAMETERS[i]
        assert p.system.object_distance == 'Infinity'
        assert p.system.aperture_type == 'image_fno'
        assert p.system.aperture_value == [1.4, 1.6, 1.5][i]
        assert p.system.targets == dict(efl=[4.,4.,3.8][i], ttl=22.4, full_fov=118., image_diameter=7.)
        assert p.system.units == 'mm'
        assert p.system.fields[-1].y == 59
        assert [w.value for w in p.system.wavelengths] == [.436, .486, .546, .588, .656, .850]
        assert p.system.primary_wave == 4
        assert p.system.image_semi_diameter == [3.51, 3.52, 3.52][i]
        assert p.system.sources['efl'].page == [10,12,14][i]
        assert p.system.sources['wavelengths'].page == [10,12,14][i]
        assert p.system.sources['object_distance'].origin == 'assumption'
        assert p.system.sources['primary_wave'].origin == 'assumption'
        models = [s.material for s in p.surfaces if s.material.mode == 'model']
        assert [(m.nd, m.vd) for m in models] == MATERIALS[i]
        assert all(m.basis == 'd' and m.dpgf == 0 for m in models)
        assert sum(s.material.mode == 'air' for s in p.surfaces) == 5
        aspheres = [s for s in p.surfaces if s.kind == 'even_asphere']
        assert [s.source_id for s in aspheres] == IDS
        for j, s in enumerate(aspheres):
            assert s.formula == 'even_sag'
            assert s.expected_orders == ORDERS
            assert s.conic == CONICS[i][j]
            assert s.coefficients == {order: COEFFICIENTS[i][k][j] for k, order in enumerate(ORDERS)}
        assert not p.review_complete and not p.assumptions_accepted
        assert {issue.code for issue in validate(p).issues if issue.severity == 'error'} == {'SOURCE_REVIEW', 'ASSUMPTIONS'}
        p.review_complete = p.assumptions_accepted = True
        report = validate(p)
        assert report.ready
        assert 'TTL_DIFFERENCE' in [issue.code for issue in report.issues]
        desired = canonical(p, report.material_decisions)
        assert desired['system']['image_semi_diameter_solve'] == 'Fixed'
        assert sum(s['material']['solve'] == 'MaterialModel' for s in desired['surfaces']) == 5


def test_all_three_published_prescriptions(recorded_document):
    assert_prescriptions(parse_document(recorded_document))


def test_missing_continuation_is_not_zero_filled(recorded_document):
    for page in recorded_document['pages']:
        if page['page'] == 12:
            page['blocks'] = [b for b in page['blocks'] if b['type'] != 'table']
    ps = parse_document(recorded_document)
    assert not ps[1].surfaces[0].coefficients
    assert 'COEFFICIENTS' in {i.code for i in validate(ps[1]).issues}
    assert ps[2].surfaces[0].coefficients[14] == 1.658601e-10


def test_image_only_formula_without_ocr_remains_unconfirmed(recorded_document):
    for page in recorded_document['pages']:
        page['blocks'] = [b for b in page['blocks'] if b['type'] != 'ocr']
        page['text'] = '\n'.join(b.get('text', '') for b in page['blocks'])
    p = parse_document(recorded_document)[0]
    assert len(p.surfaces[0].coefficients) == 6
    assert p.surfaces[0].formula == 'unknown'
    assert 'FORMULA' in {i.code for i in validate(p).issues}


@pytest.mark.parametrize('raw,expected', [('500',500), ('0',0), ('无穷远','Infinity'), ('5O0',None)])
def test_explicit_object_overrides_default(raw, expected):
    blocks = [{'type':'text','bbox':[0,0,100,10],'origin':'pdf_text','text':f'物距：{raw}'}]
    blocks.append(table([['面号','曲率半径','厚度'],['1','10','2']]))
    p = parse_document(doc(blocks))[0]
    assert p.system.object_distance == expected
    assert not any('默认无穷远' in a for a in p.assumptions)


def test_finite_object_row_is_preserved():
    rows = [['面号','表面类型','曲率半径','厚度'],['0','物面','无限','250'],['1','球面','20','5'],['2','像面','无限','']]
    p = parse_document(doc([table(rows)]))[0]
    assert p.system.object_distance == 250
    assert len(p.surfaces) == 1


def test_damaged_wavelength_list_is_not_silently_truncated():
    blocks = [{'type':'text','bbox':[0,0,100,10],'origin':'pdf_text',
               'text':'不同波长(0.436μm、O.486μm、0.588μm)'}]
    blocks.append(table([['面号','曲率半径','厚度'],['1','10','2']]))
    p = parse_document(doc(blocks))[0]
    assert not p.system.wavelengths


def test_image_unit_conversion(recorded_document):
    p = parse_document(recorded_document)[0]
    p.system.units = 'cm'
    q = normalized_mm(p)
    assert q.system.image_semi_diameter == pytest.approx(35.1)
    assert q.system.targets['image_diameter'] == 70
    assert q.system.targets['full_fov'] == 118
