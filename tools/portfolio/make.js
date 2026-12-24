// ScoreBug Word document kit (docx npm package). Adapted from the Parkmark kit.
// Project code, date, revision and build label come from config.json.
const fs = require('fs');
const path = require('path');
const D = require('docx');
const { Document, Packer, Paragraph, TextRun, ImageRun, Table, TableRow, TableCell, WidthType, ShadingType, AlignmentType,
  LevelFormat, HeadingLevel, PageOrientation, BorderStyle, Footer, Header, PageNumber, VerticalAlign, PageBreak, TableLayoutType, TabStopType } = D;

const CFG = require('./config.json');
const ROOT = path.resolve(__dirname, '..', '..');
const OUT = path.join(ROOT, 'Deliverables', '01_Documents');
// ScoreBug's own colours, shared with the drawing kit through config.json
const { panel: PANEL, red: RED, redText: RED_TEXT, gold: GOLD, goldText: GOLD_TEXT, ink: INK, body: BODY, soft: SOFT,
  blue: BLUE, green: GREEN, orangeText: ORANGE_TEXT, tealText: TEAL_TEXT, goldPale: GOLD_PALE, zebra: ZEBRA, rule: RULE, onDark: ON_DARK, faint: FAINT } = CFG.colors;
const FONT = 'Arial';
const NB = { style: BorderStyle.NONE, size: 0, color: 'FFFFFF' };
const NOB = { top: NB, bottom: NB, left: NB, right: NB };
const NAME = CFG.product.toUpperCase();
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const [Y, M, DD] = CFG.date.split('-').map(Number);
const DATE_LONG = `${DD} ${MONTHS[M - 1]} ${Y}`;

function runs(text, base = {}) {
  return String(text).split(/(\*\*[^*]+\*\*)/).filter(Boolean).map(s => s.startsWith('**')
    ? new TextRun({ text: s.slice(2, -2), bold: true, color: INK, ...base })
    : new TextRun({ text: s, ...base }));
}
const P = (t, o = {}) => new Paragraph({ children: runs(t, o.run || {}), spacing: { after: 140, line: 276 }, ...(o.para || {}) });
let figN = 0, secN = 0, subN = 0;
const H1 = t => { secN++; subN = 0; return new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text: `${secN}`, color: GOLD_TEXT }), new TextRun({ text: '   ' + t })] }); };
const H2 = t => { subN++; return new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text: `${secN}.${subN}   ${t}` })] }); };
const H3 = t => new Paragraph({ heading: HeadingLevel.HEADING_3, children: runs(t) });
const B = t => new Paragraph({ numbering: { reference: 'bul', level: 0 }, children: runs(t), spacing: { after: 90, line: 264 } });
const N = (t, ref = 'num') => new Paragraph({ numbering: { reference: ref, level: 0 }, children: runs(t), spacing: { after: 90, line: 264 } });
const SP = (a = 120) => new Paragraph({ children: [], spacing: { after: a } });
const BR = () => new Paragraph({ children: [new PageBreak()] });
const LABEL = t => new Paragraph({ spacing: { after: 80 }, keepNext: true, children: [new TextRun({ text: t, bold: true, size: 17, color: RED_TEXT, characterSpacing: 30 })] });
const CONTENTS = list => [LABEL('CONTENTS'), ...list.map((c, i) => new Paragraph({ spacing: { after: 40 },
  children: [new TextRun({ text: String(i + 1), bold: true, color: GOLD_TEXT, size: 20 }), new TextRun({ text: '   ' + c, size: 20 })] }))];

