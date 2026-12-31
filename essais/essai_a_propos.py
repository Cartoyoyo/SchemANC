# -*- coding: utf-8 -*-
"""Essai de la section E : python-qgis essais/essai_a_propos.py <dossier de sortie>."""
import os, re, sys, types
from configparser import ConfigParser
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE.parent))
rates = []


def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail)
    if not vrai:
        rates.append(nom)


# __init__ d'abord, avant tout import de QGIS
avant = set(sys.modules)
import SchemANC

lourds = [m for m in set(sys.modules) - avant if m.split(".")[0] in ("qgis", "PyQt5", "PyQt6", "osgeo")]
ok("importer le paquet ne charge ni QGIS ni Qt", not lourds, str(lourds[:5]))
faux = types.ModuleType("SchemANC.plugin")
faux.SchemANC = lambda iface: ("plugin", iface)
sys.modules["SchemANC.plugin"] = faux
ok("classFactory renvoie plugin.SchemANC(iface)", SchemANC.classFactory("iface") == ("plugin", "iface"))
del sys.modules["SchemANC.plugin"]

# metadata.txt, clé par clé
brut = (RACINE / "metadata.txt").read_bytes()
ok("metadata : ni BOM ni %", not brut.startswith(b"\xef\xbb\xbf") and b"%" not in brut)
lu = ConfigParser()
lu.read_string(brut.decode("utf-8"))
valeurs = {}
for cle in lu.options("general"):
    valeurs[cle] = lu.get("general", cle)
    print("     %s = %s" % (cle, valeurs[cle].replace("\n", " | ")))
depot = "https://github.com/Cartoyoyo/SchemANC"
attendu = {"name": "SchémANC", "version": "1.01", "qgisminimumversion": "3.44", "qgismaximumversion": "4.99",
           "supportsqt6": "True", "experimental": "False", "hasprocessingprovider": "no",
           "homepage": depot, "repository": depot, "tracker": depot}
for cle, v in attendu.items():
    ok("metadata " + cle, valeurs.get(cle) == v, repr(valeurs.get(cle)))
ok("metadata : clés obligatoires remplies", all(valeurs.get(k) for k in ("description", "about", "author", "email", "icon")))
ok("metadata : l'icône existe", (RACINE / valeurs["icon"]).is_file())
licence = (RACINE / "LICENSE").read_text(encoding="utf-8")
ok("LICENSE : GPL v3 complète et mention Flash-ANC",
   all(t in licence for t in ("Version 3, 29 June 2007", "17. Interpretation of Sections 15 and 16.",
                              "How to Apply These Terms", "Licence Ouverte Etalab 2.0")))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from qgis.core import Qgis, QgsApplication
from qgis.PyQt.QtCore import QRect, QSize, Qt
from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase, QIcon, QImage, QPainter
from qgis.PyQt.QtWidgets import QLabel, QMainWindow, QPushButton

app = QgsApplication([], True)
app.initQgis()
for police in ("segoeui.ttf", "segoeuib.ttf"):  # sans fenêtre, Qt ne voit pas les polices de Windows
    QFontDatabase.addApplicationFont("C:/Windows/Fonts/" + police)
app.setFont(QFont("Segoe UI", 9))
sortie = Path(sys.argv[1])
sortie.mkdir(parents=True, exist_ok=True)
v = Qgis.QGIS_VERSION_INT

# planche des icônes : taille réelle (24 px) puis agrandie, sur trois fonds
noms = ["schemanc", "selection", "ouvrage", "conduite", "annuler", "retablir"]
fonds = [("#f0f0f0", ""), ("#ffffff", ""), ("#2a6a9e", "_clair"), ("#2b2b2b", "_clair")]
planche = QImage(QSize(6 * 130, len(fonds) * 110), QImage.Format.Format_ARGB32)
planche.fill(QColor("white"))
p = QPainter(planche)
for j, (fond, suffixe) in enumerate(fonds):
    p.fillRect(0, j * 110, planche.width(), 110, QColor(fond))
    for i, nom in enumerate(noms):
        chemin = RACINE / "icones" / (nom + (suffixe if nom != "schemanc" else "") + ".svg")
        petit = QIcon(str(chemin)).pixmap(24, 24)
        ok("icône %s sur %s" % (chemin.name, fond), chemin.is_file() and not petit.isNull())
        p.drawPixmap(QRect(i * 130 + 8, j * 110 + 43, 24, 24), petit)
        p.drawPixmap(QRect(i * 130 + 42, j * 110 + 15, 80, 80), QIcon(str(chemin)).pixmap(80, 80))
