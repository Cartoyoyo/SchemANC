# -*- coding: utf-8 -*-
"""Essai du plan, sans écran : python-qgis essais/essai_plan.py <dossier de sortie>. Tout se passe sur une copie du modèle."""
import os, re, shutil, subprocess, sys, time, types
from pathlib import Path
# « offscreen » écrit le texte des PDF en tracés : la vraie plateforme est nécessaire pour le vérifier (aucune fenêtre ne s'affiche)
os.environ["QT_QPA_PLATFORM"] = "windows"
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE.parent))
from qgis.core import Qgis, QgsApplication, QgsPalLayerSettings, QgsProject, QgsReadWriteContext, QgsVectorLayer, QgsVectorLayerSimpleLabeling
from qgis.PyQt.QtCore import QSettings, Qt
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtXml import QDomDocument
sortie = Path(sys.argv[1]); sortie.mkdir(parents=True, exist_ok=True)
QSettings.setDefaultFormat(QSettings.Format.IniFormat)   # les réglages de l'essai restent dans son dossier
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(sortie / "reglages"))
app = QgsApplication([], True); app.initQgis()
from SchemANC import catalogue as c, gestes as g
from SchemANC.magasin import Magasin

VRAI_PROJET = (RACINE / "projet.py").exists()
if not VRAI_PROJET:   # étiquettes simples en attendant projet.py
    def etiqueter(couche):
        s = QgsPalLayerSettings(); s.fieldName = "coalesce(\"type\", '') || coalesce(' ' || replace(to_string(\"volume_m3\"), '.', ',') || ' m³', '')" if couche.fields().indexOf("volume_m3") >= 0 else '"type"'
        s.isExpression = True
        couche.setLabeling(QgsVectorLayerSimpleLabeling(s)); couche.setLabelsEnabled(True)
    faux = types.ModuleType("SchemANC.projet"); faux.etiqueter = etiqueter
    sys.modules["SchemANC.projet"] = faux
    sys.modules["SchemANC"].projet = faux
from SchemANC import plan as P
if VRAI_PROJET:
    from SchemANC import projet

V = Qgis.QGIS_VERSION_INT // 10000
gpkg = sortie / ("plan%d.gpkg" % V)
for x in sortie.glob(gpkg.name + "*"): x.unlink()
shutil.copy(c.MODELE, gpkg)
couches = {t: QgsVectorLayer("%s|layername=%s" % (gpkg, t), t, "ogr") for t in c.TABLES}
rates = []
def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail)
    if not vrai: rates.append(nom)

m = Magasin(couches)
def filiere(numero, x, y, **v):
    i = g.nouvel_id()
    o = {"table": c.FILIERE, "id": i, "v": dict(id=i, numero=numero, nature_plan="schema_indicatif", dessine_par="spanc", insee_commune="03066", **v), "pts": [(x, y)]}
    m.appliquer([(None, o)], "Nouvelle filière")
    return o
def pose(f, table, code, x, y, etat="vu", **v):
    ops = g.poser(f["id"], table, code, (x, y), etat, **v); m.appliquer(ops, "Poser"); return ops[0][1]["id"]
def trace(f, pts, code="eaux_usees", etat="vu"):
    ops = g.tracer(m.objets(f["id"]), f["id"], code, pts, etat); m.appliquer(ops, "Tracer")
def acc(f, i, n):
    o = next(o for o in m.objets(f["id"]) if o["id"] == i)
    return {"xy": g.ports(o)[n][1:], "ouvrage": i, "port": n}
pt = lambda x, y: {"xy": (x, y)}

