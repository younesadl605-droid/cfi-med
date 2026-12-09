"""
Calendrier de formation TFP (emploi du temps + feuilles d'émargement).

Reproduit exactement le classeur du CFI (modeles/edt/EDT_TFP.xlsx) :
  - fenêtre de 12 mois à partir de la date de départ (exclue à la fin) ;
  - exclus : jours fériés, tout le mois d'août, du 18 au 31 décembre ;
  - tous les jours « principaux » valides, complétés par des jours « complémentaires »
    répartis uniformément jusqu'à 60 jours (7 h par jour = 420 h).

Le classeur rempli garde ses formules (Excel recalcule à l'ouverture) ; les valeurs des onglets
visibles sont aussi écrites pour que les aperçus (mail, téléphone) affichent les bonnes dates.
"""
from __future__ import annotations

import calendar
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
MODELE_TFP = ROOT / "modeles" / "edt" / "EDT_TFP.xlsx"

JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
JOURS_OUVRES = JOURS[:5]
TOTAL_JOURS = 60
HEURES_JOUR = 7
NB_EMARGEMENTS = 20

# Libellé repris dans l'intitulé des émargements : « TFP - Lundi / Jeudi - commis de cuisine »
INTITULES_TFP = {
    "tfp_commis_cuisine": "commis de cuisine",
    "tfp_serveur": "serveur en restauration",
}


def est_tfp(formation_key: str | None) -> bool:
    return (formation_key or "") in INTITULES_TFP


