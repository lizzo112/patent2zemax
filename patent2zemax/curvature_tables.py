"""Staggered c/t/s prescriptions: curves at interfaces, media between them."""
import json
import re
from pathlib import Path

from .models import Prescription, Surface, Material, Source, FieldPoint, number, normalize_text
from .ocr import recognize, recognize_cell


def _numeric(raw, assignment=False):
    value=normalize_text(raw)
    if value.startswith('无法确认'):return None
    if assignment:
        if '=' not in value: return None
        value=value.split('=',1)[1]
    try:return number(value)
    except ValueError:return None


def assignment_number_image(rgb, original):
    """Separate the equals sign from the value, keeping a following minus sign."""
    import cv2
    import numpy as np
    if not rgb.size:return None
    _,_,stats,_=cv2.connectedComponentsWithStats((np.mean(rgb,axis=2)<160).astype('uint8'))
    glyphs=[s for s in stats[1:] if s[4]>5]
    if not glyphs:return None
    height=max(s[3] for s in glyphs)
    bars=[s for s in glyphs if s[2]>s[3]*2.5 and s[3]<height*.4 and s[0]<rgb.shape[1]*.55]
    pairs=[(a,b) for a in bars for b in bars if 0<b[1]-a[1]<height*.6 and
           abs(a[0]-b[0])<4 and abs(a[2]-b[2])<6]
    if len(pairs)!=1:return None
    left=max(s[0]+s[2] for s in pairs[0])+1
    numeric=[s for s in glyphs if s[0]>=left]
    tall=[s for s in numeric if s[3]>height*.55]
    if not tall:return None
    first=min(s[0] for s in tall);bottom=float(np.median([s[1]+s[3] for s in tall]))
    negative=any(s[0]<first and s[2]>s[3]*2.5 and s[2]>height*.35 for s in numeric)
    point=any(s[3]<height*.4 and s[2]<height*.5 and s[1]+s[3]>bottom-height*.3 for s in numeric)
    options=[original.split('=',1)[1]] if '=' in original else []
    options.append(normalize_text(recognize_cell(rgb[:,left:])))
    for raw in options:
        value=_numeric(raw)
        if value is None or (value<0)!=negative or (point and '.' not in raw):continue
        return raw
    return '无法确认'