// Image from a PNG file (path relative to the project root); height follows the file's own ratio.
function IMAGE(file, widthPx, alt) {
  const data = fs.readFileSync(path.join(ROOT, file));
  const w = data.readUInt32BE(16), h = data.readUInt32BE(20);
  return new ImageRun({ type: 'png', data, transformation: { width: widthPx, height: Math.round(widthPx * h / w) },
    altText: { title: alt, description: alt, name: path.basename(file) } });
}
function FIG(file, widthPx, caption) {
  figN++;
  return [new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 160, after: 60 }, keepNext: true, children: [IMAGE(file, widthPx, caption)] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 260 },
      children: [new TextRun({ text: `Figure ${figN}.  `, bold: true, size: 18, color: TEAL_TEXT }), new TextRun({ text: caption, size: 18, color: SOFT })] })];
}
function TABLE(rows, widths, total, opts = {}) {
  const b = { style: BorderStyle.SINGLE, size: 4, color: RULE };
  return new Table({
    width: { size: total, type: WidthType.DXA }, columnWidths: widths, layout: TableLayoutType.FIXED,
    rows: rows.map((r, i) => new TableRow({ tableHeader: i === 0, cantSplit: true,
      children: r.map((c, j) => new TableCell({
        borders: { top: i === 0 ? NB : b, bottom: b, left: NB, right: NB },
        width: { size: widths[j], type: WidthType.DXA },
        shading: i === 0 ? { type: ShadingType.CLEAR, fill: PANEL, color: 'auto' } : (i % 2 === 0 ? { type: ShadingType.CLEAR, fill: ZEBRA, color: 'auto' } : undefined),
        margins: { top: 70, bottom: 70, left: 110, right: 110 }, verticalAlign: VerticalAlign.TOP,
        children: [new Paragraph({ spacing: { after: 0, line: 252 }, children: runs(c, i === 0 ? { bold: true, color: 'FFFFFF', size: 19 } : (j === 0 && opts.firstBold ? { bold: true, color: INK, size: 19 } : { size: 19 })) })] })) }))
  });
}
function CALLOUT(title, text, total) {
  return new Table({ width: { size: total, type: WidthType.DXA }, columnWidths: [total], layout: TableLayoutType.FIXED,
    rows: [new TableRow({ cantSplit: true, children: [new TableCell({ width: { size: total, type: WidthType.DXA },
      borders: { top: NB, bottom: NB, right: NB, left: { style: BorderStyle.SINGLE, size: 24, color: GOLD } },
      shading: { type: ShadingType.CLEAR, fill: GOLD_PALE, color: 'auto' }, margins: { top: 140, bottom: 140, left: 220, right: 220 },
      children: [new Paragraph({ spacing: { after: 60 }, children: [new TextRun({ text: title.toUpperCase(), bold: true, size: 17, color: GOLD_TEXT, characterSpacing: 20 })] }),
        ...[].concat(text).map(t => new Paragraph({ spacing: { after: 40, line: 264 }, children: runs(t, { size: 21 }) }))] })] })] });
}
function STATS(items, total) {
  const w = Math.floor(total / items.length);
  return new Table({ width: { size: w * items.length, type: WidthType.DXA }, columnWidths: items.map(() => w), layout: TableLayoutType.FIXED,
    rows: [new TableRow({ cantSplit: true, children: items.map(([n, l, color = BLUE]) => new TableCell({ width: { size: w, type: WidthType.DXA },
      borders: { top: { style: BorderStyle.SINGLE, size: 18, color }, bottom: NB, left: NB, right: NB }, margins: { top: 100, bottom: 60, left: 60, right: 140 },
      children: [new Paragraph({ spacing: { after: 20 }, children: [new TextRun({ text: n, bold: true, size: 40, color })] }),
        new Paragraph({ spacing: { after: 0 }, children: [new TextRun({ text: l, size: 17, color: SOFT })] })] })) })] });
}

function cover({ docNo, title, subtitle, hero, width, status, rev }) {
  const W = width;
  const ctl = [['Document no.', docNo], ['Revision', rev], ['Date', DATE_LONG], ['Prepared by', 'Jake (product owner and project lead)'],
    ['With', 'Claude (Anthropic), AI coworker'],
    ['Professional status', 'Jake is not yet a licensed engineer (P.Eng.). This is a personal project, not professional engineering work.'],
    ['Built with', 'AI coding with Claude (Anthropic). Requirements by Jake; design decisions by both, each logged; code by Claude.'], ['Product build', CFG.build], ['Status', status]];
  const kids = [
    new Table({ width: { size: W, type: WidthType.DXA }, columnWidths: [W], layout: TableLayoutType.FIXED, rows: [new TableRow({ children: [new TableCell({
      width: { size: W, type: WidthType.DXA }, borders: NOB, shading: { type: ShadingType.CLEAR, fill: PANEL, color: 'auto' }, margins: { top: 360, bottom: 360, left: 400, right: 400 },
      children: [new Paragraph({ spacing: { after: 160 }, children: [new TextRun({ text: `${NAME}  ·  ENGINEERING PORTFOLIO`, bold: true, size: 18, color: GOLD, characterSpacing: 40 })] }),
        new Paragraph({ spacing: { after: 120 }, children: [new TextRun({ text: title, bold: true, size: 60, color: 'FFFFFF' })] }),
        new Paragraph({ spacing: { after: 100 }, children: [new TextRun({ text: subtitle, size: 24, color: ON_DARK })] }),
        new Paragraph({ spacing: { after: 0 }, children: [new TextRun({ text: 'Jake, with Claude (Anthropic) as AI coworker', size: 18, color: ON_DARK })] }),
        new Paragraph({ spacing: { after: 0 }, children: [new TextRun({ text: 'Requirements by Jake; design decisions by both, each logged; code by Claude.', size: 18, color: ON_DARK })] })] })] })] }),
    SP(200)];
  if (hero) kids.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 240 },
    children: [IMAGE(hero, Math.round(W / 15 * 0.85), 'Cover image')] }));
  kids.push(LABEL('DOCUMENT CONTROL'));
  kids.push(TABLE([['Field', 'Detail'], ...ctl], [2600, W - 2600], W, { firstBold: true }));
  return kids;
}

