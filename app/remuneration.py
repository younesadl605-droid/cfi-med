"""
Rémunération CERFA 10103*14 — notice AKTO / 51649 + avenant HCR n°35 (IDCC 1979).

Référence validée légal : CERFA_SOUALAH_Mohammed.pdf
  né 05/08/2008 · contrat 01/08/2026 → 31/07/2027 (SMIC 1 867,02 €)
  → 01/08–31/08/2026 : 27 % SMIC
  → 01/09/2026–31/07/2027 : 43 % SMIC
  → salaire embauche 504,09 €

HCR (avenant 35, depuis 01/08/2025) — si IDCC 1979 :
  16-17 ans : 35 / 45 / 59
  18-20 ans : 45 / 55 / 71
  21-25 ans : 55 / 70 / 82
  26+       : 100 / 100 / 100
  Base : SMC du niveau I, échelon = année d'exécution (1, 2, 3), ou SMIC si plus favorable.

SMIC : pris à la date considérée dans l'historique de config/smic.yaml (au-delà de la
dernière revalorisation connue, on garde la dernière valeur).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.config_loader import load_yaml, smic_config

HEURES_MENSUELLES = 151.67

# Montants publiés (service-public) pour le SMIC 1 867,02 € — priorité sur le calcul brut
# pour coller au CERFA de référence (504,09 € à 27 %). Clé = SMIC mensuel.
_PUBLISHED: dict[float, dict[int, float]] = {
    1867.02: {
        27: 504.09,
        35: 653.46,
        39: 728.14,
        43: 802.82,
        45: 840.16,
        51: 952.18,
        53: 989.52,
        55: 1026.86,
        59: 1101.54,
        61: 1138.88,
        67: 1250.90,
        70: 1306.91,
        71: 1325.58,
        78: 1456.28,
        82: 1530.96,
        100: 1867.02,
    },
}


# ---------------------------------------------------------------------------
# Données datées : SMIC et SMC HCR
# ---------------------------------------------------------------------------

def _d(s: str | date) -> date:
    if isinstance(s, date):
        return s
    y, m, j = (int(x) for x in str(s)[:10].split("-"))
    return date(y, m, j)


def _fr(x: float) -> str:
    """1897.35 → « 1 897,35 »."""
    return f"{x:,.2f}".replace(",", "\u202f").replace(".", ",")


def _cents(x: float | Decimal) -> float:
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def smic_historique(cfg: dict | None = None) -> list[tuple[date, float, float]]:
    """[(depuis, horaire, mensuel)] trié par date."""
    cfg = cfg or smic_config()
    hist = (cfg.get("smic") or {}).get("historique") or []
    out = [(_d(h["depuis"]), float(h.get("horaire") or 0), float(h["mensuel"])) for h in hist]
    if not out:
        m = float(cfg["smic"]["mensuel_brut"])
        out = [(date(2000, 1, 1), round(m / HEURES_MENSUELLES, 2), m)]
    return sorted(out)


def smic_au(on: date | None = None, cfg: dict | None = None) -> float:
    """SMIC mensuel brut (35 h) en vigueur à la date donnée (aujourd'hui par défaut)."""
    cfg = cfg or smic_config()
    on = on or date.today()
    hist = smic_historique(cfg)
    val = hist[0][2]
    for depuis, _h, mensuel in hist:
        if depuis <= on:
            val = mensuel
    return val


def smic_changements(cfg: dict | None = None) -> list[date]:
    return [d for d, _h, _m in smic_historique(cfg)]


def smc_hcr_mensuel(echelon: int, on: date, cfg: dict | None = None) -> float | None:
    """SMC mensuel (151,67 h) du niveau I HCR pour l'échelon 1/2/3 à une date."""
    cfg = cfg or smic_config()
    grilles = sorted(((cfg.get("hcr") or {}).get("smc_niveau1") or []), key=lambda g: str(g["depuis"]))
    taux = None
    for g in grilles:
        if _d(g["depuis"]) <= on:
            taux = g["horaire"]
    if not taux:
        legacy = (cfg.get("hcr") or {}).get("smc_mensuel")
        return float(legacy) if legacy else None
    idx = min(max(echelon, 1), len(taux)) - 1
    return _cents(Decimal(str(taux[idx])) * Decimal(str(HEURES_MENSUELLES)))


def smc_changements(cfg: dict | None = None) -> list[date]:
    cfg = cfg or smic_config()
    return [_d(g["depuis"]) for g in ((cfg.get("hcr") or {}).get("smc_niveau1") or [])]


# ---------------------------------------------------------------------------
# Structures
# ---------------------------------------------------------------------------

@dataclass
class SousPeriode:
    debut: date
    fin: date
    age: int
    pourcentage: int
    base: str
    montant: float
    annee_execution: int
    base_montant: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "debut": self.debut.isoformat(),
            "fin": self.fin.isoformat(),
            "age": self.age,
            "pourcentage": self.pourcentage,
            "base": self.base,
            "base_montant": round(self.base_montant, 2),
            "montant": round(self.montant, 2),
            "annee_execution": self.annee_execution,
        }


