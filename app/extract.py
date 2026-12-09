"""
Extraction automatique depuis documents uploadés.

Priorité :
1. CERFA 10103 fillable (champs AcroForm) → mapping exact
2. Fiche récapitulative CFI (label / valeur ligne par ligne)
3. PDF / DOCX texte libre (heuristiques)
"""

from __future__ import annotations

import html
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
    "Zone de texte 8_54": "contrat_mode",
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
    "à déterminer",
    "a determiner",
    "sans objet",
    "-",
    "n/a",
    "nc",
}


def _is_skip(val: str) -> bool:
    v = (val or "").strip().lower()
    if not v:
        return True
    if v in SKIP_VALUES:
        return True
    if v.startswith("à compléter") or v.startswith("a completer"):
        return True
    if v.startswith("à déterminer") or v.startswith("a determiner"):
        return True
    if v.startswith("à communiquer") or v.startswith("a communiquer"):
        return True
    if v.startswith("à préciser") or v.startswith("a preciser") or v.startswith("a préciser"):
        return True
    if v.startswith("non communiqué") or v.startswith("non communique"):
        return True
    if v.startswith("non renseign") or v.startswith("non précisé") or v.startswith("non precise"):
        return True
    if v.startswith("à corriger") or v.startswith("a corriger"):
        return True
    if v.startswith("à confirmer") or v.startswith("a confirmer"):
        return True
    if v in {"à communiquer", "a communiquer", "à préciser", "a preciser"}:
        return True
    if "champ entièrement vide" in v or "champ vide sur le" in v:
        return True
    if v.startswith("champ texte"):
        return True
    # ⚠ seul sans contenu utile
    stripped = re.sub(r"^[⚠⚠️\s]+", "", v).strip()
    if not stripped:
        return True
    if stripped.startswith("champ") and "vide" in stripped:
        return True
    return False


def _strip_warn(val: str) -> str:
    """Retire préfixe ⚠ et guillemets décoratifs."""
    v = html.unescape((val or "").strip())
    v = re.sub(r"^[⚠⚠️\s]+", "", v).strip()
    for ch in ("\u00ab", "\u00bb", '"', "'"):
        v = v.strip(ch)
    return v.strip()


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
        return digits[:13]
    if len(digits) >= 13:
        return digits[:13]
    return digits


def _split_tel_mail(raw: str) -> tuple[str, str]:
    """Sépare tel et mail (tiret, slash, point médian)."""
    raw = html.unescape((raw or "").strip())
    if not raw:
        return "", ""
    emails = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", raw)
    mail = emails[0].strip() if emails else ""
    raw_wo = raw
    for e in emails:
        raw_wo = raw_wo.replace(e, " ")
    phones = re.findall(r"(?:0[1-9](?:[\s.\-\u00b7]?\d{2}){4})", raw_wo)
    tel = ""
    if phones:
        tel = re.sub(r"[\s\u00b7]", ".", phones[0].replace("-", "."))
        tel = re.sub(r"\.+", ".", tel).strip(".")
    else:
        rest = re.sub(r"[—–\-/|,;\u00b7]+", " ", raw_wo).strip()
        rest = re.sub(r"\s+", " ", rest)
        if rest and "@" not in rest and re.search(r"\d", rest):
            tel = rest.replace(" ", ".")
    return tel, mail


def _parse_address(addr: str) -> dict[str, str]:
    """'26 rue du Jarret, 13004 Marseille' → num, voie, cp, commune."""
    addr = html.unescape((addr or "").strip())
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
    full = html.unescape((full or "").strip())
    full = re.sub(r"^(M\.|Mme|Mr|Monsieur|Madame)\s+", "", full, flags=re.I).strip()
    parts = full.split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0].upper(), ""
    if parts[0].isupper() or parts[0] == parts[0].upper():
        return parts[0].upper(), " ".join(parts[1:])
    return parts[-1].upper(), " ".join(parts[:-1])


KNOWN_LABELS = {
    "raison sociale", "type de structure", "enseigne commerciale", "siret",
    "siret (établissement d'exécution)", "siret (etablissement d'execution)",
    "adresse complète", "adresse complete", "adresse",
    "code ape / naf", "code ape",
    "type d'employeur (code cerfa)", "type d'employeur",
    "employeur spécifique (code cerfa)", "employeur specifique (code cerfa)", "employeur spécifique",
    "effectif", "effectif total salariés", "effectif total salaries",
    "code idcc (convention collective)", "code idcc", "opco",
    "nom + qualité du représentant", "nom + qualite du representant",
    "responsable cité par le candidat", "responsable cite par le candidat",
    "direction de la société", "direction de la societe",
    "téléphone / email", "telephone / email", "téléphone", "telephone", "courriel", "email",
    "nom + prénom", "nom + prenom",
    "nom de naissance + premier prénom", "nom de naissance + premier prenom",
    "date et lieu de naissance", "date de naissance", "lieu de naissance", "sexe",
    "nationalité", "nationalite", "nationalité (code cerfa)", "nationalite (code cerfa)",
    "régime social", "regime social", "régime social (code cerfa)", "regime social (code cerfa)",
    "nir (13 chiffres)", "nir", "n° de sécurité sociale (nir)", "n° de securite sociale (nir)",
    "situation avant le contrat", "situation avant ce contrat",
    "handicap / rqth (oui/non)", "handicap / rqth",
    "représentant légal (mineur)", "representant legal (mineur)", "représentant légal",
    "représentant légal (apprenti mineur)", "éducatrice référente", "structure d'hébergement",
    "emploi occupé", "emploi occupe",
    "diplôme / niveau de qualification", "diplome / niveau de qualification",
    "diplôme ou titre le plus élevé obtenu", "diplome ou titre le plus eleve obtenu",
    "niveau de diplôme le plus élevé obtenu", "niveau de diplome le plus eleve obtenu",
    "type de contrat", "type de contrat (code cerfa)",
    "type de dérogation (code cerfa)", "type de derogation (code cerfa)",
    "date de conclusion", "date de début d'exécution", "date de debut d'execution",
    "date de début de formation pratique chez l'employeur",
    "date de fin", "date de fin de contrat",
    "durée du contrat (en mois)", "durée hebdomadaire de travail", "duree hebdomadaire de travail",
    "durée hebdomadaire du travail", "lieu d'exécution", "lieu d'execution",
    "intitulé exact du diplôme / titre", "intitule exact du diplome / titre",
    "intitulé précis", "intitule precis",
    "code diplôme / rncp", "code diplome / rncp", "code du diplôme", "code du diplome", "code rncp",
    "diplôme ou titre visé (code cerfa)", "diplome ou titre vise (code cerfa)",
    "organisme de formation", "dénomination du cfa responsable", "denomination du cfa responsable",
    "uai", "n° uai du cfa", "n° siret du cfa", "nombre d'heures de formation",
    "durée de la formation", "duree de la formation",
    "dates de début et fin de formation", "dates de formation", "dates de formation en cfa",
    "npec (niveau de prise en charge)",
    "dernier diplôme ou titre préparé", "dernier diplome ou titre prepare",
    "dernière classe / année suivie", "derniere classe / annee suivie",
    "intitulé précis du dernier diplôme ou titre préparé", "scolarité déclarée",
    "situation de famille", "sportif de haut niveau",
    "projet de création / reprise d'entreprise",
}


def _norm_label(lab: str) -> str:
    lab = html.unescape((lab or "").strip().lower())
    lab = lab.replace("\u00a0", " ")
    lab = re.sub(r"^[⚠⚠️\s]+", "", lab)
    lab = re.sub(r"\s+", " ", lab)
    return lab.strip()


