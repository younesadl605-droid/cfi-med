"""
Contenu des deux fiches du CFI Méditerranée (une seule source pour le Word et le PDF remplissable).

Les noms de champs (key) reprennent ceux du site cfi-med.onrender.com : un PDF rempli est lu
à l'identique par le site, sans IA. Les valeurs des cases = codes du CERFA 10103*14
(notice 51649#09).

Types : text, date, area (zone multiligne), radio (un seul choix), check (case unique),
        yesno (Oui / Non), table, note (texte), sign (cadre de signature).
`w` = largeur relative dans la ligne.
"""

FORMATIONS = [
    ("cap_cuisine", "CAP Cuisine"),
    ("cap_patisserie", "CAP Pâtisserie"),
    ("bac_pro_cuisine", "Bac Pro Cuisine"),
    ("tfp_commis_cuisine", "TFP Commis de cuisine"),
    ("tfp_serveur", "TFP Serveur en restauration"),
]

CFI = {
    "nom1": "Conseil Formation Ingénierie",
    "nom2": "Méditerranée",
    "baseline": "Formation et insertion professionnelle dans les métiers de l'hôtellerie et de la restauration",
    "contact": "57 rue Dragon 13006 Marseille  ·  04 91 59 88 26  ·  c.f.i.med@wanadoo.fr",
    "legal": "CFI Méditerranée · SIRET 438 048 282 00026 · UAI 0134574B · NDA 93131026313",
}

RGPD = ("Les informations recueillies servent uniquement à établir le contrat d'apprentissage (CERFA FA13), "
        "la convention de formation et la demande de prise en charge auprès de l'OPCO. Elles sont transmises "
        "à l'employeur, à l'OPCO et aux services de l'État compétents, et conservées pendant la durée légale. "
        "Vous pouvez exercer vos droits d'accès, de rectification et d'effacement auprès du CFI : "
        "c.f.i.med@wanadoo.fr.")


def T(key, label, w=1, hint=""):
    return {"t": "text", "key": key, "label": label, "w": w, "hint": hint}


def D(key, label, w=1):
    return {"t": "date", "key": key, "label": label, "w": w, "hint": "JJ/MM/AAAA"}


def R(key, label, options, cols=3, w=1):
    return {"t": "radio", "key": key, "label": label, "options": options, "cols": cols, "w": w}


def YN(key, label, w=1):
    return {"t": "radio", "key": key, "label": label, "options": [("oui", "Oui"), ("non", "Non")], "cols": 2, "w": w}


def C(key, label, w=1):
    return {"t": "check", "key": key, "label": label, "w": w}


def A(key, label, lines=3):
    return {"t": "area", "key": key, "label": label, "lines": lines, "w": 1}


def N(text, style="note"):
    return {"t": "note", "text": text, "style": style}


def TAB(key, label, columns, rows):
    return {"t": "table", "key": key, "label": label, "columns": columns, "rows": rows}


