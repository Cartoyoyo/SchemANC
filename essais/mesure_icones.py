# -*- coding: utf-8 -*-
"""Mesure la demi-hauteur du dessin de chaque icône (0 à 0,5) et l'écrit dans icones/demi_hauteurs.json. À relancer si Flash-ANC change d'icônes."""
import json, os, sys
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE.parent))
from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon
app = QgsApplication([], True); app.initQgis()
from SchemANC import catalogue as c
res = {}
for t in c.TYPES.values():
    if t.table != c.CONDUITE:
        i = QIcon(str(t.icone)).pixmap(200, 200).toImage()
        res["%s/%s" % (t.table, t.code)] = max(abs(y - 99.5) for y in range(200) for x in range(200) if i.pixelColor(x, y).alpha() > 40) / 200 + 0.0025
(RACINE / "icones" / "demi_hauteurs.json").write_text(json.dumps({k: round(v, 3) for k, v in res.items()}, indent=0), "utf-8")
print(len(res), min(res.values()), max(res.values())); sys.stdout.flush(); os._exit(0)
