# -*- coding: utf-8 -*-
"""Essai des gestes à la souris et au clavier sur une vraie carte, sans fenêtre visible : python-qgis essais/essai_outils.py <dossier de sortie>."""
import math, os, shutil, sys
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE.parent))
from qgis.core import Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsProject, QgsRectangle, QgsVectorLayer
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, Qt
from qgis.PyQt.QtGui import QMouseEvent
from qgis.PyQt.QtTest import QTest
app = QgsApplication([], True); app.initQgis()
from qgis.PyQt.QtGui import QFontDatabase
for f in ("segoeui", "segoeuib", "arial", "arialbd"): QFontDatabase.addApplicationFont("C:/Windows/Fonts/%s.ttf" % f)
from SchemANC import catalogue as c, gestes as g
from SchemANC.magasin import Magasin
from SchemANC.outils import OutilDessin
sortie = Path(sys.argv[1]); sortie.mkdir(parents=True, exist_ok=True)
gpkg = sortie / "outils.gpkg"
for x in sortie.glob("outils.gpkg*"): x.unlink()
shutil.copy(c.MODELE, gpkg)
couches = {t: QgsVectorLayer("%s|layername=%s" % (gpkg, t), t, "ogr") for t in c.TABLES}
m = Magasin(couches); fi = g.nouvel_id(); X, Y = 732000.0, 6560000.0
m.appliquer([(None, {"table": c.FILIERE, "id": fi, "v": dict(id=fi, numero="F-1", nature_plan="schema_indicatif", insee_commune="03066"), "pts": [(X, Y)]})], "Nouvelle")
rates = []
def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail)
    if not vrai: rates.append(nom)
