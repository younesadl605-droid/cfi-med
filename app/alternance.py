"""
Calendrier des alternances CAP / Bac Pro (4 groupes, une semaine au CFI toutes les 4 semaines).

La règle (config/alternance.yaml) remplace les fichiers Excel faits à la main : à chaque rentrée le G1
reprend, puis G2, G3, G4… jusqu'à fin juillet, sans tenir compte de la pause de Noël. Le site produit
pour un apprenti son calendrier (Excel + PDF) sur le modèle de ceux du CFI : mois avant le début de
formation laissés vides, semaines au CFI dans la couleur du groupe, arrêt à la fin du contrat.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from app.calendrier import jours_feries
from app.config_loader import load_yaml

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "modeles" / "edt" / "logo_cfi_calendrier.png"

MOIS = ["JANVIER", "FÉVRIER", "MARS", "AVRIL", "MAI", "JUIN", "JUILLET", "AOÛT", "SEPTEMBRE", "OCTOBRE",
        "NOVEMBRE", "DÉCEMBRE"]
FORMATIONS_ALTERNANCE = {"cap_cuisine", "cap_patisserie", "bac_pro_cuisine"}


def avec_calendrier_groupe(formation_key: str | None) -> bool:
    return (formation_key or "") in FORMATIONS_ALTERNANCE


def _conf() -> dict[str, Any]:
    return load_yaml("alternance")


def _d(v: Any) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def lundi(d: date) -> date:
    return d - timedelta(d.weekday())


def rentree(annee: int) -> date:
    """Lundi de la 1re semaine de l'année scolaire : celle du 1er septembre si elle a ≥ 3 jours en septembre."""
    s = date(annee, 9, 1)
    return lundi(s) if s.weekday() <= 2 else lundi(s) + timedelta(7)


def noel(annee: int) -> tuple[date, date]:
    """(dernier jour de cours de l'année civile, jour de reprise)."""
    c = (_conf().get("noel") or {}).get(annee) or (_conf().get("noel") or {}).get(str(annee)) or {}
    dernier = _d(c["dernier_jour"]) if c.get("dernier_jour") else lundi(date(annee, 12, 25)) - timedelta(3)
    reprise = _d(c["reprise"]) if c.get("reprise") else lundi(dernier) + timedelta(21)
    return dernier, reprise


def _semaine_aout(l: date) -> bool:
    return sum((l + timedelta(i)).month == 8 for i in range(5)) >= 3


def _ferme_noel(d: date) -> bool:
    for an in (d.year, d.year - 1):
        dernier, reprise = noel(an)
        if dernier < d < reprise:
            return True
    return False


@dataclass
class Semaine:
    lundi: date
    jours: list[date]          # jours de cours possibles (hors fériés, hors fermetures)
    groupe: int | None         # groupe au CFI cette semaine (None : CFI fermé)

    @property
    def vendredi(self) -> date:
        return self.lundi + timedelta(4)

    @property
    def mois(self) -> tuple[int, int]:
        """Rangée sous le mois de son vendredi, comme dans les calendriers du CFI."""
        return self.vendredi.year, self.vendredi.month

    @property
    def libelle(self) -> str:
        j = self.jours or [self.lundi + timedelta(i) for i in range(5)]
        return f"du {j[0].strftime('%d/%m')} au {j[-1].strftime('%d/%m')}"


def semaines(du: date, au: date) -> list[Semaine]:
    """Toutes les semaines (lundi) de du à au, avec le groupe au CFI."""
    out: list[Semaine] = []
    an = du.year if lundi(du) >= rentree(du.year) else du.year - 1
    while rentree(an) <= au:
        debut, fin = rentree(an), rentree(an + 1)
        feries = jours_feries(an) | jours_feries(an + 1) | {date(an, 8, 15), date(an + 1, 8, 15)}
        l, i = debut, 0
        # semaines de fin juillet / août de l'année précédente (avant la rentrée) : fermées
        while l < fin:
            if _semaine_aout(l):
                out.append(Semaine(l, [], None))
            else:
                jours = [l + timedelta(k) for k in range(5) if (l + timedelta(k)) not in feries
                         and not _ferme_noel(l + timedelta(k))]
                if jours:
                    out.append(Semaine(l, jours, i % 4 + 1))
                    i += 1
                else:
                    out.append(Semaine(l, [], None))
            l += timedelta(7)
        an += 1
    return [s for s in out if s.vendredi >= du and s.lundi <= au]


