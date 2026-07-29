"""Tests grille rémunération — cas notice + CERFA SOUALAH de référence."""

from datetime import date
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.remuneration import calculer_remuneration, pourcentage_legal, format_euros


def test_soualah_reference():
    """CERFA_SOUALAH_Mohammed.pdf — valeurs exactes page 2."""
    g = calculer_remuneration(
        date_naissance=date(2008, 8, 5),
        date_debut=date(2026, 8, 1),
        date_fin=date(2027, 7, 31),
        smic_override=1867.02,
    )
    assert len(g.periodes) == 2
    p0, p1 = g.periodes
    assert p0.pourcentage == 27 and p0.base == "SMIC"
    assert p0.debut == date(2026, 8, 1) and p0.fin == date(2026, 8, 31)
    assert p1.pourcentage == 43 and p1.base == "SMIC"
    assert p1.debut == date(2026, 9, 1) and p1.fin == date(2027, 7, 31)
    assert g.salaire_embauche == 504.09
    euros, cents = format_euros(g.salaire_embauche)
    assert euros == "504" and cents == "09"


def test_contrat_initial_18_20_annee1():
    g = calculer_remuneration(
        date_naissance=date(2006, 5, 10),
        date_debut=date(2025, 9, 1),
        date_fin=date(2026, 8, 31),
        smic_override=1867.02,
    )
    assert g.periodes[0].pourcentage == 43
    assert g.salaire_embauche == 802.82


def test_mineur_27_pct():
    g = calculer_remuneration(
        date_naissance=date(2009, 1, 15),
        date_debut=date(2025, 9, 1),
        date_fin=date(2026, 8, 31),
        smic_override=1867.02,
    )
    assert g.periodes[0].pourcentage == 27
    assert g.salaire_embauche == 504.09


def test_21_ans_53_pct():
    g = calculer_remuneration(
        date_naissance=date(2003, 3, 1),
        date_debut=date(2025, 9, 1),
        date_fin=date(2026, 8, 31),
        smic_override=1867.02,
    )
    assert g.periodes[0].pourcentage == 53
    assert g.salaire_embauche == 989.52


def test_deux_annees_split():
    g = calculer_remuneration(
        date_naissance=date(2006, 6, 1),
        date_debut=date(2025, 9, 15),
        date_fin=date(2027, 9, 14),
        smic_override=1867.02,
    )
    y1 = [p for p in g.periodes if p.annee_execution == 1]
    y2 = [p for p in g.periodes if p.annee_execution == 2]
    assert y1[0].pourcentage == 43
    assert y2[0].pourcentage == 51
    assert y1[-1].fin == date(2026, 9, 14)
    assert y2[0].debut == date(2026, 9, 15)


def test_reduction_duree_annee2():
    g = calculer_remuneration(
        date_naissance=date(2006, 1, 1),
        date_debut=date(2025, 9, 1),
        date_fin=date(2026, 8, 31),
        annee_depart=2,
        smic_override=1867.02,
    )
    assert g.periodes[0].pourcentage == 51


def test_changement_age_18():
    g = calculer_remuneration(
        date_naissance=date(2007, 11, 20),
        date_debut=date(2025, 9, 1),
        date_fin=date(2026, 8, 31),
        smic_override=1867.02,
    )
    y1 = [p for p in g.periodes if p.annee_execution == 1]
    assert len(y1) >= 2
    assert y1[0].pourcentage == 27
    assert y1[1].pourcentage == 43
    assert y1[1].debut == date(2025, 12, 1)


def test_pourcentage_legal_table():
    assert pourcentage_legal(17, 1) == 27
    assert pourcentage_legal(18, 1) == 43
    assert pourcentage_legal(21, 1) == 53
    assert pourcentage_legal(26, 1) == 100
    assert pourcentage_legal(19, 2) == 51
    assert pourcentage_legal(19, 3) == 67


if __name__ == "__main__":
    test_soualah_reference()
    test_contrat_initial_18_20_annee1()
    test_mineur_27_pct()
    test_21_ans_53_pct()
    test_deux_annees_split()
    test_reduction_duree_annee2()
    test_changement_age_18()
    test_pourcentage_legal_table()
    print("OK — tous les tests rémunération passent (dont SOUALAH)")