def _is_known_label(lab: str) -> bool:
    n = _norm_label(lab)
    # "Code 01" / "Code 13" = VALEUR, pas label
    if re.match(r"^code\s*\d{1,3}\s*$", n):
        return False
    if re.match(r"^\d{1,3}\s*$", n):
        return False
    if re.match(r"^\d{1,2}\s*[—–\-]", n):
        return False
    if n in KNOWN_LABELS:
        return True
    for k in KNOWN_LABELS:
        if n.startswith(k) or k.startswith(n):
            if abs(len(n) - len(k)) < 40:
                return True
    if len(n) < 80 and not re.search(r"\d{5}", n) and not re.search(r"@|€", n):
        if n.endswith(":") or re.match(
            r"^(nom|date|code|type|adresse|téléphone|telephone|courriel|email|siret|nir|opco|effectif|nationalit|régime|regime|intitulé|intitule|diplôme|diplome|formation|situation|lieu|durée|duree|dernier|représentant|representant|emploi|niveau|direction|enseigne|éducatrice|structure)",
            n,
        ):
            if re.match(r"^code\s+\d", n):
                return False
            return True
    return False


def _label_value_pairs(text: str) -> dict[str, str]:
    """Label→valeur : tableaux Word/Markdown, « label : valeur », ou ligne suivante."""
    text = html.unescape((text or "").replace("\u00a0", " "))
    pairs: dict[str, str] = {}

    def _store(lab: str, val: str) -> None:
        lab_n = _norm_label(lab)
        val = (val or "").strip()
        if not lab_n or not val or lab_n.startswith("---"):
            return
        if lab_n in pairs and not _is_skip(pairs[lab_n]):
            return
        pairs[lab_n] = val

    # Tableaux markdown | label | valeur |
    for m in re.finditer(r"^\|\s*(.+?)\s*\|\s*(.*?)\s*\|?\s*$", text, re.M):
        left, right = m.group(1).strip(), m.group(2).strip()
        left = re.sub(r"\*+", "", left).strip()
        if right and not re.match(r"^[-:]+$", right):
            _store(left, right)

    raw_lines = [ln.strip() for ln in text.splitlines()]
    raw_lines = [ln for ln in raw_lines if ln]
    lines: list[str] = []
    for ln in raw_lines:
        if ln.startswith("|"):
            continue  # déjà traité
        if (
            lines
            and not re.match(r"^\d+\.\s", ln)
            and not _is_known_label(ln)
            and not _is_known_label(lines[-1])
            and (
                ln.startswith("(")
                or ln.startswith("—")
                or ln.startswith("–")
                or ln.startswith(",")
            )
        ):
            lines[-1] = lines[-1] + " " + ln
        else:
            lines.append(ln)

    i = 0
    while i < len(lines):
        lab = lines[i]
        if re.match(r"^\d+\.\s+\S", lab):
            i += 1
            continue
        # Tabulation label \t valeur
        if "\t" in lab:
            left, right = lab.split("\t", 1)
            if right.strip():
                _store(left, right)
                i += 1
                continue
        # Label : valeur (même ligne)
        if ":" in lab and not re.match(r"^\d", lab):
            left, right = lab.split(":", 1)
            if right.strip() and (len(left) < 80) and (
                _is_known_label(left) or _is_known_label(lab) or len(left.split()) <= 12
            ):
                _store(left, right)
                i += 1
                continue
        lab_key = _norm_label(lab)
        if i + 1 < len(lines):
            nxt = lines[i + 1]
            if _is_known_label(lab) and not re.match(r"^\d+\.\s", nxt) and not _is_known_label(nxt):
                _store(lab, nxt)
                i += 2
                continue
            if (
                not re.match(r"^\d+\.\s", lab)
                and len(lab) < 80
                and not re.search(r"\d{5}|@", lab)
                and not re.match(r"^\d+\.\s", nxt)
                and not _is_known_label(nxt)
                and (
                    lab[0].isupper()
                    or lab.startswith("⚠")
                    or lab.lower().startswith(("n°", "code", "type", "date"))
                )
            ):
                _store(lab, nxt)
                i += 2
                continue
        i += 1
    return pairs


def _get(pairs: dict[str, str], *keys: str) -> str:
    """Exact d'abord, puis préfixe (sans confondre « intitulé précis » et « … du dernier diplôme »)."""
    for k in keys:
        if k in pairs and not _is_skip(pairs[k]):
            return pairs[k].strip()
    for k in keys:
        for pk, pv in pairs.items():
            if pk == k:
                continue
            if not pk.startswith(k):
                continue
            if re.search(r"\b(dernier|précédent|precedent|antérieur|anterieur)\b", pk) and not re.search(
                r"\b(dernier|précédent|precedent|antérieur|anterieur)\b", k
            ):
                continue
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


# ─── Fiches CFI remplissables (fiche candidat / fiche employeur) ───────────
# Les champs des fiches portent les noms du site : lecture exacte, sans IA.
# PDF : champs AcroForm (cases = codes CERFA). Word : signets nommés comme le champ
# dans chaque zone de saisie, cases à cocher avec une étiquette « cle=valeur ».

FICHE_CFI_TEXTE = [
    "apprenti_nom", "apprenti_nom_usage", "apprenti_prenom", "apprenti_commune_naissance", "apprenti_num_voie",
    "apprenti_voie", "apprenti_complement", "apprenti_cp", "apprenti_commune", "apprenti_tel", "apprenti_mail",
    "apprenti_intitule_diplome", "rep_num_voie", "rep_voie", "rep_cp", "rep_commune", "rep_tel", "rep_mail",
    "employeur_denomination", "employeur_enseigne", "employeur_ape", "employeur_effectif", "employeur_num_voie",
    "employeur_voie", "employeur_complement", "employeur_cp", "employeur_commune", "employeur_tel", "employeur_mail",
    "convention_collective", "caisse_retraite", "prevoyance", "opco", "employeur_representant", "employeur_qualite",
    "maitre_nom", "maitre_prenom", "maitre_tel", "maitre_mail", "maitre_emploi", "maitre_diplome", "maitre_experience",
    "formation_autre", "titre_sejour_type", "titre_sejour_numero", "france_travail_id",
]
FICHE_CFI_CODES = [
    "formation_key", "apprenti_sexe", "apprenti_nationalite", "apprenti_regime_social", "apprenti_situation_avant",
    "apprenti_derniere_classe", "apprenti_diplome_eleve", "contrat_mode", "employeur_type", "employeur_specifique",
    "maitre_niveau_diplome",
]
FICHE_CFI_OUINON = ["apprenti_rqth", "aide_deja_percue", "machines_dangereuses", "dernier_diplome_obtenu",
                    "contrat_precedent", "maitre_permis_former"]
FICHE_CFI_DATES = {"apprenti_dn": "apprenti_dn", "maitre_dn": "maitre_dn", "d_debut": "d_debut", "d_fin": "d_fin",
                   "d_concl": "d_concl", "titre_sejour_fin": "titre_sejour_fin"}


def _date_souple(s: str) -> date | None:
    """12/05/2008, 12-05-2008, 12 05 2008, 12052008, 12/05/08, 2008-05-12."""
    s = (s or "").strip()
    if not s:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        g = re.findall(r"\d+", s)
        if len(g) == 1 and len(g[0]) == 8:
            g = [g[0][:2], g[0][2:4], g[0][4:]]
        if len(g) != 3:
            return None
        d, mo, y = int(g[0]), int(g[1]), int(g[2])
        if y < 100:
            y += 2000 if y <= date.today().year % 100 + 5 else 1900
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def _montant(s: str) -> str:
    m = re.search(r"\d+(?:[.,]\d{1,2})?", (s or "").replace(" ", ""))
    return m.group(0).replace(",", ".") if m else ""


