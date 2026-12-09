"""Contrôles de cohérence du dossier (non bloquants) — affichés avant la génération."""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.remuneration import _add_years, age_au


def siret_valide(siret: str) -> bool:
    """14 chiffres + clé de Luhn (exception La Poste, SIREN 356000000)."""
    s = re.sub(r"\D", "", siret or "")
    if len(s) != 14:
        return False
    if s.startswith("356000000"):
        return sum(int(c) for c in s) % 5 == 0
    total = 0
    for i, c in enumerate(reversed(s)):
        n = int(c)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    day = min(d.day, [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return date(y, m, day)


def controler(p: dict[str, Any]) -> list[dict[str, str]]:
    """Retourne une liste de {niveau: erreur|alerte, onglet, message}."""
    from app.pipeline import parse_date

    out: list[dict[str, str]] = []

    def add(niveau: str, onglet: str, msg: str) -> None:
        out.append({"niveau": niveau, "onglet": onglet, "message": msg})

    g = lambda k: str(p.get(k) or "").strip()  # noqa: E731

    # Employeur
    if not g("employeur_denomination"):
        add("erreur", "emp", "Dénomination de l'employeur manquante.")
    if g("employeur_siret") and not siret_valide(g("employeur_siret")):
        add("erreur", "emp", "SIRET invalide (14 chiffres, clé de contrôle incorrecte).")
    elif not g("employeur_siret"):
        add("alerte", "emp", "SIRET manquant.")
    if g("employeur_mail") and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", g("employeur_mail")):
        add("alerte", "emp", "Courriel employeur mal formé.")

    # Apprenti
    if not g("apprenti_nom") or not g("apprenti_prenom"):
        add("erreur", "app", "Nom et prénom de l'apprenti obligatoires.")
    nir = re.sub(r"\D", "", g("apprenti_nir"))
    dn = parse_date(p.get("apprenti_dn")) if g("apprenti_dn") else None
    if nir:
        if len(nir) != 13:
            add("erreur", "app", "Le NIR doit comporter 13 chiffres (sans la clé).")
        else:
            sexe = {"1": "M", "2": "F"}.get(nir[0])
            if sexe and g("apprenti_sexe") and sexe != g("apprenti_sexe"):
                add("alerte", "app", "Le 1er chiffre du NIR ne correspond pas au sexe saisi.")
            if dn and nir[1:3] != f"{dn.year % 100:02d}":
                add("alerte", "app", "L'année de naissance du NIR ne correspond pas à la date de naissance.")
            if dn and nir[3:5].isdigit() and int(nir[3:5]) <= 12 and nir[3:5] != f"{dn.month:02d}":
                add("alerte", "app", "Le mois de naissance du NIR ne correspond pas à la date de naissance.")
    if not dn:
        add("erreur", "app", "Date de naissance de l'apprenti manquante.")

    if not g("apprenti_derniere_classe"):
        add("alerte", "app", "Dernière année ou classe suivie : champ obligatoire pour AKTO.")
    if not g("maitre_niveau_diplome"):
        add("alerte", "mai", "Niveau de diplôme du maître d'apprentissage manquant.")

    # Contrat
    d_concl = parse_date(p.get("d_concl")) if g("d_concl") else None
    d_debut = parse_date(p.get("d_debut")) if g("d_debut") else None
    d_fin = parse_date(p.get("d_fin")) if g("d_fin") else None
    d_cfa = parse_date(p.get("d_cfa")) if g("d_cfa") else None
    rqth = str(p.get("apprenti_rqth")).lower() in {"true", "1", "on"}
    derog = g("contrat_derogation")
    if d_debut and d_fin:
        if d_fin <= d_debut:
            add("erreur", "ctr", "La fin du contrat doit être après le début.")
        else:
            if d_fin < _add_months(d_debut, 6) - date.resolution:
                add("alerte", "ctr", "Durée inférieure à 6 mois : minimum légal sauf cas particuliers.")
            if d_fin > _add_years(d_debut, 4 if rqth else 3) and not derog:
                add("alerte", "ctr", "Durée supérieure au maximum légal (3 ans, 4 ans si RQTH) : dérogation à indiquer.")
    if d_concl and d_debut and d_concl > d_debut:
        add("alerte", "ctr", "La date de conclusion est postérieure au début d'exécution.")
    if dn and d_debut:
        age = age_au(dn, d_debut)
        if age < 16 and derog not in {"11", "50"}:
            add("alerte", "ctr", f"L'apprenti a {age} ans au début : moins de 16 ans → dérogation (code 11).")
        if age >= 30 and not rqth and derog not in {"12", "50"}:
            add("alerte", "ctr", f"L'apprenti a {age} ans : au-delà de 29 ans → RQTH ou dérogation (code 12).")
    try:
        h = float(p.get("contrat_duree_h") or 35)
        if dn and d_debut and age_au(dn, d_debut) < 18 and h > 35:
            add("alerte", "ctr", "Apprenti mineur : 35 h/semaine maximum sauf dérogation.")
    except ValueError:
        pass

    # Formation
    if d_cfa and d_debut:
        if d_cfa < _add_months(d_debut, -3) or d_cfa > _add_months(d_debut, 3):
            add("alerte", "form", "Le début de formation au CFA doit être à ±3 mois du début du contrat.")
    if not g("diplome_rncp"):
        add("alerte", "form", "Code RNCP manquant.")

    # Emploi du temps TFP
    from app.calendrier import est_tfp

    if est_tfp(g("formation_key")):
        jp, jc = g("edt_jour_principal"), g("edt_jour_complementaire")
        if not jp or not jc:
            pass  # facultatif : sans réponse, pas d'emploi du temps
        elif jp == jc:
            add("erreur", "form", "TFP : le jour principal et le jour complémentaire doivent être différents.")
        else:
            from app.pipeline import calendrier_tfp

            try:
                cal = calendrier_tfp(p, d_debut)
            except ValueError as e:
                add("erreur", "form", f"Emploi du temps : {e}")
                cal = None
            if cal and len(cal.jours) < 60:
                add("alerte", "form", f"Emploi du temps : seulement {len(cal.jours)} jours trouvés au lieu de 60.")
            if cal and cal.jours and d_fin and cal.dernier > d_fin:
                add("alerte", "form", f"Le dernier jour de formation ({cal.dernier.strftime('%d/%m/%Y')}) "
                                      "tombe après la fin du contrat.")
            if cal and cal.jours and d_debut and cal.premier < d_debut:
                add("alerte", "form", f"Le premier jour de formation ({cal.premier.strftime('%d/%m/%Y')}) "
                                      "tombe avant le début du contrat.")
    from app.alternance import avec_calendrier_groupe

    if avec_calendrier_groupe(g("formation_key")) and g("alt_groupe"):
        from app.pipeline import calendrier_alternance

        try:
            alt = calendrier_alternance(p, d_debut, d_fin)
        except ValueError as e:
            add("erreur", "form", f"Calendrier d'alternance : {e}")
            alt = None
        if alt and alt.avertissement:
            add("alerte", "form", alt.avertissement)
        if alt and not alt.semaines_cfi:
            add("alerte", "form", "Calendrier d'alternance : aucune semaine au CFI pendant le contrat.")
    return out
