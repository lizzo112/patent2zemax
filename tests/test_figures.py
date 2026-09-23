import copy
import json
from pathlib import Path

import pytest

from patent2zemax.figures import figure_references, page_bbox, parse_labels, numeric_label_cell, angle_labels
from patent2zemax.models import Prescription, Source, Wavelength
from patent2zemax.parameters import enrich_figures


def word(text,x=10,y=10):
    return dict(text=text,x=x,y=y,width=120,height=15)


def entries(text):
    return [(30,dict(type='text',origin='pdf_text',text=text,bbox=[0,0,400,20]))]


def figure(id_,key,values,page=4):
    return {'id':id_,'page':page,'errors':[],key:[{'value':v,'source':dict(page=page,bbox=[20,30,80,40],origin='ocr',raw=str(v))} for v in values]}


@pytest.mark.parametrize('raw,expected',[
    ('FIGS. 12A to 12D show results.',{'12A','12B','12C','12D'}),
    ('图 7A 至 7C',{'7A','7B','7C'}),
    ('FIG. 12 shows a lens; FIG. 24 is another.',{'12','24'}),
    ('FIG. 5C and FIG. 8B',{'5C','8B'}),
])
def test_figure_reference_ranges_and_word_boundaries(raw,expected):
    assert figure_references(raw)==expected


@pytest.mark.parametrize('angle,box',[(0,[10,20,30,40]),(90,[20,170,40,190]),(180,[170,260,190,280]),(270,[260,10,280,30])])
def test_rotation_coordinates_refer_to_original_pdf(angle,box):
    assert page_bbox(box,angle,200,300,2)==[5,10,15,20]


def test_plot_axes_do_not_become_wavelengths_or_fields():
    words=[word('20 μm'),word('-20 μm'),word('60.00'),word('0.00'),word('IMA: 7.125 MM')]
    waves,heights,errors=parse_labels(words,'Transverse Ray Fan Plot')
    assert not waves and not errors
    assert [h['value'] for h in heights]==[7.125]


def test_wavelength_units_case_and_scientific_legend():
    words=[word('--- 435.84 NM'),word('850.00 nm'),word('587.56 NM')]
    waves,_,errors=parse_labels(words,'LONGITUDINAL SPHERICAL ABERR.')
    assert [v['value'] for v in waves]==pytest.approx([.43584,.85,.58756])
    assert not errors


def test_damaged_numeric_labels_are_not_corrected_by_character_replacement():
    waves,heights,errors=parse_labels([word('5S0 nm'),word('640 nm'),word('IMA: B.0000 MM')],'Lateral Color Transverse Ray Fan Plot')
    assert [v['value'] for v in waves]==[.64]
    assert not heights and len(errors)==2


def test_figure_association_with_changed_ids_pages_and_values():
    figures=[figure('18B','wavelengths',[.48,.59,.65],page=7),figure('18C','image_heights',[0,4.2,8.4],page=8),
             figure('29B','wavelengths',[.46,.55,.63],page=9),figure('29C','image_heights',[0,2.3,9.8],page=10)]
    p=Prescription();p.system.units='mm'
    p.system.wavelengths=[Wavelength(value=.55)]
    p.system.sources['reference_wavelength']=Source(raw='reference wavelength is 550 nm')
    enrich_figures(p,entries('FIGS. 29A to 29C show this embodiment.'),figures,[7,8,9,10])
    assert [w.value for w in p.system.wavelengths]==[.46,.55,.63]
    assert p.system.primary_wave==2
    assert [f.y for f in p.system.fields]==[0,2.3,9.8]
    assert p.system.sources['fields'].page==10
    assert p.system.sources['field_type'].origin=='assumption'
    assert p.system.aperture_type is None and '未发现' in p.system.parameter_status['aperture']


def test_conflicting_figures_are_blocked_instead_of_merged():
    p=Prescription()
    enrich_figures(p,entries('FIG. 9A and FIG. 9B'),[figure('9A','wavelengths',[.44,.55]),figure('9B','wavelengths',[.46,.65])],[4])
    assert p.source_conflicts and not p.system.wavelengths


