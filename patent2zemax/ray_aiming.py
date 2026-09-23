"""User policy: enable real ray aiming for full angular fields above 60 degrees."""
import math


def ray_aiming_settings(p):
    sys = p.system
    candidates = []
    full = sys.targets.get('full_fov')
    if full is not None and full > 0:
        candidates.append((full,'原文或人工填写的全视场角'))
    half = sys.targets.get('half_fov')
    if half is not None and half > 0:
        candidates.append((half*2,'半视场角 × 2'))
    if sys.field_type == 'angle' and sys.fields:
        # Zemax X/Y angles specify slopes in the XZ/YZ planes.
        angles = [max(abs(f.x),abs(f.y)) if not f.x or not f.y else
                  math.degrees(math.atan(math.hypot(math.tan(math.radians(f.x)),
                  math.tan(math.radians(f.y))))) for f in sys.fields
                  if abs(f.x)<90 and abs(f.y)<90]
        if angles:
            candidates.append((2*max(angles),'角度视场的最大离轴角 × 2'))
    if candidates:
        angle, basis = max(candidates, key=lambda item:item[0])
        enabled = angle > 60
        reason = f'{basis} = {angle:g}°，'+('大于 60°，开启实际光线瞄准' if enabled else '不大于 60°，不自动开启光线瞄准')
    else:
        angle, enabled = None, False
        reason = '没有明确角度数据，未根据像高或不明全角/半角的 FOV 推算；不自动开启光线瞄准'
    return dict(mode='Real' if enabled else 'Off',full_fov=angle,reason=reason)
