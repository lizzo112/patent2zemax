"""Run explicit native Zemax verification using recorded OCR and a packaged worker."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from patent2zemax.parser import parse_document
from patent2zemax.models import Prescription


def main():
    exe=Path(sys.argv[1]).resolve()
    destination=Path(sys.argv[2]).resolve()
    destination.mkdir(parents=True,exist_ok=False)
    fixtures=ROOT/'tests/fixtures'
    doc=json.loads((fixtures/'us7423819-extracted.json').read_text(encoding='utf-8'))
    doc['figures']=json.loads((fixtures/'us7423819-figures.json').read_text(encoding='utf-8'))
    doc['figure_pages_checked']=[f['page'] for f in doc['figures']]
    prescriptions=parse_document(doc)
    cases=[(f'us7423819-example-{i}',p.model_dump(),{}) for i,p in enumerate(prescriptions,1)]
    missing=prescriptions[0].model_dump()
    missing['title']='缺少外部参数的导入测试（人工删值）'
    missing['system'].update(wavelengths=[],fields=[],field_type=None,object_distance=None,primary_wave=1)
    cases.append(('missing-external',missing,{}))
    demo=json.loads((ROOT/'examples/demo.json').read_text(encoding='utf-8'))
    demo['surfaces'][2]['material'].update(basis='e',dpgf=None)
    cases.append(('fixed-and-model',demo,{}))
    stop=json.loads(json.dumps(demo))
    stop['system'].update(aperture_type=None,aperture_value=None,wavelengths=[])
    cases.append(('known-stop',stop,{}))
    results=[]
    for name,p,overrides in cases:
        request,response=destination/(name+'-request.json'),destination/(name+'-response.json')
        out=destination/name
        request.write_text(json.dumps(dict(prescription=p,output=str(out),
            import_settings=dict(confirmed=True,overrides=overrides)),ensure_ascii=False),encoding='utf-8')
        proc=subprocess.run([str(exe),'--worker','export',str(request),str(response)],
            timeout=240,creationflags=subprocess.CREATE_NO_WINDOW,
            env=dict(os.environ,PATENT2ZEMAX_HOME=str(ROOT)),capture_output=True)
        result=json.loads(response.read_text(encoding='utf-8')) if response.exists() else {'error':'No response'}
        item=dict(case=name,exit=proc.returncode,write_verified=result.get('write_verified'),
            diffs=result.get('diffs'),error=result.get('error'),lens_file=result.get('lens_file'),
            ray_trace_passed=result.get('optical_checks',{}).get('ray_trace_passed'))
        results.append(item)
        (destination/'summary.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(item,ensure_ascii=False),flush=True)
        assert proc.returncode==0 and result['write_verified'],item
        assert (out/'lens.zmx').is_file()
        original=json.loads((out/'original.json').read_text(encoding='utf-8'))
        assert original['system']==Prescription.model_validate(p).system.model_dump()
        if name.startswith('us7423819'):
            assert not original['review_complete'] and original['system']['aperture_type'] is None
        actual=result['actual']
        record=result['import_settings']
        retained=record['zemax_initial_settings_retained']
        assert all(actual['system'][key]==value for key,value in retained.items())
        if name=='missing-external':
            assert set(record['skipped_parameters'])=={'aperture','fields','wavelengths'}
            assert result['optical_checks']['skipped']
        if name=='known-stop':
            assert actual['system']['aperture_type']=='float_stop'
            assert set(record['skipped_parameters'])=={'wavelengths'}
        if name=='fixed-and-model':
            assert not record['skipped_parameters']
        assert all(not any(s['material'].get('vary',[])) for s in actual['surfaces'])
    return 0


if __name__=='__main__':
    raise SystemExit(main())