def test_ocr_failure_keeps_partial_evidence_but_blocks_export():
    p=Prescription();f=figure('7B','wavelengths',[.44,.55])
    f['errors']=['波长图例数值未能无歧义解析：64O nm']
    enrich_figures(p,entries('FIG. 7B'),[f],[4])
    assert p.source_conflicts
    assert [w.value for w in p.system.wavelengths]==[.44,.55]


def test_non_mm_lens_units_preserve_figure_millimetres():
    p=Prescription();p.system.units='cm'
    enrich_figures(p,entries('FIG. 15C'),[figure('15C','image_heights',[0,12])],[4])
    assert p.system.fields[-1].y==1.2


def test_missing_and_unreadable_have_different_diagnostics():
    a,b=Prescription(),Prescription()
    enrich_figures(a,entries('Aperture stop is surface 11.'),[],[4])
    enrich_figures(b,entries('Entrance pupil diameter = O.5 mm'),[],[4])
    assert '未发现明示口径' in a.system.parameter_status['aperture']
    assert '数值未解析' in b.system.parameter_status['aperture']


def test_actual_small_numeric_label_without_text_substitution():
    import numpy as np
    from PIL import Image
    crop=Path(__file__).parent/'fixtures/figure-numeric-label.png'
    assert numeric_label_cell(np.array(Image.open(crop).convert('RGB')))==1.5


def test_angle_units_not_relative_field_ratio():
    labels=[word('0.80 RELATIVE',100,30),word('FIELD HEIGHT',100,50),word('(49.91)°',100,70),word('0.025',300,70)]
    assert [v['value'] for v in angle_labels(labels)]==[49.91]
    assert not angle_labels([word('0.80 RELATIVE FIELD HEIGHT')])
    errors=[]
    assert not angle_labels([word('0.6 FIELD (36.82")')],errors)
    assert errors


def test_damaged_embodiment_heading_still_separates_sections():
    from patent2zemax.parameters import EMBODIMENT
    assert EMBODIMENT.fullmatch('Second limbodiment')
    assert not EMBODIMENT.fullmatch('Another lens in the Second Embodiment is different.')


def test_detector_split_label_number_unit_is_reassembled():
    labels=[dict(text='IMA:',x=10,y=10,width=35,height=12),
            dict(text='3.2500',x=52,y=10,width=50,height=12),
            dict(text='MM',x=110,y=10,width=20,height=12)]
    _,heights,errors=parse_labels(labels,'Transverse Ray Fan Plot')
    assert not errors and [v['value'] for v in heights]==[3.25]


def document_with_figures(name='us7423819'):
    root=Path(__file__).parent/'fixtures'
    d=json.loads((root/f'{name}-extracted.json').read_text(encoding='utf-8'))
    d['figures']=json.loads((root/f'{name}-figures.json').read_text(encoding='utf-8'))
    d['figure_pages_checked']=[f['page'] for f in d['figures']]
    return d


def test_real_patent_figure_data_associated_to_each_prescription():
    from patent2zemax.parser import parse_document
    ps=parse_document(document_with_figures())
    for p,fields,pages in zip(ps,[[0,6,9.691],[0,1.5,3,4.5,6,8,9.691]],[(5,6),(9,10)]):
        assert not p.source_conflicts
        assert [w.value for w in p.system.wavelengths]==[.44,.46,.55,.62,.64]
        assert p.system.primary_wave==3
        assert [f.y for f in p.system.fields]==fields
        assert p.system.sources['wavelengths'].page==pages[0]
        assert p.system.sources['fields'].page==pages[1]
        assert p.system.aperture_type is None


def test_second_real_patent_has_distinct_wavelength_legend():
    from patent2zemax.parser import parse_document
    for p in parse_document(document_with_figures('us20130063829a1')):
        assert [w.value for w in p.system.wavelengths]==[.43584,.48613,.54607,.58756,.65628,.85]
