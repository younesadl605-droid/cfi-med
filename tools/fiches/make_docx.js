// Fiches CFI au format Word : cases à cocher cliquables (alias "cle=valeur"),
// zones de saisie repérées par un signet nommé comme le champ du site.
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, BorderStyle,
  ShadingType, ImageRun, Header, Footer, PageNumber, CheckBox, Bookmark, HeightRule,
  VerticalAlign, PositionalTab, PositionalTabAlignment, PositionalTabRelativeTo, PositionalTabLeader,
  TableLayoutType, LineRuleType, TabStopType, Tab,
} = require("docx");

const HERE = __dirname;
const SPEC = JSON.parse(fs.readFileSync(path.join(HERE, "spec.json"), "utf8"));
const LOGO = fs.readFileSync(path.join(HERE, "src", "logo_cfi.png"));
const OUT = process.argv[2] || path.join(HERE, "out");

const NAVY = "0B2E4F", BLUE = "005090", GOLD = "F2B21B", INK = "1F2A37", MUTED = "5B6778",
  LINE = "B9C6D6", FIELD = "F3F7FC", SECTION = "E7EEF7", RED = "B3261E";
const FONT = "Arial";
const PAGE_W = 11906, MARGIN = 850, CW = PAGE_W - 2 * MARGIN, GAP = 170;
const CM = { top: 30, bottom: 30, left: 70, right: 70 }; // marges de cellule

const NONE = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
const NO_BORDERS = { top: NONE, bottom: NONE, left: NONE, right: NONE };
const BOX = { style: BorderStyle.SINGLE, size: 4, color: LINE };
const BOX_BORDERS = { top: BOX, bottom: BOX, left: BOX, right: BOX };
const DASH = { style: BorderStyle.DASHED, size: 6, color: LINE };

const run = (text, o = {}) => new TextRun({ text, font: FONT, size: o.size || 18, bold: o.bold, italics: o.italics, color: o.color || INK });
const spacer = (h = 90) => new Paragraph({ spacing: { before: 0, after: 0, line: h, lineRule: LineRuleType.EXACT }, children: [] });

function labelRuns(it) {
  const out = [];
  const lab = it.label || "";
  if (lab.includes("*")) {
    out.push(run(lab.replace(" *", "").replace("*", ""), { size: 16, color: MUTED }));
    out.push(run(" *", { size: 16, color: RED, bold: true }));
  } else out.push(run(lab, { size: 16, color: MUTED }));
  if (it.hint) out.push(run(`  ${it.hint}`, { size: 14, color: "8A97A8", italics: true }));
  return out;
}

function checkbox(alias) {
  return new CheckBox({
    checked: false, alias,
    checkedState: { value: "2612", font: "MS Gothic" },
    uncheckedState: { value: "2610", font: "MS Gothic" },
  });
}

function optionParagraph(key, val, lab) {
  return new Paragraph({ spacing: { before: 10, after: 10 }, children: [checkbox(`${key}=${val}`), run(" " + lab, { size: 17 })] });
}

function inputParagraph(key) {
  return new Paragraph({ spacing: { before: 20, after: 20 }, children: [new Bookmark({ id: key, children: [run("", { size: 20 })] })] });
}

function cell(children, width, o = {}) {
  return new TableCell({
    children, width: { size: width, type: WidthType.DXA }, margins: o.margins || CM,
    borders: o.borders || NO_BORDERS, verticalAlign: o.valign || VerticalAlign.TOP,
    shading: o.fill ? { fill: o.fill, type: ShadingType.CLEAR, color: "auto" } : undefined,
    columnSpan: o.span,
  });
}

function grid(widths, rows, o = {}) {
  return new Table({
    width: { size: widths.reduce((a, b) => a + b, 0), type: WidthType.DXA },
    columnWidths: widths, layout: TableLayoutType.FIXED,
    borders: { top: NONE, bottom: NONE, left: NONE, right: NONE, insideHorizontal: NONE, insideVertical: NONE },
    rows, ...o,
  });
}

function radioGrid(it, width) {
  const cols = Math.min(it.cols, it.options.length);
  const inner = width - CM.left - CM.right;
  const cw = Math.floor(inner / cols);
  const widths = Array(cols).fill(cw);
  widths[cols - 1] += inner - cw * cols;
  const rows = [];
  for (let i = 0; i < it.options.length; i += cols) {
    const cells = [];
    for (let c = 0; c < cols; c++) {
      const opt = it.options[i + c];
      cells.push(cell(opt ? [optionParagraph(it.key, opt[0], opt[1])] : [new Paragraph("")], widths[c], { margins: { top: 0, bottom: 0, left: 0, right: 40 } }));
    }
    rows.push(new TableRow({ children: cells, cantSplit: true }));
  }
  return grid(widths, rows);
}

