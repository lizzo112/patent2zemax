import json
from pathlib import Path

import pytest

from patent2zemax.catalogs import Glass, decide
from patent2zemax.import_plan import prepare_import
from patent2zemax.models import Material, Prescription
from patent2zemax.parser import parse_document
from patent2zemax.validation import normalized_mm, validate
from patent2zemax.zemax import export_prescription
from test_figures import document_with_figures


@pytest.fixture
def demo():
    return Prescription.model_validate_json((Path(__file__).parents[1]/'examples/demo.json').read_text(encoding='utf-8'))


@pytest.fixture
def glasses():
    return [Glass('N-BK7','SCHOTT',1.5168,64.17,'fixture.agf')]


@pytest.mark.parametrize('basis',['unknown','d','e'])
def test_model_uses_numbers_without_spectral_gate(basis):
    m=Material(mode='auto',nd=1.65,vd=33.79,basis=basis)
    d=decide(m,[])
    assert (d['mode'],d['nd'],d['vd'],d['dpgf'])==('model',1.65,33.79,0)
    assert m.dpgf is None and m.basis==basis


@pytest.mark.parametrize('units',['mm','cm','m','inch'])
def test_missing_external_parameters_remain_missing(demo,glasses,units):
    demo.system.units=units
    demo.system.object_distance=None
    demo.system.wavelengths=[]
    demo.system.primary_wave=99
    demo.system.fields=[]; demo.system.field_type=None
    demo.system.aperture_type=None; demo.system.aperture_value=None
    demo.review_complete=False
    for surface in demo.surfaces:
        if surface.is_stop: surface.semi_diameter=None
    before=demo.model_dump()
    plan=prepare_import(demo,glasses)
    assert plan.report.ready and plan.requires_confirmation
    q=normalized_mm(plan.prescription)
    assert q.system.aperture_type is None and q.system.aperture_value is None
    assert set(plan.skipped)=={'aperture','fields','wavelengths'}
    assert q.system.object_distance=='Infinity'
    assert q.system.wavelengths==[] and q.system.primary_wave==99
    assert q.system.field_type is None and q.system.fields==[]
    assert not q.review_complete
    assert demo.model_dump()==before
    assert all(q.system.sources[c['path'].split('.')[1]].origin=='assumption' for c in plan.changes)


@pytest.mark.parametrize('index',[0,1])
def test_us7423819_both_embodiments_ready_without_manual_material_edits(index):
    p=parse_document(document_with_figures())[index]
    before=p.model_dump()
    plan=prepare_import(p)
    assert plan.report.ready and plan.requires_confirmation
    q=plan.prescription
    assert len(q.surfaces)==[25,27][index]
    assert q.system.aperture_type is None and 'aperture' in plan.skipped
    assert q.system.wavelengths==p.system.wavelengths and q.system.fields==p.system.fields
    assert q.system.primary_wave==3
    assert [s.coefficients for s in q.surfaces]==[s.coefficients for s in p.surfaces]
    assert all(d['mode'] in ('air','model') for d in plan.report.material_decisions)
    assert all(d['dpgf']==0 for d in plan.report.material_decisions if d['mode']=='model')
    assert p.model_dump()==before


def test_existing_data_never_overridden(demo,glasses):
    plan=prepare_import(demo,glasses)
    assert plan.prescription==demo and not plan.changes and not plan.requires_confirmation
    with pytest.raises(ValueError,match='不再补填'):
        prepare_import(demo,glasses,{'aperture_value':99})


def test_known_stop_size_supplies_aperture_without_user_input(demo,glasses):
    demo.system.aperture_type=None
    p=prepare_import(demo,glasses)
    assert p.report.ready and p.prescription.system.aperture_type=='float_stop'
    assert 'aperture' not in p.skipped
    with pytest.raises(ValueError,match='不再补填'):
        prepare_import(demo,glasses,{'aperture_value':-1})


def test_field_coordinates_without_type_are_skipped(demo,glasses):
    demo.system.field_type=None
    plan=prepare_import(demo,glasses)
    assert plan.report.ready and 'fields' in plan.skipped
    assert plan.prescription.system.fields==demo.system.fields


@pytest.mark.parametrize('change,code',[
    (lambda p:setattr(p.surfaces[0],'radius',None),'RADIUS'),
    (lambda p:setattr(p.surfaces[0],'thickness',None),'THICKNESS'),
    (lambda p:p.surfaces[2].coefficients.pop(6),'COEFFICIENTS'),
    (lambda p:setattr(p.surfaces[2].material,'vd',None),'MATERIAL'),
    (lambda p:p.source_conflicts.append('处方表数值冲突'),'SOURCE_CONFLICT'),
])
def test_critical_errors_remain_blocking(demo,glasses,change,code):
    change(demo)
    plan=prepare_import(demo,glasses)
    assert not plan.report.ready and code in {i.code for i in plan.report.issues if i.severity=='error'}


def test_worker_cannot_apply_unconfirmed_defaults(tmp_path):
    p=parse_document(document_with_figures())[0]
    target=tmp_path/'unconfirmed'
    with pytest.raises(ValueError,match='先确认'):
        export_prescription(p,{'catalog_dirs':[]},target)
    assert not target.exists()


def test_model_spectral_range_warns_without_blocking(demo,glasses):
    demo.system.wavelengths[0].value=1.55
    report=validate(demo,glasses)
    assert report.ready
    assert any(i.code=='MODEL_SPECTRUM' and i.severity=='warning' for i in report.issues)
