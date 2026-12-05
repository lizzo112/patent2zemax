"""Surface labels shared by PDF text, scanned tables and prescription parsing."""
import re

from .models import normalize_text


STOP = r'(?:STOP|STO|光阑|光闌)'
NUMBERED = r'[SR]?\d+[*#]?'
COMBINED = rf'(?:{STOP}\s*/\s*{NUMBERED}|{NUMBERED}\s*/\s*{STOP}|{STOP}\s*\(\s*{NUMBERED}\s*\)|{NUMBERED}\s*\(\s*{STOP}\s*\))[*#]?'
LABEL = rf'(?:{COMBINED}|{NUMBERED}|{STOP}|IMG|像面)'
TEXT_ROW = re.compile(rf'^({LABEL})\s+(.+)$', re.I)


def combined_stop(label):
    return re.fullmatch(COMBINED, normalize_text(label), re.I)
