"""Small local-only workbench, with background jobs for PDF and ZOS-API."""
from __future__ import annotations

import base64
import concurrent.futures
import json
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .catalogs import read_catalogs
from .config import ROOT, settings
from .document import document_id, extract_document, render_page
from .models import Prescription
from .parser import parse_document
from .validation import normalized_mm, validate


class Workbench:
    def __init__(self):
        self.config=settings()
        self.token=secrets.token_urlsafe(24)
        self.documents={}
        self.jobs={}
        self.lock=threading.Lock()
        self.executor=concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.glasses=read_catalogs(self.config['catalog_dirs'])
        self.refresh_documents()

    def refresh_documents(self):
        for directory in (ROOT/'专利',ROOT/'output'/'uploads'):
            if directory.is_dir():
                for path in directory.rglob('*.pdf'):
                    key=document_id(path)
                    self.documents.setdefault(key,path)

    def job(self, function):
        key=secrets.token_hex(8)
        self.jobs[key]={'status':'queued','progress':'等待任务开始'}
        def run():
            self.jobs[key].update(status='running')
            try:
                result=function(lambda s:self.jobs[key].update(progress=s))
                self.jobs[key].update(status='done',result=result,progress='完成')
            except Exception as exc:
                self.jobs[key].update(status='error',error=str(exc),progress='任务未完成')
        self.executor.submit(run)
        return {'job_id':key}

    def extract(self,body):
        path=self.documents[body['document_id']]
        pages=body.get('pages') or None
        if pages and (not isinstance(pages,list) or not all(isinstance(x,int) for x in pages)):
            raise ValueError('页码应为整数列表')
        def run(progress):
            doc=extract_document(path,ROOT/'output'/'cache',bool(body.get('ocr')),pages,progress)
            ps=parse_document(doc)
            result={'document':doc,'prescriptions':[p.model_dump() for p in ps]}
            destination=ROOT/'output'/'extractions'/f'{doc["document_id"]}-{int(time.time())}.json'
            destination.parent.mkdir(parents=True,exist_ok=True)
            destination.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            result['saved']=str(destination)
            return result
        return self.job(run)

    def export(self,body):
        p=Prescription.model_validate(body['prescription'])
        report=validate(p,self.glasses)
        if not report.ready:
            raise ValueError('校验未通过，请先处理错误并核对原文')
        def run(progress):
            progress('正在创建独立 Zemax 会话、写入并回读文件')
            tag=time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3)
            scratch=ROOT/'output'/'jobs'/tag
            scratch.mkdir(parents=True)
            input_path=scratch/'input.json'
            input_path.write_text(p.model_dump_json(indent=2),encoding='utf-8')
            output=ROOT/'output'/'zemax'/tag
            proc=subprocess.run([sys.executable,'-m','patent2zemax','export',str(input_path),'--output',str(output)],
                                cwd=ROOT,capture_output=True,timeout=240,
                                creationflags=0x08000000 if sys.platform=='win32' else 0)
            (scratch/'stdout.log').write_bytes(proc.stdout)
            (scratch/'stderr.log').write_bytes(proc.stderr)
            if (output/'report.json').exists():
                result=json.loads((output/'report.json').read_text(encoding='utf-8'))
                result['output_directory']=str(output)
                result['download_report']=f'/api/artifact?path=zemax/{tag}/report.json'
                result['download_lens']=f'/api/artifact?path=zemax/{tag}/lens.zos'
                return result
            error=proc.stderr.decode('utf-8',errors='replace')[-2000:]
            raise RuntimeError(error or 'Zemax 未生成校验报告；请检查 API 许可证和安装路径')
        return self.job(run)