def _fiche_cfi_vers_site(raw: dict[str, str], choix: dict[str, list[str]], cases: set[str], kind: str) -> dict[str, Any]:
    out: dict[str, Any] = {"_source": "fiche_cfi", "_kind": kind, "_warnings": []}
    txt = {k: re.sub(r"[ \t]+", " ", (v or "")).strip() for k, v in raw.items()}

    for k in FICHE_CFI_TEXTE:
        if txt.get(k):
            out[k] = txt[k]
    for k in FICHE_CFI_CODES:
        vals = choix.get(k) or []
        if vals:
            out[k] = vals[0]
            if len(vals) > 1:
                out["_warnings"].append(f"Fiche {kind} : plusieurs cases cochées pour « {k} », la première est retenue.")
    for k in FICHE_CFI_OUINON:
        vals = choix.get(k) or []
        if vals:
            out[k] = vals[0] == "oui"
    for src, dest in FICHE_CFI_DATES.items():
        if txt.get(src):
            d = _date_souple(txt[src])
            if d:
                out[dest] = d
            else:
                out["_warnings"].append(f"Fiche {kind} : date illisible pour « {src} » ({txt[src]}).")

    if txt.get("apprenti_nir"):
        out["apprenti_nir"] = _clean_nir(txt["apprenti_nir"])
    if txt.get("employeur_siret"):
        out["employeur_siret"] = _clean_siret(txt["employeur_siret"])
    if txt.get("employeur_idcc"):
        idcc = re.sub(r"\D", "", txt["employeur_idcc"])
        if idcc:
            out["employeur_idcc"] = idcc.zfill(4)
    if txt.get("apprenti_dept_naissance"):
        dep = re.sub(r"\s", "", txt["apprenti_dept_naissance"]).upper()
        out["apprenti_dept_naissance"] = dep.zfill(2) if dep.isdigit() else dep
    pays = txt.get("apprenti_pays_naissance", "")
    if pays and not re.fullmatch(r"(?i)france|fr", pays) and out.get("apprenti_commune_naissance"):
        if pays.lower() not in out["apprenti_commune_naissance"].lower():
            out["apprenti_commune_naissance"] = f"{out['apprenti_commune_naissance']} ({pays})"
    elif pays and not re.fullmatch(r"(?i)france|fr", pays):
        out["apprenti_commune_naissance"] = pays
    for k in ("contrat_duree_h", "contrat_duree_min"):
        if txt.get(k):
            n = re.sub(r"\D", "", txt[k])
            if n:
                out[k] = n
    for k in ("avantage_nourriture", "avantage_logement", "salaire_brut_prevu"):
        if txt.get(k) and _montant(txt[k]):
            out[k] = _montant(txt[k])
    if txt.get("rep_nom") or txt.get("rep_prenom"):
        out["rep_nom"] = " ".join(x for x in (txt.get("rep_nom", "").upper(), txt.get("rep_prenom", "")) if x)
    if out.get("apprenti_intitule_diplome"):
        code = code_diplome_depuis_texte(out["apprenti_intitule_diplome"])
        if code:
            out["apprenti_dernier_diplome"] = code
    if out.get("maitre_niveau_diplome") is None and out.get("maitre_diplome"):
        niv = code_niveau_maitre(out["maitre_diplome"])
        if niv:
            out["maitre_niveau_diplome"] = niv
    if out.get("formation_key") == "autre":
        out.pop("formation_key")
        out["_warnings"].append(f"Fiche {kind} : formation « autre » ({txt.get('formation_autre') or 'non précisée'}) à choisir à la main.")
    if out.get("apprenti_nationalite") == "3":
        out["_warnings"].append("Candidat hors UE : vérifie le titre de séjour autorisant à travailler"
                                + (f" ({txt['titre_sejour_type']})" if txt.get("titre_sejour_type") else "") + ".")
    if choix.get("prec_issue") == ["rompu"]:
        out["_warnings"].append("Le candidat a déjà eu un contrat d'apprentissage rompu : vérifie la situation avant contrat (code 8 ?) et la rémunération.")
    if kind == "employeur" and out.get("maitre_nom") and not out.get("employeur_representant"):
        if choix.get("maitre_est_employeur") == ["oui"]:
            out["employeur_representant"] = f"{out.get('maitre_prenom', '')} {out['maitre_nom']}".strip()
    out["_fields_lus"] = sum(1 for k in out if not k.startswith("_"))
    if not out["_warnings"]:
        out.pop("_warnings")
    return out


def _fiche_cfi_kind_pdf(doc: "fitz.Document") -> str | None:
    subj = (doc.metadata or {}).get("subject") or ""
    if subj.startswith("cfi-fiche:"):
        return subj.split(":", 1)[1] or "?"
    return None


def extract_fiche_cfi_pdf(pdf_path: Path | str) -> dict[str, Any] | None:
    doc = fitz.open(pdf_path)
    try:
        kind = _fiche_cfi_kind_pdf(doc)
        raw: dict[str, str] = {}
        choix: dict[str, list[str]] = {}
        cases: set[str] = set()
        noms: set[str] = set()
        for page in doc:
            for w in page.widgets() or []:
                name = w.field_name or ""
                noms.add(name)
                t = w.field_type_string
                if t == "Text":
                    if w.field_value:
                        raw[name] = str(w.field_value)
                elif t == "RadioButton":
                    on = w.on_state()
                    val = w.field_value
                    if on and on not in ("Off", False) and val not in (None, "", "Off", False) and str(val) in (str(on), "True"):
                        if str(on) not in choix.setdefault(name, []):
                            choix[name].append(str(on))
                elif t == "CheckBox":
                    if w.field_value not in (None, "", "Off", False):
                        cases.add(name)
        if not kind:
            if not {"apprenti_nom", "formation_key"} <= noms:
                return None
            kind = "employeur" if "employeur_siret" in noms else "candidat"
        return _fiche_cfi_vers_site(raw, choix, cases, kind)
    finally:
        doc.close()


def extract_fiche_cfi_docx(docx_path: Path | str) -> dict[str, Any] | None:
    import zipfile

    from lxml import etree

    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
    ns = {"w": W, "w14": W14}
    with zipfile.ZipFile(docx_path) as z:
        try:
            core = z.read("docProps/core.xml").decode("utf-8", "ignore")
        except KeyError:
            core = ""
        xml = z.read("word/document.xml")
    m = re.search(r"cfi-fiche:(\w+)", core)
    root = etree.fromstring(xml)
    tags = root.xpath("//w:sdt/w:sdtPr/w:tag/@w:val", namespaces=ns)
    if not m and not any(str(t).startswith("formation_key=") for t in tags):
        return None
    kind = m.group(1) if m else ("employeur" if root.xpath("//w:bookmarkStart[@w:name='employeur_siret']", namespaces=ns) else "candidat")

    raw: dict[str, str] = {}
    for bm in root.xpath("//w:bookmarkStart", namespaces=ns):
        name = bm.get(f"{{{W}}}name") or ""
        if not name or name.startswith("_"):
            continue
        tc = bm.xpath("ancestor::w:tc[1]", namespaces=ns)
        if not tc:
            continue
        paras = ["".join(p.xpath(".//w:t/text()", namespaces=ns)) for p in tc[0].xpath("./w:p", namespaces=ns)]
        val = "\n".join(x for x in paras if x.strip()).strip()
        if val:
            raw[name] = val

    choix: dict[str, list[str]] = {}
    cases: set[str] = set()
    for sdt in root.xpath("//w:sdt[w:sdtPr/w14:checkbox]", namespaces=ns):
        tag = (sdt.xpath("./w:sdtPr/w:tag/@w:val", namespaces=ns) or sdt.xpath("./w:sdtPr/w:alias/@w:val", namespaces=ns) or [""])[0]
        checked = (sdt.xpath("./w:sdtPr/w14:checkbox/w14:checked/@w14:val", namespaces=ns) or ["0"])[0]
        if checked.lower() not in ("1", "true", "on"):
            continue
        if "=" in tag:
            k, v = tag.split("=", 1)
            choix.setdefault(k, []).append(v)
        elif tag:
            cases.add(tag)
    return _fiche_cfi_vers_site(raw, choix, cases, kind)


# ─── Fiche récapitulative CFI ─────────────────────────────────────────────



