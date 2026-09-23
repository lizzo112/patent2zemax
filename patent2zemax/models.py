from __future__ import annotations

import math
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def normalize_text(value: str) -> str:
    return unicodedata.normalize('NFKC', value).translate(str.maketrans({
        '−': '-', '–': '-', '—': '-', '‑': '-', '‐': '-', '‒': '-', '﹣': '-', '∞': 'Infinity',
    })).strip()


def number(value, *, infinity=False):
    """Strict numeric parsing. Never guess O/0, S/5 or drop an unknown suffix."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError('布尔值不是光学参数')
    s = normalize_text(str(value)).replace(' ', '')
    if s.lower() in ('inf', 'inf.', '+inf', 'infinity', '+infinity', '无限', '无穷大', '无穷远'):
        if infinity:
            return 'Infinity'
        raise ValueError('此字段不允许无穷大')
    if s in ('', '-', '--'):
        return None
    s = re.sub(r'[×x*]10\^?([+-]?\d+)$', r'E\1', s)
    if not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eEdD][+-]?\d+)?', s):
        raise ValueError(f'无法无歧义地解析数值: {value}')
    result = float(re.sub('[dD]', 'E', s))
    if not math.isfinite(result):
        raise ValueError('数值溢出或非有限数')
    return result


class Model(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class Source(Model):
    page: int | None = None
    bbox: list[float] | None = None
    raw: str = ''
    origin: Literal['pdf_text', 'ocr', 'manual', 'assumption', 'derived'] = 'manual'


class Material(Model):
    mode: Literal['auto', 'air', 'fixed', 'model', 'unresolved'] = 'unresolved'
    name: str | None = None
    catalog: str | None = None
    nd: float | None = None
    vd: float | None = None
    basis: Literal['d', 'e', 'unknown'] = 'unknown'
    dpgf: float | None = None

    @field_validator('nd', 'vd', 'dpgf', mode='before')
    @classmethod
    def numeric(cls, v):
        return number(v)


class Surface(Model):
    source_id: str
    kind: Literal['standard', 'even_asphere', 'odd_asphere', 'unknown'] = 'unknown'
    is_stop: bool = False
    radius: float | Literal['Infinity'] | None = None
    thickness: float | None = None
    semi_diameter: float | None = None
    conic: float | None = None
    coefficients: dict[int, float] = Field(default_factory=dict)
    # Exact powers supported by the patent formula, not inferred from column position.
    expected_orders: list[int] = Field(default_factory=list)
    formula: Literal['even_sag', 'odd_sag', 'unknown'] = 'unknown'
    material: Material = Field(default_factory=Material)
    sources: dict[str, Source] = Field(default_factory=dict)

    comment: str = ''

    @field_validator('radius', mode='before')
    @classmethod
    def parse_radius(cls, v):
        return number(v, infinity=True)

    @field_validator('thickness', 'semi_diameter', 'conic', mode='before')
    @classmethod
    def numeric(cls, v):
        return number(v)


class Wavelength(Model):
    value: float
    weight: float = 1


class FieldPoint(Model):
    x: float = 0
    y: float = 0
    weight: float = 1


class SystemSpec(Model):
    units: Literal['mm', 'cm', 'm', 'inch'] | None = None
    object_distance: float | Literal['Infinity'] | None = None
    aperture_type: Literal['epd', 'image_fno', 'object_na', 'float_stop'] | None = None
    aperture_value: float | None = None
    field_type: Literal['angle', 'image_height', 'object_height'] | None = None
    fields: list[FieldPoint] = Field(default_factory=list)
    wavelengths: list[Wavelength] = Field(default_factory=list)
    primary_wave: int = 1
    image_semi_diameter: float | None = None
    targets: dict[str, float] = Field(default_factory=dict)
    sources: dict[str, Source] = Field(default_factory=dict)
    parameter_status: dict[str, str] = Field(default_factory=dict)

    @field_validator('object_distance', mode='before')
    @classmethod
    def distance(cls, v):
        return number(v, infinity=True)


class Prescription(Model):
    schema_version: Literal['1.0'] = '1.0'
    title: str = '未命名处方'
    document_id: str = ''
    embodiment: str = ''
    language: str = 'unknown'
    system: SystemSpec = Field(default_factory=SystemSpec)
    surfaces: list[Surface] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    source_conflicts: list[str] = Field(default_factory=list)
    # Human review is required for the rule/OCR draft, not presented as confidence.
    review_complete: bool = False
    assumptions: list[str] = Field(default_factory=list)
    assumptions_accepted: bool = False


class Issue(Model):
    severity: Literal['error', 'warning', 'info']
    code: str
    path: str
    message: str


class ValidationReport(Model):
    ready: bool
    issues: list[Issue]
    material_decisions: list[dict]
    summary: dict = Field(default_factory=dict)
