"""
Extraction automatique depuis documents uploadés.

Priorité :
1. CERFA 10103 fillable (champs AcroForm) → mapping exact
2. Fiche récapitulative CFI (label / valeur ligne par ligne)
3. PDF / DOCX texte libre (heuristiques)
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import fitz

# Mapping CERFA field_id → clé métier
CERFA_FIELD_MAP: dict[str, str] = {
    "Zone de texte 8": "employeur_denomination",
    "Zone de texte 8_2": "employeur_siret",
    "Zone de texte 8_3": "employeur_type",
    "Zone de texte 8_4": "employeur_specifique",
    "Zone de texte 8_14": "employeur_num_voie",
    "Zone de texte 8_13": "employeur_voie",
    "Zone de texte 8_8": "employeur_complement",
    "Zone de texte 8_9": "employeur_cp",
    "Zone de texte 8_10": "employeur_commune",
    "Zone de texte 8_7": "employeur_ape",
    "Zone de texte 8_5": "employeur_effectif",
    "Zone de texte 8_11": "employeur_tel",
    "Zone de texte 8_12": "employeur_mail",
    "Zone de texte 8_6": "employeur_idcc",
    "Zone de texte 8_15": "apprenti_nom",
    "Zone de texte 8_16": "apprenti_nom_usage",
    "Zone de texte 8_17": "apprenti_prenom",
    "Zone de texte 8_18": "apprenti_nir",
    "Zone de texte 21_7": "apprenti_dn_j",
    "Zone de texte 21_8": "apprenti_dn_m",
    "Zone de texte 21_9": "apprenti_dn_a",
    "Zone de texte 8_26": "apprenti_dept_naissance",
    "Zone de texte 8_27": "apprenti_commune_naissance",
    "Zone de texte 8_33": "apprenti_nationalite",
    "Zone de texte 8_34": "apprenti_regime_social",
    "Zone de texte 8_19": "apprenti_num_voie",
    "Zone de texte 8_20": "apprenti_voie",
    "Zone de texte 8_21": "apprenti_complement",
    "Zone de texte 8_22": "apprenti_cp",
    "Zone de texte 8_23": "apprenti_commune",
    "Zone de texte 8_24": "apprenti_tel",
    "Zone de texte 8_25": "apprenti_mail",
    "Zone de texte 8_28": "apprenti_situation_avant",
    "Zone de texte 8_29": "apprenti_dernier_diplome",
    "Zone de texte 8_30": "apprenti_derniere_classe",
    "Zone de texte 8_31": "apprenti_intitule_diplome",
    "Zone de texte 8_32": "apprenti_diplome_eleve",
    "Zone de texte 8_35": "rep_nom",
    "Zone de texte 8_37": "rep_num_voie",
    "Zone de texte 8_36": "rep_voie",
    "Zone de texte 8_38": "rep_complement",
    "Zone de texte 8_39": "rep_cp",
    "Zone de texte 8_40": "rep_commune",
    "Zone de texte 8_41": "rep_mail",
    "Zone de texte 8_42": "maitre_nom",
    "Zone de texte 8_43": "maitre_prenom",
    "Zone de texte 21_4": "maitre_dn_j",
    "Zone de texte 21_5": "maitre_dn_m",
    "Zone de texte 21_6": "maitre_dn_a",
    "Zone de texte 8_44": "maitre_mail",
    "Zone de texte 8_45": "maitre_emploi",
    "Zone de texte 8_50": "maitre_diplome",
    "Zone de texte 8_52": "maitre_niveau_diplome",
    "Zone de texte 8_71": "contrat_type",
    "Zone de texte 8_70": "contrat_derogation",
    "Zone de texte 21_16": "contrat_conclusion_j",
    "Zone de texte 21_17": "contrat_conclusion_m",
    "Zone de texte 21_18": "contrat_conclusion_a",
    "Zone de texte 21_19": "contrat_debut_j",
    "Zone de texte 21_20": "contrat_debut_m",
    "Zone de texte 21_21": "contrat_debut_a",
    "Zone de texte 21_22": "contrat_pratique_j",
    "Zone de texte 21_23": "contrat_pratique_m",
    "Zone de texte 21_24": "contrat_pratique_a",
    "Zone de texte 21_10": "contrat_fin_j",
    "Zone de texte 21_11": "contrat_fin_m",
    "Zone de texte 21_12": "contrat_fin_a",
    "Zone de texte 8_68": "contrat_duree_h",
    "Zone de texte 8_69": "contrat_duree_min",
    "Zone de texte 8_77": "diplome_code_type",
    "Zone de texte 8_100": "diplome_intitule",
    "Zone de texte 8_75": "diplome_code",
    "Zone de texte 8_76": "diplome_rncp",
    "Zone de texte 21_25": "formation_debut_cfa_j",
    "Zone de texte 21_26": "formation_debut_cfa_m",
    "Zone de texte 21_27": "formation_debut_cfa_a",
    "Zone de texte 21_28": "formation_fin_examens_j",
    "Zone de texte 21_29": "formation_fin_examens_m",
    "Zone de texte 21_30": "formation_fin_examens_a",
    "Zone de texte 21_80": "formation_heures",
    "Zone de texte 8_102": "formation_heures_distance",
}

SKIP_VALUES = {
    "à compléter",
    "a completer",
    "non renseignées à ce jour",
    "non renseignée à ce jour",
    "non renseigné à ce jour",
    "non confirmé à ce jour",
    "non confirme a ce jour",
    "-",
    "n/a",
    "nc",
}


def _is_skip(val: str) -> bool:
    v = (val or "").strip().lower()
    if not v:
        return True
    return v in SKIP_VALUES or v.startswith("à compléter") or v.startswith("a completer")


def _parse_date_parts(j: str, m: str, a: str) -> date | None:
    try:
        if j and m and a:
            return date(int(a), int(m), int(j))
    except ValueError:
        return None
    return None


def _parse_date_str(s: str) -> date | None:
    s = (s or "").strip()
    m = re.search(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", s)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def _clean_siret(v: str) -> str:
    digits = re.sub(r"\D", "", v or "")
    return digits[:14] if len(digits) >= 14 else digits


def _clean_nir(v: str) -> str:
    """NIR = 13 chiffres (sans clé). Accepte 15 chiffres (avec clé) ou espacés."""
    digits = re.sub(r"\D", "", v or "")
    if len(digits) >= 15:
        return digits[:13]  # retire la clé à 2 chiffres
    if len(digits) >= 13:
        return digits[:13]
    return digits


def _split_tel_mail(raw: str) -> tuple[str, str]:
    """Sépare '06.11.30.31.68 — mail@x.com' ou 'tel / mail' en (tel, mail)."""
    raw = (raw or "").strip()
    if not raw:
        return "", ""
    tel, mail = "", ""
    # emails d'abord
    emails = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", raw)
    if emails:
        mail = emails[0].strip()
        raw_wo = raw
        for e in emails:
            raw_wo = raw_wo.replace(e, " ")
    else:
        raw_wo = raw
    # téléphones FR
    phones = re.findall(r"(?:0[1-9](?:[\s.\-]?\d{2}){4})", raw_wo)
    if phones:
        tel = re.sub(r"[\s]", ".", phones[0].replace("-", "."))
        tel = re.sub(r"\.+", ".", tel)
    else:
        # reste non vide sans @
        rest = re.sub(r"[—–\-/|,;]+", " ", raw_wo).strip()
        rest = re.sub(r"\s+", " ", rest)
        if rest and "@" not in rest and re.search(r"\d", rest):
            tel = rest.replace(" ", ".")
    return tel, mail


def _parse_address(addr: str) -> dict[str, str]:
    """'26 rue du Jarret, 13004 Marseille' → num, voie, cp, commune."""
    addr = (addr or "").strip()
    # retire parenthèses type "(siège...)"
    addr = re.sub(r"\s*\([^)]*\)\s*$", "", addr).strip()
    out: dict[str, str] = {}
    m = re.match(
        r"^(\d{1,4}[a-zA-Z]?)\s+(.+?),\s*(\d{5})\s+(.+)$",
        addr,
    )
    if m:
        out["num"] = m.group(1)
        out["voie"] = m.group(2).strip()
        out["cp"] = m.group(3)
        out["commune"] = m.group(4).strip()
        return out
    m = re.match(r"^(\d{1,4}[a-zA-Z]?)\s+(.+?)\s+(\d{5})\s+(.+)$", addr)
    if m:
        out["num"] = m.group(1)
        out["voie"] = m.group(2).strip(" ,")
        out["cp"] = m.group(3)
        out["commune"] = m.group(4).strip()
        return out
    m = re.search(r"(\d{5})\s+([A-Za-zÀ-ÿ\- ]+)$", addr)
    if m:
        out["cp"] = m.group(1)
        out["commune"] = m.group(2).strip()
        rest = addr[: m.start()].strip(" ,")
        m2 = re.match(r"^(\d{1,4}[a-zA-Z]?)\s+(.+)$", rest)
        if m2:
            out["num"] = m2.group(1)
            out["voie"] = m2.group(2).strip()
        else:
            out["voie"] = rest
    return out


def _split_nom_prenom(full: str) -> tuple[str, str]:
    """
    'SOUALAH Mohammed' → (SOUALAH, Mohammed)
    'WILL Nicolas' → (WILL, Nicolas)
    Convention fiche : NOM en majuscules puis prénom.
    """
    full = (full or "").strip()
    full = re.sub(r"^(M\.|Mme|Mr|Monsieur|Madame)\s+", "", full, flags=re.I).strip()
    parts = full.split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0].upper(), ""
    # Si premier mot tout en majuscules → nom de famille
    if parts[0].isupper() or parts[0] == parts[0].upper():
        return parts[0].upper(), " ".join(parts[1:])
    # Sinon dernier mot = nom
    return parts[-1].upper(), " ".join(parts[:-1])


def _label_value_pairs(text: str) -> dict[str, str]:
    """
    Transforme un texte type fiche récap en dict label→valeur.
    Format dominant : label sur une ligne, valeur sur la suivante.
    """
    lines = [ln.strip() for ln in text.replace("\u00a0", " ").splitlines()]
    lines = [ln for ln in lines if ln]
    pairs: dict[str, str] = {}
    i = 0
    while i < len(lines):
        lab = lines[i]
        # Section headers "1. Employeur"
        if re.match(r"^\d+\.\s+\S", lab):
            i += 1
            continue
        # Label: value same line
        if ":" in lab and not re.match(r"^\d", lab):
            left, right = lab.split(":", 1)
            if right.strip() and len(left) < 60:
                pairs[left.strip().lower()] = right.strip()
                i += 1
                continue
        # Next line is value
        if i + 1 < len(lines):
            nxt = lines[i + 1]
            # ne pas prendre un autre label comme valeur
            looks_like_label = (
                re.match(r"^\d+\.\s", nxt)
                or (
                    len(nxt) < 55
                    and nxt[0].isupper()
                    and not re.search(r"\d{5}", nxt)
                    and nxt.lower()
                    in {
                        "raison sociale",
                        "siret",
                        "adresse complète",
                        "adresse",
                        "code ape / naf",
                        "effectif",
                        "code idcc (convention collective)",
                        "nom + qualité du représentant",
                        "téléphone / email",
                        "nom + prénom",
                        "date et lieu de naissance",
                        "nationalité",
                        "nir (13 chiffres)",
                        "situation avant le contrat",
                        "handicap / rqth (oui/non)",
                        "représentant légal (mineur)",
                        "date de naissance",
                        "emploi occupé",
                        "diplôme / niveau de qualification",
                        "type de contrat",
                        "date de conclusion",
                        "date de début d'exécution",
                        "date de fin",
                        "durée du contrat (en mois)",
                        "lieu d'exécution",
                        "durée hebdomadaire de travail",
                        "intitulé exact du diplôme / titre",
                        "code diplôme / rncp",
                        "organisme de formation",
                        "uai",
                        "nombre d'heures de formation",
                        "dates de début et fin de formation",
                        "npec (niveau de prise en charge)",
                    }
                )
            )
            if not looks_like_label:
                pairs[lab.lower()] = nxt
                i += 2
                continue
        i += 1
    return pairs


def _get(pairs: dict[str, str], *keys: str) -> str:
    for k in keys:
        for pk, pv in pairs.items():
            if pk == k or pk.startswith(k):
                if not _is_skip(pv):
                    return pv.strip()
    return ""


# ─── CERFA fillable ───────────────────────────────────────────────────────


def extract_cerfa_fillable(pdf_path: Path | str) -> dict[str, Any]:
    doc = fitz.open(pdf_path)
    raw: dict[str, str] = {}
    checks: dict[str, bool] = {}
    for page in doc:
        for w in page.widgets() or []:
            name = w.field_name or ""
            val = w.field_value
            if w.field_type_string == "CheckBox":
                checks[name] = bool(val) and val not in ("Off", False, "No", "")
                continue
            if val is None or val in ("", "Off", False):
                continue
            raw[name] = str(val).strip()
    doc.close()

    out: dict[str, Any] = {"_source": "cerfa_fillable", "_fields_lus": len(raw)}
    for fid, key in CERFA_FIELD_MAP.items():
        if fid in raw and raw[fid]:
            out[key] = raw[fid]

    if checks.get("Case #C3#A0 cocher 3"):
        out["apprenti_sexe"] = "M"
    elif checks.get("Case #C3#A0 cocher 4"):
        out["apprenti_sexe"] = "F"

    if "employeur_siret" in out:
        out["employeur_siret"] = _clean_siret(out["employeur_siret"])
    if "apprenti_nir" in out:
        out["apprenti_nir"] = _clean_nir(out["apprenti_nir"])

    dn = _parse_date_parts(out.get("apprenti_dn_j", ""), out.get("apprenti_dn_m", ""), out.get("apprenti_dn_a", ""))
    if dn:
        out["apprenti_dn"] = dn
    mdn = _parse_date_parts(out.get("maitre_dn_j", ""), out.get("maitre_dn_m", ""), out.get("maitre_dn_a", ""))
    if mdn:
        out["maitre_dn"] = mdn

    for prefix, dest in [
        ("contrat_conclusion", "d_concl"),
        ("contrat_debut", "d_debut"),
        ("contrat_fin", "d_fin"),
        ("contrat_pratique", "d_pratique"),
        ("formation_debut_cfa", "d_cfa"),
        ("formation_fin_examens", "d_exam"),
    ]:
        d = _parse_date_parts(out.get(f"{prefix}_j", ""), out.get(f"{prefix}_m", ""), out.get(f"{prefix}_a", ""))
        if d:
            out[dest] = d

    if out.get("maitre_nom") and out.get("maitre_prenom"):
        out.setdefault("employeur_representant", f"{out['maitre_prenom']} {out['maitre_nom']}".strip())

    return out


def _is_cerfa_fillable(pdf_path: Path | str) -> bool:
    try:
        doc = fitz.open(pdf_path)
        names = set()
        for page in doc:
            for w in page.widgets() or []:
                if w.field_name:
                    names.add(w.field_name)
        doc.close()
        return "Zone de texte 8" in names and "Zone de texte 8_71" in names
    except Exception:
        return False


# ─── Fiche récapitulative CFI ─────────────────────────────────────────────


def is_fiche_recap(text: str) -> bool:
    t = text.upper()
    return "FICHE RÉCAPITULATIVE" in t or "FICHE RECAPITULATIVE" in t or (
        "1. EMPLOYEUR" in t and "2. APPRENTI" in t and "4. CONTRAT" in t
    )


def extract_fiche_recap(text: str) -> dict[str, Any]:
    """Parse dédié Fiche Récapitulative Contrat d'Apprentissage (format CFI)."""
    out: dict[str, Any] = {"_source": "fiche_recap"}
    pairs = _label_value_pairs(text)

    # ── Employeur ──
    denom = _get(pairs, "raison sociale")
    if denom:
        out["employeur_denomination"] = denom
    siret = _get(pairs, "siret")
    if siret:
        out["employeur_siret"] = _clean_siret(siret)

    addr = _get(pairs, "adresse complète", "adresse complete")
    if addr:
        a = _parse_address(addr)
        if a.get("num"):
            out["employeur_num_voie"] = a["num"]
        if a.get("voie"):
            out["employeur_voie"] = a["voie"]
        if a.get("cp"):
            out["employeur_cp"] = a["cp"]
        if a.get("commune"):
            out["employeur_commune"] = a["commune"]

    ape = _get(pairs, "code ape / naf", "code ape", "code naf")
    if ape:
        out["employeur_ape"] = re.sub(r"\s+", "", ape).upper()

    eff = _get(pairs, "effectif")
    if eff:
        m = re.search(r"(\d+)", eff)
        if m:
            out["employeur_effectif"] = m.group(1)

    idcc = _get(pairs, "code idcc")
    if idcc:
        m = re.search(r"(\d{3,4})", idcc)
        if m:
            out["employeur_idcc"] = m.group(1)

    rep = _get(pairs, "nom + qualité du représentant", "nom + qualite du representant")
    if rep:
        # "WILL Nicolas — Gérant"
        parts = re.split(r"\s*[—–\-]\s*", rep, maxsplit=1)
        out["employeur_representant"] = parts[0].strip()
        if len(parts) > 1:
            out["employeur_qualite"] = parts[1].strip()
            out["maitre_emploi"] = parts[1].strip()

    telmail = _get(pairs, "téléphone / email", "telephone / email", "téléphone", "email", "courriel")
    if telmail:
        t, m = _split_tel_mail(telmail)
        if t:
            out["employeur_tel"] = t
        if m:
            out["employeur_mail"] = m
            out.setdefault("maitre_mail", m)

    # ── Apprenti ──
    np = _get(pairs, "nom + prénom", "nom + prenom")
    # Attention : la paire "nom + prénom" apparaît 2× (apprenti + maître).
    # _label_value_pairs garde la dernière → on reparse par sections.
    sections = _split_sections(text)

    app_pairs = _label_value_pairs(sections.get("apprenti", ""))
    emp_pairs = _label_value_pairs(sections.get("employeur", ""))
    mai_pairs = _label_value_pairs(sections.get("maitre", ""))
    ctr_pairs = _label_value_pairs(sections.get("contrat", ""))
    form_pairs = _label_value_pairs(sections.get("formation", ""))
    rem_pairs = _label_value_pairs(sections.get("remuneration", ""))

    # Re-extract employeur from section (plus fiable)
    if emp_pairs:
        denom = _get(emp_pairs, "raison sociale") or denom
        if denom:
            out["employeur_denomination"] = denom
        siret = _get(emp_pairs, "siret")
        if siret:
            out["employeur_siret"] = _clean_siret(siret)
        addr = _get(emp_pairs, "adresse complète", "adresse complete")
        if addr:
            a = _parse_address(addr)
            for src, dst in [("num", "employeur_num_voie"), ("voie", "employeur_voie"), ("cp", "employeur_cp"), ("commune", "employeur_commune")]:
                if a.get(src):
                    out[dst] = a[src]
        ape = _get(emp_pairs, "code ape / naf", "code ape")
        if ape:
            out["employeur_ape"] = re.sub(r"\s+", "", ape).upper()
        eff = _get(emp_pairs, "effectif")
        if eff:
            m = re.search(r"(\d+)", eff)
            if m:
                out["employeur_effectif"] = m.group(1)
        idcc = _get(emp_pairs, "code idcc")
        if idcc:
            m = re.search(r"(\d{3,4})", idcc)
            if m:
                out["employeur_idcc"] = m.group(1)
        rep = _get(emp_pairs, "nom + qualité du représentant", "nom + qualite")
        if rep:
            parts = re.split(r"\s*[—–\-]\s*", rep, maxsplit=1)
            out["employeur_representant"] = parts[0].strip()
            if len(parts) > 1:
                out["employeur_qualite"] = parts[1].strip()
        telmail = _get(emp_pairs, "téléphone / email", "telephone / email", "téléphone", "email", "courriel")
        if telmail:
            t, m = _split_tel_mail(telmail)
            if t:
                out["employeur_tel"] = t
            if m:
                out["employeur_mail"] = m
                out.setdefault("maitre_mail", m)

    # Apprenti section
    np = _get(app_pairs, "nom + prénom", "nom + prenom")
    if np:
        nom, prenom = _split_nom_prenom(np)
        out["apprenti_nom"] = nom
        out["apprenti_prenom"] = prenom

    dln = _get(app_pairs, "date et lieu de naissance")
    if dln:
        d = _parse_date_str(dln)
        if d:
            out["apprenti_dn"] = d
        # "05/08/2008 à Oran (Algérie)"
        m = re.search(r"à\s+(.+)$", dln, re.I)
        if m:
            lieu = m.group(1).strip()
            out["apprenti_commune_naissance"] = lieu
            if re.search(r"alg[ée]rie|maroc|tunisie|étranger|etranger", lieu, re.I):
                out["apprenti_dept_naissance"] = "99"
                out["apprenti_nationalite"] = "3"
            else:
                # essayer département FR dans le texte
                out.setdefault("apprenti_dept_naissance", "")

    nat = _get(app_pairs, "nationalité", "nationalite")
    if nat:
        nlow = nat.lower()
        if "français" in nlow or "francaise" in nlow:
            out["apprenti_nationalite"] = "1"
        elif "ue" in nlow or "europé" in nlow:
            out["apprenti_nationalite"] = "2"
        elif "algér" in nlow or "etranger" in nlow or "étranger" in nlow:
            out["apprenti_nationalite"] = "3"

    app_addr = _get(app_pairs, "adresse")
    if app_addr:
        a = _parse_address(app_addr)
        for src, dst in [("num", "apprenti_num_voie"), ("voie", "apprenti_voie"), ("cp", "apprenti_cp"), ("commune", "apprenti_commune")]:
            if a.get(src):
                out[dst] = a[src]

    nir = _get(app_pairs, "nir (13 chiffres)", "nir")
    if nir:
        out["apprenti_nir"] = _clean_nir(nir)

    telmail = _get(app_pairs, "téléphone / email", "telephone / email", "téléphone", "email", "courriel")
    if telmail and not _is_skip(telmail):
        t, m = _split_tel_mail(telmail)
        if t:
            out["apprenti_tel"] = t
        if m:
            out["apprenti_mail"] = m

    sit = _get(app_pairs, "situation avant le contrat")
    if sit:
        if re.search(r"scolaire", sit, re.I):
            out["apprenti_situation_avant"] = "1"
        out["apprenti_intitule_diplome"] = sit[:80] if "diplôme" in sit.lower() or "aucun" in sit.lower() else out.get("apprenti_intitule_diplome", "")
        if re.search(r"aucun diplôme|3[eè]me|3eme", sit, re.I):
            out["apprenti_dernier_diplome"] = "13"
            out["apprenti_diplome_eleve"] = "13"
            out["apprenti_derniere_classe"] = "40"
            out["apprenti_intitule_diplome"] = "aucun diplome ni titre preparé"

    rep_leg = _get(app_pairs, "représentant légal (mineur)", "representant legal")
    if rep_leg:
        # "Mme TAYEB Mamar — 23 Bd Mirabeau, 13003 Marseille"
        parts = re.split(r"\s*[—–\-]\s*", rep_leg, maxsplit=1)
        out["rep_nom"] = re.sub(r"^(M\.|Mme|Mr|Monsieur|Madame)\s+", "", parts[0], flags=re.I).strip()
        if len(parts) > 1:
            a = _parse_address(parts[1])
            if a.get("num"):
                out["rep_num_voie"] = a["num"]
            if a.get("voie"):
                out["rep_voie"] = a["voie"]
            if a.get("cp"):
                out["rep_cp"] = a["cp"]
            if a.get("commune"):
                out["rep_commune"] = a["commune"]

    # ── Maître ──
    mnp = _get(mai_pairs, "nom + prénom", "nom + prenom")
    if mnp:
        nom, prenom = _split_nom_prenom(mnp)
        out["maitre_nom"] = nom
        out["maitre_prenom"] = prenom
    mdn = _get(mai_pairs, "date de naissance")
    if mdn:
        d = _parse_date_str(mdn)
        if d:
            out["maitre_dn"] = d
    emp = _get(mai_pairs, "emploi occupé", "emploi occupe")
    if emp:
        out["maitre_emploi"] = emp
    dip = _get(mai_pairs, "diplôme / niveau de qualification", "diplome / niveau")
    if dip:
        out["maitre_diplome"] = dip.split("/")[0].strip()

    # ── Contrat ──
    tc = _get(ctr_pairs, "type de contrat")
    if tc:
        m = re.search(r"\b(\d{2})\b", tc)
        if m:
            out["contrat_type"] = m.group(1)
    for label, key in [
        ("date de conclusion", "d_concl"),
        ("date de début d'exécution", "d_debut"),
        ("date de debut d'execution", "d_debut"),
        ("date de début", "d_debut"),
        ("date de fin", "d_fin"),
    ]:
        v = _get(ctr_pairs, label)
        if v:
            d = _parse_date_str(v)
            if d:
                out[key] = d
    if out.get("d_debut"):
        out.setdefault("d_pratique", out["d_debut"])

    duree = _get(ctr_pairs, "durée hebdomadaire de travail", "duree hebdomadaire")
    if duree:
        m = re.search(r"(\d{1,2})\s*h\s*(\d{0,2})", duree, re.I)
        if m:
            out["contrat_duree_h"] = m.group(1)
            out["contrat_duree_min"] = (m.group(2) or "00").zfill(2)

    # ── Formation ──
    inti = _get(form_pairs, "intitulé exact du diplôme / titre", "intitule exact")
    if inti:
        out["diplome_intitule"] = inti
        if "tfp" in inti.lower() or "commis" in inti.lower():
            out["diplome_code_type"] = "38"
            out["diplome_code"] = out.get("diplome_code") or "56X22103"

    rncp = _get(form_pairs, "code diplôme / rncp", "code diplome / rncp")
    if rncp:
        m = re.search(r"(\d{4,6})", rncp)
        if m:
            out["diplome_rncp"] = m.group(1)

    heures = _get(form_pairs, "nombre d'heures de formation")
    if heures:
        m = re.search(r"(\d{3,4})", heures)
        if m:
            out["formation_heures"] = m.group(1)

    # Dates formation si renseignées
    df = _get(form_pairs, "dates de début et fin de formation", "dates de debut et fin")
    if df and not _is_skip(df):
        dates = re.findall(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}", df)
        if len(dates) >= 1:
            d0 = _parse_date_str(dates[0])
            if d0:
                out["d_cfa"] = d0
        if len(dates) >= 2:
            d1 = _parse_date_str(dates[1])
            if d1:
                out["d_exam"] = d1

    # Si formation non renseignée : aligner sur dates contrat (mieux que "aujourd'hui")
    if "d_cfa" not in out and out.get("d_debut"):
        out["d_cfa"] = out["d_debut"]
    if "d_exam" not in out and out.get("d_fin"):
        out["d_exam"] = out["d_fin"]

    out.setdefault("employeur_type", "12")
    out.setdefault("employeur_specifique", "0")
    out.setdefault("apprenti_regime_social", "2")
    out.setdefault("contrat_type", "11")

    return {k: v for k, v in out.items() if v not in (None, "")}


