#!/usr/bin/env python3
"""CFI Méditerranée — Documents d'apprentissage (multi-formations cuisine)."""

from __future__ import annotations

import re
import io
import zipfile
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

APP_VERSION = "2026-08-31-v10"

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


def _formation_lists() -> tuple[list[str], list[str]]:
    opts = formation_options()
    return [lab for _, lab in opts], [k for k, _ in opts]


def apply_formation_fields(key: str) -> None:
    """Met à jour UNIQUEMENT la rubrique Formation (RNCP, codes, NPEC, heures)."""
    if key not in FORMS:
        return
    f = FORMS[key]
    st.session_state["formation_key"] = key
    demo = dict(st.session_state.get("demo") or {})
    demo["formation_key"] = key
    demo["diplome_intitule"] = f.get("intitule") or ""
    demo["diplome_rncp"] = str(f.get("rncp") or "")
    demo["diplome_code"] = str(f.get("code_diplome") or "")
    demo["diplome_code_type"] = str(f.get("code_type") or "")
    demo["formation_heures"] = int(f.get("heures") or 420)
    demo["npec_annuel"] = float(f.get("npec_annuel") or 0)
    st.session_state["demo"] = demo
    g = int(st.session_state.get("form_gen") or 0)
    st.session_state[f"dip_intitule_{g}"] = demo["diplome_intitule"]
    st.session_state[f"dip_rncp_{g}"] = demo["diplome_rncp"]
    st.session_state[f"dip_code_{g}"] = demo["diplome_code"]
    st.session_state[f"dip_type_{g}"] = demo["diplome_code_type"]
    st.session_state[f"form_heures_{g}"] = demo["formation_heures"]
    st.session_state[f"npec_{g}"] = demo["npec_annuel"]
    labels, keys = _formation_lists()
    if key in keys:
        lab = labels[keys.index(key)]
        st.session_state["formation_select_sidebar"] = lab
        st.session_state[f"formation_select_tab_{g}"] = lab


def _on_formation_sidebar() -> None:
    labels, keys = _formation_lists()
    choice = st.session_state.get("formation_select_sidebar")
    if choice in labels:
        apply_formation_fields(keys[labels.index(choice)])


def _on_formation_tab() -> None:
    labels, keys = _formation_lists()
    choice = st.session_state.get(fg("formation_select_tab"))
    if choice in labels:
        apply_formation_fields(keys[labels.index(choice)])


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
        if k in extra_keys or str(k).startswith("formation_select"):
            del st.session_state[k]
            continue
        if k in WIDGET_KEYS.values() or any(k.startswith(f"{base}_") and k[len(base)+1:].isdigit() for base in WIDGET_KEYS.values()):
            del st.session_state[k]


def fg(base: str) -> str:
    """Clé widget unique par génération de formulaire (import = remount)."""
    return f"{base}_{st.session_state.get('form_gen', 0)}"


def _seed(base: str, value, options=None) -> str:
    """Initialise session_state une seule fois — les saisies manuelles ne sont plus écrasées."""
    k = fg(base)
    cur = st.session_state.get(k, _MISSING)
    if cur is _MISSING:
        st.session_state[k] = value
    elif options is not None and cur not in options:
        st.session_state[k] = value if value in options else (options[0] if options else value)
    return k


_MISSING = object()


def tw(label: str, base: str, demo_key: str | None = None, default: str = "", **kw):
    raw = dget(demo_key, default) if demo_key else default
    if raw is None:
        raw = default
    if not isinstance(raw, str):
        raw = str(raw)
    return st.text_input(label, key=_seed(base, raw), **kw)


