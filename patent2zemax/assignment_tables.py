"""Legacy radius prescriptions with R/D/N/V assignments instead of a surface column."""
import re
import numpy as np
from .ocr import recognize, recognize_cell
from .models import normalize_text
from .curvature_tables import assignment_number_image


def read_assignment(cell):
    import cv2
    cell=cell.copy()
    dark=(np.mean(cell,axis=2)<160).astype('uint8')
    count,labels,stats,_=cv2.connectedComponentsWithStats(dark)
    for i in range(1,count):
        x,y,w,h,area=stats[i]
        if area<20 or w>cell.shape[1]*.8:
            cell[labels==i]=255
    if np.count_nonzero(np.mean(cell,axis=2)<160)<35:return ''
    raw=normalize_text(recognize_cell(cell))
    # Labels identify quantities, not numbers to import. Repeated '=' is a
    # printed typo in some old prescriptions; it does not change the number.
    match=re.fullmatch(r'[RDNV]\w*\s*(?:=\s*)+([+-]?\s*\d+(?:\.\d*)?)',raw)
    if match:return match[1].replace(' ','')
    numeric=assignment_number_image(cell,raw)
    if numeric and numeric!='无法确认':return numeric.strip()
    _,_,glyphs,_=cv2.connectedComponentsWithStats((np.mean(cell,axis=2)<160).astype('uint8'))
    glyphs=[s for s in glyphs[1:] if s[4]>20]
    height=max((s[3] for s in glyphs),default=0)
    bars=[s for s in glyphs if s[2]>2*s[3] and s[3]<height*.4 and s[0]<cell.shape[1]*.55]
    pairs=[(a,b) for a in bars for b in bars if 0<b[1]-a[1]<height*.6 and abs(a[0]-b[0])<5 and abs(a[2]-b[2])<10]
    if pairs:
        left=max(s[0]+s[2] for pair in pairs for s in pair)+1
        value=normalize_text(recognize_cell(cell[:,left:])).replace(' ','')
        if re.fullmatch(r'[+-]?\d+(?:\.\d*)?',value):return value
        # A single long printed minus can be OCR'd as '--'. Read the
        # magnitude separately only when geometry proves one leading bar.
        tail=[s for s in glyphs if s[0]>=left]
        tall=[s for s in tail if s[3]>height*.55]
        if tall:
            start=min(s[0] for s in tall)
            signs=[s for s in tail if s[0]+s[2]<=start and s[2]>s[3]*2.5 and s[2]>height*.35]
            if len(signs)==1:
                magnitude=normalize_text(recognize_cell(cell[:,start:])).replace(' ','')
                if re.fullmatch(r'\d+(?:\.\d*)?',magnitude):return '-'+magnitude
    match=re.fullmatch(r'[NV]\s*\d+\s+([\d.]+)',raw)
    return match[1] if match else 'unresolved:'+raw


def extract_assignment_tables(page, blocks, cache, page_number):
    def text(b):
        return b.get('text') or ' '.join(' '.join(r) for r in b.get('rows', []))
    groups=[]
    for column in (0,1):
        group=[]
        for b in sorted([b for b in blocks if b.get('type')!='table'
                         and b.get('layout_column',int(b['bbox'][0]>=page.width/2))==column],key=lambda b:b['bbox'][1]):
            value=normalize_text(text(b))
            if re.match(r'^R[\w]*\s*=',value) and (not group or b['bbox'][1]-group[-1]['bbox'][3]<15):
                group.append(b)
            else:
                if len(group)>=4:groups.append(group)
                group=[b] if re.match(r'^R[\w]*\s*=',value) else []
        if len(group)>=4:groups.append(group)
    output=[]
    for i,group in enumerate(groups):
        context=[b for b in blocks if 0 <= group[0]['bbox'][1]-b['bbox'][1]<70
                 and b.get('layout_column',int(b['bbox'][0]>=page.width/2))==group[0].get('layout_column',0)]
        if not any(re.search(r'Embodiment\s*\d|Example\s*\d|Table\s*[IVX\d]',text(b),re.I) for b in context):
            continue  # Do not turn repeated claim equations into extra examples.
        # Requiring all four named quantities excludes aberration tables and prose.
        if not all(re.search(rf'{k}\w*\s*=',text(group[0])) for k in 'RDNV'):
            continue
        box=[max(0,min(b['bbox'][0] for b in group)-3),max(0,group[0]['bbox'][1]-3),
             min(page.width,max(b['bbox'][2] for b in group)+4),min(page.height,group[-1]['bbox'][3]+3)]
        image=page.crop(box).to_image(resolution=600).original.convert('RGB')
        path=cache/f'page-{page_number}-assignments-{i}.png';image.save(path)
        rec=recognize(path)
        words=[w for line in rec['lines'] for w in line['words']]
        first={k:next((w for w in sorted(words,key=lambda w:w['y']) if re.match(rf'^{k}\w*\s*=',normalize_text(w['text']))),None) for k in 'RDNV'}
        if any(v is None for v in first.values()):continue
        starts=[first[k]['x'] for k in 'RDNV']
        if starts!=sorted(starts):continue
        edges=[0]+[(first[a]['x']+first[a]['width']+first[b]['x'])/2 for a,b in zip('RDN','DNV')]+[image.width]
        rgb=np.array(image);scale=600/72
        rows=[['Surface','Radius','Thickness','Index','Abbe']]
        centers=[(b['bbox'][1]+b['bbox'][3])/2 for b in group]
        bands=[box[1]]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[box[3]]
        for j,b in enumerate(group):
            top=max(0,int((bands[j]-box[1])*scale))
            bottom=min(image.height,int((bands[j+1]-box[1])*scale))
            cells=[]
            for k,left,right in zip('RDNV',edges,edges[1:]):
                cell=rgb[top:bottom,int(left):int(right)]
                cells.append(read_assignment(cell))
            rows.append([str(j+1)]+cells)
        # A stated back focal distance supplies the last surface-to-image gap.
        below=[b for b in blocks if -2<=b['bbox'][1]-box[3]<18 and abs(b['bbox'][0]-box[0])<40]
        for b in below:
            if not re.search(r'b\.?\s*f\.?\s*=',text(b),re.I):continue
            bb=b['bbox'];crop=page.crop((max(0,bb[0]-2),max(0,bb[1]-2),min(page.width,bb[2]+2),min(page.height,bb[3]+2)))
            reread=recognize_cell(np.array(crop.to_image(resolution=600).original.convert('RGB')))
            m=re.search(r'b\.?\s*f\.?\s*=\s*(\d+\.\d+)',reread,re.I)
            if m:
                rows[-1][2]=m[1]
        output.append(dict(type='table',origin='ocr',bbox=box,rows=rows,
                           extraction='radius_assignments',layout_column=group[0].get('layout_column',0)))
    return output
