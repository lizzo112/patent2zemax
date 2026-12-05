"""Locate three-rule tables in scanned patents before OCR shrinks the page."""
from __future__ import annotations

import re
from pathlib import Path

from .models import normalize_text
from .surface_labels import LABEL
from .ocr import recognize, recognize_cell


def subscript_order(rgb):
    """Recognize the lower glyphs of a coefficient label as their own image."""
    import cv2
    import numpy as np
    if not rgb.size:
        return None
    _, _, stats, _ = cv2.connectedComponentsWithStats((np.mean(rgb,axis=2)<160).astype('uint8'))
    glyphs = [s for s in stats[1:] if s[4] > 6]
    if len(glyphs) < 2:
        return None
    baseline = float(np.median([s[1]+s[3] for s in glyphs]))
    height = max(s[3] for s in glyphs)
    lower = [s for s in glyphs if s[1]+s[3] > baseline+height*.15]
    if not lower:
        return None
    x0,y0 = min(s[0] for s in lower),min(s[1] for s in lower)
    x1,y1 = max(s[0]+s[2] for s in lower),max(s[1]+s[3] for s in lower)
    value = recognize_cell(rgb[max(0,y0-2):y1+2,max(0,x0-2):x1+2])
    return int(value) if re.fullmatch(r'\d{1,3}', value) else None


def regions(page):
    import cv2
    import numpy as np
    rgb = np.array(page.to_image(resolution=200).original.convert('RGB'))
    dark = (np.mean(rgb, axis=2) < 160).astype('uint8') * 255
    lines = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((1, int(rgb.shape[1] * .20)), np.uint8))
    contours, _ = cv2.findContours(lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    rules = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if h < 10:
            rules.append(tuple(v * 72 / 200 for v in (x, y, w, h)))
    groups = []
    for rule in sorted(rules, key=lambda r: r[1]):
        group = next((g for g in groups if abs(g[0][0]-rule[0]) < 3 and abs(g[0][2]-rule[2]) < 3), None)
        if group is None:
            groups.append([rule])
        else:
            group.append(rule)
    output = []
    for group in groups:
        if len(group) < 2:
            continue
        x, top, width, _ = group[0]
        for i in range(0, len(group)-1, 2):
            top, separator = group[i][1], group[i+1][1]
            if not 10 < separator-top < 55:
                continue
            if i+2 < len(group):
                bottom = group[i+2][1]
            else:
                # A continued table can lack a closing rule: stop before any lower,
                # overlapping table, or at the printable page boundary.
                below = [r[1] for r in rules if r[1] > separator+5 and r[0] < x+width and r[0]+r[2] > x]
                bottom = min(below, default=page.height-35)-2
            if bottom-separator > 320 or bottom-separator < 8:
                continue
            output.append({'bbox':[max(0,x-2),max(0,top-2),min(page.width,x+width+2),min(page.height,bottom+2)],
                           'header_bottom':separator})
    return output


def extract_table(page, region, path: Path):
    import numpy as np
    bbox = region['bbox']
    image = page.crop(tuple(bbox)).to_image(resolution=400).original.convert('RGB')
    image.save(path)
    rec = recognize(path)
    words = [w for line in rec['lines'] for w in line['words']]
    scale = 400/72
    sep = (region['header_bottom']-bbox[1])*scale
    headers = ' '.join(w['text'] for w in words if w['y']+w['height']/2 < sep)
    from .scan_matrix import extract_matrix
    matrix = extract_matrix(image, words, sep, bbox, page.width)
    if matrix:
        matrix['image_path']=str(path)
        return matrix
    optical = bool(re.search(r'curvature|radius|\bR\b', headers, re.I) and re.search(r'index|refractive|\bn_?d\b', headers, re.I))
    asphere = bool(re.search(r'aspheric|coefficient', headers, re.I))
    if not optical and not asphere:
        return None
    anchors = sorted([w for w in words if re.fullmatch(LABEL, re.sub(r'\s+', '', normalize_text(w['text'])), re.I)
                      and w['x'] < image.width*.15 and w['y'] > sep], key=lambda w:w['y'])
    if not anchors:
        return None
    centers = [w['y']+w['height']/2 for w in anchors]
    bands = [sep] + [(a+b)/2 for a,b in zip(centers, centers[1:])] + [image.height]
    body = [[w for w in words if top < w['y']+w['height']/2 < bottom]
            for top,bottom in zip(bands, bands[1:])]
    # The first complete row supplies geometric column boundaries, preserving
    # empty material cells instead of shifting an "Aperture Stop" remark into nd.
    sample = max(body, key=lambda row:len(row)) if optical else body[0]
    sample = sorted(sample, key=lambda w:w['x'])
    if optical:
        # Numeric lens rows have ID, R, T, index and Abbe; remarks are optional.
        sample = next((sorted(row,key=lambda w:w['x']) for row in body
                       if len(row) >= 5 and all(re.fullmatch(r'[+\-\d.]+', w['text'])
                                               for w in sorted(row,key=lambda w:w['x'])[1:5])), None)
        if sample is None:
            return None
        sample = sample[:6]
    edges = [0] + [(a['x']+a['width']+b['x'])/2 for a,b in zip(sample, sample[1:])] + [image.width]
    if optical:
        labels = ['Surface','Radius','Thickness','Refractive Index','Abbe Number','Remarks'][:len(sample)]
    else:
        labels = ['Surface']
        rgb = np.array(image)
        # Recognize the small coefficient subscript as a single cell, without a
        # detector that can drop isolated A6/A1 labels altogether.
        for left, right in zip(edges[1:-1], edges[2:]):
            cell = rgb[max(0,int(sep-12*scale)):int(sep-2*scale), int(left):int(right)]
            label = re.sub(r'\s+', '', normalize_text(recognize_cell(cell))).lower()
            if 'conic' in label or 'coefficientk' in label or label == 'k':
                labels.append('k')
            else:
                match = re.search(r'a_?(\d+)$', label)
                order = int(match[1]) if match else None
                if order is None:
                    for w in words:
                        if w['y']+w['height']/2 < sep and left <= w['x']+w['width']/2 < right and re.search(r'a\w*$',w['text'],re.I):
                            x,y,width,height = [int(w[k]) for k in ('x','y','width','height')]
                            order = subscript_order(rgb[max(0,y-2):y+height+2,max(0,x-2):x+width+2])
                            if order is not None:
                                break
                labels.append('A'+str(order) if order is not None else 'unresolved:'+label)
    rows = [labels]
    for row in body:
        cells = []
        for left, right in zip(edges, edges[1:]):
            items = sorted([w for w in row if left <= w['x']+w['width']/2 < right], key=lambda w:w['x'])
            cells.append(' '.join(w['text'] for w in items))
        rows.append(cells)
    result = {'type':'table','bbox':bbox,'origin':'ocr','rows':rows,
              'layout_column':2 if bbox[0] < page.width/2 < bbox[2] else int(bbox[0] >= page.width/2),
              'extraction':'scanned_three_rule_table'}
    return result