@dataclass
class GrilleRemuneration:
    periodes: list[SousPeriode]
    salaire_embauche: float
    smic_mensuel: float
    grille: str
    warnings: list[str] = field(default_factory=list)

    @property
    def lignes(self) -> list[dict]:
        by_y: dict[int, list[SousPeriode]] = {}
        for p in self.periodes:
            by_y.setdefault(p.annee_execution, []).append(p)
        out = []
        for y in sorted(by_y):
            segs = sorted(by_y[y], key=lambda s: s.debut)
            out.append({"annee": y, "periode_a": segs[0], "periode_b": segs[1] if len(segs) > 1 else None})
        return out


# ---------------------------------------------------------------------------
# Âge, tranches, pourcentages
# ---------------------------------------------------------------------------

def age_au(birth: date, on: date) -> int:
    a = on.year - birth.year
    if (on.month, on.day) < (birth.month, birth.day):
        a -= 1
    return max(0, a)


def _first_of_next_month(d: date) -> date:
    return date(d.year + (1 if d.month == 12 else 0), 1 if d.month == 12 else d.month + 1, 1)


def _add_years(d: date, n: int) -> date:
    try:
        return date(d.year + n, d.month, d.day)
    except ValueError:
        return date(d.year + n, d.month, 28)


def _tranche(age: int) -> int:
    if age < 18:
        return 0
    if age < 21:
        return 1
    if age < 26:
        return 2
    return 3


def _pct_from_table(age: int, annee_exec: int, table: list[dict]) -> int:
    idx = min(max(annee_exec, 1), 3) - 1
    for t in table:
        if t["age_min"] <= age <= t["age_max"]:
            return int(t["pct"][idx])
    return 100


def pourcentage_legal(age: int, annee_exec: int, cfg: dict | None = None) -> int:
    cfg = cfg or smic_config()
    return _pct_from_table(age, annee_exec, cfg["legal"])


def pourcentage_hcr(age: int, annee_exec: int, cfg: dict | None = None) -> int:
    """Grille avenant HCR n°35 (IDCC 1979)."""
    cfg = cfg or smic_config()
    hcr = cfg.get("hcr") or {}
    table = hcr.get("grille")
    if table:
        return _pct_from_table(age, annee_exec, table)
    maj = int(hcr.get("majoration_points") or 0)
    return min(100, pourcentage_legal(age, annee_exec, cfg) + maj)


def is_idcc_hcr(idcc: str | int | None) -> bool:
    digits = "".join(c for c in str(idcc or "") if c.isdigit())
    return digits.lstrip("0") == "1979"


def _base_mensuelle(annee_exec: int, on: date, use_hcr: bool, cfg: dict, smic_fixe: float | None) -> tuple[str, float]:
    """(libellé SMIC|SMC, montant mensuel de la base) à une date."""
    smic = float(smic_fixe) if smic_fixe else smic_au(on, cfg)
    if use_hcr:
        smc = smc_hcr_mensuel(min(max(annee_exec, 1), 3), on, cfg)
        if smc and smc > smic + 0.005:
            return "SMC", smc
    return "SMIC", smic


def _pct(age: int, annee_exec: int, use_hcr: bool, cfg: dict) -> int:
    return pourcentage_hcr(age, annee_exec, cfg) if use_hcr else pourcentage_legal(age, annee_exec, cfg)