def is_fiche_recap(text: str) -> bool:
    t = text.upper()
    return (
        "FICHE RÉCAPITULATIVE" in t
        or "FICHE RECAPITULATIVE" in t
        or ("1. EMPLOYEUR" in t and "2. APPRENTI" in t)
        or ("CONTRAT EN ALTERNANCE" in t and "EMPLOYEUR" in t and "APPRENTI" in t)
    )


def extract_fiche_recap(text: str) -> dict[str, Any]:
    """Parse dédié Fiche Récapitulative CFI (formats SOUALAH + HUSSAIN)."""
    text = html.unescape(text.replace("\u00a0", " "))
    out: dict[str, Any] = {"_source": "fiche_recap", "_warnings": []}
    sections = _split_sections(text)
    emp_pairs = _label_value_pairs(sections.get("employeur", ""))
    app_pairs = _label_value_pairs(sections.get("apprenti", ""))
    mai_pairs = _label_value_pairs(sections.get("maitre", ""))
    ctr_pairs = _label_value_pairs(sections.get("contrat", ""))
    form_pairs = _label_value_pairs(sections.get("formation", ""))
    par_pairs = _label_value_pairs(sections.get("parcours", ""))
    # Si une section est vide (mise en forme atypique), repli sur le document entier
    all_pairs = _label_value_pairs(text)
    if len(emp_pairs) < 3:
        emp_pairs = {**all_pairs, **emp_pairs}
    if len(app_pairs) < 3:
        app_pairs = {**all_pairs, **app_pairs}
    if len(mai_pairs) < 2:
        mai_pairs = {**all_pairs, **mai_pairs}
    if len(ctr_pairs) < 2:
        ctr_pairs = {**all_pairs, **ctr_pairs}
    if len(form_pairs) < 2:
        form_pairs = {**all_pairs, **form_pairs}
    if len(par_pairs) < 2:
        par_pairs = {**all_pairs, **par_pairs}

    # ── Employeur ──
    denom = _get(emp_pairs, "raison sociale")
    if denom:
        denom = re.split(r"\s*[—–]\s*", denom, maxsplit=1)[0].strip()
        out["employeur_denomination"] = denom
    siret = _get(emp_pairs, "siret (établissement d'exécution)", "siret (etablissement d'execution)", "siret")
    if siret:
        out["employeur_siret"] = _clean_siret(siret)
    addr = _get(emp_pairs, "adresse complète", "adresse complete", "adresse")
    if addr:
        addr_clean = re.split(r"\s+[—–]\s+le\s+", addr, maxsplit=1, flags=re.I)[0].strip()
        a = _parse_address(addr_clean)
        for src_k, dst in [("num", "employeur_num_voie"), ("voie", "employeur_voie"), ("cp", "employeur_cp"), ("commune", "employeur_commune")]:
            if a.get(src_k):
                out[dst] = a[src_k]
    ape = _get(emp_pairs, "code ape / naf", "code ape")
    if ape:
        m = re.search(r"([0-9]{2,4}[A-Z])", ape.upper().replace(" ", ""))
        out["employeur_ape"] = m.group(1) if m else re.sub(r"\s+", "", ape).upper()[:5]
    te = _get(emp_pairs, "type d'employeur (code cerfa)", "type d'employeur")
    if te:
        m = re.search(r"\b(\d{2})\b", te)
        if m:
            out["employeur_type"] = m.group(1)
    es = _get(emp_pairs, "employeur spécifique (code cerfa)", "employeur specifique", "employeur spécifique")
    if es:
        m = re.search(r"\b(\d)\b", es)
        if m:
            out["employeur_specifique"] = m.group(1)
    eff = _get(emp_pairs, "effectif total salariés", "effectif total salaries", "effectif")
    if eff:
        m = re.search(r"(\d+)", eff)
        if m:
            out["employeur_effectif"] = m.group(1)
    idcc = _get(emp_pairs, "code idcc (convention collective)", "code idcc")
    if idcc:
        m = re.search(r"(\d{3,4})", idcc)
        if m:
            out["employeur_idcc"] = m.group(1)
    opco = _get(emp_pairs, "opco")
    if opco and not _is_skip(opco):
        if re.search(r"\bafdas\b", opco, re.I):
            out["opco"] = "AFDAS"
        elif re.search(r"opcommerce|opco[\s\-]*commerce", opco, re.I):
            out["opco"] = "OPCOMMERCE"
        elif re.search(r"\bakto\b", opco, re.I) and not re.search(
            r"non d['’ ]?akto|pas akto|et non", opco, re.I
        ):
            out["opco"] = "AKTO"
        else:
            first = re.split(r"\s*[—–,\-]", opco, maxsplit=1)[0].strip()
            if first and len(first) < 40:
                out["opco"] = first.upper() if first.isalpha() else first
    rep = _get(
        emp_pairs,
        "nom + qualité du représentant",
        "nom + qualite",
        "responsable cité par le candidat",
        "responsable cite",
        "direction de la société",
        "direction de la societe",
    )
    if rep and not _is_skip(rep):
        parts = re.split(r"\s*[—–]\s*", rep, maxsplit=1)
        name = parts[0].strip()
        # ignore placeholders / notes
        if name and not re.search(r"communiqu|précis|confirmer", name, re.I):
            out["employeur_representant"] = name
        if len(parts) > 1:
            qual = re.split(r"[\u00b7•]|\.\s", parts[1], maxsplit=1)[0].strip()
            if qual and not re.search(r"confirmer|communiqu|précis|signataire à", qual, re.I):
                out["employeur_qualite"] = qual
    telmail = _get(emp_pairs, "téléphone / email", "telephone / email")
    if telmail:
        t, m = _split_tel_mail(telmail)
        if t:
            out["employeur_tel"] = t
        if m:
            out["employeur_mail"] = m
    t_only = _get(emp_pairs, "téléphone", "telephone")
    if t_only and not out.get("employeur_tel"):
        t, _ = _split_tel_mail(t_only)
        if t:
            out["employeur_tel"] = t
    m_only = _get(emp_pairs, "courriel", "email")
    if m_only and not out.get("employeur_mail"):
        _, m = _split_tel_mail(m_only)
        if m:
            out["employeur_mail"] = m
        elif "@" in m_only:
            out["employeur_mail"] = m_only.split()[0]

    # ── Apprenti ──
    np = (
        _get(app_pairs, "nom de naissance + premier prénom", "nom de naissance + premier prenom")
        or _get(app_pairs, "nom + prénom", "nom + prenom")
    )
    if np:
        nom, prenom = _split_nom_prenom(np)
        out["apprenti_nom"] = nom
        out["apprenti_prenom"] = prenom

    dn_s = _get(app_pairs, "date de naissance")
    if dn_s:
        d = _parse_date_str(dn_s)
        if d:
            out["apprenti_dn"] = d
    dln = _get(app_pairs, "date et lieu de naissance")
    if dln:
        d = _parse_date_str(dln)
        if d:
            out["apprenti_dn"] = d
        m = re.search(r"à\s+(.+)$", dln, re.I)
        if m:
            lieu = m.group(1).strip()
            out["apprenti_commune_naissance"] = lieu
            if re.search(r"alg[ée]rie|maroc|tunisie|pakistan|étranger|etranger|hors", lieu, re.I):
                out["apprenti_dept_naissance"] = "99"
                out["apprenti_nationalite"] = "3"

    lieu = _get(app_pairs, "lieu de naissance")
    if lieu:
        commune = re.split(r"\s*[—–]\s*", lieu)[0].strip()
        out["apprenti_commune_naissance"] = commune
        m = re.search(r"[Dd][ée]partement de naissance\s*:\s*(\d{2,3})", lieu)
        if m:
            out["apprenti_dept_naissance"] = m.group(1)[-2:]
        elif re.search(r"pakistan|alg[ée]rie|maroc|tunisie|étranger|hors\s*ue", lieu, re.I):
            out["apprenti_dept_naissance"] = "99"

    sexe = _get(app_pairs, "sexe")
    if sexe:
        s = sexe.strip().upper()[:1]
        if s in ("M", "F"):
            out["apprenti_sexe"] = s

    nat = _get(app_pairs, "nationalité (code cerfa)", "nationalite (code cerfa)", "nationalité", "nationalite")
    if nat:
        nlow = nat.lower()
        # hors UE / étranger AVANT "ue" / "europé"
        if re.search(r"hors\s*(ue|union)|[ée]tranger|pakistan|alg[ée]rie|maroc|tunisie|hors union", nlow):
            out["apprenti_nationalite"] = "3"
        elif re.search(r"fran[cç]ais", nlow) or re.match(r"^\s*1\b", nlow):
            out["apprenti_nationalite"] = "1"
        elif re.search(r"\bue\b|union europ|europ[ée]enne", nlow) or re.match(r"^\s*2\b", nlow):
            out["apprenti_nationalite"] = "2"
        elif re.match(r"^\s*3\b", nlow):
            out["apprenti_nationalite"] = "3"

    reg = _get(app_pairs, "régime social (code cerfa)", "regime social (code cerfa)", "régime social", "regime social")
    if reg:
        out["apprenti_regime_social"] = "1" if re.search(r"\b1\b|msa", reg, re.I) else "2"

    app_addr = _get(app_pairs, "adresse")
    if app_addr:
        a = _parse_address(html.unescape(app_addr))
        for src_k, dst in [("num", "apprenti_num_voie"), ("voie", "apprenti_voie"), ("cp", "apprenti_cp"), ("commune", "apprenti_commune")]:
            if a.get(src_k):
                out[dst] = a[src_k]

    nir = _get(app_pairs, "n° de sécurité sociale (nir)", "n° de securite sociale (nir)", "nir (13 chiffres)", "nir")
    if nir and not _is_skip(nir):
        cleaned = _clean_nir(nir)
        if len(cleaned) >= 13:
            out["apprenti_nir"] = cleaned

    telmail = _get(app_pairs, "téléphone / email", "telephone / email")
    if telmail:
        t, m = _split_tel_mail(telmail)
        if t:
            out["apprenti_tel"] = t
        if m:
            out["apprenti_mail"] = m
    t_only = _get(app_pairs, "téléphone", "telephone")
    if t_only:
        t, _ = _split_tel_mail(t_only)
        if t:
            out["apprenti_tel"] = t
    m_only = _get(app_pairs, "courriel", "email")
    if m_only:
        emails = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", m_only)
        if emails:
            out["apprenti_mail"] = emails[0]

    rqth = _get(app_pairs, "handicap / rqth", "handicap / rqth (oui/non)")
    if rqth:
        out["apprenti_rqth"] = bool(re.search(r"\boui\b", rqth, re.I))

    sit = _get(app_pairs, "situation avant le contrat", "situation avant ce contrat") or _get(
        par_pairs, "situation avant ce contrat", "situation avant le contrat"
    )
    if sit and not _is_skip(sit):
        mcode = re.search(r"[Cc]ode\s*0*(\d{1,2})\b", sit) or re.search(r"^\s*0*(\d{1,2})\s*$", sit.strip())
        if mcode:
            out["apprenti_situation_avant"] = mcode.group(1)  # "01" → "1"
        elif re.search(r"scolaire", sit, re.I):
            out["apprenti_situation_avant"] = "1"
        elif re.search(r"demandeur|recherche d.un emploi|france travail", sit, re.I):
            out["apprenti_situation_avant"] = "11"
        elif re.search(r"inactif", sit, re.I):
            out["apprenti_situation_avant"] = "12"
        elif re.search(r"salari", sit, re.I):
            out["apprenti_situation_avant"] = "10"

    dip = _get(par_pairs, "dernier diplôme ou titre préparé", "dernier diplome") or _get(
        app_pairs, "dernier diplôme ou titre préparé"
    )
    if dip:
        m = re.search(r"[Cc]ode\s*(\d{2})\b", dip) or re.search(r"\b(\d{2})\b", dip)
        if m:
            out["apprenti_dernier_diplome"] = m.group(1)
    dip2 = _get(par_pairs, "diplôme ou titre le plus élevé obtenu", "diplome ou titre le plus eleve")
    if dip2:
        m = re.search(r"[Cc]ode\s*(\d{2})\b", dip2) or re.search(r"\b(\d{2})\b", dip2)
        if m:
            out["apprenti_diplome_eleve"] = m.group(1)
    if not out.get("apprenti_diplome_eleve") and out.get("apprenti_dernier_diplome"):
        out["apprenti_diplome_eleve"] = out["apprenti_dernier_diplome"]

    classe = _get(par_pairs, "dernière classe / année suivie", "derniere classe")
    if classe:
        m = re.search(r"[Cc]ode\s*(\d{2})\b", classe) or re.search(r"\b(\d{2})\b", classe)
        if m:
            out["apprenti_derniere_classe"] = m.group(1)

    if not out.get("apprenti_derniere_classe"):
        code = code_classe_depuis_texte(sit or "")
        if code:
            out["apprenti_derniere_classe"] = code
    # « Niveau de diplôme préparé / déjà obtenu » : libellé souvent sur 2 lignes → lecture directe du texte
    niv_txt = sections.get("apprenti", "") or text
    if niv_txt:
        m_ob = re.search(r"\bobtenu\s*:\s*([^—\n]+)", niv_txt, re.I)
        if m_ob and not out.get("apprenti_diplome_eleve"):
            code = code_diplome_depuis_texte(m_ob.group(1))
            if code:
                out["apprenti_diplome_eleve"] = code
    inti_dip = _get(par_pairs, "intitulé précis du dernier diplôme", "intitule precis du dernier")
    if inti_dip and not _is_skip(inti_dip):
        m = re.search(r"[«\"]([^»\"]+)[»\"]", inti_dip)
        val = m.group(1).strip() if m else re.split(r"\s*[—–]\s*", inti_dip)[0].strip()
        out["apprenti_intitule_diplome"] = val[:80]
    elif out.get("apprenti_dernier_diplome") == "13":
        out["apprenti_intitule_diplome"] = "Aucun diplôme ni titre préparé"

    rep_leg = ""
    for pk, pv in app_pairs.items():
        if "représentant" in pk or "representant" in pk:
            rep_leg = pv
            break
    if not rep_leg:
        rep_leg = _get(
            app_pairs,
            "représentant légal (apprenti mineur)",
            "représentant légal (mineur)",
            "representant legal",
            "représentant légal",
        )
    if rep_leg and not _is_skip(rep_leg) and not re.search(r"sans objet|\bmajeur\b", rep_leg, re.I):
        rep_leg = _strip_warn(rep_leg)
        parts = re.split(r"\s*[—–\-]\s*", rep_leg, maxsplit=1)
        out["rep_nom"] = re.sub(r"^(M\.|Mme|Mr|Monsieur|Madame)\s+", "", parts[0], flags=re.I).strip()
        if len(parts) > 1:
            a = _parse_address(parts[1])
            for src_k, dst in [("num", "rep_num_voie"), ("voie", "rep_voie"), ("cp", "rep_cp"), ("commune", "rep_commune")]:
                if a.get(src_k):
                    out[dst] = a[src_k]

    # ── Maître ──
    mnp = _get(mai_pairs, "nom + prénom", "nom + prenom")
    if mnp and not _is_skip(mnp) and not re.search(r"communiqu|précis|confirmer", mnp, re.I):
        nom, prenom = _split_nom_prenom(mnp)
        if nom and len(nom) > 1:
            out["maitre_nom"] = nom
            out["maitre_prenom"] = prenom
    mdn = _get(mai_pairs, "date de naissance")
    if mdn and not _is_skip(mdn):
        d = _parse_date_str(mdn)
        if d:
            out["maitre_dn"] = d
    memp = _get(mai_pairs, "emploi occupé", "emploi occupe")
    if (
        memp
        and not _is_skip(memp)
        and not re.search(r"communiqu|à corriger|a corriger", memp, re.I)
        and not re.match(r"^\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}", memp.strip())
    ):
        out["maitre_emploi"] = _strip_warn(memp)
    mdip = _get(mai_pairs, "diplôme ou titre le plus élevé obtenu", "diplôme / niveau", "diplome / niveau")
    if mdip and not _is_skip(mdip) and not re.search(r"communiqu", mdip, re.I):
        out["maitre_diplome"] = _strip_warn(mdip.split("/")[0].strip())
    mniv = _get(mai_pairs, "niveau de diplôme le plus élevé obtenu", "niveau de diplome")
    if mniv and not _is_skip(mniv) and not re.search(r"communiqu", mniv, re.I):
        code = code_niveau_maitre(mniv)
        if code:
            out["maitre_niveau_diplome"] = code
    if not out.get("maitre_niveau_diplome") and out.get("maitre_diplome"):
        code = code_niveau_maitre(out["maitre_diplome"])
        if code:
            out["maitre_niveau_diplome"] = code
    mmail = _get(mai_pairs, "courriel", "email", "téléphone / email")
    if mmail and not _is_skip(mmail) and not re.search(r"communiqu", mmail, re.I):
        t, m = _split_tel_mail(mmail)
        if m:
            out["maitre_mail"] = m
        elif "@" in mmail:
            emails = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", mmail)
            if emails:
                out["maitre_mail"] = emails[0]
    # pas de copie auto du mail employeur (souvent faux si maître incomplet)
    if not out.get("maitre_nom"):
        out.setdefault("_warnings", []).append(
            "Maître d'apprentissage non renseigné sur la fiche — à saisir manuellement (onglet 3)."
        )

    # ── Contrat ──
    tc = _get(
        ctr_pairs,
        "type de contrat ou d'avenant (code cerfa)",
        "type de contrat ou d'avenant",
        "type de contrat (code cerfa)",
        "type de contrat",
    )
    if tc:
        m = re.search(r"\b(\d{2})\b", tc)
        if m:
            out["contrat_type"] = m.group(1)
    der = _get(ctr_pairs, "type de dérogation (code cerfa)", "type de derogation", "dérogation")
    if der and not _is_skip(der) and not re.search(r"aucune", der, re.I):
        m = re.search(r"\b(\d{2})\b", der)
        if m:
            out["contrat_derogation"] = m.group(1)
    for label, key in [
        ("date de conclusion", "d_concl"),
        ("date de début d'exécution", "d_debut"),
        ("date de debut d'execution", "d_debut"),
        ("date de début de formation pratique chez l'employeur", "d_pratique"),
        ("date de fin de contrat", "d_fin"),
        ("date de fin", "d_fin"),
    ]:
        v = _get(ctr_pairs, label)
        if v and not _is_skip(v):
            d = _parse_date_str(v)
            if d:
                out[key] = d
    if out.get("d_debut"):
        out.setdefault("d_pratique", out["d_debut"])

    duree = _get(ctr_pairs, "durée hebdomadaire du travail", "durée hebdomadaire de travail", "duree hebdomadaire")
    if not duree:
        for pk, pv in ctr_pairs.items():
            if "durée" in pk or "duree" in pk:
                duree = pv
                break
    if duree:
        duree = _strip_warn(duree)
        m = re.search(r"(\d{1,2})\s*h\s*(\d{0,2})", duree, re.I)
        if m:
            out["contrat_duree_h"] = m.group(1)
            out["contrat_duree_min"] = (m.group(2) or "00").zfill(2)

    # ── Formation ──
    code_type = _get(form_pairs, "diplôme ou titre visé (code cerfa)", "diplome ou titre vise")
    if code_type:
        m = re.search(r"\b(\d{2})\b", code_type)
        if m:
            out["diplome_code_type"] = m.group(1)
    inti = (
        _get(form_pairs, "intitulé précis", "intitule precis")
        or _get(form_pairs, "intitulé exact du diplôme / titre", "intitule exact")
    )
    if inti and not _is_skip(inti):
        out["diplome_intitule"] = re.split(r"\s*[—–]\s*", inti)[0].strip()
    code_dip = _get(form_pairs, "code du diplôme", "code du diplome", "code diplôme")
    if code_dip:
        m = re.search(r"([0-9A-Z]{5,10})", code_dip.upper().replace(" ", ""))
        if m:
            out["diplome_code"] = m.group(1)
    rncp = _get(form_pairs, "code rncp", "code diplôme / rncp", "code diplome / rncp")
    if rncp:
        digits = re.sub(r"\D", "", rncp)
        if len(digits) >= 4:
            out["diplome_rncp"] = digits[:6]
    heures = _get(form_pairs, "durée de la formation", "duree de la formation", "nombre d'heures de formation")
    if heures:
        m = re.search(r"(\d{3,4})", heures)
        if m:
            out["formation_heures"] = m.group(1)
    df = (
        _get(form_pairs, "dates de début et fin de formation", "dates de formation")
        or _get(form_pairs, "dates de formation en cfa")
    )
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

    if "d_cfa" not in out and out.get("d_debut"):
        out["d_cfa"] = out["d_debut"]
    if "d_exam" not in out and out.get("d_fin"):
        out["d_exam"] = out["d_fin"]

    out.setdefault("employeur_type", "12")
    out.setdefault("employeur_specifique", "0")
    out.setdefault("apprenti_regime_social", "2")
    out.setdefault("contrat_type", "11")
    out.setdefault("apprenti_sexe", "M")

    for prefix in ("employeur", "apprenti", "maitre", "rep"):
        for k in (f"{prefix}_tel", f"{prefix}_mail", f"{prefix}_voie", f"{prefix}_commune"):
            if k in out and isinstance(out[k], str):
                out[k] = html.unescape(out[k])
        tk, mk = f"{prefix}_tel", f"{prefix}_mail"
        if out.get(tk) and "@" in str(out[tk]):
            t, m = _split_tel_mail(str(out[tk]))
            if t:
                out[tk] = t
            if m and not out.get(mk):
                out[mk] = m

    apply_formation_catalog(out, text)
    return {k: v for k, v in out.items() if v not in (None, "")}


