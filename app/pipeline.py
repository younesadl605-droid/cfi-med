"""Génération des 3 documents — indépendant de Streamlit."""
from __future__ import annotations

import re
import secrets
import shutil
import time
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app.config_loader import GENERATED_DIR, cfi_config, codes_config, load_yaml, smic_config
from app.alternance import avec_calendrier_groupe, calendrier_groupe
from app.alternance import generer_excel as generer_excel_alternance
from app.alternance import generer_pdf as generer_pdf_alternance
from app.calendrier import calculer_calendrier, est_tfp, generer_excel_tfp, generer_pdf_edt
from app.docx_generators import generate_convention, generate_mandat
from app.fill_cerfa import data_from_dates, generate_cerfa
from app.remuneration import calculer_remuneration, is_idcc_hcr, smic_au, smic_historique

OUTPUTS_DIR = Path(__file__).resolve().parent.parent / "outputs"
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
# Durée de conservation des documents générés (données personnelles : NIR, adresses…)
OUTPUTS_TTL_SECONDS = 2 * 3600


def purge_outputs(max_age: int = OUTPUTS_TTL_SECONDS) -> int:
    """Supprime les dossiers de sortie plus vieux que max_age secondes."""
    now = time.time()
    n = 0
    for path in OUTPUTS_DIR.iterdir():
        if path.name.startswith("."):
            continue
        try:
            if now - path.stat().st_mtime > max_age:
                shutil.rmtree(path) if path.is_dir() else path.unlink()
                n += 1
        except OSError:
            pass
    for path in GENERATED_DIR.iterdir():
        if path.is_dir() and now - path.stat().st_mtime > max_age:
            shutil.rmtree(path, ignore_errors=True)
    return n


def _smic_override(p: dict[str, Any]) -> float | None:
    raw = str(p.get("smic_val") or "").replace(",", ".").strip()
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def parse_date(val: Any, default: date | None = None) -> date:
    if val is None or val == "":
        return default or date.today()
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    s = str(val).strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", s)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return default or date.today()


