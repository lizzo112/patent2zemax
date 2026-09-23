"""Local desktop operations. No HTTP server, browser or network required."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

from .config import ROOT, settings
from .models import Prescription


def parse_pages(text: str):
    if not text.strip():
        return None
    pages = set()
    for part in re.split(r'[,，\s]+', text.strip()):
        match = re.fullmatch(r'(\d+)(?:-(\d+))?', part)
        if not match:
            raise ValueError('页码格式应为 8-10,12（从 1 开始的 PDF 页码）')
        start, end = int(match[1]), int(match[2] or match[1])
        if start < 1 or end < start or end > 10000:
            raise ValueError('页码范围无效，请使用 1–10000 内的递增页码')
        pages.update(range(start, end + 1))
    return sorted(pages)


def unique_output(category):
    return ROOT / 'output' / category / (time.strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(4))


def save_prescription(p: Prescription, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + secrets.token_hex(4) + '.tmp')
    temporary.write_text(p.model_dump_json(indent=2), encoding='utf-8')
    temporary.replace(path)


def extract_pdf(path: Path, pages, ocr, progress):
    from .document import extract_document
    from .parser import parse_document
    doc = extract_document(path, ROOT/'output'/'cache', ocr, pages, progress)
    result = {'document': doc, 'prescriptions': [p.model_dump() for p in parse_document(doc)]}
    dest = unique_output('extractions').with_suffix('.json')
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result


def worker_command(operation, request, response):
    prefix = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, '-m', 'patent2zemax.desktop_entry']
    return prefix + ['--worker', operation, str(request), str(response)]


def run_isolated(operation, payload, progress):
    scratch = unique_output('jobs')
    scratch.mkdir(parents=True)
    request, response = scratch/'request.json', scratch/'response.json'
    request.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    progress('正在连接 Zemax…' if operation == 'doctor' else '正在写入 Zemax 并保存、重新打开核对…')
    env = dict(os.environ, PATENT2ZEMAX_HOME=str(ROOT), PYTHONIOENCODING='utf-8')
    proc = subprocess.run(worker_command(operation, request, response), cwd=ROOT, env=env,
                          capture_output=True, timeout=240,
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    (scratch/'stdout.log').write_bytes(proc.stdout)
    (scratch/'stderr.log').write_bytes(proc.stderr)
    if not response.is_file():
        raise RuntimeError(f'独立进程未返回结果（退出码 {proc.returncode}）。日志：{scratch}')
    result = json.loads(response.read_text(encoding='utf-8'))
    if 'error' in result:
        raise RuntimeError(result['error'])
    if proc.returncode:
        raise RuntimeError(f'独立进程异常退出：{proc.returncode}；日志：{scratch}')
    return result


def worker_main(operation, request: Path, response: Path):
    try:
        body = json.loads(request.read_text(encoding='utf-8'))
        if operation == 'doctor':
            from .zemax import ZemaxConnection
            with ZemaxConnection(settings()['zemax_install']) as connection:
                result = {'api_license': True, 'version': str(connection.app.OpticStudioVersion)}
        elif operation == 'export':
            from .zemax import export_prescription
            p = Prescription.model_validate(body['prescription'])
            output = Path(body['output'])
            result = export_prescription(p, settings(), output, body.get('import_settings'))
            result['output_directory'] = str(output)
        else:
            raise ValueError('未知独立进程任务')
        code = 0
    except Exception as exc:
        result, code = {'error': f'{type(exc).__name__}: {exc}'}, 1
    response.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return code
