"""
Simulateur du coût d'un contrat d'apprentissage pour l'employeur (façon calculatrice AKTO).

Coût estimé = salaires bruts (+ charges patronales résiduelles saisies)
              + reste à charge formation
              − aides (aide à l'embauche État, aide Agefiph, aide AKTO fonction tutorale HCR)

Toutes les valeurs sont prévisionnelles. Les règles et montants sont dans config/aides.yaml,
config/smic.yaml et config/cfi.yaml.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.config_loader import cfi_config, load_yaml
from app.echeancier import calculer_echeancier
from app.remuneration import (
    _cents,
    _d,
    calculer_remuneration,
    echeancier_mensuel,
    is_idcc_hcr,
)


def _bool(v: Any) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in {"1", "true", "on", "oui", "o", "yes"}
    return bool(v)


def _float(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        return float(str(v).replace(",", ".").replace(" ", "").replace(" ", ""))
    except ValueError:
        return default


def duree_jours(debut: date, fin: date) -> int:
    return (fin - debut).days + 1


def duree_mois(debut: date, fin: date) -> int:
    return max(0, round(duree_jours(debut, fin) / 30.4375))


_NPEC_IDCC: dict | None = None


def _table_npec_idcc() -> dict:
    global _NPEC_IDCC
    if _NPEC_IDCC is None:
        t = load_yaml("npec_idcc")
        t["_index"] = {c: g["npec"] for g in t.get("groupes") or [] for c in g["idcc"]}
        _NPEC_IDCC = t
    return _NPEC_IDCC


def npec_info(formation_key: str | None, d_concl: date, idcc: str | None = None) -> tuple[float | None, str]:
    """
    NPEC annuel applicable selon la date de conclusion et l'IDCC de l'employeur.
    Contrats conclus depuis le 01/09/2026 : table AKTO par IDCC (config/npec_idcc.yaml).
    Avant : valeurs historiques CFI (config/cfi.yaml). Retourne (montant, alerte éventuelle).
    """
    f = (cfi_config().get("formations") or {}).get(formation_key or "")
    if not f:
        return None, ""
    digits = "".join(c for c in str(idcc or "") if c.isdigit())
    code = digits.zfill(4) if digits else ""
    t = _table_npec_idcc()
    if formation_key in (t.get("formations") or []) and d_concl >= _d(t["applicable_depuis"]):
        i = t["formations"].index(formation_key)
        if not code:
            return float(t["defaut"][i]), "IDCC de l'employeur non renseigné : NPEC le plus courant utilisé, à vérifier."
        if code not in t["_index"]:
            return float(t["defaut"][i]), (f"IDCC {code} absent de la calculatrice AKTO : NPEC le plus courant "
                                           "utilisé, à vérifier.")
        val = t["_index"][code][i]
        if not val:
            return None, (f"La calculatrice AKTO ne donne pas de NPEC pour l'IDCC {code} et cette formation : "
                          "saisis-le à la main après vérification.")
        return float(val), ""
    val = f.get("npec_annuel")
    for h in sorted(f.get("npec_historique") or [], key=lambda x: str(x["depuis"])):
        if _d(h["depuis"]) <= d_concl:
            val = h["montant"]
    return (float(val) if val is not None else None), ""


def npec_pour(formation_key: str | None, d_concl: date, idcc: str | None = None) -> float | None:
    return npec_info(formation_key, d_concl, idcc)[0]


# ---------------------------------------------------------------------------
# Aides
# ---------------------------------------------------------------------------

def aide_embauche(
    *, d_concl: date, d_debut: date, d_fin: date, niveau: int, moins_250: bool,
    quota_250: bool, rqth: bool, deja_percue: bool,
) -> dict[str, Any]:
    cfg = load_yaml("aides")["aide_embauche"]
    item = {"code": "aide_etat", "libelle": "Aide à l'embauche d'un apprenti (État, versée par l'ASP)", "montant": 0.0}
    if deja_percue:
        return {**item, "statut": "non_eligible",
                "detail": "Déjà perçue pour le même apprenti et la même certification."}
    periode = next((p for p in cfg["periodes"]
                    if _d(p["conclu_du"]) <= d_concl <= _d(p["conclu_au"])), None)
    if periode is None:
        return {**item, "statut": "info",
                "detail": "Non calculée pour un contrat conclu avant le 24/02/2025."}

    n = min(max(int(niveau or 3), 3), 8)
    if n >= 8:
        return {**item, "statut": "non_eligible", "detail": "Niveau 8 (doctorat) : pas d'aide."}

    bareme = periode
    note = ""
    if periode.get("debut_avant") and d_debut >= _d(periode["debut_avant"]):
        bareme = {**cfg["debut_2027_aide_unique"], "plus_250_quota": {}}
        note = ("Début d'exécution en 2027 : seule l'aide unique (< 250 salariés, niveau ≤ 4) est garantie "
                "à ce jour ; l'aide exceptionnelle 2027 dépend du budget 2027.")

    if rqth and n <= int(bareme.get("handicap_niveau_max", 7)):
        montant = float(cfg["handicap"])
        detail = "Apprenti reconnu travailleur handicapé (RQTH)."
    elif moins_250:
        montant = float((bareme.get("moins_250") or {}).get(str(n), 0))
        detail = f"Entreprise de moins de 250 salariés, diplôme de niveau {n}."
    else:
        montant = float((bareme.get("plus_250_quota") or {}).get(str(n), 0)) if quota_250 else 0.0
        detail = (f"250 salariés et plus, niveau {n}, objectif alternants atteint." if quota_250
                  else "250 salariés et plus : aide seulement si l'objectif de 5 % d'alternants (ou +10 %) est atteint.")

    jours = duree_jours(d_debut, d_fin)
    if montant > 0:
        if d_concl >= _d(cfg["prorata_jours_depuis"]):
            if jours < 365:
                montant = montant * jours / 365
                detail += f" Proratisée : {jours} jours / 365."
        else:
            mois = duree_mois(d_debut, d_fin)
            if mois < 12:
                montant = montant * mois / 12
                detail += f" Proratisée : {mois} mois / 12."
    if note:
        detail += " " + note
    return {**item, "montant": _cents(montant), "statut": "ok" if montant > 0 else "non_eligible",
            "detail": detail, "periode": periode["id"]}


def aide_agefiph(*, rqth: bool, cdi: bool, d_debut: date, d_fin: date) -> dict[str, Any]:
    item = {"code": "aide_agefiph", "libelle": "Aide Agefiph à l'embauche d'un apprenti handicapé", "montant": 0.0}
    if not rqth:
        return {**item, "statut": "non_eligible", "detail": "Seulement si l'apprenti a une RQTH."}
    cfg = load_yaml("aides")["agefiph"]
    if cdi:
        return {**item, "montant": float(cfg["cdi"]), "statut": "ok", "detail": "Contrat en CDI."}
    mois = duree_mois(d_debut, d_fin)
    if mois < int(cfg["cdd_min_mois"]):
        return {**item, "statut": "non_eligible", "detail": "Le contrat doit durer au moins 6 mois."}
    montant = min(round(float(cfg["cdd_fixe"]) + mois * float(cfg["cdd_par_mois"])), float(cfg["cdd_max"]))
    return {**item, "montant": float(montant), "statut": "ok",
            "detail": f"CDD de {mois} mois (100 € + 66,67 €/mois, plafond 2 500 €). Demande à faire auprès de l'Agefiph."}


def aide_eft_hcr(*, hcr: bool, d_concl: date, d_debut: date, d_fin: date, rqth: bool,
                 titre_eligible: bool) -> dict[str, Any]:
    item = {"code": "aide_eft", "libelle": "AKTO — aide à l'exercice de la fonction tutorale (HCR)", "montant": 0.0}
    if not hcr:
        return {**item, "statut": "info",
                "detail": "Dépend de votre branche : à vérifier dans la calculatrice AKTO (IDCC ≠ 1979)."}
    cfg = load_yaml("aides")["eft_hcr"]
    if d_concl < _d(cfg["depuis"]):
        return {**item, "statut": "info", "detail": "Règles HCR antérieures au 02/01/2026 non intégrées."}
    mt = float(cfg["montant_mensuel"])
    if rqth:
        mois = min(int(cfg["mois_rqth"]), max(duree_mois(d_debut, d_fin), 0))
        detail = f"Apprenti RQTH : {mt:.0f} € × {mois} mois."
    elif titre_eligible:
        mois = int(cfg["mois_titre_eligible"])
        detail = f"TFP (commis, cuisinier, serveur, barman) : {mt:.0f} € × {mois} mois."
    else:
        return {**item, "statut": "non_eligible",
                "detail": "Réservée en HCR aux TFP Commis de cuisine / Cuisinier / Serveur / Barman et aux apprentis RQTH."}
    return {**item, "montant": _cents(mt * mois), "statut": "ok", "detail": detail}


# ---------------------------------------------------------------------------
# Simulation complète
# ---------------------------------------------------------------------------

def simuler_cout(p: dict[str, Any]) -> dict[str, Any]:
    from app.pipeline import parse_date  # import local (évite l'import circulaire)

    today = date.today()
    d_debut = parse_date(p.get("d_debut"), today)
    d_fin = parse_date(p.get("d_fin"), d_debut)
    d_concl = parse_date(p.get("d_concl"), d_debut)
    dn = parse_date(p.get("apprenti_dn"), date(today.year - 18, 1, 1))
    if d_fin < d_debut:
        raise ValueError("La date de fin doit être après la date de début du contrat.")

    idcc = str(p.get("employeur_idcc") or "")
    hcr = _bool(p.get("use_hcr")) or is_idcc_hcr(idcc)
    rqth = _bool(p.get("apprenti_rqth"))
    smic_override = _float(p.get("smic_val")) or None
    heures = _float(p.get("contrat_duree_h"), 35) + _float(p.get("contrat_duree_min"), 0) / 60

    formation_key = p.get("formation_key") or ""
    f = (cfi_config().get("formations") or {}).get(formation_key) or {}
    niveau = int(_float(p.get("diplome_niveau") or f.get("niveau") or 3, 3))

    # 1. Rémunération
    grille = calculer_remuneration(
        date_naissance=dn, date_debut=d_debut, date_fin=d_fin, use_hcr=hcr, idcc=idcc,
        annee_depart=int(_float(p.get("annee_depart"), 1)), smic_override=smic_override,
    )
    ech = echeancier_mensuel(
        date_naissance=dn, date_debut=d_debut, date_fin=d_fin, use_hcr=hcr, idcc=idcc,
        annee_depart=int(_float(p.get("annee_depart"), 1)), smic_override=smic_override, heures_hebdo=heures,
    )
    taux_charges = max(0.0, _float(p.get("charges_patronales_pct"), 0.0))
    charges = _cents(ech["total"] * taux_charges / 100)

    # 2. Formation (prise en charge OPCO) — même calcul que la calculatrice AKTO et la convention
    jours = duree_jours(d_debut, d_fin)
    npec_auto, npec_alerte = npec_info(formation_key, d_concl, idcc)
    npec = _float(p.get("npec_annuel")) or (npec_auto or 0.0)
    cout_cfa_annuel = _float(p.get("cout_cfa_annuel")) or npec
    part_cfg = load_yaml("aides")["participation_employeur"]
    participation = float(part_cfg["montant"]) if (
        niveau >= int(part_cfg["niveau_min"]) and d_concl >= _d(part_cfg["depuis"])) else 0.0
    ech_opco = calculer_echeancier(
        npec, d_debut, d_fin,
        cout_cfa_total=(cout_cfa_annuel * jours / 365) if cout_cfa_annuel != npec else None,
        participation=participation,
    ) if npec > 0 else None
    facture = float(ech_opco.cout_total + ech_opco.reste_a_charge) if ech_opco else 0.0
    npec_prorata = float(ech_opco.cout_total) if ech_opco else 0.0
    pec_opco = float(ech_opco.prise_en_charge) if ech_opco else 0.0
    reste_formation = float(ech_opco.reste_a_charge) if ech_opco else 0.0

    # 3. Aides
    aides = [
        aide_embauche(d_concl=d_concl, d_debut=d_debut, d_fin=d_fin, niveau=niveau,
                      moins_250=(p.get("effectif_tranche") or "m250") != "p250",
                      quota_250=_bool(p.get("quota_250")), rqth=rqth,
                      deja_percue=_bool(p.get("aide_deja_percue"))),
        aide_eft_hcr(hcr=hcr, d_concl=d_concl, d_debut=d_debut, d_fin=d_fin, rqth=rqth,
                     titre_eligible=bool(f.get("eft_hcr"))),
        aide_agefiph(rqth=rqth, cdi=(str(p.get("contrat_mode") or "") == "2" or p.get("type_contrat_duree") == "cdi"),
                     d_debut=d_debut, d_fin=d_fin),
    ]
    total_aides = _cents(sum(a["montant"] for a in aides))

    cout_brut = _cents(ech["total"] + charges + reste_formation)
    cout_net = _cents(max(0.0, cout_brut - total_aides))
    nb_mois = max(1, len(ech["mois"]))

    warnings = list(grille.warnings)
    if npec_alerte and not _float(p.get("npec_annuel")):
        warnings.append(npec_alerte)
    if f.get("npec_note") and d_concl < date(2026, 9, 1):
        warnings.append(f"NPEC {f.get('label')} : {f['npec_note']}.")
    if cout_cfa_annuel > npec > 0:
        warnings.append("Le coût CFA dépasse le NPEC : la différence reste à la charge de l'employeur.")

    return {
        "entree": {
            "d_concl": d_concl.isoformat(), "d_debut": d_debut.isoformat(), "d_fin": d_fin.isoformat(),
            "jours": jours, "mois": duree_mois(d_debut, d_fin), "hcr": hcr, "rqth": rqth,
            "niveau": niveau, "heures_hebdo": round(heures, 2), "formation": f.get("label") or "",
        },
        "remuneration": {
            "salaire_embauche": grille.salaire_embauche,
            "grille": grille.grille,
            "periodes": [x.as_dict() for x in grille.periodes],
            "par_annee": ech["par_annee"],
            "mois": ech["mois"],
            "total_brut": ech["total"],
        },
        "charges": {"taux": taux_charges, "montant": charges},
        "formation": {
            "npec_annuel": npec, "cout_cfa_annuel": cout_cfa_annuel, "jours": jours,
            "cout_facture": facture, "npec_prorata": npec_prorata, "pec_opco": pec_opco,
            "participation_obligatoire": participation, "reste_a_charge": reste_formation,
            "echeancier": ech_opco.as_dict()["echeances"] if ech_opco else [],
        },
        "aides": aides,
        "total_aides": total_aides,
        "cout_brut": cout_brut,
        "cout_net": cout_net,
        "cout_mensuel_moyen": _cents(cout_net / nb_mois),
        "warnings": warnings,
        "hypotheses": [
            "Montants prévisionnels, sans valeur d'accord de financement (comme la calculatrice AKTO).",
            "Salaires : SMIC/SMC connus à ce jour, mois incomplets au prorata des jours.",
            "Charges patronales : non incluses (comme AKTO), sauf taux saisi — la réduction générale (RGDU) s'applique aussi aux apprentis.",
            "Prise en charge OPCO = NPEC / 365 × jours de contrat, échéancier identique à la calculatrice AKTO.",
        ],
    }
