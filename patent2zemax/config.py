import json
import os
import sys
from pathlib import Path


BUNDLE_ROOT = Path(__file__).resolve().parent.parent
# A portable EXE keeps its editable configuration and output alongside itself.
ROOT = Path(os.environ.get('PATENT2ZEMAX_HOME') or (
    str(Path(sys.executable).resolve().parent) if getattr(sys, 'frozen', False)
    else str(BUNDLE_ROOT)))


def resource_path(relative):
    return BUNDLE_ROOT / relative


def discover_install():
    candidates = []
    if os.environ.get('ZEMAX_INSTALL'):
        candidates.append(Path(os.environ['ZEMAX_INSTALL']))
    for drive in ('C:', 'D:'):
        base = Path(drive+'/Program Files')
        candidates += [base/'Zemax OpticStudio', base/'Ansys Zemax OpticStudio 2025 R1']
        ansys = base/'ANSYS Inc'
        if ansys.is_dir():
            candidates += sorted(ansys.glob('v*/Zemax OpticStudio'),reverse=True)
    return next((str(p) for p in candidates if (p/'ZOSAPI.dll').is_file()),'')


def settings():
    data = {'zemax_install': discover_install(), 'catalog_dirs': [], 'port': 8765}
    path = ROOT/'config.local.json'
    if path.is_file():
        data.update(json.loads(path.read_text(encoding='utf-8')))
    dirs = [Path.home()/'Documents'/'Zemax'/'Glasscat']
    if data['zemax_install']:
        dirs.append(Path(data['zemax_install'])/'ZemaxData'/'Glasscat')
    data['catalog_dirs'] = data['catalog_dirs'] or [str(p) for p in dirs if p.is_dir()]
    return data
