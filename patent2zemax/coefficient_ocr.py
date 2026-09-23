"""Recover ambiguous ruled-table coefficient headers from their printed subscripts."""
import re
import numpy as np

from .ocr import grid_lines, recognize_cell


def printed_order(rgb):
    import cv2
    if not rgb.size:
        return None
    _, _, stats, _ = cv2.connectedComponentsWithStats((np.mean(rgb, axis=2)<160).astype('uint8'))
    glyphs = sorted([s for s in stats[1:] if s[4]>10], key=lambda s:s[0])
    if len(glyphs)<2:
        return None
    x,y,w,h,_ = glyphs[0]
    if recognize_cell(rgb[max(0,y-4):y+h+4,max(0,x-4):x+w+4]).lower() != 'a':
        return None
    lower = glyphs[1:]
    if any(g[0]<=x+w or g[1]<=y+h*.2 or g[3]>=h for g in lower):
        return None
    left,top = min(g[0] for g in lower),min(g[1] for g in lower)
    right,bottom = max(g[0]+g[2] for g in lower),max(g[1]+g[3] for g in lower)
    value = recognize_cell(rgb[max(0,top-4):bottom+4,max(0,left-4):right+4])
    return int(value) if re.fullmatch(r'\d{1,2}',value) and 1<=int(value)<=16 else None


def refine_headers(page, box, image, rows, cache, prefix):
    if not rows or len(rows)<2:
        return []
    labels = [re.sub(r'\s+','',str(v or '')).lower() for v in rows[0]]
    known = {int(v[1:]) for v in labels if re.fullmatch(r'a\d+',v)}
    if len(known)<2:
        return []
    xs,ys = grid_lines(np.array(image))
    if len(xs)!=len(labels)+1 or len(ys)<2:
        return []
    repairs=[]
    for col,label in enumerate(labels):
        if not label.startswith('a') or re.fullmatch(r'a\d+',label):
            continue
        bounds=[box[0]+xs[col]*72/200+1.5,box[1]+ys[0]*72/200+1.5,
                box[0]+xs[col+1]*72/200-1.5,box[1]+ys[1]*72/200-1.5]
        if bounds[2]<=bounds[0] or bounds[3]<=bounds[1]:
            continue
        crop=page.crop(bounds).to_image(resolution=600).original.convert('RGB')
        path=cache/f'{prefix}-header-{col}.png';crop.save(path)
        order=printed_order(np.array(crop))
        if order is None or order in known:
            continue
        repairs.append(dict(column=col,original=rows[0][col],corrected=f'A{order}',
                            bbox=bounds,image=str(path),method='独立识别字母 a 和印刷下标'))
        rows[0][col]=f'A{order}';known.add(order)
    return repairs