# petite filière : 7 ouvrages
X, Y = 732000.0, 6560000.0
f1 = filiere("SPANC-0012", X, Y)
rc = pose(f1, "anc_regard", "controle", X - 6, Y)
fte = pose(f1, "anc_pretraitement", "fosse_toutes_eaux", X, Y, "projete", volume_m3=4.5)
pose(f1, "anc_ventilation", "primaire", X, Y + 4.5)
rr = pose(f1, "anc_regard", "repartition", X + 6, Y)
tr = pose(f1, "anc_traitement", "tranchees_epandage", X + 18, Y, surface_m2=45.0)
rb = pose(f1, "anc_regard", "bouclage", X + 30, Y)
dc = pose(f1, "anc_regard", "descente_toiture", X - 12, Y - 6)
trace(f1, [pt(X - 10, Y), acc(f1, rc, 0)]); trace(f1, [acc(f1, rc, 1), acc(f1, fte, 0)]); trace(f1, [acc(f1, fte, 1), acc(f1, rr, 0)])
trace(f1, [acc(f1, rr, 1), acc(f1, tr, 0)]); trace(f1, [acc(f1, tr, 1), acc(f1, rb, 0)])
trace(f1, [pt(X, Y + 4.5), pt(X, Y + 1)], "ventilation"); trace(f1, [acc(f1, dc, 0), pt(X - 14, Y - 11)], "eaux_pluviales")
ident = g.nouvel_id()
m.appliquer([(None, {"table": c.CONTOUR, "id": ident, "v": dict(id=ident, id_ouvrage=fte), "anneaux": [[(X - 2.5, Y - 1.5), (X + 2.5, Y - 1.5), (X + 2.5, Y + 1.5), (X - 2.5, Y + 1.5), (X - 2.5, Y - 1.5)]]})], "Contour")

# voisine, dans le cadre de la carte de la première
f2 = filiere("VOISINE-99", X + 2, Y - 9)
f2a = pose(f2, "anc_pretraitement", "fosse_septique", X + 2, Y - 8, volume_m3=9.75)
f2b = pose(f2, "anc_regard", "siphon", X + 10, Y - 8)
trace(f2, [acc(f2, f2a, 1), acc(f2, f2b, 0)])
ident = g.nouvel_id()
m.appliquer([(None, {"table": c.CONTOUR, "id": ident, "v": dict(id=ident, id_ouvrage=f2a), "anneaux": [[(X - 1, Y - 11), (X + 5, Y - 11), (X + 5, Y - 6), (X - 1, Y - 11)]]})], "Contour")