def sw(label: str, base: str, options: list, demo_key: str | None = None, default: str = "", format_func=None, **kw):
    options = list(options or [])
    raw = dget(demo_key, default) if demo_key else default
    if options and isinstance(options[0], int):
        try:
            raw = int(raw)
        except (TypeError, ValueError):
            raw = default if default in options else options[0]
    else:
        raw = "" if raw is None else str(raw)
        if raw not in options:
            raw = default if default in options else (options[0] if options else "")
    if raw not in options and options:
        raw = options[0]

    def _fmt(x):
        if format_func:
            try:
                out = format_func(x)
            except Exception:
                out = x
            return "" if out is None else str(out)
        return str(x) if x != "" else "—"

    return st.selectbox(
        label,
        options,
        key=_seed(base, raw, options),
        format_func=_fmt,
        **kw,
    )


def dw(label: str, base: str, demo_key: str | None = None, default: date | None = None, **kw):
    raw = as_date(dget(demo_key, None) if demo_key else None, default or date.today())
    return st.date_input(label, key=_seed(base, raw), **kw)


def nw(label: str, base: str, default, min_value=None, max_value=None, step=None, **kw):
    k = _seed(base, default)
    args = {"key": k}
    if min_value is not None:
        args["min_value"] = min_value
    if max_value is not None:
        args["max_value"] = max_value
    if step is not None:
        args["step"] = step
    args.update(kw)
    return st.number_input(label, **args)


_EU_NAISSANCE = (
    "allemagne", "belgique", "espagne", "italie", "portugal", "pays-bas", "hollande",
    "luxembourg", "pologne", "roumanie", "grèce", "grece", "autriche", "suède", "suede",
    "danemark", "finlande", "irlande", "tchéquie", "tchequie", "hongrie", "slovaquie",
    "slovénie", "slovenie", "croatie", "bulgarie", "estonie", "lettonie", "lituanie",
    "malte", "chypre", "union européenne", "union europeenne",
)


def infer_nationalite(dept: str, commune: str = "") -> str:
    """Notice CERFA : 1 Française, 2 UE, 3 hors UE — d'après le département de naissance."""
    d = (dept or "").strip().upper().replace(" ", "")
    digits = re.sub(r"\D", "", d)
    blob = (commune or "").lower()
    if digits == "99" or d == "99":
        if any(h in blob for h in _EU_NAISSANCE):
            return "2"
        return "3"
    if d in ("2A", "2B") or (digits and 1 <= int(digits) <= 976):
        return "1"
    return "1"


def _on_naissance_change() -> None:
    dept = str(st.session_state.get(fg("app_dept"), "") or "")
    commune = str(st.session_state.get(fg("app_ville_n"), "") or "")
    st.session_state[fg("app_nat")] = infer_nationalite(dept, commune)