def serve(port=8765):
    app=Workbench()
    static=Path(__file__).parent/'web'

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):
            pass

        def send(self,value,status=200,mime='application/json; charset=utf-8'):
            payload=value if isinstance(value,bytes) else json.dumps(value,ensure_ascii=False,allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(payload)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(payload)

        def authorized_host(self):
            return self.headers.get('Host') in (f'127.0.0.1:{port}',f'localhost:{port}')

        def do_GET(self):
            if not self.authorized_host():
                return self.send({'error':'仅允许本机访问'},403)
            parsed=urlparse(self.path)
            query=parse_qs(parsed.query)
            route=parsed.path
            try:
                if route=='/api/state':
                    return self.send({'token':app.token,'documents':[{'id':k,'name':v.name,'folder':v.parent.name,'size':v.stat().st_size} for k,v in app.documents.items()],
                        'zemax_install':app.config['zemax_install'],'glass_count':len(app.glasses),'version':'0.1.0'})
                if route=='/api/demo':
                    return self.send(json.loads((ROOT/'examples'/'demo.json').read_text(encoding='utf-8')))
                if route=='/api/reference':
                    return self.send(json.loads((ROOT/'examples'/'cn112859299a-embodiment1-reviewed.json').read_text(encoding='utf-8')))
                if route=='/api/job':
                    return self.send(app.jobs[query['id'][0]])
                if route=='/api/page':
                    key=query['id'][0]
                    page=int(query.get('page',['1'])[0])
                    path=app.documents[key]
                    dest=ROOT/'output'/'cache'/key/f'preview-{page}.png'
                    if not dest.exists():
                        render_page(path,page,dest,resolution=120)
                    return self.send(dest.read_bytes(),mime='image/png')
                if route=='/api/artifact':
                    root=(ROOT/'output').resolve()
                    path=(root/query['path'][0]).resolve()
                    if not path.is_relative_to(root) or path.suffix.lower() not in ('.json','.zos'):
                        return self.send({'error':'文件不可访问'},403)
                    return self.send(path.read_bytes(),mime='application/octet-stream')
                filename={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/overrides.css':'overrides.css'}.get(route)
                if filename:
                    mime={'index.html':'text/html; charset=utf-8','app.js':'text/javascript; charset=utf-8','style.css':'text/css; charset=utf-8','overrides.css':'text/css; charset=utf-8'}[filename]
                    return self.send((static/filename).read_bytes(),mime=mime)
                self.send({'error':'未找到资源'},404)
            except (KeyError,ValueError,FileNotFoundError) as exc:
                self.send({'error':str(exc)},404)
            except Exception as exc:
                self.send({'error':str(exc)},500)

        def do_POST(self):
            if not self.authorized_host() or self.headers.get('X-Workbench-Token')!=app.token:
                return self.send({'error':'本机请求令牌无效，请刷新页面'},403)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=60*1024*1024:
                    return self.send({'error':'请求体大小应在 1 字节至 60 MB 之间'},413)
                body=json.loads(self.rfile.read(length))
                route=urlparse(self.path).path
                if route=='/api/extract':
                    return self.send(app.extract(body),202)
                if route=='/api/validate':
                    p=Prescription.model_validate(body['prescription'])
                    report=validate(p,app.glasses)
                    result=report.model_dump()
                    if p.system.units:
                        result['normalized']=normalized_mm(p).model_dump()
                    return self.send(result)
                if route=='/api/export':
                    return self.send(app.export(body),202)
                if route=='/api/save':
                    p=Prescription.model_validate(body['prescription'])
                    folder=ROOT/'output'/'drafts'
                    folder.mkdir(parents=True,exist_ok=True)
                    name=time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(3)+'.json'
                    dest=folder/name
                    dest.write_text(p.model_dump_json(indent=2),encoding='utf-8')
                    return self.send({'path':str(dest),'download':f'/api/artifact?path=drafts/{name}'})
                if route=='/api/upload':
                    data=base64.b64decode(body['data'],validate=True)
                    if not data.startswith(b'%PDF-'):
                        raise ValueError('仅支持 PDF 文件')
                    name=Path(body['name'].replace('\\','/')).name
                    if not name.lower().endswith('.pdf'):
                        raise ValueError('文件扩展名必须是 .pdf')
                    folder=ROOT/'output'/'uploads'/secrets.token_hex(6)
                    folder.mkdir(parents=True)
                    dest=folder/name
                    dest.write_bytes(data)
                    key=document_id(dest)
                    app.documents[key]=dest
                    return self.send({'id':key,'name':name})
                self.send({'error':'未找到接口'},404)
            except Exception as exc:
                self.send({'error':str(exc)},400)

    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    print(f'专利识别工作台已启动：http://127.0.0.1:{port}',flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app.executor.shutdown(wait=False,cancel_futures=True)
