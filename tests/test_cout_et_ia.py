"""Tests : SMIC daté, base HCR, NPEC par IDCC, aides, simulateur de coût, lecture IA (client simulé)."""
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.controles import controler, siret_valide
from app.cout import aide_agefiph, aide_eft_hcr, aide_embauche, npec_info, simuler_cout
from app.extract import extract_file, merge_extractions, to_form_demo
from app.extract_ai import construire_contenu, extraire_avec_ia
from app.remuneration import calculer_remuneration, echeancier_mensuel, smc_hcr_mensuel, smic_au

EX = Path(__file__).resolve().parents[1] / "exemples"


# ── SMIC & grilles ──────────────────────────────────────────────────────────

def test_smic_par_date():
    assert smic_au(date(2026, 5, 31)) == 1823.03
    assert smic_au(date(2026, 6, 1)) == 1867.02
    assert smic_au(date(2026, 12, 1)) == 1897.35
    assert smic_au(date(2027, 6, 1)) == 1897.35  # dernier connu


def test_salaire_embauche_smic_decembre_2026():
    g = calculer_remuneration(date_naissance=date(2008, 5, 10), date_debut=date(2026, 12, 14), date_fin=date(2028, 12, 13))
    assert g.periodes[0].pourcentage == 43
    assert g.salaire_embauche == 815.86  # 43 % × 1 897,35


def test_hcr_base_smc_si_plus_favorable():
    # Sept. 2025 : SMIC 11,88 € < SMC niveau I éch. 1 (12,00 €) → base SMC
    g = calculer_remuneration(date_naissance=date(2006, 3, 15), date_debut=date(2025, 9, 1), date_fin=date(2026, 8, 31), idcc="1979")
    assert g.periodes[0].base == "SMC" and g.salaire_embauche == 819.02  # = grille GHR avenant 35
    # Nov. 2026 : SMC éch. 2 (12,37 €) > SMIC (12,31 €)
    assert smc_hcr_mensuel(2, date(2026, 11, 15)) == 1876.16
    # Déc. 2026 : SMIC 12,51 € dépasse les 3 échelons → base SMIC
    g = calculer_remuneration(date_naissance=date(2008, 5, 10), date_debut=date(2026, 12, 14), date_fin=date(2027, 12, 13), idcc="1979")
    assert g.periodes[0].base == "SMIC" and g.salaire_embauche == 853.81  # 45 % × 1 897,35


def test_echeancier_prorata_et_heures_sup_hcr():
    e = echeancier_mensuel(date_naissance=date(2005, 1, 1), date_debut=date(2027, 1, 16), date_fin=date(2027, 2, 28), use_hcr=True)
    jan, fev = e["mois"]
    assert jan["brut"] == round(1897.35 * 0.55 * 16 / 31, 2)
    assert fev["brut"] == round(1897.35 * 0.55, 2)
    e39 = echeancier_mensuel(date_naissance=date(2005, 1, 1), date_debut=date(2027, 2, 1), date_fin=date(2027, 2, 28), use_hcr=True, heures_hebdo=39)
    base = 1897.35 * 0.55
    attendu = base + base / 151.67 * 4 * 1.10 * 52 / 12
    assert abs(e39["total"] - attendu) < 0.02


# ── NPEC ────────────────────────────────────────────────────────────────────

def test_npec_par_date_et_idcc():
    assert npec_info("tfp_commis_cuisine", date(2026, 7, 1), "1979")[0] == 8094
    assert npec_info("tfp_commis_cuisine", date(2026, 12, 1), "1979")[0] == 8694
    assert npec_info("tfp_commis_cuisine", date(2026, 12, 1), "1501")[0] == 7491
    val, alerte = npec_info("tfp_serveur", date(2026, 12, 1), "9999")
    assert val == 5200 and "non répertorié" in alerte


# ── Aides ───────────────────────────────────────────────────────────────────

def _aide(**kw):
    base = dict(d_concl=date(2026, 10, 1), d_debut=date(2026, 10, 1), d_fin=date(2028, 9, 30), niveau=3,
                moins_250=True, quota_250=False, rqth=False, deja_percue=False)
    base.update(kw)
    return aide_embauche(**base)["montant"]


