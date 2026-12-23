"""PDF pages to PNG, for checking by eye: python pdfpages.py file.pdf out_dir [dpi]"""
import sys
from pathlib import Path

import pypdfium2 as pdfium

src, out = Path(sys.argv[1]), Path(sys.argv[2])
dpi = int(sys.argv[3]) if len(sys.argv) > 3 else 80
out.mkdir(parents=True, exist_ok=True)
for old in out.glob(f'{src.stem}_p*.png'):
    old.unlink()
pdf = pdfium.PdfDocument(str(src))
for i in range(len(pdf)):
    pdf[i].render(scale=dpi / 72).to_pil().save(out / f'{src.stem}_p{i+1:02d}.png')
print(f'{src.name}: {len(pdf)} page(s) -> {out}')