def jsonable(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.date().isoformat()
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {k: jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    return obj


def meta() -> dict[str, Any]:
    cfi = cfi_config()
    forms = {k: v for k, v in (cfi.get("formations") or {}).items() if v.get("actif", True)}
    return {
        "cfa": cfi.get("cfa") or {},
        "defaults": cfi.get("defaults") or {},
        "formations": forms,
        "codes": codes_config(),
        "smic": smic_au(date.today()),
        "smic_historique": [
            {"depuis": d.isoformat(), "horaire": h, "mensuel": m} for d, h, m in smic_historique()
        ],
        "aides": load_yaml("aides"),
        "alternance": {"groupes": (load_yaml("alternance") or {}).get("groupes") or {}},
    }


def compute_remu(payload: dict[str, Any]) -> dict[str, Any]:
    dn = parse_date(payload.get("apprenti_dn"))
    debut = parse_date(payload.get("d_debut"))
    fin = parse_date(payload.get("d_fin"))
    idcc = str(payload.get("employeur_idcc") or "")
    use_hcr = bool(payload.get("use_hcr")) or is_idcc_hcr(idcc)
    grille = calculer_remuneration(
        date_naissance=dn,
        date_debut=debut,
        date_fin=fin,
        use_hcr=use_hcr,
        idcc=idcc,
        annee_depart=int(payload.get("annee_depart") or 1),
        smic_override=_smic_override(payload),
    )
    return {
        "salaire_embauche": round(grille.salaire_embauche, 2),
        "smic_mensuel": grille.smic_mensuel,
        "grille": grille.grille,
        "periodes": [p.as_dict() for p in grille.periodes],
        "warnings": grille.warnings,
    }


def _npec(p: dict[str, Any], d_concl: date) -> float:
    """NPEC saisi, sinon NPEC de la formation à la date de conclusion."""
    raw = str(p.get("npec_annuel") or "").replace(",", ".").strip()
    try:
        if raw and float(raw) > 0:
            return float(raw)
    except ValueError:
        pass
    from app.cout import npec_pour

    val = npec_pour(p.get("formation_key"), d_concl, p.get("employeur_idcc"))
    if not val:
        raise ValueError("NPEC introuvable pour cette formation et cet IDCC : saisis le NPEC annuel dans l'onglet "
                         "Formation (valeur de la calculatrice AKTO).")
    return val


def _participation(p: dict[str, Any], d_concl: date) -> float:
    """Participation obligatoire employeur (750 €) : diplôme de niveau 6 ou plus, contrat conclu depuis le 01/07/2025."""
    cfg = load_yaml("aides")["participation_employeur"]
    f = (cfi_config().get("formations") or {}).get(p.get("formation_key") or "") or {}
    try:
        niveau = int(p.get("diplome_niveau") or f.get("niveau") or 0)
    except ValueError:
        niveau = 0
    if niveau >= int(cfg["niveau_min"]) and d_concl >= parse_date(cfg["depuis"]):
        return float(cfg["montant"])
    return 0.0



def _bool(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "oui", "on", "yes")
    return bool(v)


def _montant(v) -> float:
    try:
        return max(0.0, round(float(str(v).replace(",", ".").replace(" ", "")), 2)) if v not in (None, "") else 0.0
    except ValueError:
        return 0.0



def calendrier_alternance(p: dict[str, Any], d_debut: date | None = None, d_fin: date | None = None):
    """Calendrier CAP / Bac Pro si un groupe (1 à 4) est choisi, sinon None (facultatif)."""
    g = str(p.get("alt_groupe") or "").strip().upper().lstrip("G")
    if not avec_calendrier_groupe(str(p.get("formation_key") or "")) or g not in {"1", "2", "3", "4"}:
        return None
    debut = parse_date(p.get("edt_depart"), d_debut or parse_date(p.get("d_debut")))
    fin = d_fin or parse_date(p.get("d_fin"))
    return calendrier_groupe(int(g), debut, fin)


def calendrier_tfp(p: dict[str, Any], d_debut: date | None = None):
    """Calendrier TFP si la formation est un TFP et que les deux jours sont choisis, sinon None."""
    jp, jc = str(p.get("edt_jour_principal") or ""), str(p.get("edt_jour_complementaire") or "")
    if not est_tfp(str(p.get("formation_key") or "")) or not jp or not jc:
        return None
    depart = parse_date(p.get("edt_depart"), d_debut or parse_date(p.get("d_debut")))
    return calculer_calendrier(depart, jp, jc)


def generate_documents(p: dict[str, Any]) -> dict[str, Any]:
    app_nom = str(p.get("apprenti_nom") or "").strip().upper()
    app_prenom = str(p.get("apprenti_prenom") or "").strip()
    if not app_nom or not app_prenom:
        raise ValueError("Nom et prénom de l'apprenti obligatoires.")
    emp = str(p.get("employeur_denomination") or "").strip()
    if not emp:
        raise ValueError("Dénomination employeur obligatoire.")

    app_dn = parse_date(p.get("apprenti_dn"))
    d_concl = parse_date(p.get("d_concl"))
    d_debut = parse_date(p.get("d_debut"))
    d_fin = parse_date(p.get("d_fin"))
    d_cfa = parse_date(p.get("d_cfa"), d_debut)
    d_exam = parse_date(p.get("d_exam"), d_fin)
    d_pratique = parse_date(p.get("d_pratique"), d_debut)
    mai_dn = parse_date(p.get("maitre_dn"), date(1990, 1, 1))
    if d_fin < d_debut:
        raise ValueError("La date de fin doit être après le début de contrat.")

    # TFP : emploi du temps du CFI (60 jours) → début de formation et fin des épreuves = 1er et dernier jour
    cal = calendrier_tfp(p, d_debut)
    if cal and cal.jours:
        d_cfa, d_exam = cal.premier, cal.dernier
    # CAP / Bac Pro : calendrier du groupe choisi → début de formation = 1er jour au CFI
    # (la fin des épreuves et les heures restent celles saisies)
    alt = calendrier_alternance(p, d_debut, d_fin)
    if alt and alt.premier_jour:
        d_cfa = alt.premier_jour

    idcc = str(p.get("employeur_idcc") or "")
    use_hcr = bool(p.get("use_hcr")) or is_idcc_hcr(idcc)
    grille = calculer_remuneration(
        date_naissance=app_dn,
        date_debut=d_debut,
        date_fin=d_fin,
        use_hcr=use_hcr,
        idcc=idcc,
        annee_depart=int(p.get("annee_depart") or 1),
        smic_override=_smic_override(p),
    )

    siret = re.sub(r"\D", "", str(p.get("employeur_siret") or ""))
    dates = data_from_dates(
        date_naissance=app_dn,
        date_conclusion=d_concl,
        date_debut=d_debut,
        date_fin=d_fin,
        date_debut_cfa=d_cfa,
        date_fin_examens=d_exam,
        date_pratique=d_pratique,
        maitre_naissance=mai_dn,
    )
    emp_num = str(p.get("employeur_num_voie") or "")
    emp_voie = str(p.get("employeur_voie") or "")
    emp_cp = str(p.get("employeur_cp") or "")
    emp_ville = str(p.get("employeur_commune") or "")
    data = {
        **dates,
        "employeur_denomination": emp.upper(),
        "employeur_siret": siret,
        "employeur_type": str(p.get("employeur_type") or "12"),
        "employeur_specifique": str(p.get("employeur_specifique") or "0"),
        "employeur_num_voie": emp_num,
        "employeur_voie": emp_voie,
        "employeur_complement": str(p.get("employeur_complement") or ""),
        "employeur_cp": emp_cp,
        "employeur_commune": emp_ville,
        "employeur_ape": str(p.get("employeur_ape") or ""),
        "employeur_effectif": str(p.get("employeur_effectif") or ""),
        "employeur_tel": str(p.get("employeur_tel") or ""),
        "employeur_mail": str(p.get("employeur_mail") or ""),
        "employeur_idcc": idcc,
        "employeur_adresse": f"{emp_num} {emp_voie}, {emp_cp} {emp_ville}".strip(", "),
        "employeur_representant": str(p.get("employeur_representant") or ""),
        "apprenti_nom": app_nom,
        "apprenti_prenom": app_prenom,
        "apprenti_nir": re.sub(r"\D", "", str(p.get("apprenti_nir") or ""))[:13],
        "apprenti_sexe": str(p.get("apprenti_sexe") or "M"),
        "apprenti_dn": app_dn,
        "apprenti_dept_naissance": (re.sub(r"\D", "", str(p.get("apprenti_dept_naissance") or ""))[-2:]),
        "apprenti_commune_naissance": str(p.get("apprenti_commune_naissance") or ""),
        "apprenti_nationalite": str(p.get("apprenti_nationalite") or "1"),
        "apprenti_regime_social": str(p.get("apprenti_regime_social") or "2"),
        "apprenti_num_voie": str(p.get("apprenti_num_voie") or ""),
        "apprenti_voie": str(p.get("apprenti_voie") or ""),
        "apprenti_cp": str(p.get("apprenti_cp") or ""),
        "apprenti_commune": str(p.get("apprenti_commune") or ""),
        "apprenti_tel": str(p.get("apprenti_tel") or ""),
        "apprenti_mail": str(p.get("apprenti_mail") or ""),
        "apprenti_situation_avant": str(p.get("apprenti_situation_avant") or "1"),
        "apprenti_dernier_diplome": str(p.get("apprenti_dernier_diplome") or "13"),
        "apprenti_diplome_eleve": str(p.get("apprenti_diplome_eleve") or p.get("apprenti_dernier_diplome") or "13"),
        "apprenti_derniere_classe": str(p.get("apprenti_derniere_classe") or ""),
        "apprenti_intitule_diplome": str(p.get("apprenti_intitule_diplome") or ""),
        "apprenti_rqth": bool(p.get("apprenti_rqth")),
        "apprenti_nom_complet": f"{app_prenom} {app_nom}",
        "rep_nom": str(p.get("rep_nom") or ""),
        "rep_num_voie": str(p.get("rep_num_voie") or ""),
        "rep_voie": str(p.get("rep_voie") or ""),
        "rep_cp": str(p.get("rep_cp") or ""),
        "rep_commune": str(p.get("rep_commune") or ""),
        "rep_mail": str(p.get("rep_mail") or ""),
        "maitre_nom": str(p.get("maitre_nom") or "").upper(),
        "maitre_prenom": str(p.get("maitre_prenom") or ""),
        "maitre_mail": str(p.get("maitre_mail") or ""),
        "maitre_emploi": str(p.get("maitre_emploi") or ""),
        "maitre_diplome": str(p.get("maitre_diplome") or ""),
        "maitre_niveau_diplome": str(p.get("maitre_niveau_diplome") or ""),
        "contrat_type": str(p.get("contrat_type") or "11"),
        "contrat_derogation": str(p.get("contrat_derogation") or ""),
        "contrat_mode": str(p.get("contrat_mode") or "1"),
        "contrat_duree_h": str(int(p.get("contrat_duree_h") or 35)),
        "contrat_duree_min": f"{int(p.get('contrat_duree_min') or 0):02d}",
        "machines_dangereuses": _bool(p.get("machines_dangereuses")),
        "caisse_retraite": str(p.get("caisse_retraite") or ""),
        "avantage_nourriture": _montant(p.get("avantage_nourriture")),
        "avantage_logement": _montant(p.get("avantage_logement")),
        "diplome_intitule": str(p.get("diplome_intitule") or ""),
        "diplome_rncp": str(p.get("diplome_rncp") or ""),
        "diplome_code": str(p.get("diplome_code") or ""),
        "diplome_code_type": str(p.get("diplome_code_type") or "38"),
        "formation_heures": (cal.heures if cal and cal.jours else None) or p.get("formation_heures") or 420,
        "formation_heures_distance": p.get("formation_heures_distance") or 0,
        "formation_debut": d_cfa,
        "formation_fin": d_exam,
        "contrat_debut": d_debut,
        "contrat_fin": d_fin,
        "npec_annuel": _npec(p, d_concl),
        "participation_employeur": _participation(p, d_concl),
        "opco": str(p.get("opco") or "AKTO"),
        "date_signature": d_concl.strftime("%d/%m/%Y"),
        "fait_a": "Marseille",
    }

    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{app_nom}_{app_prenom}")
    purge_outputs()
    # Jeton aléatoire : les liens de téléchargement ne sont pas devinables à partir du nom.
    token = secrets.token_urlsafe(16)
    out_dir = GENERATED_DIR / token
    out_dir.mkdir(parents=True, exist_ok=True)
    pub_dir = OUTPUTS_DIR / token
    pub_dir.mkdir(parents=True, exist_ok=True)
    cerfa_path = generate_cerfa(data, grille, out_dir / f"CERFA_{slug}.pdf")
    conv_path = generate_convention(data, out_dir / f"CONVENTION_{slug}.docx")
    mandat_path = generate_mandat(data, out_dir / f"MANDAT_{slug}.docx")

    pub = {
        "cerfa": pub_dir / cerfa_path.name,
        "convention": pub_dir / conv_path.name,
        "mandat": pub_dir / mandat_path.name,
    }
    if cal and cal.jours:
        f_label = ((cfi_config().get("formations") or {}).get(p.get("formation_key") or "") or {}).get("label", "TFP")
        pub["edt_xlsx"] = generer_excel_tfp(cal, app_nom, app_prenom, str(p.get("formation_key")),
                                            out_dir / f"EDT_EMARGEMENTS_{slug}.xlsx")
        pub["edt_pdf"] = generer_pdf_edt(cal, app_nom, app_prenom, f_label, out_dir / f"EDT_{slug}.pdf")
    if alt:
        f_label = ((cfi_config().get("formations") or {}).get(p.get("formation_key") or "") or {}).get("label", "")
        pub["edt_xlsx"] = generer_excel_alternance(alt, app_nom, app_prenom, out_dir / f"CALENDRIER_ALTERNANCE_{slug}.xlsx")
        pub["edt_pdf"] = generer_pdf_alternance(alt, app_nom, app_prenom, f_label, out_dir / f"CALENDRIER_ALTERNANCE_{slug}.pdf")
    for k, src in list(pub.items()):
        if k.startswith("edt_"):
            pub[k] = pub_dir / src.name
            shutil.copy2(src, pub[k])
    shutil.copy2(cerfa_path, pub["cerfa"])
    shutil.copy2(conv_path, pub["convention"])
    shutil.copy2(mandat_path, pub["mandat"])

    zip_path = pub_dir / f"CFI_{slug}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in pub.values():
            zf.write(f, f.name)

    preview = ""
    try:
        import fitz

        doc = fitz.open(cerfa_path)
        if len(doc) > 1:
            pix = doc[1].get_pixmap(matrix=fitz.Matrix(1.2, 1.2))
            prev = pub_dir / f"APERCU_CERFA_p2_{slug}.png"
            pix.save(prev)
            preview = prev.name
        doc.close()
    except Exception:
        pass

    shutil.rmtree(out_dir, ignore_errors=True)
    rel = lambda name: f"{token}/{name}" if name else ""  # noqa: E731
    return {
        "slug": slug,
        "files": {
            "zip": rel(zip_path.name),
            "cerfa": rel(pub["cerfa"].name),
            "convention": rel(pub["convention"].name),
            "mandat": rel(pub["mandat"].name),
            "edt_xlsx": rel(pub["edt_xlsx"].name) if "edt_xlsx" in pub else "",
            "edt_pdf": rel(pub["edt_pdf"].name) if "edt_pdf" in pub else "",
            "edt_type": "tfp" if cal and cal.jours else ("alternance" if alt else ""),
            "preview": rel(preview),
        },
        "remuneration": {
            "salaire_embauche": round(grille.salaire_embauche, 2),
            "grille": grille.grille,
            "periodes": [x.as_dict() for x in grille.periodes],
        },
        "warnings": grille.warnings,
    }
