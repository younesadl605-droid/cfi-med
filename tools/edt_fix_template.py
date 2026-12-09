"""Corrige le modèle EDT TFP du CFI sans toucher à sa mise en forme."""
import sys
from copy import copy

import openpyxl

src, dst = sys.argv[1], sys.argv[2]
wb = openpyxl.load_workbook(src)
p = wb["Paramètres"]


def style_from(dst_cell, src_cell):
    for attr in ("font", "fill", "border", "alignment", "number_format", "protection"):
        setattr(dst_cell, attr, copy(getattr(src_cell, attr)))


# Date de départ : la cellule réellement utilisée par les calculs (B2) reçoit l'étiquette ;
# B3 (« Date de début », 02/08/2027) n'était utilisée par aucune formule.
style_from(p["A2"], p["A3"])
p["A2"] = "Date de départ :"
p["A3"] = None
p["B3"] = None
# Identité et formation : une seule saisie, reprise partout
p["A13"] = "Nom :"
style_from(p["A14"], p["A13"]); style_from(p["B14"], p["B13"])
style_from(p["A15"], p["A13"]); style_from(p["B15"], p["B13"])
p["A14"] = "Prénom :"
p["B14"] = "test"
p["A15"] = "Formation :"
p["B15"] = "commis de cuisine"

# Calcul : rang des jours complémentaires RETENUS (colonne T), pour les émargements
c = wb["Calcul"]
style_from(c["W1"], c["V1"])
c["W1"] = "Rang C retenu"
for r in range(2, 502):
    style_from(c[f"W{r}"], c[f"V{r}"])
    c[f"W{r}"] = f'=IF(T{r}, COUNTIFS($T$2:T{r}, TRUE), "")'

# Emploi du temps : nom et prénom repris des paramètres
e = wb["Emploi du temps"]
e["C3"] = "=Paramètres!B13"
e["C4"] = "=Paramètres!B14"

# Émargements : jours complémentaires retenus (et non plus tous les jeudis), nom complet, intitulé, CP
for ws in wb.worksheets:
    if not ws.title.startswith("Émargement"):
        continue
    ws["C3"] = '=CONCATENATE("TFP - ",Paramètres!B5," / ",Paramètres!B6," - ",Paramètres!B15)'
    ws["B6"] = "13006 Marseille"
    for a in ("A11", "A20"):
        ws[a] = '=TRIM(Paramètres!B13&" "&Paramètres!B14)'
    for col in ("B", "D", "F"):
        f = ws[f"{col}17"].value
        assert "Calcul!$M:$M" in f, (ws.title, f)
        ws[f"{col}17"] = f.replace("Calcul!$M:$M", "Calcul!$W:$W")
    # Dates : la valeur date elle-même (format date de la cellule) plutôt que TEXT(…;"JJ/MM/AAAA"),
    # dont le code dépend de la langue d'Excel (illisible dans un Excel ou un aperçu non français).
    for row in (8, 17):
        for col in ("B", "D", "F"):
            cell = ws[f"{col}{row}"]
            f = cell.value
            assert f.startswith("=IFERROR(TEXT(") and f.endswith(',"JJ/MM/AAAA"),"")'), f
            inner = f[len("=IFERROR(TEXT("):-len(',"JJ/MM/AAAA"),"")')]
            cell.value = f'=IFERROR({inner},"")'
            cell.number_format = "dd/mm/yyyy"

wb.calculation.fullCalcOnLoad = True
wb.save(dst)
print("ok", dst)