# tous les types : la palette, puis la palette avec « Autour »
def grande(numero, x0, tables):
    f = filiere(numero, x0, Y + 1000, capacite_eh=20)
    n = 0
    for t in (t for t in c.TYPES.values() if t.table in tables):
        x, y = x0 + 24 * (n % 10), Y + 1000 - 20 * (n // 10); n += 1
        if t.table == c.CONDUITE:
            trace(f, [pt(x - 6, y), pt(x + 6, y)], t.code, "projete")
        else:
            pose(f, t.table, t.code, x, y, "projete" if n % 3 == 0 else "vu")
    return f, n
f3, n3 = grande("PALETTE-COMPLETE", X, [t for t, _n in c.FAMILLES] + [c.CONDUITE])
f3b, n3b = grande("TOUS-LES-TYPES", X + 1000, c.OUVRAGES + [c.CONDUITE])
# étirée en hauteur
f4 = filiere("HAUTE-4", X + 3000, Y, commentaire="")
a = pose(f4, "anc_pretraitement", "fosse_toutes_eaux", X + 3000, Y, rotation=90.0, volume_m3=3.0)
b = pose(f4, "anc_traitement", "lit_epandage", X + 3000, Y - 30, rotation=90.0)
d = pose(f4, "anc_evacuation", "rejet", X + 3001, Y - 70)
trace(f4, [acc(f4, a, 1), acc(f4, b, 0)]); trace(f4, [acc(f4, b, 1), acc(f4, d, 0)])
# témoin d'échelle : une conduite seule de 20 m
f5 = filiere("ECHELLE", X + 5000, Y)
trace(f5, [pt(X + 4990, Y), pt(X + 5010, Y)])
vide = filiere("VIDE", X + 7000, Y)
# nature récolement, numéro et commune longs
f6 = filiere("DOSSIER-2026-SPANC-TRES-LONG-NUMERO-000123456789", X + 9000, Y)
m.appliquer(g.modifier([f6], f6["id"], nature_plan="recolement"), "x"); f6 = m.present(c.FILIERE, f6["id"])
pose(f6, "anc_regard", "visite", X + 9000, Y)

# couches de l'utilisateur, comme dans son projet, avec un filtre déjà posé
QgsProject.instance().addMapLayers(list(couches.values()))
couches["anc_regard"].setSubsetString('"type" IS NOT NULL')
def photo():
    res = {}
    for t, l in couches.items():
        doc = QDomDocument(); l.exportNamedStyle(doc, QgsReadWriteContext())
        res[t] = (l.subsetString(), l.labelsEnabled(), l.featureCount(), re.sub(r"\{[0-9a-f-]{36}\}", "", doc.toString()))
    return res
avant, n_projet = photo(), len(QgsProject.instance().mapLayers())

# fond local (fichier) : un bâtiment
fond_f = sortie / "fond.geojson"
fond_f.write_text('{"type":"FeatureCollection","crs":{"type":"name","properties":{"name":"EPSG:2154"}},"features":[{"type":"Feature","properties":{},"geometry":{"type":"Polygon","coordinates":[[[731986,6560002],[731996,6560002],[731996,6560008],[731986,6560008],[731986,6560002]]]}}]}', encoding="utf-8")
fond = QgsVectorLayer(str(fond_f), "Bâtiments", "ogr")

PDFTOTEXT = shutil.which("pdftotext") or "C:/Program Files/Git/mingw64/bin/pdftotext.exe"
def texte_pdf(chemin):
    return subprocess.run([PDFTOTEXT, "-enc", "UTF-8", str(chemin), "-"], capture_output=True).stdout.decode("utf-8", "replace")

def colonne_propre(nom, p):
    """Rien ne sort du cadre ni ne se chevauche."""
    from qgis.core import QgsLayoutItemLabel, QgsLayoutItemPicture
    cadre = p.itemById("cadre").sceneBoundingRect()
    dedans = [i for i in p.items() if isinstance(i, (QgsLayoutItemLabel, QgsLayoutItemPicture)) and i.pos().x() > cadre.left() and cadre.top() < i.pos().y() < cadre.bottom()]
    hors = [i for i in dedans if not cadre.adjusted(-.1, -.1, 1.0, .1).contains(i.sceneBoundingRect())]
    textes = sorted((i for i in dedans if isinstance(i, QgsLayoutItemLabel)), key=lambda i: (i.pos().y()))
    r = [i.sceneBoundingRect().adjusted(0, 0, -.8, -.6) for i in textes]
    chev = sum(1 for k, u in enumerate(r) for w in r[k + 1:] if u.adjusted(.05, .05, -.05, -.05).intersects(w))
    coupes = [i.text() for i in textes if i.sizeForText().width() > i.rect().width() + 1.0]
    for i in textes:
        if i.text() in ("x",) or i.sizeForText().width() > i.rect().width() + 1.0:
            print("     ", repr(i.text()), i.sizeForText().width(), i.rect().width(), i.pos())
    ok("%s : cadre sans débordement" % nom, not hors and not chev and not coupes, "%d hors, %d chevauchements, %d coupés %s" % (len(hors), chev, len(coupes), coupes[:2]))

def essai(nom, f, portrait=False, echelle=None, fonds=(), commune="Commune fictive", png=2000):
    t0 = time.time()
    p = P.faire_plan(m, f, commune, fonds, echelle, portrait)
    t1 = time.time()
    base = sortie / ("%s_%s_q%d" % (nom, "portrait" if portrait else "paysage", V))
    pdf, ima = base.with_suffix(".pdf"), P.image(p, png)
    pdf.unlink(missing_ok=True)
    t2 = time.time()
    P.exporter_pdf(p, pdf); t3 = time.time(); ima.save(str(base.with_suffix(".png")))
    print("      temps %s : plan %.1f s, image %.1f s, PDF %.1f s" % (nom, t1 - t0, t2 - t1, t3 - t2))
    carte = p.itemById("carte")
    taille = [float(v) * 25.4 / 72 for v in re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf.read_bytes()).groups()]
    voulu = (210, 297) if portrait else (297, 210)
    ok("%s %s : page %s, échelle %s, légende %s" % (nom, "portrait" if portrait else "paysage", "%.0f×%.0f" % tuple(taille), p.echelle, p.legende),
       all(abs(a - b) < 1 for a, b in zip(taille, voulu)) and abs(carte.scale() / p.echelle - 1) < .001 and (echelle or not p.depasse) and abs(ima.height() / ima.width() - voulu[1] / voulu[0]) < .005, "scale()=%.2f" % carte.scale())
    colonne_propre(nom, p)
    zone, cadre = carte.sceneBoundingRect(), p.itemById("cadre").sceneBoundingRect()
    if portrait:
        ok("%s portrait : légende en bas, carte sur toute la largeur et plus haute que le bandeau" % nom, abs(zone.width() - 194) < .5 and cadre.top() > zone.bottom() and abs(cadre.bottom() - 284) < .5 and zone.height() > cadre.height(), "carte %.0f x %.0f, bandeau %.0f" % (zone.width(), zone.height(), cadre.height()))
    else:
        ok("%s paysage : légende à droite" % nom, cadre.left() > zone.right() and abs(cadre.height() - zone.height()) < .5)
    for couche in carte.layers():
        t = couche.source().split("layername=")[-1].split("|")[0]
        if t in couches and t != c.CONTOUR:
            attendu = sum(1 for o in m.objets(f["id"]) if o["table"] == t)
            if len(list(couche.getFeatures())) != attendu:
                ok("%s : %s filtrée" % (nom, t), False, "%d au lieu de %d" % (len(list(couche.getFeatures())), attendu))
    return p, ima, texte_pdf(pdf)

