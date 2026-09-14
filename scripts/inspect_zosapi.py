from pathlib import Path
import clr
import System
root = Path(r'D:\Program Files\ANSYS Inc\v251\Zemax OpticStudio')
clr.AddReference(str(root / 'ZOSAPI_Interfaces.dll'))
assembly = System.Reflection.Assembly.LoadFrom(str(root / 'ZOSAPI_Interfaces.dll'))
names = ['ISolveMaterialModel','ILDERow','IWavelengths','IFields','ISDMaterialCatalogData','IEditorCell','ISystemData','ISDUnitsData','IZOSAPI_Application','IOpticalSystem','ISingleRayNormUnpol','IBatchRayTrace','IARayTrace']
for t in assembly.GetTypes():
    if t.Name in names:
        print(t.FullName)
        print('PROPERTIES', ', '.join(p.Name for p in t.GetProperties()))
        print('METHODS', ', '.join(str(m) for m in t.GetMethods() if not m.Name.startswith(('get_', 'set_'))))
