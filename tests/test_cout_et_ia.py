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
    assert npec_info("cap_cuisine", date(2026, 12, 1), "1266")[0] == 8016      # restauration collective
    assert npec_info("cap_patisserie", date(2026, 12, 1), "843")[0] == 6800    # boulangerie (IDCC 0843)
    val, alerte = npec_info("tfp_serveur", date(2026, 12, 1), "9876")          # IDCC inconnu d'AKTO
    assert val == 4000 and "absent" in alerte
    val, alerte = npec_info("cap_cuisine", date(2026, 12, 1), "2104")          # pas de NPEC chez AKTO
    assert val is None and "saisis-le" in alerte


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


# ── Échéancier AKTO & convention ────────────────────────────────────────────

def test_echeancier_identique_calculatrice_akto():
    """12 durées (6 mois → 3 ans) relevées dans la calculatrice AKTO le 09/12/2026."""
    import json
    from app.echeancier import calculer_echeancier

    cas = json.loads((Path(__file__).parent / "data" / "echeancier_akto.json").read_text(encoding="utf-8"))
    for c in cas:
        e = calculer_echeancier(c["npec"], date.fromisoformat(c["ds"]), date.fromisoformat(c["fs"]))
        assert e.cout_total == c["total"], c
        assert [[x.date.strftime("%d/%m/%Y"), x.montant, x.libelle] for x in e.echeances] == c["ech"], c