def _formations_catalog() -> dict[str, Any]:
    try:
        from app.config_loader import cfi_config

        return {k: v for k, v in (cfi_config().get("formations") or {}).items() if v.get("actif", True)}
    except Exception:
        return {}


_FORMATION_ALIASES: list[tuple[str, list[str]]] = [
    ("cap_patisserie", ["cap pâtisserie", "cap patisserie"]),
    ("bac_pro_cuisine", ["bac pro cuisine", "baccalauréat professionnel cuisine", "baccalaureat professionnel cuisine"]),
    ("tfp_serveur", ["tfp serveur", "serveur en restauration"]),
    ("cap_cuisine", ["cap cuisine"]),
    ("tfp_commis_cuisine", ["tfp commis", "commis de cuisine", "titre à finalité professionnelle commis", "titre a finalite professionnelle commis"]),
]


def detect_formation_key(data: dict[str, Any], text: str = "") -> str | None:
    forms = _formations_catalog()
    if not forms:
        return None
    rncp = re.sub(r"\D", "", str(data.get("diplome_rncp") or ""))
    code = re.sub(r"\s+", "", str(data.get("diplome_code") or "")).upper()
    blob = " ".join(
        [
            str(data.get("diplome_intitule") or ""),
            str(data.get("formation_key") or ""),
            (text or "")[:1500],
        ]
    ).lower()
    for k, f in forms.items():
        if rncp and re.sub(r"\D", "", str(f.get("rncp") or "")) == rncp:
            return k
        fc = re.sub(r"\s+", "", str(f.get("code_diplome") or "")).upper()
        if code and fc and code == fc:
            return k
    for k, aliases in _FORMATION_ALIASES:
        if k in forms and any(a in blob for a in aliases):
            return k
    return None