def test_aide_embauche_baremes_2026():
    assert _aide() == 5000
    assert _aide(niveau=5) == 4500
    assert _aide(niveau=6) == 2000
    assert _aide(moins_250=False) == 0
    assert _aide(moins_250=False, quota_250=True) == 2000
    assert _aide(moins_250=False, quota_250=True, niveau=6) == 750
    assert _aide(rqth=True, moins_250=False) == 6000
    assert _aide(deja_percue=True) == 0
    # Avant le 8 mars 2026 : aide unique seulement (niveau ≤ 4, < 250)
    assert _aide(d_concl=date(2026, 2, 1), niveau=5) == 0
    # Contrat de moins d'un an : prorata au jour
    assert _aide(d_debut=date(2026, 10, 1), d_fin=date(2027, 3, 31)) == round(5000 * 182 / 365, 2)
    # Début en 2027 : aide exceptionnelle non garantie → niveau 5 = 0, niveau 3 = aide unique
    assert _aide(d_concl=date(2026, 12, 8), d_debut=date(2027, 1, 4), d_fin=date(2029, 1, 3), niveau=5) == 0
    assert _aide(d_concl=date(2026, 12, 8), d_debut=date(2027, 1, 4), d_fin=date(2029, 1, 3), niveau=3) == 5000


def test_aides_eft_et_agefiph():
    kw = dict(hcr=True, d_concl=date(2026, 9, 1), d_debut=date(2026, 9, 1), d_fin=date(2028, 8, 31))
    assert aide_eft_hcr(rqth=False, titre_eligible=True, **kw)["montant"] == 1380
    assert aide_eft_hcr(rqth=True, titre_eligible=False, **kw)["montant"] == 2760
    assert aide_eft_hcr(rqth=False, titre_eligible=False, **kw)["montant"] == 0
    assert aide_agefiph(rqth=True, cdi=False, d_debut=date(2026, 9, 1), d_fin=date(2028, 8, 31))["montant"] == 1700
    assert aide_agefiph(rqth=True, cdi=True, d_debut=date(2026, 9, 1), d_fin=date(2028, 8, 31))["montant"] == 3000


def test_simulation_complete_tfp_hcr():
    r = simuler_cout({
        "apprenti_dn": "2008-05-10", "d_concl": "2026-12-08", "d_debut": "2026-12-14", "d_fin": "2028-12-13",
        "employeur_idcc": "1979", "formation_key": "tfp_commis_cuisine",
    })
    assert r["formation"]["npec_annuel"] == 8694
    assert r["formation"]["reste_a_charge"] == 0
    assert r["total_aides"] == 6380  # 5 000 + 1 380
    assert r["cout_net"] == round(r["remuneration"]["total_brut"] - 6380, 2)


# ── Contrôles ───────────────────────────────────────────────────────────────

def test_controles():
    assert siret_valide("43804828200026")  # SIRET du CFI
    assert not siret_valide("88066680400011")  # SIRET de la fiche SOUALAH : clé de contrôle fausse
    msgs = [c["message"] for c in controler({
        "employeur_denomination": "X", "employeur_siret": "88066680400011", "apprenti_nom": "A", "apprenti_prenom": "B",
        "apprenti_dn": "2008-08-05", "apprenti_nir": "2080899393758", "apprenti_sexe": "M",
        "d_concl": "2026-08-01", "d_debut": "2026-08-01", "d_fin": "2026-11-30", "d_cfa": "2027-01-15",
    })]
    assert any("SIRET invalide" in m for m in msgs)
    assert any("sexe" in m for m in msgs)
    assert any("6 mois" in m for m in msgs)
    assert any("±3 mois" in m for m in msgs)


# ── Extraction ──────────────────────────────────────────────────────────────

def test_extraction_exacte_inchangee():
    d = extract_file(EX / "Fiche_Recapitulative_Contrat_Apprentissage_SOUALAH.pdf")
    assert d["_exact"] and d["_source"] == "fiche_recap"
    assert d["employeur_siret"] == "88066680400011"


def test_scan_fiche_lu_par_ocr(tmp_path):
    import fitz

    doc = fitz.open(EX / "Fiche_Recapitulative_Contrat_Apprentissage_SOUALAH.pdf")
    img = tmp_path / "scan.png"
    doc[0].get_pixmap(dpi=200).save(img)
    d = extract_file(img, "photo_fiche.png")
    if "OCR" in d.get("_methode", ""):  # Tesseract présent
        assert d.get("employeur_siret") == "88066680400011"
        assert not d["_exact"]  # une photo n'est jamais « exacte » → l'IA reprend la main si configurée


class _FakeClient:
    """Simule anthropic.Anthropic().messages.create(...)."""

    def __init__(self, reponse):
        self.reponse, self.appel = reponse, None
        self.messages = self

    def create(self, **kw):
        self.appel = kw
        bloc = SimpleNamespace(type="tool_use", input=self.reponse)
        return SimpleNamespace(content=[bloc], usage=SimpleNamespace(input_tokens=1000, output_tokens=200))


