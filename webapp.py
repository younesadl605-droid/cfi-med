#!/usr/bin/env python3
"""CFI Méditerranée — site web (plus de Streamlit)."""
from __future__ import annotations

import base64
import logging
import os
import secrets
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.controles import controler
from app.cout import simuler_cout
from app.extract import extract_file, merge_extractions, summarize_extraction, to_form_demo
from app.extract_ai import extraire_avec_ia, ia_disponible
from app.pipeline import OUTPUTS_DIR, compute_remu, generate_documents, jsonable, meta

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
STATIC.mkdir(exist_ok=True)

app = FastAPI(title="CFI Méditerranée — Documents d'apprentissage")
logger = logging.getLogger("uvicorn.error")

# Protection optionnelle : définir CFI_PASSWORD (et éventuellement CFI_USER) dans Render
# → le navigateur demande un identifiant/mot de passe. Sans variable, le site reste ouvert.
_PASSWORD = os.environ.get("CFI_PASSWORD", "")
_USER = os.environ.get("CFI_USER", "cfi")


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if _PASSWORD and request.url.path != "/api/health":
        auth = request.headers.get("authorization", "")
        ok = False
        if auth.lower().startswith("basic "):
            try:
                user, _, pwd = base64.b64decode(auth[6:]).decode("utf-8").partition(":")
                ok = secrets.compare_digest(user, _USER) and secrets.compare_digest(pwd, _PASSWORD)
            except Exception:
                ok = False
        if not ok:
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="CFI"'})
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"ok": True, "app": "cfi-mediterranee"}


@app.get("/api/meta")
def api_meta():
    return {**meta(), "ia_disponible": ia_disponible()}


@app.post("/api/extract")
async def api_extract(files: list[UploadFile] = File(...), force_ia: bool = Form(False)):
    """
    1. Lecture exacte (CERFA rempli, fiche récap CFI) — gratuite.
    2. Tous les autres documents (autre modèle, Kbis, CV, scan, photo…) → IA Claude si
       ANTHROPIC_API_KEY est configurée, sinon OCR + règles.
    """
    if not files:
        raise HTTPException(400, "Aucun fichier")
    if len(files) > 10:
        raise HTTPException(400, "10 fichiers maximum à la fois.")
    parts: list[dict] = []
    fichiers: list[dict] = []
    warnings: list[str] = []
    a_verifier: list[tuple[str, object]] = []
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        saved: list[tuple[Path, str, dict]] = []
        for i, uf in enumerate(files):
            nom = Path(uf.filename or "document").name
            dest = td_path / f"{i}_{nom}"
            dest.write_bytes(await uf.read())
            part = await run_in_threadpool(extract_file, dest, nom)
            saved.append((dest, nom, part))
            parts.append(part)

        a_lire_ia = [(p, n) for p, n, part in saved if force_ia or not part.get("_exact")]
        ia_ok = ia_disponible()
        if a_lire_ia and ia_ok:
            try:
                ia = await run_in_threadpool(extraire_avec_ia, a_lire_ia)
                parts.append(ia)
                a_verifier = [(k, ia.get(k)) for k in (ia.get("_a_verifier") or [])]
                noms_ia = {n for _p, n in a_lire_ia}
                for _p, n, part in saved:
                    if n in noms_ia:
                        part["_methode"] = "IA Claude" + (" + lecture exacte" if part.get("_exact") else "")
            except Exception as e:  # noqa: BLE001
                detail = getattr(e, "message", None) or str(e)
                logger.error("Lecture IA en échec : %s: %s", type(e).__name__, detail)
                warnings.append(f"Lecture IA indisponible ({type(e).__name__} : {str(detail)[:300]}) — lecture par règles utilisée.")
        elif a_lire_ia and not ia_ok:
            warnings.append(
                "Document(s) hors modèle CFI lus sans IA (OCR + règles) : vérifie bien les champs. "
                "Ajoute ANTHROPIC_API_KEY dans Render pour une lecture complète."
            )
        for _p, n, part in saved:
            fichiers.append({"nom": n, "methode": part.get("_methode") or ("Erreur" if part.get("_error") else "?"),
                             "erreur": part.get("_error") or ""})

    merged = merge_extractions(parts)
    demo = jsonable(to_form_demo(merged))
    recap = [{"champ": a, "valeur": str(b)} for a, b in summarize_extraction(merged)]
    return {
        "demo": demo,
        "recap": recap,
        "fichiers": fichiers,
        # seulement les doutes de l'IA sur des valeurs effectivement retenues
        "a_verifier": [k for k, v in a_verifier if k in demo and str(demo[k]) == str(v)],
        "ia": {"disponible": ia_ok, "utilisee": any("IA" in f["methode"] for f in fichiers)},
        "warnings": warnings + (merged.get("_warnings") or []),
    }


