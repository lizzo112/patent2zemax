"""Verify packaged native .zmx settings across the user-selected 60 degree boundary."""
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    root=Path(__file__).resolve().parents[1]
    exe=Path(sys.argv[1]).resolve(); destination=Path(sys.argv[2]).resolve()
    destination.mkdir(parents=True,exist_ok=False)
    cases=[('full60',60,0,'Off'),('full60plus',60.001,0,'Real'),
           ('half31',None,31,'Real'),('image-height-only',None,None,'Off')]
    summary=[]
    for name,full,half,expected in cases:
        p=json.loads((root/'examples/demo.json').read_text(encoding='utf-8'))
        p['title']='光线瞄准接口测试（人工处方，非专利复现）'
        system=p['system'];system.update(aperture_type='image_fno',aperture_value=1.85)
        system['targets']={}
        if full is not None:system['targets']['full_fov']=full
        system['field_type']='image_height' if half is None else 'angle'
        system['fields']=[dict(x=0,y=100 if half is None else half,weight=1)]
        request,response=destination/(name+'-request.json'),destination/(name+'-response.json')
        request.write_text(json.dumps(dict(prescription=p,output=str(destination/name),
            import_settings=dict(confirmed=True,overrides={})),ensure_ascii=False),encoding='utf-8')
        proc=subprocess.run([str(exe),'--worker','export',str(request),str(response)],timeout=240,
            creationflags=subprocess.CREATE_NO_WINDOW,env=dict(os.environ,PATENT2ZEMAX_HOME=str(root)),capture_output=True)
        result=json.loads(response.read_text(encoding='utf-8')) if response.exists() else {'error':'No response'}
        actual=result.get('actual',{}).get('system',{})
        item=dict(case=name,exit=proc.returncode,write_verified=result.get('write_verified'),
            ray_aiming=actual.get('ray_aiming'),aperture_type=actual.get('aperture_type'),
            aperture_value=actual.get('aperture_value'),error=result.get('error'),diffs=result.get('diffs'))
        summary.append(item)
        (destination/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(item,ensure_ascii=False),flush=True)
        assert proc.returncode==0 and result['write_verified'],item
        assert actual['ray_aiming']==expected and actual['aperture_type']=='image_fno'
        assert actual['aperture_value']==1.85
    return 0


if __name__=='__main__':raise SystemExit(main())
