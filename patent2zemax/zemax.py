"""Deterministic OpticStudio adapter. Imports .NET only when actually requested."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .catalogs import read_catalogs
from .models import Prescription
from .validation import normalized_mm, validate
from .import_plan import prepare_import, skipped_parameters
from .ray_aiming import ray_aiming_settings


class ZemaxConnection:
    def __init__(self, install: str):
        self.app = None
        root = Path(install)
        if not (root/'ZOSAPI.dll').is_file():
            raise RuntimeError('未找到 ZOSAPI.dll，请设置 config.local.json 的 zemax_install')
        import clr
        clr.AddReference(str(root/'ZOSAPI_NetHelper.dll'))
        import ZOSAPI_NetHelper
        if not ZOSAPI_NetHelper.ZOSAPI_Initializer.Initialize(str(root)):
            raise RuntimeError('Zemax 初始化失败，请核对安装目录')
        clr.AddReference(str(root/'ZOSAPI_Interfaces.dll'))
        clr.AddReference(str(root/'ZOSAPI.dll'))
        import ZOSAPI
        self.api = ZOSAPI
        self.connection = ZOSAPI.ZOSAPI_Connection()
        try:
            self.app = self.connection.CreateNewApplication()
            if self.app is None or not self.app.IsValidLicenseForAPI:
                raise RuntimeError('OpticStudio 未能建立有效的 API 许可证连接')
            self.system = self.app.PrimarySystem
            if self.system is None:
                raise RuntimeError('OpticStudio 未返回光学系统')
        except Exception:
            self.close()
            raise

    def close(self):
        if self.app is not None:
            self.app.CloseApplication()
            self.app = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


APERTURES = {'epd':'EntrancePupilDiameter', 'image_fno':'ImageSpaceFNum',
             'object_na':'ObjectSpaceNA', 'float_stop':'FloatByStopSize'}
FIELDS = {'angle':'Angle','image_height':'RealImageHeight','object_height':'ObjectHeight'}


def fixed(cell):
    if not cell.MakeSolveFixed():
        raise RuntimeError(f'不能将 {cell.Header} 设置为 Fixed')


def asphere_orders(kind):
    return range(1,17) if kind == 'odd_asphere' else range(2,17,2)


def coefficient_cell(row, api, kind, order):
    parameter = order+14 if kind == 'odd_asphere' else order//2
    return row.GetSurfaceCell(getattr(api.Editors.LDE.SurfaceColumn, f'Par{parameter}'))


def build_system(connection: ZemaxConnection, p: Prescription, decisions):
    z, system = connection.api, connection.system
    system.New(False)
    if not system.MakeSequential():
        raise RuntimeError('无法切换为顺序模式')
    data = system.SystemData
    initial = read_system_parameters(data)
    skipped = skipped_parameters(p)
    data.Units.LensUnits = z.SystemData.ZemaxSystemUnits.Millimeters
    data.RayAiming.RayAiming = getattr(z.SystemData.RayAimingMethod,ray_aiming_settings(p)['mode'])
    if 'aperture' not in skipped:
        data.Aperture.ApertureType = getattr(z.SystemData.ZemaxApertureType,APERTURES[p.system.aperture_type])
        if p.system.aperture_type != 'float_stop':
            data.Aperture.ApertureValue = p.system.aperture_value
    if 'wavelengths' not in skipped:
        waves = data.Wavelengths
        while waves.NumberOfWavelengths > 1:
            waves.RemoveWavelength(waves.NumberOfWavelengths)
        for i,w in enumerate(p.system.wavelengths,1):
            obj = waves.GetWavelength(1) if i==1 else waves.AddWavelength(w.value,w.weight)
            obj.Wavelength,obj.Weight = w.value,w.weight
        waves.GetWavelength(p.system.primary_wave).MakePrimary()
    if 'fields' not in skipped:
        fields = data.Fields
        fields.SetFieldType(getattr(z.SystemData.FieldType,FIELDS[p.system.field_type]))
        fields.Normalization = z.SystemData.FieldNormalizationType.Radial
        while fields.NumberOfFields > 1:
            fields.RemoveField(fields.NumberOfFields)
        for i,f in enumerate(p.system.fields,1):
            obj = fields.GetField(1) if i==1 else fields.AddField(f.x,f.y,f.weight)
            obj.X,obj.Y,obj.Weight = f.x,f.y,f.weight
        fields.ClearVignetting()
    catalogs = data.MaterialCatalogs
    # Load only the requested catalogs to avoid same-name glass resolving elsewhere.
    for catalog in list(catalogs.GetCatalogsInUse()):
        catalogs.RemoveCatalog(catalog)
    for name in sorted({d['catalog'] for d in decisions if d['mode']=='fixed'}):
        if not catalogs.AddCatalog(name):
            raise RuntimeError(f'OpticStudio 无法加载材料目录 {name}')
    lde = system.LDE
    while lde.NumberOfSurfaces < len(p.surfaces)+2:
        lde.InsertNewSurfaceAt(lde.NumberOfSurfaces-1)
    while lde.NumberOfSurfaces > len(p.surfaces)+2:
        lde.RemoveSurfaceAt(lde.NumberOfSurfaces-2)
    obj = lde.GetSurfaceAt(0)
    fixed(obj.ThicknessCell)
    obj.Thickness = float('inf') if p.system.object_distance=='Infinity' else p.system.object_distance
    obj.Material = ''
    for index,(spec,decision) in enumerate(zip(p.surfaces,decisions),1):
        row = lde.GetSurfaceAt(index)
        kind = getattr(z.Editors.LDE.SurfaceType, {'even_asphere':'EvenAspheric',
                       'odd_asphere':'ExtendedOddAsphere','standard':'Standard'}[spec.kind])
        if not row.ChangeType(row.GetSurfaceTypeSettings(kind)):
            raise RuntimeError(f'面 {spec.source_id} 无法设置面型')
        row.Comment = f'S{spec.source_id} | {spec.comment}'[:150]
        fixed(row.RadiusCell)
        fixed(row.ThicknessCell)
        fixed(row.ConicCell)
        row.Radius = float('inf') if spec.radius=='Infinity' else spec.radius
        row.Thickness = spec.thickness
        row.Conic = spec.conic if spec.conic is not None else 0
        if spec.semi_diameter is not None:
            fixed(row.SemiDiameterCell)
            row.SemiDiameter = spec.semi_diameter
        if spec.is_stop:
            row.IsStop = True
        if decision['mode']=='model':
            solve = row.MaterialCell.CreateSolveType(z.Editors.SolveType.MaterialModel)
            model = solve._S_MaterialModel
            model.IndexNd = decision['nd']
            model.AbbeVd = decision['vd']
            model.dPgF = decision['dpgf']
            model.VaryIndex = model.VaryAbbe = model.VarydPgF = False
            row.MaterialCell.SetSolveData(solve)
        else:
            fixed(row.MaterialCell)
            row.Material = decision['name'] if decision['mode']=='fixed' else ''
        if spec.kind in ('even_asphere','odd_asphere'):
            if spec.kind == 'odd_asphere':
                terms = row.GetSurfaceCell(z.Editors.LDE.SurfaceColumn.Par13)
                fixed(terms); terms.IntegerValue = 16
                norm = row.GetSurfaceCell(z.Editors.LDE.SurfaceColumn.Par14)
                fixed(norm); norm.DoubleValue = 1.0
                # In the normalized-mm system rho=r/1 mm, so the patent's
                # dimensional A[n] values are numerically unchanged.
            for order in asphere_orders(spec.kind):
                cell = coefficient_cell(row,z,spec.kind,order)
                fixed(cell)
                cell.DoubleValue = spec.coefficients.get(order,0.0)
    if p.system.image_semi_diameter is not None:
        image = lde.GetSurfaceAt(lde.NumberOfSurfaces-1)
        fixed(image.SemiDiameterCell)
        image.SemiDiameter = p.system.image_semi_diameter
    system.UpdateStatus()
    return {key:initial[key] for keys in skipped.values() for key in keys}


def canonical(p, decisions):
    result = {'system': {'units':'mm','object_distance':p.system.object_distance,
        'aperture_type':p.system.aperture_type, 'field_type':p.system.field_type,
        'fields':[f.model_dump() for f in p.system.fields], 'ray_aiming':ray_aiming_settings(p)['mode'],
        'wavelengths':[w.model_dump() for w in p.system.wavelengths], 'primary_wave':p.system.primary_wave}, 'surfaces':[]}
    if p.system.aperture_type!='float_stop':
        result['system']['aperture_value']=p.system.aperture_value
    for keys in skipped_parameters(p).values():
        for key in keys:
            result['system'].pop(key, None)
    if p.system.image_semi_diameter is not None:
        result['system'].update(image_semi_diameter=p.system.image_semi_diameter, image_semi_diameter_solve='Fixed')
    for index,(s,d) in enumerate(zip(p.surfaces,decisions),1):
        material = {'mode':d['mode'], 'solve':'MaterialModel' if d['mode']=='model' else 'Fixed'}
        if d['mode']=='model':
            material.update(nd=d['nd'],vd=d['vd'],dpgf=d['dpgf'],vary=[False,False,False])
        elif d['mode']=='fixed':
            material.update(name=d['name'].upper(),catalog=d['catalog'].upper())
        else:
            material['name']=''
        surface = {'index':index,'kind':s.kind,'is_stop':s.is_stop,'radius':s.radius,
                   'thickness':s.thickness,'conic':s.conic or 0,'material':material,
                   'radius_solve':'Fixed','thickness_solve':'Fixed','conic_solve':'Fixed'}
        if s.semi_diameter is not None:
            surface['semi_diameter']=s.semi_diameter
            surface['semi_diameter_solve']='Fixed'
        if s.kind in ('even_asphere','odd_asphere'):
            surface['coefficients']={str(n):s.coefficients.get(n,0.0) for n in asphere_orders(s.kind)}
            surface['coefficient_solves']={str(n):'Fixed' for n in asphere_orders(s.kind)}
            if s.kind == 'odd_asphere':
                surface.update(maximum_term=16,normalization_radius=1.0,maximum_term_solve='Fixed',normalization_radius_solve='Fixed')
        result['surfaces'].append(surface)
    return result


def _distance(v):
    return 'Infinity' if math.isinf(v) or v >= 1e19 else float(v)


def read_system_parameters(data):
    f,w = data.Fields,data.Wavelengths
    return {
        'aperture_type':next((k for k,v in APERTURES.items() if v==str(data.Aperture.ApertureType)),str(data.Aperture.ApertureType)),
        'aperture_value':data.Aperture.ApertureValue,
        'field_type':next((k for k,v in FIELDS.items() if v==str(f.GetFieldType())),str(f.GetFieldType())),
        'fields':[{'x':f.GetField(i).X,'y':f.GetField(i).Y,'weight':f.GetField(i).Weight} for i in range(1,f.NumberOfFields+1)],
        'wavelengths':[{'value':w.GetWavelength(i).Wavelength,'weight':w.GetWavelength(i).Weight} for i in range(1,w.NumberOfWavelengths+1)],
        'primary_wave':next((i for i in range(1,w.NumberOfWavelengths+1) if w.GetWavelength(i).IsPrimary),None)}


def snapshot(connection, p):
    system,z = connection.system,connection.api
    data,lde = system.SystemData,system.LDE
    result={'system':read_system_parameters(data),'surfaces':[]}
    result['system'].update(units='mm' if str(data.Units.LensUnits)=='Millimeters' else str(data.Units.LensUnits),
                            object_distance=_distance(lde.GetSurfaceAt(0).Thickness),ray_aiming=str(data.RayAiming.RayAiming))
    if p.system.aperture_type=='float_stop' and 'aperture' not in skipped_parameters(p):
        result['system'].pop('aperture_value',None)
    if p.system.image_semi_diameter is not None:
        image = lde.GetSurfaceAt(lde.NumberOfSurfaces-1)
        result['system'].update(image_semi_diameter=image.SemiDiameter,
                                image_semi_diameter_solve=str(image.SemiDiameterCell.GetSolveData().Type))
    for i in range(1,lde.NumberOfSurfaces-1):
        row=lde.GetSurfaceAt(i)
        solve=row.MaterialCell.GetSolveData()
        mat={'mode':'model' if str(solve.Type)=='MaterialModel' else ('air' if not row.Material else 'fixed'), 'solve':str(solve.Type)}
        if mat['mode']=='model':
            m=solve._S_MaterialModel
            mat.update(nd=m.IndexNd,vd=m.AbbeVd,dpgf=m.dPgF,vary=[m.VaryIndex,m.VaryAbbe,m.VarydPgF])
        elif mat['mode']=='fixed':
            mat.update(name=row.Material.upper(),catalog=Path(row.MaterialCatalog).stem.upper())
        else:
            mat['name']=''
        surface={'index':i,'kind':{'Standard':'standard','EvenAspheric':'even_asphere','ExtendedOddAsphere':'odd_asphere'}.get(str(row.Type),str(row.Type)),
                 'is_stop':row.IsStop,'radius':_distance(row.Radius),'thickness':row.Thickness,'conic':row.Conic,'material':mat,
                 'radius_solve':str(row.RadiusCell.GetSolveData().Type),'thickness_solve':str(row.ThicknessCell.GetSolveData().Type),
                 'conic_solve':str(row.ConicCell.GetSolveData().Type)}
        if i<=len(p.surfaces) and p.surfaces[i-1].semi_diameter is not None:
            surface.update(semi_diameter=row.SemiDiameter,semi_diameter_solve=str(row.SemiDiameterCell.GetSolveData().Type))
        if surface['kind'] in ('even_asphere','odd_asphere'):
            cells={str(n):coefficient_cell(row,z,surface['kind'],n) for n in asphere_orders(surface['kind'])}
            surface['coefficients']={k:v.DoubleValue for k,v in cells.items()}
            surface['coefficient_solves']={k:str(v.GetSolveData().Type) for k,v in cells.items()}
            if surface['kind'] == 'odd_asphere':
                terms = row.GetSurfaceCell(z.Editors.LDE.SurfaceColumn.Par13)
                norm = row.GetSurfaceCell(z.Editors.LDE.SurfaceColumn.Par14)
                surface.update(maximum_term=terms.IntegerValue,normalization_radius=norm.DoubleValue,
                    maximum_term_solve=str(terms.GetSolveData().Type),normalization_radius_solve=str(norm.GetSolveData().Type))
        result['surfaces'].append(surface)
    return result


def compare(expected, actual, path=''):
    diffs=[]
    if isinstance(expected,dict) and isinstance(actual,dict):
        for k in expected.keys() | actual.keys():
            if k not in expected or k not in actual:
                diffs.append({'path':f'{path}.{k}','expected':expected.get(k),'actual':actual.get(k)})
            else:
                diffs.extend(compare(expected[k],actual[k],f'{path}.{k}'))
    elif isinstance(expected,list) and isinstance(actual,list):
        if len(expected)!=len(actual):
            diffs.append({'path':path+'.length','expected':len(expected),'actual':len(actual)})
        for i,(e,a) in enumerate(zip(expected,actual)):
            diffs.extend(compare(e,a,f'{path}.{i}'))
    elif isinstance(expected,(int,float)) and not isinstance(expected,bool) and isinstance(actual,(int,float)) and not isinstance(actual,bool):
        tolerance=1e-22 if '.coefficients.' in path else 1e-12
        if not math.isclose(expected,actual,rel_tol=1e-10,abs_tol=tolerance):
            diffs.append({'path':path,'expected':expected,'actual':actual})
    elif expected!=actual:
        diffs.append({'path':path,'expected':expected,'actual':actual})
    return diffs


def optical_checks(connection, p):
    if skipped_parameters(p):
        return {'skipped':True,'reason':'口径、视场或波长未完整提供，未按专利条件进行光学检查','ray_trace_passed':None}
    system,z=connection.system,connection.api
    checks={'status':system.UpdateStatus(),'rays':[],'targets':{}}
    first=system.LDE.GetFirstOrderData(0.0,0.0,0.0,0.0,0.0)
    checks['first_order_raw']=list(first)
    efl=system.MFE.GetOperandValue(z.Editors.MFE.MeritOperandType.EFFL,p.system.primary_wave,0,0,0,0,0,0,0)
    checks['efl']=float(efl)
    checks['ttl']=sum(s.thickness for s in p.surfaces)
    for key in ('efl','ttl'):
        if key in p.system.targets:
            target=p.system.targets[key]
            checks['targets'][key]={'patent':target,'actual':checks[key],
                'relative_error':abs(checks[key]-target)/abs(target) if target else None,
                'note':'数值差异供核对，不能单独证明专利复现成功'}
    tool=system.Tools.OpenBatchRayTrace()
    try:
        max_radius=max((math.hypot(f.x,f.y) for f in p.system.fields),default=0) or 1
        count=len(p.system.fields)*len(p.system.wavelengths)*5
        rays=tool.CreateNormUnpol(count,z.Tools.RayTrace.RaysType.Real,system.LDE.NumberOfSurfaces-1)
        labels=[]
        for fi,f in enumerate(p.system.fields,1):
            for wave in range(1,len(p.system.wavelengths)+1):
                for px,py in [(0,0),(0,.9),(0,-.9),(.9,0),(-.9,0)]:
                    if not rays.AddRay(wave,f.x/max_radius,f.y/max_radius,px,py,getattr(z.Tools.RayTrace.OPDMode,'None')):
                        raise RuntimeError('无法添加光线')
                    labels.append({'field':fi,'wave':wave,'px':px,'py':py})
        if not tool.RunAndWaitForCompletion():
            raise RuntimeError('光线追迹未完成')
        rays.StartReadingResults()
        for label in labels:
            result=rays.ReadNextResult(0,0,0,*([0.0]*11))
            if not result[0]:
                raise RuntimeError('光线结果提前结束')
            checks['rays'].append({**label,'error':int(result[2]),'vignette':int(result[3]),'x':float(result[4]),'y':float(result[5])})
        checks['ray_trace_passed']=all(r['error']==0 and r['vignette']==0 for r in checks['rays'])
    finally:
        tool.Close()
    return checks


def export_prescription(p: Prescription, config: dict, output: Path, import_settings=None):
    glasses=read_catalogs(config['catalog_dirs'])
    original = p
    settings = import_settings or {}
    plan = prepare_import(p, glasses, settings.get('overrides'))
    report = plan.report
    if not report.ready:
        raise ValueError('校验未通过：'+ '; '.join(i.message for i in report.issues if i.severity=='error')[:1200])
    if plan.requires_confirmation and settings.get('confirmed') is not True:
        raise ValueError('请先确认导入提示，再继续导入 Zemax')
    p = plan.prescription
    import_record = dict(confirmed=settings.get('confirmed') is True, changes=plan.changes,
        skipped_parameters=plan.skipped,
        assumptions=original.assumptions, source_review_complete=original.review_complete,
        material_policy='直接输入给定折射率、阿贝数或精确材料牌号；不检查或转换材料谱线定义',
        ray_aiming=ray_aiming_settings(p),
        has_provisional_settings=bool(plan.skipped or plan.changes or original.assumptions or not original.review_complete))
    output.mkdir(parents=True,exist_ok=False)
    (output/'original.json').write_text(original.model_dump_json(indent=2),encoding='utf-8')
    (output/'import_settings.json').write_text(json.dumps(import_record,ensure_ascii=False,indent=2),encoding='utf-8')
    (output/'prescription.json').write_text(p.model_dump_json(indent=2),encoding='utf-8')
    (output/'validation.json').write_text(report.model_dump_json(indent=2),encoding='utf-8')
    q=normalized_mm(p)
    expected=canonical(q,report.material_decisions)
    with ZemaxConnection(config['zemax_install']) as connection:
        retained=build_system(connection,q,report.material_decisions)
        expected['system'].update(retained)
        import_record['zemax_initial_settings_retained']=retained
        (output/'import_settings.json').write_text(json.dumps(import_record,ensure_ascii=False,indent=2),encoding='utf-8')
        target=(output/'lens.zmx').resolve()
        connection.system.SaveAs(str(target))
        if not target.is_file():
            raise RuntimeError('Zemax 没有生成预期镜头文件')
        if not connection.system.LoadFile(str(target),False):
            raise RuntimeError('保存后的镜头文件无法重新打开')
        actual=snapshot(connection,q)
        diffs=compare(expected,actual)
        result={'write_verified':not diffs,'diffs':diffs,'zemax_version':str(connection.app.OpticStudioVersion),
                'lens_file':str(target),'expected':expected,'actual':actual,'import_settings':import_record,
                'surface_mapping':{s.source_id:i for i,s in enumerate(q.surfaces,1)}}
        if not diffs:
            try:
                result['optical_checks']=optical_checks(connection,q)
            except Exception as exc:
                result['optical_checks']={'error':str(exc),'ray_trace_passed':False}
        result['status']='verified' if not diffs else 'readback_mismatch'
        (output/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
        return result
