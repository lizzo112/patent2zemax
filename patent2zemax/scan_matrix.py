"""Read described prescriptions and transposed coefficients before column OCR."""
import re
import numpy as np
from .ocr import recognize_cell
from .models import normalize_text


def extract_matrix(image, words, sep, bbox, page_width):
    header = [w for w in words if w['y'] + w['height']/2 < sep]
    title = ' '.join(w['text'] for w in header)
    surfaces = sorted([w for w in header if re.fullmatch(r'S\d+', w['text'], re.I)], key=lambda w:w['x'])
    optical = bool(re.search('description', title, re.I) and re.search('curvature|radius', title, re.I))
    transposed = len(surfaces) >= 2
    if not (optical or transposed):
        return None
    body = [w for w in words if w['y']+w['height']/2 > sep]
    if transposed:
        anchors = sorted([w for w in body if w['x'] < surfaces[0]['x']*.65
                          and re.fullmatch('[KkA-Ga-g]', w['text'])], key=lambda w:w['y'])
        if len(anchors)<3 or anchors[0]['text'].upper() != 'K':
            return None
        letters=[a['text'].upper() for a in anchors]
        if letters != ['K'] + [chr(ord('A')+i) for i in range(len(anchors)-1)]:
            return None
        samples = []
        for anchor in anchors[1:]:
            sample = sorted([w for w in body if w['x'] > anchor['x']+anchor['width']
                             and abs(w['y']-anchor['y'])<15],key=lambda w:w['x'])
            if len(sample)==len(surfaces):
                samples.append(sample)
        if not samples:
            return None
        starts = [min(row[i]['x'] for row in samples) for i in range(len(surfaces))]
        ends = [max(row[i]['x']+row[i]['width'] for row in samples) for i in range(len(surfaces))]
        edges = [0,(max(a['x']+a['width'] for a in anchors)+starts[0])/2]
        edges += [(ends[i]+starts[i+1])/2 for i in range(len(starts)-1)] + [image.width]
        labels = ['coefficient'] + [w['text'] for w in surfaces]
    else:
        surface_head = next((w for w in header if re.fullmatch('Surface',w['text'],re.I)),None)
        if not surface_head:
            return None
        anchors = sorted([w for w in body if abs(w['x']-surface_head['x']) < 35
                          and re.fullmatch(r'S\s*\d+[*#]?',w['text'],re.I)],key=lambda w:w['y'])
        if len(anchors)<2:
            return None
        ids=[int(re.search(r'\d+',a['text'])[0]) for a in anchors]
        if ids != list(range(ids[0],ids[0]+len(ids))):
            return None
        first = anchors[0]
        sample = sorted([w for w in body if w['x']>first['x']+first['width']
                         and abs(w['y']-first['y'])<15], key=lambda w:w['x'])
        if len(sample)!=4:
            return None
        centers = [first['x']+first['width']/2] + [w['x']+w['width']/2 for w in sample]
        edges = [0,first['x']-15] + [(a+b)/2 for a,b in zip(centers,centers[1:])] + [image.width]
        labels = ['Remarks','Surface','Radius','Interval','Index (nd)','Abbe (Vd)']
    centers = [w['y']+w['height']/2 for w in anchors]
    bands = [sep+5] + [(a+b)/2 for a,b in zip(centers,centers[1:])] + [image.height-12]
    rgb = np.array(image)
    rows = [labels]
    zero_cells=[]
    for anchor,top,bottom in zip(anchors,bands,bands[1:]):
        cells=[]
        for left,right in zip(edges,edges[1:]):
            cell=rgb[int(top):int(bottom),max(0,int(left)):int(right)]
            # Horizontal rules must not be mistaken for a minus/zero value.
            cell=cell.copy()
            if cell.size:
                cell[np.mean(np.mean(cell,axis=2)<160,axis=1)>.85]=255
            value=normalize_text(recognize_cell(cell))
            if not value and cell.size and np.count_nonzero(np.mean(cell,axis=2)<160)>20:
                value='unresolved:visible ink'
            cells.append(value)
        if transposed:
            cells[0]=anchor['text'].upper()
            # Complete geometric cells distinguish an intentional empty entry
            # from a missing OCR column. Retain the original in the table image.
            for col,value in enumerate(cells[1:],1):
                if value.strip() in ('','—','–','一','-','―'):
                    zero_cells.append(dict(coefficient=cells[0],surface=labels[col],raw=value))
                    cells[col]='0'
        else:
            cells[1]=anchor['text']
            if re.search('image\s*plane',cells[0],re.I):
                cells[1]='IMG'
            elif re.search('stop',cells[0],re.I):
                cells[1]+='(STOP)'
            cells=[cells[1],*cells[2:],cells[0]]
        rows.append(cells)
    if optical:
        rows[0]=['Surface','Radius','Interval','Index (nd)','Abbe (Vd)','Remarks']
    return dict(type='table',bbox=bbox,origin='ocr',rows=rows,
                layout_column=int(bbox[0]>=page_width/2-2),
                extraction='scanned_matrix',complete_coefficients=transposed,zero_cells=zero_cells)