@dataclass
class CalendrierGroupe:
    groupe: int
    debut: date
    fin: date
    semaines: list[Semaine]

    @property
    def semaines_cfi(self) -> list[Semaine]:
        return [s for s in self.semaines if s.groupe == self.groupe]

    @property
    def premier_jour(self) -> date | None:
        """1er jour au CFI à partir du début du contrat (la semaine de rentrée peut commencer avant)."""
        jours = [j for s in self.semaines_cfi for j in s.jours if self.debut <= j <= self.fin]
        return jours[0] if jours else None

    @property
    def dernier_jour(self) -> date | None:
        jours = [j for s in self.semaines_cfi for j in s.jours if self.debut <= j <= self.fin]
        return jours[-1] if jours else None

    @property
    def titre(self) -> str:
        return f"G{self.groupe} {self.fin.year}"

    def as_dict(self) -> dict[str, Any]:
        return {"groupe": self.groupe, "titre": self.titre, "debut": self.debut.isoformat(), "fin": self.fin.isoformat(),
                "nb_semaines_cfi": len(self.semaines_cfi),
                "premier_jour": self.premier_jour.isoformat() if self.premier_jour else None,
                "dernier_jour": self.dernier_jour.isoformat() if self.dernier_jour else None,
                "semaines_cfi": [{"lundi": s.lundi.isoformat(), "libelle": s.libelle} for s in self.semaines_cfi],
                "avertissement": self.avertissement}

    @property
    def avertissement(self) -> str:
        depuis = _d(_conf().get("rotation_depuis", "2026-08-31"))
        if self.debut < depuis:
            return (f"Avant le {depuis.strftime('%d/%m/%Y')} le rythme des groupes était différent : "
                    f"le calendrier commence à cette date.")
        return ""


def calendrier_groupe(groupe: int | str, debut: date, fin: date) -> CalendrierGroupe:
    g = int(str(groupe).strip().upper().lstrip("G"))
    if g not in (1, 2, 3, 4):
        raise ValueError("Le groupe doit être 1, 2, 3 ou 4.")
    if fin < debut:
        raise ValueError("La fin du contrat doit être après le début.")
    depuis = _d(_conf().get("rotation_depuis", "2026-08-31"))
    return CalendrierGroupe(g, debut, fin, semaines(max(debut, depuis), fin))


def _blocs(cal: CalendrierGroupe) -> list[tuple[int, int, list[list[Semaine]]]]:
    """Semestres à afficher : (année, 1 ou 2, [semaines du mois] × 6)."""
    par_mois: dict[tuple[int, int], list[Semaine]] = {}
    for s in cal.semaines:
        par_mois.setdefault(s.mois, []).append(s)
    debut = max(cal.debut, _d(_conf().get("rotation_depuis", "2026-08-31")))
    blocs = []
    y, h = debut.year, 1 if debut.month <= 6 else 2
    while (y, h) <= (cal.fin.year, 1 if cal.fin.month <= 6 else 2):
        mois = range(1, 7) if h == 1 else range(7, 13)
        blocs.append((y, h, [par_mois.get((y, m), []) for m in mois]))
        y, h = (y, 2) if h == 1 else (y + 1, 1)
    return blocs


ENTETE = ("Conseil Formation Ingénierie Méditerranée",
          "Formation et insertion professionnelle dans les métiers de l’hôtellerie et de la restauration",
          "57 rue Dragon 13006 Marseille / 04.91.59.88.26 / c.f.i.med@wanadoo.fr",
          "www.cfimediterranee.fr")


# ─── Excel ────────────────────────────────────────────────────────────────────