def test_convention_npec_idcc_et_echeancier(tmp_path):
    import zipfile
    from lxml import etree
    from app.docx_generators import generate_convention

    data = {"employeur_denomination": "X", "employeur_idcc": "1501", "npec_annuel": 7491,
            "contrat_debut": date(2026, 9, 1), "contrat_fin": date(2028, 8, 31),
            "formation_debut": date(2026, 9, 1), "formation_fin": date(2028, 8, 31)}
    out = generate_convention(data, tmp_path / "conv.docx")
    root = etree.fromstring(zipfile.ZipFile(out).read("word/document.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    texte = "".join(t.text or "" for t in root.findall(".//w:t", ns))
    assert "NPEC ANNUEL\xa0: 7491 €" in texte
    lignes = [["".join(t.text or "" for t in tc.findall(".//w:t", ns)) for tc in tr.findall("./w:tc", ns)]
              for tr in root.findall(".//w:tbl", ns)[0].findall("./w:tr", ns)]
    assert lignes[1][:2] == ["30/09/2026", "2 996,00 €"] or lignes[1][:2] == ["30/09/2026", "2 996,00 €"]
    assert lignes[-1][0] == "TOTAL" and lignes[-1][2].replace(" ", " ") == "15 003,00 €"
    assert len(lignes) == 1 + 7 + 1  # en-tête + 7 échéances AKTO + total (2 lignes ajoutées au modèle)


# ── Codes CERFA (notice 51649#09) ───────────────────────────────────────────

def test_codes_cerfa_officiels():
    from app.config_loader import codes_config

    c = codes_config()
    assert c["diplomes"]["33"].endswith("CAP") and c["diplomes"]["41"].startswith("41 — Baccalauréat professionnel")
    assert c["diplomes"]["54"].startswith("54 — Brevet de technicien") and "25" in c["diplomes"]
    assert set(c["niveau_diplome_maitre"]) == {"0", "3", "4", "5", "6", "7", "8"}
    assert c["derniere_classe"]["41"] == "41 — Interruption en classe de 3e"
    assert "30" in c["type_employeur"] and "38" in c["type_contrat"]


def test_fiche_soualah_codes_parcours():
    d = extract_file(EX / "Fiche_Recapitulative_Contrat_Apprentissage_SOUALAH.pdf")
    assert d["apprenti_derniere_classe"] == "41"   # « interruption en classe de 3ème »
    assert d["apprenti_diplome_eleve"] == "13"     # « Obtenu : aucun »
    assert d["maitre_niveau_diplome"] == "3"       # maître titulaire d'un CAP


# ─── Fiches CFI remplissables (candidat / employeur) ─────────────────────────
from pathlib import Path as _P  # noqa: E402

_DATA = _P(__file__).parent / "data"


def test_fiche_candidat_pdf_lecture_exacte():
    from app.extract import extract_file

    d = extract_file(_DATA / "fiche_candidat_remplie.pdf")
    assert d["_source"] == "fiche_cfi" and d["_exact"] and d["_kind"] == "candidat"
    assert d["apprenti_nom"] == "BENALI" and d["apprenti_sexe"] == "M"
    assert str(d["apprenti_dn"]) == "2008-03-14"
    assert d["apprenti_nir"] == "1080399352123"          # 15 chiffres saisis → 13 sans la clé
    assert d["apprenti_nationalite"] == "3" and d["apprenti_derniere_classe"] == "01"
    assert d["apprenti_diplome_eleve"] == "33" and d["apprenti_dernier_diplome"] == "33"
    assert d["apprenti_rqth"] is False
    assert d["rep_nom"] == "BENALI Karima"
    assert d["apprenti_commune_naissance"] == "Alger (Algérie)"
    assert d["formation_key"] == "bac_pro_cuisine"
    assert any("hors UE" in w for w in d.get("_warnings", []))


def test_fiche_employeur_word_lecture_exacte():
    from app.extract import extract_file

    d = extract_file(_DATA / "fiche_employeur_remplie.docx")
    assert d["_source"] == "fiche_cfi" and d["_exact"] and d["_kind"] == "employeur"
    assert d["employeur_siret"] == "43804828200026" and d["employeur_idcc"] == "1979"
    assert d["contrat_mode"] == "1" and d["employeur_type"] == "12" and d["maitre_niveau_diplome"] == "5"
    assert d["machines_dangereuses"] is True and d["aide_deja_percue"] is False
    assert str(d["d_debut"]) == "2026-09-01" and str(d["d_fin"]) == "2028-08-31"
    assert d["avantage_nourriture"] == "4.22" and d["caisse_retraite"] == "Malakoff Humanis"


def test_fiche_employeur_remplie_par_un_autre_logiciel():
    """PDF rempli hors Acrobat (valeurs posées sur le groupe de cases) : même lecture."""
    from app.extract import extract_file

    d = extract_file(_DATA / "fiche_employeur_pypdf.pdf")
    assert d["formation_key"] == "tfp_serveur" and d["contrat_mode"] == "2"
    assert d["machines_dangereuses"] is False and d["employeur_idcc"] == "1501"
    assert str(d["d_debut"]) == "2026-10-01"              # « 1/10/26 » accepté


def test_date_souple():
    from app.extract import _date_souple

    assert str(_date_souple("14032008")) == "2008-03-14"
    assert str(_date_souple("14 03 2008")) == "2008-03-14"
    assert str(_date_souple("2008-03-14")) == "2008-03-14"
    assert _date_souple("31/02/2008") is None


# ─── Emploi du temps TFP ──────────────────────────────────────────────────────
import json as _json  # noqa: E402


def test_calendrier_tfp_identique_au_classeur_du_cfi():
    from datetime import date as _d

    from app.calendrier import calculer_calendrier

    for cas in _json.loads((_DATA / "edt_tfp_reference.json").read_text(encoding="utf-8")):
        cal = calculer_calendrier(_d.fromisoformat(cas["depart"]), cas["principal"], cas["complementaire"])
        assert [x.isoformat() for x in cal.jours] == cas["jours"], cas["depart"]
        assert len(cal.jours) == 60 and cal.heures == 420


def test_calendrier_exclusions_et_jours_identiques():
    from datetime import date as _d

    import pytest

    from app.calendrier import calculer_calendrier

    cal = calculer_calendrier(_d(2026, 8, 3), "Lundi", "Jeudi")
    assert all(x.month != 8 and not (x.month == 12 and x.day >= 18) for x in cal.jours)
    assert _d(2027, 3, 29) not in cal.jours          # lundi de Pâques 2027
    assert cal.premier == _d(2026, 9, 7) and cal.dernier == _d(2027, 7, 29)
    with pytest.raises(ValueError):
        calculer_calendrier(_d(2026, 8, 3), "Lundi", "Lundi")


def test_excel_tfp_emargements_egaux_a_l_emploi_du_temps(tmp_path):
    from datetime import date as _d

    import openpyxl

    from app.calendrier import calculer_calendrier, generer_excel_tfp, generer_pdf_edt

    cal = calculer_calendrier(_d(2026, 8, 3), "Lundi", "Jeudi")
    f = generer_excel_tfp(cal, "Benali", "Yanis", "tfp_serveur", tmp_path / "edt.xlsx")
    wb = openpyxl.load_workbook(f, data_only=True)          # valeurs écrites pour les aperçus
    e = wb["Emploi du temps"]
    edt = [x.date() for x in [e.cell(r, 2).value for r in range(8, 38)] + [e.cell(r, 6).value for r in range(8, 38)] if x]
    assert edt == cal.jours and e["C3"].value == "BENALI" and e["C4"].value == "Yanis"
    em = sorted(wb[f"Émargement {i:02d}"][c].value.date() for i in range(1, 21)
                for c in ("B8", "D8", "F8", "B17", "D17", "F17") if wb[f"Émargement {i:02d}"][c].value)
    assert em == cal.jours
    assert wb["Émargement 01"]["C3"].value == "TFP - Lundi / Jeudi - serveur en restauration"
    assert wb["Émargement 16"].sheet_state == "hidden" and wb["Émargement 15"].sheet_state == "visible"
    wf = openpyxl.load_workbook(f)                           # les formules sont conservées
    assert str(wf["Emploi du temps"]["B8"].value).startswith("=IFERROR(INDEX(Calcul!")
    assert wf["Paramètres"]["B5"].value == "Lundi"
    pdf = generer_pdf_edt(cal, "Benali", "Yanis", "TFP Serveur en restauration", tmp_path / "edt.pdf")
    import pymupdf

    txt = pymupdf.open(pdf)[0].get_text()
    assert "07/09/2026" in txt and "29/07/2027" in txt and "TOTAL : 420 heures" in txt


def test_generation_tfp_dates_cerfa_et_zip():
    import io as _io
    import zipfile as _zip

    from app.pipeline import OUTPUTS_DIR, generate_documents

    p = {"employeur_denomination": "TEST", "apprenti_nom": "Test", "apprenti_prenom": "Edt", "apprenti_dn": "2005-03-14",
         "d_concl": "2026-08-25", "d_debut": "2026-08-03", "d_fin": "2027-08-02", "formation_key": "tfp_commis_cuisine",
         "edt_jour_principal": "Lundi", "edt_jour_complementaire": "Jeudi"}
    out = generate_documents(p)
    z = _zip.ZipFile(OUTPUTS_DIR / out["files"]["zip"])
    assert any(n.startswith("EDT_EMARGEMENTS_") and n.endswith(".xlsx") for n in z.namelist())
    assert any(n.startswith("EDT_") and n.endswith(".pdf") for n in z.namelist())
    import pymupdf

    doc = pymupdf.open(OUTPUTS_DIR / out["files"]["cerfa"])
    v = {w.field_name: w.field_value for pg in doc for w in pg.widgets()}
    assert (v["Zone de texte 21_25"], v["Zone de texte 21_26"], v["Zone de texte 21_27"]) == ("07", "09", "2026")
    assert (v["Zone de texte 21_28"], v["Zone de texte 21_29"], v["Zone de texte 21_30"]) == ("29", "07", "2027")
    assert v["Zone de texte 21_80"] == "420"


def test_controles_tfp_jours():
    from app.controles import controler

    base = {"formation_key": "tfp_commis_cuisine", "d_debut": "2026-09-01", "d_fin": "2027-08-31"}
    msgs = [c["message"] for c in controler(base)]
    assert not any("jour principal" in m for m in msgs)       # facultatif : aucune alerte sans réponse
    msgs = [c for c in controler({**base, "edt_jour_principal": "Lundi", "edt_jour_complementaire": "Lundi"})]
    assert any(c["niveau"] == "erreur" and "différents" in c["message"] for c in msgs)
    msgs = [c["message"] for c in controler({**base, "d_fin": "2027-03-31", "edt_jour_principal": "Lundi", "edt_jour_complementaire": "Jeudi"})]
    assert any("après la fin du contrat" in m for m in msgs)


# ─── Calendrier d'alternance CAP / Bac Pro ────────────────────────────────────

def test_rotation_groupes_regle_du_cfi():
    from datetime import date as _d

    from app.alternance import noel, rentree, semaines

    assert rentree(2026) == _d(2026, 8, 31) and rentree(2027) == _d(2027, 8, 30) and rentree(2028) == _d(2028, 9, 4)
    assert noel(2026) == (_d(2026, 12, 18), _d(2027, 1, 4)) and noel(2028) == (_d(2028, 12, 22), _d(2029, 1, 8))
    g = {s.lundi: s.groupe for s in semaines(_d(2026, 8, 31), _d(2027, 7, 31))}
    # rentrée 2026 : G1, G2, G3, G4… (identique aux calendriers du CFI de septembre à décembre)
    assert [g[_d(2026, 8, 31)], g[_d(2026, 9, 7)], g[_d(2026, 9, 14)], g[_d(2026, 9, 21)]] == [1, 2, 3, 4]
    assert g[_d(2026, 12, 14)] == 4 and g[_d(2026, 12, 21)] is None and g[_d(2026, 12, 28)] is None
    # Noël ne change rien : reprise G1 puis G2, G3, G4 ; juillet suit la rotation
    assert [g[_d(2027, 1, 4)], g[_d(2027, 1, 11)], g[_d(2027, 1, 18)], g[_d(2027, 1, 25)]] == [1, 2, 3, 4]
    assert [g[_d(2027, 7, 5)], g[_d(2027, 7, 12)], g[_d(2027, 7, 19)], g[_d(2027, 7, 26)]] == [3, 4, 1, 2]
    s2028 = {s.lundi: s for s in semaines(_d(2028, 2, 1), _d(2028, 8, 31))}
    assert s2028[_d(2028, 2, 28)].libelle == "du 28/02 au 03/03"          # 2028 bissextile : plus de décalage
    assert s2028[_d(2028, 7, 31)].groupe is None                          # 4 jours en août : fermé
    assert s2028[_d(2028, 4, 17)].libelle == "du 18/04 au 21/04"          # lundi de Pâques


def test_calendrier_groupe_et_fichiers(tmp_path):
    from datetime import date as _d

    import openpyxl

    from app.alternance import calendrier_groupe, generer_excel, generer_pdf

    cal = calendrier_groupe(3, _d(2027, 2, 10), _d(2027, 8, 31))
    assert cal.titre == "G3 2027" and cal.premier_jour == _d(2027, 2, 15)
    f = generer_excel(cal, "Benkhaled", "Zackaria", tmp_path / "c.xlsx")
    ws = openpyxl.load_workbook(f).active
    vals = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("du ")]
    assert "du 15/02 au 19/02" in vals and not any(v.endswith("/01") and v.startswith("du 0") for v in vals[:1])
    colorees = [c.value for row in ws.iter_rows() for c in row if c.fill.fill_type == "solid" and c.value]
    assert colorees == sorted(colorees, key=lambda v: vals.index(v)) and len(colorees) == len(cal.semaines_cfi)
    pdf = generer_pdf(cal, "Benkhaled", "Zackaria", "CAP Cuisine", tmp_path / "c.pdf")
    import pymupdf

    t = pymupdf.open(pdf)[0].get_text()
    assert "G3 2027" in t and "du 15/02 au 19/02" in t and "BENKHALED" in t


def test_generation_cap_avec_et_sans_groupe():
    import zipfile as _zip

    from app.pipeline import OUTPUTS_DIR, generate_documents

    p = {"employeur_denomination": "TEST", "apprenti_nom": "Test", "apprenti_prenom": "Cap", "apprenti_dn": "2008-03-14",
         "d_concl": "2026-12-20", "d_debut": "2027-01-04", "d_fin": "2028-06-30", "d_exam": "2028-06-30",
         "formation_key": "cap_cuisine"}
    sans = generate_documents(p)
    assert not sans["files"]["edt_xlsx"] and len(_zip.ZipFile(OUTPUTS_DIR / sans["files"]["zip"]).namelist()) == 3
    avec = generate_documents({**p, "alt_groupe": "2"})
    noms = _zip.ZipFile(OUTPUTS_DIR / avec["files"]["zip"]).namelist()
    assert avec["files"]["edt_type"] == "alternance" and any(n.startswith("CALENDRIER_ALTERNANCE_") for n in noms)
    import pymupdf

    v = {w.field_name: w.field_value for pg in pymupdf.open(OUTPUTS_DIR / avec["files"]["cerfa"]) for w in pg.widgets()}
    assert (v["Zone de texte 21_25"], v["Zone de texte 21_26"], v["Zone de texte 21_27"]) == ("11", "01", "2027")  # G2
    assert (v["Zone de texte 21_28"], v["Zone de texte 21_29"], v["Zone de texte 21_30"]) == ("30", "06", "2028")  # inchangé
