"""Development helper: inspect local patent text and table geometry."""
import json
from pathlib import Path
import pdfplumber

out = Path('tmp/inspection')
out.mkdir(parents=True, exist_ok=True)
for name in ['CN112859299A.pdf', 'CN217606168U.pdf', 'US7423819.pdf', 'US20130063829A1.pdf']:
    path = next(Path('专利').rglob(name))
    with pdfplumber.open(path) as doc:
        pages = []
        for i, page in enumerate(doc.pages):
            pages.append({'page': i + 1, 'text': page.extract_text(x_tolerance=2) or '',
                          'tables': page.extract_tables()})
        (out / f'{path.stem}.json').write_text(json.dumps(pages, ensure_ascii=False, indent=2), encoding='utf-8')
        (out / f'{path.stem}.txt').write_text('\n\n'.join(f'PAGE {p["page"]}\n{p["text"]}' for p in pages), encoding='utf-8')
        if name == 'CN112859299A.pdf':
            doc.pages[7].to_image(resolution=110).save(out / 'cn-page8.png')
print('Inspection files written to tmp/inspection')
