# -*- coding: utf-8 -*-
"""Essai du socle, sans fenêtre : python-qgis essais/essai_socle.py <dossier de sortie>. Tout se passe sur une copie du modèle."""
import math, os, shutil, sys
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RACINE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RACINE.parent), str(RACINE / "format")]
from qgis.core import Qgis, QgsApplication, QgsMapRendererCustomPainterJob, QgsMapSettings, QgsRectangle, QgsVectorLayer
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor, QImage, QPainter
app = QgsApplication([], False); app.initQgis()
from SchemANC import catalogue as c, gestes as g
from SchemANC.magasin import ErreurMagasin, Magasin
sortie = Path(sys.argv[1]); sortie.mkdir(parents=True, exist_ok=True)
gpkg = sortie / "socle.gpkg"
for x in sortie.glob("socle.gpkg*"): x.unlink()
shutil.copy(c.MODELE, gpkg)
couches = {t: QgsVectorLayer("%s|layername=%s" % (gpkg, t), t, "ogr") for t in c.TABLES}
rates = []
def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail)
    if not vrai: rates.append(nom)
ok("couches valides", all(l.isValid() for l in couches.values()))
ok("styles chargés", all(l.renderer().type() != "singleSymbol" for t, l in couches.items() if t not in (c.FILIERE, c.CONTOUR)), str({t: l.renderer().type() for t, l in couches.items()}))
m = Magasin(couches)
fi = g.nouvel_id()
m.appliquer([(None, {"table": c.FILIERE, "id": fi, "v": dict(id=fi, numero="F-1", nature_plan="schema_indicatif", dessine_par="bureau_etudes", organisme="Bureau fictif", date_dessin="2026-03-10", insee_commune="03066"), "pts": [(732000.0, 6560000.0)]})], "Nouvelle filière")
ob = lambda: m.objets(fi)
photo = lambda: sorted(((o["table"], o["id"], sorted((k, str(v)) for k, v in o["v"].items()), str([(round(x, 5), round(y, 5)) for a in (o.get("anneaux") or [o["pts"]]) for x, y in a])) for o in ob()), key=lambda z: z[:2])
def pose(table, code, x, y, **v):
    ops = g.poser(fi, table, code, (x, y), "projete", **v); m.appliquer(ops, "Poser"); return ops[0][1]["id"]
de = lambda i: next(o for o in ob() if o["id"] == i)
acc = lambda i, n: {"xy": g.ports(de(i))[n][1:], "ouvrage": i, "port": n}
def trace(pts, code="eaux_usees"):
    ops = g.tracer(ob(), fi, code, pts, "projete"); m.appliquer(ops, "Tracer"); return next(b["id"] for a, b in ops if a is None)
