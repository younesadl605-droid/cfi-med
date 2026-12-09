"""
fill_cerfa.py — CFI Méditerranée
Mapping EXACT projet Claude + calage CERFA_SOUALAH_Mohammed.pdf
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import fitz

from app.config_loader import MODELES_DIR, cfi_config
from app.remuneration import GrilleRemuneration, format_euros, parts_date

CODES_CONTRAT_OK = {"11", "21", "22", "23", "31", "32", "33", "34", "35", "36", "37", "38"}


def _yes(on: bool) -> Any:
    return True if on else False


def build_fields(d: dict[str, Any], grille: GrilleRemuneration) -> list[dict[str, Any]]:
    cfi = cfi_config()["cfa"]
    type_contrat = str(d.get("contrat_type") or "11").strip()
    if type_contrat not in CODES_CONTRAT_OK:
        type_contrat = "11"

    fields: list[dict[str, Any]] = [
        {"field_id": "Zone de texte 8_54", "value": "1"},
        {"field_id": "Case #C3#A0 cocher 1", "value": _yes(d.get("employeur_secteur", "prive") == "prive")},
        {"field_id": "Case #C3#A0 cocher 2", "value": _yes(d.get("employeur_secteur", "prive") == "public")},
        # Employeur
        {"field_id": "Zone de texte 8", "value": d.get("employeur_denomination", "")},
        {"field_id": "Zone de texte 8_2", "value": d.get("employeur_siret", "")},
        {"field_id": "Zone de texte 8_3", "value": d.get("employeur_type", "12")},
        {"field_id": "Zone de texte 8_4", "value": d.get("employeur_specifique", "0")},
        {"field_id": "Zone de texte 8_14", "value": d.get("employeur_num_voie", "")},
        {"field_id": "Zone de texte 8_13", "value": d.get("employeur_voie", "")},
        {"field_id": "Zone de texte 8_8", "value": d.get("employeur_complement", "")},
        {"field_id": "Zone de texte 8_9", "value": d.get("employeur_cp", "")},
        {"field_id": "Zone de texte 8_10", "value": d.get("employeur_commune", "")},
        {"field_id": "Zone de texte 8_7", "value": d.get("employeur_ape", "")},
        {"field_id": "Zone de texte 8_5", "value": d.get("employeur_effectif", "")},
        {"field_id": "Zone de texte 8_11", "value": d.get("employeur_tel", "")},
        {"field_id": "Zone de texte 8_12", "value": d.get("employeur_mail", "")},
        {"field_id": "Zone de texte 8_6", "value": d.get("employeur_idcc", "")},
        # Apprenti
        {"field_id": "Zone de texte 8_15", "value": d.get("apprenti_nom", "")},
        {"field_id": "Zone de texte 8_16", "value": d.get("apprenti_nom_usage") or d.get("apprenti_nom", "")},
        {"field_id": "Zone de texte 8_17", "value": d.get("apprenti_prenom", "")},
        {"field_id": "Zone de texte 8_18", "value": d.get("apprenti_nir", "")},
        {"field_id": "Zone de texte 21_7", "value": d.get("apprenti_dn_j", "")},
        {"field_id": "Zone de texte 21_8", "value": d.get("apprenti_dn_m", "")},
        {"field_id": "Zone de texte 21_9", "value": d.get("apprenti_dn_a", "")},
        {"field_id": "Case #C3#A0 cocher 3", "value": _yes(d.get("apprenti_sexe") == "M")},
        {"field_id": "Case #C3#A0 cocher 4", "value": _yes(d.get("apprenti_sexe") == "F")},
        {"field_id": "Zone de texte 8_26", "value": d.get("apprenti_dept_naissance", "")},
        {"field_id": "Zone de texte 8_27", "value": d.get("apprenti_commune_naissance", "")},
        {"field_id": "Zone de texte 8_33", "value": d.get("apprenti_nationalite", "1")},
        {"field_id": "Zone de texte 8_34", "value": d.get("apprenti_regime_social", "2")},
        {"field_id": "Zone de texte 8_19", "value": d.get("apprenti_num_voie", "")},
        {"field_id": "Zone de texte 8_20", "value": d.get("apprenti_voie", "")},
        {"field_id": "Zone de texte 8_21", "value": d.get("apprenti_complement", "")},
        {"field_id": "Zone de texte 8_22", "value": d.get("apprenti_cp", "")},
        {"field_id": "Zone de texte 8_23", "value": d.get("apprenti_commune", "")},
        {"field_id": "Zone de texte 8_24", "value": d.get("apprenti_tel", "")},
        {"field_id": "Zone de texte 8_25", "value": d.get("apprenti_mail", "")},
        {"field_id": "Case #C3#A0 cocher 5", "value": _yes(False)},
        {"field_id": "Case #C3#A0 cocher 5_2", "value": _yes(True)},
        {"field_id": "Case #C3#A0 cocher 5_3", "value": _yes(bool(d.get("apprenti_rqth")))},
        {"field_id": "Case #C3#A0 cocher 5_4", "value": _yes(not d.get("apprenti_rqth"))},
        {"field_id": "Case #C3#A0 cocher 5_5", "value": _yes(False)},
        {"field_id": "Case #C3#A0 cocher 5_6", "value": _yes(True)},
        {"field_id": "Case #C3#A0 cocher 5_7", "value": _yes(False)},
        {"field_id": "Case #C3#A0 cocher 5_8", "value": _yes(True)},
        {"field_id": "Zone de texte 8_28", "value": d.get("apprenti_situation_avant", "1")},
        {"field_id": "Zone de texte 8_29", "value": d.get("apprenti_dernier_diplome", "13")},
        {"field_id": "Zone de texte 8_30", "value": d.get("apprenti_derniere_classe", "")},
        {"field_id": "Zone de texte 8_31", "value": d.get("apprenti_intitule_diplome", "")},
        {"field_id": "Zone de texte 8_32", "value": d.get("apprenti_diplome_eleve", "13")},
        {"field_id": "Case #C3#A0 cocher 5_9", "value": _yes(bool(d.get("apprenti_projet_creation")))},
        {"field_id": "Case #C3#A0 cocher 5_10", "value": _yes(not d.get("apprenti_projet_creation"))},
        # Représentant légal (mineur)
        {"field_id": "Zone de texte 8_35", "value": d.get("rep_nom", "")},
        {"field_id": "Zone de texte 8_37", "value": d.get("rep_num_voie", "")},
        {"field_id": "Zone de texte 8_36", "value": d.get("rep_voie", "")},
        {"field_id": "Zone de texte 8_38", "value": d.get("rep_complement", "")},
        {"field_id": "Zone de texte 8_39", "value": d.get("rep_cp", "")},
        {"field_id": "Zone de texte 8_40", "value": d.get("rep_commune", "")},
        {"field_id": "Zone de texte 8_41", "value": d.get("rep_mail", "")},
        # Maître
        {"field_id": "Zone de texte 8_42", "value": d.get("maitre_nom", "")},
        {"field_id": "Zone de texte 8_43", "value": d.get("maitre_prenom", "")},
        {"field_id": "Zone de texte 21_4", "value": d.get("maitre_dn_j", "")},
        {"field_id": "Zone de texte 21_5", "value": d.get("maitre_dn_m", "")},
        {"field_id": "Zone de texte 21_6", "value": d.get("maitre_dn_a", "")},
        {"field_id": "Zone de texte 8_44", "value": d.get("maitre_mail", "")},
        {"field_id": "Zone de texte 8_45", "value": d.get("maitre_emploi", "")},
        {"field_id": "Zone de texte 8_50", "value": d.get("maitre_diplome", "")},
        {"field_id": "Zone de texte 8_52", "value": d.get("maitre_niveau_diplome", "")},
        {"field_id": "Case #C3#A0 cocher 6", "value": _yes(True)},
        # CONTRAT
        {"field_id": "Zone de texte 8_54", "value": d.get("contrat_mode", "1")},  # mode contractuel (1 = durée limitée)
        {"field_id": "Zone de texte 8_71", "value": type_contrat},
        {"field_id": "Zone de texte 8_70", "value": d.get("contrat_derogation", "")},
        {"field_id": "Zone de texte 21_16", "value": d.get("contrat_conclusion_j", "")},
        {"field_id": "Zone de texte 21_17", "value": d.get("contrat_conclusion_m", "")},
        {"field_id": "Zone de texte 21_18", "value": d.get("contrat_conclusion_a", "")},
        {"field_id": "Zone de texte 21_19", "value": d.get("contrat_debut_j", "")},
        {"field_id": "Zone de texte 21_20", "value": d.get("contrat_debut_m", "")},
        {"field_id": "Zone de texte 21_21", "value": d.get("contrat_debut_a", "")},
        {"field_id": "Zone de texte 21_22", "value": d.get("contrat_pratique_j") or d.get("contrat_debut_j", "")},
        {"field_id": "Zone de texte 21_23", "value": d.get("contrat_pratique_m") or d.get("contrat_debut_m", "")},
        {"field_id": "Zone de texte 21_24", "value": d.get("contrat_pratique_a") or d.get("contrat_debut_a", "")},
        {"field_id": "Zone de texte 21_10", "value": d.get("contrat_fin_j", "")},
        {"field_id": "Zone de texte 21_11", "value": d.get("contrat_fin_m", "")},
        {"field_id": "Zone de texte 21_12", "value": d.get("contrat_fin_a", "")},
        {"field_id": "Zone de texte 8_68", "value": d.get("contrat_duree_h", "35")},
        {"field_id": "Zone de texte 8_69", "value": d.get("contrat_duree_min", "00")},
        {"field_id": "Case #C3#A0 cocher 5_13", "value": _yes(bool(d.get("machines_dangereuses")))},
        {"field_id": "Case #C3#A0 cocher 5_14", "value": _yes(not d.get("machines_dangereuses"))},
    ]

    LIGNES = [
        {
            "a": {"dj": "Zone de texte 21_81", "dm": "Zone de texte 21_82", "da": "Zone de texte 21_83",
                  "fj": "Zone de texte 21_84", "fm": "Zone de texte 21_85", "fa": "Zone de texte 21_86",
                  "pct": "Zone de texte 8_95", "base": "Zone de texte 8_96"},
            "b": {"dj": "Zone de texte 21_87", "dm": "Zone de texte 21_88", "da": "Zone de texte 21_89",
                  "fj": "Zone de texte 21_90", "fm": "Zone de texte 21_91", "fa": "Zone de texte 21_92",
                  "pct": "Zone de texte 8_97", "base": "Zone de texte 8_98"},
        },
        {
            "a": {"dj": "Zone de texte 21_37", "dm": "Zone de texte 21_38", "da": "Zone de texte 21_39",
                  "fj": "Zone de texte 21_40", "fm": "Zone de texte 21_41", "fa": "Zone de texte 21_42",
                  "pct": "Zone de texte 8_56", "base": "Zone de texte 8_57"},
            "b": {"dj": "Zone de texte 21_43", "dm": "Zone de texte 21_44", "da": "Zone de texte 21_45",
                  "fj": "Zone de texte 21_46", "fm": "Zone de texte 21_47", "fa": "Zone de texte 21_48",
                  "pct": "Zone de texte 8_58", "base": "Zone de texte 8_59"},
        },
        {
            "a": {"dj": "Zone de texte 21_49", "dm": "Zone de texte 21_50", "da": "Zone de texte 21_51",
                  "fj": "Zone de texte 21_52", "fm": "Zone de texte 21_53", "fa": "Zone de texte 21_54",
                  "pct": "Zone de texte 8_60", "base": "Zone de texte 8_61"},
            "b": {"dj": "Zone de texte 21_55", "dm": "Zone de texte 21_56", "da": "Zone de texte 21_57",
                  "fj": "Zone de texte 21_58", "fm": "Zone de texte 21_59", "fa": "Zone de texte 21_60",
                  "pct": "Zone de texte 8_62", "base": "Zone de texte 8_63"},
        },
        {
            "a": {"dj": "Zone de texte 21_61", "dm": "Zone de texte 21_62", "da": "Zone de texte 21_63",
                  "fj": "Zone de texte 21_64", "fm": "Zone de texte 21_65", "fa": "Zone de texte 21_66",
                  "pct": "Zone de texte 8_64", "base": "Zone de texte 8_65"},
            "b": {"dj": "Zone de texte 21_67", "dm": "Zone de texte 21_68", "da": "Zone de texte 21_69",
                  "fj": "Zone de texte 21_70", "fm": "Zone de texte 21_71", "fa": "Zone de texte 21_72",
                  "pct": "Zone de texte 8_66", "base": "Zone de texte 8_67"},
        },
    ]

    def _fill_sous(m: dict, sp) -> None:
        if sp is None:
            return
        dj, dm, da = parts_date(sp.debut)
        fj, fm, fa = parts_date(sp.fin)
        fields.extend([
            {"field_id": m["dj"], "value": dj},
            {"field_id": m["dm"], "value": dm},
            {"field_id": m["da"], "value": da},
            {"field_id": m["fj"], "value": fj},
            {"field_id": m["fm"], "value": fm},
            {"field_id": m["fa"], "value": fa},
            {"field_id": m["pct"], "value": str(sp.pourcentage)},
            {"field_id": m["base"], "value": sp.base},
        ])

    for i, ligne in enumerate(grille.lignes):
        if i >= len(LIGNES):
            break
        _fill_sous(LIGNES[i]["a"], ligne["periode_a"])
        _fill_sous(LIGNES[i]["b"], ligne["periode_b"])

    euros, cents = format_euros(grille.salaire_embauche)
    # Avantages en nature (page 2) : nourriture € / repas, logement € / mois
    for montant, (fe, fc) in ((d.get("avantage_nourriture"), ("Zone de texte 21_75", "Zone de texte 21_76")),
                              (d.get("avantage_logement"), ("Zone de texte 21_77", "Zone de texte 21_78"))):
        if montant:
            ae, ac = format_euros(float(montant))
            fields.extend([{"field_id": fe, "value": ae}, {"field_id": fc, "value": ac}])
    fields.extend([
        {"field_id": "Zone de texte 8_72", "value": euros},
        {"field_id": "Zone de texte 21_73", "value": cents},
        {"field_id": "Zone de texte 21_74", "value": d.get("caisse_retraite", "")},
        # Formation CFI
        {"field_id": "Case #C3#A0 cocher 5_11", "value": _yes(False)},
        {"field_id": "Case #C3#A0 cocher 5_12", "value": _yes(True)},
        {"field_id": "Zone de texte 8_99", "value": cfi["nom"]},
        {"field_id": "Zone de texte 8_77", "value": d.get("diplome_code_type", "38")},
        {"field_id": "Zone de texte 8_100", "value": d.get("diplome_intitule", "")},
        {"field_id": "Zone de texte 8_73", "value": cfi["uai"]},
        {"field_id": "Zone de texte 8_74", "value": cfi["siret"]},
        {"field_id": "Zone de texte 8_75", "value": d.get("diplome_code", "")},
        {"field_id": "Zone de texte 8_76", "value": d.get("diplome_rncp", "")},
        {"field_id": "Zone de texte 8_79", "value": cfi["adresse"]["numero"]},
        {"field_id": "Zone de texte 8_80", "value": cfi["adresse"]["voie"]},
        {"field_id": "Zone de texte 8_82", "value": cfi["adresse"]["code_postal"]},
        {"field_id": "Zone de texte 8_78", "value": cfi["adresse"]["commune"]},
        {"field_id": "Case #C3#A0 cocher 7", "value": _yes(True)},
        {"field_id": "Zone de texte 21_25", "value": d.get("formation_debut_cfa_j", "")},
        {"field_id": "Zone de texte 21_26", "value": d.get("formation_debut_cfa_m", "")},
        {"field_id": "Zone de texte 21_27", "value": d.get("formation_debut_cfa_a", "")},
        {"field_id": "Zone de texte 21_28", "value": d.get("formation_fin_examens_j", "")},
        {"field_id": "Zone de texte 21_29", "value": d.get("formation_fin_examens_m", "")},
        {"field_id": "Zone de texte 21_30", "value": d.get("formation_fin_examens_a", "")},
        {"field_id": "Zone de texte 21_80", "value": str(d.get("formation_heures", "420"))},
        {"field_id": "Zone de texte 8_102", "value": str(d.get("formation_heures_distance", "0"))},
        {"field_id": "Case #C3#A0 cocher 8", "value": _yes(True)},
        {"field_id": "Zone de texte 8_90", "value": d.get("fait_a", "Marseille")},
    ])
    return fields


def generate_cerfa(
    data: dict[str, Any],
    grille: GrilleRemuneration,
    output_pdf: Path | str,
    template: Path | str | None = None,
) -> Path:
    template = Path(template or MODELES_DIR / "cerfa_10103_14.pdf")
    output_pdf = Path(output_pdf)
    output_pdf.parent.mkdir(parents=True, exist_ok=True)

    fields = build_fields(data, grille)
    by_name = {f["field_id"]: f["value"] for f in fields}

    doc = fitz.open(template)
    for page in doc:
        for w in page.widgets() or []:
            name = w.field_name
            if name not in by_name:
                continue
            val = by_name[name]
            if w.field_type_string == "CheckBox":
                w.field_value = bool(val)
            else:
                if val is None or val is False:
                    continue
                w.field_value = str(val)
            w.update()
    doc.save(output_pdf, incremental=False, encryption=fitz.PDF_ENCRYPT_NONE)
    doc.close()
    return output_pdf


def data_from_dates(
    *,
    date_naissance: date,
    date_conclusion: date,
    date_debut: date,
    date_fin: date,
    date_debut_cfa: date | None = None,
    date_fin_examens: date | None = None,
    date_pratique: date | None = None,
    maitre_naissance: date | None = None,
) -> dict[str, str]:
    out: dict[str, str] = {}
    mapping = {
        "apprenti_dn": date_naissance,
        "contrat_conclusion": date_conclusion,
        "contrat_debut": date_debut,
        "contrat_fin": date_fin,
        "contrat_pratique": date_pratique or date_debut,
        "formation_debut_cfa": date_debut_cfa or date_debut,
        "formation_fin_examens": date_fin_examens or date_fin,
        "maitre_dn": maitre_naissance,
    }
    for prefix, d in mapping.items():
        j, m, a = parts_date(d)
        out[f"{prefix}_j"] = j
        out[f"{prefix}_m"] = m
        out[f"{prefix}_a"] = a
    return out