def _montant(pct: int, base_label: str, base_val: float) -> float:
    pub = _PUBLISHED.get(round(base_val, 2))
    if base_label == "SMIC" and pub and pct in pub:
        return pub[pct]
    return _cents(Decimal(str(base_val)) * Decimal(pct) / Decimal(100))


# ---------------------------------------------------------------------------
# Découpage du contrat
# ---------------------------------------------------------------------------

def _split_age(year_start: date, year_end: date, birth: date) -> list[tuple[date, date, int]]:
    if year_start > year_end:
        return []
    cuts: list[date] = []
    for y in range(year_start.year, year_end.year + 2):
        try:
            bday = date(y, birth.month, birth.day)
        except ValueError:
            bday = date(y, birth.month, 28)
        if year_start <= bday <= year_end:
            age_before = age_au(birth, bday - timedelta(days=1))
            effect = _first_of_next_month(bday)
            age_after = age_au(birth, effect)
            if year_start < effect <= year_end and _tranche(age_before) != _tranche(age_after):
                cuts.append(effect)
    cuts = sorted(set(cuts))
    segs: list[tuple[date, date, int]] = []
    cur = year_start
    for cut in cuts:
        segs.append((cur, cut - timedelta(days=1), age_au(birth, cur)))
        cur = cut
    segs.append((cur, year_end, age_au(birth, cur)))
    return segs


def _segments(date_naissance: date, date_debut: date, date_fin: date, annee_depart: int):
    """Itère (debut, fin, age, annee_execution) : découpage par année d'exécution et tranche d'âge."""
    year_i = max(1, min(4, int(annee_depart or 1)))
    offset = 0
    while True:
        y_start = _add_years(date_debut, offset)
        if y_start > date_fin:
            break
        y_end = min(_add_years(date_debut, offset + 1) - timedelta(days=1), date_fin)
        for s, e, age in _split_age(y_start, y_end, date_naissance):
            yield s, e, age, year_i
        if y_end >= date_fin:
            break
        offset += 1
        year_i += 1
        if year_i > 4:
            break