def _split_sections(text: str) -> dict[str, str]:
    """Découpe le texte en sections numérotées de la fiche récap."""
    text = text.replace("\u00a0", " ")
    # Patterns de début de section
    markers = [
        (r"1\.\s*Employeur", "employeur"),
        (r"2\.\s*Apprenti", "apprenti"),
        (r"3\.\s*Ma[iî]tre", "maitre"),
        (r"4\.\s*Contrat", "contrat"),
        (r"5\.\s*Formation", "formation"),
        (r"6\.\s*R[ée]mun[ée]ration", "remuneration"),
    ]
    positions: list[tuple[int, str]] = []
    for pat, name in markers:
        m = re.search(pat, text, re.I)
        if m:
            positions.append((m.start(), name))
    positions.sort()
    sections: dict[str, str] = {}
    for i, (start, name) in enumerate(positions):
        end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
        sections[name] = text[start:end]
    return sections


# ─── Texte libre ──────────────────────────────────────────────────────────


def extract_pdf_text(pdf_path: Path | str) -> str:
    doc = fitz.open(pdf_path)
    parts = [page.get_text("text") or "" for page in doc]
    doc.close()
    return "\n".join(parts)


def extract_docx_text(docx_path: Path | str) -> str:
    import zipfile

    with zipfile.ZipFile(docx_path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    texts = re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml)
    return "\n".join(texts)