def jouer(epsg):
    print("--- carte en EPSG:%d" % epsg)
    k = QgsMapCanvas(); k.resize(900, 600); k.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:%d" % epsg)); k.setLayers([l for t, l in couches.items() if t != c.FILIERE])
    o = OutilDessin(k); k.show()
    from qgis.core import QgsCoordinateTransform
    tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:2154"), k.mapSettings().destinationCrs(), QgsProject.instance())
    k.setExtent(tr.transformBoundingBox(QgsRectangle(X - 30, Y - 20, X + 30, Y + 20)))
    refus = []
    def ecrire(ops, lib): m.appliquer(ops, lib)
    def recharge(): o.charger(fi, m.objets(fi))
    o.geste.connect(ecrire); m.change.connect(recharge); o.annuler.connect(m.annuler); o.retablir.connect(m.retablir)
    k.setMapTool(o); recharge(); app.processEvents()
    px = lambda xy: QPoint(round(o._ecran(xy).x()), round(o._ecran(xy).y()))
    v = k.viewport()
    def bouge(p, b=Qt.MouseButton.NoButton):
        QApplicationEnvoi(QEvent.Type.MouseMove, p, Qt.MouseButton.NoButton, b)
    def QApplicationEnvoi(t, p, b, bs):
        app.sendEvent(v, QMouseEvent(t, QPointF(p), QPointF(v.mapToGlobal(p)), b, bs, maj[0])); app.processEvents()
    def clic(p, b=Qt.MouseButton.LeftButton):
        bouge(p); QApplicationEnvoi(QEvent.Type.MouseButtonPress, p, b, b); QApplicationEnvoi(QEvent.Type.MouseButtonRelease, p, b, Qt.MouseButton.NoButton)
    maj = [Qt.KeyboardModifier.NoModifier]
    def tire(a, b, fin=True):
        QApplicationEnvoi(QEvent.Type.MouseButtonPress, a, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        for i in range(1, 6): bouge(QPoint(a.x() + (b.x() - a.x()) * i // 5, a.y() + (b.y() - a.y()) * i // 5), Qt.MouseButton.LeftButton)
        if fin: QApplicationEnvoi(QEvent.Type.MouseButtonRelease, b, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    def double(p):
        clic(p); QApplicationEnvoi(QEvent.Type.MouseButtonDblClick, p, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton); QApplicationEnvoi(QEvent.Type.MouseButtonRelease, p, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    touche = lambda t, mod=Qt.KeyboardModifier.NoModifier: (QTest.keyClick(k, t, mod), app.processEvents())
    ob = lambda: m.objets(fi)
    def photo(nom): k.refresh(); k.waitWhileRendering(); app.processEvents(); k.grab().save(str(sortie / ("%s_%d_%d.png" % (nom, epsg, Qgis.QGIS_VERSION_INT))))
    o.regler("ouvrage", ("anc_pretraitement", "fosse_toutes_eaux")); bouge(px((X - 15, Y))); ok("aperçu de la pose", len(o._apercu) == 1); clic(px((X - 15, Y)))
    fosse = o.sel; ok("fosse posée et choisie", len(ob()) == 1 and fosse == ob()[0]["id"] and math.dist(ob()[0]["pts"][0], (X - 15, Y)) < 0.2)
    o.regler("ouvrage", ("anc_regard", "visite")); clic(px((X, Y + 3))); reg = o.sel
    o.regler("ouvrage", ("anc_traitement", "tranchees_epandage")); clic(px((X + 16, Y - 4))); tr_ = o.sel
    de = lambda i: next((z for z in ob() if z["id"] == i), None); port = lambda i, n: g.ports(de(i))[n][1:]
    dec = lambda p, a, b: QPoint(p.x() + a, p.y() + b)
    o.regler("conduite", ("anc_canalisation", "eaux_usees")); clic(dec(px(port(fosse, 1)), 4, 3)); clic(px((X - 7, Y - 6))); bouge(dec(px(port(reg, 0)), -4, 2)); photo("trace"); clic(dec(px(port(reg, 0)), -4, 2)); k1 = o.sel
    ok("conduite accrochée aux deux bouts, finie toute seule", de(k1) and len(de(k1)["pts"]) == 3 and de(k1)["v"]["id_debut"] == fosse and de(k1)["v"]["id_fin"] == reg and math.dist(de(k1)["pts"][0], port(fosse, 1)) < 1e-4)
    clic(px(port(reg, 1))); clic(px(port(tr_, 0))); k2 = o.sel
    clic(px((X - 7, Y + 12))); mil = [(a + b) / 2 for a, b in zip(de(k1)["pts"][0], de(k1)["pts"][1])]; clic(px(mil)); k3 = o.sel
    ok("piquage", len(de(k1)["pts"]) == 4 and math.dist(de(k3)["pts"][-1], de(k1)["pts"][1]) < 1e-4)
    n = len(ob()); clic(px((X + 5, Y + 15))); clic(px((X + 9, Y + 15))); touche(Qt.Key.Key_Backspace); ok("retour arrière enlève un point", len(o._trace) == 1); touche(Qt.Key.Key_Escape); ok("échap abandonne le tracé", len(ob()) == n and not o._trace)
    clic(px((X + 5, Y + 15))); double(px((X + 12, Y + 15))); k4 = o.sel; ok("double-clic termine une conduite libre", len(ob()) == n + 1 and len(de(k4)["pts"]) == 2)
    clic(px((X + 5, Y + 17))); clic(px((X + 12, Y + 18))); clic(px((X + 12, Y + 18)), Qt.MouseButton.RightButton); ok("clic droit termine", len(ob()) == n + 2); m.annuler()
    o.regler("selection"); clic(px((X - 15, Y))); ok("clic choisit la fosse", o.sel == fosse); av = de(fosse)
    tire(px((X - 15, Y)), px((X - 18, Y + 8)), False); photo("glisse"); QApplicationEnvoi(QEvent.Type.MouseButtonRelease, px((X - 18, Y + 8)), Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    ok("glisser déplace, la conduite suit", math.dist(de(fosse)["pts"][0], (X - 18, Y + 8)) < 0.3 and math.dist(de(k1)["pts"][0], port(fosse, 1)) < 1e-4)
    q = o._poignee(de(fosse)); cx = o._ecran(de(fosse)["pts"][0]); tire(QPoint(round(q.x()), round(q.y())), QPoint(round(cx.x() + 60), round(cx.y())))
    ok("la poignée tourne", abs(de(fosse)["v"]["rotation"] - 90) <= 5 and math.dist(de(k1)["pts"][0], port(fosse, 1)) < 1e-4, de(fosse)["v"]["rotation"]); photo("tourne")
    touche(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier); touche(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier); ok("Ctrl+Z deux fois", de(fosse) == av); touche(Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier); ok("Ctrl+Y", de(fosse) != av); m.annuler()
    ok("seul un vrai glissement déplace", (tire(px((X - 15, Y)), dec(px((X - 15, Y)), 3, 1)), de(fosse) == av)[1])
    a, b = de(k2)["pts"]; clic(px([(u + w) / 2 for u, w in zip(a, b)])); ok("clic choisit la conduite", o.sel == k2); double(px([(u + w) / 2 for u, w in zip(a, b)])); ok("double-clic ajoute un coude", len(de(k2)["pts"]) == 3)
    s = de(k2)["pts"][1]; tire(px(s), px((s[0], s[1] - 5))); ok("glisser un coude", math.dist(de(k2)["pts"][1], (s[0], s[1] - 5)) < 0.3); photo("coude")
    clic(px(de(k2)["pts"][1]), Qt.MouseButton.RightButton); ok("clic droit enlève le coude", len(de(k2)["pts"]) == 2)
    av_r, av_t, p = de(reg)["pts"][0], de(tr_)["pts"][0], de(k2)["pts"][-1]
    clic(px([(u + w) / 2 for u, w in zip(*de(k2)["pts"])])); tire(px(p), px((p[0] + 2, p[1] - 3)))
    ok("tirer le bout emmène l'ouvrage", math.dist(de(tr_)["pts"][0], (av_t[0] + 2, av_t[1] - 3)) < 0.3 and de(k2)["v"]["id_fin"] == tr_ and math.dist(de(k2)["pts"][-1], port(tr_, 0)) < 1e-4 and de(reg)["pts"][0] == av_r and o.sel == k2)
    m.annuler(); p = de(k2)["pts"][-1]; maj[0] = Qt.KeyboardModifier.ShiftModifier; tire(px(p), px((p[0] - 3, p[1] + 8))); maj[0] = Qt.KeyboardModifier.NoModifier
    ok("avec Maj, le bout se détache", de(k2)["v"]["id_fin"] is None and de(tr_)["pts"][0] == av_t and math.dist(de(k2)["pts"][-1], (p[0] - 3, p[1] + 8)) < 0.3); m.annuler()
    clic(px((X + 16, Y + 2))); ok("cliquer dans le vide au-dessus des tranchées ne choisit rien", o.sel is None)
    e0 = k.extent().center(); tire(px((X + 20, Y + 10)), px((X + 10, Y + 10))); ok("glisser le fond déplace la carte", k.extent().center().distance(e0) > 1); k.setExtent(tr.transformBoundingBox(QgsRectangle(X - 30, Y - 20, X + 30, Y + 20))); app.processEvents()
    clic(px((X - 15, Y))); touche(Qt.Key.Key_Delete); ok("Suppr efface, la conduite reste sans lien", de(fosse) is None and de(k1)["v"]["id_debut"] is None)
    p0 = de(k1)["pts"][0]; o.regler("ouvrage", ("anc_dispositif_agree", "microstation")); t = c.TYPES["anc_dispositif_agree", "microstation"]; clic(dec(px((p0[0] - t.taille * .44, p0[1])), 5, 4)); ms = o.sel
    ok("un ouvrage posé près d'un bout libre s'y colle et s'y relie", de(k1)["v"]["id_debut"] == ms and math.dist(de(k1)["pts"][0], port(ms, 1)) < 0.002); photo("remplace")
    o.regler("ouvrage", ("anc_pretraitement", "fosse_toutes_eaux")); clic(px((X - 18, Y - 12))); f2 = o.sel
    o.regler("ouvrage", ("anc_ventilation", "primaire")); clic(px((X - 6, Y - 2))); vp = o.sel
    haut = g.pourtour(de(f2), (X - 17, Y))[1]
    o.regler("conduite", ("anc_canalisation", "ventilation")); clic(dec(px(haut), 0, -3)); clic(px(port(vp, 0))); kv = o.sel
    ok("ventilation tracée depuis le bord de la fosse", de(kv) and de(kv)["v"]["id_debut"] == f2 and de(kv)["v"]["id_fin"] == vp and g.pourtour(de(f2), de(kv)["pts"][0])[0] < 1e-4 and g.port_proche(de(f2), de(kv)["pts"][0], 0.05) is None); photo("ventilation")
    o.regler("selection"); clic(px([(u + w) / 2 for u, w in zip(*de(kv)["pts"])])); bas = g.pourtour(de(f2), (X - 19, Y - 30))[1]; tire(px(de(kv)["pts"][0]), dec(px(bas), 0, 3))
    ok("son bout glisse sur le bord de la fosse", g.pourtour(de(f2), de(kv)["pts"][0])[0] < 1e-4 and math.dist(de(kv)["pts"][0], bas) < 0.3 and de(kv)["v"]["id_debut"] == f2, (de(kv)["pts"][0], bas))
    k.unsetMapTool(o); o.fermer(); m.change.disconnect(recharge)
    while m.peut_annuler and m.peut_annuler != "Nouvelle": m.annuler()
    ok("tout s'annule", not ob())
for e in (2154, 3857): jouer(e)
print(Qgis.QGIS_VERSION, ":", "%d essai(s) ratés" % len(rates) if rates else "tout est bon")
sys.stdout.flush(); os._exit(bool(rates))
