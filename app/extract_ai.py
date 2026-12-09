"""
Lecture de N'IMPORTE QUEL document (PDF, scan, photo, Word…) par l'IA Claude (API Anthropic).

Activée seulement si la variable d'environnement ANTHROPIC_API_KEY est définie.
Modèle : CFI_AI_MODEL (défaut claude-sonnet-5-5).

Les documents sont envoyés tels quels (PDF / images) ou en texte (Word, ODT, TXT) dans
UNE seule requête : l'IA peut croiser les pièces (fiche entreprise + pièce d'identité + CV…).
Elle répond via un « outil » au schéma imposé → JSON aux clés exactes du formulaire.
"""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any

from app.config_loader import codes_config, cfi_config

DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_FILE_BYTES = 25 * 1024 * 1024
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}


def ia_disponible() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _codes(name: str) -> str:
    c = codes_config().get(name) or {}
    return " ; ".join(f"{k} = {str(v).split('—', 1)[-1].strip()}" for k, v in c.items() if k != "")


# (clé du formulaire, description pour l'IA)
def champs() -> list[tuple[str, str]]:
    forms = cfi_config().get("formations") or {}
    f_list = " ; ".join(f"{k} = {v.get('label')} (RNCP {v.get('rncp')})" for k, v in forms.items())
    return [
        # Employeur
        ("employeur_denomination", "Raison sociale / dénomination de l'entreprise qui embauche"),
        ("employeur_siret", "SIRET de l'établissement d'exécution, 14 chiffres sans espace"),
        ("employeur_type", f"Code type d'employeur CERFA. Codes : {_codes('type_employeur')}"),
        ("employeur_specifique", f"Code employeur spécifique. Codes : {_codes('employeur_specifique')}"),
        ("employeur_representant", "Nom et qualité du représentant légal de l'entreprise (ex. « DUPONT Jean — Gérant »)"),
        ("employeur_num_voie", "Numéro dans la voie de l'adresse de l'entreprise"),
        ("employeur_voie", "Type et nom de voie de l'entreprise (ex. « rue du Jarret »)"),
        ("employeur_complement", "Complément d'adresse de l'entreprise"),
        ("employeur_cp", "Code postal de l'entreprise"),
        ("employeur_commune", "Commune de l'entreprise"),
        ("employeur_ape", "Code APE/NAF (ex. 5610A)"),
        ("employeur_effectif", "Effectif salarié (nombre entier)"),
        ("employeur_idcc", "IDCC de la convention collective, 4 chiffres (HCR = 1979, restauration rapide = 1501)"),
        ("employeur_tel", "Téléphone de l'entreprise"),
        ("employeur_mail", "E-mail de l'entreprise"),
        # Apprenti
        ("apprenti_nom", "Nom de naissance de l'apprenti, en majuscules"),
        ("apprenti_nom_usage", "Nom d'usage de l'apprenti s'il diffère"),
        ("apprenti_prenom", "Prénom de l'apprenti"),
        ("apprenti_nir", "Numéro de sécurité sociale (NIR) : les 13 premiers chiffres, sans espace ni clé"),
        ("apprenti_dn", "Date de naissance de l'apprenti, format AAAA-MM-JJ"),
        ("apprenti_sexe", "M ou F"),
        ("apprenti_dept_naissance", "Département de naissance (2 chiffres) ; 99 si né à l'étranger"),
        ("apprenti_commune_naissance", "Commune de naissance (et pays si étranger)"),
        ("apprenti_nationalite", f"Code nationalité. Codes : {_codes('nationalite')}"),
        ("apprenti_regime_social", f"Code régime social. Codes : {_codes('regime_social')}"),
        ("apprenti_num_voie", "Numéro dans la voie de l'adresse de l'apprenti"),
        ("apprenti_voie", "Type et nom de voie de l'apprenti"),
        ("apprenti_complement", "Complément d'adresse de l'apprenti"),
        ("apprenti_cp", "Code postal de l'apprenti"),
        ("apprenti_commune", "Commune de l'apprenti"),
        ("apprenti_tel", "Téléphone de l'apprenti"),
        ("apprenti_mail", "E-mail de l'apprenti"),
        ("apprenti_situation_avant", f"Code situation avant le contrat. Codes : {_codes('situation_avant_contrat')}"),
        ("apprenti_dernier_diplome", f"Code du DERNIER diplôme ou titre PRÉPARÉ (obtenu ou non). Codes : {_codes('diplomes')}"),
        ("apprenti_diplome_eleve", f"Code du diplôme ou titre le PLUS ÉLEVÉ OBTENU. Codes : {_codes('diplomes')}"),
        ("apprenti_derniere_classe", f"Code de la dernière année ou classe suivie. Codes : {_codes('derniere_classe')}"),
        ("apprenti_intitule_diplome", "Intitulé précis du dernier diplôme ou titre préparé"),
        # Représentant légal (apprenti mineur)
        ("rep_nom", "Nom et prénom du représentant légal si l'apprenti est mineur"),
        ("rep_num_voie", "Numéro de voie du représentant légal"),
        ("rep_voie", "Voie du représentant légal"),
        ("rep_cp", "Code postal du représentant légal"),
        ("rep_commune", "Commune du représentant légal"),
        ("rep_mail", "E-mail du représentant légal"),
        # Maître d'apprentissage
        ("maitre_nom", "Nom du maître d'apprentissage (tuteur)"),
        ("maitre_prenom", "Prénom du maître d'apprentissage"),
        ("maitre_dn", "Date de naissance du maître d'apprentissage, AAAA-MM-JJ"),
        ("maitre_mail", "E-mail du maître d'apprentissage"),
        ("maitre_emploi", "Emploi occupé par le maître d'apprentissage"),
        ("maitre_diplome", "Diplôme le plus élevé du maître d'apprentissage"),
        ("maitre_niveau_diplome", f"Code (1 chiffre) du niveau de diplôme du maître. Codes : {_codes('niveau_diplome_maitre')}"),
        # Contrat
        ("contrat_type", f"Code type de contrat. Codes : {_codes('type_contrat')}"),
        ("contrat_mode", f"Code mode contractuel. Codes : {_codes('mode_contractuel')}"),
        ("contrat_derogation", f"Code dérogation, vide si aucune. Codes : {_codes('type_derogation')}"),
        ("d_concl", "Date de conclusion (signature) du contrat, AAAA-MM-JJ"),
        ("d_debut", "Date de début d'exécution du contrat, AAAA-MM-JJ"),
        ("d_fin", "Date de fin du contrat, AAAA-MM-JJ"),
        ("d_pratique", "Date de début de la formation pratique chez l'employeur, AAAA-MM-JJ"),
        ("contrat_duree_h", "Durée hebdomadaire de travail : heures (ex. 35)"),
        ("contrat_duree_min", "Durée hebdomadaire de travail : minutes (souvent 0)"),
        # Formation
        ("formation_key", f"Formation CFI préparée si elle correspond à l'une de celles-ci : {f_list}. Sinon vide."),
        ("diplome_intitule", "Intitulé du diplôme ou titre préparé"),
        ("diplome_rncp", "Code RNCP du diplôme préparé (chiffres seulement)"),
        ("diplome_code", "Code diplôme (8 caractères, ex. 50022146)"),
        ("diplome_code_type", f"Code du diplôme ou titre VISÉ (préparé pendant ce contrat). Codes : {_codes('diplomes')}"),
        ("formation_heures", "Nombre d'heures de formation au CFA"),
        ("d_cfa", "Date de début de la formation au CFA, AAAA-MM-JJ"),
        ("d_exam", "Date de fin des épreuves / examens, AAAA-MM-JJ"),
    ]