function dataTable(it, width) {
  const tot = it.columns.reduce((a, c) => a + c[1], 0);
  const widths = it.columns.map((c) => Math.floor((width * c[1]) / tot));
  widths[widths.length - 1] += width - widths.reduce((a, b) => a + b, 0);
  const head = new TableRow({
    tableHeader: true, cantSplit: true,
    children: it.columns.map((c, i) => cell([new Paragraph({ keepNext: true, children: [run(c[0], { size: 15, bold: true, color: NAVY })] })], widths[i], { fill: SECTION, borders: BOX_BORDERS })),
  });
  const rows = [head];
  for (let r = 1; r <= it.rows; r++) {
    rows.push(new TableRow({
      cantSplit: true, height: { value: 400, rule: HeightRule.ATLEAST },
      children: it.columns.map((c, i) => cell([inputParagraph(`${it.key}_${r}_${i + 1}`)], widths[i], { fill: FIELD, borders: BOX_BORDERS, valign: VerticalAlign.CENTER })),
    }));
  }
  return grid(widths, rows);
}

function content(it, width) {
  switch (it.t) {
    case "text": case "date":
      return { children: [inputParagraph(it.key)], o: { fill: FIELD, borders: BOX_BORDERS, valign: VerticalAlign.CENTER }, h: 400 };
    case "area": {
      const ps = [inputParagraph(it.key)];
      return { children: ps, o: { fill: FIELD, borders: BOX_BORDERS }, h: it.lines * 270 + 80 };
    }
    case "radio":
      return { children: [radioGrid(it, width), spacer(20)] };
    case "check":
      return { children: [new Paragraph({ spacing: { before: 20, after: 20 }, children: [checkbox(it.key), run(" " + it.label, { size: 17 })] })] };
    case "note": {
      const small = it.style === "small";
      return { children: [new Paragraph({ children: [run(it.text, { size: small ? 14 : 17, bold: it.style === "bold", color: it.style === "bold" ? INK : MUTED })] })] };
    }
    case "sign":
      return { children: [new Paragraph({ children: [run(it.label, { size: 16, color: MUTED })] })], o: { borders: { top: DASH, bottom: DASH, left: DASH, right: DASH } }, h: 1300 };
    default:
      return { children: [new Paragraph("")] };
  }
}

function widthsFor(row) {
  const tot = row.reduce((a, it) => a + (it.w || 1), 0);
  const avail = CW - GAP * (row.length - 1);
  const ws = row.map((it) => Math.floor((avail * (it.w || 1)) / tot));
  ws[ws.length - 1] += avail - ws.reduce((a, b) => a + b, 0);
  return ws;
}

function renderRow(row) {
  if (row.length === 1 && row[0].t === "note") {
    const it = row[0];
    const small = it.style === "small";
    return [new Paragraph({ spacing: { before: 20, after: 60 }, children: [run(it.text, { size: small ? 14 : 17, bold: it.style === "bold", color: it.style === "bold" ? INK : MUTED })] })];
  }
  if (row.length === 1 && row[0].t === "table") {
    const it = row[0];
    const out = [];
    if (it.label) out.push(new Paragraph({ keepNext: true, spacing: { before: 20, after: 30 }, children: labelRuns(it) }));
    out.push(dataTable(it, CW), spacer(110));
    return out;
  }
  const ws = widthsFor(row);
  const colWidths = [];
  ws.forEach((w, i) => { colWidths.push(w); if (i < ws.length - 1) colWidths.push(GAP); });
  const hasLabels = row.some((it) => ["text", "date", "area", "radio"].includes(it.t) && it.label);
  const rows = [];
  if (hasLabels) {
    const cells = [];
    row.forEach((it, i) => {
      const showLabel = ["text", "date", "area", "radio"].includes(it.t) && it.label;
      cells.push(cell([new Paragraph({ keepNext: true, spacing: { before: 0, after: 0 }, children: showLabel ? labelRuns(it) : [] })], ws[i], { margins: { top: 0, bottom: 10, left: 0, right: 40 }, valign: VerticalAlign.BOTTOM }));
      if (i < row.length - 1) cells.push(cell([new Paragraph("")], GAP, { margins: { top: 0, bottom: 0, left: 0, right: 0 } }));
    });
    rows.push(new TableRow({ children: cells, cantSplit: true }));
  }
  const cells = [];
  let h = 0;
  row.forEach((it, i) => {
    const c = content(it, ws[i]);
    h = Math.max(h, c.h || 0);
    const o = Object.assign({ margins: ["radio", "check", "note"].includes(it.t) ? { top: 20, bottom: 20, left: 0, right: 40 } : CM }, c.o || {});
    cells.push(cell(c.children, ws[i], o));
    if (i < row.length - 1) cells.push(cell([new Paragraph("")], GAP, { margins: { top: 0, bottom: 0, left: 0, right: 0 } }));
  });
  rows.push(new TableRow({ children: cells, cantSplit: true, height: h ? { value: h, rule: HeightRule.ATLEAST } : undefined }));
  return [grid(colWidths, rows), spacer(110)];
}