p.end()
planche.save(str(sortie / ("icones_%s.png" % v)))

from SchemANC import a_propos

ouverts = []
a_propos.ouvrir = ouverts.append  # jamais le navigateur pendant l'essai
f = a_propos.FenetreAPropos(None)
f.show()
app.processEvents()
ok("fenêtre sous 680 px de haut (avec 40 px de titre)", f.height() + 40 <= 680, "%d x %d" % (f.width(), f.height()))
coupes = [(l.text()[:40], l.height(), l.heightForWidth(l.width())) for l in f.findChildren(QLabel)
          if l.wordWrap() and l.height() < l.heightForWidth(l.width())]
ok("aucun paragraphe coupé", not coupes, str(coupes))
boutons = {b.text(): b for b in f.findChildren(QPushButton)}
ok("aucun bouton ni badge coupé", all(b.width() >= b.sizeHint().width() for b in boutons.values()),
   str([(t, b.width(), b.sizeHint().width()) for t, b in boutons.items()]))
textes = [l.text() for l in f.findChildren(QLabel)]
ok("version lue dans metadata.txt", any("version %s</a>" % valeurs["version"] in t for t in textes))
images = [i for t in textes for i in re.findall(r'<img src="([^"]+)"', t)]
ok("les 5 badges se chargent", len(images) == 5 and all(not QImage(i).isNull() for i in images), str(images))
logo = f.findChild(QLabel, "logo").pixmap()
ok("le logo se charge", not logo.isNull())
f.grab().save(str(sortie / ("a_propos_%s.png" % v)))
for texte, b in boutons.items():
    if texte != "Fermer":
        n = len(ouverts)
        b.click()
        ok("« %s » ouvre une adresse" % texte, len(ouverts) == n + 1 and ouverts[-1].startswith("https://"), ouverts[-1])
ok("README ouvert par son bouton", a_propos.README in ouverts)
for l in f.findChildren(QLabel):
    for url in re.findall(r'<a href="([^"]+)"', l.text()):
        l.linkActivated.emit(url)
        ok("lien ouvert : " + url, ouverts[-1] == url and url.startswith("https://"))
ok("liens LinkedIn et historique", a_propos.LINKEDIN in ouverts and a_propos.README + "#historique" in ouverts)
boutons["Fermer"].click()
ok("« Fermer » ferme", not f.isVisible())

# comme dans QGIS : une fenêtre parente et une police plus grande posée par feuille de style
app.setStyleSheet("* {font: 11pt 'Segoe UI'}")
parent = QMainWindow()
g = a_propos.FenetreAPropos(parent)
g.show()
app.processEvents()
ok("police 11 pt : sous 680 px de haut", g.height() + 40 <= 680, "%d x %d" % (g.width(), g.height()))
coupes = [(l.text()[:40], l.height(), l.heightForWidth(l.width())) for l in g.findChildren(QLabel)
          if l.wordWrap() and l.height() < l.heightForWidth(l.width())]
ok("police 11 pt : aucun paragraphe coupé", not coupes, str(coupes))
ok("police 11 pt : aucun bouton coupé", all(b.width() >= b.sizeHint().width() for b in g.findChildren(QPushButton)))
g.grab().save(str(sortie / ("a_propos_11pt_%s.png" % v)))

print(Qgis.QGIS_VERSION, ":", "%d essai(s) ratés" % len(rates) if rates else "tout est bon")
sys.stdout.flush()
os._exit(bool(rates))
