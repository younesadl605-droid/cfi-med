# CFI Méditerranée — Documents d'apprentissage

Application Streamlit pour générer :
- **CERFA 10103-14** (PDF fillable)
- **Convention de formation** (DOCX)
- **Mandat de gestion** (DOCX)

## Formations actives (NPEC confirmés — 29/07/2026)

| Formation | RNCP | Code diplôme | NPEC annuel |
|-----------|------|--------------|-------------|
| TFP Commis de Cuisine | 37859 | 56X22103 | **8 094 €** |
| CAP Cuisine | 38430 | 50022146 | **5 767 €** |
| CAP Pâtisserie | 38765 | 50022141 | **6 342 €** |
| TFP Serveur en Restauration | 37860 | 56X33401 | **8 094 €** |
| Bac Pro Cuisine | 37910 | 40022106 | **8 830 €** |

Prorata NPEC depuis le 01/07/2025 : `(NPEC / 365) × jours de contrat`.

## Lancer en local

```bash
cd cfi-mediterranee
pip install -r requirements.txt
streamlit run app.py
```

## Déployer sur Streamlit Cloud

1. Compte GitHub + [share.streamlit.io](https://share.streamlit.io)
2. Nouveau dépôt → uploader le contenu de ce dossier (ou le zip)
3. **New app** → Main file : `app.py` → Deploy
4. URL : `https://….streamlit.app`

## Utilisation

1. Choisir la **formation** (sidebar ou onglet 5)
2. Onglet **0 · Import** : fiche récap / CERFA / fiches
3. Vérifier les onglets 1→5
4. **6 · Générer** → CERFA + Convention + Mandat

## Structure

```
app.py                 # Interface Streamlit
app/extract.py         # Import PDF/DOCX
app/fill_cerfa.py      # Remplissage CERFA
app/docx_generators.py # Convention + Mandat
app/remuneration.py    # Grille SMIC / âge
config/cfi.yaml        # Constantes CFI + formations / NPEC
modeles/               # PDF/DOCX modèles
exemples/              # Fichiers de test
```
