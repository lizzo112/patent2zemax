"""Verify the installed writer's .zmx roundtrip for all three scanned examples."""
import json
import os
from pathlib import Path
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from patent2zemax.parser import parse_document


def main():
    exe=Path(sys.argv[1]).resolve()
    out=Path(sys.argv[2]).resolve()
    out.mkdir(parents=True,exist_ok=False)
    doc=json.loads((root/'tests/fixtures/us20250004256-extracted.json').read_text(encoding='utf-8'))
    summary=[]
    for i,p in enumerate(parse_document(doc),1):
        request=out/f'{i}-request.json'
        response=out/f'{i}-response.json'
        request.write_text(json.dumps(dict(prescription=p.model_dump(),output=str(out/f'example-{i}'),
            import_settings={'confirmed':True}),ensure_ascii=False),encoding='utf-8')
        proc=subprocess.run([str(exe),'--worker','export',str(request),str(response)],timeout=240,
            env=dict(os.environ,PATENT2ZEMAX_HOME=str(root)),creationflags=subprocess.CREATE_NO_WINDOW)
        result=json.loads(response.read_text(encoding='utf-8'))
        assert proc.returncode==0 and result['write_verified'],result
        assert len(result['actual']['surfaces'])==len(p.surfaces)
        for source,actual in zip(p.surfaces,result['actual']['surfaces']):
            if source.coefficients:
                assert actual['conic']==source.conic
                assert all(actual['coefficients'][str(n)]==v for n,v in source.coefficients.items())
        summary.append(dict(example=i,verified=True,diffs=result['diffs'],lens_file=result['lens_file']))
        (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Example',i,'PASS',flush=True)


if __name__=='__main__':
    main()
