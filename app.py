#!/usr/bin/env python3
"""CFI Méditerranée — Documents d'apprentissage (multi-formations cuisine)."""

from __future__ import annotations

import re

import base64
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from app.config_loader import GENERATED_DIR, cfi_config, smic_config, codes_config
from app.docx_generators import generate_convention, generate_mandat
from app.extract import (
    extract_file,
    merge_extractions,
    summarize_extraction,
    to_form_demo,
    apply_formation_catalog,
)
from app.fill_cerfa import data_from_dates, generate_cerfa
from app.remuneration import calculer_remuneration, is_idcc_hcr

APP_VERSION = "2026-08-19-v7"

st.set_page_config(
    page_title="CFI Méditerranée — Documents apprentissage",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)

CFI = cfi_config()
SMIC = smic_config()
FORMS = {k: v for k, v in CFI.get("formations", {}).items() if v.get("actif", True)}
CODES = codes_config()
DEFAULT_FORM_KEY = "tfp_commis_cuisine" if "tfp_commis_cuisine" in FORMS else next(iter(FORMS), "")


def current_formation() -> dict:
    """Formation sélectionnée (session) ou TFP par défaut."""
    key = st.session_state.get("formation_key") or DEFAULT_FORM_KEY
    if key not in FORMS:
        key = DEFAULT_FORM_KEY
    return FORMS.get(key, {})


def formation_options() -> list[tuple[str, str]]:
    """[(key, label affiché avec NPEC), ...]"""
    out = []
    for k, f in FORMS.items():
        npec = f.get("npec_annuel") or 0
        out.append((k, f"{f.get('label', k)} · RNCP {f.get('rncp', '')} · {npec:,} €".replace(",", " ")))
    return out


def _code_options(section: str) -> list[str]:
    d = CODES.get(section) or {}
    return list(d.keys())


def _code_label(section: str, code: str) -> str:
    d = CODES.get(section) or {}
    return d.get(code, code or "—")


def _sel_index(options: list[str], value, default: int = 0) -> int:
    v = str(value if value is not None else "")
    if v in options:
        return options.index(v)
    return default


# Dossier visible dans l'explorateur Grok (racine du projet)
OUTPUTS_DIR = ROOT / "outputs"
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

EXEMPLE_SOUALAH = {
    "employeur_denomination": "SARL APERO DU 13",
    "employeur_siret": "88066680400011",
    "employeur_type": "12",
    "employeur_specifique": "0",
    "employeur_num_voie": "26",
    "employeur_voie": "rue du Jarret",
    "employeur_cp": "13004",
    "employeur_commune": "Marseille",
    "employeur_ape": "5621Z",
    "employeur_effectif": "1",
    "employeur_tel": "06.11.30.31.68",
    "employeur_mail": "aperodu13@gmail.com",
    "employeur_idcc": "1501",
    "employeur_representant": "WILL Nicolas",
    "apprenti_nom": "SOUALAH",
    "apprenti_prenom": "Mohammed",
    "apprenti_nir": "1080899393758",
    "apprenti_dn": date(2008, 8, 5),
    "apprenti_sexe": "M",
    "apprenti_dept_naissance": "99",
    "apprenti_commune_naissance": "Oran (Algérie)",
    "apprenti_nationalite": "3",
    "apprenti_regime_social": "2",
    "apprenti_num_voie": "12",
    "apprenti_voie": "rue Saint Adrien",
    "apprenti_cp": "13006",
    "apprenti_commune": "Marseille",
    "apprenti_tel": "07.44.28.08.65",
    "apprenti_mail": "soualah.8116@gmail.com",
    "apprenti_situation_avant": "1",
    "apprenti_dernier_diplome": "13",
    "apprenti_derniere_classe": "40",
    "apprenti_intitule_diplome": "aucun diplome ni titre preparé",
    "rep_nom": "TAYEB Mamar",
    "rep_num_voie": "23",
    "rep_voie": "Bd Mirabeau",
    "rep_cp": "13003",
    "rep_commune": "Marseille",
    "rep_mail": "lorraine.palmieri@departement13.fr",
    "maitre_nom": "WILL",
    "maitre_prenom": "Nicolas",
    "maitre_dn": date(1990, 5, 3),
    "maitre_mail": "aperodu13@gmail.com",
    "maitre_emploi": "Gérant",
    "maitre_diplome": "CAP",
    "maitre_niveau_diplome": "",
    "contrat_type": "11",
    "d_concl": date(2026, 7, 27),
    "d_debut": date(2026, 8, 1),
    "d_fin": date(2027, 7, 31),
    "d_pratique": date(2026, 8, 1),
    "d_cfa": date(2026, 9, 1),
    "d_exam": date(2027, 7, 27),
}


def dget(key, default=""):
    return (st.session_state.get("demo") or {}).get(key, default)


def as_date(val, default: date | None = None) -> date:
    """Normalise date / str ISO pour les date_input Streamlit (évite crash si str)."""
    if val is None or val == "":
        return default if default is not None else date.today()
    if isinstance(val, date):
        return val
    s = str(val).strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", s)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            pass
    return default if default is not None else date.today()


