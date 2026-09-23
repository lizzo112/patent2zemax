"""Read parameter labels in rotated patent figures, independently of prescriptions.

No curve digitization: only explicit labels with units become numeric evidence.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .models import normalize_text, number
from .ocr import recognize, recognize_cell

FIGURE_ID = r'(\d+)\s*([A-Z]?(?![A-Za-z]))'


def figure_references(text):
    refs = set()
    pattern = rf'(?:\bFIG(?:URE)?S?\.?|图)\s*{FIGURE_ID}(?:\s*(?:to|through|至|到|[-–])\s*{FIGURE_ID})?'
    for m in re.finditer(pattern, text, re.I):
        first = m[1]+m[2].upper()
        refs.add(first)
        if m[3]:
            refs.add(m[3]+m[4].upper())
            if m[1] == m[3] and m[2] and m[4] and m[2].upper() <= m[4].upper():
                refs.update(m[1]+chr(c) for c in range(ord(m[2].upper()),ord(m[4].upper())+1))
    return refs


def page_bbox(box, angle, width, height, scale):
    def inverse(x,y):
        if angle == 90: return width-y,x
        if angle == 180: return width-x,height-y
        if angle == 270: return y,height-x
        return x,y
    points = [inverse(x,y) for x in (box[0],box[2]) for y in (box[1],box[3])]
    return [min(p[0] for p in points)/scale,min(p[1] for p in points)/scale,
            max(p[0] for p in points)/scale,max(p[1] for p in points)/scale]


def numeric_label_cell(rgb):
    """Separate the number between a printed colon and spaced trailing unit.

    Connected glyphs are allowed. We locate the colon's two dots and the unit
    gap, rather than assuming a fixed number of characters or replacing O/0.
    """
    import cv2
    import numpy as np
    _,_,stats,_ = cv2.connectedComponentsWithStats((np.mean(rgb,axis=2)<160).astype('uint8'))
    glyphs = sorted([s for s in stats[1:] if s[4]>=2],key=lambda s:s[0])
    if not glyphs: return None
    height = max(s[3] for s in glyphs)
    pairs = [(a,b) for a in glyphs for b in glyphs if a[1]<b[1]
             and abs(a[0]-b[0])<2 and a[0]<rgb.shape[1]*.5
             and a[3]<height*.5 and b[3]<height*.5
             and b[1]>a[1]+a[3] and b[1]-a[1]<height]
    if len(pairs)!=1: return None
    left = max(s[0]+s[2] for s in pairs[0])+1
    numeric = [s for s in glyphs if s[0]>=left]
    gaps = [(b[0]-(a[0]+a[2]),a[0]+a[2]) for a,b in zip(numeric,numeric[1:])
            if a[0]>rgb.shape[1]*.6 and rgb.shape[1]-b[0]<height*3]
    if not gaps: return None
    gap,right = max(gaps)
    if gap<height*.65: return None
    cell = rgb[:,left:right+1]
    raw = normalize_text(recognize_cell(cell)).replace(' ','')
    if re.fullmatch(r'[+-]?\d+(?:\.\d+)?',raw): return number(raw)
    # Retain every ink pixel, varying only white horizontal padding. This can
    # resolve narrow serif 1 glyphs without a text-level t->1 substitution.
    xs = np.where((np.mean(cell,axis=2)<160).any(axis=0))[0]
    alternatives=set()
    for padding in (1,2,3):
        crop=cell[:,max(0,min(xs)-padding):max(xs)+padding+1]
        raw=normalize_text(recognize_cell(crop)).replace(' ','')
        if re.fullmatch(r'[+-]?\d+(?:\.\d+)?',raw): alternatives.add(number(raw))
    return next(iter(alternatives)) if len(alternatives)==1 else None


def parse_labels(words, text, rgb=None):
    """Strict numeric extraction, testable without a PDF or OCR runtime."""
    waves, heights, errors = [],[],[]
    is_color = bool(re.search(r'l[ao]teral\s+col[o0]r|色差',text,re.I))
    is_fan = bool(re.search(r'transverse\s+ray\s+fan|ray\s+fan|光线扇|像差曲线',text,re.I))
    is_plot = is_color or is_fan or bool(re.search(r'aberr|spherical|field\s+(?:height|curves)|tangential|sagittal|像差|场曲',text,re.I))
    legend = is_plot and sum(bool(re.search(r'\bnm\b|纳米',w['text'],re.I)) for w in words)>=2
    for original in words:
        word=original
        if re.match(r'(?:I[MNH][AGR]|image\s*height|像高)\s*[:：]',normalize_text(word['text']),re.I):
            # Detectors can split the label, number and unit into three boxes.
            parts=[word]
            for other in sorted(words,key=lambda w:w['x']):
                last=parts[-1]
                if re.search(r'(?:[MH]{1,2}|毫米)$',parts[-1]['text'],re.I): break
                gap=other['x']-(last['x']+last['width'])
                same_line=abs(other['y']+other['height']/2-(word['y']+word['height']/2))<max(word['height'],other['height'])*.6
                if 0<=gap<max(last['height'],other['height'])*3 and same_line:
                    parts.append(other)
            if len(parts)>1:
                x,y=min(p['x'] for p in parts),min(p['y'] for p in parts)
                word=dict(text=' '.join(p['text'] for p in parts),x=x,y=y,
                          width=max(p['x']+p['width'] for p in parts)-x,height=max(p['y']+p['height'] for p in parts)-y)
        raw = normalize_text(word['text']).strip()
        if legend and re.search(r'\bnm\b|纳米',raw,re.I):
            # Line-style dashes/dots are legend prefixes, never a numeric sign.
            clean = re.sub(r'^[.·…\s\-]+(?=\d)', '', raw)
            m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(nm|μm|um|纳米)',clean,re.I)
            if m:
                value = number(m[1])*(.001 if m[2].lower() in ('nm','纳米') else 1)
                waves.append({'value':value,'word':word})
            else:
                errors.append('波长图例数值未能无歧义解析：'+raw)
        if is_fan and re.match(r'(?:I[MNH][AGR]|image\s*height|像高)\s*[:：]',raw,re.I):
            m = re.fullmatch(r'(?:IMA|IMG|image\s*height|像高)\s*[:：]\s*([+-]?\d+(?:\.\d+)?)\s*(?:mm|毫米)',raw,re.I)
            value = number(m[1]) if m else None
            if rgb is not None:
                x,y,w,h = [int(word[k]) for k in ('x','y','width','height')]
                cell = rgb[max(0,y-3):y+h+3,max(0,x-3):x+w+3]
                local = numeric_label_cell(cell)
                if local is not None and value is not None and local != value:
                    errors.append('像高局部识别与整行数值冲突：'+raw)
                    continue
                if local is not None: value = local
            if value is None: errors.append('像高标注未能无歧义解析：'+raw)
            else: heights.append({'value':value,'word':word})
    return waves,heights,errors


def angle_labels(words, errors=None):
    """Use explicit degree symbols next to field labels, never normalized ratios."""
    result=[]
    field_words=[w for w in words if re.search(r'FIELD|视场',w['text'],re.I)]
    if not field_words: return result
    for word in words:
        raw=normalize_text(word['text'])
        match=re.search(r'\(?\s*([+-]?\d+(?:\.\d+)?)\s*\)?\s*[°º˚]',raw)
        near=any(abs(w['x']-word['x'])<max(w['width'],word['width']) and
                 0<=word['y']-w['y']<max(w['height'],word['height'])*4 for w in field_words)
        if not match:
            if near and errors is not None and re.search(r'\([^)]*\d[^)]*\)',raw):
                errors.append('视场标注单位或数字未能完整解析：'+raw)
            continue
        if near:
            result.append({'value':number(match[1]),'word':word})
    return result


def extract_figure(page, page_number, cache: Path):
    import numpy as np
    # The renderer handles PDF rotation metadata; physical text rotation inside
    # a scanned sheet still needs these four explicitly tested orientations.
    image = page.to_image(resolution=250).original.convert('RGB')
    trials=[]
    for angle in (0,90,180,270):
        path=cache/f'figure-{page_number}-{angle}.png'
        image.rotate(angle,expand=True).save(path)
        rec=recognize(path)
        horizontal='\n'.join(w['text'] for l in rec['lines'] for w in l['words'] if w['width']>w['height']*1.5)
        refs=figure_references(horizontal)
        score=10*len(refs)+5*len(re.findall(r'l[ao]teral\s+color|transverse\s+ray\s+fan|modulus|spatial\s+frequency',horizontal,re.I))
        trials.append((score,angle,rec))
    score,angle,rec=max(trials,key=lambda t:t[0])
    refs=figure_references(rec['text'])
    if score==0 or len(refs)!=1:
        return {'page':page_number,'id':None,'errors':['附图编号或方向未能唯一确定'], 'text':rec['text']}
    words=[w for line in rec['lines'] for w in line['words']]
    waves,heights,errors=parse_labels(words,rec['text'],np.array(image.rotate(angle,expand=True)))
    angles=angle_labels(words,errors)
    def evidence(item):
        word=item['word']; x,y,w,h=[word[k] for k in ('x','y','width','height')]
        return {'value':item['value'],'source':{'page':page_number,'origin':'ocr','raw':word['text'],
                'bbox':page_bbox([x,y,x+w,y+h],angle,image.width,image.height,250/72)}}
    result={'id':next(iter(refs)),'page':page_number,'rotation':angle,'text':rec['text'],
            'wavelengths':[evidence(v) for v in waves], 'image_heights':[evidence(v) for v in heights],
            'field_angles':[evidence(v) for v in angles], 'errors':errors}
    (cache/f'figure-{page_number}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
