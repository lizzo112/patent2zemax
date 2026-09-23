"""Offline OCR and ruled-table reconstruction with geometric cell boundaries."""
from pathlib import Path
import re
import threading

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
    anchors=sorted([w for w in regions if xs[0]<(w['x']+w['width']/2)<xs[1]
        and re.fullmatch(r'(?:S?\d+(?:\*|\s*\((?:STO|STOP|IMA|IMG)\))?|IMA|IMG|像面)',w['text'],re.I)],key=lambda w:w['y'])
    if len(anchors)<2:
        return None
    starts=[]
    for anchor in anchors:
        lines=[y for y in ys if y<anchor['y']+anchor['height']/2]
        if not lines:
            return None
        starts.append(lines[-1])
    if len(set(starts))!=len(starts):
        return None
    bounds=sorted(set([ys[0]]+starts+[ys[-1]]))
    rows=[]
    for top,bottom in zip(bounds,bounds[1:]):
        row=[]
        for left,right in zip(xs,xs[1:]):
            words=[w for w in regions if left<w['x']+w['width']/2<right and top<w['y']+w['height']/2<bottom]
            words.sort(key=lambda w:(round(w['y']/8),w['x']))
            row.append(''.join(w['text'] for w in words))
        rows.append(row)
    return rows