def extract_from_free_text(text: str, hint: str = "") -> dict[str, Any]:
    if is_fiche_recap(text):
        return extract_fiche_recap(text)

    out: dict[str, Any] = {"_source": f"texte:{hint or 'libre'}"}
    joined = text.replace("\u00a0", " ")

    m = re.search(r"\b(\d{3}\s?\d{3}\s?\d{3}\s?\d{5})\b", joined)
    if m:
        out["employeur_siret"] = _clean_siret(m.group(1))

    # NIR : compact ou espacé (1 08 08 99 393 758)
    compact = re.sub(r"\s", "", joined)
    m = re.search(r"(?:NIR|n°\s*séc|securite sociale|sécurité sociale)[^0-9]{0,20}([12]\d{12,14})", compact, re.I)
    if not m:
        m = re.search(r"\b([12]\d{12})(?:\d{2})?\b", compact)
    if not m:
        m = re.search(r"\b([12](?:[\s.]?\d){12,14})\b", joined)
    if m:
        out["apprenti_nir"] = _clean_nir(m.group(1))

    emails = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", joined)
    phones = re.findall(r"(?:0[1-9](?:[\s.\-]?\d{2}){4})", joined)
    if emails:
        out["employeur_mail"] = emails[0]
        if len(emails) > 1:
            out.setdefault("apprenti_mail", emails[1])
    if phones:
        out["employeur_tel"] = re.sub(r"[\s]", ".", phones[0].replace("-", "."))
        if len(phones) > 1:
            out.setdefault("apprenti_tel", re.sub(r"[\s]", ".", phones[1].replace("-", ".")))

    m = re.search(r"IDCC\s*[:\s]*(\d{3,4})", joined, re.I)
    if m:
        out["employeur_idcc"] = m.group(1)

    m = re.search(r"\b((?:SARL|SAS|EURL|SA|SCI|SASU)\s+[^\n,]{2,60})", joined, re.I)
    if m:
        out["employeur_denomination"] = m.group(1).strip()

    m = re.search(r"NPEC\s*(?:annuel)?\s*[:\s]*([0-9\s]+)", joined, re.I)
    if m:
        digits = re.sub(r"\D", "", m.group(1))
        if digits:
            out["npec_annuel"] = float(digits)

    return {k: v for k, v in out.items() if v not in (None, "")}


