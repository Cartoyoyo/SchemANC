# -*- coding: utf-8 -*-
"""Fabrique les images de la fenêtre « À propos », sur le modèle de CanaPlan.

python-qgis essais/fabrique_a_propos.py   (écrit dans icones/a_propos/)

Le texte du logo est converti en tracés : le rendu est le même sur tous les postes.
"""
import os, runpy, shutil, sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QFont, QFontDatabase, QPainterPath

RACINE = Path(__file__).resolve().parent.parent
SORTIE = RACINE / "icones" / "a_propos"
CANAPLAN = RACINE.parent / "CanaPlan" / "icon"
GENERATEUR = Path.home() / ".local" / "bin" / "qgis_about_assets.py"

app = QgsApplication([], True)
app.initQgis()
for police in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "verdana.ttf"):
    QFontDatabase.addApplicationFont("C:/Windows/Fonts/" + police)
SORTIE.mkdir(parents=True, exist_ok=True)


def police(taille, graisse, espacement=0.0):
    f = QFont("Segoe UI")
    f.setPixelSize(taille)
    f.setWeight(graisse)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, espacement)
    return f


def trace(x, y, texte, f):
    """(données « d » du texte posé en x, y ; abscisse de fin)."""
    p = QPainterPath()
    p.addText(x, y, f, texte)
    d, i = [], 0
    while i < p.elementCount():
        e = p.elementAt(i)
        if e.type == QPainterPath.ElementType.CurveToElement:
            a, b = p.elementAt(i + 1), p.elementAt(i + 2)
            d.append("C%.2f %.2f %.2f %.2f %.2f %.2f" % (e.x, e.y, a.x, a.y, b.x, b.y))
            i += 3
            continue
        d.append("%s%.2f %.2f" % ("M" if e.type == QPainterPath.ElementType.MoveToElement else "L", e.x, e.y))
        i += 1
    return "".join(d), p.boundingRect().right()


# logo : l'icône du plugin, le nom en deux couleurs, le tiret orange et le sous-titre
icone = (RACINE / "icones" / "schemanc.svg").read_text(encoding="utf-8")
icone = icone[icone.index(">", icone.index("<svg")) + 1:icone.rindex("</svg>")]
debut, x = trace(306, 142, "SCHÉM", police(92, QFont.Weight.Bold, 1))
fin, droite = trace(x + 5, 142, "ANC", police(92, QFont.Weight.Normal, 1))
sous, droite_sous = trace(346, 180, "FILIÈRES ANC DANS QGIS", police(28, QFont.Weight.DemiBold, 3.2))
if max(droite, droite_sous) > 990:
    sys.exit("logo trop large : %d" % max(droite, droite_sous))
(SORTIE / "logo_complet.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 990 260" width="990" height="260">\n'
    '<g transform="translate(0,2) scale(10.6667)">%s</g>\n'
    '<path fill="#0E3A5A" d="%s"/>\n<path fill="#2E9BD6" d="%s"/>\n'
    '<path d="M308 170 L332 170" stroke="#F5A623" stroke-width="5" stroke-linecap="round"/>\n'
    '<path fill="#5A7A8C" d="%s"/>\n</svg>\n' % (icone, debut, fin, sous), encoding="utf-8", newline="\n")

# badges : mêmes couleurs que ceux de CanaPlan ; GitHub et LinkedIn repris tels quels
badge = runpy.run_path(str(GENERATEUR))["badge"]
badge(str(SORTIE / "badge_qgis.png"), "QGIS", "3.44+ | 4.x", "#6caa18", QgsApplication.appIconPath())
badge(str(SORTIE / "badge_flash_anc.png"), "Flash-ANC", "1.0 compatible", "#e2763e")
badge(str(SORTIE / "badge_langue.png"), "langue", "FR", "#830f83")
for nom in ("github", "linkedin"):
    shutil.copyfile(CANAPLAN / ("badge-%s.png" % nom), SORTIE / ("badge_%s.png" % nom))
print("images écrites dans", SORTIE)
sys.stdout.flush()
os._exit(0)