# Mapping clé métier → key widget Streamlit (pour forcer le refresh après import)
WIDGET_KEYS = {
    "employeur_denomination": "emp_denom",
    "employeur_siret": "emp_siret",
    "employeur_type": "emp_type",
    "employeur_specifique": "emp_spec",
    "employeur_representant": "emp_rep",
    "employeur_num_voie": "emp_num",
    "employeur_voie": "emp_voie",
    "employeur_cp": "emp_cp",
    "employeur_commune": "emp_ville",
    "employeur_ape": "emp_ape",
    "employeur_effectif": "emp_effectif",
    "employeur_idcc": "emp_idcc",
    "employeur_tel": "emp_tel",
    "employeur_mail": "emp_mail",
    "apprenti_nom": "app_nom",
    "apprenti_prenom": "app_prenom",
    "apprenti_nir": "app_nir",
    "apprenti_dn": "app_dn",
    "apprenti_sexe": "app_sexe",
    "apprenti_dept_naissance": "app_dept",
    "apprenti_commune_naissance": "app_ville_n",
    "apprenti_nationalite": "app_nat",
    "apprenti_regime_social": "app_regime",
    "apprenti_num_voie": "app_num",
    "apprenti_voie": "app_voie",
    "apprenti_cp": "app_cp",
    "apprenti_commune": "app_ville",
    "apprenti_tel": "app_tel",
    "apprenti_mail": "app_mail",
    "apprenti_situation_avant": "app_sit",
    "apprenti_dernier_diplome": "app_dip",
    "apprenti_derniere_classe": "app_classe",
    "apprenti_intitule_diplome": "app_intitule_dip",
    "rep_nom": "rep_nom",
    "rep_num_voie": "rep_num",
    "rep_voie": "rep_voie",
    "rep_cp": "rep_cp",
    "rep_commune": "rep_ville",
    "rep_mail": "rep_mail",
    "maitre_nom": "mai_nom",
    "maitre_prenom": "mai_prenom",
    "maitre_dn": "mai_dn",
    "maitre_mail": "mai_mail",
    "maitre_emploi": "mai_emploi",
    "maitre_diplome": "mai_diplome",
    "maitre_niveau_diplome": "mai_niveau",
    "contrat_type": "type_contrat",
    "d_concl": "d_concl",
    "d_debut": "d_debut",
    "d_fin": "d_fin",
    "d_pratique": "d_pratique",
    "d_cfa": "d_cfa",
    "d_exam": "d_exam",
    "diplome_intitule": "dip_intitule",
    "diplome_rncp": "dip_rncp",
    "diplome_code": "dip_code",
    "diplome_code_type": "dip_type",
    "formation_heures": "form_heures",
    "npec_annuel": "npec",
    "opco": "opco",
}


def apply_demo_to_form(demo: dict) -> None:
    """Injecte les données extraites et force un remount des widgets (form_gen)."""
    demo = dict(demo)
    # Normalise NIR (13 chiffres) et tél/mail collés
    if demo.get("apprenti_nir"):
        demo["apprenti_nir"] = re.sub(r"\D", "", str(demo["apprenti_nir"]))[:13]
    demo = apply_formation_catalog(demo)
    fk = demo.get("formation_key")
    if fk and fk in FORMS:
        st.session_state["formation_key"] = fk
        f = FORMS[fk]
        demo["diplome_rncp"] = f.get("rncp", demo.get("diplome_rncp", ""))
        demo["diplome_code"] = f.get("code_diplome", demo.get("diplome_code", ""))
        demo["diplome_code_type"] = f.get("code_type", demo.get("diplome_code_type", ""))
        demo["npec_annuel"] = float(f.get("npec_annuel") or demo.get("npec_annuel") or 0)
        if not demo.get("diplome_intitule"):
            demo["diplome_intitule"] = f.get("intitule", "")
        if not demo.get("opco"):
            demo["opco"] = f.get("opco") or "AKTO"
        if not demo.get("formation_heures"):
            demo["formation_heures"] = int(f.get("heures") or 420)
    # Dates → objets date (évite crash date_input si str ISO)
    for dk in ("apprenti_dn", "maitre_dn", "d_concl", "d_debut", "d_fin", "d_pratique", "d_cfa", "d_exam"):
        if dk in demo and demo[dk] not in (None, ""):
            demo[dk] = as_date(demo[dk])
    for prefix in ("employeur", "apprenti"):
        tk, mk = f"{prefix}_tel", f"{prefix}_mail"
        raw_t = str(demo.get(tk) or "")
        raw_m = str(demo.get(mk) or "")
        if raw_t and "@" in raw_t:
            # tél contient aussi le mail
            mails = re.findall(r"[\w.+%-]+@[\w.-]+\.[A-Za-z]{2,}", raw_t)
            phones = re.findall(r"0[1-9](?:[\s.\-]?\d{2}){4}", raw_t)
            if phones:
                demo[tk] = re.sub(r"[\s]", ".", phones[0].replace("-", "."))
            if mails and not raw_m:
                demo[mk] = mails[0]
        if raw_m and re.search(r"0[1-9]", raw_m) and "@" in raw_m:
            mails = re.findall(r"[\w.+%-]+@[\w.-]+\.[A-Za-z]{2,}", raw_m)
            phones = re.findall(r"0[1-9](?:[\s.\-]?\d{2}){4}", raw_m)
            if mails:
                demo[mk] = mails[0]
            if phones and not demo.get(tk):
                demo[tk] = re.sub(r"[\s]", ".", phones[0].replace("-", "."))
    st.session_state["demo"] = demo
    st.session_state["form_gen"] = int(st.session_state.get("form_gen") or 0) + 1
    # Nettoie d'anciennes clés widget (avec ou sans suffixe _N)
    extra_keys = {"formation_select_sidebar"}
    for k in list(st.session_state.keys()):
        if k in extra_keys:
            del st.session_state[k]
            continue
        if k in WIDGET_KEYS.values() or any(k.startswith(f"{base}_") and k[len(base)+1:].isdigit() for base in WIDGET_KEYS.values()):
            del st.session_state[k]


def fg(base: str) -> str:
    """Clé widget unique par génération de formulaire (import = remount)."""
    return f"{base}_{st.session_state.get('form_gen', 0)}"