def generer_excel(cal: CalendrierGroupe, nom: str, prenom: str, chemin: Path | str) -> Path:
    import openpyxl
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    chemin = Path(chemin)
    couleur = str(((_conf().get("groupes") or {}).get(cal.groupe) or {}).get("couleur", "FFFF00"))
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"GROUPE {cal.groupe}"
    for col in "ABCDEF":
        ws.column_dimensions[col].width = 16.11
    m = Side(style="medium")
    fill_cfi = PatternFill("solid", fgColor=couleur)
    arial = lambda sz=10, b=False: Font(name="Arial", size=sz, bold=b)  # noqa: E731

    # En-tête (comme les calendriers du CFI)
    ws.row_dimensions[1].height = 114
    ws.merge_cells("B1:F1")
    ws["B1"] = CellRichText(
        TextBlock(InlineFont(rFont="Calibri", sz=20, i=True), ENTETE[0] + "\n"),
        TextBlock(InlineFont(rFont="Calibri", sz=11, i=True), ENTETE[1] + "\n"),
        TextBlock(InlineFont(rFont="Calibri", sz=11, i=True, u="single"), "Contact :"),
        TextBlock(InlineFont(rFont="Calibri", sz=11, i=True), f" {ENTETE[2]}\n{ENTETE[3]}"),
    )
    ws["B1"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if LOGO.exists():
        img = XLImage(str(LOGO))
        img.width, img.height = 132, 146
        ws.add_image(img, "A1")
    ws.merge_cells("A2:F2")
    ws["A2"] = "Calendrier des alternances"
    ws["A2"].font = Font(name="Calibri", size=16, bold=True)
    ws["A2"].alignment = Alignment(horizontal="center")
    for c in "ABCDEF":
        ws[f"{c}2"].border = Border(bottom=m)
    ws.row_dimensions[2].height = 21.6
    ws["A3"], ws["B3"] = "Nom :", (nom or "").upper()
    ws["A4"], ws["B4"] = "Prénom :", prenom or ""
    ws["A3"].font = ws["A4"].font = Font(name="Calibri", size=12)
    ws["B3"].font = ws["B4"].font = Font(name="Calibri", size=12, bold=True)
    ws["E4"] = cal.titre
    ws["E4"].font = Font(name="Arial", size=22, bold=True)
    ws["E4"].alignment = Alignment(horizontal="center")
    ws.row_dimensions[4].height = 28.8
    ws["A5"].fill = fill_cfi
    for a in ("A5", "A6"):
        ws[a].border = Border(left=m, right=m, top=m, bottom=m)
    ws["B5"], ws["B6"] = "Centre de formation", "Entreprise"
    ws["B5"].font = ws["B6"].font = Font(name="Calibri", size=12, bold=True)

    r = 8
    annee_affichee = None
    for y, h, mois in _blocs(cal):
        if annee_affichee != y:
            r += 1
            ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=4)
            ws.cell(r, 3, f"Année {y}").font = arial(14, True)
            ws.cell(r, 3).alignment = Alignment(horizontal="center")
            ws.row_dimensions[r].height = 18
            annee_affichee = y
            r += 2
        n = max(5, *(len(x) for x in mois))
        for k in range(6):
            c = ws.cell(r, k + 1, MOIS[(0 if h == 1 else 6) + k])
            c.font = arial(10, True)
            c.alignment = Alignment(horizontal="center")
            c.border = Border(left=m, right=m, top=m, bottom=m)
            for j in range(n):
                cell = ws.cell(r + 1 + j, k + 1)
                cell.border = Border(left=m, right=m, bottom=m if j == n - 1 else None)
                if j < len(mois[k]):
                    s = mois[k][j]
                    cell.value = s.libelle
                    cell.font = arial(10)
                    if s.groupe == cal.groupe:
                        cell.fill = fill_cfi
        r += n + 2

    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.5
    wb.save(chemin)
    return chemin


# ─── PDF ──────────────────────────────────────────────────────────────────────