def test_lecture_ia_client_simule(tmp_path):
    autre = tmp_path / "fiche_autre_ecole.txt"
    autre.write_text("Entreprise : LE PETIT BISTROT, SIRET 880 666 804 00011\nApprentie : Inès MARTIN née le 3/2/2007")
    fake = _FakeClient({
        "employeur_denomination": "LE PETIT BISTROT", "employeur_siret": "880 666 804 00011",
        "apprenti_nom": "MARTIN", "apprenti_prenom": "Inès", "apprenti_dn": "03/02/2007",
        "apprenti_sexe": "f", "apprenti_nir": "2 07 02 13 055 123 45", "maitre_nom": "",
        "a_verifier": ["apprenti_nir"], "documents": ["fiche de renseignements"],
    })
    d = extraire_avec_ia([(autre, autre.name)], client=fake)
    assert fake.appel["tools"][0]["name"] == "remplir_dossier" and fake.appel["tool_choice"] == {"type": "auto"}
    assert d["employeur_siret"] == "88066680400011"
    assert d["apprenti_dn"] == "2007-02-03" and d["apprenti_sexe"] == "F"
    assert d["apprenti_nir"] == "2070213055123" and "maitre_nom" not in d
    demo = to_form_demo(merge_extractions([d]))
    assert demo["apprenti_prenom"] == "Inès" and "_a_verifier" not in demo


def test_contenu_ia_pdf_et_image(tmp_path):
    img = tmp_path / "cni.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0fakejpeg")
    blocs, warn = construire_contenu([(EX / "CERFA_SOUALAH_Mohammed.pdf", "cerfa.pdf"), (img, "cni.jpg")])
    types = [b["type"] for b in blocs]
    assert types == ["text", "document", "text", "image"] and not warn


def test_api_extract_avec_ia_simulee(monkeypatch, tmp_path):
    """Parcours complet /api/extract : fiche CFI (exacte, sans IA) + document inconnu (IA)."""
    from fastapi.testclient import TestClient
    import app.extract_ai as ea
    import webapp

    fake = _FakeClient({"maitre_nom": "BENALI", "maitre_prenom": "Karim", "employeur_siret": "99999999999999",
                        "a_verifier": ["maitre_prenom"], "documents": ["fiche tuteur"]})
    monkeypatch.setattr(webapp, "ia_disponible", lambda: True)
    monkeypatch.setattr(webapp, "extraire_avec_ia", lambda fichiers: ea.extraire_avec_ia(fichiers, client=fake))
    autre = tmp_path / "fiche_tuteur.txt"
    autre.write_text("Tuteur : Karim BENALI")
    with TestClient(webapp.app) as c, open(EX / "Fiche_Recapitulative_Contrat_Apprentissage_SOUALAH.pdf", "rb") as f1, open(autre, "rb") as f2:
        r = c.post("/api/extract", files=[("files", ("fiche.pdf", f1, "application/pdf")), ("files", ("fiche_tuteur.txt", f2, "text/plain"))])
    j = r.json()
    assert r.status_code == 200
    methodes = {f["nom"]: f["methode"] for f in j["fichiers"]}
    assert methodes["fiche.pdf"] == "Fiche récap CFI" and methodes["fiche_tuteur.txt"] == "IA Claude"
    # Seul le document inconnu est envoyé à l'IA
    noms_envoyes = [b["text"] for b in fake.appel["messages"][0]["content"] if b["type"] == "text" and b["text"].startswith("---")]
    assert noms_envoyes == ["--- Document : fiche_tuteur.txt ---"]
    # La fiche CFI (exacte) garde la priorité ; l'IA complète
    assert j["demo"]["employeur_siret"] == "88066680400011"
    assert j["demo"]["maitre_nom"] == "WILL"  # valeur de la fiche CFI conservée
    assert j["a_verifier"] == [] and j["ia"]["utilisee"]  # le doute IA porte sur une valeur non retenue


def test_lecture_ia_json_en_texte(tmp_path):
    """Si le modèle répond en texte JSON au lieu d'appeler l'outil, on le lit quand même."""
    doc = tmp_path / "a.txt"
    doc.write_text("Apprenti : Paul DURAND")

    class _TexteClient(_FakeClient):
        def create(self, **kw):
            self.appel = kw
            bloc = SimpleNamespace(type="text", text='Voici : {"apprenti_nom": "DURAND", "apprenti_prenom": "Paul", "a_verifier": [], "documents": []}')
            return SimpleNamespace(content=[bloc], usage=None)

    d = extraire_avec_ia([(doc, doc.name)], client=_TexteClient({}))
    assert d["apprenti_nom"] == "DURAND" and d["apprenti_prenom"] == "Paul"
