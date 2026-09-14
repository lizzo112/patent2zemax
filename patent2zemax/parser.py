"""Conservative bilingual table parser. Every extraction is a reviewable draft."""
from __future__ import annotations

import re
from .models import (Prescription, Surface, Source, Material, FieldPoint, Wavelength, normalize_text, number)


def compact(s):
    return re.sub(r'\s+', '', normalize_text(s or '')).lower()


def sid(s):
    text = compact(s).upper()
    if text in ('像面', 'IMAGE', 'IMG', 'IMA', 'IMAGEPLANE'):
        return 'IMAGE'
    if text in ('物面', 'OBJ', 'OBJECT'):
        return 'OBJECT'
    if text in ('STO', 'STOP', '光阑'):
        return 'STO'
    m = re.fullmatch(r'S?(\d+)[*#]?(?:\((?:STO|STOP|光阑)\))?[*#]?', text)
    return m.group(1) if m else None


def header_map(row):
    result = {}
    for i, raw in enumerate(row):
        s = compact(raw)
        if '曲率半径' in s or 'radius' in s or s in ('r','曲率'):
            result['radius'] = i
        elif '厚' in s or 'thick' in s or 'distance' in s or 'interval' in s or s == 'd':
            result['thickness'] = i
        elif '阿贝' in s or 'abbe' in s or s in ('vd','v_d','νd'):
            result['vd'] = i
        elif '折射' in s or 'index' in s or s in ('nd','n_d'):
            result['nd'] = i
        elif s in ('材料','玻璃','material','glass'):
            result['material'] = i
        elif '类型' in s or s in ('type','surfacetype'):
            result['kind'] = i
        elif '半口径' in s or 'semidiameter' in s:
            result['semi_diameter'] = i
        elif 'diameter' in s or s == '口径':
            result['diameter'] = i
        elif s in ('k','conic','圆锥系数'):
            result['conic'] = i
        elif re.fullmatch(r'[aAα](\d+)', s):
            result['a'+re.search(r'\d+',s).group()] = i
    return result


