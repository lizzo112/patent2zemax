"""Parameter statements and explicit coefficient notation, with page evidence."""
from __future__ import annotations

import re

from .models import FieldPoint, Source, Wavelength, normalize_text, number
from .parameter_ocr import FNO_LABEL, PARAMETER_LABEL

ORDER_NAMES = {'二': 2, '四': 4, '六': 6, '八': 8, '十': 10, '十二': 12, '十四': 14, '十六': 16}
ORDER = r'(十六|十四|十二|十|八|六|四|二|\d+)\s*阶'
NUM = r'[+-]?(?:\d+(?:\.\d+)?|\.\d+)'
EMBODIMENT = re.compile(
    r'^(?:\[\d+\]\s*)?(第[一二三四五六七八九十\d]+(?:种)?实施(?:方式|例)|'
    r'实施例[一二三四五六七八九十\d]+|(?:First|Second|Third|Fourth|Fifth)\s*(?:E|li)mbodiment|'
    r'(?:EXAMPLE|EMBODIMENT)\s*\d+)\s*[.:：。]?$', re.I)


def block_text(block):
    return normalize_text(block.get('text') or '\n'.join(' '.join(str(c or '') for c in r) for r in block.get('rows', [])))


def formula_notation(text):
    text = normalize_text(text)
    powers = sorted({ORDER_NAMES[v] if v in ORDER_NAMES else int(v) for v in re.findall(ORDER, text)})
    mappings = []
    joined = re.sub(r'\s+', '', text)
    for match in re.finditer(r'([A-P])[~～-]([A-P])(?:分别)?为[^。;；]{0,40}?((?:(?:\d+|十六|十四|十二|十|八|六|四|二)阶[、,]?)+)',joined):
        letters=list(range(ord(match[1].lower()),ord(match[2].lower())+1))
        orders=[ORDER_NAMES[v] if v in ORDER_NAMES else int(v) for v in re.findall(ORDER,match[3])]
        if len(letters)==len(orders) and len(set(orders))==len(orders):
            mappings.append(dict(zip(map(chr,letters),orders)))
    for match in re.finditer(r'([A-P](?:[、,][A-P])+)(?:分别表示|分别为)([^。;；]{1,140})', joined):
        letters = re.split('[、,]', match[1])
        orders = [ORDER_NAMES[v] if v in ORDER_NAMES else int(v) for v in re.findall(ORDER, match[2])]
        if len(letters) == len(orders) and len(set(orders)) == len(orders):
            mappings.append(dict(zip((x.lower() for x in letters), orders)))
    mapping = mappings[0] if mappings and all(m == mappings[0] for m in mappings) else {}
    # Read explicit polynomial terms (AY^4, BY6, ...), never infer
    # alphabetical orders from a table header alone. NFKC expands superscripts.
    terms = re.findall(r'(?:^|[+=])[ \t]*([A-P])[ \t]*[YyhH][ \t]*\^?[ \t]*(\d{1,2})(?!\d)',text,re.M)
    explicit = {}
    for letter, order in terms:
        explicit.setdefault(letter.lower(),set()).add(int(order))
    if len(explicit)>=2 and all(len(v)==1 for v in explicit.values()):
        term_map={k:next(iter(v)) for k,v in explicit.items()}
        if len(set(term_map.values()))==len(term_map) and all(2<=v<=16 and v%2==0 for v in term_map.values()):
            mappings.append(term_map)
    mapping = mappings[0] if mappings and all(m == mappings[0] for m in mappings) else {}
    for match in re.finditer(r'parameters?\s+([A-P])\s*[-–]\s*([A-P])\s+are\s+((?:\d+(?:th|st|nd|rd)[,\s]*(?:and\s*)?)+)\s*order\s+aspheric', text, re.I):
        letters = list(range(ord(match[1].lower()), ord(match[2].lower())+1))
        orders = [int(v) for v in re.findall(r'(\d+)(?:th|st|nd|rd)',match[3])]
        if len(letters)==len(orders) and len(set(orders))==len(orders):
            mappings.append(dict(zip(map(chr,letters),orders)))
    mapping = mappings[0] if mappings and all(m == mappings[0] for m in mappings) else {}
    # OCR of a formula may recover only some powers; compatible partial
    # evidence supplements an explicit prose mapping without erasing it.
    combined={}
    conflict=False
    for candidate in mappings:
        for letter,order in candidate.items():
            if letter in combined and combined[letter]!=order:conflict=True
            combined[letter]=order
    mapping={} if conflict else combined
    if mapping:
        powers = sorted(set(mapping.values()))
    known = bool(re.search(r'1\s*-\s*\(\s*1\s*\+\s*k\s*\)', text, re.I))
    return known, powers, mapping


