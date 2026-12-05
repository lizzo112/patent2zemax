"""Conservative bilingual table parser. Every extraction is a reviewable draft."""
from __future__ import annotations

import re
from .surface_labels import STOP, TEXT_ROW, combined_stop
from .models import (Prescription, Surface, Source, Material, normalize_text, number)
from .parameters import EMBODIMENT, enrich_system, enrich_figures, formula_notation


def compact(s):
    return re.sub(r'\s+', '', normalize_text(s or '')).lower()


def sid(s):
    text = compact(s).upper()
    if text in ('像面', 'IMAGE', 'IMG', 'IMA', 'IMAGEPLANE'):
        return 'IMAGE'
    if re.fullmatch(r'S?\d+\((?:IMA|IMG|IMAGE|像面)\)',text):
        return 'IMAGE'
    if text in ('物面', 'OBJ', 'OBJECT'):
        return 'OBJECT'
    if re.fullmatch(STOP, text):
        return 'STO'
    if combined_stop(text):
        return re.search(r'\d+', text)[0]
    m = re.fullmatch(r'[SR]?(\d+)[*#]?', text)
    return m.group(1) if m else None


def header_map(row):
    result = {}
    for i, raw in enumerate(row):
        s = compact(raw)
        if '曲率半径' in s or 'radius' in s or re.fullmatch(r'半径(?:\(mm\))?',s) or s in ('r','曲率'):
            result['radius'] = i
        elif '厚' in s or '间距' in s or 'thick' in s or 'distance' in s or 'interval' in s or s == 'd':
            result['thickness'] = i
        elif '阿贝' in s or 'abbe' in s or re.search(r'(?:^|\()(?:vd|v_d|νd)(?:$|\))', s):
            result['vd'] = i
        elif '折射' in s or 'index' in s or re.search(r'(?:^|\()(?:nd|n_d)(?:$|\))', s):
            result['nd'] = i
        elif s in ('材料','玻璃','material','glass'):
            result['material'] = i
        elif '类型' in s or s in ('type','surfacetype','面型'):
            result['kind'] = i
        elif s in ('remarks','remark','description','备注'):
            result['remarks'] = i
        elif '半口径' in s or '半直径' in s or 'semidiameter' in s or 'semi-diameter' in s:
            result['semi_diameter'] = i
        elif 'diameter' in s or s == '口径':
            result['diameter'] = i
        elif s in ('k','k值','conic','conicconstant','圆锥系数','圆锥常数'):
            result['conic'] = i
        elif re.fullmatch(r'[aAα](\d+)', s):
            result['a'+re.search(r'\d+',s).group()] = i
    return result


