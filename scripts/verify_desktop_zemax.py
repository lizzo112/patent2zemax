import json,subprocess
from pathlib import Path
root=Path.cwd()
exe=root/'dist'/'Patent2Zemax'/'Patent2Zemax.exe'
job=root/'output'/'desktop-zemax-verification'
job.mkdir(exist_ok=True,parents=True)
for name,example in [('demo','demo.json'),('reference','cn112859299a-embodiment1-reviewed.json')]:
    request,response=job/(name+'-request.json'),job/(name+'-response.json')
    payload={'prescription':json.loads((root/'examples'/example).read_text(encoding='utf-8')),'output':str(job/(name+'-lens'))}
    request.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
    proc=subprocess.run([str(exe),'--worker','export',str(request),str(response)],timeout=240,creationflags=subprocess.CREATE_NO_WINDOW)
    result=json.loads(response.read_text(encoding='utf-8')) if response.exists() else {'error':'No response'}
    print(json.dumps({'case':name,'exit':proc.returncode,'write_verified':result.get('write_verified'),'error':result.get('error'),'output_directory':result.get('output_directory')},ensure_ascii=False),flush=True)
    if proc.returncode or not result.get('write_verified'):raise SystemExit(1)
