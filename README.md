# CFI Méditerranée — Documents d’apprentissage

Site web (plus de Streamlit) : import d’une fiche, formulaire, génération CERFA + convention + mandat.

## Lancer en local

```bash
pip install -r requirements.txt
python -m uvicorn webapp:app --host 0.0.0.0 --port 8080
```

Ouvrir http://localhost:8080

## Mettre en ligne (tout le monde peut l’utiliser)

1. Le code est sur GitHub : `younesadl605-droid/cfi-med`
2. Créer un compte gratuit sur [Render](https://render.com)
3. **New + → Web Service → Connect GitHub → cfi-med**
4. Render détecte le `Dockerfile`. **Create Web Service**
5. Tu obtiens une URL du type `https://cfi-med.onrender.com` à partager

Téléchargements = vrais fichiers (ZIP / PDF / Word), plus de bouton Streamlit bloqué.
