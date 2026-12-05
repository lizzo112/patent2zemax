"""Read only the NM header of AGF catalogs; never pick a nearest glass."""
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Glass:
    name: str
    catalog: str
    nd: float
    vd: float
    path: str


def read_catalogs(directories: list[str]) -> list[Glass]:
    result = []
    seen = set()
    for folder in directories:
        directory = Path(folder)
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob('*')):
            if path.suffix.lower() != '.agf':
                continue
            data = path.read_bytes()
            text = data.decode('utf-16' if data[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8-sig', errors='replace')
            for line in text.splitlines():
                parts = line.split()
                if len(parts) < 6 or parts[0] != 'NM':
                    continue
                try:
                    glass = Glass(parts[1], path.stem, float(parts[4]), float(parts[5]), str(path))
                except ValueError:
                    continue
                key = (glass.catalog.upper(), glass.name.upper())
                if key not in seen:
                    result.append(glass)
                    seen.add(key)
    return result


def decide(material, glasses: list[Glass]):
    data = material.model_dump()
    if material.mode == 'air':
        if material.name or material.nd is not None or material.vd is not None:
            return dict(mode='unresolved',reason='空气与玻璃牌号/nd/Vd 同时存在，请清除互相矛盾的材料信息')
        return dict(mode='air', reason='明确为空气', **{'catalog': None, 'name': ''})
    if material.mode == 'unresolved':
        return dict(mode='unresolved', reason='材料信息待补充')
    if material.mode == 'model' or (material.mode == 'auto' and not material.name):
        if material.nd is None or material.vd is None:
            return dict(mode='unresolved', reason='Model 需要折射率和阿贝数')
        return dict(mode='model', nd=material.nd, vd=material.vd,
                    dpgf=0 if material.dpgf is None else material.dpgf,
                    reason='直接输入给定折射率和阿贝数；未给 dPgF 时采用 0；三个 Vary 均关闭')
    if not material.name:
        return dict(mode='unresolved', reason='Fixed 需要明确材料牌号')
    aliases = {'硅':'SILICON','锗':'GERMANIUM','硒化锌':'ZNSE'}
    name = aliases.get(material.name.strip(), material.name).upper()
    matches = [g for g in glasses if g.name.upper() == name
               and (not material.catalog or g.catalog.upper() == material.catalog.upper())]
    if len(matches) != 1:
        choices = '、'.join(sorted({g.catalog for g in matches}))
        return dict(mode='unresolved', reason=f'材料 {material.name}（{name}）匹配得到 {len(matches)} 项，请指定有效目录'+(f'：{choices}' if choices else ''))
    glass = matches[0]
    # Conservative tolerances accommodate common patent rounding; conflicts block export.
    if ((material.nd is not None and abs(material.nd-glass.nd) > 0.00051)
            or (material.vd is not None and abs(material.vd-glass.vd) > 0.051)):
        return dict(mode='unresolved', reason='牌号与 nd/Vd 不一致，请核对原文精度或明确改用 Model')
    return dict(mode='fixed', **asdict(glass), reason='目录和牌号精确匹配，使用 Fixed')