# ─── API publique ─────────────────────────────────────────────────────────


def extract_file(path: Path | str, original_name: str = "") -> dict[str, Any]:
    path = Path(path)
    name = (original_name or path.name).lower()
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        if _is_cerfa_fillable(path):
            data = extract_cerfa_fillable(path)
            data["_filename"] = original_name or path.name
            return data
        text = extract_pdf_text(path)
        if is_fiche_recap(text):
            data = extract_fiche_recap(text)
            data["_filename"] = original_name or path.name
            return data
        hint = "employeur" if any(x in name for x in ["employeur", "entreprise"]) else ""
        if any(x in name for x in ["apprenti", "candidat", "dossier"]):
            hint = "apprenti"
        data = extract_from_free_text(text, hint=hint)
        data["_filename"] = original_name or path.name
        data["_text_preview"] = text[:500]
        return data

    if suffix in (".docx", ".doc"):
        text = extract_docx_text(path)
        if is_fiche_recap(text):
            data = extract_fiche_recap(text)
        else:
            data = extract_from_free_text(text, hint=name)
        data["_filename"] = original_name or path.name
        return data

    return {"_error": f"Format non supporté: {suffix}", "_filename": original_name or path.name}


def merge_extractions(parts: list[dict[str, Any]]) -> dict[str, Any]:
    priority = {"cerfa_fillable": 0, "fiche_recap": 1}
    ordered = sorted(parts, key=lambda d: priority.get(d.get("_source", ""), 9))
    merged: dict[str, Any] = {"_sources": [], "_warnings": []}
    meta = {"_source", "_filename", "_fields_lus", "_text_preview", "_kind", "_error", "_warnings", "_sources", "_cerfa_keys"}
    locked: set[str] = set()

    for part in ordered:
        if part.get("_error"):
            merged["_warnings"].append(f"{part.get('_filename')}: {part['_error']}")
            continue
        src = part.get("_filename") or part.get("_source") or "?"
        merged["_sources"].append(f"{src} ({part.get('_source', '?')})")
        src_type = part.get("_source", "")
        for k, v in part.items():
            if k in meta or v in (None, ""):
                continue
            if k in locked and src_type not in ("cerfa_fillable", "fiche_recap"):
                continue
            merged[k] = v
            if src_type in ("cerfa_fillable", "fiche_recap"):
                locked.add(k)

    return merged


