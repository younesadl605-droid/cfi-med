# CFI Méditerranée — Documents d’apprentissage

Site web : import des documents du dossier, formulaire, **estimation du coût employeur (façon AKTO)**,
génération CERFA 10103*14 + convention + mandat.

## Ce que fait le site

| Onglet | Rôle |
|---|---|
| 0. Import | Lit **n’importe quel document** : fiche récap CFI et CERFA rempli (lecture exacte, gratuite) ; tout le reste — fiche d’une autre école, Kbis, CV, pièce d’identité, scan, photo, Word, ODT — par l’**IA Claude** si la clé est configurée, sinon OCR + règles. Plusieurs fichiers à la fois, croisés entre eux. Les champs douteux sont surlignés en jaune. |
| 1 à 5 | Formulaire (employeur, apprenti + représentant légal, maître, contrat, formation). Contrôles automatiques : SIRET (clé de Luhn), NIR ↔ sexe/date de naissance, durée du contrat, âge, début CFA à ±3 mois… Les erreurs s’affichent en pastille sur les onglets. |
| 6. Coût & aides | Salaires bruts mois par mois, prise en charge OPCO (NPEC / 365 × jours), reste à charge, aide à l’embauche (règles du décret du 6/03/2026), aide AKTO fonction tutorale HCR, aide Agefiph → **coût net estimé**. Imprimable en PDF pour l’employeur. |
| 7. Générer | Récapitulatif + contrôles, puis CERFA PDF, convention et mandat Word (ZIP). La convention reprend le NPEC de l'IDCC de l'employeur et l'échéancier de prise en charge OPCO **identique à la calculatrice AKTO** (40 / 30 / 20 % par an + 10 % après service fait ; 50 % / solde si moins d'un an). |

Le formulaire est sauvegardé automatiquement dans l’onglet du navigateur (effacé à sa fermeture).

## Emploi du temps TFP

Pour un TFP, l'onglet Formation demande le **jour principal** et le **jour complémentaire**. Le site reprend le classeur
du CFI (`modeles/edt/EDT_TFP.xlsx`) : 12 mois à partir de la date de départ (par défaut le début du contrat), sans les
jours fériés, le mois d'août ni du 18 au 31 décembre ; tous les jours principaux + des jours complémentaires répartis
jusqu'à 60 jours de 7 h (420 h). Le 1er et le dernier jour deviennent le début de formation et la fin des épreuves du
CERFA. Le ZIP contient le classeur complet (emploi du temps + feuilles d'émargement, formules conservées) et le PDF de
l'emploi du temps. Calcul vérifié contre les formules du classeur (`tests/data/edt_tfp_reference.json`).

Le modèle a été corrigé par `tools/edt_fix_template.py` (émargements = jours retenus, nom/prénom saisis une fois,
intitulé selon la formation, code postal).

## Calendrier d'alternance CAP / Bac Pro

Facultatif, comme l'emploi du temps TFP : au moment de générer, une fenêtre propose le groupe (1 à 4) ;
sans réponse, aucun calendrier n'est joint. La règle est dans `config/alternance.yaml` : à chaque rentrée le G1
reprend (semaine du 1er septembre si elle compte au moins 3 jours en septembre), puis G2, G3, G4… jusqu'à fin juillet,
sans tenir compte de la pause de Noël ; août fermé ; Noël : dernier jour de cours = vendredi avant la semaine de Noël
(modifiable année par année). Le calendrier (Excel + PDF) laisse vides les mois avant le début, s'arrête à la fin du
contrat, et le 1er jour au CFI devient le début de formation du CERFA (fin des épreuves et heures inchangées).

## Fiches candidat et employeur

`modeles/fiches/` contient la **fiche candidat** et la **fiche employeur** du CFI, en PDF remplissable et en Word
(téléchargeables depuis l'onglet Import). Leurs champs portent les noms du site et leurs cases les codes du CERFA :
une fiche remplie (PDF ou Word) est lue **à l'identique, sans IA**. Une fiche imprimée puis scannée passe par l'IA.

Pour les modifier : éditer `tools/fiches/spec.py` (contenu unique des deux formats), puis
`python3 tools/fiches/build.py modeles/fiches` (Python + reportlab, Node + docx).

## Lancer en local

```bash
pip install -r requirements.txt
python -m uvicorn webapp:app --host 0.0.0.0 --port 8080
```

Ouvrir http://localhost:8080 — tests : `python -m pytest tests`

## Variables d’environnement (Render → Environment)

| Variable | Effet |
|---|---|
| `ANTHROPIC_API_KEY` | Active la lecture IA de tous les documents (clé créée sur console.anthropic.com). Sans clé : OCR + règles. |
| `CFI_AI_MODEL` | Modèle IA (défaut `claude-sonnet-5-5`). |
| `CFI_PASSWORD` (+ `CFI_USER`, défaut `cfi`) | Protège tout le site par identifiant / mot de passe. Sans variable : site ouvert. |

⚠️ Avec l’IA, les documents (NIR, RQTH…) sont envoyés à Anthropic pour analyse : à inscrire au registre RGPD du CFA.

## Mettre à jour les données réglementaires

Tout est dans `config/` — aucune ligne de code à toucher :

- `smic.yaml` → ajouter une ligne dans `smic.historique` à chaque revalorisation du SMIC ; grille SMC HCR niveau I (`hcr.smc_niveau1`) à chaque avenant salaires.
- `npec_idcc.yaml` → NPEC des 5 formations pour les 530 conventions collectives (IDCC) de la calculatrice AKTO
  (relevé complet du 09/12/2026, contrats conclus depuis le 01/09/2026). À refaire à chaque nouvelle grille NPEC.
- `cfi.yaml` → formations du CFI ; `npec_historique` = NPEC des contrats conclus avant le 01/09/2026.
- `codes.yaml` → codes du CERFA 10103*14, alignés sur la notice officielle n°51649#09.
- `aides.yaml` → barèmes de l’aide à l’embauche (par date de conclusion), Agefiph, aide tutorale AKTO HCR.

## Sécurité des documents générés

Chaque génération reçoit un lien aléatoire (`/api/download/<jeton>/<fichier>`) : impossible de deviner le CERFA
de quelqu’un à partir de son nom. Les fichiers sont supprimés du serveur au bout de 2 h.

## Mettre en ligne

Render détecte le `Dockerfile` (qui installe aussi Tesseract pour l’OCR et antiword pour les .doc) ;
chaque `git push` sur `main` redéploie le site.