X, Y = 732000.0, 6560000.0
fosse = pose("anc_pretraitement", "fosse_toutes_eaux", X, Y, volume_m3=3.0)
reg = pose("anc_regard", "visite", X + 10, Y)
tr = pose("anc_traitement", "tranchees_epandage", X + 30, Y)
k1 = trace([acc(fosse, 1), acc(reg, 0)]); k2 = trace([acc(reg, 1), {"xy": (X + 14, Y + 2)}, acc(tr, 0)])
con = g.nouvel_id(); m.appliquer([(None, {"table": c.CONTOUR, "id": con, "v": dict(id=con, id_ouvrage=fosse), "anneaux": [[(X - 2, Y - 1), (X + 2, Y - 1), (X + 2, Y + 1), (X - 2, Y + 1), (X - 2, Y - 1)]]})], "Contour")
tenu = lambda k, i, o, n: math.dist(de(k)["pts"][i], g.ports(de(o))[n][1:]) < 0.001
base = photo()
m.appliquer(g.transformer(ob(), fosse, xy=(X + 1, Y + 3), rotation=30.0), "Déplacer et tourner")
ok("la conduite suit la fosse déplacée et tournée", tenu(k1, 0, fosse, 1) and tenu(k1, -1, reg, 0))
ok("le contour suit", abs(de(con)["anneaux"][0][0][0] - g.vers_carte(de(fosse), -2 / g.taille(de(fosse)), -1 / g.taille(de(fosse)))[0]) < 0.001)
m.appliquer(g.transformer(ob(), fosse, taille_m=6.0), "Agrandir"); ok("la conduite suit l'agrandissement", tenu(k1, 0, fosse, 1))
m.appliquer(g.modifier(ob(), reg, type="te_visite"), "Changer le type"); ok("la conduite suit le changement de type", tenu(k1, -1, reg, 0) and tenu(k2, 0, reg, 1))
xy = ((de(k1)["pts"][0][0] + de(k1)["pts"][1][0]) / 2, (de(k1)["pts"][0][1] + de(k1)["pts"][1][1]) / 2)
k3 = trace([{"xy": (X + 5, Y + 12)}, {"xy": xy, "conduite": k1, "segment": 0}])
ok("piquage : sommet commun, sans lien", len(de(k1)["pts"]) == 3 and math.dist(de(k1)["pts"][1], de(k3)["pts"][-1]) < 0.001 and de(k3)["v"]["id_fin"] is None)
m.appliquer(g.deplacer_sommet(ob(), k1, 1, {"xy": (X + 6, Y + 5)}), "Coude"); ok("la conduite piquée suit le coude", math.dist(de(k1)["pts"][1], de(k3)["pts"][-1]) < 0.001)
# bout tenu tiré : l'ouvrage suit
bac = pose("anc_pretraitement", "bac_a_graisse", X + 50, Y)
ka = trace([{"xy": (X + 40, Y + 4)}, {"xy": (X + 44, Y)}, acc(bac, 0)]); kb = trace([acc(bac, 1), {"xy": (X + 60, Y)}])
av_a, av_b, p = list(de(ka)["pts"]), list(de(kb)["pts"]), de(ka)["pts"][-1]
porte, ops = g.tirer_bout(ob(), ka, 2, (p[0] + 2, p[1] - 3)); m.appliquer(ops, "Déplacer")
ok("tirer le bout emmène le bac", porte == bac and math.dist(de(bac)["pts"][0], (X + 52, Y - 3)) < 0.001)
ok("les deux conduites restent reliées", tenu(ka, -1, bac, 0) and tenu(kb, 0, bac, 1) and de(ka)["v"]["id_fin"] == bac and de(kb)["v"]["id_debut"] == bac)
ok("les autres points ne bougent pas", de(ka)["pts"][:-1] == av_a[:-1] and de(kb)["pts"][1:] == av_b[1:])
ok("un coude ou un bout libre n'emmène rien", g.tirer_bout(ob(), ka, 1, (X, Y)) is None and g.tirer_bout(ob(), ka, 0, (X, Y)) is None)
libre_b = g.copie(de(kb), id_debut=None)
ok("bout sans lien mais posé sur la sortie : le bac suit aussi", g.tirer_bout([libre_b if o["id"] == kb else o for o in ob()], kb, 0, (X, Y))[0] == bac)
m.appliquer(g.inverser(ob(), k2), "Inverser"); ok("inverser échange les liens", de(k2)["v"]["id_fin"] == reg and de(k2)["v"]["id_debut"] == tr)
m.appliquer(g.supprimer(ob(), fosse), "Supprimer"); ok("supprimer vide le lien et retire le contour", de(k1)["v"]["id_debut"] is None and not [o for o in ob() if o["table"] == c.CONTOUR])
fin, n = photo(), 0
while photo() != base and n < 20: m.annuler(); n += 1
ok("tout annuler revient à l'état de départ", photo() == base, "%d gestes" % n)
for _ in range(n): m.retablir()
ok("tout rétablir revient à la fin", photo() == fin)
for _ in range(n): m.annuler()
# panne au milieu d'un geste : id en double sur la deuxième opération
mauvais = g.poser(fi, "anc_regard", "visite", (X, Y + 20), "vu") + [(None, dict(de(fosse)))]
try: m.appliquer(mauvais, "Panne"); passe = True
except ErreurMagasin as e: passe = False; print("     message :", str(e)[:120])
ok("panne au milieu : rien n'est écrit", not passe and photo() == base)
couches["anc_regard"].startEditing()
try: m.appliquer(g.transformer(ob(), reg, rotation=5.0), "x"); passe = True
except ErreurMagasin as e: passe = False; print("     message :", e)
couches["anc_regard"].rollBack(); ok("refus si une couche est en édition", not passe and photo() == base)
m.appliquer(g.transformer(ob(), reg, rotation=90.0), "Tourner"); l = couches["anc_regard"]; f = next(l.getFeatures()); l.dataProvider().changeAttributeValues({f.id(): {l.fields().indexOf("rotation"): 45.0}})
try: m.annuler(); passe = True
except ErreurMagasin as e: passe = False
ok("refus d'annuler si l'objet a changé ailleurs", not passe and de(reg)["v"]["rotation"] == 45.0)
l.dataProvider().changeAttributeValues({f.id(): {l.fields().indexOf("rotation"): 0.0}})
# icône dessinée contre ports calculés, à 30°, et à -30° pour vérifier que l'essai sait échouer
def encre(o, angle):
    """Part des ports de l'objet, calculés à cet angle, qui tombent sur le bord de l'icône."""
    x, y = o["pts"][0]; r = g.taille(o); px = 600; e = px / (2 * r)
    s = QgsMapSettings(); s.setLayers([couches[o["table"]]]); s.setOutputSize(QSize(px, px)); s.setOutputDpi(96); s.setBackgroundColor(QColor("white"))
    s.setDestinationCrs(couches[o["table"]].crs()); s.setExtent(QgsRectangle(x - r, y - r, x + r, y + r))
    im = QImage(QSize(px, px), QImage.Format.Format_ARGB32); im.fill(QColor("white")); p = QPainter(im); j = QgsMapRendererCustomPainterJob(s, p); j.start(); j.waitForFinished(); p.end(); im.save(str(sortie / ("icone_%s_%s.png" % (o["v"]["type"], Qgis.QGIS_VERSION_INT))))
    n, pts = 0, g.ports(g.copie(o, rotation=angle))
    for _g, a, b in pts:
        i, h = (a - x + r) * e, (y + r - b) * e
        n += any(QColor(im.pixel(int(i + u), int(h + w))).lightness() < 200 for u in range(-6, 7) for w in range(-6, 7) if 0 <= i + u < px and 0 <= h + w < px)
    return n, len(pts)
for table, code in (("anc_pretraitement", "fosse_toutes_eaux"), ("anc_traitement", "patte_d_araignee"), ("anc_dispositif_agree", "microstation")):
    i = pose(table, code, X + 200 + 60 * len(rates) + hash(code) % 7, Y + 300 + c.OUVRAGES.index(table) * 60, rotation=30.0); o = de(i); a, b = encre(o, 30.0), encre(o, -30.0)
    ok("ports sur l'icône à 30° : %s" % code, a[0] == a[1] and b[0] < b[1], "%s ; témoin à -30° : %s" % (a, b)); m.annuler()
# échange
import gpkg_vers_gml, gml_vers_gpkg
for l in couches.values(): l.dataProvider().reloadData()
gml = sortie / "socle.gml"; print("     export :", gpkg_vers_gml.convertir(gpkg, gml, "SchémANC"))
(sortie / "retour.gpkg").unlink(missing_ok=True); ok("le GML se relit", gml_vers_gpkg.convertir(gml, sortie / "retour.gpkg", c.MODELE) == 7, "")
print(Qgis.QGIS_VERSION, ":", "%d essai(s) ratés" % len(rates) if rates else "tout est bon")
sys.stdout.flush(); os._exit(bool(rates))