def _schema() -> dict[str, Any]:
    props: dict[str, Any] = {k: {"type": "string", "description": d} for k, d in champs()}
    props["apprenti_rqth"] = {"type": "boolean", "description": "true si l'apprenti a une RQTH (reconnaissance travailleur handicapé)"}
    props["a_verifier"] = {
        "type": "array", "items": {"type": "string"},
        "description": "Clés des champs remplis mais douteux (illisible, déduit, contradiction entre documents)",
    }
    props["documents"] = {
        "type": "array", "items": {"type": "string"},
        "description": "Nature de chaque document reçu, dans l'ordre (ex. « Kbis », « carte d'identité », « fiche employeur »)",
    }
    props["remarques"] = {"type": "string", "description": "Remarques utiles pour la saisie (incohérences, informations manquantes importantes)"}
    return {"type": "object", "properties": props, "required": ["a_verifier", "documents"]}


SYSTEM = """Tu aides le CFA « CFI Méditerranée » (Marseille) à préparer des contrats d'apprentissage \
(CERFA FA13 n°10103*14). On te transmet un ou plusieurs documents de n'importe quel format \
(fiche de renseignements, Kbis, avis SIRENE, CV, pièce d'identité, titre de séjour, carte Vitale, \
attestation, e-mail, scan ou photo). Remplis le formulaire avec l'outil remplir_dossier.

Règles :
- N'invente rien. Laisse une chaîne vide si l'information n'apparaît pas dans les documents.
- Recopie fidèlement les identifiants (SIRET, NIR, codes postaux). Un SIRET = 14 chiffres, \
le NIR = 13 chiffres (retire la clé de 2 chiffres).
- Dates au format AAAA-MM-JJ.
- Pour les champs à codes, mets uniquement le code (ex. « 1 », « 12 »), en le déduisant seulement \
si le document est explicite (ex. nationalité française → 1 ; né à l'étranger → département 99).
- Distingue bien l'apprenti, le représentant de l'entreprise, le maître d'apprentissage et le \
représentant légal d'un apprenti mineur.
- Mets dans a_verifier les champs remplis dont tu n'es pas sûr."""


