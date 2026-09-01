#!/usr/bin/env python3
"""CFI Méditerranée — site web (plus de Streamlit)."""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.extract import extract_file, merge_extractions, summarize_extraction, to_form_demo
from app.pipeline import OUTPUTS_DIR, compute_remu, jsonable, meta, generate_documents

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
STATIC.mkdir(exist_ok=True)

app = FastAPI(title="CFI Méditerranée — Documents d'apprentissage")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"ok": True, "app": "cfi-mediterranee"}


@app.get("/api/meta")
def api_meta():
    return meta()


@app.post("/api/extract")
async def api_extract(files: list[UploadFile] = File(...)):
    if not files:
        raise HTTPException(400, "Aucun fichier")
    parts = []
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        for uf in files:
            dest = td_path / (uf.filename or "fiche.bin")
            dest.write_bytes(await uf.read())
            parts.append(extract_file(dest, uf.filename or dest.name))
    merged = merge_extractions(parts)
    demo = jsonable(to_form_demo(merged))
    recap = [{"champ": a, "valeur": str(b)} for a, b in summarize_extraction(merged)]
    return {"demo": demo, "recap": recap, "warnings": merged.get("_warnings") or []}


@app.post("/api/remuneration")
def api_remu(payload: dict):
    try:
        return compute_remu(payload)
    except Exception as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/generate")
def api_generate(payload: dict):
    try:
        return generate_documents(payload)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        raise HTTPException(500, str(e)) from e


@app.get("/api/download/{name}")
def api_download(name: str):
    safe = Path(name).name
    path = OUTPUTS_DIR / safe
    if not path.exists() or not path.is_file():
        raise HTTPException(404, "Fichier introuvable — régénère les documents.")
    media = "application/octet-stream"
    if safe.endswith(".pdf"):
        media = "application/pdf"
    elif safe.endswith(".png"):
        media = "image/png"
    elif safe.endswith(".zip"):
        media = "application/zip"
    elif safe.endswith(".docx"):
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    inline = safe.endswith(".png")
    return FileResponse(
        path,
        filename=safe,
        media_type=media,
        content_disposition_type="inline" if inline else "attachment",
    )


app.mount("/", StaticFiles(directory=str(STATIC), html=True), name="static")