def apply_formation_catalog(data: dict[str, Any], text: str = "") -> dict[str, Any]:
    """NPEC / RNCP / code diplôme officiels CFI. Heures fiche conservées si présentes."""
    forms = _formations_catalog()
    key = data.get("formation_key") if data.get("formation_key") in forms else None
    key = key or detect_formation_key(data, text)
    if not key or key not in forms:
        return data
    f = forms[key]
    data["formation_key"] = key
    data["diplome_intitule"] = f.get("intitule") or data.get("diplome_intitule")
    data["diplome_rncp"] = str(f.get("rncp") or data.get("diplome_rncp") or "")
    data["diplome_code"] = str(f.get("code_diplome") or data.get("diplome_code") or "")
    data["diplome_code_type"] = str(f.get("code_type") or data.get("diplome_code_type") or "")
    try:
        from app.cout import npec_pour
        from app.pipeline import parse_date

        d_concl = parse_date(data.get("d_concl") or data.get("d_debut"), date.today())
        data["npec_annuel"] = npec_pour(key, d_concl, data.get("employeur_idcc")) or float(f.get("npec_annuel") or 0)
    except Exception:
        data["npec_annuel"] = float(f.get("npec_annuel") or 0)
    if not data.get("opco"):
        data["opco"] = f.get("opco") or "AKTO"
    if not data.get("formation_heures"):
        data["formation_heures"] = int(f.get("heures") or 420)
    return data