def to_form_demo(data: dict[str, Any]) -> dict[str, Any]:
    skip = {"_source", "_filename", "_fields_lus", "_text_preview", "_kind", "_error", "_warnings", "_sources"}
    demo = {k: v for k, v in data.items() if k not in skip and v not in (None, "")}
    if demo.get("apprenti_nir"):
        demo["apprenti_nir"] = _clean_nir(str(demo["apprenti_nir"]))
    # Sépare tél/mail collés dans un seul champ
    for prefix in ("employeur", "apprenti", "maitre", "rep"):
        tk, mk = f"{prefix}_tel", f"{prefix}_mail"
        if demo.get(tk) and "@" in str(demo[tk]):
            t, m = _split_tel_mail(str(demo[tk]))
            if t:
                demo[tk] = t
            if m and not demo.get(mk):
                demo[mk] = m
        if demo.get(mk) and re.search(r"0[1-9]", str(demo[mk])) and "@" in str(demo[mk]):
            t, m = _split_tel_mail(str(demo[mk]))
            if m:
                demo[mk] = m
            if t and not demo.get(tk):
                demo[tk] = t
    if not demo.get("employeur_representant") and demo.get("maitre_nom"):
        demo["employeur_representant"] = f"{demo.get('maitre_prenom', '')} {demo.get('maitre_nom', '')}".strip()
    # formation_heures en int pour number_input
    if "formation_heures" in demo:
        try:
            demo["formation_heures"] = int(demo["formation_heures"])
        except (TypeError, ValueError):
            pass
    if "npec_annuel" in demo:
        try:
            demo["npec_annuel"] = float(demo["npec_annuel"])
        except (TypeError, ValueError):
            pass
    return demo


