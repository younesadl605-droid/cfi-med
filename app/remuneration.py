"""
Rémunération CERFA 10103*14 — notice AKTO / 51649.

Référence validée : CERFA_SOUALAH_Mohammed.pdf
  né 05/08/2008 · contrat 01/08/2026 → 31/07/2027
  → 01/08–31/08/2026 : 27 % SMIC
  → 01/09/2026–31/07/2027 : 43 % SMIC
  → salaire embauche 504,09 €
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.config_loader import smic_config

# Montants officiels service-public (SMIC 1 867,02 €) — priorité sur le calcul brut
# pour coller au CERFA de référence (504,09 € à 27 %).
_PUBLISHED_1867_02 = {
    27: 504.09,
    39: 728.14,
    43: 802.82,
    51: 952.18,
    53: 989.52,
    55: 1026.86,
    61: 1138.88,
    67: 1250.90,
    78: 1456.28,
    100: 1867.02,
}


@dataclass
class SousPeriode:
    debut: date
    fin: date
    age: int
    pourcentage: int
    base: str
    montant: float
    annee_execution: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "debut": self.debut.isoformat(),
            "fin": self.fin.isoformat(),
            "age": self.age,
            "pourcentage": self.pourcentage,
            "base": self.base,
            "montant": round(self.montant, 2),
            "annee_execution": self.annee_execution,
        }


@dataclass
class GrilleRemuneration:
    periodes: list[SousPeriode]
    salaire_embauche: float
    smic_mensuel: float
    grille: str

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


def pourcentage_legal(age: int, annee_exec: int, cfg: dict | None = None) -> int:
    cfg = cfg or smic_config()
    idx = min(max(annee_exec, 1), 3) - 1
    for t in cfg["legal"]:
        if t["age_min"] <= age <= t["age_max"]:
            return int(t["pct"][idx])
    return 100


def _pct_et_base(age: int, annee_exec: int, use_hcr: bool, cfg: dict) -> tuple[int, str]:
    pct = pourcentage_legal(age, annee_exec, cfg)
    base = "SMIC"
    if use_hcr:
        maj = int(cfg.get("hcr", {}).get("majoration_points") or 0)
        pct = min(100, pct + maj)
        smc = float(cfg.get("hcr", {}).get("smc_mensuel") or cfg["smic"]["mensuel_brut"])
        smic = float(cfg["smic"]["mensuel_brut"])
        if age >= 21 and smc > smic:
            base = "SMC"
    return pct, base


def _montant(pct: int, base: str, cfg: dict) -> float:
    ref = float(cfg["smic"]["mensuel_brut"])
    if base == "SMC":
        ref = float(cfg.get("hcr", {}).get("smc_mensuel") or ref)
    # Table officielle si SMIC de référence courant
    if abs(ref - 1867.02) < 0.005 and base == "SMIC" and pct in _PUBLISHED_1867_02:
        return _PUBLISHED_1867_02[pct]
    raw = (Decimal(str(ref)) * Decimal(pct) / Decimal(100)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return float(raw)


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


def calculer_remuneration(
    *,
    date_naissance: date,
    date_debut: date,
    date_fin: date,
    use_hcr: bool = False,
    annee_depart: int = 1,
    smic_override: float | None = None,
) -> GrilleRemuneration:
    cfg = smic_config()
    if smic_override:
        cfg = {**cfg, "smic": {**cfg["smic"], "mensuel_brut": float(smic_override)}}

    smic = float(cfg["smic"]["mensuel_brut"])
    start_idx = max(1, min(4, int(annee_depart or 1)))
    periodes: list[SousPeriode] = []

    year_i = start_idx
    offset = 0
    while True:
        y_start = _add_years(date_debut, offset)
        if y_start > date_fin:
            break
        y_end = min(_add_years(date_debut, offset + 1) - timedelta(days=1), date_fin)
        for s, e, age in _split_age(y_start, y_end, date_naissance):
            pct, base = _pct_et_base(age, year_i, use_hcr, cfg)
            periodes.append(
                SousPeriode(
                    debut=s,
                    fin=e,
                    age=age,
                    pourcentage=pct,
                    base=base,
                    montant=_montant(pct, base, cfg),
                    annee_execution=year_i,
                )
            )
        if y_end >= date_fin:
            break
        offset += 1
        year_i += 1
        if year_i > 4:
            break

    salaire = periodes[0].montant if periodes else 0.0
    return GrilleRemuneration(
        periodes=periodes,
        salaire_embauche=salaire,
        smic_mensuel=smic,
        grille="hcr" if use_hcr else "legal",
    )


def format_euros(montant: float) -> tuple[str, str]:
    d = Decimal(str(montant)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    euros = int(d)
    cents = int((d - Decimal(euros)) * 100)
    return str(euros), f"{cents:02d}"


def parts_date(d: date | None) -> tuple[str, str, str]:
    if not d:
        return "", "", ""
    return f"{d.day:02d}", f"{d.month:02d}", f"{d.year:04d}"