def _paques(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mois = (h + l_ - 7 * m + 114) // 31
    jour = (h + l_ - 7 * m + 114) % 31 + 1
    return date(y, mois, jour)


def jours_feries(y: int) -> set[date]:
    p = _paques(y)
    return {date(y, 1, 1), date(y, 5, 1), date(y, 5, 8), date(y, 7, 14), date(y, 11, 1), date(y, 11, 11),
            date(y, 12, 25), p + timedelta(1), p + timedelta(39), p + timedelta(50)}


def _edate(d: date, mois: int) -> date:
    m = d.month - 1 + mois
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _num_jour(j: str | int) -> int:
    if isinstance(j, int):
        return j
    s = str(j).strip().lower()
    for i, nom in enumerate(JOURS, 1):
        if nom.lower() == s or nom.lower()[:3] == s[:3]:
            return i
    raise ValueError(f"Jour inconnu : {j}")


@dataclass
class Calendrier:
    depart: date
    jour_principal: str
    jour_complementaire: str
    principaux: list[date]
    complementaires: list[date]          # jours complémentaires retenus
    jours: list[date] = field(default_factory=list)

    @property
    def premier(self) -> date | None:
        return self.jours[0] if self.jours else None

    @property
    def dernier(self) -> date | None:
        return self.jours[-1] if self.jours else None

    @property
    def heures(self) -> int:
        return len(self.jours) * HEURES_JOUR

    def nom_jour(self, d: date) -> str:
        return JOURS[d.isoweekday() - 1]

    def as_dict(self) -> dict[str, Any]:
        return {
            "depart": self.depart.isoformat(), "jour_principal": self.jour_principal,
            "jour_complementaire": self.jour_complementaire,
            "premier": self.premier.isoformat() if self.premier else None,
            "dernier": self.dernier.isoformat() if self.dernier else None,
            "nb_jours": len(self.jours), "nb_principaux": len(self.principaux),
            "nb_complementaires": len(self.complementaires), "heures": self.heures,
            "jours": [{"date": d.isoformat(), "jour": self.nom_jour(d)} for d in self.jours],
        }


def calculer_calendrier(depart: date, jour_principal: str | int, jour_complementaire: str | int,
                        total: int = TOTAL_JOURS) -> Calendrier:
    jp, jc = _num_jour(jour_principal), _num_jour(jour_complementaire)
    if jp == jc:
        raise ValueError("Le jour principal et le jour complémentaire doivent être différents.")
    fin = _edate(depart, 12)
    feries = jours_feries(depart.year) | jours_feries(depart.year + 1)
    principaux: list[date] = []
    compl: list[date] = []
    for i in range(500):  # même plage que l'onglet Calcul (500 lignes)
        d = depart + timedelta(i)
        if d >= fin or d.month == 8 or (d.month == 12 and d.day >= 18) or d in feries:
            continue
        if d.isoweekday() == jp:
            principaux.append(d)
        elif d.isoweekday() == jc:
            compl.append(d)
    besoin = max(0, total - len(principaux))
    n_c = len(compl)
    # ROUNDUP(k × nC / besoin) pour k = 1..besoin (division entière exacte)
    rangs = {-(-k * n_c // besoin) for k in range(1, besoin + 1)} if besoin and n_c else set()
    retenus = [d for r, d in enumerate(compl, 1) if r in rangs]
    return Calendrier(depart, JOURS[jp - 1], JOURS[jc - 1], principaux, retenus, sorted(principaux + retenus))


# ─── Classeur Excel ───────────────────────────────────────────────────────────

def _serial(d: date) -> int:
    return (d - date(1899, 12, 30)).days


def _sheet_paths(z: zipfile.ZipFile) -> dict[str, str]:
    from lxml import etree

    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          "p": "http://schemas.openxmlformats.org/package/2006/relationships"}
    wb = etree.fromstring(z.read("xl/workbook.xml"))
    rels = etree.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    cible = {r.get("Id"): r.get("Target") for r in rels.xpath("//p:Relationship", namespaces=ns)}
    out = {}
    for s in wb.xpath("//m:sheets/m:sheet", namespaces=ns):
        t = cible[s.get(f"{{{ns['r']}}}id")].lstrip("/")
        out[s.get("name")] = t if t.startswith("xl/") else f"xl/{t}"
    return out


def _injecter_valeurs(data: bytes, valeurs: dict[str, dict[str, Any]]) -> bytes:
    """Écrit la valeur affichée des cellules à formule (sans toucher aux formules)."""
    from lxml import etree

    M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    src = zipfile.ZipFile(io.BytesIO(data))
    chemins = _sheet_paths(src)
    a_modifier = {chemins[f]: v for f, v in valeurs.items() if f in chemins}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            contenu = src.read(item.filename)
            if item.filename in a_modifier:
                root = etree.fromstring(contenu)
                cellules = {c.get("r"): c for c in root.iter(f"{{{M}}}c")}
                for ref, val in a_modifier[item.filename].items():
                    c = cellules.get(ref)
                    if c is None or c.find(f"{{{M}}}f") is None:
                        continue
                    for v in c.findall(f"{{{M}}}v"):
                        c.remove(v)
                    v = etree.SubElement(c, f"{{{M}}}v")
                    if isinstance(val, bool):
                        c.set("t", "b")
                        v.text = "1" if val else "0"
                    elif isinstance(val, (int, float)):
                        c.attrib.pop("t", None)
                        v.text = str(val)
                    else:
                        c.set("t", "str")
                        v.text = str(val)
                contenu = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            dst.writestr(item, contenu)
    return out.getvalue()


def generer_excel_tfp(cal: Calendrier, nom: str, prenom: str, formation_key: str, chemin: Path | str) -> Path:
    import openpyxl

    chemin = Path(chemin)
    intitule = INTITULES_TFP.get(formation_key, "commis de cuisine")
    wb = openpyxl.load_workbook(MODELE_TFP)
    p = wb["Paramètres"]
    p["B2"] = datetime(cal.depart.year, cal.depart.month, cal.depart.day)
    p["B5"] = cal.jour_principal
    p["B6"] = cal.jour_complementaire
    p["B13"] = (nom or "").upper()
    p["B14"] = prenom or ""
    p["B15"] = intitule

    # Feuilles d'émargement : n° k = jours principaux 3k-2..3k et complémentaires retenus 3k-2..3k
    nb_feuilles = max(-(-len(cal.principaux) // 3), -(-len(cal.complementaires) // 3))
    for i in range(1, NB_EMARGEMENTS + 1):
        ws = wb[f"Émargement {i:02d}"]
        ws.sheet_state = "visible" if i <= nb_feuilles else "hidden"
    edt = wb["Emploi du temps"]
    for ws in wb.worksheets:
        ws.sheet_view.tabSelected = ws is edt
    wb.active = wb.worksheets.index(edt)
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)

    nom_complet = f"{(nom or '').upper()} {prenom or ''}".strip()
    titre = f"TFP - {cal.jour_principal} / {cal.jour_complementaire} - {intitule}"
    v_edt: dict[str, Any] = {"C3": (nom or "").upper(), "C4": prenom or ""}
    for i in range(60):
        col_j, col_d, col_h = ("A", "B", "C") if i < 30 else ("E", "F", "G")
        r = 8 + (i % 30)
        if i < len(cal.jours):
            d = cal.jours[i]
            v_edt.update({f"{col_j}{r}": cal.nom_jour(d), f"{col_d}{r}": _serial(d), f"{col_h}{r}": HEURES_JOUR})
        else:
            v_edt.update({f"{col_j}{r}": "", f"{col_d}{r}": "", f"{col_h}{r}": ""})
    valeurs: dict[str, dict[str, Any]] = {
        "Paramètres": {"H2": _num_jour(cal.jour_principal), "H3": _num_jour(cal.jour_complementaire)},
        "Emploi du temps": v_edt,
    }
    for i in range(1, NB_EMARGEMENTS + 1):
        v = {"C3": titre, "A7": cal.jour_principal, "A16": cal.jour_complementaire, "A11": nom_complet, "A20": nom_complet}
        for j, col in enumerate(("B", "D", "F")):
            k = 3 * (i - 1) + j
            v[f"{col}8"] = _serial(cal.principaux[k]) if k < len(cal.principaux) else ""
            v[f"{col}17"] = _serial(cal.complementaires[k]) if k < len(cal.complementaires) else ""
        valeurs[f"Émargement {i:02d}"] = v
    chemin.write_bytes(_injecter_valeurs(buf.getvalue(), valeurs))
    return chemin


# ─── PDF de l'emploi du temps ─────────────────────────────────────────────────

def _logo_modele() -> bytes | None:
    try:
        with zipfile.ZipFile(MODELE_TFP) as z:
            noms = [n for n in z.namelist() if re.match(r"xl/media/image\d+\.(png|jpe?g)$", n)]
            return z.read(noms[0]) if noms else None
    except (OSError, KeyError, zipfile.BadZipFile):
        return None


def generer_pdf_edt(cal: Calendrier, nom: str, prenom: str, formation_label: str, chemin: Path | str) -> Path:
    from reportlab.lib.colors import HexColor, black
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    chemin = Path(chemin)
    W, H = A4
    c = canvas.Canvas(str(chemin), pagesize=A4)
    c.setTitle(f"Emploi du temps — {prenom} {nom}".strip())
    c.setAuthor("CFI Méditerranée")
    ml, top = 48, H - 50
    navy, gris, entete = HexColor("#0B2E4F"), HexColor("#5B6778"), HexColor("#E7EEF7")

    logo = _logo_modele()
    if logo:
        c.drawImage(ImageReader(io.BytesIO(logo)), W - ml - 62, top - 62, width=62, height=62 * 187 / 172,
                    mask="auto", preserveAspectRatio=True)
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(ml, top - 14, "Emploi du temps")
    c.setFont("Helvetica", 10)
    c.setFillColor(gris)
    c.drawString(ml, top - 30, f"{formation_label}  ·  {cal.jour_principal} (jour principal) / "
                               f"{cal.jour_complementaire} (jour complémentaire)")
    c.setFillColor(black)
    c.setFont("Helvetica", 11)
    y = top - 56
    for lab, val in (("NOM :", (nom or "").upper()), ("Prénom :", prenom or "")):
        c.drawString(ml + 50, y, lab)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(ml + 120, y, val)
        c.setFont("Helvetica", 11)
        y -= 16

    # Deux colonnes de 30 lignes : Jour | Date | Nombre d'heures
    y0 = y - 18
    rh = 17.5
    largeurs = [58, 92, 92]
    gap = 22
    tw = sum(largeurs)
    x_cols = [ml, ml + tw + gap]
    for b, x in enumerate(x_cols):
        c.setFillColor(entete)
        c.rect(x, y0 - rh, tw, rh, stroke=0, fill=1)
        c.setFillColor(navy)
        c.setFont("Helvetica-Bold", 9.5)
        xx = x
        for titre, w in zip(("Jour", "Date", "Nombre d'heures"), largeurs):
            c.drawString(xx + 5, y0 - rh + 5.5, titre)
            xx += w
        c.setFont("Helvetica", 9.5)
        c.setFillColor(black)
        for i in range(30):
            k = b * 30 + i
            ry = y0 - rh * (i + 2)
            if k < len(cal.jours):
                d = cal.jours[k]
                c.drawString(x + 5, ry + 5.5, cal.nom_jour(d))
                c.drawRightString(x + largeurs[0] + largeurs[1] - 6, ry + 5.5, d.strftime("%d/%m/%Y"))
                c.drawRightString(x + tw - 6, ry + 5.5, str(HEURES_JOUR))
        c.setStrokeColor(HexColor("#9AA8B8"))
        c.setLineWidth(0.6)
        for i in range(32):
            c.line(x, y0 - rh * i, x + tw, y0 - rh * i)
        xx = x
        for w in [0] + largeurs:
            xx += w
            c.line(xx, y0, xx, y0 - rh * 31)

    yb = y0 - rh * 31 - 24
    c.setFont("Helvetica", 10.5)
    c.drawString(ml, yb, "Horaires : 8h30-12h00   13h30-17h00")
    c.setFont("Helvetica-Bold", 10.5)
    c.drawRightString(x_cols[1] + tw, yb, f"TOTAL : {cal.heures} heures")
    if cal.premier and cal.dernier:
        c.setFont("Helvetica", 9.5)
        c.setFillColor(gris)
        c.drawString(ml, yb - 16, f"Du {cal.premier.strftime('%d/%m/%Y')} au {cal.dernier.strftime('%d/%m/%Y')} — "
                                  f"{len(cal.jours)} jours de formation au CFI Méditerranée")
    c.setFont("Helvetica", 7.5)
    c.setFillColor(gris)
    c.drawCentredString(W / 2, 34, "C.F.I. Méditerranée - 57 rue Dragon, 13006 Marseille - 04.91.59.88.26 - "
                                   "c.f.i.med@wanadoo.fr  ·  Déclaration d'existence n°93131026313")
    c.showPage()
    c.save()
    return chemin