function sectionTitle(titre) {
  return new Paragraph({
    keepNext: true, spacing: { before: 200, after: 90 },
    shading: { fill: SECTION, type: ShadingType.CLEAR, color: "auto" },
    border: { left: { style: BorderStyle.SINGLE, size: 30, color: GOLD, space: 6 } },
    children: [run(titre.toUpperCase(), { size: 19, bold: true, color: NAVY })],
  });
}

function firstPageHead(spec) {
  const cfi = SPEC.cfi;
  const logoW = 1250, textW = CW - logoW;
  const head = grid([logoW, textW], [new TableRow({
    children: [
      cell([new Paragraph({ children: [new ImageRun({ type: "png", data: LOGO, transformation: { width: 62, height: 68 } })] })], logoW, { margins: { top: 0, bottom: 0, left: 0, right: 0 } }),
      cell([
        new Paragraph({ spacing: { before: 60, after: 40 }, children: [run(cfi.nom1 + " ", { size: 30, bold: true, color: GOLD }), run(cfi.nom2, { size: 30, bold: true, color: NAVY })] }),
        new Paragraph({ spacing: { after: 30 }, children: [run(cfi.baseline, { size: 17, color: BLUE })] }),
        new Paragraph({ children: [run(cfi.contact, { size: 16, color: MUTED })] }),
      ], textW, { margins: { top: 0, bottom: 0, left: 0, right: 0 }, valign: VerticalAlign.CENTER }),
    ],
  })]);
  const goldEdge = { style: BorderStyle.SINGLE, size: 48, color: GOLD };
  const navyEdge = { style: BorderStyle.SINGLE, size: 4, color: NAVY };
  const bar = grid([CW], [new TableRow({
    children: [cell([
      new Paragraph({ spacing: { before: 40, after: 0 }, children: [run(spec.titre, { size: 29, bold: true, color: "FFFFFF" })] }),
      new Paragraph({ spacing: { before: 0, after: 40 }, children: [run(spec.sous_titre, { size: 17, color: "FFFFFF" })] }),
    ], CW, { fill: NAVY, margins: { top: 60, bottom: 60, left: 220, right: 120 }, borders: { top: navyEdge, bottom: navyEdge, right: navyEdge, left: goldEdge } })],
  })]);
  return [
    head, spacer(160), bar, spacer(120),
    new Paragraph({ spacing: { after: 60 }, children: [run(spec.intro, { size: 17 })] }),
  ];
}

function build(spec) {
  const body = [...firstPageHead(spec)];
  for (const sec of spec.sections) {
    body.push(sectionTitle(sec.titre));
    for (const row of sec.rows) body.push(...renderRow(row));
  }
  const header = new Header({
    children: [new Paragraph({
      spacing: { after: 120 },
      children: [
        new ImageRun({ type: "png", data: LOGO, transformation: { width: 22, height: 24 } }),
        run("  " + spec.titre, { size: 19, bold: true, color: NAVY }),
        run("  ·  CFI Méditerranée", { size: 16, color: MUTED }),
      ],
    })],
  });
  const mkFooter = () => new Footer({
    children: [new Paragraph({
      border: { top: { style: BorderStyle.SINGLE, size: 10, color: GOLD, space: 4 } },
      tabStops: [{ type: TabStopType.RIGHT, position: CW }],
      children: [
        run(SPEC.cfi.legal, { size: 13, color: MUTED }),
        new TextRun({ children: [new Tab(), "Page ", PageNumber.CURRENT, " / ", PageNumber.TOTAL_PAGES], font: FONT, size: 13, color: MUTED }),
      ],
    })],
  });
  return new Document({
    creator: "CFI Méditerranée",
    title: `${spec.titre} — CFI Méditerranée`,
    subject: `cfi-fiche:${spec.id}`,
    styles: { default: { document: { run: { font: FONT, size: 18, color: INK } } } },
    sections: [{
      properties: {
        titlePage: true,
        page: { size: { width: PAGE_W, height: 16838 }, margin: { top: 700, bottom: 750, left: MARGIN, right: MARGIN, header: 350, footer: 350 } },
      },
      headers: { default: header, first: new Header({ children: [new Paragraph("")] }) },
      footers: { default: mkFooter(), first: mkFooter() },
      children: body,
    }],
  });
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  for (const spec of SPEC.fiches) {
    const buf = await Packer.toBuffer(build(spec));
    const p = path.join(OUT, `${spec.fichier}.docx`);
    fs.writeFileSync(p, buf);
    console.log(p);
  }
})();