p1, im1, t1 = essai("petite", f1, fonds=[fond])
ok("couches d'origine sans étiquettes : toujours sans après le plan", photo() == avant)
for t in c.OUVRAGES:
    sys.modules["SchemANC"].projet.etiqueter(couches[t]) if not VRAI_PROJET else projet.etiqueter(couches[t])
avant = photo()
essai("petite", f1, True, fonds=[fond])
ok("texte du PDF lisible (titre, accents, légende)", all(s in t1 for s in ("Filière SPANC-0012", "Légende", "Dessiné par SPANC", "Regard de répartition", "Schéma indicatif, sans valeur de plan de récolement", "Échelle 1/", "Ouvrages projetés : 1")), repr(t1[:80]))
ok("texte du PDF : étiquettes de la carte", "4,5 m³" in t1)
ok("la voisine n'apparaît pas", not any(s in t1 for s in ("9,75", "iphon", "VOISINE", "Fosse septique", "fosse_septique")))
contour = next(l for l in p1.itemById("carte").layers() if "layername=anc_contour" in l.source())
ok("contours : ceux de la filière seulement", len(list(contour.getFeatures())) == 1)
e = p1.itemById("carte").extent()
ok("la voisine est bien dans le cadre (essai utile)", e.xMinimum() < X + 2 < e.xMaximum() and e.yMinimum() < Y - 8 < e.yMaximum())
for f, n, nb in ((f3, "palette", n3), (f3b, "tous", n3b)):
    for portrait in ((False, True) if n == "palette" else (False,)):
        p, _i, t = essai(n, f, portrait, png=1600)
        legs = [i for i in p.items() if getattr(i, "id", lambda: "")() == "legende"]
        ok("%s : une ligne de légende par type" % n, len(legs) == nb, "%d / %d" % (len(legs), nb))
essai("haute", f4); essai("haute", f4, True)
essai("vide", vide)
p, _i, t = essai("longue", f6, commune="Saint-Germain-des-Fossés-sur-la-Rivière-Très-Longue-en-Bourbonnais")
ok("récolement : pas de mention « indicatif »", "indicatif" not in t and "Plan de récolement" in t)
p, _i, _t = essai("coupee", f1, echelle=50)
ok("échelle trop grande : signalée", p.depasse)

def noir(ima, x, y):
    q = QColor(ima.pixel(x, y)); return q.lightness() < 110
def rouge(ima, x, y):
    q = QColor(ima.pixel(x, y)); return q.red() > 150 and q.green() < 90 and q.blue() < 90
for portrait, ech in ((False, 200), (True, 250)):
    p, ima, _t = essai("echelle%d" % ech, f5, portrait, ech, png=2970 if not portrait else 2100)
    px = 10.0   # pixels par mm
    zone = p.itemById("carte").sceneBoundingRect()
    pts = [(x, y) for y in range(int(20 * px), int((zone.bottom() - 12) * px)) for x in range(int(9 * px), int((zone.right() - 1) * px)) if rouge(ima, x, y)]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    long_mm = (max(xs) - min(xs) + 1 - (max(ys) - min(ys) + 1)) / px   # les bouts arrondis ajoutent une épaisseur
    reel = long_mm * ech / 1000
    ok("échelle 1/%d : la conduite de 20 m mesure %.2f m sur l'image" % (ech, reel), abs(reel / 20 - 1) < .01)
    b = p.itemById("barre"); y = int((b.pos().y() + .2) * px); x = int(b.pos().x() * px) + 1
    a = z = x
    while noir(ima, a - 1, y): a -= 1
    while noir(ima, z + 1, y): z += 1
    metres = (z - a + 1) / px * ech / 1000
    voulu = next(int(s.split()[0]) for s in [i.text() for i in p.items() if hasattr(i, "text")] if re.fullmatch(r"\d+ m", s))
    ok("barre d'échelle : %d m annoncés, %.2f m mesurés" % (voulu, metres), abs(metres / voulu - 1) < .02)