def parse_document(doc: dict) -> list[Prescription]:
    from .japanese_prescriptions import parse_japanese
    japanese = parse_japanese(doc)
    if japanese:
        return japanese
    candidates = []
    current = None
    active_header = None
    active_width = None
    active_page = None
    new_prescription = False
    image_ended = False
    entries = [(page['page'], block) for page in doc['pages'] for block in page['blocks']]
    fulltext = '\n'.join(p['text'] for p in doc['pages'])
    formula_known, powers, letter_orders = formula_notation(fulltext)
    embodiment_label = ''
    section_start = 0
    section_starts = [0]
    anchors = []
    coefficient_columns = None
    coefficient_page = None
    row_coefficient_map = None
    row_coefficient_page = None
    active_basis = 'unknown'
    object_row = None
    position = 0
    header_repairs = []

    def coefficient_map(row):
        result = {}
        for col, raw in enumerate(row):
            label = compact(raw)
            if label in ('k', 'k值', 'conic', 'conicconstant', '圆锥系数', '圆锥常数'):
                result['conic'] = col
            elif re.fullmatch(r'a\d+', label):
                result[label] = col
            elif re.fullmatch(r'(\d+)(?:阶(?:项)?系数|th|st|nd|rd)',label):
                result['a'+re.match(r'\d+',label)[0]] = col
            elif label in letter_orders:
                result[f'a{letter_orders[label]}'] = col
        return result

    def start():
        nonlocal current, coefficient_columns
        current = Prescription(title=doc['name'], document_id=doc['document_id'],
            embodiment=embodiment_label or f'处方 {len(candidates)+1}',
            language='zh' if doc['name'].upper().startswith('CN') else 'en',
            notes=['规则/OCR 识别结果需要核对；数据来源及建模默认值可在界面查看。'])
        anchors.append((position, section_start))
        coefficient_columns = None
        if object_row:
            raw, src = object_row
            current.system.sources['object_distance'] = Source(**{**src, 'raw': raw})
            try:
                current.system.object_distance = number(raw, infinity=True)
            except ValueError:
                current.notes.append('物面行的物距无法解析，请核对原文。')
        candidates.append(current)

    def parse_value(raw, surface, field, source, infinity=False):
        surface.sources[field] = Source(**{**source, 'raw': str(raw or '')})
        if field == 'thickness' and re.fullmatch(r'[+-]?[\d.]+\s*\(V\)',str(raw),re.I):
            current.notes.append(f'面 {surface.source_id} 的厚度带 (V) 对焦变量标记，采用表内给出的数值；其他物距配置未自动切换。')
            raw = re.sub(r'\s*\(V\)$','',str(raw),flags=re.I)
        try:
            return number(raw, infinity=infinity)
        except ValueError:
            current.notes.append(f'第 {source["page"]} 页，面 {surface.source_id}，{field} 无法解析: {raw}')
            return None

    def prescription_rows(rows, mapping, source):
        nonlocal current, active_header, active_width, active_page, new_prescription, image_ended, object_row
        for row in rows:
            if not row:
                continue
            id_ = sid(row[0])
            if id_ is None:
                continue
            kind_col = mapping.get('kind')
            row_kind = sid(row[kind_col]) if kind_col is not None and kind_col < len(row) else None
            if id_ == 'OBJECT' or row_kind == 'OBJECT':
                col = mapping.get('thickness')
                object_row = (str(row[col] or ''), source) if col is not None and col < len(row) else ('', source)
                continue
            if id_ == 'IMAGE' or row_kind == 'IMAGE':
                if current:
                    current.notes.append(f'第 {source["page"]} 页识别到像面行，单独对应 Zemax 像面。')
                    current.system.sources['image_surface'] = Source(**{**source, 'raw': ' | '.join(row)})
                    for key in ('semi_diameter', 'diameter'):
                        col = mapping.get(key)
                        if col is not None and col < len(row):
                            try:
                                value = number(row[col])
                                if value is not None:
                                    current.system.image_semi_diameter = value / 2 if key == 'diameter' else value
                                    current.system.sources['image_semi_diameter'] = Source(**{**source, 'raw': row[col]})
                            except ValueError:
                                current.source_conflicts.append('像面半口径无法解析')
                    if 'radius' in mapping:
                        try:
                            planar = number(row[mapping['radius']], infinity=True) in (None,'Infinity')
                        except ValueError:
                            planar = False
                        if not planar:
                            current.source_conflicts.append('像面并非明确平面，当前适配器不能自动处理曲面像面')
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
                current.source_conflicts.append(f'第 {source["page"]} 页重复面号 {id_} 已跳过，需核对是否属于另一实施例：'+ ' | '.join(row))
                continue
            active_header = mapping
            active_width = len(row)
            active_page = source['page']
            s = Surface(source_id=id_, is_stop=row_kind == 'STO' or id_ == 'STO' or bool(combined_stop(compact(row[0]))))
            def cell(name):
                k = mapping.get(name)
                return row[k] if k is not None and k < len(row) else None
            if cell('remarks'):
                s.comment = str(cell('remarks'))
                s.is_stop = s.is_stop or bool(re.search(r'\bstop\b|光阑', s.comment, re.I))
                s.sources['comment'] = Source(**{**source, 'raw': s.comment})
            s.radius = parse_value(cell('radius'),s,'radius',source,True)
            s.thickness = parse_value(cell('thickness'),s,'thickness',source)
            type_text = compact(cell('kind'))
            if type_text:
                s.sources['kind'] = Source(**{**source,'raw':str(cell('kind'))})
            if '非球' in type_text or 'asph' in type_text or '*' in str(row[0]) or '#' in str(row[0]):
                s.kind = 'even_asphere'
            elif '球面' in type_text or type_text in ('sphere','spherical','standard','球面','标准面','平面') or s.radius == 'Infinity':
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
            pair = re.fullmatch(r'(1\.\d+|2\.\d+)\s*/\s*(\d+(?:\.\d+)?)', normalize_text(mat))
            if pair and 'nd' not in mapping and 'vd' not in mapping:
                nd, vd = map(float, pair.groups())
                for key, raw in zip(('material.nd', 'material.vd'), pair.groups()):
                    s.sources[key] = Source(**{**source, 'raw': raw})
                mat = ''
            if mat and compact(mat) not in ('air','空气','-'):
                s.material = Material(mode='auto',name=mat,nd=nd,vd=vd)
            elif nd is not None or vd is not None:
                s.material = Material(mode='model' if active_basis == 'd' else 'auto', nd=nd, vd=vd, basis=active_basis)
                if active_basis == 'd' and nd is not None and vd is not None:
                    s.material.dpgf = 0
                    s.sources['material.basis'] = Source(**{**source, 'raw': '材料列明确标为 nd、Vd，使用 d 线定义'})
                    s.sources['material.dpgf'] = Source(raw='原文未给 dPgF，采用建模默认值 0', origin='assumption')
                    assumption = '仅给出 nd/Vd 的介质使用 Model 色散近似，未给出的 dPgF 默认 0，三个 Vary 均关闭。'
                    if assumption not in current.assumptions:
                        current.assumptions.append(assumption)
            elif ('nd' in mapping or 'material' in mapping) and not str(cell('nd') or '').strip() and not str(cell('vd') or '').strip() and not mat:
                s.material = Material(mode='air')
                s.sources['material'] = Source(raw='材料列空白，按空气处理；来源行保留供核对',origin='derived',page=source['page'])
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
            s.kind = 'odd_asphere' if s.kind == 'odd_asphere' or any(re.fullmatch(r'a\d+', n) and int(n[1:])%2 for n in mapping) else 'even_asphere'
            for name, col in mapping.items():
                if re.fullmatch(r'a\d+', name) and int(name[1:]) not in s.expected_orders:
                    # The header defines required powers even when the numeric
                    # cell is empty/damaged. Missing final columns must not vanish.
                    s.expected_orders.append(int(name[1:]))
                if col >= len(row):
                    continue
                if name == 'conic' or re.fullmatch(r'a\d+', name):
                    value = parse_value(row[col],s,name,source)
                    for repair in header_repairs:
                        if repair['corrected'].lower() == name:
                            s.sources[name].raw += f'；表头 {repair["original"]} → {repair["corrected"]}，{repair["method"]}'
                            s.sources[name+'_header'] = Source(page=source['page'],bbox=repair['bbox'],origin='ocr',raw=s.sources[name].raw)
                    if value is not None:
                        if name == 'conic':
                            if s.conic is not None and s.conic != value:
                                current.source_conflicts.append(f'面 {id_} 的 k 重复且冲突，请核对')
                            s.conic = value
                        else:
                            order = int(name[1:])
                            if order in s.coefficients and s.coefficients[order] != value:
                                current.source_conflicts.append(f'面 {id_} 的 A{order} 重复且冲突，已清除该值，请核对')
                                del s.coefficients[order]
                            else:
                                s.coefficients[order] = value
            s.expected_orders.sort()

    def consume_rows(rows, source, structured=True):
        nonlocal active_header, new_prescription, coefficient_columns, coefficient_page, active_basis, object_row, row_coefficient_map, row_coefficient_page
        rows = [[normalize_text(str(c or '')) for c in r] for r in rows if r and any(str(c or '').strip() for c in r)]
        repaired=[]
        for row in rows:
            previous=repaired[-1] if repaired else []
            # Some PDFs cut a table image through a scientific-number row,
            # leaving a separate exponent-only strip below the image seam.
            if len(previous)==len(row) and sum(bool(re.search(r'[Ee][+-]$',c)) for c in previous[1:])>=2 and all(
                    (not a and not b) or (re.search(r'[Ee][+-]$',a) and re.fullmatch(r'\d{1,3}',b))
                    for a,b in zip(previous[1:],row[1:])) and re.fullmatch(r'\d?',row[0]):
                repaired[-1]=[a+b for a,b in zip(previous,row)]
            else:
                repaired.append(row)
        rows=repaired
        if not rows:
            return
        if current is not None and any(str(c).startswith('unresolved:') for c in rows[0]):
            current.source_conflicts.append(f'第 {source["page"]} 页系数表含未能识别的表头；保留原始表格，请核对对应阶次')
        mapping = header_map(rows[0])
        if 'radius' in mapping and 'thickness' in mapping:
            object_row = None
            active_basis = 'd' if all(key in mapping and re.search(r'(?:^|\()(?:n_d|nd|v_d|vd|νd)(?:$|\))', compact(rows[0][mapping[key]])) for key in ('nd','vd')) else 'unknown'
            new_prescription = True
            coefficient_columns = None
            row_coefficient_map = None
            prescription_rows(rows[1:], mapping, source)
            return
        # Transposed coefficient table. Keep surface IDs for the next page's continuation.
        if len(rows)>1 and len(rows[0])>1 and all(sid(c) for c in rows[0][1:]) and coefficient_map([r[0] for r in rows[1:]]):
            coefficient_columns = rows[0][1:]
            coefficient_page = source['page']
            body = rows[1:]
        elif coefficient_columns and source['page'] in (coefficient_page, coefficient_page + 1) and all(
                len(r) == len(coefficient_columns)+1 and coefficient_map([r[0]]) for r in rows):
            body = rows
            coefficient_page = source['page']
        else:
            mapping = coefficient_map(rows[0])
            if mapping:
                coefficient_columns = None
                active_header = None
                row_coefficient_map, row_coefficient_page = mapping, source['page']
                coefficients(rows[1:], mapping, source)
                # A self-contained K plus consecutive coefficient header defines
                # the extent of this table; generic explanatory formulas may go higher.
                orders = sorted(int(k[1:]) for k in mapping if re.fullmatch(r'a\d+',k))
                if ('conic' in mapping or any('阶' in str(c) for c in rows[0])) and len(orders)>=3 and orders==list(range(min(orders),max(orders)+1,2)):
                    for row in rows[1:]:
                        surface = next((s for s in current.surfaces if s.source_id==sid(row[0])),None) if current else None
                        if surface:
                            surface.sources['coefficient_extent'] = Source(**source,raw='本表明确列出 K 与连续阶次；以本表阶次为准，未列高阶项不作为漏识别')
            elif row_coefficient_map and source['page'] in (row_coefficient_page,row_coefficient_page+1) and all(
                    sid(r[0]) and len(r)==max(row_coefficient_map.values())+1 for r in rows):
                coefficients(rows,row_coefficient_map,source)
                row_coefficient_page=source['page']
            elif active_header and sid(rows[0][0]) and len(rows[0]) >= 3:
                if active_page is not None and (source['page']>active_page+1 or
                        any(len(r)!=active_width for r in rows)):
                    current.source_conflicts.append(f'第 {source["page"]} 页疑似续表与前表页码或列数不匹配，未自动连接')
                    return
                if not structured:
                    try:
                        if any(number(rows[0][active_header[key]], infinity=(key=='radius')) is None
                               for key in ('radius','thickness')):
                            return
                    except (ValueError, IndexError):
                        return
                prescription_rows(rows, active_header, source)
            elif rows and len(rows[0]) > 1:
                coefficient_columns = None
            return
        converted = [['surface'] + [r[0] for r in body]]
        for col, id_ in enumerate(coefficient_columns, 1):
            converted.append([id_] + [r[col] if col < len(r) else '' for r in body])
        coefficients(converted[1:], coefficient_map(converted[0]), source)

    text_header = []
    text_prescription = False
    entry_position = 0
    for page in doc['pages']:
        for block in page['blocks']:
            position = entry_position
            entry_position += 1
            if block['type']=='curvature_table':continue
            source = dict(page=page['page'],bbox=block['bbox'],origin=block['origin'])
            header_repairs = block.get('header_repairs', [])
            if powers and header_repairs:
                rejected = [r for r in header_repairs if int(r['corrected'][1:]) not in powers]
                if rejected:
                    block = {**block, 'rows': [list(r) for r in block['rows']]}
                    for repair in rejected:
                        block['rows'][0][repair['column']] = repair['original']
                        if current:
                            current.source_conflicts.append(f'第 {page["page"]} 页表头重识别为 {repair["corrected"]}，与公式阶次不符，未采用')
                    header_repairs = [r for r in header_repairs if r not in rejected]
            if block['type'] == 'table' or block.get('extraction') == 'ruled_grid':
                consume_rows(block['rows'],source)
                text_prescription = False
                if block.get('extraction')=='radius_assignments' and current:
                    active_header=None  # Following numbered aberrations are not lens surfaces.
                    current.notes.append('已按 R/D/N/V 等式表读取，R 为半径，不取倒数；未给出的光阑位置不自动推定。')
                    if re.search(r'(?<![\w.])f\s*=\s*1(?:[,.\s]|$)',fulltext,re.I):
                        current.system.units='mm'
                        current.system.targets['efl']=1
                        assumption='原文按 f=1 归一化，暂按焦距 1 mm 建模，并非实际镜头尺寸。'
                        current.assumptions.append(assumption)
                        current.system.sources['units']=Source(origin='assumption',raw=assumption)
                if block.get('complete_coefficients') and current:
                    assumption='完整非球面表中明确空白或横杠的项按零处理；表中未列出的更高阶项按零处理。'
                    if assumption not in current.assumptions:
                        current.assumptions.append(assumption)
                    for surface in current.surfaces:
                        if surface.sources.get('conic') and surface.sources['conic'].page == page['page']:
                            surface.sources['coefficient_extent'] = Source(**source,raw='完整系数表；未列出的更高阶项按零处理')
                continue
            lines = ['  '.join(r) for r in block['rows']] if block['type']=='ocr' else [block['text']]
            if block['type']=='ocr':
                consume_rows(block['rows'],source,structured=False)
            for raw in lines:
                line = normalize_text(raw)
                match = EMBODIMENT.fullmatch(line)
                narrative = re.search(r'(?:according to|of)\s+a\s+(first|second|third|fourth|fifth)\s+embodiment',line,re.I)
                if narrative:
                    match = narrative
                cn_narrative = re.search(r'设计[^。]{0,60}?(实施例\s*[一二三四五六七八九十\d]+)',line)
                if not cn_narrative:
                    cn_narrative = re.search(r'(实施例[一二三四五六七八九十\d]+)提供的[^。；;]{0,40}结构示意图[,，]\s*参考图', line)
                if cn_narrative and not match:
                    match = cn_narrative
                if match:
                    embodiment_label = match.group(1)
                    section_start = position
                    section_starts.append(position)
                    coefficient_columns = None
                    row_coefficient_map = None
                    object_row = None
                    active_header = None
                    text_header = []
                    new_prescription = True
                # Native English patents often have no ruled grid. Gather stacked header lines.
                if re.search(r'curvature|radius|曲率半径',line,re.I):
                    text_header = [line]
                    active_header = None
                    new_prescription = True
                    continue
                row_match = TEXT_ROW.match(line)
                if text_header and len(text_header)<4 and not row_match and not re.search(r'S\d+[*#]?\s',line,re.I):
                    text_header.append(line)
                    continue
                described_row=re.search(r'\b(S\d+[*#]?)\s+(.+)$',line,re.I) if not row_match else None
                description=''
                if described_row:
                    description=line[:described_row.start()]
                    row_match=described_row
                if row_match and text_header:
                    head = ' '.join(text_header).lower()
                    if ('thick' in head or 'distance' in head or 'interval' in head) and ('index' in head or 'refractive' in head):
                        active_header = {'radius':1,'thickness':2,'nd':3,'vd':4}
                        text_prescription = True
                        active_basis = 'd' if '(nd)' in head and '(vd)' in head else 'unknown'
                    text_header = []
                if row_match and active_header and text_prescription:
                    tokens = [row_match.group(1)]+row_match.group(2).split()
                    if re.search(r'image\s*plane',description,re.I):
                        tokens[0]='IMG'
                    elif re.search(r'\bstop\b',description,re.I):
                        tokens[0]=tokens[0]+'(STO)'
                    if len(tokens)>=3:
                        # Numbered claims, inline equations and prose mentioning S1
                        # must not become optical rows merely because a header was seen.
                        try:
                            if number(tokens[1], infinity=True) is None or number(tokens[2]) is None:
                                continue
                        except ValueError:
                            continue
                        prescription_rows([tokens],active_header,source)
    if not candidates:
        start()
        current.notes.append('未找到可解析的完整处方表。可选择相关页启用 OCR，或按 JSON 模板手动补录。')
        normalized=normalize_text(fulltext)
        if re.search(r'折射率[^。\n]*(?:～|~|至|到|mm-)',normalized) and re.search(r'(?:厚度|间隔)[^。\n]*(?:～|~|至|到|mm-)',normalized):
            current.notes.append('原文包含材料及尺寸范围，尚无完整唯一的逐面处方；非球面系数表不能替代半径、厚度和材料数据，未取范围中点或猜测材料。')
    for i, p in enumerate(candidates):
        anchor, section = anchors[i]
        previous = anchors[i-1][0] if i else -1
        start_at = section if section > previous else max(previous+1, anchor-18)
        next_anchor = anchors[i+1][0] if i+1 < len(anchors) else len(entries)
        end_at = next((s for s in section_starts if anchor < s <= next_anchor), next_anchor)
        enrich_system(p, entries[start_at:end_at])
        enrich_figures(p, entries[start_at:end_at], doc.get('figures', []), doc.get('figure_pages_checked'))
        p.notes.extend(doc.get('notes',[]))
        for s in p.surfaces:
            if s.kind in ('even_asphere','odd_asphere'):
                s.formula = ('odd_sag' if s.kind == 'odd_asphere' else 'even_sag') if formula_known else 'unknown'
                if s.expected_orders:
                    step = 1 if s.kind == 'odd_asphere' else 2
                    s.expected_orders = list(range(min(s.expected_orders), max(s.expected_orders)+1, step))
                if powers and 'coefficient_extent' not in s.sources:
                    s.expected_orders = sorted(set(s.expected_orders) | set(powers))
                if letter_orders:
                    s.sources['coefficient_orders'] = Source(raw=str(letter_orders) + '；依据文中明确的字母与阶次说明', origin='derived')
        if any(s.material.mode=='auto' and not s.material.name and s.material.basis=='unknown' for s in p.surfaces):
            p.notes.append('材料直接按给定折射率和阿贝数输入 Model，不要求谱线定义；未提供 dPgF 时采用 0。')
    from .curvature_tables import parse_curvature_tables
    curvature_candidates=parse_curvature_tables(doc)
    return [p for p in candidates if p.surfaces]+curvature_candidates if curvature_candidates else candidates
