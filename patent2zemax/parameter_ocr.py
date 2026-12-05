"""Re-read compact parameter rows at native detail, without repairing digit strings."""
import re

from .models import normalize_text, number
from .ocr import recognize_cell


FNO_LABEL = r'(?:F\s*\.?\s*No\.?|F\s*/?\s*#|F[ -]?number|光圈(?:数|值)?(?:\s*[:：]?\s*F)?|F数)'
PARAMETER_LABEL = re.compile(rf'(?:{FNO_LABEL}|EFL|EPD|ENPD|入瞳直径)\s*[:：=]?', re.I)


def refine_narrative_lines(page, blocks):
    """Re-read small parameter/formula glyphs without shrinking an entire column."""
    import numpy as np
    for block in blocks:
        if block.get('type') != 'ocr':
            continue
        text = ' '.join(' '.join(r) for r in block.get('rows', []))
        if re.search(r'\bS\d+[*#]', text):
            continue
        if not re.search(r'F[ -]?num|[F1I]\s*[#＃]|EFL|1.*[+\-].*k|(?:first|firs1|second|third|fourth|fifth)\s+[ec]mbodim', text, re.I):
            continue
        x0,y0,x1,y1 = block['bbox']
        if y1-y0 > 25:
            continue
        box=(max(0,x0-2),max(0,y0-2),min(page.width,x1+2),min(page.height,y1+2))
        rgb=np.array(page.crop(box).to_image(resolution=600).original.convert('RGB'))
        value=normalize_text(recognize_cell(rgb))
        if value:
            block['original_text']=text
            block['rows']=[[value]]


def refine_parameter_rows(page, blocks, cache, page_number):
    """Only short two-cell rows are candidates; prose constraints stay untouched."""
    import numpy as np
    for i, block in enumerate(blocks):
        rows = block.get('rows', [])
        if block['type'] != 'ocr' or len(rows) != 1 or len(rows[0]) != 2:
            continue
        label, original = rows[0]
        if not PARAMETER_LABEL.fullmatch(normalize_text(label)):
            continue
        box = block['bbox']
        if box[3]-box[1] > 22:
            continue
        crop_box = [max(0,box[0]-1),max(0,box[1]-1),min(page.width,box[2]+1),min(page.height,box[3]+1)]
        image = page.crop(crop_box).to_image(resolution=600).original.convert('RGB')
        rgb = np.array(image)
        ink = np.where(np.any(np.mean(rgb,axis=2)<170,axis=0))[0]
        gaps = [(a,b) for a,b in zip(ink,ink[1:]) if b-a > rgb.shape[0]*1.5]
        if not gaps:
            continue
        _, right = max(gaps,key=lambda g:g[1]-g[0])
        numeric = rgb[:,max(0,right-3):]
        value = normalize_text(recognize_cell(numeric))
        try:
            parsed = number(value)
            if parsed is None:
                continue
        except ValueError:
            continue
        path = cache/f'page-{page_number}-parameter-{i}.png'
        image.save(path)
        block['rows'] = [[label,value]]
        block['parameter_ocr'] = dict(original=original,value=value,resolution=600,image=str(path))