def _split_sections(text: str) -> dict[str, str]:
    """Découpe le texte — numérotation optionnelle, titres souples."""
    text = text.replace("\u00a0", " ")
    markers = [
        (r"(?im)^(?:\d+\s*[.\-–)]\s*)?employeur\b", "employeur"),
        (r"(?im)^(?:\d+\s*[.\-–)]\s*)?apprenti", "apprenti"),
        (r"(?im)^(?:\d+\s*[.\-–)]\s*)?parcours", "parcours"),
        (r"(?im)^(?:\d+\s*[.\-–)]\s*)?ma[iî]tre", "maitre"),
        (r"(?im)^(?:\d+\s*[.\-–)]\s*)?contrat\b", "contrat"),
        (r"(?im)^(?:\d+\s*[.\-–)]\s*)?formation\b", "formation"),
        (r"(?im)^(?:\d+\s*[.\-–)]\s*)?r[ée]mun[ée]ration", "remuneration"),
    ]
    positions: list[tuple[int, str]] = []
    seen = set()
    for pat, name in markers:
        m = re.search(pat, text)
        if m and name not in seen:
            positions.append((m.start(), name))
            seen.add(name)
    positions.sort()
    sections: dict[str, str] = {}
    for i, (start, name) in enumerate(positions):
        end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
        sections[name] = text[start:end]
    if not sections:
        sections["__all__"] = text
    return sections


# ─── Texte libre ──────────────────────────────────────────────────────────


def extract_pdf_text(pdf_path: Path | str) -> str:
    doc = fitz.open(pdf_path)
    parts = [page.get_text("text") or "" for page in doc]
    doc.close()
    return "\n".join(parts)


def extract_docx_text(docx_path: Path | str) -> str:
    """Texte DOCX dans l'ordre du document (paragraphes ET tableaux intercalés)."""
    path = Path(docx_path)
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        doc = Document(str(path))
        lines: list[str] = []

        def _add(t: str) -> None:
            t = html.unescape((t or "").replace("\u00a0", " ")).strip()
            if t:
                lines.append(t)

        def _table_lines(table: Table) -> None:
            for row in table.rows:
                cells = [html.unescape((c.text or "").replace("\u00a0", " ")).strip() for c in row.cells]
                cells = [c for c in cells if c]
                if not cells:
                    continue
                if len(cells) == 1:
                    _add(cells[0])
                else:
                    _add(cells[0])
                    _add(" ".join(cells[1:]))

        body = doc.element.body
        for child in body.iterchildren():
            if child.tag == qn("w:p"):
                _add(Paragraph(child, doc).text)
            elif child.tag == qn("w:tbl"):
                _table_lines(Table(child, doc))
        if lines:
            return "\n".join(lines)
    except Exception:
        pass
    import zipfile

    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    xml = re.sub(r"</w:tc>", "\t", xml)
    xml = re.sub(r"</w:tr>", "\n", xml)
    xml = re.sub(r"</w:p>", "\n", xml)
    texts = [html.unescape(t) for t in re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml)]
    return "\n".join(t.strip() for t in texts if t.strip())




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




# ── Codes officiels notice 51649#09 à partir d'un libellé libre ──
_DIPLOME_MOTS = [
    (r"doctorat", "80"), (r"\bmaster\b|\bmba\b", "73"), (r"ing[ée]nieur", "75"), (r"[ée]cole de commerce", "76"),
    (r"licence pro", "62"), (r"\blicence\b", "63"), (r"\bbut\b|bachelor universitaire", "64"),
    (r"\bbts\b|brevet de technicien sup", "54"), (r"\bdut\b", "55"),
    (r"bac(calaur[ée]at)?\s*pro", "41"), (r"bac(calaur[ée]at)?\s*(g[ée]n[ée]ral|s\b|es\b|l\b)", "42"),
    (r"bac(calaur[ée]at)?\s*(techno|stmg|sti2d|st2s|sthr)", "43"), (r"\bbp\b|brevet professionnel|\bbt\b|\bbma\b", "49"),
    (r"mention compl|certificat de sp[ée]cialisation", "35"), (r"\bcap\b", "33"), (r"\bbep\b", "34"),
    (r"\btfp\b|titre (à|a) finalit[ée]|titre pro", "38"),
    (r"\bdnb\b|brevet des coll[èe]ges|\bbepc\b", "25"), (r"\bcfg\b|certificat de formation g[ée]n[ée]rale", "26"),
    (r"\baucun", "13"),
]


def code_diplome_depuis_texte(texte: str) -> str:
    t = (texte or "").lower()
    for motif, code in _DIPLOME_MOTS:
        if re.search(motif, t):
            return code
    return ""


def code_classe_depuis_texte(texte: str) -> str:
    t = (texte or "").lower()
    if re.search(r"interrom\w*.{0,25}\b3|interruption.{0,25}\b3", t):
        return "41"
    if re.search(r"interrom\w*.{0,25}\b4|interruption.{0,25}\b4", t):
        return "42"
    if re.search(r"fin (du|de) coll[èe]ge|coll[èe]ge termin|3e?(me|ème)? valid", t):
        return "40"
    if re.search(r"dipl[ôo]me obtenu|titre obtenu|obtenu en", t) and not re.search(r"aucun dipl", t):
        return "01"
    return ""


NIVEAU_MAITRE_MOTS = [
    (r"doctorat|hdr", "8"), (r"master|dea|dess|ing[ée]nieur|bac\s*\+\s*5", "7"),
    (r"licence|\bbut\b|ma[iî]trise|bac\s*\+\s*[34]", "6"), (r"\bbts\b|\bdut\b|deug|deust|bac\s*\+\s*2", "5"),
    (r"\bbac|\bbp\b|brevet professionnel|\bbm\b", "4"), (r"\bcap\b|\bbep\b|tfp|titre pro", "3"), (r"aucun|sans dipl", "0"),
]


def code_niveau_maitre(texte: str) -> str:
    t = (texte or "").lower().strip()
    m = re.search(r"(?:niveau|niv\.?)\s*([0-8])\b", t) or re.fullmatch(r"0?([0-8])", t)
    if m:
        return m.group(1)
    for motif, code in NIVEAU_MAITRE_MOTS:
        if re.search(motif, t):
            return code
    return ""

OCR_LANG = "fra"


def _ocr_pdf_document(doc: "fitz.Document", max_pages: int = 6) -> str:
    """OCR (Tesseract via PyMuPDF) des pages sans texte. Vide si Tesseract absent."""
    parts: list[str] = []
    for i, page in enumerate(doc):
        if i >= max_pages:
            break
        try:
            tp = page.get_textpage_ocr(language=OCR_LANG, dpi=250, full=True)
            parts.append(page.get_text("text", textpage=tp) or "")
        except Exception:
            return ""
    return "\n".join(parts)