def extract_curvature_tables(page, blocks, cache, page_number):
    import cv2
    import numpy as np
    candidates=[]
    for block in blocks:
        text=block.get('text') or ' '.join(' '.join(r) for r in block.get('rows',[]))
        if re.search(r'curvat(?:ure|ire)',text,re.I) and not re.search(r'radius|radii',text,re.I) and re.search(r'thick',text,re.I) and re.search(r'abbe',text,re.I):
            candidates.append(block)
    found=[]
    scale=400/72
    for idx,header in enumerate(candidates):
        x0,y0,x1,y1=header['bbox']
        box=[max(0,x0-6),max(0,y0-12),min(page.width,x1+8),min(page.height,y0+270)]
        rgb=np.array(page.crop(box).to_image(resolution=400).original.convert('RGB'))
        dark=(np.mean(rgb,axis=2)<160).astype('uint8')*255
        horizontal=cv2.morphologyEx(dark,cv2.MORPH_OPEN,np.ones((1,40),np.uint8))
        horizontal=cv2.dilate(horizontal,np.ones((15,1),np.uint8))
        ys=np.where(np.mean(horizontal>0,axis=1)>.55)[0]
        groups=[]
        for y in ys:
            if not groups or y-groups[-1][-1]>9:groups.append([y])
            else:groups[-1].append(y)
        rules=[float(np.median(g)) for g in groups]
        separators=[y for y in rules if y>(y1-box[1])*scale and y<(y1-box[1]+20)*scale]
        if not separators:continue
        sep=separators[0]
        closing=next((y for y in rules if y>sep+35*scale),None)
        if closing is None:continue
        box[3]=min(page.height,box[1]+(closing+5)/scale)
        image=page.crop(box).to_image(resolution=400).original.convert('RGB')
        path=cache/f'page-{page_number}-curvature-{idx}.png';image.save(path)
        rec=recognize(path);rgb=np.array(image)
        words=[w for l in rec['lines'] for w in l['words']]
        headings={}
        for w in words:
            if w['y']>sep:continue
            for key,pattern in [('c',r'curvat'),('d',r'th(?:ick|iek)'),('n',r'refractive'),('v',r'abbe')]:
                if re.search(pattern,w['text'],re.I):headings[key]=w
        if len(headings)!=4:continue
        centers=[headings[k]['x']+headings[k]['width']/2 for k in ['c','d','n','v']]
        if centers!=sorted(centers):continue
        edges=[max(0,headings['c']['x']-40)]+[(a+b)/2 for a,b in zip(centers,centers[1:])]+[image.width]
        # Use grid lines when available; headers center over columns of unequal widths.
        vertical=cv2.HoughLinesP((np.mean(rgb,axis=2)<160).astype('uint8')*255,1,np.pi/180,
            60,minLineLength=int((closing-sep)*.3),maxLineGap=25)
        if vertical is not None:
            xs=[(a[0]+a[2])/2 for a in vertical.reshape(-1,4) if abs(a[2]-a[0])<abs(a[3]-a[1])*.035]
            for j in range(1,4):
                between=[x for x in xs if centers[j-1]<x<centers[j]]
                if between:edges[j]=float(np.median(between))
            left=[x for x in xs if centers[0]-260<x<centers[0]-30]
            if left:edges[0]=max(left)
        if any(b-a<20 for a,b in zip(edges,edges[1:])):continue
        def column_words(col):
            return sorted([w for w in words if sep<w['y']+w['height']/2<closing and
                edges[col]<w['x']+w['width']/2<edges[col+1] and
                ('=' in normalize_text(w['text']) or re.match(r'[cC]\s*\d',w['text']))],key=lambda w:w['y'])
        cs,ds=column_words(0),column_words(1)
        if len(cs)<4 or len(ds)<3:continue
        if sum(bool(re.match(r'[cC]',w['text'])) for w in cs)<len(cs)*.5:continue
        def cell(col,y,height):
            attempts=[]
            for factor in [1,.8,1.15]:
                crop=rgb[max(int(sep+4),int(y-height*factor)):min(int(closing-4),int(y+height*factor)),
                         int(edges[col]+9):int(edges[col+1]-9)]
                raw=normalize_text(recognize_cell(crop));attempts.append(raw)
                if col<2:
                    numeric=assignment_number_image(crop,raw)
                    if numeric=='无法确认':continue
                    if numeric is not None:return '数字区域='+numeric
                if _numeric(raw,col<2) is not None:return raw
            return '无法确认：'+attempts[0]
        curves=[];media=[]
        for w in cs:
            y=w['y']+w['height']/2
            raw=cell(0,y,w['height']*.65)
            curves.append(dict(y=box[1]+y/scale,value=_numeric(raw,True),raw=raw))
        for i,w in enumerate(ds):
            y=w['y']+w['height']/2
            nearest=min([abs(y-(other['y']+other['height']/2)) for other in ds if other is not w],default=30)
            h=min(w['height']*.8,nearest*.43)
            raw=cell(1,y,h);n=cell(2,y,h);v=cell(3,y,h)
            # Air may be centered across the n and V columns.
            air=any(re.search(r'\bair\b',other['text'],re.I) and abs(other['y']+other['height']/2-y)<h
                    for other in words if other['x']>edges[2])
            media.append(dict(y=box[1]+y/scale,value=_numeric(raw,True),raw=raw,air=air,
                              nd=None if air else _numeric(n),vd=None if air else _numeric(v),material_raw=n+' | '+v))
        context=[b for b in blocks if b['bbox'][3]<=y0 and y0-b['bbox'][3]<90 and
                 abs((b['bbox'][0]+b['bbox'][2])/2-(x0+x1)/2)<(x1-x0)/2]
        text='\n'.join(b.get('text') or ' '.join(' '.join(r) for r in b.get('rows',[])) for b in context)
        result=dict(type='curvature_table',origin='ocr',bbox=box,text=text,curves=curves,media=media,
            layout_column=header.get('layout_column',int(x0>=page.width/2)),image=str(path))
        for item in curves+media:item.update(page=page_number,bbox=box)
        (cache/f'page-{page_number}-curvature-{idx}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        found.append(result)
    return found


def parse_curvature_tables(doc):
    import copy
    groups={}
    romans={'I':'1','II':'2','III':'3','IV':'4','V':'5','VI':'6','VII':'7','VIII':'8','IX':'9','X':'10'}
    for page in doc['pages']:
        for block in page['blocks']:
            if block['type']!='curvature_table':continue
            labels=re.findall(r'(?:EXAMPLE|TABLE)\s*([IVX]+|\d+)\b',block['text'],re.I)
            label=labels[-1].upper() if labels else None
            key=romans.get(label,label) if label else f'page-{page["page"]}-{block["bbox"]}'
            if key not in groups:
                groups[key]=(page['page'],copy.deepcopy(block));continue
            base=groups[key][1]
            base.setdefault('duplicate_pages',[]).append(page['page'])
            base['text']+='\n'+block['text']
            for column,fields in [('curves',['value']),('media',['value','nd','vd','air'])]:
                if len(base[column])!=len(block[column]):
                    base.setdefault('conflicts',[]).append('重复曲率表行数不一致，不能自动合并');continue
                for i,(a,b) in enumerate(zip(base[column],block[column])):
                    for field in fields:
                        if a[field] is None and b[field] is not None:
                            a[field]=b[field]
                            a.setdefault('recovered',{})[field]=dict(page=b['page'],bbox=b.get('bbox',block['bbox']),raw=b['raw'] if field=='value' else b.get('material_raw',''))
                        elif a[field] is not None and b[field] is not None and a[field]!=b[field]:
                            base.setdefault('conflicts',[]).append(f'重复曲率表 {column} 第 {i+1} 项 {field} 不一致：{a[field]} / {b[field]}')
    result=[]
    for page_number,block in groups.values():
        page={'page':page_number}
        text=block['text'];curves=block['curves'];media=block['media']
        name=re.findall(r'(?:EXAMPLE|TABLE)\s*([IVX]+|\d+)\b',text,re.I)
        p=Prescription(title=doc['name'],document_id=doc['document_id'],language='en',
            embodiment='曲率表 '+(name[-1] if name else str(len(result)+1)))
        p.notes.extend(doc.get('notes',[]))
        if any(m['y']<=curves[0]['y'] for m in media):
            p.source_conflicts.append('首个曲率面之前存在介质/厚度行，可能漏识别首面')
        if re.search(r'aspheri[cs]|非球面','\n'.join(pg.get('text','') for pg in doc['pages']),re.I):
            p.source_conflicts.append('曲率表所在文档含非球面说明，需补充面型和非球面系数后导入')
        src=dict(page=page['page'],bbox=block['bbox'],origin='ocr')
        p.source_conflicts.extend(block.get('conflicts',[]))
        if block.get('duplicate_pages'):p.notes.append('已合并重复处方表，补读来源页：'+str(block['duplicate_pages']))
        def evidence(item,field,raw):
            recovered=item.get('recovered',{}).get(field)
            return Source(**{**src,'page':recovered['page'] if recovered else item.get('page',page_number),
                             'bbox':recovered['bbox'] if recovered else item.get('bbox',block['bbox'])},
                raw=recovered['raw'] if recovered else raw)
        def scalar(pattern):
            matches=re.findall(pattern,text,re.I)
            return _numeric(matches[-1]) if matches else None
        f=scalar(r'(?<!Back )Focal\s*Length\s*[=:]\s*([\d.]+)')
        fno=scalar(r'Relative\s*Ap\w*\s*[=:]\s*F\s*/\s*([\d.]+)')
        fov_values=[_numeric(v) for v in re.findall(r'Total\s*Fi[ec][li]d\s*of\s*[VW][il]ew\s*[=:]\s*([\d.]+)',text,re.I)]
        fov_values=[v for v in fov_values if v is not None and 0<v<180]
        fov=fov_values[0] if fov_values else None
        if len(set(fov_values))>1:p.source_conflicts.append('重复表的全视场角不一致')
        bfl=scalar(r'Back\s*Focal\s*Length\s*\([^)]*\)\s*[=:]\s*([\d.]+)')
        p.system.object_distance='Infinity'
        p.assumptions.append('未提供物距，采用无穷远。')
        if f==1:
            p.system.units='mm';p.system.targets['efl']=f
            p.assumptions.append('处方按焦距 1.000 归一化，暂以焦距 1 mm 建模；不是原镜头实际尺寸。')
            p.system.sources['units']=Source(origin='assumption',raw=p.assumptions[-1])
        if fno is not None:
            p.system.aperture_type='image_fno';p.system.aperture_value=fno
            p.system.sources['aperture_value']=Source(**src,raw='Relative Aperture F/'+str(fno))
            p.system.sources['aperture_type']=p.system.sources['aperture_value']
        if fov is not None:
            p.system.targets['full_fov']=fov;p.system.field_type='angle'
            p.system.fields=[FieldPoint(),FieldPoint(y=fov/2)]
            p.system.sources['fields']=Source(**src,raw='Total Field of View='+str(fov))
        if bfl is not None:p.system.targets['bfl']=bfl
        for i,c in enumerate(curves):
            following=curves[i+1]['y'] if i+1<len(curves) else float('inf')
            segments=[m for m in media if c['y']<m['y']<following]
            radius=None if c['value'] is None else 'Infinity' if c['value']==0 else 1/c['value']
            s=Surface(source_id=str(len(p.surfaces)+1),kind='standard',radius=radius,
                sources={'radius':evidence(c,'value',c['raw']+'；曲率取倒数 R=1/c，c=0 为平面')},
                comment=f'原表曲率面 c{i+1}')
            s.sources['radius'].origin='derived'
            s.sources['radius'].raw+=f'；采用曲率 {c["value"]}，换算半径 {radius}'
            if len(segments)==1:
                m=segments[0];s.thickness=m['value']
                s.material=Material(mode='air') if m['air'] else Material(mode='auto',nd=m['nd'],vd=m['vd'])
                s.sources['thickness']=evidence(m,'value',m['raw'])
                s.sources['material.nd']=evidence(m,'nd',m['material_raw'])
                s.sources['material.vd']=evidence(m,'vd',m['material_raw'])
            elif len(segments)==2 and all(m['air'] for m in segments) and re.search(
                r'diaphragm|aperture\s*stop|光阑','\n'.join(pg.get('text','') for pg in doc['pages']),re.I):
                s.thickness=segments[0]['value'];s.material=Material(mode='air')
                s.sources['thickness']=evidence(segments[0],'value',segments[0]['raw'])
                p.surfaces.append(s)
                s=Surface(source_id=str(len(p.surfaces)+1),kind='standard',radius='Infinity',is_stop=True,
                    thickness=segments[1]['value'],material=Material(mode='air'),comment='两段空气间隔之间的光阑',
                    sources={'thickness':evidence(segments[1],'value',segments[1]['raw']),
                             'is_stop':Source(origin='assumption',raw='两段连续空气间隔的公共边界作为光阑，需核对示意图')})
                p.assumptions.append('两段连续空气间隔之间插入光阑，保留两段原始距离；需核对示意图。')
            elif not segments and i==len(curves)-1:
                s.thickness=bfl;s.material=Material(mode='air')
                s.sources['thickness']=Source(**src,raw='Back Focal Length='+str(bfl))
            else:
                p.source_conflicts.append(f'曲率面 c{i+1} 的间隔/介质无法唯一关联，未自动补零')
            p.surfaces.append(s)
        fingerprint=lambda q:[(s.radius,s.thickness,s.is_stop,s.material.model_dump()) for s in q.surfaces]
        duplicate=next((q for q in result if fingerprint(q)==fingerprint(p) and q.system==p.system),None)
        if duplicate:
            duplicate.notes.append(f'PDF 第 {page["page"]} 页的重复处方表已合并')
        else:result.append(p)
    return result