def summarize_extraction(data: dict[str, Any]) -> list[tuple[str, str]]:
    labels = [
        ("employeur_denomination", "Employeur"),
        ("employeur_siret", "SIRET"),
        ("employeur_num_voie", "N° voie emp."),
        ("employeur_voie", "Voie emp."),
        ("employeur_cp", "CP emp."),
        ("employeur_commune", "Commune emp."),
        ("employeur_idcc", "IDCC"),
        ("employeur_tel", "Tél. employeur"),
        ("employeur_mail", "Mail employeur"),
        ("employeur_representant", "Représentant"),
        ("apprenti_nom", "Nom apprenti"),
        ("apprenti_prenom", "Prénom"),
        ("apprenti_nir", "NIR"),
        ("apprenti_dn", "Naissance"),
        ("apprenti_dept_naissance", "Dépt. naissance"),
        ("apprenti_commune_naissance", "Commune naissance"),
        ("apprenti_nationalite", "Nationalité"),
        ("apprenti_tel", "Tél. apprenti"),
        ("apprenti_num_voie", "N° voie app."),
        ("apprenti_voie", "Voie app."),
        ("rep_nom", "Rep. légal"),
        ("rep_voie", "Adresse rep."),
        ("maitre_nom", "Maître (nom)"),
        ("maitre_prenom", "Maître (prénom)"),
        ("maitre_dn", "Maître naissance"),
        ("maitre_emploi", "Emploi maître"),
        ("maitre_diplome", "Diplôme maître"),
        ("contrat_type", "Type contrat"),
        ("d_concl", "Conclusion"),
        ("d_debut", "Début contrat"),
        ("d_fin", "Fin contrat"),
        ("d_cfa", "Début formation CFA"),
        ("d_exam", "Fin examens"),
        ("diplome_intitule", "Diplôme"),
        ("diplome_rncp", "RNCP"),
        ("formation_heures", "Heures"),
        ("npec_annuel", "NPEC"),
    ]
    rows = []
    for key, lab in labels:
        v = data.get(key)
        if v is None or v == "":
            continue
        if isinstance(v, date):
            v = v.strftime("%d/%m/%Y")
        rows.append((lab, str(v)))
    return rows
