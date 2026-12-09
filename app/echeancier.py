"""
Échéancier de prise en charge OPCO d'un contrat d'apprentissage — reproduction fidèle de la
calculatrice AKTO (dataroom, fonctions updateEcheancierContratMoins1AnRules202507 et
updateEcheancierContrat1AnEtPlusRules202507 ; règles des contrats conclus depuis le 01/07/2025).

- Contrat < 365 jours : 50 % fin du 1er mois, solde fin du dernier mois.
- Contrat ≥ 365 jours : chaque année 40 % (fin du 1er mois), 30 % (fin du 7e), 20 % (fin du 10e) ;
  les 10 % restants sont reportés sur l'année suivante ; dernière année selon le nombre de mois
  restants ; « solde après service fait (10 %) » à la fin du dernier mois du contrat.
- Montants en euros entiers (arrondis comme AKTO).
Majorations RQTH / convention tripartite / FOAD non gérées (non utilisées par le CFI).
"""
from __future__ import annotations

import calendar
import math
from dataclasses import dataclass
from datetime import date


def _js_round(x: float) -> int:
    """Math.round JavaScript (demi vers +∞)."""
    return math.floor(x + 0.5)


def _fin_mois(annee: int, mois0: int) -> date:
    """new Date(annee, mois0 + 1, 0) : dernier jour du mois mois0 (0-based, peut déborder)."""
    annee += mois0 // 12
    mois0 %= 12
    return date(annee, mois0 + 1, calendar.monthrange(annee, mois0 + 1)[1])


def _ajuste(mt: float, courant: float, mt_pec: float) -> float:
    """ajusteSiDepassement : écrête la dernière échéance si le cumul dépasse la prise en charge."""
    if courant > mt_pec:
        courant -= mt
        mt = mt_pec - courant if courant <= mt_pec else 0
    return mt


def duree_jours(debut: date, fin: date) -> int:
    return (fin - debut).days + 1


def duree_mois_akto(debut: date, fin: date) -> int:
    return (fin.year - debut.year) * 12 + fin.month - debut.month + (1 if debut.day <= fin.day else 0)


@dataclass
class Echeance:
    date: date
    montant: int
    libelle: str


@dataclass
class Echeancier:
    npec_annuel: float
    jours: int
    mois: int
    cout_total: int        # NPEC proratisé (euros entiers, arrondi supérieur comme AKTO)
    prise_en_charge: int   # montant financé par l'OPCO
    reste_a_charge: int
    echeances: list[Echeance]

    def as_dict(self) -> dict:
        return {
            "npec_annuel": self.npec_annuel, "jours": self.jours, "mois": self.mois,
            "cout_total": self.cout_total, "prise_en_charge": self.prise_en_charge,
            "reste_a_charge": self.reste_a_charge,
            "echeances": [{"date": e.date.isoformat(), "montant": e.montant, "libelle": e.libelle} for e in self.echeances],
        }