# ──────────────────────────────────────────────────────────────────────────────
# FICHE CANDIDAT
# ──────────────────────────────────────────────────────────────────────────────
CANDIDAT = {
    "id": "candidat",
    "fichier": "Fiche_candidat_CFI",
    "titre": "DOSSIER DE CANDIDATURE",
    "sous_titre": "Formation en apprentissage — à remplir par le candidat",
    "intro": "Merci de remplir toutes les rubriques en MAJUSCULES pour les noms. Les informations marquées * "
             "sont obligatoires pour établir le contrat d'apprentissage.",
    "sections": [
        {"titre": "Formation souhaitée", "rows": [
            [R("formation_key", "Formation *", FORMATIONS + [("autre", "Autre :")], cols=3)],
            [T("formation_autre", "Si autre, précisez", 1)],
        ]},
        {"titre": "Identité", "rows": [
            [R("apprenti_sexe", "Civilité *", [("F", "Madame"), ("M", "Monsieur")], cols=2, w=1),
             T("apprenti_nom", "Nom de naissance *", 1.4), T("apprenti_nom_usage", "Nom d'usage (si différent)", 1.2)],
            [T("apprenti_prenom", "Prénom(s) *", 1.4), D("apprenti_dn", "Date de naissance *", 0.8),
             T("apprenti_commune_naissance", "Commune de naissance *", 1.3)],
            [T("apprenti_dept_naissance", "Département de naissance *", 0.9, "99 si né(e) à l'étranger"),
             T("apprenti_pays_naissance", "Pays de naissance", 1),
             R("apprenti_nationalite", "Nationalité *", [("1", "Française"), ("2", "Union européenne"), ("3", "Hors UE")], cols=3, w=2)],
            [T("apprenti_nir", "N° de sécurité sociale (15 chiffres, clé comprise) *", 1.6),
             R("apprenti_regime_social", "Régime de sécurité sociale", [("2", "Général (URSSAF)"), ("1", "Agricole (MSA)")], cols=2, w=1.4)],
            [N("Hors Union européenne : joindre le titre de séjour en cours de validité autorisant à travailler.")],
            [T("titre_sejour_type", "Titre de séjour (type)", 1.2), T("titre_sejour_numero", "N° du titre", 1),
             D("titre_sejour_fin", "Valable jusqu'au", 0.8)],
        ]},
        {"titre": "Coordonnées", "rows": [
            [T("apprenti_num_voie", "N°", 0.35), T("apprenti_voie", "Voie (rue, avenue…) *", 2.2),
             T("apprenti_complement", "Complément (bât., appt…)", 1.3)],
            [T("apprenti_cp", "Code postal *", 0.6), T("apprenti_commune", "Commune *", 1.6),
             T("apprenti_tel", "Téléphone portable *", 1), T("apprenti_mail", "E-mail *", 1.6)],
        ]},
        {"titre": "Votre situation", "rows": [
            [R("apprenti_situation_avant", "Juste avant ce contrat, vous êtes : *", [
                ("1", "Élève (collège, lycée)"), ("2", "En prépa-apprentissage"), ("3", "Étudiant(e)"),
                ("4", "En contrat d'apprentissage"), ("5", "En contrat de professionnalisation"), ("6", "En contrat aidé"),
                ("7", "Stagiaire au CFA, sans contrat"), ("8", "Au CFA après rupture d'un contrat"),
                ("9", "Stagiaire de la formation professionnelle"), ("10", "Salarié(e)"),
                ("11", "Demandeur d'emploi"), ("12", "Sans activité"),
            ], cols=3)],
            [T("france_travail_id", "Si demandeur d'emploi : identifiant France Travail", 1.2),
             YN("apprenti_rqth", "Reconnaissance travailleur handicapé (RQTH) *", 1)],
            [YN("apprenti_sportif_hn", "Inscrit(e) sur la liste des sportifs de haut niveau", 1),
             YN("apprenti_projet_creation", "Projet de création ou de reprise d'entreprise", 1)],
            [T("situation_particuliere", "Une situation particulière à nous signaler (santé, logement, mobilité…) ? Facultatif", 1)],
        ]},
        {"titre": "Votre parcours scolaire", "rows": [
            [R("apprenti_derniere_classe", "Dernière année ou classe suivie *", [
                ("40", "Collège terminé (fin de 3e)"), ("41", "Arrêt en classe de 3e"), ("42", "Arrêt en classe de 4e"),
                ("11", "1re année validée (CAP, bac…)"), ("12", "1re année non validée"),
                ("21", "2e année validée"), ("22", "2e année non validée"),
                ("01", "Dernière année : diplôme obtenu"), ("31", "3e année validée"), ("32", "3e année non validée"),
            ], cols=3)],
            [T("apprenti_intitule_diplome", "Dernier diplôme ou titre préparé (intitulé précis) *", 2),
             YN("dernier_diplome_obtenu", "Obtenu ?", 0.8)],
            [R("apprenti_diplome_eleve", "Diplôme le plus élevé obtenu *", [
                ("13", "Aucun"), ("25", "Brevet des collèges"), ("26", "CFG"), ("33", "CAP"), ("34", "BEP"),
                ("35", "Mention compl. / CS"), ("41", "Bac pro"), ("42", "Bac général"), ("43", "Bac techno"),
                ("54", "BTS"), ("55", "DUT"), ("64", "BUT"), ("63", "Licence"), ("73", "Master"),
                ("38", "TFP / autre niv. CAP"), ("49", "Autre niveau bac"), ("58", "Autre bac+2"),
            ], cols=5)],
            [TAB("scol", "Scolarité (3 dernières années)", [("Années", 0.7), ("Établissement", 1.6), ("Diplôme préparé", 1.6), ("Obtenu (oui/non)", 0.7)], 3)],
            [YN("contrat_precedent", "Avez-vous déjà eu un contrat d'apprentissage ? *", 1.2),
             R("prec_issue", "Si oui, il s'est terminé :", [("termine", "À son terme"), ("rompu", "Par une rupture")], cols=2, w=1)],
            [T("prec_employeur", "Si oui : employeur", 1.4), D("prec_debut", "Du", 0.6), D("prec_fin", "Au", 0.6),
             T("prec_diplome", "Diplôme préparé", 1.2)],
        ]},
        {"titre": "Expériences professionnelles (stages, jobs, emplois)", "rows": [
            [TAB("exp", "", [("Année et durée", 0.8), ("Entreprise (nom, ville)", 1.5), ("Fonction", 1), ("Missions", 1.6)], 3)],
        ]},
        {"titre": "Représentant légal (si vous avez moins de 18 ans)", "rows": [
            [T("rep_nom", "Nom", 1.2), T("rep_prenom", "Prénom", 1), T("rep_lien", "Lien (mère, père, tuteur…)", 1)],
            [T("rep_num_voie", "N°", 0.35), T("rep_voie", "Voie", 2), T("rep_cp", "Code postal", 0.6), T("rep_commune", "Commune", 1.3)],
            [T("rep_tel", "Téléphone", 1), T("rep_mail", "E-mail", 1.8)],
        ]},
        {"titre": "Personne à prévenir en cas d'urgence", "rows": [
            [T("urgence_nom", "Nom et prénom", 1.5), T("urgence_lien", "Lien", 0.8), T("urgence_tel", "Téléphone", 1)],
        ]},
        {"titre": "Votre projet", "rows": [
            [A("motivations", "Votre objectif professionnel et vos motivations", 5)],
            [R("entreprise_trouvee", "Avez-vous une entreprise pour vous accueillir en apprentissage ? *",
               [("oui", "Oui"), ("en_cours", "Recherche en cours"), ("non", "Pas encore de piste")], cols=3)],
            [T("entreprise_nom", "Si oui : nom de l'entreprise", 1.4), T("entreprise_ville", "Ville", 0.8),
             T("entreprise_contact", "Responsable (nom, fonction, téléphone)", 1.6)],
            [A("entreprises_contactees", "Si recherche en cours : entreprises déjà contactées", 3)],
        ]},
        {"titre": "Pièces à joindre (cochez)", "rows": [
            [C("piece_identite", "Carte d'identité ou titre de séjour en cours de validité (recto verso)"),
             C("piece_secu", "Attestation de droits à la sécurité sociale (moins de 3 mois)")],
            [C("piece_diplomes", "Copie du dernier diplôme ou relevé de notes / certificat de scolarité"),
             C("piece_cv", "CV et lettre de motivation")],
            [C("piece_photo", "1 photo d'identité récente"),
             C("piece_france_travail", "Demandeur d'emploi : attestation France Travail")],
            [C("piece_rqth", "Si RQTH : copie de la décision"),
             C("piece_representant", "Mineur : pièce d'identité du représentant légal")],
        ]},
        {"titre": "Consentement et signature", "rows": [
            [N(RGPD, "small")],
            [N("Je certifie l'exactitude des informations ci-dessus.", "bold")],
            [T("fait_a", "Fait à", 1), D("fait_le", "Le", 0.6)],
            [{"t": "sign", "label": "Signature du candidat", "w": 1},
             {"t": "sign", "label": "Signature du représentant légal (si mineur)", "w": 1}],
        ]},
    ],
}

