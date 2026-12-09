"""Convention + Mandat — modèles DOCX (remplacement XML, jamais from scratch)."""

from __future__ import annotations

import re
import shutil
import zipfile
from datetime import date, timedelta
from pathlib import Path

from app.echeancier import calculer_echeancier

from app.config_loader import MODELES_DIR


def _fmt(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    day = min(
        d.day,
        [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1],
    )
    return date(y, m, day)


def _npec_prorata(npec_annuel: float, debut: date, fin: date) -> float:
    jours = max(1, (fin - debut).days + 1)
    return round((npec_annuel / 365.0) * jours, 2)


def _money_fr(v: float) -> str:
    s = f"{v:,.2f}".replace(",", " ").replace(".", ",")
    return f"{s} €"


def _xml_escape(text: str) -> str:
    """Escape text for Word XML text nodes."""
    if text is None:
        return ""
    s = str(text)
    s = s.replace("&", "&" + "amp;")
    s = s.replace("<", "&" + "lt;")
    s = s.replace(">", "&" + "gt;")
    s = s.replace('"', "&" + "quot;")
    return s


def _sanitize_xml_entities(xml: str) -> str:
    """Replace invalid HTML-like entities (e.g. uppercase &APOS;) that crash lxml."""
    pairs = [
        ("&" + "APOS;", "'"),
        ("&" + "apos;", "'"),
        ("&" + "NBSP;", " "),
        ("&" + "nbsp;", " "),
        ("&" + "RSQUO;", "’"),
        ("&" + "rsquo;", "’"),
        ("&" + "LSQUO;", "‘"),
        ("&" + "lsquo;", "‘"),
        ("&" + "RDQUO;", "”"),
        ("&" + "rdquo;", "”"),
        ("&" + "LDQUO;", "“"),
        ("&" + "ldquo;", "“"),
        ("&" + "MDASH;", "—"),
        ("&" + "mdash;", "—"),
        ("&" + "NDASH;", "–"),
        ("&" + "ndash;", "–"),
    ]
    for bad, good in pairs:
        if bad in xml:
            xml = xml.replace(bad, good)

    def _upper_ent(m: re.Match) -> str:
        name = m.group(1)
        mapping = {
            "APOS": "'",
            "NBSP": " ",
            "AMP": "&" + "amp;",
            "LT": "&" + "lt;",
            "GT": "&" + "gt;",
            "QUOT": "&" + "quot;",
        }
        return mapping.get(name, "'")

    return re.sub(r"&([A-Z][A-Z0-9]+);", _upper_ent, xml)




def _rewrite_paragraphs(
    xml: str,
    *,
    exact: list[tuple[str, str]],
    partial: list[tuple[str, str]],
) -> str:
    """exact = égalité stricte de paragraphe ; partial = sous-chaîne."""

    def process_para(m: re.Match) -> str:
        p = m.group(0)
        runs = list(re.finditer(r"(<w:t[^>]*>)([^<]*)(</w:t>)", p))
        if not runs:
            return p
        full = "".join(r.group(2) for r in runs)
        new_full = full
        changed = False

        for old, new in exact:
            if full == old:
                new_full = new
                changed = True
                break

        if not changed:
            for old, new in partial:
                if old and old in new_full:
                    new_full = new_full.replace(old, new)
                    changed = True

        if not changed:
            return p

        safe = _xml_escape(new_full)
        parts: list[str] = []
        last = 0
        for i, r in enumerate(runs):
            parts.append(p[last : r.start()])
            if i == 0:
                open_tag = r.group(1)
                if (safe[:1] in " \t\xa0" or safe[-1:] in " \t\xa0") and "xml:space" not in open_tag:
                    open_tag = open_tag[:-1] + ' xml:space="preserve">'
                parts.append(open_tag + safe + r.group(3))
            else:
                parts.append(r.group(1) + r.group(3))
            last = r.end()
        parts.append(p[last:])
        return "".join(parts)

    return re.sub(r"<w:p[ >].*?</w:p>", process_para, xml, flags=re.DOTALL)


def _fill_npec_table(xml: str, rows: list[tuple[str, str, str, str]]) -> str:
    try:
        from lxml import etree
    except ImportError:
        return xml

    NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    xml = _sanitize_xml_entities(xml)
    try:
        root = etree.fromstring(xml.encode("utf-8"))
    except etree.XMLSyntaxError:
        parser = etree.XMLParser(recover=True, resolve_entities=False)
        root = etree.fromstring(xml.encode("utf-8"), parser=parser)
    tables = root.findall(".//w:tbl", NS)
    if not tables:
        return xml

    import copy

    tbl = tables[0]
    trs = tbl.findall("./w:tr", NS)
    # Plus d'échéances que de lignes dans le modèle : copie conforme de la dernière ligne (même style)
    while len(trs) - 1 < len(rows) and len(trs) > 1:
        clone = copy.deepcopy(trs[-1])
        trs[-1].addnext(clone)
        trs = tbl.findall("./w:tr", NS)
    # Lignes du modèle non utilisées : on efface seulement le texte (mise en forme intacte)
    for tr in trs[len(rows) + 1:]:
        for t in tr.findall(".//w:t", NS):
            t.text = ""
    for i, values in enumerate(rows):
        ri = i + 1
        if ri >= len(trs):
            break
        tcs = trs[ri].findall("./w:tc", NS)
        for ci, val in enumerate(values):
            if ci >= len(tcs):
                break
            ts = tcs[ci].findall(".//w:t", NS)
            if ts:
                ts[0].text = val
                for extra in ts[1:]:
                    extra.text = ""
            else:
                p = tcs[ci].find("./w:p", NS)
                if p is None:
                    p = etree.SubElement(tcs[ci], f"{W}p")
                r = etree.SubElement(p, f"{W}r")
                t = etree.SubElement(r, f"{W}t")
                t.text = val

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def _pack_docx(template: Path, output: Path, xml: str) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(template, output)
    with zipfile.ZipFile(output, "r") as zin:
        others = {n: zin.read(n) for n in zin.namelist() if n != "word/document.xml"}
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zout:
        for name, content in others.items():
            zout.writestr(name, content)
        zout.writestr("word/document.xml", xml.encode("utf-8"))
    return output


def generate_convention(data: dict, output_path: Path | str) -> Path:
    """
    Convention TFP — cadres employeur / apprenti, diplôme, dates, heures, NPEC + échéances.
    """
    template = MODELES_DIR / "convention_formation.docx"
    output_path = Path(output_path)

    denom = (data.get("employeur_denomination") or "").strip()
    siret = (data.get("employeur_siret") or "").strip().replace(" ", "")
    if len(siret) == 14 and siret.isdigit():
        siret_fmt = f"{siret[:3]} {siret[3:6]} {siret[6:9]} {siret[9:12]} {siret[12:]}"
    else:
        siret_fmt = siret

    rep = (data.get("employeur_representant") or "").strip()
    if rep and not rep.lower().startswith(("monsieur", "madame", "m.", "mme")):
        rep_line = f"Monsieur {rep}"
    elif rep:
        rep_line = rep
    else:
        rep_line = "Monsieur"

    qualite = (data.get("employeur_qualite") or data.get("maitre_emploi") or "Gérant").strip()
    adresse = (data.get("employeur_adresse") or "").strip()
    if not adresse:
        adresse = " ".join(
            p
            for p in [
                data.get("employeur_num_voie") or "",
                data.get("employeur_voie") or "",
                data.get("employeur_cp") or "",
                data.get("employeur_commune") or "",
            ]
            if p
        ).strip()
    tel = (data.get("employeur_tel") or "").strip()
    mail = (data.get("employeur_mail") or "").strip()
    idcc = (data.get("employeur_idcc") or "1979").strip()
    opco = (data.get("opco") or "AKTO").strip()

    app_nom = (data.get("apprenti_nom") or "").strip().upper()
    app_prenom = (data.get("apprenti_prenom") or "").strip()
    app_dn = data.get("apprenti_dn")
    if isinstance(app_dn, date):
        app_dn_s = _fmt(app_dn)
    else:
        j, m, a = data.get("apprenti_dn_j"), data.get("apprenti_dn_m"), data.get("apprenti_dn_a")
        app_dn_s = f"{j}/{m}/{a}" if j and m and a else ""
    app_nir = (data.get("apprenti_nir") or "").strip()
    app_addr = " ".join(
        p
        for p in [
            data.get("apprenti_num_voie") or "",
            data.get("apprenti_voie") or "",
            data.get("apprenti_cp") or "",
            data.get("apprenti_commune") or "",
        ]
        if p
    ).strip()
    app_tel = (data.get("apprenti_tel") or "").strip()

    intitule = (data.get("diplome_intitule") or "Titre à Finalité Professionnelle Commis de Cuisine").strip()
    intitule_box = intitule.upper().replace("À", "A").replace("É", "E").replace("È", "E")
    if "RNCP" not in intitule_box:
        intitule_box = f"{intitule_box} RNCP {data.get('diplome_rncp') or '37859'}"
    code_raw = (data.get("diplome_code") or "56X22103").replace(" ", "")
    if len(code_raw) == 8:
        code_dip_fmt = f"{code_raw[:3]} {code_raw[3:6]} {code_raw[6:]}"
    else:
        code_dip_fmt = data.get("diplome_code") or "56X 221 03"

    debut_form = data.get("formation_debut")
    fin_form = data.get("formation_fin")
    debut_ctr = data.get("contrat_debut")
    fin_ctr = data.get("contrat_fin")
    if not isinstance(debut_form, date):
        debut_form = debut_ctr if isinstance(debut_ctr, date) else date.today()
    if not isinstance(fin_form, date):
        fin_form = fin_ctr if isinstance(fin_ctr, date) else debut_form
    if not isinstance(debut_ctr, date):
        debut_ctr = debut_form
    if not isinstance(fin_ctr, date):
        fin_ctr = fin_form

    heures = str(data.get("formation_heures") or "420")
    heures_dist = str(data.get("formation_heures_distance") or "0")
    npec = float(data.get("npec_annuel") or 8094)
    # Échéancier de prise en charge OPCO identique à la calculatrice AKTO (règles 07/2025)
    ech = calculer_echeancier(
        npec, debut_ctr, fin_ctr,
        cout_cfa_total=float(data.get("cout_cfa_total") or 0) or None,
        participation=float(data.get("participation_employeur") or 0),
    )
    date_sig = data.get("date_signature") or _fmt(date.today())
    npec_txt = str(int(npec)) if npec == int(npec) else str(npec)

    with zipfile.ZipFile(template, "r") as zin:
        xml = zin.read("word/document.xml").decode("utf-8")

    # Libellés vides — égalité stricte de paragraphe (textbox + corps = 2×)
    exact: list[tuple[str, str]] = [
        ("Nom de l’entreprise\xa0: ", f"Nom de l’entreprise\xa0: {denom}"),
        ("Nom de l’entreprise\xa0:", f"Nom de l’entreprise\xa0: {denom}"),
        ("SIRET\xa0: ", f"SIRET\xa0: {siret_fmt}"),
        ("SIRET\xa0:", f"SIRET\xa0: {siret_fmt}"),
        ("Représentée par\xa0: Monsieur ", f"Représentée par\xa0: {rep_line}"),
        ("Représentée par\xa0: Monsieur", f"Représentée par\xa0: {rep_line}"),
        ("En qualité de\xa0: ", f"En qualité de\xa0: {qualite}"),
        ("En qualité de\xa0:", f"En qualité de\xa0: {qualite}"),
        ("Adresse complète siège social\xa0: ", f"Adresse complète siège social\xa0: {adresse}"),
        ("Adresse complète siège social\xa0:", f"Adresse complète siège social\xa0: {adresse}"),
        ("Coordonnées téléphoniques\xa0: ", f"Coordonnées téléphoniques\xa0: {tel}"),
        ("Coordonnées téléphoniques\xa0:", f"Coordonnées téléphoniques\xa0: {tel}"),
        ("Coordonnées mail\xa0: ", f"Coordonnées mail\xa0: {mail}"),
        ("Coordonnées mail\xa0:", f"Coordonnées mail\xa0: {mail}"),
        ("Code IDCC\xa0: 1979", f"Code IDCC\xa0: {idcc}"),
        ("NOM : ", f"NOM : {app_nom}"),
        ("NOM :", f"NOM : {app_nom}"),
        ("Prénom :", f"Prénom : {app_prenom}"),
        ("Prénom : ", f"Prénom : {app_prenom}"),
        ("Date de naissance :", f"Date de naissance : {app_dn_s}"),
        ("Date de naissance : ", f"Date de naissance : {app_dn_s}"),
        ("N° Sécurité sociale : ", f"N° Sécurité sociale : {app_nir}"),
        ("N° Sécurité sociale :", f"N° Sécurité sociale : {app_nir}"),
        ("Adresse complète :", f"Adresse complète : {app_addr}"),
        ("Adresse complète : ", f"Adresse complète : {app_addr}"),
        ("Coordonnées téléphoniques :\xa0", f"Coordonnées téléphoniques : {app_tel}"),
        ("Coordonnées téléphoniques : ", f"Coordonnées téléphoniques : {app_tel}"),
        ("Coordonnées téléphoniques :", f"Coordonnées téléphoniques : {app_tel}"),
    ]

    partial: list[tuple[str, str]] = [
        (
            "TITRE A FINALITE PROFESSIONNELLE COMMIS DE CUISINE RNCP 37859",
            intitule_box,
        ),
        ("Code diplôme\xa0: 56X 221 03", f"Code diplôme\xa0: {code_dip_fmt}"),
        (
            "La formation aura lieu du 08/07/2025 au 07/07/2026 pour une durée totale de formation de 420 heures en présentiel et 0h en distanciel.",
            f"La formation aura lieu du {_fmt(debut_form)} au {_fmt(fin_form)} pour une durée totale de formation de {heures} heures en présentiel et {heures_dist}h en distanciel.",
        ),
        (
            "soit le 02/07/2025 et pour la durée du contrat, soit jusqu’au 01/07//2026",
            f"soit le {_fmt(debut_ctr)} et pour la durée du contrat, soit jusqu’au {_fmt(fin_ctr)}",
        ),
        (
            "soit le 02/07/2025 et pour la durée du contrat, soit jusqu'au 01/07//2026",
            f"soit le {_fmt(debut_ctr)} et pour la durée du contrat, soit jusqu'au {_fmt(fin_ctr)}",
        ),
        ("NPEC ANNUEL\xa0: 8094 €", f"NPEC ANNUEL\xa0: {npec_txt} €"),
        ("NPEC ANNUEL : 8094 €", f"NPEC ANNUEL : {npec_txt} €"),
        (
            "Fait à Marseille le 28/08/2024 en 3 exemplaires originaux.",
            f"Fait à Marseille le {date_sig} en 3 exemplaires originaux.",
        ),
        ("NOM DE L’OPCO : AKTO", f"NOM DE L’OPCO : {opco}"),
        ("  AKTO", f"  {opco}"),
    ]

    xml = _rewrite_paragraphs(xml, exact=exact, partial=partial)
    lignes = [(_fmt(e.date), _money_fr(e.montant), _money_fr(e.montant), "0") for e in ech.echeances]
    lignes.append(("TOTAL", _money_fr(ech.cout_total + ech.reste_a_charge), _money_fr(ech.prise_en_charge),
                   _money_fr(ech.reste_a_charge) if ech.reste_a_charge else "0"))
    xml = _fill_npec_table(xml, lignes)
    return _pack_docx(template, output_path, xml)


def generate_mandat(data: dict, output_path: Path | str) -> Path:
    template = MODELES_DIR / "mandat.docx"
    output_path = Path(output_path)

    entreprise = (data.get("employeur_denomination") or "").strip()
    adresse = (data.get("employeur_adresse") or "").strip()
    if not adresse:
        adresse = " ".join(
            p
            for p in [
                data.get("employeur_num_voie") or "",
                data.get("employeur_voie") or "",
                data.get("employeur_cp") or "",
                data.get("employeur_commune") or "",
            ]
            if p
        ).strip()

    representant = (data.get("employeur_representant") or "").strip()
    if representant and not representant.lower().startswith(("monsieur", "madame", "m.", "mme")):
        representant = f"Monsieur {representant}"
    opco = data.get("opco") or "AKTO"
    date_sig = data.get("date_signature") or _fmt(date.today())

    replacements = [
        ("\xa0: Le relais Corse", f"\xa0: {entreprise}"),
        (": 49 Avenue du Prado, 13006 Marseille", f": {adresse}" if adresse else ": 49 Avenue du Prado, 13006 Marseille"),
        (": Monsieur SHERIDAN Olivier ", f": {representant} " if representant else ": Monsieur SHERIDAN Olivier "),
        (": AKTO", f": {opco}"),
        ("Le relais Corse", entreprise),
        ("49 Avenue du Prado, 13006 Marseille", adresse if adresse else "49 Avenue du Prado, 13006 Marseille"),
        ("Monsieur SHERIDAN Olivier", representant if representant else "Monsieur SHERIDAN Olivier"),
        (
            "Fait en double exemplaire, à Marseille le\xa0:",
            f"Fait en double exemplaire, à Marseille le\xa0: {date_sig}",
        ),
        (
            "Fait en double exemplaire, à Marseille le :",
            f"Fait en double exemplaire, à Marseille le : {date_sig}",
        ),
    ]

    with zipfile.ZipFile(template, "r") as zin:
        xml = zin.read("word/document.xml").decode("utf-8")

    for old, new in replacements:
        if not old:
            continue
        safe_new = _xml_escape(new or "")
        if old in xml:
            xml = xml.replace(old, safe_new)
        old_nbsp = old.replace(" ", "\u00a0")
        if old_nbsp != old and old_nbsp in xml:
            xml = xml.replace(old_nbsp, safe_new)

    return _pack_docx(template, output_path, xml)
