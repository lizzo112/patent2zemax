import argparse
import json
from pathlib import Path
import sys

from .config import ROOT, settings
from .models import Prescription


def main():
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description='中英文光学专利识别与 Zemax 导入')
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('desktop',help='启动原生 Windows 桌面软件')
    serve=sub.add_parser('serve',help='启动本地界面')
    serve.add_argument('--port',type=int)
    ext=sub.add_parser('extract',help='识别 PDF，保存草稿 JSON')
    ext.add_argument('pdf',type=Path)
    ext.add_argument('--ocr',action='store_true')
    ext.add_argument('--pages',help='逗号分隔的 PDF 页码，如 8,9,10')
    ext.add_argument('--output',type=Path,default=ROOT/'output'/'extraction.json')
    val=sub.add_parser('validate',help='校验标准处方 JSON')
    val.add_argument('json',type=Path)
    ex=sub.add_parser('export',help='新建 Zemax 文件并回读')
    ex.add_argument('json',type=Path)
    ex.add_argument('--output',type=Path,required=True)
    doctor=sub.add_parser('doctor',help='检查依赖和 Zemax 环境')
    doctor.add_argument('--connect',action='store_true',help='实际创建独立 Zemax API 会话')
    args=parser.parse_args()
    config=settings()
    try:
        if args.command=='desktop':
            from .desktop import launch
            return launch()
        elif args.command=='serve':
            from .server import serve
            serve(args.port or config['port'])
        elif args.command=='extract':
            from .document import extract_document
            from .parser import parse_document
            doc=extract_document(args.pdf,ROOT/'output'/'cache',args.ocr,
                [int(p) for p in args.pages.split(',')] if args.pages else None,
                progress=lambda s:print(s,file=sys.stderr))
            prescriptions=parse_document(doc)
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps({'document':doc,'prescriptions':[p.model_dump() for p in prescriptions]},ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({'output':str(args.output.resolve()),'prescriptions':len(prescriptions),
                              'surfaces':[len(p.surfaces) for p in prescriptions]},ensure_ascii=False))
        elif args.command in ('validate','export'):
            p=Prescription.model_validate_json(args.json.read_text(encoding='utf-8-sig'))
            if args.command=='validate':
                from .catalogs import read_catalogs
                from .validation import validate
                result=validate(p,read_catalogs(config['catalog_dirs']))
                print(result.model_dump_json(indent=2))
                return 0 if result.ready else 2
            from .zemax import export_prescription
            result=export_prescription(p,config,args.output)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 0 if result['write_verified'] else 3
        elif args.command=='doctor':
            from .catalogs import read_catalogs
            result={'python':sys.version,'install':config['zemax_install'],
                    'catalog_dirs':config['catalog_dirs'],'glass_count':len(read_catalogs(config['catalog_dirs']))}
            if args.connect:
                from .zemax import ZemaxConnection
                with ZemaxConnection(config['zemax_install']) as connection:
                    result.update(api_license=True,version=str(connection.app.OpticStudioVersion))
            print(json.dumps(result,ensure_ascii=False,indent=2))
    except Exception as exc:
        print(json.dumps({'error':str(exc),'type':type(exc).__name__},ensure_ascii=False),file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
