"""PDF remplissables (AcroForm) des fiches CFI — champs nommés comme le site."""
import math
import sys
from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).parent))
from spec import CFI, FICHES  # noqa: E402

NAVY = HexColor("#0B2E4F")
BLUE = HexColor("#005090")
GOLD = HexColor("#F2B21B")
INK = HexColor("#1F2A37")
MUTED = HexColor("#5B6778")
LINE = HexColor("#B9C6D6")
FIELD_BG = HexColor("#F3F7FC")
LOGO = Path(__file__).parent / "src" / "logo_cfi.png"

W, H = A4
ML, MR, MT, MB = 34, 34, 30, 38
CW = W - ML - MR
GAP = 8
LABEL = 7.6
BOX_H = 17
OPT_H = 12.5

F, FB, FI = "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"


class Form:
    def __init__(self, spec, path):
        self.s = spec
        self.c = canvas.Canvas(str(path), pagesize=A4)
        self.c.setTitle(f"{spec['titre'].title()} — CFI Méditerranée")
        self.c.setAuthor("CFI Méditerranée")
        self.c.setSubject(f"cfi-fiche:{spec['id']}")
        self.page = 0
        self.y = 0
        self.new_page(first=True)

    # ── Mise en page ─────────────────────────────────────────────────────
    def footer(self):
        c = self.c
        c.setStrokeColor(GOLD)
        c.setLineWidth(1.2)
        c.line(ML, MB - 12, W - MR, MB - 12)
        c.setFont(F, 6.8)
        c.setFillColor(MUTED)
        c.drawString(ML, MB - 22, CFI["legal"])
        c.drawRightString(W - MR, MB - 22, f"Page {self.page}")

    def new_page(self, first=False):
        c = self.c
        if not first:
            self.footer()
            c.showPage()
        self.page += 1
        if first:
            logo_h = 64
            c.drawImage(ImageReader(str(LOGO)), ML, H - MT - logo_h, height=logo_h, width=logo_h * 240 / 264, mask="auto")
            x = ML + 72
            c.setFont(FB, 15.5)
            c.setFillColor(GOLD)
            c.drawString(x, H - MT - 16, CFI["nom1"])
            c.setFillColor(NAVY)
            c.drawString(x + c.stringWidth(CFI["nom1"] + " ", FB, 15.5), H - MT - 16, CFI["nom2"])
            c.setFont(F, 8.6)
            c.setFillColor(BLUE)
            c.drawString(x, H - MT - 30, CFI["baseline"])
            c.setFont(F, 8.2)
            c.setFillColor(MUTED)
            c.drawString(x, H - MT - 43, CFI["contact"])
            # Titre
            top = H - MT - 80
            c.setFillColor(NAVY)
            c.roundRect(ML, top - 30, CW, 34, 6, stroke=0, fill=1)
            c.setFillColor(GOLD)
            c.rect(ML, top - 30, 6, 34, stroke=0, fill=1)
            c.setFillColor(white)
            c.setFont(FB, 14.5)
            c.drawString(ML + 16, top - 12, self.s["titre"])
            c.setFont(F, 8.8)
            c.drawString(ML + 16, top - 24, self.s["sous_titre"])
            self.y = top - 40
            self.paragraph(self.s["intro"], size=8.2, color=INK)
            self.y -= 2
        else:
            c.drawImage(ImageReader(str(LOGO)), ML, H - MT - 26, height=26, width=26 * 240 / 264, mask="auto")
            c.setFont(FB, 10.5)
            c.setFillColor(NAVY)
            c.drawString(ML + 32, H - MT - 11, self.s["titre"])
            c.setFont(F, 7.8)
            c.setFillColor(MUTED)
            c.drawString(ML + 32, H - MT - 22, "CFI Méditerranée — " + self.s["sous_titre"])
            self.y = H - MT - 34

    def ensure(self, h):
        if self.y - h < MB:
            self.new_page()

    def paragraph(self, text, size=8, color=MUTED, font=F, width=None, x=None):
        width = width or CW
        x = ML if x is None else x
        lines = simpleSplit(text, font, size, width)
        lh = size * 1.28
        self.ensure(lh * len(lines))
        self.c.setFont(font, size)
        self.c.setFillColor(color)
        for ln in lines:
            self.y -= lh
            self.c.drawString(x, self.y + 2, ln)
        self.y -= 2

    def section(self, titre, first_row_h):
        self.ensure(22 + first_row_h + 6)
        c = self.c
        self.y -= 8
        c.setFillColor(HexColor("#E7EEF7"))
        c.roundRect(ML, self.y - 16, CW, 17, 3, stroke=0, fill=1)
        c.setFillColor(GOLD)
        c.rect(ML, self.y - 16, 4, 17, stroke=0, fill=1)
        c.setFillColor(NAVY)
        c.setFont(FB, 9.6)
        c.drawString(ML + 10, self.y - 11.5, titre.upper())
        self.y -= 22

    # ── Hauteur des éléments ─────────────────────────────────────────────
    def h_item(self, it, w):
        t = it["t"]
        if t in ("text", "date"):
            return LABEL + 3 + BOX_H
        if t == "area":
            return LABEL + 3 + it["lines"] * 12 + 6
        if t == "radio":
            cols = min(it["cols"], len(it["options"]))
            rows = math.ceil(len(it["options"]) / cols)
            return (LABEL + 4 if it["label"] else 0) + rows * OPT_H + 2
        if t == "check":
            return max(14, len(simpleSplit(it["label"], F, 8, w - 16)) * 10 + 4)
        if t == "note":
            size = 7.2 if it["style"] == "small" else 8.2
            return len(simpleSplit(it["text"], FB if it["style"] == "bold" else F, size, w)) * size * 1.28 + 2
        if t == "table":
            return (LABEL + 4 if it["label"] else 0) + 14 + it["rows"] * 17
        if t == "sign":
            return 70
        return 20

    def widths(self, row):
        tot = sum(it.get("w", 1) for it in row)
        avail = CW - GAP * (len(row) - 1)
        return [avail * it.get("w", 1) / tot for it in row]

    # ── Dessin ───────────────────────────────────────────────────────────
    def label(self, x, y, text, w):
        c = self.c
        c.setFont(F, LABEL)
        c.setFillColor(MUTED)
        txt = text
        while c.stringWidth(txt, F, LABEL) > w and len(txt) > 4:
            txt = txt[:-2]
        if txt != text:
            txt = txt.rstrip() + "…"
        if "*" in txt:
            base = txt.replace(" *", "").replace("*", "")
            c.drawString(x, y, base)
            c.setFillColor(HexColor("#B3261E"))
            c.drawString(x + c.stringWidth(base + " ", F, LABEL), y, "*")
        else:
            c.drawString(x, y, txt)

    def textfield(self, name, x, y, w, h, tooltip, multiline=False, maxlen=None):
        kw = dict(name=name, tooltip=tooltip, x=x, y=y, width=w, height=h, borderStyle="solid",
                  borderColor=LINE, fillColor=FIELD_BG, textColor=INK, forceBorder=True, borderWidth=0.8,
                  fontName=F, fontSize=0 if multiline else 9)
        if multiline:
            kw["fieldFlags"] = "multiline"
        if maxlen:
            kw["maxlen"] = maxlen
        self.c.acroForm.textfield(**kw)

    def draw_item(self, it, x, top, w):
        c = self.c
        t = it["t"]
        if t in ("text", "date"):
            hint = it.get("hint") or ""
            hw = c.stringWidth(hint, FI, 6.6) + 6 if hint else 0
            fits = hint and c.stringWidth(it["label"], F, LABEL) + hw <= w
            self.label(x, top - LABEL, it["label"], w - (hw if fits else 0))
            if fits:
                c.setFont(FI, 6.6)
                c.setFillColor(HexColor("#8A97A8"))
                c.drawRightString(x + w, top - LABEL, hint)
            tip = it["label"] + (f" — {hint}" if hint else "")
            self.textfield(it["key"], x, top - LABEL - 3 - BOX_H, w, BOX_H, tip)
        elif t == "area":
            self.label(x, top - LABEL, it["label"], w)
            hh = it["lines"] * 12 + 6
            self.textfield(it["key"], x, top - LABEL - 3 - hh, w, hh, it["label"], multiline=True)
        elif t == "radio":
            y0 = top
            if it["label"]:
                self.label(x, top - LABEL, it["label"], w)
                y0 = top - LABEL - 4
            cols = min(it["cols"], len(it["options"]))
            cw = w / cols
            for i, (val, lab) in enumerate(it["options"]):
                r, col = divmod(i, cols)
                ox, oy = x + col * cw, y0 - (r + 1) * OPT_H + 2
                c.setStrokeColor(BLUE)
                c.setFillColor(white)
                c.setLineWidth(0.8)
                c.circle(ox + 4.5, oy + 4.5, 4.3, stroke=1, fill=1)
                c.acroForm.radio(name=it["key"], value=val, selected=False, x=ox, y=oy, size=9,
                                 buttonStyle="circle", borderColor=None, fillColor=None, textColor=NAVY,
                                 forceBorder=False, borderWidth=0, tooltip=f"{it['label']} : {lab}")
                c.setFont(F, 8)
                c.setFillColor(INK)
                txt = lab
                while c.stringWidth(txt, F, 8) > cw - 15 and len(txt) > 4:
                    txt = txt[:-2]
                c.drawString(ox + 12.5, oy + 1.8, txt if txt == lab else txt.rstrip() + "…")
        elif t == "check":
            c.setStrokeColor(BLUE)
            c.setFillColor(white)
            c.setLineWidth(0.8)
            c.rect(x, top - 10, 9, 9, stroke=1, fill=1)
            c.acroForm.checkbox(name=it["key"], x=x, y=top - 10, size=9, buttonStyle="check", checked=False,
                                borderColor=None, fillColor=None, textColor=NAVY, forceBorder=False,
                                borderWidth=0, tooltip=it["label"])
            c.setFont(F, 8)
            c.setFillColor(INK)
            for i, ln in enumerate(simpleSplit(it["label"], F, 8, w - 16)):
                c.drawString(x + 13, top - 8.2 - i * 10, ln)
        elif t == "note":
            size = 7.2 if it["style"] == "small" else 8.2
            font = FB if it["style"] == "bold" else F
            c.setFont(font, size)
            c.setFillColor(INK if it["style"] == "bold" else MUTED)
            for i, ln in enumerate(simpleSplit(it["text"], font, size, w)):
                c.drawString(x, top - size - i * size * 1.28, ln)
        elif t == "table":
            y0 = top
            if it["label"]:
                self.label(x, top - LABEL, it["label"], w)
                y0 = top - LABEL - 4
            tot = sum(cw for _, cw in it["columns"])
            xs, cx = [], x
            for _, cwr in it["columns"]:
                xs.append((cx, w * cwr / tot))
                cx += w * cwr / tot
            c.setFillColor(HexColor("#E7EEF7"))
            c.rect(x, y0 - 13, w, 13, stroke=0, fill=1)
            c.setFont(FB, 7.4)
            c.setFillColor(NAVY)
            for (cx, cw), (titre, _) in zip(xs, it["columns"]):
                c.drawString(cx + 3, y0 - 9.5, titre)
            for r in range(it["rows"]):
                ry = y0 - 14 - (r + 1) * 17
                for ci, (cx, cw) in enumerate(xs):
                    self.textfield(f"{it['key']}_{r + 1}_{ci + 1}", cx + 1, ry + 1, cw - 2, 15,
                                   f"{it['columns'][ci][0]} — ligne {r + 1}")
        elif t == "sign":
            c.setStrokeColor(LINE)
            c.setLineWidth(0.8)
            c.setDash(3, 2)
            c.roundRect(x, top - 66, w, 64, 4, stroke=1, fill=0)
            c.setDash()
            c.setFont(F, LABEL)
            c.setFillColor(MUTED)
            c.drawString(x + 6, top - 12, it["label"])

    def row(self, row):
        ws = self.widths(row)
        h = max(self.h_item(it, w) for it, w in zip(row, ws))
        self.ensure(h + 6)
        x = ML
        for it, w in zip(row, ws):
            self.draw_item(it, x, self.y, w)
            x += w + GAP
        self.y -= h + 7

    def build(self):
        for sec in self.s["sections"]:
            ws = self.widths(sec["rows"][0])
            first_h = max(self.h_item(it, w) for it, w in zip(sec["rows"][0], ws))
            self.section(sec["titre"], first_h)
            for r in sec["rows"]:
                self.row(r)
        self.footer()
        self.c.save()


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
    out.mkdir(exist_ok=True)
    for spec in FICHES:
        p = out / f"{spec['fichier']}.pdf"
        Form(spec, p).build()
        print(p)