def _mime(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        return "application/pdf"
    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _pack_zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for key in ("cerfa", "convention", "mandat"):
            path = Path(files.get(key) or "")
            if path.exists() and path.is_file():
                zf.write(path, path.name)
    return buf.getvalue()


def render_downloads(files: dict[str, str]) -> None:
    """Boutons Streamlit uniquement — les data-URI sont bloqués dans l’iframe."""
    slug = files.get("slug") or "documents"
    st.markdown("### Télécharger les documents")
    zip_bytes = _pack_zip(files)
    if zip_bytes:
        zip_name = f"CFI_{slug}.zip"
        zip_path = OUTPUTS_DIR / zip_name
        try:
            zip_path.write_bytes(zip_bytes)
        except Exception:
            pass
        st.download_button(
            label="⬇ Télécharger les 3 fichiers (ZIP)",
            data=zip_bytes,
            file_name=zip_name,
            mime="application/zip",
            type="primary",
            use_container_width=True,
            key=f"dl_zip_{slug}",
        )
    cols = st.columns(3)
    labels = [
        ("cerfa", "CERFA (PDF)", "application/pdf"),
        ("convention", "Convention (Word)", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("mandat", "Mandat (Word)", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ]
    for col, (key, label, mime) in zip(cols, labels):
        path = Path(files.get(key) or "")
        with col:
            if not path.exists():
                st.warning(f"{label} manquant")
                continue
            st.download_button(
                label=f"⬇ {label}",
                data=path.read_bytes(),
                file_name=path.name,
                mime=mime,
                use_container_width=True,
                key=f"dl_{key}_{path.name}",
            )
            st.caption(path.name)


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
        # Sélecteur formation (sidebar) — n'écrase que RNCP / codes / NPEC
        labels, keys = _formation_lists()
        if "formation_key" not in st.session_state or st.session_state["formation_key"] not in keys:
            st.session_state["formation_key"] = DEFAULT_FORM_KEY
        cur = st.session_state["formation_key"]
        lab = labels[keys.index(cur)] if cur in keys else labels[0]
        if st.session_state.get("formation_select_sidebar") != lab:
            st.session_state["formation_select_sidebar"] = lab
        st.selectbox(
            "Formation / diplôme",
            options=labels,
            key="formation_select_sidebar",
            on_change=_on_formation_sidebar,
            help="Met à jour uniquement l’onglet Formation : RNCP, code diplôme, type CERFA, NPEC.",
        )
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
        st.caption(f"Moteur d’import v9 · build {APP_VERSION} · gen {st.session_state.get('form_gen', 0)}")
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
            emp_denom = tw("Dénomination *", "emp_denom", "employeur_denomination")
            emp_siret = tw("SIRET (14 chiffres) *", "emp_siret", "employeur_siret")
            _te = _code_options("type_employeur")
            emp_type = sw(
                "Type d'employeur",
                "emp_type",
                _te,
                "employeur_type",
                "12",
                format_func=lambda x: _code_label("type_employeur", x),
                help="Notice AKTO — ne pas confondre avec le type de contrat (11 = 1er contrat).",
            )
            _es = _code_options("employeur_specifique")
            emp_spec = sw(
                "Employeur spécifique",
                "emp_spec",
                _es,
                "employeur_specifique",
                "0",
                format_func=lambda x: _code_label("employeur_specifique", x),
            )
            emp_rep = tw("Représentant légal (mandat)", "emp_rep", "employeur_representant")
        with c2:
            emp_num = tw("N° voie employeur", "emp_num", "employeur_num_voie")
            emp_voie = tw("Voie employeur", "emp_voie", "employeur_voie")
            emp_cp = tw("Code postal employeur", "emp_cp", "employeur_cp")
            emp_ville = tw("Commune employeur", "emp_ville", "employeur_commune")
            emp_comp = tw("Complément employeur", "emp_comp", None, "")
        with c3:
            emp_ape = tw("Code APE", "emp_ape", "employeur_ape", "5610C")
            emp_effectif = tw("Effectif total", "emp_effectif", "employeur_effectif")
            emp_idcc = tw(
                "IDCC",
                "emp_idcc",
                "employeur_idcc",
                help="1979 = HCR → grille avenant n°35. 1501 = restauration rapide → grille légale SMIC.",
            )
            emp_tel = tw("Téléphone employeur", "emp_tel", "employeur_tel", help="Uniquement le numéro (pas l'email)")
            emp_mail = tw("Courriel employeur", "emp_mail", "employeur_mail", help="Uniquement l'email (pas le téléphone)")
            _idcc_is_hcr = is_idcc_hcr(emp_idcc)
            use_hcr = st.checkbox(
                "Grille HCR avenant n°35 (majoration)",
                key=_seed("use_hcr", _idcc_is_hcr or bool(dget("use_hcr", False))),
                help="Activé auto si IDCC 1979. Pourcentages plus favorables que le Code du travail.",
            )
            if _idcc_is_hcr:
                st.caption("IDCC 1979 détecté → rémunération HCR (35/45/59 · 45/55/71 · 55/70/82 · 100%).")

    # ── 2 Apprenti ──────────────────────────────────────────────────────
    with tabs[2]:
        a1, a2, a3 = st.columns(3)
        with a1:
            app_nom = tw("Nom de naissance *", "app_nom", "apprenti_nom")
            app_prenom = tw("Prénom *", "app_prenom", "apprenti_prenom")
            app_nir = tw(
                "NIR 13 chiffres *",
                "app_nir",
                "apprenti_nir",
                help="13 chiffres sans la clé (espaces acceptés). Ex : 1 08 08 99 393 758",
            )
            app_dn = dw(
                "Date de naissance *",
                "app_dn",
                "apprenti_dn",
                date(2008, 1, 1),
                min_value=date(1970, 1, 1),
                max_value=date.today(),
            )
            app_sexe = st.radio(
                "Sexe",
                ["M", "F"],
                horizontal=True,
                key=_seed("app_sexe", "M" if dget("apprenti_sexe", "M") == "M" else "F"),
            )
        with a2:
            app_dept = tw(
                "Dépt. naissance (99 si étranger)",
                "app_dept",
                "apprenti_dept_naissance",
                on_change=_on_naissance_change,
            )
            app_ville_n = tw(
                "Commune naissance",
                "app_ville_n",
                "apprenti_commune_naissance",
                on_change=_on_naissance_change,
            )
            _nat = _code_options("nationalite")
            _nat_default = str(dget("apprenti_nationalite") or "") or infer_nationalite(
                str(dget("apprenti_dept_naissance", "")),
                str(dget("apprenti_commune_naissance", "")),
            )
            app_nat = sw(
                "Nationalité (1 FR · 2 UE · 3 hors UE)",
                "app_nat",
                _nat,
                "apprenti_nationalite",
                _nat_default if _nat_default in _nat else "1",
                format_func=lambda x: _code_label("nationalite", x),
                help="Calculé d'après le département : France (01–95, 2A/2B, 97x) → 1 ; 99 + pays UE → 2 ; 99 autre → 3. Modifiable.",
            )
            _inf = infer_nationalite(app_dept, app_ville_n)
            st.caption(f"D’après le dépt. **{app_dept or '—'}** → code proposé **{_inf}** ({_code_label('nationalite', _inf)}).")
            _reg = _code_options("regime_social")
            app_regime = sw(
                "Régime social",
                "app_regime",
                _reg,
                "apprenti_regime_social",
                "2",
                format_func=lambda x: _code_label("regime_social", x),
            )
            app_rqth = st.checkbox("RQTH", key=_seed("app_rqth", bool(dget("apprenti_rqth", False))))
        with a3:
            app_num = tw("N° voie apprenti", "app_num", "apprenti_num_voie")
            app_voie = tw("Voie apprenti", "app_voie", "apprenti_voie")
            app_cp = tw("CP apprenti", "app_cp", "apprenti_cp")
            app_ville = tw("Commune apprenti", "app_ville", "apprenti_commune")
            app_tel = tw("Tél. apprenti", "app_tel", "apprenti_tel", help="Numéro seul")
            app_mail = tw("Mail apprenti", "app_mail", "apprenti_mail", help="Email seul")

        st.markdown("**Parcours / diplômes**")
        b1, b2, b3 = st.columns(3)
        with b1:
            _sit = _code_options("situation_avant_contrat")
            app_sit = sw(
                "Situation avant contrat",
                "app_sit",
                _sit,
                "apprenti_situation_avant",
                "1",
                format_func=lambda x: _code_label("situation_avant_contrat", x),
            )
            _dip = _code_options("diplome_plus_eleve")
            app_dip = sw(
                "Dernier diplôme / plus élevé",
                "app_dip",
                _dip,
                "apprenti_dernier_diplome",
                "13",
                format_func=lambda x: _code_label("diplome_plus_eleve", x),
            )
        with b2:
            _cl = [""] + _code_options("derniere_classe")
            app_classe = sw(
                "Dernière classe (code)",
                "app_classe",
                _cl,
                "apprenti_derniere_classe",
                "",
                format_func=lambda x: _code_label("derniere_classe", x) if x else "— Non renseigné",
            )
            app_intitule_dip = tw("Intitulé précis diplôme", "app_intitule_dip", "apprenti_intitule_diplome")
        with b3:
            st.markdown("**Représentant légal** (si mineur)")
            rep_nom = tw("Nom prénom rep. légal", "rep_nom", "rep_nom")
            rep_num = tw("N° rep. légal", "rep_num", "rep_num_voie")
            rep_voie = tw("Voie rep. légal", "rep_voie", "rep_voie")
            rep_cp = tw("CP rep. légal", "rep_cp", "rep_cp")
            rep_ville = tw("Commune rep. légal", "rep_ville", "rep_commune")
            rep_mail = tw("Mail rep. légal", "rep_mail", "rep_mail")

    # ── 3 Maître ────────────────────────────────────────────────────────
    with tabs[3]:
        m1, m2 = st.columns(2)
        with m1:
            mai_nom = tw("Nom maître *", "mai_nom", "maitre_nom")
            mai_prenom = tw("Prénom maître *", "mai_prenom", "maitre_prenom")
            mai_dn = dw(
                "Naissance maître",
                "mai_dn",
                "maitre_dn",
                date(1990, 1, 1),
                min_value=date(1940, 1, 1),
            )
            mai_mail = tw("Mail maître", "mai_mail", "maitre_mail")
        with m2:
            mai_emploi = tw("Emploi *", "mai_emploi", "maitre_emploi")
            mai_diplome = tw("Diplôme maître *", "mai_diplome", "maitre_diplome")
            _mn = [""] + _code_options("niveau_diplome_maitre")
            mai_niveau = sw(
                "Niveau diplôme maître",
                "mai_niveau",
                _mn,
                "maitre_niveau_diplome",
                "",
                format_func=lambda x: _code_label("niveau_diplome_maitre", x) if x else "—",
            )

    # ── 4 Contrat & Rémunération ────────────────────────────────────────
    with tabs[4]:
        c1, c2, c3 = st.columns(3)
        with c1:
            _tc = _code_options("type_contrat")
            type_contrat = sw(
                "Type de contrat *",
                "type_contrat",
                _tc,
                "contrat_type",
                "11",
                format_func=lambda x: _code_label("type_contrat", x),
            )
            _dg = _code_options("type_derogation")
            derog = sw(
                "Dérogation",
                "derog",
                _dg,
                "contrat_derogation",
                "",
                format_func=lambda x: _code_label("type_derogation", x),
            )
            annee_depart = int(
                sw(
                    "Année départ rémunération",
                    "annee_depart",
                    ["1", "2", "3"],
                    None,
                    "1",
                    format_func=lambda x: f"{x}ᵉ année",
                    help="2 si réduction de durée (ex. CAP en 1 an)",
                )
            )
        with c2:
            d_concl = dw("Conclusion *", "d_concl", "d_concl", date.today())
            d_debut = dw("Début exécution *", "d_debut", "d_debut", date.today())
            d_fin = dw("Fin contrat *", "d_fin", "d_fin", date.today() + timedelta(days=365))
        with c3:
            d_pratique = dw("Début pratique employeur", "d_pratique", "d_pratique", date.today())
            duree_h = nw("Heures / semaine", "duree_h", 35, min_value=1, max_value=48)
            duree_min = nw("Minutes", "duree_min", 0, min_value=0, max_value=59)

        st.subheader("Rémunération (calcul auto)")
        smic_val = nw(
            "SMIC mensuel brut (€)",
            "smic_val",
            float(SMIC["smic"]["mensuel_brut"]),
            min_value=1000.0,
            max_value=3000.0,
            step=0.01,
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
                    annee_depart=int(annee_depart or 1),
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
            labels, keys = _formation_lists()
            cur = st.session_state.get("formation_key") or DEFAULT_FORM_KEY
            cur_lab = labels[keys.index(cur)] if cur in keys else (labels[0] if labels else "")
            tab_key = fg("formation_select_tab")
            if st.session_state.get(tab_key) != cur_lab:
                st.session_state[tab_key] = cur_lab
            st.selectbox(
                "Formation préparée *",
                options=labels,
                key=tab_key,
                on_change=_on_formation_tab,
                help="Change uniquement intitulé, RNCP, code diplôme, type CERFA, heures et NPEC.",
            )
            fdef = current_formation()
            st.info(
                f"**{fdef.get('label', '')}** · type CERFA **{fdef.get('code_type', '')}** · "
                f"code **{fdef.get('code_diplome', '')}** · RNCP **{fdef.get('rncp', '')}** · "
                f"NPEC **{fdef.get('npec_annuel', 0):.0f} €**"
            )
            dip_intitule = tw("Intitulé diplôme *", "dip_intitule", "diplome_intitule", fdef.get("intitule", ""))
            dip_rncp = tw("RNCP *", "dip_rncp", "diplome_rncp", fdef.get("rncp", ""))
            dip_code = tw("Code diplôme *", "dip_code", "diplome_code", fdef.get("code_diplome", ""))
            _ct = _code_options("code_type_diplome")
            dip_type = sw(
                "Code type diplôme (CERFA)",
                "dip_type",
                _ct,
                "diplome_code_type",
                fdef.get("code_type", "38"),
                format_func=lambda x: _code_label("code_type_diplome", x),
            )
        with f2:
            form_heures = nw(
                "Heures formation",
                "form_heures",
                int(dget("formation_heures", fdef.get("heures") or 420) or 420),
                min_value=0,
                max_value=5000,
            )
            form_distance = nw("Dont à distance", "form_distance", 0, min_value=0, max_value=5000)
            d_cfa = dw("Début formation CFA *", "d_cfa", "d_cfa", date.today())
            d_exam = dw("Fin examens *", "d_exam", "d_exam", date.today() + timedelta(days=360))
            npec = nw(
                "NPEC annuel (€)",
                "npec",
                float(dget("npec_annuel", fdef.get("npec_annuel") or 8094) or 8094),
                min_value=0.0,
                max_value=50000.0,
                step=1.0,
                help="Valeur confirmée CFI — prorata auto = (NPEC/365)×jours de contrat",
            )
            opco = tw("OPCO", "opco", "opco", fdef.get("opco", "AKTO"))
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
            st.warning("À compléter : " + " · ".join(errors) + " — tu peux quand même générer après correction.")
        else:
            st.success("Prêt à générer CERFA, convention et mandat.")

        bloquant = (not emp_denom) or (not app_nom) or (not app_prenom) or (d_fin < d_debut)
        gen = st.button(
            "Générer les 3 documents",
            type="primary",
            disabled=bloquant,
            use_container_width=True,
            key="btn_gen",
        )

        if gen:
            if grille is None:
                st.error("Rémunération non calculée — vérifie les dates (onglet 4).")
            else:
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
                    "apprenti_dept_naissance": (re.sub(r"\D", "", str(app_dept or ""))[-2:] or str(app_dept or "")),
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
                    "maitre_nom": (mai_nom or "").upper(),
                    "maitre_prenom": mai_prenom,
                    "maitre_mail": mai_mail,
                    "maitre_emploi": mai_emploi,
                    "maitre_diplome": mai_diplome,
                    "maitre_niveau_diplome": mai_niveau,
                    "contrat_type": type_contrat,
                    "contrat_derogation": derog,
                    "contrat_duree_h": str(int(duree_h)),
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

                    pub = {
                        "cerfa": OUTPUTS_DIR / cerfa_path.name,
                        "convention": OUTPUTS_DIR / conv_path.name,
                        "mandat": OUTPUTS_DIR / mandat_path.name,
                    }
                    shutil.copy2(cerfa_path, pub["cerfa"])
                    shutil.copy2(conv_path, pub["convention"])
                    shutil.copy2(mandat_path, pub["mandat"])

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
                    st.success(f"Documents générés ({slug})")
                    st.rerun()
                except Exception as e:
                    st.exception(e)

        last = st.session_state.get("last_files")
        if last:
            render_downloads(last)
            prev = last.get("preview") or ""
            if prev and Path(prev).exists():
                st.image(prev, caption="CERFA page 2 — Contrat & Rémunération", use_container_width=True)



if __name__ == "__main__":
    main()