# ──────────────────────────────────────────────────────────────────────────────
# FICHE EMPLOYEUR
# ──────────────────────────────────────────────────────────────────────────────
EMPLOYEUR = {
    "id": "employeur",
    "fichier": "Fiche_employeur_CFI",
    "titre": "FICHE DE RENSEIGNEMENTS EMPLOYEUR",
    "sous_titre": "Contrat d'apprentissage — à compléter et retourner au CFI",
    "intro": "Toutes les informations marquées * sont indispensables au CERFA et à la prise en charge par votre OPCO. "
             "Merci d'indiquer l'adresse de l'établissement où travaillera l'apprenti(e).",
    "sections": [
        {"titre": "1. L'apprenti(e) et le contrat", "rows": [
            [R("apprenti_sexe", "Civilité *", [("F", "Madame"), ("M", "Monsieur")], cols=2, w=1),
             T("apprenti_nom", "Nom de l'apprenti(e) *", 1.4), T("apprenti_prenom", "Prénom *", 1.2)],
            [R("formation_key", "Formation préparée *", FORMATIONS, cols=3)],
            [D("d_debut", "Date de début du contrat *", 1), D("d_fin", "Date de fin prévue", 1),
             D("d_concl", "Date de signature prévue", 1)],
            [R("contrat_mode", "Type de contrat *", [("1", "CDD"), ("2", "CDI"), ("3", "Intérim (ETT)"), ("4", "Saisonnier")], cols=4, w=2.2),
             T("contrat_duree_h", "Heures / semaine *", 0.6), T("contrat_duree_min", "Minutes", 0.5)],
            [T("salaire_brut_prevu", "Salaire brut mensuel prévu, s'il dépasse le minimum (€)", 1.3),
             T("avantage_nourriture", "Repas fournis : valeur par repas (€)", 1), T("avantage_logement", "Logement : valeur par mois (€)", 1)],
            [YN("machines_dangereuses", "Machines dangereuses ou risques particuliers ? *", 1),
             YN("aide_deja_percue", "Aide à l'embauche déjà perçue pour cet apprenti et ce diplôme ?", 1.3)],
        ]},
        {"titre": "2. L'entreprise (établissement où travaille l'apprenti)", "rows": [
            [T("employeur_denomination", "Raison sociale *", 1.5), T("employeur_enseigne", "Enseigne commerciale", 1.2)],
            [T("employeur_siret", "SIRET de l'établissement (14 chiffres) *", 1.3), T("employeur_ape", "Code NAF / APE *", 0.6),
             T("employeur_effectif", "Effectif salarié total *", 0.7), T("nb_apprentis", "Dont apprentis", 0.5)],
            [T("employeur_num_voie", "N°", 0.35), T("employeur_voie", "Voie *", 2.2), T("employeur_complement", "Complément", 1.2)],
            [T("employeur_cp", "Code postal *", 0.6), T("employeur_commune", "Commune *", 1.5),
             T("employeur_tel", "Téléphone *", 1), T("employeur_mail", "E-mail *", 1.6)],
            [R("employeur_type", "Type d'employeur *", [
                ("12", "Société inscrite au RCS"), ("11", "Artisan (répertoire des métiers)"), ("13", "Exploitation agricole (MSA)"),
                ("14", "Profession libérale"), ("15", "Association"), ("16", "Autre employeur privé"),
            ], cols=3)],
            [R("employeur_specifique", "Cas particulier", [("0", "Aucun"), ("1", "Intérim (ETT)"), ("2", "Groupement"),
                                                           ("3", "Saisonnier"), ("4", "Apprentissage familial")], cols=5)],
            [T("employeur_idcc", "IDCC (4 chiffres) *", 0.6, "1979 = HCR"), T("convention_collective", "Convention collective appliquée *", 2)],
            [N("L'IDCC figure sur les bulletins de paie. Il détermine le montant pris en charge par l'OPCO (NPEC).", "small")],
            [T("caisse_retraite", "Caisse de retraite complémentaire *", 1.2), T("prevoyance", "Organisme de prévoyance", 1),
             T("opco", "OPCO de l'entreprise", 0.8, "AKTO pour l'HCR")],
            [R("apprenti_regime_social", "Régime de sécurité sociale des salariés", [("2", "URSSAF"), ("1", "MSA")], cols=2)],
        ]},
        {"titre": "3. Représentant légal de l'entreprise (signataire)", "rows": [
            [R("representant_civilite", "Civilité", [("Mme", "Madame"), ("M.", "Monsieur")], cols=2, w=1),
             T("employeur_representant", "Nom et prénom *", 1.6), T("employeur_qualite", "Fonction (gérant, président…) *", 1.2)],
            [T("representant_tel", "Téléphone", 1), T("representant_mail", "E-mail *", 1.8)],
        ]},
        {"titre": "4. Maître d'apprentissage", "rows": [
            [R("maitre_civilite", "Civilité *", [("Mme", "Madame"), ("M.", "Monsieur")], cols=2, w=1),
             T("maitre_nom", "Nom *", 1.3), T("maitre_prenom", "Prénom *", 1.1)],
            [D("maitre_dn", "Date de naissance *", 0.8), T("maitre_tel", "Téléphone *", 0.9), T("maitre_mail", "E-mail *", 1.6)],
            [T("maitre_emploi", "Emploi occupé dans l'entreprise *", 1.4), D("maitre_entree", "Date d'entrée dans l'entreprise", 0.9),
             YN("maitre_est_employeur", "Est-il l'employeur ?", 0.8)],
            [T("maitre_diplome", "Diplôme ou titre le plus élevé (intitulé) *", 1.5),
             T("maitre_experience", "Années d'expérience dans le métier préparé *", 1)],
            [R("maitre_niveau_diplome", "Niveau de ce diplôme *", [("0", "Aucun"), ("3", "CAP / BEP"), ("4", "Bac / BP"), ("5", "Bac+2 (BTS…)"),
                                                                  ("6", "Bac+3 / 4"), ("7", "Bac+5"), ("8", "Doctorat")], cols=4)],
            [T("maitre_nb_apprentis", "Nombre d'apprentis / alternants déjà suivis", 1),
             YN("maitre_permis_former", "Titulaire du permis de former (HCR) ?", 1)],
            [T("maitre_nir", "N° de sécurité sociale du maître (si demandé par l'OPCO)", 1.4)],
            [N("Un second maître d'apprentissage peut être désigné (facultatif) :", "small")],
            [T("maitre2_nom", "Nom", 1), T("maitre2_prenom", "Prénom", 1), D("maitre2_dn", "Date de naissance", 0.8),
             T("maitre2_emploi", "Emploi occupé", 1.2)],
        ]},
        {"titre": "5. Pièces à joindre (cochez)", "rows": [
            [C("piece_kbis", "Extrait Kbis ou avis de situation INSEE de moins de 3 mois"),
             C("piece_permis_former", "Attestation du permis de former du maître d'apprentissage")],
            [C("piece_mandat", "Mandat de gestion signé (fourni par le CFI)"),
             C("piece_bulletin", "Un bulletin de paie récent (IDCC, caisse de retraite)")],
        ]},
        {"titre": "Signature", "rows": [
            [N(RGPD, "small")],
            [N("Je certifie l'exactitude des informations ci-dessus et que le maître d'apprentissage remplit "
               "les conditions de compétence requises.", "bold")],
            [T("fait_a", "Fait à", 1), D("fait_le", "Le", 0.6), T("signataire_nom", "Nom et qualité du signataire", 1.4)],
            [{"t": "sign", "label": "Signature et cachet de l'entreprise", "w": 1}],
        ]},
    ],
}

FICHES = [CANDIDAT, EMPLOYEUR]

if __name__ == "__main__":
    import json
    import sys

    json.dump({"cfi": CFI, "fiches": FICHES}, sys.stdout, ensure_ascii=False, indent=1)