def generer_pdf(cal: CalendrierGroupe, nom: str, prenom: str, formation_label: str, chemin: Path | str) -> Path:
    from reportlab.lib.colors import HexColor, black, white
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    chemin = Path(chemin)
    couleur = HexColor("#" + str(((_conf().get("groupes") or {}).get(cal.groupe) or {}).get("couleur", "FFFF00")))
    W, H = A4
    c = canvas.Canvas(str(chemin), pagesize=A4)
    c.setTitle(f"Calendrier des alternances — {prenom} {nom}".strip())
    c.setAuthor("CFI Méditerranée")
    ml = 40
    cw = (W - 2 * ml) / 6
    rh = 13.5

    def entete(premiere: bool) -> float:
        top = H - 36
        if premiere:
            if LOGO.exists():
                c.drawImage(ImageReader(str(LOGO)), ml, top - 92, width=84, height=93, mask="auto")
            x = ml + 100 + (W - 2 * ml - 100) / 2
            c.setFillColor(black)
            c.setFont("Helvetica-Oblique", 16)
            c.drawCentredString(x, top - 28, ENTETE[0])
            c.setFont("Helvetica-Oblique", 8.5)
            c.drawCentredString(x, top - 44, ENTETE[1])
            c.drawCentredString(x, top - 56, "Contact : " + ENTETE[2])
            c.drawCentredString(x, top - 68, ENTETE[3])
            y = top - 104
            c.setFont("Helvetica-Bold", 13)
            c.drawCentredString(W / 2, y, "Calendrier des alternances")
            c.setLineWidth(1.2)
            c.line(ml, y - 5, W - ml, y - 5)
            y -= 24
            c.setFont("Helvetica", 10.5)
            c.drawString(ml, y, "Nom :")
            c.drawString(ml, y - 16, "Prénom :")
            c.setFont("Helvetica-Bold", 10.5)
            c.drawString(ml + 70, y, (nom or "").upper())
            c.drawString(ml + 70, y - 16, prenom or "")
            c.setFont("Helvetica-Bold", 20)
            c.drawCentredString(ml + cw * 4.5, y - 14, cal.titre)
            c.setFont("Helvetica", 8.5)
            c.setFillColor(HexColor("#5B6778"))
            c.drawRightString(W - ml, y + 10, formation_label)
            c.setFillColor(black)
            ly = y - 40
            for i, (lab, fill) in enumerate((("Centre de formation", couleur), ("Entreprise", white))):
                c.setFillColor(fill)
                c.setStrokeColor(black)
                c.setLineWidth(1)
                c.rect(ml, ly - i * 14, cw, 12, stroke=1, fill=1)
                c.setFillColor(black)
                c.setFont("Helvetica-Bold", 9.5)
                c.drawString(ml + cw + 6, ly - i * 14 + 2.5, lab)
            return ly - 30
        c.setFont("Helvetica-Bold", 11)
        c.drawString(ml, top - 10, f"Calendrier des alternances — {(nom or '').upper()} {prenom or ''} — {cal.titre}")
        return top - 30

    y = entete(True)
    annee_affichee = None
    for an, h, mois in _blocs(cal):
        n = max(5, *(len(x) for x in mois))
        besoin = (26 if annee_affichee != an else 0) + rh * (n + 1) + 14
        if y - besoin < 40:
            c.showPage()
            y = entete(False)
            annee_affichee = None
        if annee_affichee != an:
            c.setFont("Helvetica-Bold", 12)
            c.drawCentredString(W / 2, y - 12, f"Année {an}")
            y -= 24
            annee_affichee = an
        c.setLineWidth(1)
        for k in range(6):
            x = ml + k * cw
            c.setStrokeColor(black)
            c.setFillColor(HexColor("#FFFFFF"))
            c.rect(x, y - rh, cw, rh, stroke=1, fill=0)
            c.setFont("Helvetica-Bold", 8)
            c.setFillColor(black)
            c.drawCentredString(x + cw / 2, y - rh + 4, MOIS[(0 if h == 1 else 6) + k])
            for j, s in enumerate(mois[k]):
                yy = y - rh * (j + 2)
                if s.groupe == cal.groupe:
                    c.setFillColor(couleur)
                    c.rect(x, yy, cw, rh, stroke=0, fill=1)
                c.setFillColor(black)
                c.setFont("Helvetica", 8)
                c.drawString(x + 3, yy + 4, s.libelle)
            c.rect(x, y - rh * (n + 1), cw, rh * n, stroke=1, fill=0)
        y -= rh * (n + 1) + 14
    c.setFont("Helvetica", 7)
    c.setFillColor(HexColor("#5B6778"))
    c.drawCentredString(W / 2, 24, "C.F.I. Méditerranée - 57 rue Dragon, 13006 Marseille - 04.91.59.88.26 - c.f.i.med@wanadoo.fr")
    c.showPage()
    c.save()
    return chemin