def calculer_echeancier(npec_annuel: float, debut: date, fin: date, cout_cfa_total: float | None = None,
                        participation: float = 0.0) -> Echeancier:
    jours = duree_jours(debut, fin)
    mois = duree_mois_akto(debut, fin)
    # getMontantTotal puis Math.ceil (updateCoutTotal)
    cout_total = math.ceil(math.ceil(npec_annuel * jours / 365))
    cout_cfa = (cout_cfa_total if cout_cfa_total else cout_total) + participation
    mt_pec = (cout_total if cout_cfa >= cout_total else cout_cfa) - participation
    reste = max(cout_cfa - cout_total, 0) + participation if cout_cfa >= cout_total else participation
    yd, md, yf, mf = debut.year, debut.month - 1, fin.year, fin.month - 1

    def annuel(total: float) -> int:  # getMontantAnnuel
        return math.ceil(total * 365 / jours)

    ech: list[list] = []
    if jours < 365:
        base = cout_total
        if annuel(cout_cfa) < annuel(cout_total):
            base = cout_cfa
        mt1 = _js_round(base / 2) - participation
        if mt1 > mt_pec:
            mt1 = mt_pec
        mt2 = _js_round(mt_pec - mt1)
        ech = [[_fin_mois(yd, md), mt1, "50 %"], [_fin_mois(yf, mf), mt2, "solde"]]
    else:
        a = float(npec_annuel)
        if annuel(cout_cfa) < annuel(cout_total):
            a = annuel(cout_cfa)
        p1, p2, p3, p4 = 0.4, 0.3, 0.2, 0.1
        nb_annees = math.ceil(mois / 12)
        courant = 0.0
        reste_prec = 0
        part = participation
        for i in range(nb_annees - 1):
            d1, d2, d3 = _fin_mois(yd + i, md), _fin_mois(yd + i, md + 6), _fin_mois(yd + i, md + 9)
            mt1 = reste_prec + _js_round(a * p1) - part
            part = 0
            courant += mt1
            mt1 = _ajuste(mt1, courant, mt_pec)
            mt2 = _js_round(a * p2)
            courant += mt2
            mt2 = _ajuste(mt2, courant, mt_pec)
            mt3 = _js_round(a * p3)
            courant += mt3
            mt3 = _ajuste(mt3, courant, mt_pec)
            reste_prec = _js_round(a * p4)
            l1 = ("40 %" if i == 0 else "40 % + 10 %") if mt1 > 0 else ""
            ech += [[d1, mt1, l1], [d2, mt2, "30 %" if mt2 > 0 else ""], [d3, mt3, "20 %" if mt3 > 0 else ""]]

        n_der = mois - (nb_annees - 1) * 12
        y_der = yd + nb_annees - 1
        if n_der < 8:
            d1 = _fin_mois(y_der, md)
            mt1 = a + reste_prec
            courant += mt1
            if courant < mt_pec:
                mt1 += mt_pec - courant
            mt1 = _ajuste(mt1, courant, mt_pec)
            if n_der > 1:
                ech.append([d1, mt1, "solde" if mt1 > 0 else ""])
            else:
                ech[-1][1] += mt1
                ech[-1][2] = "solde"
        elif n_der < 11:
            d1, d2 = _fin_mois(y_der, md), _fin_mois(y_der, md + 6)
            mt1_hors = _js_round(a * p1) + reste_prec
            mt1 = mt1_hors
            courant += mt1
            mt1 = _ajuste(mt1, courant, mt_pec)
            mt2 = _js_round(a - mt1_hors)
            courant += mt2
            if courant < mt_pec:
                mt2 += mt_pec - courant
            mt2 = _ajuste(mt2, courant, mt_pec)
            ech += [[d1, mt1, "40 % + 10 %" if mt1 > 0 else ""], [d2, mt2, "solde" if mt2 > 0 else ""]]
        else:
            d1, d2, d3 = _fin_mois(y_der, md), _fin_mois(y_der, md + 6), _fin_mois(y_der, md + 9)
            mt1_hors = _js_round(a * p1) + reste_prec
            mt1 = mt1_hors
            courant += mt1
            mt1 = _ajuste(mt1, courant, mt_pec)
            mt2_hors = _js_round(a * p2)
            mt2 = mt2_hors
            courant += mt2
            mt2 = _ajuste(mt2, courant, mt_pec)
            mt3 = _js_round(a - mt1_hors - mt2_hors)
            courant += mt3
            if courant < mt_pec:
                mt3 += mt_pec - courant
            mt3 = _ajuste(mt3, courant, mt_pec)
            l1 = "40 % + 10 %" if mt1 > 0 else ""
            if nb_annees == 1:
                mt1 -= part
                l1 = "40 %" if mt1 > 0 else ""
                reste_prec = _js_round(a * p4)
            ech += [[d1, mt1, l1], [d2, mt2, "30 %" if mt2 > 0 else ""], [d3, mt3, "solde" if mt3 > 0 else ""]]

        # Ajustement global (cumul + 10 % final = prise en charge)
        total_courant = reste_prec + sum(e[1] for e in ech)
        if total_courant < mt_pec:
            depassement = _js_round(mt_pec - total_courant)
            if depassement > 0:
                ech[-1][1] += depassement
                ech[-1][2] = "solde" if ech[-1][1] != 0 else ""
        elif total_courant > mt_pec:
            depassement = _js_round(total_courant - mt_pec)
            for e in reversed(ech):
                if depassement > 0 and e[1] > 0:
                    if e[1] >= depassement:
                        e[1] -= depassement
                        depassement = 0
                        e[2] = "solde" if e[1] != 0 else ""
                    else:
                        depassement -= e[1]
                        e[1] = 0
                        e[2] = ""
                if depassement == 0:
                    break
        ech.append([_fin_mois(yf, mf), reste_prec, "solde après service fait (10 %)"])

    echeances = [Echeance(d, int(round(m)), lib) for d, m, lib in ech]
    return Echeancier(
        npec_annuel=float(npec_annuel), jours=jours, mois=mois, cout_total=int(cout_total),
        prise_en_charge=int(round(mt_pec)), reste_a_charge=int(round(reste)), echeances=echeances,
    )