def extract_pdf_text_or_ocr(pdf_path: Path | str) -> tuple[str, bool]:
    """(texte, ocr_utilisé). Bascule sur l'OCR si le PDF est un scan (peu de texte)."""
    doc = fitz.open(pdf_path)
    try:
        text = "\n".join(page.get_text("text") or "" for page in doc)
        if len(re.sub(r"\s", "", text)) >= 80 * max(1, min(doc.page_count, 3)) // 3:
            return text, False
        ocr = _ocr_pdf_document(doc)
        return (ocr, True) if len(ocr.strip()) > len(text.strip()) else (text, False)
    finally:
        doc.close()


def extract_image_text(img_path: Path | str) -> str:
    """OCR d'une photo / image (jpg, png…)."""
    try:
        img = fitz.open(img_path)
        pdf = fitz.open("pdf", img.convert_to_pdf())
        img.close()
        try:
            return _ocr_pdf_document(pdf, max_pages=1)
        finally:
            pdf.close()
    except Exception:
        return ""


def extract_doc_text(doc_path: Path | str) -> str:
    """Ancien format Word (.doc) : antiword, sinon conversion LibreOffice."""
    import shutil
    import subprocess
    import tempfile

    path = Path(doc_path)
    if shutil.which("antiword"):
        try:
            r = subprocess.run(["antiword", "-w", "0", str(path)], capture_output=True, timeout=60)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.decode("utf-8", errors="ignore")
        except Exception:
            pass
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        with tempfile.TemporaryDirectory() as td:
            subprocess.run([soffice, "--headless", "--convert-to", "docx", "--outdir", td, str(path)],
                           capture_output=True, timeout=120)
            out = Path(td) / (path.stem + ".docx")
            if out.exists():
                return extract_docx_text(out)
    raise ValueError("format .doc illisible sur ce serveur — enregistre-le en .docx ou PDF")


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".tif", ".tiff", ".bmp"}
EXACT_SOURCES = {"cerfa_fillable", "fiche_recap", "fiche_cfi"}

# ─── API publique ─────────────────────────────────────────────────────────


def extract_file(path: Path | str, original_name: str = "") -> dict[str, Any]:
    """
    Lecture « exacte » sans IA :
      CERFA rempli (champs PDF) > fiche récap CFI > texte libre (règles), avec OCR pour scans/photos.
    Le champ _exact indique si la lecture est fiable à 100 % (pas besoin de l'IA).
    """
    path = Path(path)
    fname = original_name or path.name
    name = fname.lower()
    suffix = path.suffix.lower()
    hint = "employeur" if any(x in name for x in ["employeur", "entreprise", "kbis", "siret"]) else ""
    if any(x in name for x in ["apprenti", "candidat", "dossier"]):
        hint = "apprenti"

    def _finish(data: dict[str, Any], methode: str, text: str = "") -> dict[str, Any]:
        data["_filename"] = fname
        data["_methode"] = methode
        data["_exact"] = data.get("_source") in EXACT_SOURCES
        if text and not data["_exact"]:
            data["_text_preview"] = text[:500]
        return data

    try:
        if suffix == ".pdf":
            fiche = extract_fiche_cfi_pdf(path)
            if fiche is not None:
                return _finish(fiche, f"Fiche {fiche['_kind']} CFI (lecture exacte)")
            if _is_cerfa_fillable(path):
                return _finish(extract_cerfa_fillable(path), "CERFA rempli (lecture exacte)")
            text, ocr = extract_pdf_text_or_ocr(path)
            if is_fiche_recap(text):
                data = extract_fiche_recap(text)
                if ocr:  # scan : l'ordre des colonnes peut être mélangé → pas « exact », l'IA reprend la main
                    data["_source"] = "fiche_recap_ocr"
                    data.setdefault("_warnings", []).append(
                        f"{fname} : fiche scannée lue par OCR — vérifie surtout Maître d'apprentissage et Représentant légal.")
                return _finish(data, "Fiche récap CFI" + (" (scan, OCR)" if ocr else ""))
            return _finish(extract_from_free_text(text, hint=hint), "Règles" + (" + OCR" if ocr else ""), text)

        if suffix in (".docx", ".doc", ".odt", ".txt", ".rtf"):
            if suffix == ".docx":
                fiche = extract_fiche_cfi_docx(path)
                if fiche is not None:
                    return _finish(fiche, f"Fiche {fiche['_kind']} CFI Word (lecture exacte)")
                text = extract_docx_text(path)
            elif suffix == ".doc":
                text = extract_doc_text(path)
            else:
                from app.extract_ai import _doc_to_text

                text = _doc_to_text(path, suffix)
            if is_fiche_recap(text):
                return _finish(extract_fiche_recap(text), "Fiche récap CFI")
            return _finish(extract_from_free_text(text, hint=hint), "Règles", text)

        if suffix in IMAGE_SUFFIXES:
            text = extract_image_text(path)
            if not text.strip():
                return _finish({"_source": "image", "_warnings": [f"{fname} : image illisible sans IA (OCR indisponible)."]}, "Image")
            if is_fiche_recap(text):
                data = extract_fiche_recap(text)
                data["_source"] = "fiche_recap_ocr"
                data.setdefault("_warnings", []).append(
                    f"{fname} : photo lue par OCR — vérifie surtout Maître d'apprentissage et Représentant légal.")
                return _finish(data, "Fiche récap CFI (photo, OCR)")
            return _finish(extract_from_free_text(text, hint=hint), "Règles + OCR", text)
    except Exception as e:  # noqa: BLE001
        return {"_error": f"lecture impossible ({e})", "_filename": fname, "_exact": False}

    return {"_error": f"Format non supporté: {suffix}", "_filename": fname, "_exact": False}


def merge_extractions(parts: list[dict[str, Any]]) -> dict[str, Any]:
    priority = {"cerfa_fillable": 0, "fiche_cfi": 1, "fiche_recap": 1, "ia": 2}
    ordered = sorted(parts, key=lambda d: priority.get(d.get("_source", ""), 9))
    merged: dict[str, Any] = {"_sources": [], "_warnings": []}
    meta = {"_source", "_filename", "_fields_lus", "_text_preview", "_kind", "_error", "_warnings", "_sources",
            "_cerfa_keys", "_methode", "_exact", "_a_verifier", "_documents", "_usage"}
    locked: set[str] = set()

    for part in ordered:
        if part.get("_error"):
            merged["_warnings"].append(f"{part.get('_filename')}: {part['_error']}")
            continue
        src = part.get("_filename") or part.get("_source") or "?"
        merged["_sources"].append(f"{src} ({part.get('_source', '?')})")
        for w in part.get("_warnings") or []:
            if w and w not in merged["_warnings"]:
                merged["_warnings"].append(w)
        src_type = part.get("_source", "")
        for k, v in part.items():
            if k in meta or v in (None, ""):
                continue
            if k in locked and src_type not in ("cerfa_fillable", "fiche_cfi", "fiche_recap"):
                continue
            if k in merged and src_type not in priority:
                continue  # les règles ne remplacent jamais une valeur déjà trouvée
            merged[k] = v
            if src_type in priority:
                locked.add(k)

    return merged


def to_form_demo(data: dict[str, Any]) -> dict[str, Any]:
    skip = {"_source", "_filename", "_fields_lus", "_text_preview", "_kind", "_error", "_warnings", "_sources",
            "_methode", "_exact", "_a_verifier", "_documents", "_usage", "_cerfa_keys"}
    demo = {k: v for k, v in data.items() if k not in skip and v not in (None, "")}
    for k, v in list(demo.items()):
        if isinstance(v, str):
            demo[k] = html.unescape(v)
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
    apply_formation_catalog(demo)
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
