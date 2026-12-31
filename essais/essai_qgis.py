# -*- coding: utf-8 -*-
"""Essai complet dans le vrai programme QGIS : qgis --profiles-path <temporaire> --code essais/essai_qgis.py. Dossier de sortie dans la variable SCHEMANC_ESSAI.

Le script joue l'utilisateur : boutons du panneau, clics sur la carte, touches du clavier.
"""
import math, os, sys, traceback
from pathlib import Path
from qgis.core import Qgis, QgsApplication, QgsProject, QgsSettings
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from qgis.PyQt.QtGui import QMouseEvent
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QApplication, QFileDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QToolButton
from qgis.utils import iface
sortie = Path(os.environ["SCHEMANC_ESSAI"]); sortie.mkdir(parents=True, exist_ok=True)
journal = open(str(sortie / "journal.txt"), "w", encoding="utf-8", buffering=1)
rates = []
def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail, file=journal)
    if not vrai: rates.append(nom)
RACINE = Path(os.environ["SCHEMANC_RACINE"])
sys.path.insert(0, str(RACINE.parent))
attendre = lambda ms: QTest.qWait(ms)
def jusqu_a(vrai, ms=8000):
    for _ in range(ms // 50):
        if vrai(): return True
        attendre(50)
    return bool(vrai())

fautes = []      # erreurs Python levées dans un signal : QGIS les affiche, un essai ordinaire ne les voit pas
def essai():
    sys.excepthook = lambda t, v, tb: (fautes.append(repr(v)), print("".join(traceback.format_exception(t, v, tb)), file=journal))
    import SchemANC
    from SchemANC import catalogue as c, gestes as g, panneau, plan, projet
    for x in list(sortie.glob("*.gpkg*")) + list(sortie.glob("*.gml")) + list(sortie.glob("*.pdf")): x.unlink()
    fen = iface.mainWindow(); fen.resize(1366, 700); fen.show(); attendre(300)
    pl = SchemANC.classFactory(iface); pl.initGui()
    QgsSettings().remove("schemanc")
    QgsSettings().setValue("schemanc/dossier", str(sortie))
    panneau.demander_reglages = lambda p, a: dict(redacteur="Seraf", organisme="Bureau fictif", metier="bureau_etudes")
    panneau.demander_signer, panneau.demander_meme, panneau.montrer_notes = lambda pa, s: "sans", lambda pa, n: "remplacer", lambda pa, t, n: None
    chemins = {}
    QFileDialog.getSaveFileName = staticmethod(lambda p, t, d, f: (chemins.get("ecrire") or d, f))
    QFileDialog.getOpenFileName = staticmethod(lambda p, t, d, f: (chemins["lire"], f))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    photo = lambda nom: (attendre(200), k.waitWhileRendering(), attendre(100), fen.grab().save(str(sortie / ("%s.png" % nom))))
    pl.action.trigger(); attendre(300); p, o, k = pl.panneau, pl.outil, iface.mapCanvas()
    ok("le panneau s'ouvre", p.isVisible() and p.width() <= 420, "%d x %d" % (p.width(), p.height())); photo("1_accueil")
    def bouton(texte, dans=None):
        for b in (dans or p).findChildren(QPushButton) + (dans or p).findChildren(QToolButton):
            if b.isVisible() and texte in b.text().replace("&", ""): return b
        raise AssertionError("bouton absent : " + texte)
    appuie = lambda texte, dans=None: (QTest.mouseClick(bouton(texte, dans), Qt.MouseButton.LeftButton), attendre(80))
    v = k.viewport()
    def envoie(t, q, b, bs): QApplication.sendEvent(v, QMouseEvent(t, QPointF(q), QPointF(v.mapToGlobal(q)), b, bs, Qt.KeyboardModifier.NoModifier)); QApplication.processEvents()
    G, R = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    def clic(q): envoie(QEvent.Type.MouseMove, q, R, R); envoie(QEvent.Type.MouseButtonPress, q, G, G); envoie(QEvent.Type.MouseButtonRelease, q, G, R); attendre(30)
    px = lambda xy: QPoint(round(o._ecran(xy).x()), round(o._ecran(xy).y()))
    def tire(a, b):
        envoie(QEvent.Type.MouseButtonPress, a, G, G)
        for i in range(1, 6): envoie(QEvent.Type.MouseMove, QPoint(a.x() + (b.x() - a.x()) * i // 5, a.y() + (b.y() - a.y()) * i // 5), R, G)
        envoie(QEvent.Type.MouseButtonRelease, b, G, R); attendre(30)
    def touche(t, m=Qt.KeyboardModifier.NoModifier): QTest.keyClick(QApplication.focusWidget() or k, t, m); attendre(60)
    CTRL = Qt.KeyboardModifier.ControlModifier
    # fichier
    chemins["ecrire"] = str(sortie / "Filières d'essai.gpkg"); appuie("Nouveau projet"); chemins.clear()
    ok("fichier créé et couches ajoutées", pl.magasin is not None and len(pl.magasin.couches) == len(c.TABLES)); ok("projet en Lambert 93", k.mapSettings().destinationCrs().authid() == "EPSG:2154")
    attendre(2500); photo("2_france"); from qgis.gui import QgsLocatorWidget
    print("     recherche de QGIS :", [(f.name(), f.prefix() or f.activePrefix()) for w in fen.findChildren(QgsLocatorWidget) for f in w.locator().filters()], file=journal)
    # filière : emplacement fictif, au milieu d'une commune
    from qgis.core import QgsRectangle
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY
    q = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), QgsCoordinateReferenceSystem("EPSG:2154"), QgsProject.instance()).transform(QgsPointXY(1.8720, 46.1710))    # un bourg quelconque, pour avoir des parcelles
    X, Y = round(q.x()), round(q.y())
    k.setExtent(QgsRectangle(X - 30, Y - 20, X + 30, Y + 20)); attendre(200)
    def remplir():
        d = QApplication.activeModalWidget()
        if d is None: QTimer.singleShot(200, remplir); return
        def suite():
            e = [x for x in d.findChildren(QLineEdit) if x.isVisible()][1]
            print("     commune trouvée :", e.text() or "aucune (réseau ?)", file=journal)
            if not e.text(): e.setText("03001")
            d.grab().save(str(sortie / "2_fiche_filiere.png")); bouton("Créer", d).click()
        QTimer.singleShot(2500, suite)
    appuie("Filière"); ok("outil d'emplacement", o.mode == "point" and p.outils["filiere"].isChecked()); appuie("Sélection"); ok("« Sélection » abandonne l'emplacement", o.mode == "selection" and pl._attente is None); appuie("Filière"); envoie(QEvent.Type.MouseMove, px((X, Y)), R, R); photo("2_emplacement"); QTimer.singleShot(200, remplir); clic(px((X, Y)))
    ok("filière créée", pl.filiere is not None and pl._objet_filiere()["v"]["numero"] == "F-1" and pl._objet_filiere()["v"]["dessine_par"] == "bureau_etudes", o.mode)
    k.setExtent(QgsRectangle(X - 24, Y - 14, X + 36, Y + 14)); attendre(200)
    ok("bandeau : nom du projet", p.nom_projet.text() == "Filières d'essai", p.nom_projet.text()); p.grab().save(str(sortie / "2_panneau.png"))
    # palette
    def poser(famille, court, x, y):
        if o.mode != "ouvrage": appuie("Ouvrage")
        appuie(famille); t = next(t for t in c.TYPES.values() if t.court == court and t.table == next(a for a, b in c.FAMILLES if b == famille))
        b = next(z for z in p.findChildren(panneau.Choix) if z.isVisible() and getattr(z, "type", None) in (t, (t.table, t.code)) or z.isVisible() and t.libelle in (z.toolTip(), z.text(), z.accessibleName())); QTest.mouseClick(b, G); attendre(50)
        ok("palette : %s" % court, o.type == (t.table, t.code), o.type); clic(px((x, y))); return o.sel
    fosse = poser("Prétraitement", "Fosse toutes eaux", X - 12, Y); photo("3_pose")
    rr = poser("Regards", "Regard de répartition", X, Y); tr = poser("Traitement", "Tranchées d'épandage", X + 14, Y); vp = poser("Ventilation", "Ventilation primaire", X - 12, Y + 8)
    de = lambda i: next((z for z in o.objets if z["id"] == i), None); port = lambda i, n: g.ports(de(i))[n][1:]
    ok("quatre ouvrages « Supposé », même en bureau d'études", len(o.objets) == 4 and all(c.etat_de(z) == "suppose" for z in o.objets))
    # conduites
    appuie("Conduite"); ok("canalisation EU choisie d'avance", o.type == ("anc_canalisation", "eaux_usees"))
    clic(px((X - 21, Y))); clic(px(port(fosse, 0))); clic(px(port(fosse, 1))); clic(px(port(rr, 0))); photo("4_conduites"); clic(px(port(rr, 1))); clic(px(port(tr, 0))); k3 = o.sel
    ok("trois conduites accrochées", sum(z["table"] == c.CONDUITE for z in o.objets) == 3 and de(k3)["v"]["id_debut"] == rr and de(k3)["v"]["id_fin"] == tr)
    # ouvrage posé sur une conduite : coupée et reliée, puis tout annulé d'un seul Ctrl+Z
    av = sorted(z["id"] for z in o.objets); neuf = poser("Regards", "Regard", X - 6, Y + 0.3); photo("4_sur_conduite")
    ok("regard posé sur la conduite : coupée et reliée", sum(z["table"] == c.CONDUITE for z in o.objets) == 4 and [z["v"].get(l) == neuf for z in o.objets if z["table"] == c.CONDUITE for l in ("id_debut", "id_fin")].count(True) == 2)
    ks = lambda: [z for z in o.objets if z["table"] == c.CONDUITE]
    appuie("Modifier"); ok("« Modifier » ouvre la fiche de l'objet posé", o.mode == "selection" and o.sel == neuf and "Regard" in " ".join(l.text() for l in p.findChildren(QLabel) if l.isVisible())); photo("4_modifier")
    pl.annuler(); appuie("Effacer"); ok("« Effacer » attend un clic", o.mode == "effacer" and p.outils["effacer"].isChecked()); envoie(QEvent.Type.MouseMove, px((X - 6, Y)), R, R); photo("4_effacer"); clic(px((X - 6, Y))); ok("un clic efface la conduite", len(ks()) == 2); pl.annuler()
    # tuile tirée de la palette jusqu'à la conduite
    appuie("Ouvrage"); appuie("Prétraitement"); tuile = p.tuiles["anc_pretraitement", "prefiltre"]; milieu = tuile.rect().center()
    def souris(t, q, b, bs): QApplication.sendEvent(tuile, QMouseEvent(t, QPointF(q), QPointF(tuile.mapToGlobal(q)), b, bs, Qt.KeyboardModifier.NoModifier)); QApplication.processEvents()
    la = lambda xy: tuile.mapFromGlobal(v.mapToGlobal(px(xy))); souris(QEvent.Type.MouseButtonPress, milieu, G, G)
    for i in range(1, 6): souris(QEvent.Type.MouseMove, milieu + (la((X - 6, Y + 0.5)) - milieu) * i / 5, R, G)
    photo("4_glisser"); ok("glisser depuis la palette : aperçu sur la conduite", len(o._apercu) == 3); souris(QEvent.Type.MouseButtonRelease, la((X - 6, Y + 0.5)), G, R); attendre(100)
    ok("déposer : préfiltre inséré, fiche ouverte", len(ks()) == 4 and o.mode == "selection" and de(o.sel)["v"]["type"] == "prefiltre", (len(ks()), o.mode)); pl.annuler()
    ok("tuile lâchée hors de la carte : rien", (appuie("Ouvrage"), souris(QEvent.Type.MouseButtonPress, milieu, G, G), souris(QEvent.Type.MouseMove, milieu + QPoint(0, 40), R, G), souris(QEvent.Type.MouseButtonRelease, milieu + QPoint(0, 40), G, R), len(o.objets) == len(av))[-1])
    # ouvrage posé à côté, puis glissé sur la conduite
    seul = poser("Regards", "Regard", X - 6, Y - 5); appuie("Modifier"); tire(px((X - 6, Y - 5)), px((X - 6, Y + 0.4))); ok("glisser un ouvrage sur la conduite : inséré", len(ks()) == 4 and [z["v"].get(l) for z in ks() for l in ("id_debut", "id_fin")].count(seul) == 2); pl.annuler(); pl.annuler()
    ok("un seul Ctrl+Z par geste enlève le regard et recolle la conduite", sorted(z["id"] for z in o.objets) == av)
    ok("conduites « Supposé » aussi", all(c.etat_de(z) == "suppose" for z in o.objets))
    # Yoan reprend le dessin de Seraf : seuls le regard qu'il pose et la conduite qu'il modifie sont à son nom
    qui = lambda z: z["v"].get("redacteur"); ok("tout est signé Seraf, du jour", all(qui(z) == "Seraf" and z["v"]["organisme"] == "Bureau fictif" and z["v"]["date_dessin"] for z in o.objets + [pl._objet_filiere()]))
    QgsSettings().setValue("schemanc/redacteur", "Yoan"); QgsSettings().setValue("schemanc/organisme", "Entreprise fictive"); neuf = poser("Regards", "Regard", X - 6, Y + 0.3); appuie("Modifier"); photo("4_yoan"); p.modifie.emit(k3, {"diametre_mm": 125}); attendre(100)
    ok("Yoan : son regard et sa conduite ; le reste à Seraf", len(o.objets) == 9 and {z["id"] for z in o.objets if qui(z) == "Yoan"} == {neuf, k3} and all(qui(z) == "Seraf" for z in o.objets if z["id"] not in (neuf, k3)) and qui(pl._objet_filiere()) == "Seraf", [(z["v"]["type"], qui(z)) for z in o.objets])
    from qgis.PyQt.QtWidgets import QDialog
    def voir_fiche(): d = QApplication.activeModalWidget(); d.grab().save(str(sortie / "4_fiche_filiere.png")); dit.append(d.signature.text()); d.reject()
    dit = []; QTimer.singleShot(300, voir_fiche); pl.fiche(); ok("fiche : dessiné par Seraf, modifié par Yoan", "Dessiné par Seraf" in dit[0] and "Modifié par Yoan" in dit[0], dit)
    pl.annuler(); pl.annuler(); ok("annuler rend sa conduite à Seraf", {qui(z) for z in o.objets} == {"Seraf"} and len(o.objets) == 7); QgsSettings().setValue("schemanc/redacteur", "Seraf"); QgsSettings().setValue("schemanc/organisme", "Bureau fictif")
    # sélection, fiche, clavier
    appuie("Sélection"); clic(px((X - 12, Y))); ok("clic sur la carte ouvre la fiche", o.sel == fosse)
    champ = next(e for e in p.findChildren(QLineEdit) if e.isVisible() and e.isEnabled()); champ.setFocus(); champ.selectAll(); QTest.keyClicks(champ, "4,5"); QTest.keyClick(champ, Qt.Key.Key_Tab); attendre(100)
    ok("volume saisi avec une virgule", de(fosse)["v"].get("volume_m3") == 4.5, de(fosse)["v"].get("volume_m3")); photo("5_fiche")
    av = de(fosse); tire(px((X - 12, Y)), px((X - 13, Y - 6))); ok("glisser", math.dist(de(fosse)["pts"][0], (X - 13, Y - 6)) < 0.3)
    k.setFocus(); touche(Qt.Key.Key_Z, CTRL); ok("Ctrl+Z dans QGIS", de(fosse) == av); touche(Qt.Key.Key_Y, CTRL); ok("Ctrl+Y dans QGIS", de(fosse) != av)
    from qgis.core import QgsFeature, QgsVectorLayer
    voisine = QgsVectorLayer("Point?crs=EPSG:2154", "Couche de l'utilisateur", "memory"); voisine.dataProvider().addFeatures([QgsFeature()]); QgsProject.instance().addMapLayer(voisine)
    iface.setActiveLayer(voisine); voisine.startEditing(); voisine.selectAll(); k.setFocus(); attendre(100)
    n = len(o.objets); touche(Qt.Key.Key_Delete); ok("Suppr ne touche pas la couche active de l'utilisateur", voisine.featureCount() == 1); voisine.rollBack(); QgsProject.instance().removeMapLayer(voisine.id()); ok("Suppr dans QGIS", len(o.objets) == n - 1 and de(fosse) is None); touche(Qt.Key.Key_Z, CTRL); ok("la fosse revient", de(fosse) is not None)
    clic(px((X - 13, Y - 6))); appuie("Vu"); ok("bouton d'état", c.etat_de(de(fosse)) == "vu"); attendre(2500); photo("6_dessin")
    vue = lambda: (attendre(1500), k.waitWhileRendering(), attendre(200), k.grab().toImage())[3]
    a1 = vue(); print("     dessin en cours :", k.isDrawing(), "| cache :", k.isCachingEnabled(), file=journal); k.refresh(); a2 = vue(); k.refreshAllLayers(); a3 = vue()
    a2.save(str(sortie / "6_refresh.png")); a3.save(str(sortie / "6_refresh_tout.png")); ok("la carte est à jour après un changement", a1 == a3, "après un simple redessin : %s" % (a2 == a3))
    # échange
    for sorte in ("gml", "gpkg"):
        vu = []; panneau.demander_export = lambda pa, r, a, s=sorte: (vu.append((r, a)), s)[1]
        chemins["ecrire"] = str(sortie / ("sortie." + sorte)); appuie("Exporter"); ok("export " + sorte, (sortie / ("sortie." + sorte)).stat().st_size > 1000, vu)
    panneau.demander_remplacer = lambda pa, n: True
    etat = lambda: sorted((z["id"], z["table"], z["v"].get("type"), z["v"].get("id_debut"), c.etat_de(z), z["v"].get("volume_m3"), len(z["pts"])) for z in o.objets)
    brut = {z["id"]: z["pts"] for z in o.objets}; e0 = etat(); chemins["lire"] = str(sortie / "sortie.gml"); appuie("Importer"); ok("réimporter le GML remplace sans écart", etat() == e0 and len(pl.magasin.filieres()) == 1, [(x, y) for x, y in zip(e0, etat()) if x != y])
    ecart = lambda f: max(math.dist(f(a), b) for z in o.objets for a, b in zip(brut[z["id"]], z["pts"]))
    ok("format : au plus 1 mm d'écart (coordonnées au millimètre)", ecart(tuple) < 0.001, "%.2f mm" % (1000 * ecart(tuple))); ok("plugin : aucun écart de plus que le format", ecart(lambda a: (round(a[0], 3), round(a[1], 3))) < 1e-6)
    demo = os.environ.get("SCHEMANC_DEMO")
    if demo: chemins["lire"] = demo; appuie("Importer"); ok("importer l'exemple Flash-ANC", len(pl.magasin.filieres()) > 1, len(pl.magasin.filieres())); photo("7_exemple"); pl.ouvrir_filiere(next(f["id"] for f in pl.magasin.filieres() if f["v"]["numero"] == "F-1"))
    # signature proposée à l'export et même numéro à l'import, par les vrais boutons
    import datetime, re
    fid = pl.filiere; jour = datetime.date.today().isoformat()
    tout = lambda: sorted((z["table"], z["id"], str(sorted((k_, x) for k_, x in z["v"].items() if x not in (None, "")))) for f_ in pl.magasin.filieres() for z in [f_] + pl.magasin.objets(f_["id"]))
    depart = tout()
    siens = lambda: [pl.magasin.present(c.FILIERE, fid)] + [z for z in pl.magasin.objets(fid) if z["table"] in c.SIGNES]
    signer_tout = lambda qui, le: (pl.magasin.appliquer([(z, g.copie(z, organisme=qui, date_dessin=le)) for z in siens()], "Signatures d'essai"), attendre(200))
    question, reponse = [], {}
    panneau.demander_signer = lambda pa, s: (question.append(s), reponse["code"])[1]
    panneau.demander_export = lambda pa, r, a: "gml"
    def exporte(nom, code):
        reponse["code"] = code; question.clear(); chemins["ecrire"] = str(sortie / nom); appuie("Exporter"); attendre(200); return sortie / nom
    signer_tout("SPANC fictif", "2026-03-10")
    ok("filière reçue et non modifiée : rien n'est demandé", exporte("s0.gml", None).exists() and not question, question)
    ouvrage = next(z for z in o.objets if z["table"] == "anc_regard" or z["table"] == "anc_pretraitement")
    pl.ecrire(g.modifier(o.objets, ouvrage["id"], commentaire="vu"), "Modifier", ouvrage["id"]); attendre(200)
    ok("modifiée puis « Annuler » : aucun fichier", not exporte("s1.gml", None).exists() and len(question) == 1, question)
    ok("« Exporter sans signer » : fichier écrit, signature gardée", exporte("s2.gml", "sans").exists() and pl.magasin.present(c.FILIERE, fid)["v"]["organisme"] == "SPANC fictif")
    avant_signature = tout()
    bloc_filiere = re.search(r"(?s)<anc:Filiere .*?</anc:Filiere>", exporte("s3.gml", "signer").read_text("utf-8")).group(0)
    ok("« Signer et exporter » : le fichier porte ma signature et mon métier", all(x in bloc_filiere for x in ("<anc:Organisme>Bureau fictif<", "<anc:DateDessin>%s<" % jour, "<anc:DessinePar>bureau_etudes<")), bloc_filiere[:300])
    pl.magasin.annuler(); attendre(200); ok("la signature s'annule", tout() == avant_signature)
    signer_tout("SPANC fictif", "2026-03-10"); pl._effaces.clear()
    o.effacer(ouvrage["id"]); attendre(200)
    ok("un effacement seul : la question est posée", exporte("s4.gml", "sans").exists() and len(question) == 1, question)
    # même numéro, identifiants différents
    autre = sortie / "autres_identifiants.gml"
    autre.write_text(re.sub(r'(gml:id="id|xlink:href="#id)', r"\1z", (sortie / "s4.gml").read_text("utf-8")), "utf-8")
    n = len(pl.magasin.filieres()); chemins["lire"] = str(autre)
    panneau.demander_meme = lambda pa, numero: "remplacer"
    appuie("Importer"); attendre(300)
    ok("même numéro, « remplacer » : pas de doublon", len(pl.magasin.filieres()) == n and pl.magasin.present(c.FILIERE, fid) is not None, len(pl.magasin.filieres()))
    pl.magasin.annuler(); attendre(200)
    panneau.demander_meme = lambda pa, numero: "apart"
    appuie("Importer"); attendre(300)
    ok("même numéro, « à part » : une filière de plus", len(pl.magasin.filieres()) == n + 1, len(pl.magasin.filieres()))
    for _ in range(12):
        if tout() == depart or not pl.magasin.annuler(): break
    attendre(200); pl.ouvrir_filiere(fid); attendre(200)
    ok("l'essai rend le dessin de départ", tout() == depart)
    panneau.demander_signer = lambda pa, s: "sans"
    # plan : la photo aérienne et une couche de l'utilisateur sont affichées dans QGIS, le cadastre est masqué
    rac = QgsProject.instance().layerTreeRoot(); gf = rac.findGroup("Fond de plan"); fonds = {n.name(): n for n in gf.findLayers()}
    next(n for x, n in fonds.items() if "Photo" in x).setItemVisibilityChecked(True); next(n for x, n in fonds.items() if "Cadastre" in x).setItemVisibilityChecked(False)
    from qgis.core import QgsGeometry
    limite = QgsVectorLayer("LineString?crs=EPSG:2154", "Limite à moi", "memory"); fl = QgsFeature(); fl.setGeometry(QgsGeometry.fromWkt("LineString(%f %f, %f %f)" % (X - 25, Y + 11, X + 25, Y + 13))); limite.dataProvider().addFeatures([fl]); QgsProject.instance().addMapLayer(limite)
    def fermer():
        d = QApplication.activeModalWidget()
        if d is None: QTimer.singleShot(200, fermer); return
        prepare = "Préparation" in d.message.text(); ok("plan : la fenêtre s'ouvre, puis le plan, puis le fond", jusqu_a(lambda: d.plan is not None, 15000) and (d.en_charge or bool(d._numero)), prepare); jusqu_a(lambda: not d.en_charge, 30000); attendre(200); d.grab().save(str(sortie / "8_plan.png")); ok("plan : couches affichées dans QGIS", [f.name() for f in d.fonds][:1] == ["Limite à moi"] and len(d.fonds) == 2 and "Photo" in d.fonds[1].name(), [f.name() for f in d.fonds]); chemins["ecrire"] = str(sortie / "plan.pdf"); bouton("Enregistrer en PDF", d).click(); attendre(300); ok("plan enregistré : la fenêtre se ferme", not d.isVisible())
    QTimer.singleShot(300, fermer); appuie("Imprimer le plan"); ouverts = []; import SchemANC.plugin as sp; vrai_url, sp.QDesktopServices = sp.QDesktopServices, type("Faux", (), {"openUrl": staticmethod(lambda u: ouverts.append(u.toLocalFile()))}); attendre(200); photo("8_enregistre"); bouton("Ouvrir le dossier", fen).click(); attendre(200); sp.QDesktopServices = vrai_url; ok("« Ouvrir le dossier » ouvre le bon dossier", [Path(z) for z in ouverts] == [sortie], ouverts); ok("plan PDF", (sortie / "plan.pdf").exists() and (sortie / "plan.pdf").stat().st_size > 5000)
    QgsProject.instance().removeMapLayer(limite.id())
    # projet rouvert
    prj = QgsProject.instance(); prj.write(str(sortie / "essai.qgz")); prj.clear(); attendre(200); ok("projet vidé : accueil", pl.magasin is None)
    prj.read(str(sortie / "essai.qgz")); attendre(300); ok("projet rouvert : le plugin retrouve tout", pl.magasin is not None and "F-1" in [f["v"]["numero"] for f in pl.magasin.filieres()]); photo("9_rouvert")
    pl.ouvrir_filiere(next(f["id"] for f in pl.magasin.filieres() if f["v"]["numero"] == "F-1")); n = len(pl.magasin.filieres())
    def suppr():
        d = QApplication.activeModalWidget()
        if d is None: QTimer.singleShot(200, suppr); return
        bouton("Supprimer la filière", d).click()
    QTimer.singleShot(300, suppr); pl.fiche(); ok("filière supprimée", len(pl.magasin.filieres()) == n - 1); pl.annuler(); ok("suppression annulée", len(pl.magasin.filieres()) == n)
    # menu Extensions > SchémANC > À propos
    vu = []
    def voir_a_propos(): d = QApplication.activeModalWidget(); vu.append(type(d).__name__); d.reject()
    QTimer.singleShot(400, voir_a_propos); menu = next(x for x in iface.pluginMenu().actions() if x.menu() and x.menu().title().replace("&", "") == "SchémANC").menu(); entrees = [x.text() for x in menu.actions()]; next(x for x in menu.actions() if "propos" in x.text()).trigger()
    ok("menu Extensions > SchémANC > À propos", vu == ["FenetreAPropos"] and len(entrees) == 3, (vu, entrees))
    avant_r, demandes = panneau.demander_reglages, []; panneau.demander_reglages = lambda pere, a: (demandes.append((pere is not None, dict(a))), None)[1]
    regler = next(x for x in menu.actions() if "Réglages" in x.text()); regler.trigger(); garde, pl.panneau = pl.panneau, None; regler.trigger(); pl.panneau = garde; panneau.demander_reglages = avant_r
    ok("menu Extensions > SchémANC > Réglages, panneau ouvert ou jamais ouvert", len(demandes) == 2 and all(d[0] and d[1]["redacteur"] == "Seraf" for d in demandes), demandes)
    # la même chose par « Effacer » : bouton du panneau, puis rond de la filière ; refus, puis accord
    avant_q, questions = QMessageBox.question, []
    def repondre(oui): QMessageBox.question = staticmethod(lambda *x: (questions.append(x[2]), QMessageBox.StandardButton.Yes if oui else QMessageBox.StandardButton.No)[1])
    o.choisir(None); appuie("Effacer"); attendre(200); photo("7_effacer_filiere"); repondre(False); appuie("Effacer toute la filière"); ok("effacer la filière : refus, rien ne change", len(pl.magasin.filieres()) == n and o.mode == "effacer" and len(questions) == 1, questions)
    repondre(True); vise = pl.filiere; appuie("Effacer toute la filière"); ok("effacer la filière par le bouton", vise not in [z["id"] for z in pl.magasin.filieres()] and not pl.magasin.objets(vise) and o.mode == "selection")
    pl.annuler(); ok("annuler rend la filière", len(pl.magasin.filieres()) == n); pl.ouvrir_filiere(vise); attendre(500); o.choisir(None); appuie("Effacer")
    rond = pl._objet_filiere()["pts"][0]; k.setExtent(QgsRectangle(rond[0] - 25, rond[1] - 15, rond[0] + 25, rond[1] + 15)); k.refresh(); attendre(1500)
    # l'essai a posé des ouvrages à l'endroit même de la filière : ils passent devant son rond. Un clic les efface, sans question ; une fois ôtés, le rond est libre
    repondre(False); m0, dessus = len(questions), 0
    while g.sous([z for z in o.objets if z["table"] != c.CONTOUR], rond, o._metres()) is not None and dessus < 10:
        clic(px(rond)); dessus += 1
    ok("ouvrage sur le rond : le clic l'efface d'abord, sans question", dessus > 0 and len(questions) == m0 and len(pl.magasin.filieres()) == n, (dessus, questions))
    envoie(QEvent.Type.MouseMove, px(rond), R, R); photo("7_effacer_rond"); clic(px(rond)); ok("clic sur le rond : confirmation demandée", o.mode == "effacer" and len(questions) == m0 + 1 and len(pl.magasin.filieres()) == n, questions)
    repondre(True); clic(px(rond)); ok("clic sur le rond, puis oui : filière effacée", len(pl.magasin.filieres()) == n - 1); pl.annuler()
    for _ in range(dessus): pl.annuler()
    pl.ouvrir_filiere(vise); QMessageBox.question = avant_q; appuie("Sélection")
    iface.actionPan().trigger(); attendre(100); ok("un autre outil de QGIS libère le panneau", o.mode == "selection")
    ok("autre outil : aucun bouton enfoncé dans le panneau", not any(b.isChecked() for b in p.outils.values()))
    vise = lambda: next(z for z in o.objets if z["table"] == "anc_pretraitement")
    appuie("Sélection"); pl.zoomer(); attendre(300); clic(px(vise()["pts"][0])); ok("Pan puis Sélection : le clic ouvre la fiche", k.mapTool() is o and o.sel == vise()["id"])
    # Ctrl+Z juste après un bouton du panneau, sans revenir sur la carte
    r0 = vise()["v"].get("rotation") or 0; bouton("+15°").setFocus(); appuie("+15°"); ok("bouton +15°", (vise()["v"].get("rotation") or 0) != r0); touche(Qt.Key.Key_Z, CTRL); ok("Ctrl+Z après un bouton du panneau", (vise()["v"].get("rotation") or 0) == r0, type(QApplication.focusWidget()).__name__)
    # fichier rempli, ouvert dans un projet vide : cliquer tout de suite
    plein = str(sortie / "Filières d'essai.gpkg"); prj.clear(); attendre(200); chemins["lire"] = plein; appuie("Charger un projet"); attendre(900)
    ok("ouvrir : filière cadrée et outil en main", k.mapTool() is o and k.extent().contains(QgsRectangle(*g.emprise(o.objets, 0.0))) and k.extent().width() < 500, k.extent().toString(0)); clic(px(vise()["pts"][0])); ok("ouvrir puis cliquer : la fiche s'ouvre", o.sel == vise()["id"] and c.type_de(vise()).court in " ".join(l.text() for l in p.findChildren(QLabel) if l.isVisible())); photo("10_ouvert")
    # « nouvelle filière ou existante ? » : à plus de 300 m en dessinant, à moins de 300 m en plaçant une filière
    QgsSettings().remove("schemanc/questions")
    dits, rep, vrais = [], {}, (panneau.demander_loin, panneau.demander_pres)
    def capture_question():
        d = QApplication.activeModalWidget()
        if d is None: QTimer.singleShot(100, capture_question); return
        d.grab().save(str(sortie / ("11_question_%s.png" % rep["photo"]))); d.reject()
    for nom_q, args in (("loin", ("F-1", 450, "F-2", 40)), ("pres", ("F-1", 40))):
        rep["photo"] = nom_q; QTimer.singleShot(300, capture_question)
        ok("fenêtre « %s » : Échap ne choisit rien" % nom_q, getattr(panneau, "demander_" + nom_q)(p, *args) is None)
    panneau.demander_loin = lambda pa, num, m, voisine, a_cote=0: (dits.append(("loin", num, round(m), voisine, round(a_cote))), rep.get("loin"))[1]
    panneau.demander_pres = lambda pa, num, m: (dits.append(("pres", num, round(m))), rep.get("pres"))[1]
    conduite = {"table": c.CONDUITE, "pts": [(0, 0), (1000, 0)]}
    ok("distance : au milieu d'une longue conduite", g.distance([conduite], (500, 12)) == 12)
    f1 = pl.filiere; R0 = pl._objet_filiere()["pts"][0]
    loin = (R0[0] + 2000, R0[1])
    def aller(xy): k.setExtent(QgsRectangle(xy[0] - 30, xy[1] - 20, xy[0] + 30, xy[1] + 20)); attendre(200)
    total = lambda: sum(len(pl.magasin.objets(f["id"])) for f in pl.magasin.filieres())
    n_f, n_o = len(pl.magasin.filieres()), total()
    aller(loin); appuie("Ouvrage"); appuie("Regards"); b = p.tuiles["anc_regard", "collecte"] if ("anc_regard", "collecte") in p.tuiles else next(t for cle, t in p.tuiles.items() if cle[0] == "anc_regard"); QTest.mouseClick(b, G)
    clic(px(loin)); ok("loin, Annuler : question posée, rien de posé", len(dits) == 1 and dits[0][:2] == ("loin", "F-1") and total() == n_o and len(pl.magasin.filieres()) == n_f, dits)
    rep["loin"] = "continuer"; clic(px(loin)); ok("loin, continuer : posé sur la filière en cours", total() == n_o + 1 and pl.filiere == f1, total() - n_o)
    pl.annuler(); attendre(200); dits.clear(); rep["loin"] = "nouvelle"; QTimer.singleShot(200, remplir); clic(px(loin))
    f2 = pl.filiere; ok("loin, nouvelle filière : créée au point cliqué, outil gardé", len(pl.magasin.filieres()) == n_f + 1 and f2 != f1 and total() == n_o and o.mode == "ouvrage" and math.dist(pl._objet_filiere()["pts"][0], loin) < 1, (len(pl.magasin.filieres()) - n_f, o.mode))
    dits.clear(); clic(px(loin)); ok("le clic suivant dessine sans question", total() == n_o + 1 and not dits, dits)
    # placer une filière près d'une autre
    pres = (loin[0] + 100, loin[1]); aller(pres); numero = pl._objet_filiere()["v"]["numero"]
    dits.clear(); rep["pres"] = None; appuie("Filière"); clic(px(pres)); ok("près, Annuler : aucune filière de plus", len(dits) == 1 and dits[0][:2] == ("pres", numero) and len(pl.magasin.filieres()) == n_f + 1 and o.mode == "selection", dits)
    pl.ouvrir_filiere(f1, zoom=False); rep["pres"] = "modifier"; appuie("Filière"); clic(px(pres)); ok("près, modifier : la filière proche est ouverte, outil Ouvrage", pl.filiere == f2 and o.mode == "ouvrage" and len(pl.magasin.filieres()) == n_f + 1, (pl.filiere == f2, o.mode))
    # loin de la filière en cours mais près d'une autre
    pl.ouvrir_filiere(f1, zoom=False); dits.clear(); rep["loin"] = "voisine"; n_o2 = total(); clic(px(pres)); ok("loin, « modifier la voisine » : posé sur elle", dits and dits[0][3] == numero and pl.filiere == f2 and total() == n_o2 + 1, dits)
    # conduite : demandé au premier point
    pl.ouvrir_filiere(f1, zoom=False); tres_loin = (R0[0] - 2000, R0[1]); aller(tres_loin); appuie("Conduite"); dits.clear(); rep["loin"] = None; clic(px(tres_loin)); ok("conduite, Annuler : aucun point", len(dits) == 1 and not o._trace, dits)
    rep["loin"] = "continuer"; dits.clear(); clic(px(tres_loin)); clic(px((tres_loin[0] + 5, tres_loin[1]))); ok("conduite, continuer : une seule question pour le tracé", len(dits) == 1 and len(o._trace) == 2, (len(dits), len(o._trace))); touche(Qt.Key.Key_Escape)
    # conduite puis « Nouvelle filière » : le premier point devient l'emplacement, l'outil reste
    pl.ouvrir_filiere(f1, zoom=False); autre_bout = (R0[0], R0[1] - 2000); aller(autre_bout); appuie("Conduite"); dits.clear(); rep["loin"] = "nouvelle"; nb = len(pl.magasin.filieres())
    QTimer.singleShot(200, remplir); clic(px(autre_bout)); ok("conduite, nouvelle filière : créée, outil gardé, aucun point", len(pl.magasin.filieres()) == nb + 1 and o.mode == "conduite" and not o._trace and pl._objet_filiere()["v"]["organisme"], (len(pl.magasin.filieres()) - nb, o.mode, len(o._trace)))
    dits.clear(); clic(px(autre_bout)); ok("le clic suivant commence la conduite sans question", len(o._trace) == 1 and not dits, (len(o._trace), dits)); touche(Qt.Key.Key_Escape)
    pl.ouvrir_filiere(f1, zoom=False); aller(tres_loin)
    # tuile tirée puis Annuler : rien, pas de fiche
    appuie("Ouvrage"); tuile = b; milieu = tuile.rect().center(); rep["loin"] = None; dits.clear(); n_o3 = total()
    souris(QEvent.Type.MouseButtonPress, milieu, G, G)
    for i in range(1, 6): souris(QEvent.Type.MouseMove, milieu + (la(tres_loin) - milieu) * i / 5, R, G)
    souris(QEvent.Type.MouseButtonRelease, la(tres_loin), G, R); attendre(100); ok("tuile lâchée loin, Annuler : rien de posé, outil gardé", len(dits) == 1 and total() == n_o3 and o.mode == "ouvrage", (len(dits), o.mode))
    # case décochée
    QgsSettings().setValue("schemanc/questions", False); dits.clear(); clic(px(tres_loin)); ok("réglage décoché : aucune question en dessinant", not dits and total() == n_o3 + 1, dits)
    appuie("Filière"); QTimer.singleShot(200, remplir); clic(px((tres_loin[0] + 50, tres_loin[1]))); ok("réglage décoché : aucune question en plaçant une filière", not dits and len(pl.magasin.filieres()) == n_f + 3, dits)
    # distance réglée à 50 m : elle vaut pour le dessin comme pour le placement d'une filière
    QgsSettings().remove("schemanc/questions"); QgsSettings().setValue("schemanc/distance", 50); vide = (R0[0], R0[1] + 3000); aller(vide); appuie("Ouvrage"); QTest.mouseClick(b, G)
    rep["loin"] = "nouvelle"; QTimer.singleShot(200, remplir); clic(px(vide)); dits.clear(); n_o4 = total()
    clic(px((vide[0] + 20, vide[1]))); ok("50 m réglés : à 20 m, aucune question", not dits and total() == n_o4 + 1, dits)
    rep["loin"] = None; aller((vide[0] + 90, vide[1])); clic(px((vide[0] + 90, vide[1]))); ok("50 m réglés : à 70 m, la question vient", len(dits) == 1 and dits[0][0] == "loin" and total() == n_o4 + 1, dits)
    dits.clear(); nb = len(pl.magasin.filieres()); appuie("Filière"); QTimer.singleShot(200, remplir); clic(px((vide[0] + 90, vide[1]))); ok("50 m réglés : une filière placée à 70 m, aucune question", not dits and len(pl.magasin.filieres()) == nb + 1, dits)
    dits.clear(); rep["pres"] = None; appuie("Filière"); clic(px((vide[0] + 60, vide[1]))); ok("50 m réglés : une filière à 30 m d'une autre, la question vient", len(dits) == 1 and dits[0][0] == "pres", dits)
    QgsSettings().remove("schemanc/distance"); panneau.demander_loin, panneau.demander_pres = vrais
    while len(pl.magasin.filieres()) > n_f or total() > n_o:
        if not pl.magasin.annuler(): break
    pl.ouvrir_filiere(f1); attendre(300); ok("questions : le dessin de départ est rendu", len(pl.magasin.filieres()) == n_f and total() == n_o)
    # bouton « Choisir » : une filière se prend sur la carte
    ouvertes, vraie_fiche = [], pl._fiche
    pl._fiche = lambda f, neuve=False: ouvertes.append(f["id"])
    pl.ouvrir_filiere(f1, zoom=False); aller(R0); QgsSettings().setValue("schemanc/questions", False)
    pl.nouvelle(); QTimer.singleShot(200, remplir); pl._fiche = vraie_fiche; clic(px((R0[0] + 15, R0[1] + 10))); attendre(200)
    QgsSettings().remove("schemanc/questions"); autre = pl.filiere; pl._fiche = lambda f, neuve=False: ouvertes.append(f["id"])
    pl.ouvrir_filiere(f1, zoom=False); vue = k.extent().center().x()
    choisir = p.bouton_choisir; QTest.mouseClick(choisir, G); attendre(60)
    ok("« Choisir » : le bouton reste enfoncé, la carte attend", choisir.isChecked() and o.mode == "choisir" and p.outils["selection"].isChecked())
    clic(QPoint(8, 8)); ok("« Choisir » dans le vide : on attend toujours", o.mode == "choisir" and pl.filiere == f1 and not ouvertes)
    clic(px((R0[0] + 15, R0[1] + 10))); ok("« Choisir » puis le rond : la filière est en cours, sa fiche s'ouvre, la carte ne bouge pas",
        autre != f1 and pl.filiere == autre and ouvertes == [autre] and o.mode == "selection" and not choisir.isChecked() and k.extent().center().x() == vue, (ouvertes, o.mode))
    ouvertes.clear(); QTest.mouseClick(choisir, G); ouvrage = next(z for z in pl.magasin.objets(f1) if g.est_ouvrage(z)); aller(ouvrage["pts"][0]); clic(px(ouvrage["pts"][0]))
    ok("« Choisir » puis un ouvrage d'une autre filière", pl.filiere == f1 and ouvertes == [f1] and o.mode == "selection", (ouvertes, o.mode))
    QTest.mouseClick(choisir, G); touche(Qt.Key.Key_Escape); ok("« Choisir » : Échap abandonne", o.mode == "selection" and not choisir.isChecked(), o.mode)
    QTest.mouseClick(choisir, G); QTest.mouseClick(choisir, G); ok("« Choisir » : second clic sur le bouton abandonne", o.mode == "selection" and not choisir.isChecked(), o.mode)
    pl._fiche = vraie_fiche
    while len(pl.magasin.filieres()) > n_f or total() > n_o:
        if not pl.magasin.annuler(): break
    pl.ouvrir_filiere(f1); attendre(300)
    # ancien fichier 0.1, en second dans le même projet
    vieux = os.environ.get("SCHEMANC_VIEUX")
    if vieux:
        import shutil
        v01 = sortie / "ancien 0.1.gpkg"; shutil.copy(vieux, str(v01)); chemins["lire"] = str(v01); p.ouvrir_fichier.emit(); attendre(500)
        ici = lambda: Path(pl.magasin.couches[c.FILIERE].source().split("|")[0]).name
        ok("fichier 0.1 mis à niveau et ouvert", ici() == v01.name and pl.filiere is not None and projet.niveau(str(v01)) == "0.3", sorted(x.name for x in sortie.glob("ancien*.gpkg")))
        prj.write(str(sortie / "deux.qgz")); prj.clear(); attendre(100); prj.read(str(sortie / "deux.qgz")); attendre(300); ok("deux fichiers : le dernier ouvert revient", ici() == v01.name, ici()); ok("projet relu : aucun outil annoncé à tort", k.mapTool() is o or not any(b.isChecked() for b in p.outils.values()))
    # nom sans extension connue
    (sortie / "commune.2026.gpkg").write_text("précieux"); non = []; QMessageBox.question = staticmethod(lambda *a, **q: (non.append(a[2]), QMessageBox.StandardButton.No)[1]); chemins["ecrire"] = str(sortie / "commune.2026"); pl.creer_fichier(); chemins.clear()
    ok("nom complété : demande avant de remplacer", len(non) == 1 and (sortie / "commune.2026.gpkg").read_text() == "précieux")
    # le dernier projet revient à l'ouverture du panneau, sans aucune fenêtre
    def relancer():
        pl.unload(); attendre(300); QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete); attendre(100)
        x = SchemANC.classFactory(iface); x.initGui(); x.action.trigger(); attendre(700); return x
    ici = lambda: Path(pl.magasin.couches[c.FILIERE].source().split("|")[0]) if pl.magasin else None
    questions = []; QMessageBox.question = staticmethod(lambda *a, **q: (questions.append(a[2]), QMessageBox.StandardButton.No)[1])
    prj.clear(); attendre(200); QgsSettings().setValue("schemanc/fichier", plein); pl = relancer()
    ok("réouverture : projet vide, le dernier fichier revient", ici() == Path(plein) and pl.panneau.nom_projet.text() == "Filières d'essai" and k.mapTool() is pl.outil, ici())
    autre_f = sortie / "autre.gpkg"; projet.creer_fichier(autre_f, ecraser=True); QgsSettings().setValue("schemanc/fichier", str(autre_f)); pl = relancer()
    ok("réouverture : le fichier déjà dans le projet reste", ici() == Path(plein), ici())
    pl.panneau.ouvrir_fichier  # signal présent
    prj.clear(); attendre(200); ok("« Nouveau projet » de QGIS, panneau ouvert : rien ne revient", pl.magasin is None and not prj.mapLayers())
    QgsSettings().setValue("schemanc/fichier", str(sortie / "disparu.gpkg")); pl = relancer()
    ok("réouverture : fichier disparu, accueil sans fenêtre", pl.magasin is None and QApplication.activeModalWidget() is None and pl.panneau.pages.currentIndex() == 1)
    prj.clear(); attendre(200); prj.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    point = QgsVectorLayer("Point?crs=EPSG:4326", "Autre couche", "memory"); prj.addMapLayer(point); k.setExtent(QgsRectangle(2.0, 45.0, 3.0, 46.0)); attendre(300)
    vue_avant = k.extent(); QgsSettings().setValue("schemanc/fichier", plein); pl = relancer()
    ok("réouverture : projet rempli hors Lambert 93, ni question ni changement de système", ici() == Path(plein) and prj.crs().authid() == "EPSG:4326" and not questions, (prj.crs().authid(), questions))
    ok("réouverture : projet rempli, vue gardée et outil non pris", abs(k.extent().center().x() - vue_avant.center().x()) < 0.01 and abs(k.extent().width() - vue_avant.width()) < 0.05 and k.mapTool() is not pl.outil, (vue_avant.toString(3), k.extent().toString(3)))
    prj.clear(); attendre(200); reste = QgsVectorLayer("Point?crs=EPSG:2154", "Fichier déplacé", "memory"); reste.setCustomProperty(projet.PROP, c.FILIERE); prj.addMapLayer(reste); pl = relancer()
    ok("réouverture : des couches SchémANC sans fichier restent en place", pl.magasin is None and reste.id() in prj.mapLayers())
    prj.clear(); attendre(200); pl = relancer(); QgsSettings().setValue("schemanc/fichier", plein); prj.clear(); attendre(200); pl.panneau.close(); attendre(200); pl.action.trigger(); attendre(700)
    ok("réouverture : panneau fermé puis rouvert, le dernier fichier revient", ici() == Path(plein), ici())
    for nom in ("filieres_anc.gpkg", "filieres_anc_2.gpkg"): (sortie / nom).write_text("pris")
    proposes, vrai_dialogue = [], QFileDialog.getSaveFileName
    QFileDialog.getSaveFileName = staticmethod(lambda pa, t, d, f: (proposes.append(Path(d).name), ("", f))[1]); pl.creer_fichier(); QFileDialog.getSaveFileName = vrai_dialogue
    ok("nouveau projet : le nom proposé est libre", proposes == ["filieres_anc_3.gpkg"], proposes)
    p, o = pl.panneau, pl.outil
    p.close(); attendre(200); ok("panneau fermé : la carte est libre", k.mapTool() is not o)
    pl.action.trigger(); attendre(300); visible = pl.panneau.isVisible(); pl.unload(); attendre(500); QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete); attendre(200)
    ok("déchargement propre, panneau ouvert", visible and pl.panneau is None); ok("aucune erreur Python pendant tout l'essai", not fautes, fautes)

def jouer():
    try: essai()
    except BaseException: print(traceback.format_exc(), file=journal); rates.append("arrêt")
    print(Qgis.QGIS_VERSION, ":", "%d essai(s) ratés : %s" % (len(rates), rates) if rates else "tout est bon", file=journal); journal.close()
    os._exit(bool(rates))
erreurs = sys.excepthook
def tracer(*a): print("ERREUR", "".join(traceback.format_exception(*a)), file=journal); rates.append("erreur Python")
sys.excepthook = tracer
QTimer.singleShot(1500, jouer)