def enrich_system(p, entries):
    """Second pass over this prescription's section, including following prose."""
    chunks, spans = [], []
    offset = 0
    for page, block in entries:
        # Optical numbers in tables must not become narrative system parameters.
        if block['type'] == 'table':
            # Key/value summary tables contain external parameters, unlike prescriptions.
            rows = block.get('rows', [])
            if not rows or not all(len(r)==2 for r in rows) or not any(
                PARAMETER_LABEL.fullmatch(normalize_text(str(r[0] or ''))) for r in rows):
                continue
        value = block_text(block)
        if block['type'] == 'text':
            value = re.sub(r'(?<=\d) +\.(?=\d)', '.', value)
        chunks.append(value)
        spans.append((offset, offset + len(value), page, block))
        offset += len(value) + 1
    text = '\n'.join(chunks)
    sys = p.system

    def evidence(match):
        for start, end, page, block in spans:
            if start <= match.start() <= end:
                return Source(page=page, bbox=block['bbox'], raw=match[0], origin=block['origin'])
        return Source(raw=match[0], origin='pdf_text')

    def scalar(key, pattern, infinity=False):
        matches = list(re.finditer(pattern, text, re.I))
        if not matches:
            return None
        values = [number(m[1], infinity=infinity) for m in matches]
        if len(set(values)) > 1:
            p.source_conflicts.append(f'{p.embodiment} 的 {key} 出现不同明确值：{values}，请核对适用范围')
            return None
        sys.sources[key] = evidence(matches[-1])
        return values[-1]

    unit = re.search(r'(?<![a-z])mm\b|毫米', text, re.I)
    if unit:
        sys.units = 'mm'
        sys.sources['units'] = evidence(unit)
    for key, names in [('efl', r'\bEFL|焦距(?:\s*[:：]\s*f)?'), ('ttl', r'\bTTL|光学总长|总长'),
                       ('image_diameter', r'像面直径|像圈直径|image circle diameter')]:
        # In scanned prose EFL-3.99 can be a damaged '='. A signed
        # scalar needs an explicit separator/space, not a guessed minus.
        value = scalar(key, rf'(?:{names})(?:\s*[:：=]\s*|\s+|(?=\d|[Φφ⌀]))[Φφ⌀]?\s*({NUM})(?![\d.])')
        if value is not None:
            sys.targets[key] = value
    fno = scalar('fno', rf'(?:(?<![A-Za-z])|(?<=and)){FNO_LABEL}(?:\s+of\s+[^.;]{{1,100}}?\s+is)?\s*(?:[:：=]|is|为)?\s*({NUM})(?!\w|\.\d|,\d|\s*(?:[-~～–—<>≤≥]|to\b))')
    if fno is not None:
        sys.aperture_type, sys.aperture_value = 'image_fno', fno
        sys.sources['aperture_type'] = sys.sources['aperture_value'] = sys.sources['fno']
    epd = scalar('epd', rf'(?:ENPD|EPD|入瞳直径|entrance pupil diameter)\s*[:：=]\s*({NUM})(?![\d.])')
    if epd is not None:
        sys.aperture_type, sys.aperture_value = 'epd', epd
        sys.sources['aperture_type'] = sys.sources['aperture_value'] = sys.sources['epd']
    obj = scalar('object_distance', rf'(?:物距|object distance)\s*(?:[:：=]|为|is)\s*(Infinity|inf\.?|无限|无穷远|无穷大|{NUM})(?=\s*(?:mm\b|毫米|[;；,，。)\n]|$))', True)
    if obj is not None:
        if sys.object_distance is not None and sys.object_distance != obj:
            p.source_conflicts.append('物面行与文字物距不一致，请核对')
        sys.object_distance = obj
    elif sys.object_distance is not None:
        pass  # An explicit object row in the prescription takes precedence over a default.
    elif 'object_distance' not in sys.sources and not re.search(r'(?:物距|object distance)\s*(?:[:：=]|为|is)', text, re.I):
        sys.object_distance = 'Infinity'
        sys.sources['object_distance'] = Source(raw='未找到明确物距，按默认规则采用无穷远', origin='assumption')
        p.assumptions.append('原文未提供明确物距，默认无穷远。')
    else:
        p.notes.append('原文含物距声明但未能无歧义解析，保留为空，请核对；未套用无穷远默认值。')
    half = scalar('half_fov', rf'(?:半视场角|half field of view)\s*[:：=]\s*({NUM})')
    full = scalar('full_fov', rf'(?:对角(?:全)?视场角|全视场角|full field of view|2ω|2w)\s*[:：=]\s*({NUM})')
    if full is not None:
        sys.targets['full_fov'] = full
    if half is not None:
        sys.targets['half_fov'] = half
    if half is not None or full is not None:
        maximum = half if half is not None else full / 2
        if half is not None and full is not None and abs(half * 2 - full) > 1e-8:
            p.source_conflicts.append('半视场角与全视场角不一致')
        sys.field_type = 'angle'
        sys.fields = [FieldPoint(), FieldPoint(y=maximum)]
        src = sys.sources['half_fov' if half is not None else 'full_fov']
        sys.sources['field_type'] = sys.sources['fields'] = Source(
            page=src.page, bbox=src.bbox, raw=src.raw + '；采用轴上及最大半视场两个采样点', origin='derived')
        p.assumptions.append('按旋转对称镜头采用轴上及最大半视场两个角度采样点，视场权重均为 1。')

    # Bound the list to a wavelength statement; do not collect spot sizes or ranges.
    unit_re = r'(nm|μ\s*m|u\s*m)'
    item = rf'{NUM}\s*(?:{unit_re})?'
    wave_re = rf'(?:波长(?:光线)?|wavelengths?)\s*[:：=(]\s*({item}(?:(?:\s*[,、，]\s*|\s*和\s*|\s+and\s+){item})*)(?=\s*(?:[);；。\n]|$))'
    lists = []
    for match in re.finditer(wave_re, text, re.I):
        tokens = list(re.finditer(rf'({NUM})\s*{unit_re}?', match[1], re.I))
        units = [re.sub(r'\s+', '', t[2]).lower() for t in tokens if t[2]]
        if not units:
            continue
        if any(t[2] is None for t in tokens) and len(set(units)) != 1:
            p.source_conflicts.append('波长列表混用单位且部分数值无单位，请核对')
            continue
        values = []
        for t in tokens:
            unit_name = re.sub(r'\s+', '', t[2]).lower() if t[2] else units[-1]
            value = number(t[1]) * (.001 if unit_name == 'nm' else 1)
            if value not in values:
                values.append(value)
        lists.append((values, match))
    if lists:
        values, match = lists[0]
        if any(v != values for v, _ in lists[1:]):
            p.source_conflicts.append('同一实施例存在不同波长列表，请核对适用范围')
        sys.wavelengths = [Wavelength(value=v) for v in values]
        sys.sources['wavelengths'] = evidence(match)
        sys.primary_wave = min(range(len(values)), key=lambda i: abs(values[i] - .588)) + 1
        raw = f'原文未指定主波长及权重；默认主波长 {values[sys.primary_wave-1]:g} μm（列表中最接近 0.588 μm），各波长权重 1'
        sys.sources['primary_wave'] = sys.sources['wavelength_weights'] = Source(raw=raw, origin='assumption')
        p.assumptions.append(raw + '。')
    else:
        # Small scanned serif letters can confuse e/c in the keyword. Never
        # substitute ambiguous characters inside the numeric value itself.
        reference = scalar('reference_wavelength', rf'r[ec]f[ec]r[ec]nc[ec]\s+wav[ec]l[ec]ngth\s*(?:is|[:=])\s*({NUM})\s*nm')
        if reference is not None:
            sys.wavelengths = [Wavelength(value=reference*.001)]
            sys.primary_wave = 1
            sys.sources['wavelengths'] = sys.sources['primary_wave'] = sys.sources['reference_wavelength']
            sys.sources['wavelength_weights'] = Source(raw='波长权重默认 1', origin='assumption')
            p.assumptions.append('仅采用原文明示的参考波长，权重默认 1；连续波段不转换为臆测的离散波长列表。')
    for key, names in [('spectral_min_nm',rf'wavelength\s+between\s+({NUM})\s*nm\s+and'),
                       ('spectral_max_nm',rf'wavelength\s+between\s+{NUM}\s*nm\s+and\s+({NUM})\s*nm'),
                       ('maximum_field_mm',rf'maximum\s+field\s+is\s+({NUM})\s*mm')]:
        value = scalar(key,names)
        if value is not None:
            sys.targets[key] = value
    fov = scalar('reported_fov', rf'(?:maximum\s*FOV|最大视场角)[^.;。]{{0,100}}?(?:about|约|为|is|[:=])\s*({NUM})\s*[°度]')
    if fov is not None:
        sys.targets['reported_fov'] = fov
        p.notes.append(f'原文最大 FOV 约 {fov:g}°；未明确全角/半角，不直接转成角度视场。')