@app.post("/api/remuneration")
def api_remu(payload: dict):
    try:
        return compute_remu(payload)
    except Exception as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/cout")
def api_cout(payload: dict):
    """Simulation du coût employeur (salaires, prise en charge OPCO, aides)."""
    try:
        return simuler_cout(payload)
    except Exception as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/npec")
def api_npec(formation_key: str = "", idcc: str = "", d_concl: str = ""):
    """NPEC annuel selon la formation, l'IDCC de l'employeur et la date de conclusion."""
    from app.cout import npec_info
    from app.pipeline import parse_date

    val, alerte = npec_info(formation_key, parse_date(d_concl or None), idcc)
    return {"npec": val, "alerte": alerte}


@app.post("/api/check")
def api_check(payload: dict):
    """Contrôles de cohérence non bloquants (SIRET, NIR, dates, âge…)."""
    return {"controles": controler(payload)}


@app.post("/api/generate")
def api_generate(payload: dict):
    try:
        out = generate_documents(payload)
        out["controles"] = controler(payload)
        return out
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        raise HTTPException(500, str(e)) from e


@app.post("/api/calendrier")
def api_calendrier(payload: dict):
    """Emploi du temps TFP (jours) ou calendrier d'alternance CAP / Bac (groupe 1 à 4)."""
    from app.calendrier import calculer_calendrier
    from app.pipeline import parse_date

    try:
        depart = parse_date(payload.get("depart") or payload.get("d_debut"))
        if payload.get("groupe"):
            from app.alternance import calendrier_groupe

            return calendrier_groupe(payload["groupe"], depart, parse_date(payload.get("d_fin"))).as_dict()
        return calculer_calendrier(depart, payload.get("jour_principal") or "", payload.get("jour_complementaire") or "").as_dict()
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e)) from e


_MEDIA = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".zip": "application/zip",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


@app.get("/api/download/{token}/{name}")
def api_download(token: str, name: str):
    safe_token, safe = Path(token).name, Path(name).name
    path = (OUTPUTS_DIR / safe_token / safe).resolve()
    if OUTPUTS_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "Fichier introuvable ou expiré (2 h) — régénère les documents.")
    return FileResponse(
        path,
        filename=safe,
        media_type=_MEDIA.get(path.suffix, "application/octet-stream"),
        content_disposition_type="inline" if path.suffix == ".png" else "attachment",
        headers={"Cache-Control": "no-store"},
    )


FICHES_DIR = ROOT / "modeles" / "fiches"


@app.get("/api/fiches/{name}")
def api_fiche_vierge(name: str):
    """Fiches candidat / employeur vierges (PDF remplissable ou Word) à envoyer aux candidats et entreprises."""
    fiches = {f.name: f for f in FICHES_DIR.glob("Fiche_*_CFI.*")}
    if name not in fiches:
        raise HTTPException(404, "Fiche introuvable.")
    return FileResponse(fiches[name], filename=name, media_type=_MEDIA.get(fiches[name].suffix, "application/octet-stream"))


app.mount("/", StaticFiles(directory=str(STATIC), html=True), name="static")