def _doc_to_text(path: Path, suffix: str) -> str:
    """Texte des formats bureautiques (Word, ODT, TXT…)."""
    if suffix == ".docx":
        from app.extract import extract_docx_text

        return extract_docx_text(path)
    if suffix == ".odt":
        import zipfile

        with zipfile.ZipFile(path) as z:
            xml = z.read("content.xml").decode("utf-8", errors="ignore")
        xml = re.sub(r"</text:p>|</text:h>|</table:table-row>", "\n", xml)
        xml = re.sub(r"</table:table-cell>", "\t", xml)
        return re.sub(r"<[^>]+>", "", xml)
    if suffix == ".doc":
        from app.extract import extract_doc_text

        return extract_doc_text(path)
    return path.read_text(encoding="utf-8", errors="ignore")


def construire_contenu(fichiers: list[tuple[Path, str]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Blocs de contenu Messages API pour chaque fichier + avertissements."""
    blocs: list[dict[str, Any]] = []
    warn: list[str] = []
    for path, nom in fichiers:
        suffix = path.suffix.lower()
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            warn.append(f"{nom} : fichier trop lourd pour l'IA ({size // 1_000_000} Mo).")
            continue
        blocs.append({"type": "text", "text": f"--- Document : {nom} ---"})
        if suffix == ".pdf":
            data = base64.standard_b64encode(path.read_bytes()).decode("ascii")
            blocs.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}})
        elif suffix in IMAGE_TYPES:
            data = base64.standard_b64encode(path.read_bytes()).decode("ascii")
            blocs.append({"type": "image", "source": {"type": "base64", "media_type": IMAGE_TYPES[suffix], "data": data}})
        else:
            try:
                txt = _doc_to_text(path, suffix).strip()
            except Exception as e:  # noqa: BLE001
                warn.append(f"{nom} : lecture impossible ({e}).")
                blocs.pop()
                continue
            if not txt:
                warn.append(f"{nom} : aucun texte lisible.")
                blocs.pop()
                continue
            blocs.append({"type": "text", "text": txt[:60000]})
    return blocs, warn


def _nettoyer(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in raw.items():
        if k in {"a_verifier", "documents", "remarques"}:
            continue
        if isinstance(v, str):
            v = v.strip()
            if not v or v.lower() in {"null", "none", "n/a", "inconnu", "non renseigné", "à compléter"}:
                continue
        if v is None:
            continue
        out[k] = v
    for k in ("employeur_siret",):
        if k in out:
            out[k] = re.sub(r"\D", "", str(out[k]))
    if "apprenti_nir" in out:
        out["apprenti_nir"] = re.sub(r"\D", "", str(out["apprenti_nir"]))[:13]
    for k in ("apprenti_dn", "maitre_dn", "d_concl", "d_debut", "d_fin", "d_pratique", "d_cfa", "d_exam"):
        if k in out:
            s = str(out[k])
            m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s) or None
            if m:
                out[k] = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            else:
                m = re.search(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", s)
                out[k] = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else ""
                if not out[k]:
                    del out[k]
    if "apprenti_sexe" in out:
        out["apprenti_sexe"] = str(out["apprenti_sexe"]).upper()[:1]
        if out["apprenti_sexe"] not in {"M", "F"}:
            del out["apprenti_sexe"]
    return out


def extraire_avec_ia(fichiers: list[tuple[Path, str]], client: Any = None) -> dict[str, Any]:
    """
    Envoie les fichiers à Claude et renvoie un dict au format extraction :
    champs du formulaire + _source="ia" + _a_verifier + _warnings.
    `client` injectable pour les tests.
    """
    blocs, warn = construire_contenu(fichiers)
    if not any(b["type"] != "text" or not b["text"].startswith("--- Document") for b in blocs):
        return {"_source": "ia", "_warnings": warn or ["Aucun document exploitable."]}
    blocs.append({"type": "text", "text": "Remplis le dossier d'apprentissage à partir de ces documents "
                  "en appelant obligatoirement l'outil remplir_dossier (une seule fois, sans autre texte)."})

    if client is None:
        import anthropic

        client = anthropic.Anthropic(timeout=120.0, max_retries=2)
    model = os.environ.get("CFI_AI_MODEL", DEFAULT_MODEL)
    msg = client.messages.create(
        model=model,
        max_tokens=4096,
        system=SYSTEM,
        tools=[{
            "name": "remplir_dossier",
            "description": "Remplit le formulaire du contrat d'apprentissage avec les informations trouvées.",
            "input_schema": _schema(),
        }],
        # Certains modèles refusent tool_choice "tool"/"any" : on laisse "auto" et on exige l'outil dans la consigne.
        tool_choice={"type": "auto"},
        messages=[{"role": "user", "content": blocs}],
    )
    raw = next((b.input for b in msg.content if getattr(b, "type", "") == "tool_use"), None)
    if raw is None:  # secours : JSON renvoyé en texte
        texte = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
        m = re.search(r"\{.*\}", texte, re.S)
        if m:
            try:
                raw = json.loads(m.group(0))
            except ValueError:
                raw = None
    if not isinstance(raw, dict):
        return {"_source": "ia", "_warnings": warn + ["L'IA n'a pas renvoyé de réponse exploitable."]}

    data = _nettoyer(raw)
    data["_source"] = "ia"
    data["_a_verifier"] = [k for k in (raw.get("a_verifier") or []) if isinstance(k, str)]
    data["_documents"] = raw.get("documents") or []
    if raw.get("remarques"):
        warn.append(f"Remarque IA : {raw['remarques']}")
    data["_warnings"] = warn
    usage = getattr(msg, "usage", None)
    if usage is not None:
        data["_usage"] = {"input_tokens": getattr(usage, "input_tokens", 0), "output_tokens": getattr(usage, "output_tokens", 0)}
    return data
