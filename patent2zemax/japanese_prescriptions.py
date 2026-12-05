"""Japanese r/d assignments with explicit displaced subscripts and focus columns."""
import re

from .models import Prescription, Surface, Material, Source, FieldPoint, Wavelength, normalize_text, number
from .parameters import formula_notation

NUM = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+|×10\^?[+-]?\d+)?'


def parse_japanese(doc):
    lines=[]
    for page in doc['pages']:
        lines.extend((page['page'],normalize_text(line)) for line in page.get('native_text',page['text']).splitlines())
    if not any('レンズデータ' in line for _,line in lines):
        return []
    starts=[i for i,(_,line) in enumerate(lines) if re.fullmatch(r'【実施例\d+】',line)]
    known,_,_=formula_notation('\n'.join(p['text'] for p in doc['pages']))
    results=[]
    for start,end in zip(starts,starts[1:]+[len(lines)]):
        section=lines[start:end]
        p=Prescription(title=doc['name'],document_id=doc['document_id'],embodiment=section[0][1].strip('【】'),language='ja')
        p.system.units='mm'
        # Unit is a stated modeling assumption unless the text declares mm.
        p.assumptions.append('日文数值处方按 mm 建模；采用合焦数据表明确标注的无穷远列，未生成其他对焦配置。')
        p.system.sources['units']=Source(raw=p.assumptions[-1],origin='assumption')
        active=False
        values={}
        coeff_surface=None
        declared_orders=[]
        for i,(page,line) in enumerate(section):
            if 'レンズデータ' in line: active=True
            def src(raw=line): return Source(page=page,raw=raw,origin='pdf_text')
            if '非球面係数' in line and i+1<len(section):
                subs=section[i+1][1].split()
                if subs and all(v.isdigit() for v in subs) and len(subs)==len(re.findall(r'\bA\b',line)):
                    declared_orders=list(map(int,subs))
            # The subscript line is required; never manufacture a missing ID.
            assignment=re.match(r'^([rd])\s*(\d+)?\s*=\s*(Infinity|D\(\d+\)|FB|'+NUM+r')',line)
            if active and assignment:
                axis,idx,value=assignment.groups()
                if not idx and i+1<len(section) and re.fullmatch(r'\d+(?:\s+\d+)*',section[i+1][1]):
                    idx=section[i+1][1].split()[0]
                if idx is None:
                    p.source_conflicts.append(f'第{page}页参数下标未恢复：{line}')
                    continue
                if axis=='r':
                    if '結像面' in line:
                        active=False
                        continue
                    if idx=='0':continue
                    if any(s.source_id==idx for s in p.surfaces):
                        p.source_conflicts.append(f'重复面号 {idx}')
                        continue
                    s=Surface(source_id=idx,radius=number(value,infinity=True),is_stop='開口絞り' in line,
                              kind='even_asphere' if '非球面' in line else 'standard',material=Material(mode='air'))
                    s.sources['radius']=src()
                    s.sources['kind']=src()
                    p.surfaces.append(s)
                else:
                    if idx=='0':continue
                    s=next((s for s in p.surfaces if s.source_id==idx),None)
                    if s is None:continue
                    s.sources['thickness']=src()
                    if value.startswith('D(') or value=='FB':values[idx]=value
                    else:s.thickness=number(value)
                    nd=re.search(r'\bnd\s*(?:\d+)?\s*=\s*('+NUM+')',line)
                    vd=re.search(r'νd\s*(?:\d+)?\s*=\s*('+NUM+')',line)
                    if nd or vd:
                        s.material=Material(mode='model',nd=number(nd[1]) if nd else None,vd=number(vd[1]) if vd else None,basis='d',dpgf=0)
                        s.sources['material']=src()
                continue
            face=re.search(r'\(第(\d+)面\)',line)
            if face:coeff_surface=next((s for s in p.surfaces if s.source_id==face[1]),None)
            if coeff_surface:
                k=re.match(r'^K\s*=\s*('+NUM+')',line)
                if k:coeff_surface.conic=number(k[1]);coeff_surface.sources['conic']=src()
                terms=list(re.finditer(r'A\s*(\d+)?\s*=\s*('+NUM+')',line))
                subs=section[i+1][1].split() if i+1<len(section) else []
                for j,t in enumerate(terms):
                    order=t[1] or (subs[j] if len(subs)==len(terms) and all(x.isdigit() for x in subs) else None)
                    if order is None:
                        p.source_conflicts.append(f'第{page}页非球面系数下标未恢复：{line}')
                        continue
                    order=int(order)
                    coeff_surface.coefficients[order]=number(t[2])
                    coeff_surface.expected_orders.append(order)
                    coeff_surface.sources[f'a{order}']=src()
        # Only a labeled infinity-first focus table authorizes the first column.
        text='\n'.join(line for _,line in section)
        focus=re.search(r'^無限遠\s+[^\n]+',text,re.M)
        if focus:
            focus_text=text[focus.end():]
            for key in set(values.values())|{'D(0)'}:
                pattern=re.escape(key)+(r'(?:\(バックフォーカス\))?' if key=='FB' else '')
                m=re.search(r'^'+pattern+r'\s+(Infinity|'+NUM+')',focus_text,re.M)
                if not m:continue
                value=number(m[1],infinity=True)
                page=next(pg for pg,line in section if m[0] in line)
                evidence=Source(page=page,raw='无穷远列：'+m[0],origin='pdf_text')
                if key=='D(0)':p.system.object_distance=value;p.system.sources['object_distance']=evidence
                for s in p.surfaces:
                    if values.get(s.source_id)==key and value!='Infinity':
                        s.thickness=value;s.sources['thickness']=evidence
            for pattern,target in [(r'Fno\.\s+('+NUM+')','fno'),(r'半画角\(ω\)\s+('+NUM+')','field'),(r'全系の焦点距離\(F\)\s+('+NUM+')','efl')]:
                m=re.search(pattern,focus_text)
                if not m:continue
                value=number(m[1])
                if target=='fno':p.system.aperture_type='image_fno';p.system.aperture_value=value
                elif target=='field':p.system.field_type='angle';p.system.fields=[FieldPoint(),FieldPoint(y=value)]
                else:p.system.targets['efl']=value
                p.system.sources[{'fno':'aperture_value','field':'fields','efl':'efl'}[target]]=Source(raw='无穷远列：'+m[0],origin='pdf_text')
            p.assumptions.append('视场采用轴上和最大半画角两个采样点。')
        wave_text=re.sub(r'\s+','',text)
        waves=sorted({float(v)/1000 for v in re.findall(r'λ=([\d.]+)nm',wave_text)})
        p.system.wavelengths=[Wavelength(value=v) for v in waves]
        for s in p.surfaces:
            if s.kind=='even_asphere':
                s.formula='even_sag' if known else 'unknown'
                s.expected_orders=sorted(set(s.expected_orders)|set(declared_orders))
        if p.surfaces:results.append(p)
    return results
