"""Old R/D/N/V assignments must not consume the following aberration tables."""
import json
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from patent2zemax.parser import parse_document
from patent2zemax.assignment_tables import read_assignment


@pytest.mark.parametrize('index,radii,thickness,materials',[
    (0,[.379,.9844,-1.0233,.34765,1.77096,.3751,-.644],
     [.1076,.07974,.02239,.03144,.02239,.11261,.78886],
     [(1.7725,49.6),(1.72825,28.5),(1.50137,56.4),(1.7859,44.2)]),
    (1,[.39195,.9018,-.98315,.36465,1.37379,.38749,-.63691],
     [.12026,.06681,.02227,.03563,.02227,.12471,.80937],
     [(1.788,47.4),(1.71736,29.5),(1.54041,51),(1.788,47.4)]),
    (2,[.36697,1.00072,.8668,.34416,1.69121,.35354,-.61841],
     [.11188,.0895,.0179,.02685,.0179,.09398,.77532],
     [(1.72916,54.7),(1.74077,27.8),(1.51118,51),(1.8061,40.9)]),
])
def test_prescriptions_and_aberration_boundary(index,radii,thickness,materials):
    d=json.loads((Path(__file__).parent/'fixtures/us4213674-extracted.json').read_text(encoding='utf-8'))
    d['name']='renamed-legacy.pdf'
    ps=parse_document(d)
    assert len(ps)==3
    p=ps[index]
    assert len(p.surfaces)==7 and not p.source_conflicts
    assert [s.radius for s in p.surfaces]==radii
    assert [s.thickness for s in p.surfaces]==thickness
    assert [(s.material.nd,s.material.vd) for s in p.surfaces if s.material.mode!='air']==materials
    assert p.system.units=='mm'
    assert any('归一化' in a for a in p.assumptions)
    # The table gives no separate STOP distance; do not invent one.
    assert not any(s.is_stop for s in p.surfaces)


def test_long_printed_minus_and_empty_material_from_pixels():
    rgb=np.array(Image.open(Path(__file__).parent/'fixtures/scanned-matrix/us4213674-assignments.png').convert('RGB'))
    assert read_assignment(rgb[170:240,:490])=='-1.02330'
    assert read_assignment(np.full((70,400,3),255,dtype=np.uint8))==''