def enrich_figures(p, entries, figures, checked_pages=None):
    """Link explicit figure labels through this prescription's narrative references."""
    from .figures import figure_references
    text='\n'.join(block_text(b) for _,b in entries if b['type']!='table')
    refs=figure_references(text)
    matched=[f for f in figures if f.get('id') in refs]
    sys=p.system

    def source(figure,key,extra=''):
        items=figure[key]
        first=items[0]['source']
        return Source(page=first['page'],bbox=first['bbox'],origin='ocr',
                      raw=f'FIG. {figure["id"]}；'+'；'.join(i['source']['raw'] for i in items)+extra)

    def compatible(key):
        candidates=[f for f in matched if f.get(key)]
        if not candidates: return None
        if key == 'field_angles':
            # A/B/... sheets of the same figure can show different samples.
            # Compare complete figure groups, not individual continuation sheets.
            groups={}
            for figure in candidates:
                base=re.sub(r'[A-Z]$', '', figure['id'])
                if base not in groups:
                    groups[base]={**figure,key:list(figure[key])}
                else:
                    groups[base][key].extend(figure[key])
                    groups[base]['id'] += ','+figure['id']
            candidates=list(groups.values())
        best=max(candidates,key=lambda f:len({i['value'] for i in f[key]}))
        values={i['value'] for i in best[key]}
        if any(not {i['value'] for i in f[key]}.issubset(values) for f in candidates):
            p.source_conflicts.append(f'关联附图的 {key} 标注不一致，需核对图号与实施例范围')
            return None
        return best

    for figure in matched:
        for error in figure.get('errors',[]):
            p.source_conflicts.append(f'PDF 第 {figure["page"]} 页 FIG. {figure["id"]}：{error}')
    wave=compatible('wavelengths')
    if wave:
        values=sorted({i['value'] for i in wave['wavelengths']})
        # A scalar reference wavelength can be supplemented by a full legend;
        # an incompatible explicit list is a conflict, not silently overwritten.
        existing={w.value for w in sys.wavelengths}
        if existing and not existing.issubset(values):
            p.source_conflicts.append('正文波长与关联附图的波长不一致，请核对实施例与图号')
        else:
            sys.wavelengths=[Wavelength(value=v) for v in values]
            sys.sources['wavelengths']=source(wave,'wavelengths')
            ref=sys.sources.get('reference_wavelength')
            reference=re.search(rf'({NUM})\s*nm',ref.raw,re.I) if ref else None
            reference_value=number(reference[1])*.001 if reference else None
            if reference_value in values:
                sys.primary_wave=values.index(reference_value)+1
                sys.sources['primary_wave']=ref
            else:
                sys.primary_wave=min(range(len(values)),key=lambda i:abs(values[i]-.588))+1
                sys.sources['primary_wave']=Source(origin='assumption',raw='未识别到明确参考波长，主波长默认列表中最接近 0.588 μm 的一项')
                p.assumptions.append(sys.sources['primary_wave'].raw+'。')
            p.assumptions=[a for a in p.assumptions if not a.startswith('仅采用原文明示的参考波长')]
            p.assumptions.append('附图提供波长采样；未给权重，各波长权重默认 1。')
            sys.sources['wavelength_weights']=Source(origin='assumption',raw='附图未给波长权重，默认各为 1')
    field=compatible('image_heights')
    angles=compatible('field_angles')
    if angles and not sys.fields:
        sys.field_type='angle'
        sys.fields=[FieldPoint(y=v) for v in sorted({i['value'] for i in angles['field_angles']})]
        sys.sources['fields']=source(angles,'field_angles','；原图角度标注按 X=0、Y=标注角度录入')
        sys.sources['field_type']=sys.sources['fields']
        p.assumptions.append('附图视场角按旋转对称系统的 X=0、Y=标注角度录入，权重默认 1。')
    if field and not sys.fields:
        values=sorted({i['value'] for i in field['image_heights']})
        sys.field_type='image_height'
        # Figure labels are explicitly millimetres, independent of lens units.
        scales={'mm':1,'cm':10,'m':1000,'inch':25.4}
        if sys.units in scales:
            sys.fields=[FieldPoint(y=v/scales[sys.units]) for v in values]
        else:
            sys.field_type=None
            p.source_conflicts.append('附图给出 mm 像高，但系统长度单位未确认，未填入视场')
        sys.sources['fields']=source(field,'image_heights','；数值单位 mm；按 X=0、Y=标注像高录入')
        assumption='附图 IMA/像高按 Zemax 实际像高视场录入，X=0、权重均为 1；原图未声明实际/近轴定义，需核对该映射。'
        sys.sources['field_type']=Source(origin='assumption',raw=assumption)
        p.assumptions.append(assumption)
    scope='所选正文及已检查附图' if checked_pages else '所选正文；未完成附图复核'
    if sys.aperture_type is None:
        marker=re.search(r'F/?(?:no|number|#)|entrance pupil diameter|入瞳直径|光阑直径|F数',text,re.I)
        sys.parameter_status['aperture']='识别待确认：出现口径声明，但数值未解析' if marker else f'未发现明示口径数值（{scope}）；光阑位置不等于口径'
    if not sys.fields:
        sys.parameter_status['fields']='识别待确认：发现视场描述，尚未提取可用采样与类型' if re.search(r'field|FOV|视场|像高',text,re.I) else f'未发现明示视场数据（{scope}）'
    elif field:
        sys.parameter_status['fields']=f'已读取 FIG. {field["id"]} 像高；实际/近轴映射需核对建模假设'
    elif angles:
        sys.parameter_status['fields']=f'已读取 FIG. {angles["id"]} 明示的视场角'
    if not sys.wavelengths:
        sys.parameter_status['wavelengths']='识别待确认：出现波长描述，数值未解析' if re.search(r'wav[ec]l[ec]ngth|波长',text,re.I) else f'未发现明示波长数据（{scope}）'
    elif wave:
        sys.parameter_status['wavelengths']=f'已读取 FIG. {wave["id"]} 的 {len(sys.wavelengths)} 个波长'
    elif sys.sources.get('reference_wavelength'):
        sys.parameter_status['wavelengths']='仅识别参考波长；尚未取得完整附图波长列表'
    for figure in matched:
        errors='；'.join(figure.get('errors',[]))
        for key,marker in [('wavelengths','波长'),('fields','像高|视场')]:
            if re.search(marker,errors):
                sys.parameter_status[key]='识别不完整：附图存在未解析或冲突的标注，需核对后才能导入'
    missing=refs-{f.get('id') for f in figures}
    if missing:
        p.notes.append('本实施例引用的附图尚未全部定位：'+', '.join(sorted(missing))+'；可能包含未识别参数。')
