"""Tiny SVG drawing kit for the ScoreBug drawing set (17 x 11 sheet, 1700 x 1100 units).

Adapted from the Parkmark kit. Date, revision and build label come from config.json.
Shapes are tagged class="node" and connectors class="conn" so render.py can check
the layout (text outside its shape, lines across text, lines through shapes).
"""
import json
from html import escape as E
from pathlib import Path

CFG = json.loads((Path(__file__).with_name('config.json')).read_text(encoding='utf-8'))

W, H = 1700, 1100
# ScoreBug's own colours, shared with the Word kit through config.json. Each has one meaning:
# blue ScoreBug's own work, purple outside services, gold decisions and highlights, orange risks and
# warnings, teal what is stored, red start and end, grey side paths, green Yes.
COL = {k: '#' + v for k, v in CFG['colors'].items() if isinstance(v, str)}
FILL = {k: ('#' + v[0], '#' + v[1]) for k, v in CFG['colors'].items() if isinstance(v, list)}
INK, SOFT, LINE = COL['ink'], COL['soft'], COL['line']
PANEL, RED, RED_TEXT = COL['panel'], COL['red'], COL['redText']
DISPLAY = "'Barlow Condensed', 'Arial Narrow', Arial, sans-serif"


class Sheet:
    def __init__(self, num, name, title, subtitle):
        self.num, self.name, self.title, self.subtitle = num, name, title, subtitle
        self.el = []

    # ---- primitives ----
    def text(self, x, y, s, size=14, weight=400, color=INK, anchor='start', italic=False, family='Inter'):
        st = ' font-style="italic"' if italic else ''
        self.el.append(f'<text xml:space="preserve" x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}" font-family="\'{family}\', Arial, sans-serif"{st}>{E(s)}</text>')

    def box(self, x, y, w, h, title=None, lines=(), kind='box', size=13, tsize=15, r=8, center=False):
        f, s = FILL[kind]
        sw = 2 if kind in ('core', 'warn', 'store') else 1.4
        self.el.append(f'<rect class="node" x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{f}" stroke="{s}" stroke-width="{sw}"/>')
        cx = x + w / 2
        ty = y + 24
        if title:
            self.text(cx if center else x + 14, ty, title, tsize, 700, anchor='middle' if center else 'start')
            ty += 6
        for ln in lines:
            ty += size + 6
            mono = ln.startswith('`')
            self.text(cx if center else x + 14, ty, ln.strip('`'), size, 400, SOFT,
                      anchor='middle' if center else 'start', family='IBM Plex Mono' if mono else 'Inter')

    def step(self, cx, y, w, lines, kind='core', size=13.5, h=None):
        """Flow-chart process box centred on cx, text centred both ways."""
        f, s = FILL[kind]
        h = h or 22 + 19 * len(lines)
        self.el.append(f'<rect class="node" x="{cx - w/2}" y="{y}" width="{w}" height="{h}" rx="6" fill="{f}" stroke="{s}" stroke-width="1.8"/>')
        top = y + h / 2 - 19 * (len(lines) - 1) / 2 + size * .36
        for i, ln in enumerate(lines):
            self.text(cx, round(top + i * 19, 1), ln, size, 600 if i == 0 else 400, INK if i == 0 else SOFT, anchor='middle')

    def term(self, cx, y, w, label, h=36):
        """Flow-chart start or end (rounded pill)."""
        self.el.append(f'<rect class="node" x="{cx - w/2}" y="{y}" width="{w}" height="{h}" rx="{h/2}" fill="{RED}" stroke="{RED}" stroke-width="2"/>')
        self.text(cx, y + h / 2 + 5, label, 14, 700, '#FFFFFF', anchor='middle')

    def diamond(self, cx, cy, w, h, lines):
        f, s = FILL['decision']
        self.el.append(f'<path class="node diamond" data-d="{cx},{cy},{w},{h}" d="M{cx} {cy-h/2} L{cx+w/2} {cy} L{cx} {cy+h/2} L{cx-w/2} {cy} Z" fill="{f}" stroke="{s}" stroke-width="2"/>')
        n = len(lines)
        for i, l in enumerate(lines):
            self.text(cx, cy + 5 + (i - (n - 1) / 2) * 17, l, 13, 600, anchor='middle')

    def yn(self, x, y, label, anchor='start'):
        self.text(x, y, label, 13, 700, COL['green'] if label.startswith('Yes') else RED_TEXT, anchor=anchor)

    def cyl(self, x, y, w, h, title, lines=(), size=12.5):
        f, s = FILL['store']; e = 12
        self.el.append(f'<path class="node" d="M{x} {y+e} a{w/2} {e} 0 0 1 {w} 0 v{h-2*e} a{w/2} {e} 0 0 1 {-w} 0 z" fill="{f}" stroke="{s}" stroke-width="2"/>')
        self.el.append(f'<path d="M{x} {y+e} a{w/2} {e} 0 0 0 {w} 0" fill="none" stroke="{s}" stroke-width="2"/>')
        if title:
            self.text(x + w / 2, y + e + 30, title, 14, 700, anchor='middle')
        ty = y + e + 34
        for ln in lines:
            ty += size + 6
            self.text(x + w / 2, ty, ln.strip('`'), size, 400, SOFT, anchor='middle', family='IBM Plex Mono' if ln.startswith('`') else 'Inter')

    def actor(self, x, y, label, sub=None):
        self.el.append(f'<circle cx="{x}" cy="{y}" r="11" fill="none" stroke="{PANEL}" stroke-width="2"/>')
        self.el.append(f'<path d="M{x} {y+11} v26 M{x-16} {y+20} h32 M{x} {y+37} l-13 20 M{x} {y+37} l13 20" stroke="{PANEL}" stroke-width="2" fill="none"/>')
        self.text(x, y + 76, label, 14, 700, anchor='middle')
        if sub:
            self.text(x, y + 93, sub, 12, 400, SOFT, anchor='middle')

    def arrow(self, pts, dash=False, head=True, color=LINE, width=1.7):
        d = 'M' + ' L'.join(f'{a} {b}' for a, b in pts)
        da = ' stroke-dasharray="7 5"' if dash else ''
        me = ' marker-end="url(#ah)"' if head else ''
        self.el.append(f'<path class="conn" d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{da}{me}/>')

    def line(self, pts, color=COL['rule']):
        """Divider; not a connector."""
        d = "M" + " L".join(f"{a} {b}" for a, b in pts)
        self.el.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.2"/>')

    def note(self, x, y, s, anchor='start', size=12.5):
        """Italic label beside a line."""
        for i, part in enumerate(s.split('|')):
            self.text(x, y + i * (size + 4), part, size, 400, SOFT, anchor=anchor, italic=True)

    def head(self, x, y, s, size=13, anchor='start'):
        self.text(x, y, s, size, 700, RED_TEXT, anchor=anchor, family='IBM Plex Mono')

    def zone(self, x, y, w, h, label, color=FILL['box'][1]):
        self.el.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="none" stroke="{color}" stroke-width="1.5" stroke-dasharray="8 5"/>')
        self.el.append(f'<rect x="{x+14}" y="{y-11}" width="{len(label)*7.3+16}" height="22" fill="#FFFFFF"/>')
        self.head(x + 22, y + 5, label, 12)

    def badge(self, x, y, n, color=RED):
        self.el.append(f'<circle cx="{x}" cy="{y}" r="12" fill="{color}"/>')
        self.text(x, y + 5, str(n), 13, 700, '#FFFFFF', anchor='middle')

    def table(self, x, y, w, name, cols, note=None, kind='core', rowh=21):
        """Data structure table: cols = (key, name, type)."""
        _, st = FILL[kind]
        h = 32 + rowh * len(cols) + (22 if note else 0) + 6
        self.el.append(f'<rect class="node" x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#FFFFFF" stroke="{st}" stroke-width="2"/>')
        self.el.append(f'<path d="M{x} {y+6} a6 6 0 0 1 6 -6 h{w-12} a6 6 0 0 1 6 6 v26 h{-w} z" fill="{st}"/>')
        self.text(x + 12, y + 22, name, 14.5, 700, '#FFFFFF', family='IBM Plex Mono')
        yy = y + 32
        for key, col, typ in cols:
            yy += rowh
            if key:
                self.text(x + 8, yy - 6, key, 10, 700, RED_TEXT, family='IBM Plex Mono')
            self.text(x + 34, yy - 6, col, 12.5, 600 if key else 400, INK, family='IBM Plex Mono')
            self.text(x + w - 8, yy - 6, typ, 11.5, 400, SOFT, anchor='end', family='IBM Plex Mono')
            self.el.append(f'<path d="M{x} {yy} h{w}" stroke="{COL["grid"]}" stroke-width="1"/>')
        if note:
            self.text(x + 10, yy + 18, note, 11.5, 400, SOFT, italic=True)
        return h

    def legend(self, x, y, items):
        self.head(x, y, 'LEGEND', 12)
        yy = y + 14
        for kind, label in items:
            if kind in ('arrow', 'dash'):
                self.arrow([(x, yy + 9), (x + 34, yy + 9)], dash=kind == 'dash')
            elif kind == 'diamond':
                f, s = FILL['decision']
                self.el.append(f'<path d="M{x+17} {yy} L{x+34} {yy+9} L{x+17} {yy+18} L{x} {yy+9} Z" fill="{f}" stroke="{s}" stroke-width="1.6"/>')
            elif kind == 'term':
                self.el.append(f'<rect x="{x}" y="{yy}" width="34" height="18" rx="9" fill="{RED}"/>')
            else:
                f, s = FILL[kind]
                self.el.append(f'<rect x="{x}" y="{yy}" width="34" height="18" rx="4" fill="{f}" stroke="{s}" stroke-width="1.6"/>')
            self.text(x + 46, yy + 13, label, 12.5, 400, SOFT)
            yy += 26

    def notes(self, items, x=64, y=950):
        """Numbered notes, bottom left. '|' starts a continuation line."""
        if CFG.get('draft'):
            items = list(items) + ['Draft: drawn from the design specification (Rev A); to be checked against the finished code.']
        self.head(x, y, 'NOTES', 12)
        yy = y + 6
        for i, it in enumerate(items, 1):
            for j, p in enumerate(it.split('|')):
                yy += 17
                self.text(x, yy, (f'{i}. ' if j == 0 else '    ') + p, 12.5, 400, SOFT)
            yy += 1

    # ---- sheet ----
    def number(self):
        return f"{CFG['code']}-SYS-{self.num:03d}"

    def svg(self, total, font_css=''):
        z = []
        z.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#FFFFFF"/>')
        z.append(f'<rect x="20" y="20" width="{W-40}" height="{H-40}" fill="none" stroke="{INK}" stroke-width="2.5"/>')
        z.append(f'<rect x="40" y="40" width="{W-80}" height="{H-80}" fill="none" stroke="{INK}" stroke-width="1"/>')
        mono = "font-family=\"'IBM Plex Mono', monospace\""
        for i in range(8):
            x = 40 + (W - 80) * (i + .5) / 8
            for yy in (34, H - 26):
                z.append(f'<text x="{x}" y="{yy}" font-size="11" text-anchor="middle" fill="{SOFT}" {mono}>{8-i}</text>')
            if i < 7:
                xx = 40 + (W - 80) * (i + 1) / 8
                z.append(f'<path d="M{xx} 20 v20 M{xx} {H-40} v20" stroke="{INK}" stroke-width="1"/>')
        for i in range(6):
            y = 40 + (H - 80) * (i + .5) / 6
            for xx in (30, W - 30):
                z.append(f'<text x="{xx}" y="{y+4}" font-size="11" text-anchor="middle" fill="{SOFT}" {mono}>{"FEDCBA"[i]}</text>')
            if i < 5:
                yy = 40 + (H - 80) * (i + 1) / 6
                z.append(f'<path d="M20 {yy} h20 M{W-40} {yy} h20" stroke="{INK}" stroke-width="1"/>')
        # heading
        z.append(f'<text x="64" y="84" font-size="28" font-weight="700" fill="{INK}" font-family="{DISPLAY}" letter-spacing=".5">{E(self.title.upper())}</text>')
        z.append(f'<text x="64" y="107" font-size="14" fill="{SOFT}" font-family="Inter, Arial, sans-serif">{E(self.subtitle)}</text>')
        z.append(f'<path d="M64 120 H1636" stroke="{RED}" stroke-width="2"/>')
        # title block
        tx, ty, tw, th = 1076, 924, 584, 136
        z.append(f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" fill="#FFFFFF" stroke="{INK}" stroke-width="1.5"/>')
        z.append(f'<rect x="{tx}" y="{ty}" width="150" height="{th}" fill="{PANEL}"/>')
        z.append(logo(tx + 45, ty + 18))
        z.append(f'<text x="{tx+75}" y="{ty+103}" font-size="22" font-weight="700" fill="#FFFFFF" text-anchor="middle" font-family="{DISPLAY}" letter-spacing="2">{CFG["product"].upper()}</text>')
        z.append(f'<text x="{tx+75}" y="{ty+121}" font-size="10" fill="{COL["onDark"]}" text-anchor="middle" {mono}>SYSTEM DRAWINGS</text>')
        gx = tx + 150
        cells = [('DWG NO.', self.number()), ('REV', CFG['rev']), ('SHEET', f'{self.num} OF {total}'), ('DATE', CFG['date']),
                 ('DRAWN', 'Claude (AI)'), ('APPROVED', CFG['approved']), ('BUILD', CFG['build']), ('CREDIT', 'AI coworker')]
        cw = tw - 150
        z.append(f'<path d="M{gx} {ty+48} H{tx+tw} M{gx} {ty+92} H{tx+tw}" stroke="{INK}" stroke-width="1"/>')
        z.append(f'<text x="{gx+10}" y="{ty+15}" font-size="9" fill="{SOFT}" {mono}>TITLE</text>')
        z.append(f'<text x="{gx+10}" y="{ty+38}" font-size="17" font-weight="700" fill="{INK}" font-family="Inter, Arial, sans-serif">{E(self.title)}</text>')
        for k, (lab, val) in enumerate(cells):
            r, c = divmod(k, 4)
            x0 = gx + c * cw / 4; y0 = ty + 48 + r * 44
            if c:
                z.append(f'<path d="M{x0} {y0} v44" stroke="{INK}" stroke-width="1"/>')
            z.append(f'<text x="{x0+8}" y="{y0+14}" font-size="9" fill="{SOFT}" {mono}>{lab}</text>')
            z.append(f'<text x="{x0+8}" y="{y0+34}" font-size="{11 if len(val) > 13 else 13}" font-weight="600" fill="{INK}" font-family="Inter, Arial, sans-serif">{E(val)}</text>')
        defs = (f'<defs><style>{font_css}</style><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
                f'<path d="M0 0 L10 5 L0 10 z" fill="{LINE}"/></marker></defs>')
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">{defs}{"".join(z)}{"".join(self.el)}</svg>'


def logo(x, y):
    """Scoreboard mark, 60 x 60: two panels on a board with two posts."""
    g = PANEL
    return (f'<g transform="translate({x} {y})">'
            '<rect x="0" y="4" width="60" height="40" rx="5" fill="#FFFFFF"/>'
            f'<rect x="6" y="10" width="21" height="7" fill="{g}"/><rect x="33" y="10" width="21" height="7" fill="{g}"/>'
            f'<rect x="6" y="21" width="21" height="17" rx="2" fill="{g}"/><rect x="33" y="21" width="21" height="17" rx="2" fill="{g}"/>'
            '<rect x="13" y="25" width="7" height="9" fill="#FFFFFF"/><rect x="40" y="25" width="7" height="9" fill="#FFC72C"/>'
            '<rect x="11" y="44" width="6" height="14" fill="#FFFFFF"/><rect x="43" y="44" width="6" height="14" fill="#FFFFFF"/>'
            '</g>')
