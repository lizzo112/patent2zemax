"""Verify both extracted curvature prescriptions with the packaged Zemax writer."""
import json
import os
from pathlib import Path
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from patent2zemax.parser import parse_document


def main():
    exe=Path(sys.argv[1]).resolve();destination=Path(sys.argv[2]).resolve()
    destination.mkdir(parents=True,exist_ok=False)
    doc=json.loads((root/'tests/fixtures/us3489488-curvature.json').read_text(encoding='utf-8'))
    summary=[]
    for i,p in enumerate(parse_document(doc),1):
        request,response=destination/f'example-{i}-request.json',destination/f'example-{i}-response.json'
        request.write_text(json.dumps(dict(prescription=p.model_dump(),output=str(destination/f'example-{i}'),
            import_settings=dict(confirmed=True,overrides={})),ensure_ascii=False),encoding='utf-8')
        proc=subprocess.run([str(exe),'--worker','export',str(request),str(response)],timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW,env=dict(os.environ,PATENT2ZEMAX_HOME=str(root)),capture_output=True)
        result=json.loads(response.read_text(encoding='utf-8')) if response.exists() else {'error':'No response'}
        item=dict(example=i,exit=proc.returncode,write_verified=result.get('write_verified'),
            diffs=result.get('diffs'),error=result.get('error'),optical_checks=result.get('optical_checks'))
        summary.append(item)
        (destination/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in item.items() if k!='optical_checks'},ensure_ascii=False),flush=True)
        assert proc.returncode==0 and result['write_verified'],item
        assert len(result['actual']['surfaces'])==11
        assert result['actual']['surfaces'][5]['is_stop']
        assert result['actual']['system']['aperture_value']==4
        assert result['actual']['system']['ray_aiming']=='Off'
    return 0


if __name__=='__main__':raise SystemExit(main())