ok("couches d'origine inchangées (filtre, étiquettes, nombre, style)", photo() == avant, str([t for t in avant if avant[t] != photo()[t]]))
ok("projet de l'utilisateur inchangé", len(QgsProject.instance().mapLayers()) == n_projet)

# fenêtre
w = P.FenetrePlan(m, f1, "Commune fictive", [fond]); w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen); w.show(); app.processEvents()
w.grab().save(str(sortie / ("fenetre_q%d.png" % V)))
ok("fenêtre : hauteur et largeur", w.height() <= 640 and w.width() <= 700 and w.minimumSizeHint().height() <= 640, "%dx%d, mini %d" % (w.width(), w.height(), w.minimumSizeHint().height()))
for i in (1, 2, 5):
    w.echelle.setCurrentIndex(i); w.format.setCurrentIndex(i % 2); app.processEvents()
    ok("fenêtre : choix %s" % w.echelle.currentText(), w.plan is not None and (i == 0 or w.plan.echelle == w.echelle.currentData()) and w.plan.portrait == bool(i % 2), w.message.text()[:60])
w.echelle.setCurrentIndex(1); w.format.setCurrentIndex(1); app.processEvents()
w.grab().save(str(sortie / ("fenetre_portrait_q%d.png" % V)))
w.enregistrer_pdf(str(sortie / ("fenetre_q%d.pdf" % V)))
ok("fenêtre : PDF enregistré", (sortie / ("fenetre_q%d.pdf" % V)).stat().st_size > 5000)
demandes = []
def faux_dialogue(parent, titre, propose, filtre):
    demandes.append(propose)
    return str(sortie / ("choisi_q%d" % V)), filtre
vrai, P.QFileDialog.getSaveFileName = P.QFileDialog.getSaveFileName, faux_dialogue
questions, reponse = [], [P.QMessageBox.StandardButton.Yes]
question, P.QMessageBox.question = P.QMessageBox.question, lambda *z: (questions.append(z[2]), reponse[0])[1]
w.enregistrer.click(); w.enregistrer.click()
choisi = sortie / ("choisi_q%d.pdf" % V); choisi.write_bytes(b"ancien"); reponse[0] = P.QMessageBox.StandardButton.No; questions.clear(); w.enregistrer.click()
ok("fenêtre : « Non » garde l'ancien fichier", choisi.read_bytes() == b"ancien" and len(questions) == 1, str(questions))
P.QMessageBox.question = question
P.QFileDialog.getSaveFileName = vrai
ok("fenêtre : nom proposé, suffixe .pdf, dossier gardé", demandes[0].endswith("Filiere_SPANC-0012.pdf") and (sortie / ("choisi_q%d.pdf" % V)).exists() and Path(demandes[1]).parent == sortie, str(demandes))
ok("projet de l'utilisateur toujours inchangé", photo() == avant and len(QgsProject.instance().mapLayers()) == n_projet)

# serveur de fond très lent : la fenêtre s'ouvre quand même tout de suite, QGIS reste libre, puis le fond arrive
import http.server, threading
from qgis.PyQt.QtCore import QBuffer, QIODevice, QTimer
from qgis.PyQt.QtGui import QImage
from qgis.core import QgsRasterLayer
rouge = QImage(256, 256, QImage.Format.Format_RGB32); rouge.fill(QColor(200, 40, 40)); tampon = QBuffer(); tampon.open(QIODevice.OpenModeFlag.WriteOnly); rouge.save(tampon, "PNG"); tuile = bytes(tampon.data())
class Lent(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(3); self.send_response(200); self.send_header("Content-Type", "image/png"); self.send_header("Content-Length", str(len(tuile))); self.end_headers(); self.wfile.write(tuile)
    def log_message(self, *a): pass
serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Lent); threading.Thread(target=serveur.serve_forever, daemon=True).start()
lent = QgsRasterLayer("type=xyz&url=http://127.0.0.1:%d/{z}/{x}/{y}.png&zmin=0&zmax=19" % serveur.server_port, "Fond lent", "wms"); assert lent.isValid()
t0 = time.time(); P.FenetrePlan(m, f1, "Commune fictive", [fond]); sans = time.time() - t0
t0 = time.time(); w = P.FenetrePlan(m, f1, "Commune fictive", [fond, lent]); ouverte = time.time() - t0; app.processEvents()
ok("serveur lent : pas plus long à ouvrir que sans fond en ligne", ouverte < sans + 1 and w.en_charge and w.plan is not None and "Chargement" in w.message.text() and not w.enregistrer.isEnabled(), "%.1f s, contre %.1f s" % (ouverte, sans))
trou, dernier = 0, time.time()
while w.en_charge and time.time() - t0 < 50:
    app.processEvents(); trou, dernier = max(trou, time.time() - dernier), time.time(); time.sleep(.01)
