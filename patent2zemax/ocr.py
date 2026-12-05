"""Offline OCR and ruled-table reconstruction with geometric cell boundaries."""
from pathlib import Path
import re
import threading
from .surface_labels import LABEL
from .models import normalize_text

ENGINE=None
LOCK=threading.Lock()


def recognize_cell(rgb):
    """Read an already located small header cell without a second detector."""
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
    global ENGINE
    if not rgb.size:
        return ''
    y,x = np.where(np.mean(rgb,axis=2)<160)
    if not len(x):
        return ''
    crop = rgb[max(0,min(y)-4):max(y)+5, max(0,min(x)-4):max(x)+5]
    with LOCK:
        if ENGINE is None:
            ENGINE = RapidOCR(use_cls=False)
        result,_ = ENGINE(crop,use_det=False,use_cls=False)
    return result[0][0] if result else ''


def recognize(path: Path):
    from rapidocr_onnxruntime import RapidOCR
    from PIL import Image
    import numpy as np
    global ENGINE
    with LOCK:
        if ENGINE is None:
            # The PDF renderer applies page rotation. Classifying a single upright
            # numeric cell as upside-down can silently turn a surface 9 into 6.
            ENGINE=RapidOCR(use_cls=False)
        # pdfplumber writes palette PNGs: explicitly expand them before inference.
        array=np.array(Image.open(path).convert('RGB'))
        results,_=ENGINE(array)
    regions=[]
    for polygon,text,score in results or []:
        xs=[p[0] for p in polygon]
        ys=[p[1] for p in polygon]
        regions.append({'text':text,'x':min(xs),'y':min(ys),'width':max(xs)-min(xs),
                        'height':max(ys)-min(ys),'score':score})
    rows=ruled_rows(array,regions)
    return {'language':'multilingual','engine':'RapidOCR 1.4.4',
            'lines':[{'text':r['text'],'words':[r]} for r in regions],
            'text':'\n'.join(r['text'] for r in regions), 'table_rows':rows}


def _clusters(indices):
    result=[]
    for index in indices:
        if not result or index-result[-1][-1]>3:
            result.append([int(index)])
        else:
            result[-1].append(int(index))
    return [sum(g)/len(g) for g in result]


def grid_lines(rgb):
    import cv2
    import numpy as np
    dark=np.mean(rgb,axis=2)<170
    vertical=cv2.morphologyEx(dark.astype('uint8'),cv2.MORPH_OPEN,
                            np.ones((max(12,int(rgb.shape[0]*.35)),1),np.uint8))
    xs=_clusters(np.flatnonzero(np.mean(vertical,axis=0)>.5))
    ys=_clusters(np.flatnonzero(np.mean(dark,axis=1)>.65))
    return xs,ys


def ruled_rows(rgb,regions):
    xs,ys=grid_lines(rgb)
    if len(xs)<3 or len(ys)<3:
        return None
    # Ignore a grid that occupies only a tiny area of a full page.
    if xs[-1]-xs[0]<rgb.shape[1]*.6:
        return None
    # Grid rules, not successfully recognized IDs, define rows. This retains
    # STOP, single-row tables at page breaks, and rows whose ID OCR missed.
    bounds=ys
    # A table continued on the next page can have vertical rules but no top
    # horizontal border. Preserve text above the first detected divider.
    if any(xs[0]<w['x']+w['width']/2<xs[-1] and w['y']+w['height']/2<ys[0] for w in regions):
        bounds=[0]+bounds
    if any(xs[0]<w['x']+w['width']/2<xs[-1] and w['y']+w['height']/2>ys[-1] for w in regions):
        bounds=bounds+[rgb.shape[0]-1]
    material_columns={i for i,(left,right) in enumerate(zip(xs,xs[1:])) if any(
        left<w['x']+w['width']/2<right and w['text'] in ('材料','玻璃','硅','锗','硒化锌','Glass','Material') for w in regions)}
    rows=[]
    for top,bottom in zip(bounds,bounds[1:]):
        row=[]
        for col,(left,right) in enumerate(zip(xs,xs[1:])):
            words=[w for w in regions if left<w['x']+w['width']/2<right and top<(w['y']+1 if col in material_columns else w['y']+w['height']/2)<bottom]
            words.sort(key=lambda w:(round(w['y']/8),w['x']))
            crossing=any((w['x']<left-3 or w['x']+w['width']>right+3 or
                          w['y']<top-3 or w['y']+w['height']>bottom+3) for w in words)
            value=''.join(w['text'] for w in words)
            if (col==0 or crossing) and col not in material_columns:
                cell=rgb[int(top)+3:int(bottom)-2,int(left)+3:int(right)-2]
                if cell.size:
                    # Split printed lines inside a cell before recognition so
                    # a scientific exponent below the mantissa stays attached.
                    import numpy as np
                    ink=np.mean(cell,axis=2)<160
                    bands=[]
                    for y in np.flatnonzero(ink.sum(axis=1)>1):
                        if not bands or y-bands[-1][-1]>2: bands.append([int(y)])
                        else: bands[-1].append(int(y))
                    recovered=''.join(recognize_cell(cell[max(0,b[0]-1):b[-1]+2]) for b in bands if len(b)>2)
                    # A cell-only reading may lose a stop annotation or the
                    # image marker while still returning a plausible number.
                    label = normalize_text(value)
                    annotated = (re.fullmatch(LABEL, label, re.I) and re.search(r'STO|光[阑闌]|[*#]', label, re.I)
                                 or re.fullmatch(r'S?\d+\((?:IMA|IMG|IMAGE|像面)\)', label, re.I))
                    if recovered and (col!=0 or (not annotated and re.fullmatch(LABEL, normalize_text(recovered), re.I))):
                        value=recovered
            row.append(value)
        rows.append(row)
    return rows