function makeDoc({ file, docNo, title, land = false, coverOpts, body }) {
  const margin = 1080, textW = (land ? 15840 : 12240) - 2 * margin;
  const rev = coverOpts.rev || (CFG.draft ? `${CFG.rev}, draft for first issue` : `${CFG.rev}, replaces Rev B of 23 December 2026. New colours only`);
  const status = coverOpts.status || (CFG.draft ? 'Draft, not yet issued' : 'Issued for portfolio use. Jake approved the program on 23 December 2026 and Rev B on 24 December 2026; approval of Rev C is pending');
  const tabs = [{ type: TabStopType.RIGHT, position: textW }];
  const header = new Header({ children: [new Paragraph({ tabStops: tabs, border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: RULE, space: 4 } },
    children: [new TextRun({ text: NAME, bold: true, size: 16, color: RED_TEXT, characterSpacing: 30 }), new TextRun({ text: '   ' + title, size: 16, color: SOFT }),
      new TextRun({ text: `\t${docNo}  ·  Rev ${CFG.rev}`, size: 16, color: SOFT })] })] });
  const footer = new Footer({ children: [new Paragraph({ tabStops: tabs, children: [
    new TextRun({ text: 'Jake, with Claude (Anthropic) as AI coworker. Requirements by Jake; design decisions by both, each logged; code by Claude.', size: 14, color: FAINT }),
    new TextRun({ children: ['\tPage ', PageNumber.CURRENT, ' of ', PageNumber.TOTAL_PAGES], size: 16, color: SOFT })] })] });
  const page = { size: { width: 12240, height: 15840, orientation: land ? PageOrientation.LANDSCAPE : PageOrientation.PORTRAIT },
    margin: { top: 1080, bottom: 1000, left: margin, right: margin, header: 500, footer: 450 } };
  const heading = (id, name, level, run, paragraph) => ({ id, name, basedOn: 'Normal', next: 'Normal', quickFormat: true,
    run: { font: FONT, bold: true, ...run }, paragraph: { keepNext: true, keepLines: true, outlineLevel: level, ...paragraph } });
  const doc = new Document({
    creator: 'Jake; Claude (Anthropic), AI coworker', title: `${title} (${docNo})`, description: `${CFG.product} engineering portfolio`,
    styles: {
      default: { document: { run: { font: FONT, size: 21, color: BODY } } },
      paragraphStyles: [
        heading('Heading1', 'Heading 1', 0, { size: 34, color: INK }, { spacing: { before: 420, after: 160 }, border: { bottom: { style: BorderStyle.SINGLE, size: 8, color: RED, space: 6 } } }),
        heading('Heading2', 'Heading 2', 1, { size: 25, color: BLUE }, { spacing: { before: 280, after: 100 } }),
        heading('Heading3', 'Heading 3', 2, { size: 22, color: INK }, { spacing: { before: 220, after: 80 } }),
      ]
    },
    numbering: { config: [
      { reference: 'bul', levels: [{ level: 0, format: LevelFormat.BULLET, text: '▪', alignment: AlignmentType.LEFT, style: { run: { color: BLUE }, paragraph: { indent: { left: 500, hanging: 280 } } } }] },
      { reference: 'num', levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT, style: { run: { bold: true, color: BLUE }, paragraph: { indent: { left: 500, hanging: 360 } } } }] },
    ] },
    sections: [
      { properties: { page }, children: cover({ docNo, title, width: textW, ...coverOpts, rev, status }) },
      { properties: { page }, headers: { default: header }, footers: { default: footer }, children: body }
    ]
  });
  fs.mkdirSync(OUT, { recursive: true });
  return Packer.toBuffer(doc).then(b => { fs.writeFileSync(path.join(OUT, file), b); console.log('Word written: ' + path.join(OUT, file)); });
}
const docNo = n => `${CFG.code}-DOC-${String(n).padStart(3, '0')}`;
module.exports = { CFG, docNo, P, H1, H2, H3, B, N, SP, BR, LABEL, CONTENTS, IMAGE, FIG, TABLE, CALLOUT, STATS, makeDoc, runs,
  reset: () => { figN = 0; secN = 0; subN = 0; }, SOFT, FAINT, GREEN, ORANGE_TEXT };