def parse_document(doc: dict) -> list[Prescription]:
    candidates = []
    current = None
    active_header = None
    new_prescription = False
    image_ended = False
    history = []
    fulltext = '\n'.join(p['text'] for p in doc['pages'])
    formula_known = bool(re.search(r'1\s*[-−‑]\s*\(\s*1\s*\+\s*k\s*\)', fulltext, re.I))
    # Powers are only accepted when explicitly named as orders, not guessed from A/B/C labels.
    powers = []
    order_names={'二':2,'四':4,'六':6,'八':8,'十':10,'十二':12,'十四':14,'十六':16}
    powers=[order_names[m] for m in re.findall(r'(十六|十四|十二|十|八|六|四|二)阶',fulltext)]
    powers = sorted(set(powers))
    embodiment_label = ''

    def start():
        nonlocal current
        current = Prescription(title=doc['name'], document_id=doc['document_id'],
            embodiment=embodiment_label or f'处方 {len(candidates)+1}',
            language='zh' if doc['name'].upper().startswith('CN') else 'en',
            notes=['规则/OCR 识别结果需要核对；表格空白与漏识别必须人工区分。'])
        if re.search(r'\bmm\b|毫米', fulltext, re.I):
            current.system.units = 'mm'
            current.system.sources['units'] = Source(raw='文中出现 mm/毫米，需确认适用于本处方', origin='derived')
        context = '\n'.join(history[-18:])
        for key, pattern in [('efl',r'(?:\bEFL|焦距)\s*[:：=]?\s*([\d.]+)'),
                             ('ttl',r'(?:\bTTL|总长)\s*[:：=]?\s*([\d.]+)'),
                             ('fno',r'(?:\bFNO|\bFno|F/#)\s*[:：=]?\s*([\d.]+)')]:
            matches = list(re.finditer(pattern, context, re.I))
            if matches:
                try:
                    value = number(matches[-1].group(1))
                    if key == 'fno':
                        current.system.aperture_type = 'image_fno'
                        current.system.aperture_value = value
                    else:
                        current.system.targets[key] = value
                    current.system.sources[key] = Source(raw=matches[-1].group(0), origin='pdf_text')
                except ValueError:
                    pass
        # Only consume explicit parameter statements near this table, not claims/ranges.
        scalar_patterns=[('epd',r'(?:ENPD|EPD|入瞳直径|entrance pupil diameter)\s*[:：=]\s*([\d.]+)'),
                         ('object',r'(?:物距|object distance)\s*[:：=]\s*(Infinity|inf\.?|[\d.]+)'),
                         ('half_fov',r'(?:半视场角|half field of view)\s*[:：=]\s*([\d.]+)'),
                         ('full_fov',r'(?:全视场角|full field of view|2ω|2w)\s*[:：=]\s*([\d.]+)')]
        for key,pattern in scalar_patterns:
            matches=list(re.finditer(pattern,context,re.I))
            if matches:
                match=matches[-1]
                value=number(match.group(1),infinity=key=='object')
                if key=='epd':
                    current.system.aperture_type='epd'
                    current.system.aperture_value=value
                elif key=='object':
                    current.system.object_distance=value
                else:
                    current.system.field_type='angle'
                    current.system.fields=[FieldPoint(),FieldPoint(y=value/2 if key=='full_fov' else value)]
                    current.notes.append('按给定最大视场建立轴上和最大视场两个采样点。')
                current.system.sources[key]=Source(raw=match.group(0),origin='pdf_text')
        wavelength=re.search(r'(?:波长|wavelengths?)\s*[:：=]\s*([\d.,，\s]+)\s*(nm|μm|um)',context,re.I)
        if wavelength:
            scale=.001 if wavelength.group(2).lower()=='nm' else 1
            current.system.wavelengths=[Wavelength(value=number(v)*scale) for v in re.split('[,，]',wavelength.group(1)) if v.strip()]
            current.system.sources['wavelengths']=Source(raw=wavelength.group(0),origin='pdf_text')
        candidates.append(current)

    def parse_value(raw, surface, field, source, infinity=False):
        surface.sources[field] = Source(**{**source, 'raw': str(raw or '')})
        try:
            return number(raw, infinity=infinity)
        except ValueError:
            current.notes.append(f'第 {source["page"]} 页，面 {surface.source_id}，{field} 无法解析: {raw}')
            return None

    def prescription_rows(rows, mapping, source):
        nonlocal current, active_header, new_prescription, image_ended
        for row in rows:
            if not row:
                continue
            id_ = sid(row[0])
            if id_ is None:
                continue
            if id_ == 'OBJECT':
                continue
            if id_ == 'IMAGE':
                if current:
                    current.notes.append(f'第 {source["page"]} 页识别到像面行；像面后的数值未当作最后光学面的间隔。')
                active_header = None
                image_ended = True
                continue
            previous_id = current.surfaces[-1].source_id if current and current.surfaces else ''
            restarted = new_prescription and previous_id.isdigit() and id_.isdigit() and int(id_)<=int(previous_id)
            if current is None or (current.surfaces and (image_ended or restarted)) or (id_ == '1' and any(s.source_id == '1' for s in current.surfaces)):
                start()
            new_prescription = False
            image_ended = False
            if any(s.source_id == id_ for s in current.surfaces):
                current.source_conflicts.append(f'重复面号 {id_} 已跳过，需核对是否属于另一实施例')
                continue
            active_header = mapping
            s = Surface(source_id=id_, is_stop=bool(re.search(r'STO|STOP|光阑', str(row[0]), re.I)))
            def cell(name):
                k = mapping.get(name)
                return row[k] if k is not None and k < len(row) else None
            s.radius = parse_value(cell('radius'),s,'radius',source,True)
            s.thickness = parse_value(cell('thickness'),s,'thickness',source)
            type_text = compact(cell('kind'))
            if type_text:
                s.sources['kind'] = Source(**{**source,'raw':str(cell('kind'))})
            if '非球' in type_text or 'asph' in type_text or '*' in str(row[0]) or '#' in str(row[0]):
                s.kind = 'even_asphere'
            elif '球面' in type_text or type_text in ('sphere','spherical','standard','球面') or s.radius == 'Infinity':
                s.kind = 'standard'
            elif not type_text:
                # Explicit review is required; coefficient tables later promote the surface to aspheric.
                s.kind = 'standard'
                s.sources['kind'] = Source(raw='表中未给面型，球面为待核对推定', origin='derived')
            if 'conic' in mapping:
                s.conic = parse_value(cell('conic'),s,'conic',source)
            if 'semi_diameter' in mapping:
                s.semi_diameter = parse_value(cell('semi_diameter'),s,'semi_diameter',source)
            elif 'diameter' in mapping:
                diameter = parse_value(cell('diameter'),s,'diameter',source)
                s.semi_diameter = diameter/2 if diameter is not None else None
            nd = parse_value(cell('nd'),s,'material.nd',source) if 'nd' in mapping else None
            vd = parse_value(cell('vd'),s,'material.vd',source) if 'vd' in mapping else None
            mat = str(cell('material') or '').strip()
            if mat and compact(mat) not in ('air','空气','-'):
                s.material = Material(mode='auto',name=mat,nd=nd,vd=vd)
            elif nd is not None or vd is not None:
                s.material = Material(mode='auto',nd=nd,vd=vd,basis='unknown')
            elif ('nd' in mapping or 'material' in mapping) and not str(cell('nd') or '').strip() and not mat:
                s.material = Material(mode='air')
                s.sources['material'] = Source(raw='材料列空白，按空气候选处理，需核对原文',origin='derived',page=source['page'])
            if compact(mat) in ('air','空气'):
                s.material = Material(mode='air')
            s.sources['row'] = Source(**{**source,'raw':' | '.join(str(c or '') for c in row)})
            current.surfaces.append(s)

    def coefficients(rows, mapping, source):
        if current is None:
            return
        for row in rows:
            id_ = sid(row[0]) if row else None
            s = next((s for s in current.surfaces if s.source_id == id_),None)
            if s is None:
                current.source_conflicts.append(f'第 {source["page"]} 页非球面表的面号 {id_} 未在处方中找到')
                continue
            if s.kind=='standard' and s.sources.get('kind') and s.sources['kind'].origin=='pdf_text':
                current.source_conflicts.append(f'第 {source["page"]} 页非球面系数指向球面 {id_}，请核对 OCR 面号或实施例')
                continue
            s.kind = 'even_asphere'
            for name, col in mapping.items():
                if col >= len(row):
                    continue
                if name == 'conic' or re.fullmatch(r'a\d+', name):
                    value = parse_value(row[col],s,name,source)
                    if value is not None:
                        if name == 'conic':
                            s.conic = value
                        else:
                            order = int(name[1:])
                            if order in s.coefficients and s.coefficients[order] != value:
                                current.source_conflicts.append(f'面 {id_} 的 A{order} 重复且冲突，已清除该值，请核对')
                                del s.coefficients[order]
                            else:
                                s.coefficients[order] = value

    def consume_rows(rows, source):
        nonlocal active_header, new_prescription
        rows = [[normalize_text(str(c or '')) for c in r] for r in rows if r]
        if not rows:
            return
        # Coefficient table transposed: columns are surface identifiers, rows are K/A4/A6...
        if len(rows)>1 and len(rows[0])>1 and all(sid(c) for c in rows[0][1:]) and header_map([r[0] for r in rows[1:]]):
            converted = [[rows[0][0]] + [r[0] for r in rows[1:]]]
            for j, id_ in enumerate(rows[0][1:],1):
                converted.append([id_] + [r[j] if len(r)>j else '' for r in rows[1:]])
            rows = converted
        mapping = header_map(rows[0])
        if 'radius' in mapping and 'thickness' in mapping:
            new_prescription = True
            prescription_rows(rows[1:], mapping, source)
        elif 'conic' in mapping or any(re.fullmatch(r'a\d+',k) for k in mapping):
            coefficients(rows[1:], mapping, source)
        elif active_header and sid(rows[0][0]) and len(rows[0]) >= 3:
            prescription_rows(rows,active_header,source)

    text_header = []
    for page in doc['pages']:
        for block in page['blocks']:
            source = dict(page=page['page'],bbox=block['bbox'],origin=block['origin'])
            if block['type'] == 'table':
                consume_rows(block['rows'],source)
                continue
            lines = ['  '.join(r) for r in block['rows']] if block['type']=='ocr' else [block['text']]
            if block['type']=='ocr':
                consume_rows(block['rows'],source)
            for raw in lines:
                line = normalize_text(raw)
                history.append(line)
                match = re.search(r'(第[一二三四五六七八九十\d]+(?:种)?实施(?:方式|例)|(?:First|Second|Third|Fourth|Fifth) Embodiment|(?:EXAMPLE|EMBODIMENT)\s*\d+)',line,re.I)
                if match and len(line) < 65:
                    embodiment_label = match.group(1)
                # Native English patents often have no ruled grid. Gather stacked header lines.
                if re.search(r'curvature|radius|曲率半径',line,re.I):
                    text_header = [line]
                    active_header = None
                    new_prescription = True
                    continue
                if text_header and len(text_header)<4 and not re.match(r'^(?:S?\d+[*#]?|STO|STOP|IMG)\s',line,re.I) and not re.search(r'S\d+[*#]?\s',line,re.I):
                    text_header.append(line)
                    continue
                row_match = re.match(r'^(S?\d+[*#]?(?:\((?:STO|STOP)\))?|STO|STOP|IMG|像面)\s+(.+)$',line,re.I)
                described_row=re.search(r'\b(S\d+[*#]?)\s+(.+)$',line,re.I) if not row_match else None
                description=''
                if described_row:
                    description=line[:described_row.start()]
                    row_match=described_row
                if row_match and text_header:
                    head = ' '.join(text_header).lower()
                    if ('thick' in head or 'distance' in head or 'interval' in head) and ('index' in head or 'refractive' in head):
                        active_header = {'radius':1,'thickness':2,'nd':3,'vd':4}
                    text_header = []
                if row_match and active_header:
                    tokens = [row_match.group(1)]+row_match.group(2).split()
                    if re.search(r'image\s*plane',description,re.I):
                        tokens[0]='IMG'
                    elif re.search(r'\bstop\b',description,re.I):
                        tokens[0]=tokens[0]+'(STO)'
                    if len(tokens)>=3:
                        prescription_rows([tokens],active_header,source)
    if not candidates:
        start()
        current.notes.append('未找到可解析的完整处方表。可选择相关页启用 OCR，或按 JSON 模板手动补录。')
    for p in candidates:
        p.notes.extend(doc.get('notes',[]))
        for s in p.surfaces:
            if s.kind=='even_asphere':
                s.formula = 'even_sag' if formula_known else 'unknown'
                s.expected_orders = powers if formula_known else []
        if any(s.material.mode=='auto' and not s.material.name for s in p.surfaces):
            p.notes.append('折射率/阿贝数的 d 线定义需核对；确认后把 basis 改成 d。dPgF 未提供时需显式采用假设。')
    return candidates