def calculer_remuneration(
    *,
    date_naissance: date,
    date_debut: date,
    date_fin: date,
    use_hcr: bool = False,
    idcc: str | int | None = None,
    annee_depart: int = 1,
    smic_override: float | None = None,
    date_reference: date | None = None,
) -> GrilleRemuneration:
    """
    Grille du CERFA (pourcentages par période + salaire à l'embauche).

    use_hcr=True ou IDCC 1979 → grille avenant HCR n°35 (plus favorable).
    SMIC : smic_override s'il est fourni, sinon SMIC en vigueur au début de chaque période
    (date_reference = date de début d'exécution par défaut pour le salaire à l'embauche).
    """
    cfg = smic_config()
    apply_hcr = bool(use_hcr) or is_idcc_hcr(idcc)
    warnings: list[str] = []
    if date_fin < date_debut:
        raise ValueError("La date de fin doit être après la date de début du contrat.")

    periodes: list[SousPeriode] = []
    for s, e, age, year_i in _segments(date_naissance, date_debut, date_fin, annee_depart):
        on = date_reference if (date_reference and s == date_debut) else s
        label, base_val = _base_mensuelle(year_i, on, apply_hcr, cfg, smic_override)
        pct = _pct(age, year_i, apply_hcr, cfg)
        periodes.append(
            SousPeriode(
                debut=s, fin=e, age=age, pourcentage=pct, base=label,
                montant=_montant(pct, label, base_val), annee_execution=year_i, base_montant=base_val,
            )
        )

    ref = date_reference or date_debut
    smic = float(smic_override) if smic_override else smic_au(ref, cfg)
    last_known = smic_historique(cfg)[-1][0]
    if not smic_override and date_fin > last_known and date_fin > date.today():
        warnings.append(
            "Les montants futurs sont calculés avec le dernier SMIC connu "
            f"({_fr(smic_au(date.today(), cfg))} €) : ils augmenteront à chaque revalorisation."
        )
    return GrilleRemuneration(
        periodes=periodes,
        salaire_embauche=periodes[0].montant if periodes else 0.0,
        smic_mensuel=smic,
        grille="hcr" if apply_hcr else "legal",
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Échéancier mensuel (coût employeur)
# ---------------------------------------------------------------------------

def _heures_sup_mensuelles(heures_hebdo: float, tranches: list[dict]) -> float:
    """Équivalent mensuel « heures × (1+majoration) » des heures au-delà de 35 h."""
    if heures_hebdo <= 35:
        return 0.0
    total = 0.0
    for t in tranches:
        h = max(0.0, min(heures_hebdo, float(t["a"])) - float(t["de"]))
        total += h * (1 + float(t["taux"]))
    return total * 52 / 12


def echeancier_mensuel(
    *,
    date_naissance: date,
    date_debut: date,
    date_fin: date,
    use_hcr: bool = False,
    idcc: str | int | None = None,
    annee_depart: int = 1,
    smic_override: float | None = None,
    heures_hebdo: float = 35.0,
) -> dict[str, Any]:
    """
    Salaire brut mois par mois sur toute la durée du contrat.
    - SMIC/SMC pris à chaque date (revalorisations connues), dernier connu ensuite.
    - Mois incomplets proratisés en jours calendaires.
    - Heures > 35 h : majorations HCR (si HCR) ou légales ; < 35 h : prorata.
    """
    cfg = smic_config()
    aides = load_yaml("aides")
    apply_hcr = bool(use_hcr) or is_idcc_hcr(idcc)
    tranches = (aides.get("heures_sup") or {}).get("hcr" if apply_hcr else "legal") or []
    heures_hebdo = float(heures_hebdo or 35)
    coef_temps = min(heures_hebdo, 35.0) / 35.0
    hs_equiv = _heures_sup_mensuelles(heures_hebdo, tranches)

    bornes_taux = sorted(set(smic_changements(cfg) + (smc_changements(cfg) if apply_hcr else [])))
    mois: dict[str, dict[str, Any]] = {}
    for s, e, age, year_i in _segments(date_naissance, date_debut, date_fin, annee_depart):
        pct = _pct(age, year_i, apply_hcr, cfg)
        cur = s
        while cur <= e:
            fin_mois = _first_of_next_month(cur) - timedelta(days=1)
            prochaine_borne = min((b for b in bornes_taux if b > cur), default=date.max)
            stop = min(e, fin_mois, prochaine_borne - timedelta(days=1))
            label, base_val = _base_mensuelle(year_i, cur, apply_hcr, cfg, smic_override)
            mensuel = base_val * pct / 100 * coef_temps
            mensuel += (base_val * pct / 100) / HEURES_MENSUELLES * hs_equiv
            jours_mois = fin_mois.day
            part = ((stop - cur).days + 1) / jours_mois
            key = f"{cur.year:04d}-{cur.month:02d}"
            m = mois.setdefault(key, {"mois": key, "annee_execution": year_i, "brut": 0.0, "pourcentage": pct, "base": label})
            m["brut"] += mensuel * part
            m["pourcentage"], m["base"] = pct, label
            cur = stop + timedelta(days=1)

    lignes = [{**m, "brut": _cents(m["brut"])} for m in sorted(mois.values(), key=lambda x: x["mois"])]
    par_annee: dict[int, float] = {}
    for m in lignes:
        par_annee[m["annee_execution"]] = par_annee.get(m["annee_execution"], 0.0) + m["brut"]
    return {
        "mois": lignes,
        "par_annee": {str(k): _cents(v) for k, v in sorted(par_annee.items())},
        "total": _cents(sum(m["brut"] for m in lignes)),
        "heures_hebdo": heures_hebdo,
        "grille": "hcr" if apply_hcr else "legal",
    }


def format_euros(montant: float) -> tuple[str, str]:
    d = Decimal(str(montant)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    euros = int(d)
    cents = int((d - Decimal(euros)) * 100)
    return str(euros), f"{cents:02d}"


def parts_date(d: date | None) -> tuple[str, str, str]:
    if not d:
        return "", "", ""
    return f"{d.day:02d}", f"{d.month:02d}", f"{d.year:04d}"