rougeatre = lambda im: sum(QColor(im.pixel(x, y)).red() > 150 and QColor(im.pixel(x, y)).green() < 90 for x in range(0, im.width(), 20) for y in range(0, im.height(), 20)) / (im.width() * im.height() / 400)
ok("serveur lent : le fond arrive, QGIS n'est pas bloqué", not w.en_charge and w.enregistrer.isEnabled() and rougeatre(P.image(w.plan, 1000)) > .4 and trou < 1.5, "%.1f s en tout, %.1f s de blocage au plus, %.0f %% de fond" % (time.time() - t0, trou, 100 * rougeatre(P.image(w.plan, 1000))))
w.enregistrer_pdf(str(sortie / "lent.pdf")); t_ = texte_pdf(sortie / "lent.pdf"); ok("PDF avec fond : texte lisible et mention du plugin", "Réalisé avec le plugin" in t_ and "QGIS SchémANC" in t_ and "4,5 m³" in t_ and "Fond lent" in t_, "%d ko" % ((sortie / "lent.pdf").stat().st_size // 1024))
w.format.setCurrentIndex(1); ok("nouveau choix : le fond se recharge", w.en_charge); t0 = time.time(); w.reject(); ok("fermer pendant le chargement : sans attendre", time.time() - t0 < .5 and not w.en_charge); del w
while P._en_cours and time.time() - t0 < 20: app.processEvents(); time.sleep(.02)
ok("aucun rendu oublié", not P._en_cours)
osm = QgsRasterLayer("type=xyz&url=http://127.0.0.1:9/osm/{z}/{x}/{y}.png", "OSM", "wms"); lui = QgsRasterLayer("type=xyz&url=http://127.0.0.1:9/{z}/{x}/{y}.png", "Ortho du département", "wms")
ok("sources citées", P.credits([osm, lui, osm]) == ["© contributeurs OpenStreetMap", "Ortho du département"], P.credits([osm, lui, osm]))
ign = lambda couche: QgsRasterLayer("type=xyz&url=https://data.geopf.fr/wmts?LAYER%%3D%s%%26TILEMATRIX%%3D{z}%%26TILECOL%%3D{x}%%26TILEROW%%3D{y}&zmin=0&zmax=19" % couche, couche, "wms")
cadastre, photo_ = ign("CADASTRALPARCELS.PARCELLAIRE_EXPRESS"), ign("ORTHOIMAGERY.ORTHOPHOTOS")
for nom, couches, attendu in (("cadastre seul", [cadastre], ["cadastre (DGFiP / IGN)"]), ("photo seule", [photo_], ["© IGN, Géoplateforme"]),
                              ("cadastre et photo", [cadastre, photo_], ["cadastre (DGFiP / IGN)", "© IGN, Géoplateforme"])):
    ok("source IGN : " + nom, P.credits(couches) == attendu, P.credits(couches))
page = P.faire_plan(m, f1, "Commune fictive", [], sources=[cadastre])      # gardée : sinon ses textes sont détruits
pied = [i.text() for i in page.items() if hasattr(i, "text") and i.text().startswith("Fond")]
ok("bas de page : le fond est nommé cadastre", pied == ["Fond : cadastre (DGFiP / IGN)"], pied)
print(Qgis.QGIS_VERSION, "(projet.py : %s)" % ("réel" if VRAI_PROJET else "bouchon"), ":", "%d essai(s) ratés" % len(rates) if rates else "tout est bon")
sys.stdout.flush(); os._exit(bool(rates))
