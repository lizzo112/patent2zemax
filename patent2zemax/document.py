"""Local PDF extraction. OCR uses Windows' installed recognizers, no uploads."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import statistics
import subprocess
import threading

import pdfplumber

from .models import normalize_text

RENDER_LOCK = threading.Lock()


def document_id(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:20]


def render_page(path: Path, page_number: int, destination: Path, bbox=None, resolution=150):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with RENDER_LOCK, pdfplumber.open(path) as pdf:
        if not 1 <= page_number <= len(pdf.pages):
            raise ValueError('页码超出 PDF 范围')
        page = pdf.pages[page_number - 1]
        if bbox:
            page = page.crop(tuple(bbox))
        page.to_image(resolution=resolution).save(destination)


def windows_ocr(image: Path, language='en-US') -> dict:
    if os.name != 'nt':
        raise RuntimeError('离线 OCR 当前需要 Windows，或导入外部 OCR 文本')
    script = Path(__file__).parent / 'assets' / 'windows_ocr.ps1'
    proc = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                           str(script), '-ImagePath', str(image.resolve()), '-Language', language],
                          capture_output=True, timeout=90, creationflags=0x08000000)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode('utf-8', errors='replace')[-1200:])
    return json.loads(proc.stdout.decode('utf-8-sig'))


def local_ocr(image: Path, language='en-US') -> dict:
    try:
        from .ocr import recognize
        return recognize(image)
    except ImportError:
        return windows_ocr(image,language)


def ocr_rows(result: dict, with_boxes=False) -> list:
    """Reconstruct reading order from word boxes, not OCR's column-oriented text."""
    words = [w for line in result.get('lines', []) for w in line.get('words', [])]
    if not words:
        return []
    height = statistics.median(w['height'] for w in words if w['height'] > 3)
    rows = []
    for word in sorted(words, key=lambda w: w['y']+w['height']/2):
        cy = word['y']+word['height']/2
        if not rows or abs(cy-rows[-1][0]) > height*0.55:
            rows.append([cy, [word]])
        else:
            rows[-1][1].append(word)
    output = []
    for _, row in rows:
        row.sort(key=lambda w: w['x'])
        cells = []
        previous = None
        for word in row:
            if previous is None or word['x']-(previous['x']+previous['width']) > height*1.1:
                cells.append(word['text'])
            else:
                cells[-1] += word['text']
            previous = word
        if with_boxes:
            output.append({'rows':[cells], 'bbox':[min(w['x'] for w in row),min(w['y'] for w in row),
                max(w['x']+w['width'] for w in row),max(w['y']+w['height'] for w in row)]})
        else:
            output.append(cells)
    return output