def _mime(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        return "application/pdf"
    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def render_downloads(files: dict[str, str]) -> None:
    """Liens de téléchargement robustes (base64) + boutons Streamlit de secours."""
    st.markdown("### Télécharger les documents")
    st.info(
        "Si le téléchargement ne démarre pas dans l’aperçu : ouvre le dossier **outputs** "
        "dans l’explorateur de fichiers (panneau gauche) et récupère les 3 fichiers."
    )

    cols = st.columns(3)
    labels = [
        ("cerfa", "📄 CERFA PDF"),
        ("convention", "📝 Convention DOCX"),
        ("mandat", "✍️ Mandat DOCX"),
    ]
    for col, (key, label) in zip(cols, labels):
        path = Path(files.get(key, ""))
        if not path.exists():
            col.warning(f"{label} manquant")
            continue
        raw = path.read_bytes()
        b64 = base64.b64encode(raw).decode("ascii")
        mime = _mime(path)
        # Lien HTML data-URI (souvent plus fiable dans un aperçu iframe)
        col.markdown(
            f"""
            <a href="data:{mime};base64,{b64}"
               download="{path.name}"
               style="display:block;text-align:center;padding:0.7rem 0.5rem;
                      background:#1b3a5f;color:#fff;border-radius:8px;
                      text-decoration:none;font-weight:600;margin-bottom:0.5rem;">
               ⬇ {label}
            </a>
            <p style="text-align:center;font-size:0.75rem;color:#666;margin:0;">{path.name}</p>
            """,
            unsafe_allow_html=True,
        )
        col.download_button(
            label=f"Secours · {path.suffix.upper()}",
            data=raw,
            file_name=path.name,
            mime=mime,
            use_container_width=True,
            key=f"dl_fallback_{key}_{path.name}",
        )


def main():
    if "form_gen" not in st.session_state:
        st.session_state["form_gen"] = 0
    st.markdown(
        """
        <style>
        .block-container { padding-top: 1.1rem; max-width: 1180px; }
        h1 { color: #1b3a5f !important; font-size: 1.5rem !important; }
        div[data-testid="stMetric"] {
            background: #f0f5fa; border-radius: 10px; padding: 0.45rem 0.75rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.caption(f"build {APP_VERSION}")
        st.markdown("### CFI Méditerranée")
        c = CFI["cfa"]
        st.caption(f"UAI **{c['uai']}** · SIRET **{c['siret']}**")
        st.caption(c["adresse_ligne"])
        st.caption(f"{c['email']} · {c['telephone']}")
        st.divider()
        st.markdown(f"**SMIC** {SMIC['smic']['mensuel_brut']:.2f} €")
        st.markdown(f"**{len(FORMS)} formations** actives (NPEC confirmés)")
        st.divider()
        # Sélecteur formation (sidebar)
        opts = formation_options()
        labels = [lab for _, lab in opts]
        keys = [k for k, _ in opts]
        cur = st.session_state.get("formation_key") or DEFAULT_FORM_KEY
        try:
            idx = keys.index(cur)
        except ValueError:
            idx = 0
        choice = st.selectbox(
            "Formation / diplôme",
            options=labels,
            index=idx,
            key="formation_select_sidebar",
            help="Met à jour RNCP, code diplôme et NPEC dans l'onglet Formation",
        )
        new_key = keys[labels.index(choice)]
        if new_key != st.session_state.get("formation_key"):
            st.session_state["formation_key"] = new_key
            # Préremplir les champs diplôme au prochain render
            f = FORMS[new_key]
            demo = dict(st.session_state.get("demo") or {})
            demo.update({
                "diplome_intitule": f.get("intitule", ""),
                "diplome_rncp": f.get("rncp", ""),
                "diplome_code": f.get("code_diplome", ""),
                "diplome_code_type": f.get("code_type", ""),
                "formation_heures": f.get("heures") or 420,
                "npec_annuel": float(f.get("npec_annuel") or 0),
                "opco": f.get("opco") or "AKTO",
            })
            apply_demo_to_form(demo)
            st.rerun()
        fcur = current_formation()
        st.caption(
            f"NPEC **{fcur.get('npec_annuel', 0):,} €**/an · code **{fcur.get('code_diplome', '')}**"
            .replace(",", " ")
        )
        st.divider()
        if st.button("Charger exemple SOUALAH", key="btn_demo", use_container_width=True):
            apply_demo_to_form(dict(EXEMPLE_SOUALAH))
            st.rerun()
                # Package de déploiement
        zip_path = ROOT / "exemples" / "cfi-mediterranee-streamlit.zip"
        if zip_path.exists():
            st.download_button(
                "📦 Télécharger le projet (zip)",
                data=zip_path.read_bytes(),
                file_name="cfi-mediterranee-streamlit.zip",
                mime="application/zip",
                use_container_width=True,
                key="btn_dl_project_zip",
                help="À uploader sur GitHub pour Streamlit Cloud",
            )
        st.caption("Puis : GitHub → uploading an existing file → Deploy sur share.streamlit.io")

        if st.button("Réinitialiser", key="btn_reset", use_container_width=True):
            st.session_state.pop("demo", None)
            st.session_state.pop("last_files", None)
            st.session_state.pop("last_extract", None)
            st.session_state["form_gen"] = int(st.session_state.get("form_gen") or 0) + 1
            st.rerun()
        if st.session_state.get("last_files"):
            st.divider()
            st.caption("Derniers fichiers générés → dossier **outputs/**")

    st.title("Documents d'apprentissage")
    fcur = current_formation()
    st.caption(
        "Import documents ou saisie manuelle → CERFA · Convention · Mandat  ·  "
        f"Formation : **{fcur.get('label', '')}** "
        f"(RNCP {fcur.get('rncp', '')} · NPEC {fcur.get('npec_annuel', 0):,} €)".replace(",", " ")
    )

    tabs = st.tabs(
        [
            "0 · Import",
            "1 · Employeur",
            "2 · Apprenti",
            "3 · Maître",
            "4 · Contrat & Rémunération",
            "5 · Formation",
            "6 · Générer",
        ]
    )

    # ── 0 Import documents ──────────────────────────────────────────────
    with tabs[0]:
        st.subheader("Téléverser les documents du dossier")
        st.caption(f"Moteur d’import v7 · build {APP_VERSION} · gen {st.session_state.get('form_gen', 0)}")
        st.markdown(
            """
            Dépose **un ou plusieurs** fichiers :
            - **CERFA déjà rempli** (PDF fillable) → lecture exacte des champs
            - **Fiche employeur** / **dossier candidature** / **fiche complémentaire** (PDF ou DOCX)
            - Ou un **CERFA de référence** pour préremplir tout le formulaire

            Tu pourras corriger ensuite dans les onglets 1 à 5 avant de générer.
            """
        )
        uploads = st.file_uploader(
            "PDF ou DOCX",
            type=["pdf", "docx"],
            accept_multiple_files=True,
            key="uploader_docs",
        )
        c_imp1, c_imp2 = st.columns(2)
        with c_imp1:
            do_extract = st.button("Analyser et préremplir", type="primary", use_container_width=True, key="btn_extract")
        with c_imp2:
            if st.button("Utiliser CERFA SOUALAH (test)", use_container_width=True, key="btn_import_soualah"):
                candidates = [
                    ROOT / "modeles" / "CERFA_SOUALAH_Mohammed.pdf",
                    ROOT / "exemples" / "CERFA_SOUALAH_Mohammed.pdf",
                    ROOT / "exemples" / "Fiche_Recapitulative_Contrat_Apprentissage_SOUALAH.pdf",
                    Path("/workspace/attachments/CERFA_SOUALAH_Mohammed.pdf"),
                ]
                test_pdf = next((p for p in candidates if p.exists()), None)
                if test_pdf is not None:
                    parts = [extract_file(test_pdf, "CERFA_SOUALAH_Mohammed.pdf")]
                    merged = merge_extractions(parts)
                    demo = to_form_demo(merged)
                    apply_demo_to_form(demo)
                    st.session_state["last_extract"] = merged
                    st.success("CERFA SOUALAH importé — vérifie les onglets puis génère.")
                    st.rerun()
                else:
                    st.error("Fichier test introuvable (place-le dans modeles/ ou exemples/)")

        if do_extract:
            if not uploads:
                st.warning("Ajoute au moins un fichier.")
            else:
                import tempfile
                parts = []
                with tempfile.TemporaryDirectory() as td:
                    td_path = Path(td)
                    for uf in uploads:
                        dest = td_path / uf.name
                        dest.write_bytes(uf.getvalue())
                        parts.append(extract_file(dest, uf.name))
                merged = merge_extractions(parts)
                demo = to_form_demo(merged)
                apply_demo_to_form(demo)
                st.session_state["last_extract"] = merged
                st.success(f"Import terminé — {len(parts)} fichier(s). Vérifie le récap ci-dessous.")
                st.rerun()

        last = st.session_state.get("last_extract")
        if last:
            st.markdown("#### Données détectées")
            if last.get("_sources"):
                st.caption("Sources : " + " · ".join(last["_sources"]))
            rows = summarize_extraction(last)
            if rows:
                st.dataframe(
                    [{"Champ": a, "Valeur": b} for a, b in rows],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.warning("Peu de champs détectés — complète manuellement les onglets.")
            if last.get("_warnings"):
                for w in last["_warnings"]:
                    st.warning(w)
            missing = []
            present = []
            demo_ss = st.session_state.get("demo") or {}

            def _has(key: str) -> bool:
                v = demo_ss.get(key)
                if v in (None, ""):
                    v = last.get(key)
                return v not in (None, "")

            for lab, key in [
                ("Employeur", "employeur_denomination"),
                ("SIRET", "employeur_siret"),
                ("Apprenti nom", "apprenti_nom"),
                ("NIR", "apprenti_nir"),
                ("Maître", "maitre_nom"),
                ("Début contrat", "d_debut"),
            ]:
                if _has(key):
                    present.append(lab)
                else:
                    missing.append(lab)
            if present:
                st.caption("Détectés : " + ", ".join(present))
            if missing:
                st.info(
                    "À compléter manuellement : "
                    + ", ".join(missing)
                    + " — regarde aussi les onglets 2 à 4 (parfois déjà préremplis)."
                )
            else:
                st.success("Champs principaux présents — passe à l’onglet **6 · Générer** (ou corrige avant).")

    # ── 1 Employeur ─────────────────────────────────────────────────────
    with tabs[1]:
        c1, c2, c3 = st.columns(3)
        with c1:
            emp_denom = st.text_input("Dénomination *", value=str(dget("employeur_denomination", "")), key=fg("emp_denom"))
            emp_siret = st.text_input("SIRET (14 chiffres) *", value=str(dget("employeur_siret", "")), max_chars=17, key=fg("emp_siret"))
            _te = _code_options("type_employeur")
            emp_type = st.selectbox(
                "Type d'employeur",
                _te,
                index=_sel_index(_te, dget("employeur_type", "12"), _te.index("12") if "12" in _te else 0),
                format_func=lambda x: _code_label("type_employeur", x),
                help="Notice AKTO — ne pas confondre avec le type de contrat (11 = 1er contrat).",
                key=fg("emp_type"),
            )
            _es = _code_options("employeur_specifique")
            emp_spec = st.selectbox(
                "Employeur spécifique",
                _es,
                index=_sel_index(_es, dget("employeur_specifique", "0")),
                format_func=lambda x: _code_label("employeur_specifique", x),
                key=fg("emp_spec"),
            )
            emp_rep = st.text_input("Représentant légal (mandat)", value=str(dget("employeur_representant", "")), key=fg("emp_rep"))
        with c2:
            emp_num = st.text_input("N° voie employeur", value=str(dget("employeur_num_voie", "")), key=fg("emp_num"))
            emp_voie = st.text_input("Voie employeur", value=str(dget("employeur_voie", "")), key=fg("emp_voie"))
            emp_cp = st.text_input("Code postal employeur", value=str(dget("employeur_cp", "")), key=fg("emp_cp"))
            emp_ville = st.text_input("Commune employeur", value=str(dget("employeur_commune", "")), key=fg("emp_ville"))
            emp_comp = st.text_input("Complément employeur", value="", key=fg("emp_comp"))
        with c3:
            emp_ape = st.text_input("Code APE", value=str(dget("employeur_ape", "5610C")), key=fg("emp_ape"))
            emp_effectif = st.text_input("Effectif total", value=str(dget("employeur_effectif", "")), key=fg("emp_effectif"))
            emp_idcc = st.text_input(
                "IDCC",
                value=str(dget("employeur_idcc", "")),
                help="1979 = HCR → grille avenant n°35. 1501 = restauration rapide → grille légale SMIC.",
                key=fg("emp_idcc"),
            )
            emp_tel = st.text_input(
                "Téléphone employeur",
                value=str(dget("employeur_tel", "")),
                help="Uniquement le numéro (pas l'email)",
                key=fg("emp_tel"),
            )
            emp_mail = st.text_input(
                "Courriel employeur",
                value=str(dget("employeur_mail", "")),
                help="Uniquement l'email (pas le téléphone)",
                key=fg("emp_mail"),
            )
            _idcc_is_hcr = is_idcc_hcr(emp_idcc)
            use_hcr = st.checkbox(
                "Grille HCR avenant n°35 (majoration)",
                value=_idcc_is_hcr or bool(dget("use_hcr", False)),
                help="Activé auto si IDCC 1979. Pourcentages plus favorables que le Code du travail.",
                key=fg("use_hcr"),
            )
            if _idcc_is_hcr:
                st.caption("IDCC 1979 détecté → rémunération HCR (35/45/59 · 45/55/71 · 55/70/82 · 100%).")

    # ── 2 Apprenti ──────────────────────────────────────────────────────
    with tabs[2]:
        a1, a2, a3 = st.columns(3)
        with a1:
            app_nom = st.text_input("Nom de naissance *", value=str(dget("apprenti_nom", "")), key=fg("app_nom"))
            app_prenom = st.text_input("Prénom *", value=str(dget("apprenti_prenom", "")), key=fg("app_prenom"))
            app_nir = st.text_input(
                "NIR 13 chiffres *",
                value=str(dget("apprenti_nir", "")),
                max_chars=20,
                help="13 chiffres sans la clé (espaces acceptés). Ex : 1 08 08 99 393 758",
                key=fg("app_nir"),
            )
            app_dn = st.date_input(
                "Date de naissance *",
                value=as_date(dget("apprenti_dn", None), date(2008, 1, 1)),
                min_value=date(1970, 1, 1),
                max_value=date.today(),
                key=fg("app_dn"),
            )
            app_sexe = st.radio(
                "Sexe",
                ["M", "F"],
                index=0 if dget("apprenti_sexe", "M") == "M" else 1,
                horizontal=True,
                key=fg("app_sexe"),
            )
        with a2:
            app_dept = st.text_input("Dépt. naissance (99 si étranger)", value=str(dget("apprenti_dept_naissance", "")), key=fg("app_dept"))
            app_ville_n = st.text_input("Commune naissance", value=str(dget("apprenti_commune_naissance", "")), key=fg("app_ville_n"))
            _nat = _code_options("nationalite")
            app_nat = st.selectbox(
                "Nationalité",
                _nat,
                index=_sel_index(_nat, dget("apprenti_nationalite", "1")),
                format_func=lambda x: _code_label("nationalite", x),
                key=fg("app_nat"),
            )
            _reg = _code_options("regime_social")
            app_regime = st.selectbox(
                "Régime social",
                _reg,
                index=_sel_index(_reg, dget("apprenti_regime_social", "2"), _reg.index("2") if "2" in _reg else 0),
                format_func=lambda x: _code_label("regime_social", x),
                key=fg("app_regime"),
            )
            app_rqth = st.checkbox("RQTH", value=False, key=fg("app_rqth"))
        with a3:
            app_num = st.text_input("N° voie apprenti", value=str(dget("apprenti_num_voie", "")), key=fg("app_num"))
            app_voie = st.text_input("Voie apprenti", value=str(dget("apprenti_voie", "")), key=fg("app_voie"))
            app_cp = st.text_input("CP apprenti", value=str(dget("apprenti_cp", "")), key=fg("app_cp"))
            app_ville = st.text_input("Commune apprenti", value=str(dget("apprenti_commune", "")), key=fg("app_ville"))
            app_tel = st.text_input("Tél. apprenti", value=str(dget("apprenti_tel", "")), help="Numéro seul", key=fg("app_tel"))
            app_mail = st.text_input("Mail apprenti", value=str(dget("apprenti_mail", "")), help="Email seul", key=fg("app_mail"))

        st.markdown("**Parcours / diplômes**")
        b1, b2, b3 = st.columns(3)
        with b1:
            _sit = _code_options("situation_avant_contrat")
            app_sit = st.selectbox(
                "Situation avant contrat",
                _sit,
                index=_sel_index(_sit, dget("apprenti_situation_avant", "1")),
                format_func=lambda x: _code_label("situation_avant_contrat", x),
                key=fg("app_sit"),
            )
            _dip = _code_options("diplome_plus_eleve")
            app_dip = st.selectbox(
                "Dernier diplôme / plus élevé",
                _dip,
                index=_sel_index(_dip, dget("apprenti_dernier_diplome", "13")),
                format_func=lambda x: _code_label("diplome_plus_eleve", x),
                key=fg("app_dip"),
            )
        with b2:
            _cl = [""] + _code_options("derniere_classe")
            app_classe = st.selectbox(
                "Dernière classe (code)",
                _cl,
                index=_sel_index(_cl, dget("apprenti_derniere_classe", "") or ""),
                format_func=lambda x: _code_label("derniere_classe", x) if x else "— Non renseigné",
                key=fg("app_classe"),
            )
            app_intitule_dip = st.text_input("Intitulé précis diplôme", value=str(dget("apprenti_intitule_diplome", "")), key=fg("app_intitule_dip"))
        with b3:
            st.markdown("**Représentant légal** (si mineur)")
            rep_nom = st.text_input("Nom prénom rep. légal", value=str(dget("rep_nom", "")), key=fg("rep_nom"))
            rep_num = st.text_input("N° rep. légal", value=str(dget("rep_num_voie", "")), key=fg("rep_num"))
            rep_voie = st.text_input("Voie rep. légal", value=str(dget("rep_voie", "")), key=fg("rep_voie"))
            rep_cp = st.text_input("CP rep. légal", value=str(dget("rep_cp", "")), key=fg("rep_cp"))
            rep_ville = st.text_input("Commune rep. légal", value=str(dget("rep_commune", "")), key=fg("rep_ville"))
            rep_mail = st.text_input("Mail rep. légal", value=str(dget("rep_mail", "")), key=fg("rep_mail"))

    # ── 3 Maître ────────────────────────────────────────────────────────
    with tabs[3]:
        m1, m2 = st.columns(2)
        with m1:
            mai_nom = st.text_input("Nom maître *", value=str(dget("maitre_nom", "")), key=fg("mai_nom"))
            mai_prenom = st.text_input("Prénom maître *", value=str(dget("maitre_prenom", "")), key=fg("mai_prenom"))
            mai_dn = st.date_input(
                "Naissance maître",
                value=as_date(dget("maitre_dn", None), date(1990, 1, 1)),
                min_value=date(1940, 1, 1),
                key=fg("mai_dn"),
            )
            mai_mail = st.text_input("Mail maître", value=str(dget("maitre_mail", "")), key=fg("mai_mail"))
        with m2:
            mai_emploi = st.text_input("Emploi *", value=str(dget("maitre_emploi", "Gérant")), key=fg("mai_emploi"))
            mai_diplome = st.text_input("Diplôme maître *", value=str(dget("maitre_diplome", "")), key=fg("mai_diplome"))
            _mn = [""] + _code_options("niveau_diplome_maitre")
            mai_niveau = st.selectbox(
                "Niveau diplôme maître",
                _mn,
                index=_sel_index(_mn, dget("maitre_niveau_diplome", "") or ""),
                format_func=lambda x: _code_label("niveau_diplome_maitre", x) if x else "—",
                key=fg("mai_niveau"),
            )

    # ── 4 Contrat & Rémunération ────────────────────────────────────────
    with tabs[4]:
        c1, c2, c3 = st.columns(3)
        with c1:
            _tc = _code_options("type_contrat")
            type_contrat = st.selectbox(
                "Type de contrat *",
                _tc,
                index=_sel_index(_tc, dget("contrat_type", "11")),
                format_func=lambda x: _code_label("type_contrat", x),
                key=fg("type_contrat"),
            )
            _dg = _code_options("type_derogation")
            derog = st.selectbox(
                "Dérogation",
                _dg,
                index=_sel_index(_dg, dget("contrat_derogation", "")),
                format_func=lambda x: _code_label("type_derogation", x),
                key=fg("derog"),
            )
            annee_depart = st.selectbox(
                "Année départ rémunération",
                [1, 2, 3],
                help="2 si réduction de durée (ex. CAP en 1 an)",
                key=fg("annee_depart"),
            )
        with c2:
            d_concl = st.date_input("Conclusion *", value=as_date(dget("d_concl", None), date.today()), key=fg("d_concl"))
            d_debut = st.date_input("Début exécution *", value=as_date(dget("d_debut", None), date.today()), key=fg("d_debut"))
            d_fin = st.date_input(
                "Fin contrat *",
                value=as_date(dget("d_fin", None), date.today() + timedelta(days=365)),
                key=fg("d_fin"),
            )
        with c3:
            d_pratique = st.date_input("Début pratique employeur", value=as_date(dget("d_pratique", None), date.today()), key=fg("d_pratique"))
            duree_h = st.number_input("Heures / semaine", 1, 48, 35, key=fg("duree_h"))
            duree_min = st.number_input("Minutes", 0, 59, 0, key=fg("duree_min"))

        st.subheader("Rémunération (calcul auto)")
        smic_val = st.number_input(
            "SMIC mensuel brut (€)",
            min_value=1000.0,
            max_value=3000.0,
            value=float(SMIC["smic"]["mensuel_brut"]),
            step=0.01,
            key=fg("smic_val"),
        )

        grille = None
        if d_fin < d_debut:
            st.error("La date de fin de contrat doit être postérieure au début d'exécution.")
        else:
            try:
                grille = calculer_remuneration(
                    date_naissance=as_date(app_dn),
                    date_debut=as_date(d_debut),
                    date_fin=as_date(d_fin),
                    use_hcr=bool(use_hcr) or is_idcc_hcr(emp_idcc),
                    idcc=emp_idcc,
                    annee_depart=annee_depart,
                    smic_override=smic_val,
                )
            except Exception as e:
                st.error(f"Erreur calcul rémunération : {e}")
                grille = None
            if grille and grille.periodes:
                m1, m2, m3 = st.columns(3)
                m1.metric("Salaire brut à l'embauche", f"{grille.salaire_embauche:.2f} €")
                m2.metric("1ʳᵉ période", f"{grille.periodes[0].pourcentage} % {grille.periodes[0].base}")
                m3.metric("Grille", "HCR 1979" if grille.grille == "hcr" else "Légal SMIC")
                st.dataframe(
                    [
                        {
                            "Année": p.annee_execution,
                            "Du": p.debut.strftime("%d/%m/%Y"),
                            "Au": p.fin.strftime("%d/%m/%Y"),
                            "Âge": p.age,
                            "%": p.pourcentage,
                            "Base": p.base,
                            "Montant": f"{p.montant:.2f} €",
                        }
                        for p in grille.periodes
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
                if grille.grille == "legal":
                    st.caption(
                        "Grille **légale** (27/43/53 · 39/51/61 · 55/67/78). "
                        "Changement d'âge (18/21/26) : effet au **1er du mois suivant**. "
                        "IDCC ≠ 1979 → pas de majoration HCR (35/45…)."
                    )
                else:
                    st.caption(
                        "Grille **HCR avenant n°35** (IDCC 1979) : 35/45/59 · 45/55/71 · 55/70/82 · 100%. "
                        "Plus favorable que le légal."
                    )
            elif grille is not None:
                st.warning("Aucune période calculée — vérifie les dates.")

    # ── 5 Formation ─────────────────────────────────────────────────────
    with tabs[5]:
        cfa = CFI["cfa"]
        st.success(f"**{cfa['nom']}** · UAI {cfa['uai']} · SIRET {cfa['siret']} · {cfa['adresse_ligne']}")
        f1, f2 = st.columns(2)
        with f1:
            # Sélecteur aussi dans l'onglet (synchro sidebar)
            opts = formation_options()
            labels = [lab for _, lab in opts]
            keys = [k for k, _ in opts]
            cur = st.session_state.get("formation_key") or DEFAULT_FORM_KEY
            try:
                idx = keys.index(cur)
            except ValueError:
                idx = 0
            choice_tab = st.selectbox(
                "Formation préparée *",
                options=labels,
                index=idx,
                key=fg("formation_select_tab"),
            )
            sel_key = keys[labels.index(choice_tab)]
            if sel_key != st.session_state.get("formation_key"):
                st.session_state["formation_key"] = sel_key
                f = FORMS[sel_key]
                demo = dict(st.session_state.get("demo") or {})
                demo.update({
                    "diplome_intitule": f.get("intitule", ""),
                    "diplome_rncp": f.get("rncp", ""),
                    "diplome_code": f.get("code_diplome", ""),
                    "diplome_code_type": f.get("code_type", ""),
                    "formation_heures": f.get("heures") or 420,
                    "npec_annuel": float(f.get("npec_annuel") or 0),
                    "opco": f.get("opco") or "AKTO",
                })
                apply_demo_to_form(demo)
                st.rerun()
            fdef = current_formation()
            dip_intitule = st.text_input(
                "Intitulé diplôme *",
                value=str(dget("diplome_intitule", fdef.get("intitule", ""))),
                key=fg("dip_intitule"),
            )
            dip_rncp = st.text_input(
                "RNCP *",
                value=str(dget("diplome_rncp", fdef.get("rncp", ""))),
                key=fg("dip_rncp"),
            )
            dip_code = st.text_input(
                "Code diplôme *",
                value=str(dget("diplome_code", fdef.get("code_diplome", ""))),
                key=fg("dip_code"),
            )
            _ct = _code_options("code_type_diplome")
            dip_type = st.selectbox(
                "Code type diplôme (CERFA)",
                _ct,
                index=_sel_index(_ct, dget("diplome_code_type", fdef.get("code_type", "38"))),
                format_func=lambda x: _code_label("code_type_diplome", x),
                key=fg("dip_type"),
            )
        with f2:
            form_heures = st.number_input(
                "Heures formation",
                0,
                5000,
                int(dget("formation_heures", fdef.get("heures") or 420) or 420),
                key=fg("form_heures"),
            )
            form_distance = st.number_input("Dont à distance", 0, 5000, 0, key=fg("form_distance"))
            d_cfa = st.date_input("Début formation CFA *", value=as_date(dget("d_cfa", None), date.today()), key=fg("d_cfa"))
            d_exam = st.date_input(
                "Fin examens *",
                value=as_date(dget("d_exam", None), date.today() + timedelta(days=360)),
                key=fg("d_exam"),
            )
            npec = st.number_input(
                "NPEC annuel (€)",
                min_value=0.0,
                max_value=50000.0,
                value=float(dget("npec_annuel", fdef.get("npec_annuel") or 8094) or 8094),
                step=1.0,
                key=fg("npec"),
                help="Valeur confirmée CFI — prorata auto = (NPEC/365)×jours de contrat",
            )
            opco = st.text_input(
                "OPCO",
                value=str(dget("opco", fdef.get("opco", "AKTO"))),
                key=fg("opco"),
            )
            if fdef.get("echeance_rncp"):
                st.caption(f"Échéance RNCP : {fdef['echeance_rncp']} · Niveau {fdef.get('niveau', '')}")

    # ── 6 Générer ───────────────────────────────────────────────────────
    with tabs[6]:
        st.subheader("Récapitulatif")
        errors = []
        siret_clean = emp_siret.replace(" ", "")
        if not emp_denom:
            errors.append("Employeur")
        if len(siret_clean) != 14:
            errors.append("SIRET 14 chiffres")
        if not app_nom or not app_prenom:
            errors.append("Apprenti")
        if len(re.sub(r"\D", "", app_nir or "")) != 13:
            errors.append("NIR 13 chiffres (sans clé)")
        if not mai_nom:
            errors.append("Maître")
        if not dip_intitule:
            errors.append("Diplôme")
        if d_fin < d_debut:
            errors.append("Dates contrat")

        st.markdown(f"**Employeur** — {emp_denom} · {siret_clean} · type emp. {emp_type} · IDCC {emp_idcc}")
        st.markdown(f"**Apprenti** — {app_prenom} {app_nom} · {app_dn.strftime('%d/%m/%Y')} · NIR {app_nir}")
        st.markdown(f"**Maître** — {mai_prenom} {mai_nom} · {mai_emploi}")
        st.markdown(f"**Contrat** — type **{type_contrat}** · {d_debut.strftime('%d/%m/%Y')} → {d_fin.strftime('%d/%m/%Y')}")
        if grille and grille.periodes:
            st.markdown(
                f"**Rémunération** — **{grille.salaire_embauche:.2f} €** · "
                f"{grille.periodes[0].pourcentage}% {grille.periodes[0].base}"
            )
        st.markdown(f"**Formation** — {dip_intitule} · RNCP {dip_rncp} · {form_heures} h · NPEC {npec:.0f} € · {opco}")

        if errors:
            st.error("Manquant : " + " · ".join(errors))
        else:
            st.success("Prêt — type contrat 11 et grille rémunération vérifiés.")

        gen = st.button(
            "Générer les 3 documents",
            type="primary",
            disabled=bool(errors) or grille is None,
            use_container_width=True,
            key="btn_gen",
        )

        if gen and grille is not None:
            dates = data_from_dates(
                date_naissance=app_dn,
                date_conclusion=d_concl,
                date_debut=d_debut,
                date_fin=d_fin,
                date_debut_cfa=d_cfa,
                date_fin_examens=d_exam,
                date_pratique=d_pratique,
                maitre_naissance=mai_dn,
            )
            data = {
                **dates,
                "employeur_denomination": emp_denom.upper(),
                "employeur_siret": siret_clean,
                "employeur_type": emp_type,
                "employeur_specifique": emp_spec,
                "employeur_num_voie": emp_num,
                "employeur_voie": emp_voie,
                "employeur_complement": emp_comp,
                "employeur_cp": emp_cp,
                "employeur_commune": emp_ville,
                "employeur_ape": emp_ape,
                "employeur_effectif": emp_effectif,
                "employeur_tel": emp_tel,
                "employeur_mail": emp_mail,
                "employeur_idcc": emp_idcc,
                "employeur_adresse": f"{emp_num} {emp_voie}, {emp_cp} {emp_ville}".strip(", "),
                "employeur_representant": emp_rep,
                "apprenti_nom": app_nom.upper(),
                "apprenti_prenom": app_prenom,
                "apprenti_nir": re.sub(r"\D", "", app_nir)[:13],
                "apprenti_sexe": app_sexe,
                "apprenti_dn": app_dn,
                "apprenti_dept_naissance": app_dept,
                "apprenti_commune_naissance": app_ville_n,
                "apprenti_nationalite": app_nat,
                "apprenti_regime_social": app_regime,
                "apprenti_num_voie": app_num,
                "apprenti_voie": app_voie,
                "apprenti_cp": app_cp,
                "apprenti_commune": app_ville,
                "apprenti_tel": app_tel,
                "apprenti_mail": app_mail,
                "apprenti_situation_avant": app_sit,
                "apprenti_dernier_diplome": app_dip,
                "apprenti_diplome_eleve": app_dip,
                "apprenti_derniere_classe": app_classe,
                "apprenti_intitule_diplome": app_intitule_dip,
                "apprenti_rqth": app_rqth,
                "apprenti_nom_complet": f"{app_prenom} {app_nom.upper()}",
                "rep_nom": rep_nom,
                "rep_num_voie": rep_num,
                "rep_voie": rep_voie,
                "rep_cp": rep_cp,
                "rep_commune": rep_ville,
                "rep_mail": rep_mail,
                "maitre_nom": mai_nom.upper(),
                "maitre_prenom": mai_prenom,
                "maitre_mail": mai_mail,
                "maitre_emploi": mai_emploi,
                "maitre_diplome": mai_diplome,
                "maitre_niveau_diplome": mai_niveau,
                "contrat_type": type_contrat,
                "contrat_derogation": derog,
                "contrat_duree_h": str(duree_h),
                "contrat_duree_min": f"{int(duree_min):02d}",
                "machines_dangereuses": False,
                "diplome_intitule": dip_intitule,
                "diplome_rncp": dip_rncp,
                "diplome_code": dip_code,
                "diplome_code_type": dip_type,
                "formation_heures": form_heures,
                "formation_heures_distance": form_distance,
                "formation_debut": d_cfa,
                "formation_fin": d_exam,
                "contrat_debut": d_debut,
                "contrat_fin": d_fin,
                "npec_annuel": npec,
                "opco": opco,
                "date_signature": d_concl.strftime("%d/%m/%Y"),
                "fait_a": "Marseille",
            }

            slug = f"{app_nom.upper()}_{app_prenom}".replace(" ", "_")
            out_dir = GENERATED_DIR / slug
            out_dir.mkdir(parents=True, exist_ok=True)
            OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

            try:
                cerfa_path = generate_cerfa(data, grille, out_dir / f"CERFA_{slug}.pdf")
                conv_path = generate_convention(data, out_dir / f"CONVENTION_{slug}.docx")
                mandat_path = generate_mandat(data, out_dir / f"MANDAT_{slug}.docx")

                # Copies accessibles dans l'explorateur de fichiers Grok
                pub = {
                    "cerfa": OUTPUTS_DIR / cerfa_path.name,
                    "convention": OUTPUTS_DIR / conv_path.name,
                    "mandat": OUTPUTS_DIR / mandat_path.name,
                }
                shutil.copy2(cerfa_path, pub["cerfa"])
                shutil.copy2(conv_path, pub["convention"])
                shutil.copy2(mandat_path, pub["mandat"])

                # Aperçu page 2
                import fitz

                doc = fitz.open(cerfa_path)
                preview_path = None
                if len(doc) > 1:
                    pix = doc[1].get_pixmap(matrix=fitz.Matrix(1.35, 1.35))
                    preview_path = out_dir / "preview_page2.png"
                    pix.save(preview_path)
                    shutil.copy2(preview_path, OUTPUTS_DIR / f"APERCU_CERFA_p2_{slug}.png")
                doc.close()

                st.session_state["last_files"] = {
                    "cerfa": str(pub["cerfa"]),
                    "convention": str(pub["convention"]),
                    "mandat": str(pub["mandat"]),
                    "preview": str(preview_path) if preview_path else "",
                    "slug": slug,
                }
                st.success(f"Documents générés et copiés dans **outputs/** ({slug})")
            except Exception as e:
                st.exception(e)

        # Affiche toujours les derniers fichiers (persiste après interaction)
        last = st.session_state.get("last_files")
        if last:
            render_downloads(last)
            prev = last.get("preview") or ""
            if prev and Path(prev).exists():
                st.image(prev, caption="CERFA page 2 — Contrat & Rémunération", use_container_width=True)
            st.caption(
                "Fichiers aussi disponibles dans le panneau **Fichiers** → dossier **outputs** "
                f"({Path(last['cerfa']).name}, …)"
            )


if __name__ == "__main__":
    main()
