"""Render the drawing set: SVG and 2x PNG per sheet plus one combined 17 x 11 PDF, then check layout.

    D:\\ScoreBug\\.venv\\Scripts\\python.exe tools\\portfolio\\render.py

Uses the installed Microsoft Edge (no browser download). Fonts are embedded from node_modules.
Exit code 1 if a layout check fails.
"""
import base64
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from lib import CFG
from sheets_flow import FLOW
from sheets_hl import HL
from sheets_sys import SYS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEST = ROOT / 'Deliverables' / '02_System_Drawings'
OUT = HERE / 'out'
FONTS = [('Barlow Condensed', 'barlow-condensed', (600, 700), ('normal',)),
         ('Inter', 'inter', (400, 600, 700), ('normal', 'italic')),
         ('IBM Plex Mono', 'ibm-plex-mono', (400, 700), ('normal',))]


def font_css():
    css = []
    for family, pkg, weights, styles in FONTS:
        for w in weights:
            for st in styles:
                if st == 'italic' and w != 400:
                    continue
                f = HERE / 'node_modules' / '@fontsource' / pkg / 'files' / f'{pkg}-latin-{w}-{st}.woff2'
                b = base64.b64encode(f.read_bytes()).decode()
                css.append(f"@font-face{{font-family:'{family}';font-weight:{w};font-style:{st};"
                           f"src:url(data:font/woff2;base64,{b}) format('woff2')}}")
    return ''.join(css)


# Layout checks, run inside the page. Each sheet is checked on its own.
CHECK = r"""
() => [...document.querySelectorAll('.pg > svg')].map((svg, n) => {
  const bad = [];
  const o = svg.getBoundingClientRect();
  const bb = e => { const r = e.getBoundingClientRect(); return {x: r.left - o.left, y: r.top - o.top, w: r.width, h: r.height}; };
  // text boxes, with the line-height padding trimmed to roughly the glyphs
  const texts = [...svg.querySelectorAll('text')].filter(t => t.textContent.trim()).map(t => {
    const r = bb(t), trim = r.h * 0.18;
    return {s: t.textContent.trim(), x: r.x, y: r.y + trim, w: r.w, h: r.h - 2 * trim, ax: +t.getAttribute('x'), ay: +t.getAttribute('y')};
  });
  const nodes = [...svg.querySelectorAll('.node')].map(e => ({e, r: bb(e), d: e.dataset.d ? e.dataset.d.split(',').map(Number) : null}));
  const inside = (n, x, y, m) => {
    if (n.d) { const [cx, cy, w, h] = n.d; return Math.abs(x - cx) / (w / 2 - m) + Math.abs(y - cy) / (h / 2 - m) <= 1; }
    return x > n.r.x + m && x < n.r.x + n.r.w - m && y > n.r.y + m && y < n.r.y + n.r.h - m;
  };
  for (const t of texts) {
    if (t.x < 22 || t.x + t.w > 1678 || t.y < 22 || t.y + t.h > 1078) bad.push(`off sheet: ${t.s}`);
    for (const nd of nodes) {
      // a label belongs to a shape if its middle is inside it; it must then fit inside
      if (!inside(nd, t.x + t.w / 2, t.y + t.h / 2, 0)) continue;
      const pts = [[t.x, t.y + t.h / 2], [t.x + t.w, t.y + t.h / 2], [t.x + t.w / 2, t.y], [t.x + t.w / 2, t.y + t.h]];
      if (!nd.d) pts.push([t.x, t.y], [t.x + t.w, t.y + t.h]);
      if (pts.some(p => !inside(nd, p[0], p[1], nd.d ? 0 : 2))) bad.push(`spills out of shape: ${t.s}`);
    }
  }
  for (let i = 0; i < texts.length; i++) for (let j = i + 1; j < texts.length; j++) {
    const a = texts[i], b = texts[j];
    const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
    if (w > 1 && h > 1) bad.push(`text overlap: "${a.s}" / "${b.s}"`);
  }
  for (const p of svg.querySelectorAll('path.conn')) {
    const len = p.getTotalLength(), hitT = new Set(), hitN = new Set();
    for (let d = 0; d <= len; d += 2) {
      const q = p.getPointAtLength(d);
      for (const t of texts) if (q.x > t.x - 2 && q.x < t.x + t.w + 2 && q.y > t.y - 1 && q.y < t.y + t.h + 1) hitT.add(t.s);
      for (const nd of nodes) if (inside(nd, q.x, q.y, 3)) hitN.add(`${Math.round(nd.r.x)},${Math.round(nd.r.y)}`);
    }
    const at = p.getAttribute('d');
    hitT.forEach(s => bad.push(`line across text "${s}" (${at})`));
    hitN.forEach(s => bad.push(`line through shape at ${s} (${at})`));
  }
  return {sheet: n + 1, bad};
})
"""


def main():
    sheets = sorted(HL + SYS + FLOW, key=lambda s: s.num)
    css = font_css()
    n = len(sheets)
    (DEST / 'png').mkdir(parents=True, exist_ok=True)
    (DEST / 'svg').mkdir(parents=True, exist_ok=True)
    OUT.mkdir(exist_ok=True)
    names = [f'{s.number()}_{s.name}' for s in sheets]
    for s, nm in zip(sheets, names):
        (DEST / 'svg' / f'{nm}.svg').write_text(s.svg(n, css), encoding='utf-8')
    pages = ''.join(f'<div class="pg">{s.svg(n)}</div>' for s in sheets)
    html = (f"<!doctype html><html><head><meta charset='utf-8'><style>{css} @page{{size:17in 11in;margin:0}} body{{margin:0}}"
            f" .pg{{width:1700px;height:1100px;overflow:hidden;break-after:page}} .pg svg{{display:block}}</style></head><body>{pages}</body></html>")
    (OUT / 'all.html').write_text(html, encoding='utf-8')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge')
        page = browser.new_page(viewport={'width': 1700, 'height': 1100}, device_scale_factor=2)
        page.goto((OUT / 'all.html').as_uri())
        page.evaluate('document.fonts.ready.then(() => true)')
        page.wait_for_timeout(400)
        results = page.evaluate(CHECK)
        for i, nm in enumerate(names):
            page.locator('.pg').nth(i).screenshot(path=str(DEST / 'png' / f'{nm}.png'))
        # 1700 px sheet onto 17 in (1632 px) paper
        page.add_style_tag(content='.pg{zoom:0.96}')
        page.pdf(path=str(DEST / f"{CFG['product']}_System_Drawings.pdf"), width='17in', height='11in',
                 print_background=True, prefer_css_page_size=True)
        browser.close()
    total = 0
    for r, nm in zip(results, names):
        total += len(r['bad'])
        print(f"{nm}: {'ok' if not r['bad'] else str(len(r['bad'])) + ' problem(s)'}")
        for b in r['bad']:
            print('   ', b)
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(DEST / f"{CFG['product']}_System_Drawings.pdf"))
    w, h = pdf[0].get_size()
    print(f'PDF: {len(pdf)} pages, {w/72:.2f} x {h/72:.2f} in')
    ok = len(pdf) == n and not total
    pdf.close()
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
