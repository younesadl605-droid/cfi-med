"""Construit les 4 fichiers : python3 build.py [dossier_sortie]"""
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else HERE / "out").resolve()
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(HERE))
from spec import CFI, FICHES  # noqa: E402

(HERE / "spec.json").write_text(json.dumps({"cfi": CFI, "fiches": FICHES}, ensure_ascii=False), encoding="utf-8")
subprocess.run(["node", str(HERE / "make_docx.js"), str(OUT)], check=True)
subprocess.run([sys.executable, str(HERE / "make_pdf.py"), str(OUT)], check=True)

BOX = ('<w:r><w:rPr><w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic" w:hint="eastAsia"/>'
       '<w:color w:val="005090"/><w:sz w:val="19"/><w:szCs w:val="19"/></w:rPr><w:t>☐</w:t></w:r>')


def fix_docx(path: Path):
    """Cases à cocher comme Word les écrit (texte ☐ + police) ; clé du site dans w:tag (invisible)."""
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename.endswith("/"):
                continue
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                x = data.decode("utf-8")
                x = re.sub(r'<w:r><w:sym w:char="2610" w:font="MS Gothic"/></w:r>', BOX, x)
                x = re.sub(r'<w:alias w:val="([^"]*)"/>', r'<w:tag w:val="\1"/>', x)
                data = x.encode("utf-8")
            zout.writestr(item, data)
    tmp.replace(path)


for spec in FICHES:
    fix_docx(OUT / f"{spec['fichier']}.docx")
print("ok", OUT)