def extract_document(path: Path, cache: Path, ocr=False, pages=None, progress=lambda _: None) -> dict:
    digest = document_id(path)
    cache = cache / digest
    cache.mkdir(parents=True, exist_ok=True)
    result = {'document_id': digest, 'name': path.name, 'pages': [], 'notes': [], 'extraction_version': 14}
    with pdfplumber.open(path) as pdf:
        result['page_count'] = len(pdf.pages)
        if pages and any(i < 1 or i > len(pdf.pages) for i in pages):
            raise ValueError('所选页码超出文档范围')
        for index, page in enumerate(pdf.pages, 1):
            if pages and index not in pages:
                continue
            progress(f'正在解析第 {index}/{len(pdf.pages)} 页')
            text = page.extract_text(x_tolerance=2) or ''
            entry = {'page': index, 'text': text, 'native_text':text, 'width': page.width, 'height': page.height,
                     'blocks': [], 'scan': len(text.strip()) < 70}
            native_tables = page.find_tables()
            for table in native_tables:
                entry['blocks'].append({'type': 'table', 'bbox': list(table.bbox),
                                        'rows': table.extract(x_tolerance=2), 'origin': 'pdf_text'})
            # Preserve columns in US patents. Exclude detected table areas to avoid duplicate rows.
            latin = len(re.findall(r'[A-Za-z]', text))
            chinese = len(re.findall(r'[\u4e00-\u9fff]', text))
            english = path.name.upper().startswith('US') or (latin > 100 and latin > chinese*4)
            boxes = [(0, 0, page.width/2, page.height), (page.width/2, 0, page.width, page.height)] if english else [(0, 0, page.width, page.height)]
            for box in boxes:
                crop = page.crop(box)
                crop = crop.filter(lambda obj: not any(t.bbox[0] <= (obj.get('x0', 0)+obj.get('x1', 0))/2 <= t.bbox[2]
                    and t.bbox[1] <= (obj.get('top', 0)+obj.get('bottom', 0))/2 <= t.bbox[3] for t in native_tables))
                words = crop.extract_words(x_tolerance=2)
                # Text lines retain y positions so image tables and native tables merge in order.
                groups = []
                for w in sorted(words, key=lambda w: (round(w['top']/3), w['x0'])):
                    if not groups or abs(w['top']-groups[-1][0]) > 4:
                        groups.append([w['top'], [w]])
                    else:
                        groups[-1][1].append(w)
                for y, group in groups:
                    group.sort(key=lambda w: w['x0'])
                    entry['blocks'].append({'type': 'text', 'bbox': [box[0], y, box[2], y+15],
                                            'text': ' '.join(w['text'] for w in group), 'origin': 'pdf_text'})
            if ocr:
                # Scanned US patents can contain an unreliable hidden text layer,
                # two text columns, and tables spanning both columns on one page.
                # Locate ruled table regions geometrically before shrinking OCR.
                structured = []
                full_scan = any(im['width'] > page.width*.9 and im['height'] > page.height*.9 for im in page.images)
                if english and full_scan:
                    from .scan_tables import regions, extract_table
                    with RENDER_LOCK:
                        table_regions = regions(page)
                        for ti, region in enumerate(table_regions):
                            block = extract_table(page, region, cache/f'page-{index}-table-{ti}.png')
                            if block:
                                structured.append(block)
                image_boxes = []
                if entry['scan'] or (english and full_scan):
                    image_boxes = boxes
                else:
                    for im in sorted(page.images,key=lambda im:(im['top'],im['x0'])):
                        if im['width'] > page.width*0.3 and im['height'] > 5:
                            b = [max(0,im['x0']), max(0,im['top']), min(page.width,im['x1']), min(page.height,im['bottom'])]
                            if image_boxes and abs(image_boxes[-1][0]-b[0]) < 3 and 0 <= b[1]-image_boxes[-1][3] < 15:
                                image_boxes[-1][3] = b[3]
                            else:
                                image_boxes.append(b)
                for j, box in enumerate(image_boxes):
                    image_path = cache / f'page-{index}-crop-{j}.png'
                    try:
                        with RENDER_LOCK:
                            rendered = page.crop(tuple(box)).to_image(resolution=200).original.convert('RGB')
                            if structured:
                                from PIL import ImageDraw
                                draw = ImageDraw.Draw(rendered)
                                for table in structured:
                                    left,top,right,bottom = table['bbox']
                                    if left < box[2] and right > box[0] and top < box[3] and bottom > box[1]:
                                        draw.rectangle(((max(left,box[0])-box[0])*200/72,
                                                        (max(top,box[1])-box[1])*200/72,
                                                        (min(right,box[2])-box[0])*200/72,
                                                        (min(bottom,box[3])-box[1])*200/72), fill='white')
                            rendered.save(image_path)
                        # English recognition gives better numeric cells, Chinese recognizer preserves headings.
                        rec = local_ocr(image_path, 'en-US')
                        if not english and rec.get('table_rows'):
                            def ids(rows):
                                return [str(r[0]).strip() for r in rows if r and re.fullmatch(r'[SR]?\d+',str(r[0]).strip())]
                            old_ids=ids(rec['table_rows'])
                            if len(old_ids)!=len(set(old_ids)):
                                retry_path=cache/f'page-{index}-crop-{j}-highres.png'
                                with RENDER_LOCK:
                                    retry_image=page.crop(tuple(box)).to_image(resolution=400).original.convert('RGB')
                                    retry_image.save(retry_path)
                                retry=local_ocr(retry_path,'en-US')
                                new_ids=ids(retry.get('table_rows') or [])
                                if len(set(new_ids))>len(set(old_ids)) and len(new_ids)-len(set(new_ids))<len(old_ids)-len(set(old_ids)):
                                    retry['previous_resolution_rows']=rec['table_rows']
                                    rec=retry
                                    rendered=retry_image
                        # Formula superscripts can disappear at one resolution.
                        # Keep both readings as evidence; conflicting powers are
                        # rejected by formula_notation, never filled by sequence.
                        if box[3]-box[1]<90 and re.search(r'[A-P]\s*[YyhH]',rec.get('text','')):
                            formula_path=cache/f'page-{index}-crop-{j}-formula.png'
                            with RENDER_LOCK:
                                page.crop(tuple(box)).to_image(resolution=400).original.convert('RGB').save(formula_path)
                            formula_rec=local_ocr(formula_path,'en-US')
                            entry['text']+='\n'+formula_rec.get('text','')
                        if rec.get('engine') is None and not rec.get('language','').startswith('en'):
                            result['notes'].append(f'第 {index} 页使用 {rec.get("language")} OCR，英文/科学计数法需要重点复核')
                        rows = rec.get('table_rows') or ocr_rows(rec)
                        from .coefficient_ocr import refine_headers
                        with RENDER_LOCK:
                            repairs = refine_headers(page, box, rendered, rows, cache, f'page-{index}-crop-{j}') if rec.get('table_rows') else []
                        if repairs:
                            rec['header_repairs'] = repairs
                        # A scan with a damaged hidden text layer must not be imported
                        # twice. Replace native blocks covered by this OCR region.
                        entry['blocks']=[b for b in entry['blocks'] if not (
                            box[0] <= (b['bbox'][0]+b['bbox'][2])/2 <= box[2] and
                            box[1] <= (b['bbox'][1]+b['bbox'][3])/2 <= box[3])]
                        if english and full_scan:
                            for line in ocr_rows(rec,with_boxes=True):
                                coords = line['bbox']
                                line.update(type='ocr',origin='ocr',layout_column=int(box[0]>=page.width/2-2),
                                    bbox=[box[0]+coords[0]*72/200,box[1]+coords[1]*72/200,
                                          box[0]+coords[2]*72/200,box[1]+coords[3]*72/200])
                                entry['blocks'].append(line)
                        else:
                            entry['blocks'].append({'type': 'ocr', 'bbox': list(box), 'rows': rows, 'origin': 'ocr', 'header_repairs': repairs,
                                                    'extraction': 'ruled_grid' if rec.get('table_rows') else 'ocr_lines'})
                        if entry['scan'] and not english and rec.get('engine') is None:
                            cn = windows_ocr(image_path, 'zh-Hans')
                            entry['text'] += '\n' + cn['text'].replace(' ', '')
                        else:
                            entry['text'] += '\n' + '\n'.join(' '.join(r) for r in rows)
                        (cache / f'page-{index}-crop-{j}.ocr.json').write_text(json.dumps(rec, ensure_ascii=False), encoding='utf-8')
                    except (RuntimeError, subprocess.TimeoutExpired) as exc:
                        result['notes'].append(f'第 {index} 页 OCR 未完成: {exc}')
                entry['blocks'].extend(structured)
                if english and full_scan:
                    from .assignment_tables import extract_assignment_tables
                    with RENDER_LOCK:
                        assignments=extract_assignment_tables(page,entry['blocks'],cache,index)
                    for table in assignments:
                        left,top,right,bottom=table['bbox']
                        entry['blocks']=[b for b in entry['blocks'] if not (left <= b['bbox'][0] <= right and top <= b['bbox'][1] <= bottom)]
                    entry['blocks'].extend(assignments)
                from .parameter_ocr import refine_parameter_rows
                with RENDER_LOCK:
                    refine_parameter_rows(page, entry['blocks'], cache, index)
                    from .curvature_tables import extract_curvature_tables
                    curvature_tables=extract_curvature_tables(page,entry['blocks'],cache,index)
                if curvature_tables:
                    entry['blocks']=[b for b in entry['blocks'] if not any(
                        t['bbox'][0] <= (b['bbox'][0]+b['bbox'][2])/2 <= t['bbox'][2] and
                        t['bbox'][1] <= (b['bbox'][1]+b['bbox'][3])/2 <= t['bbox'][3] for t in curvature_tables)]
                    entry['blocks'].extend(curvature_tables)
                if english and full_scan:
                    from .parameter_ocr import refine_narrative_lines
                    with RENDER_LOCK:
                        refine_narrative_lines(page, entry['blocks'])
                    # Do not allow stale hidden OCR text to contradict corrected OCR.
                    entry['text'] = '\n'.join(b.get('text') or '\n'.join(' '.join(str(c or '') for c in row) for row in b.get('rows', [])) for b in entry['blocks'])
            if entry['scan'] and not ocr:
                result['notes'].append(f'第 {index} 页文字很少；如含处方/系数表，请启用 OCR')
            if not ocr and any(im['width'] > page.width*.3 and im['height'] > 30 for im in page.images) and not entry['scan']:
                result['notes'].append(f'第 {index} 页含图片区域，可能有未提取的公式或表格')
            def ordering(b):
                column = b.get('layout_column', int(english and b['bbox'][0] >= page.width/2-2))
                return column, b['bbox'][1]
            entry['blocks'].sort(key=ordering)
            result['pages'].append(entry)
        if ocr:
            from .figures import extract_figure, figure_references
            from .parameters import block_text
            referenced = figure_references('\n'.join(block_text(b) for p in result['pages'] for b in p['blocks']))
            result['figures'] = []
            result['figure_pages_checked'] = []
            if referenced:
                # Independent drawing sheets often precede the user-selected
                # prescription pages. Inspect them as evidence, without feeding
                # plot axes into the surface-table parser.
                for index,page in enumerate(pdf.pages,1):
                    native = page.extract_text(x_tolerance=2) or ''
                    drawing = re.search(r'\bSheet\s+\d',native,re.I) or len(native.strip())<250
                    if not drawing or not any(im['width']>page.width*.3 and im['height']>page.height*.3 for im in page.images):
                        continue
                    progress(f'正在复核附图第 {index}/{len(pdf.pages)} 页（方向、波长、像高）')
                    try:
                        with RENDER_LOCK:
                            figure = extract_figure(page,index,cache)
                        result['figure_pages_checked'].append(index)
                        if figure.get('id') in referenced:
                            result['figures'].append(figure)
                    except (RuntimeError,subprocess.TimeoutExpired) as exc:
                        result['notes'].append(f'第 {index} 页附图识别失败：{exc}')
                outside = [f['page'] for f in result['figures'] if pages and f['page'] not in pages]
                if outside:
                    result['notes'].append(f'根据正文图号补查所选页以外的附图：PDF 第 {sorted(set(outside))} 页。')
    (cache/'document.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result
