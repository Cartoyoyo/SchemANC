# -*- coding: utf-8 -*-
"""Mesure le dessin de chaque icône. À relancer si Flash-ANC change d'icônes.
icones/demi_hauteurs.json : demi-hauteur du dessin (0 à 0,5).
icones/contours.json : enveloppe convexe du dessin, sans les amorces fines des entrées et sorties : la conduite de ventilation s'y accroche.
Les points sont en fraction du côté, centre = 0, u vers la droite, w vers le haut."""
import json, os, sys
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE.parent))
import numpy as np
from scipy import ndimage
from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon
app = QgsApplication([], True); app.initQgis()
from qgis.PyQt.QtGui import QFontDatabase
for f in ("arial", "arialbd"):   # sans police, le mode sans fenêtre dessine les lettres en carrés qui débordent des cadres
    assert QFontDatabase.addApplicationFont("C:/Windows/Fonts/%s.ttf" % f) >= 0, f
from SchemANC import catalogue as c

N = 200
AMORCE = 11     # pixels sur 200 : un trait plus fin qui dépasse du corps du dessin est une amorce


def enveloppe(masque):
    """Enveloppe convexe des pixels allumés (coins des pixels), sens constant."""
    pts = set()
    for y in np.flatnonzero(masque.any(axis=1)):
        x = np.flatnonzero(masque[y])
        pts |= {(int(x[0]), int(y)), (int(x[0]), int(y) + 1), (int(x[-1]) + 1, int(y)), (int(x[-1]) + 1, int(y) + 1)}
    pts = sorted(pts)

    def chaine(liste):
        res = []
        for p in liste:
            while len(res) > 1 and (res[-1][0] - res[-2][0]) * (p[1] - res[-2][1]) - (res[-1][1] - res[-2][1]) * (p[0] - res[-2][0]) <= 0:
                res.pop()
            res.append(p)
        return res[:-1]

    return chaine(pts) + chaine(pts[::-1]) if pts else []


def aire(p):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1]))) / 2


demies, contours = {}, {}
for t in c.TYPES.values():
    if t.table == c.CONDUITE:
        continue
    cle = "%s/%s" % (t.table, t.code)
    i = QIcon(str(t.icone)).pixmap(N, N).toImage()
    m = np.array([[i.pixelColor(x, y).alpha() > 40 for x in range(N)] for y in range(N)])
    demies[cle] = round(float(np.abs(np.flatnonzero(m.any(axis=1)) - (N - 1) / 2).max()) / N + 0.0025, 3)
    tout = enveloppe(m)
    corps = enveloppe(ndimage.binary_opening(ndimage.binary_fill_holes(m), structure=np.ones((AMORCE, AMORCE))))
    # dessin fait de traits fins (drains, tirets) : l'ouverture le mange, on garde tout
    bon = corps if corps and aire(corps) >= 0.75 * aire(tout) else tout
    contours[cle] = [[round(x / N - 0.5, 4), round(0.5 - y / N, 4)] for x, y in bon]
(RACINE / "icones" / "demi_hauteurs.json").write_text(json.dumps(demies, indent=0), "utf-8")
(RACINE / "icones" / "contours.json").write_text(json.dumps(contours, separators=(",", ":")) + "\n", "utf-8")
print(len(demies), min(demies.values()), max(demies.values()), "points :", max(len(v) for v in contours.values())); sys.stdout.flush(); os._exit(0)
