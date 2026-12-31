# -*- coding: utf-8 -*-
"""Essai du panneau et de ses fenêtres : python-qgis essais/essai_panneau.py <dossier de sortie>. Clics et saisies simulés, captures en PNG."""
import os, shutil, sys, traceback
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
RACINE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RACINE.parent)]
from qgis.core import Qgis, QgsApplication, QgsVectorLayer
from qgis.PyQt.QtCore import QPoint, QPointF, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QFont, QPalette, QWheelEvent
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QLabel, QLineEdit, QMainWindow, QPushButton, QStyleFactory, QTabWidget, QWidget
app = QgsApplication([], True); app.initQgis()
app.setStyle(QStyleFactory.create("Fusion")); app.setFont(QFont("Segoe UI", 9))
from SchemANC import catalogue as c, gestes as g, panneau as pn
from SchemANC.magasin import Magasin

sortie = Path(sys.argv[1]); sortie.mkdir(parents=True, exist_ok=True)
rates = []
def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail)
    if not vrai: rates.append(nom)
erreurs_qt = []   # une exception dans un slot n'arrête pas l'essai : on la compte
sys.excepthook = lambda *e: (erreurs_qt.append(e[1]), traceback.print_exception(*e))

SIGNAUX = ("filiere_choisie nouvelle importer exporter fiche_filiere outil type_choisi modifie inverser dupliquer supprimer annuler retablir imprimer "
           "a_propos type_tire reglages creer_fichier ouvrir_fichier").split()
recus = []
def neuf(icones=None):
    if icones is not None: pn.ICONES = icones
    f = QMainWindow(); f.setCentralWidget(QWidget()); p = pn.Panneau(f)
    f.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, p)
    p.setMaximumWidth(330)   # le cas étroit : le contenu doit y tenir
    f.resize(900, 540); f.show(); f.resizeDocks([p], [330], Qt.Orientation.Horizontal); f.activateWindow(); app.processEvents()
    for s in SIGNAUX:
        getattr(p, s).connect(lambda *a, s=s: recus.append((s,) + a))
    return f, p

def capture(nom, w=None):
    app.processEvents(); app.processEvents()
    im = (w or panneau).grab(); im.save(str(sortie / (nom + ".png"))); return im

def clic(w):
    QTest.mouseClick(w, Qt.MouseButton.LeftButton); app.processEvents()

def pris():
    r = list(recus); recus.clear(); return r

def fiche():
    return panneau.milieu.currentWidget().widget()

def champ(nom):
    return fiche().champs[nom].zone

def saisir(zone, texte):
    zone.setFocus(); app.processEvents(); zone.selectAll()
    QTest.keyClick(zone, Qt.Key.Key_Delete)
    if texte: QTest.keyClicks(zone, texte)

def entree(zone):
    QTest.keyClick(zone, Qt.Key.Key_Return); app.processEvents()

def bouton(parent, texte):
    return next(b for b in parent.findChildren(QPushButton) if b.text() == texte)

def etroit(nom):
    app.processEvents()
    l = panneau.minimumSizeHint().width()
    z = panneau.milieu.currentWidget()
    deborde = hasattr(z, "widget") and z.widget() is not None and z.widget().minimumSizeHint().width() > z.viewport().width()
    if l > 330 or panneau.width() > 330 or deborde:
        ok("tient dans 330 px : " + nom, False, "mini %d, largeur %d, déborde %s" % (l, panneau.width(), deborde))
    return l <= 330 and panneau.width() <= 330 and not deborde

def objet(table, type_, ident="o1", **v):
    champs = {k: None for k in pn.FICHES.get(table, ())}
    champs.update(id=ident, id_filiere="f1", type=type_, constat="vu", etat_service="en_service")
    champs.update(v)
    return {"table": table, "id": ident, "v": champs, "pts": [(0, 0), (1, 0)]}

FILIERES = [("f1", "SPANC-0012"), ("f2", "F-2")]
fenetre, panneau = neuf()
ok("nom d'objet", panneau.objectName() == "SchemANC")
ok("aucun signal à la construction", pris() == [])

# ---------------------------------------------------------------- aucune méthode « montrer » n'émet
panneau.sans_fichier(True); capture("01_accueil")
for b, s in ((panneau.bouton_creer, "creer_fichier"), (panneau.bouton_ouvrir, "ouvrir_fichier")):
    clic(b); ok("accueil : " + s, pris() == [(s,)])
panneau.sans_fichier(False)
for b, s in ((panneau.bouton_nouveau, "creer_fichier"), (panneau.bouton_charger, "ouvrir_fichier")):
    clic(b); ok("bandeau projet : " + b.toolTip(), pris() == [(s,)] and not b.icon().isNull())
long_ = str(sortie / ("commune_de_saint_quelque_chose_" * 3 + "filieres.gpkg"))
panneau.montrer_projet(long_); app.processEvents()
ok("nom de projet long : coupé, chemin complet en infobulle, tient dans 330 px", "…" in panneau.nom_projet.text() and panneau.nom_projet.toolTip() == long_ and etroit("nom long"), panneau.nom_projet.text())
capture("01_nom_long")
panneau.montrer_projet(str(sortie / "filieres_anc.gpkg")); app.processEvents()
ok("nom de projet court : entier", panneau.nom_projet.text() == "filieres_anc", panneau.nom_projet.text())
panneau.montrer_filieres([], None); panneau.resume("Cliquez « Nouvelle » pour commencer.")
capture("02_sans_filiere")
ok("sans filière : outils de dessin gris", not panneau.outils["ouvrage"].isEnabled() and not panneau.bouton_exporter.isEnabled() and panneau.outils["selection"].isEnabled())
ok("annuler et rétablir gris", not panneau.outils["annuler"].isEnabled() and not panneau.outils["retablir"].isEnabled())
panneau.montrer_outil("point"); capture("03_point")
ok("outil « point » : seul « Filière » est enfoncé", panneau.outils["filiere"].isChecked() and not any(panneau.outils[n].isChecked() for n in ("selection", "ouvrage", "conduite")) and "emplacement" in panneau.aide.text())
panneau.montrer_filieres([], None); ok("« point » survit au rechargement des listes", "emplacement" in panneau.aide.text() and panneau.type_courant() is None)
panneau.montrer_outil("selection")
panneau.montrer_filieres(FILIERES, "f1"); panneau.resume("8 ouvrages, 7 conduites · SPANC"); panneau.historique("Poser", None)
capture("04_selection_vide")
ok("annuler actif avec libellé en infobulle", panneau.outils["annuler"].isEnabled() and "Poser" in panneau.outils["annuler"].toolTip() and not panneau.outils["retablir"].isEnabled())
ok("icônes d'outils chargées", all(not b.icon().isNull() for b in panneau.outils.values()))
for n in ("ouvrage", "conduite", "selection", "point", "selection"): panneau.montrer_outil(n)
panneau.montrer_objet(objet("anc_regard", "visite")); panneau.montrer_objet(None)
ok("aucune méthode « montrer » n'émet", pris() == [])

# ---------------------------------------------------------------- en-tête et outils
panneau.montrer_objet(None)
for b, s in ((panneau.bouton_nouvelle, "nouvelle"), (panneau.bouton_importer, "importer"), (panneau.bouton_exporter, "exporter"), (panneau.bouton_fiche, "fiche_filiere"), (panneau.bouton_reglages, "reglages"),
             (panneau.bouton_imprimer, "imprimer"), (panneau.outils["annuler"], "annuler")):
    clic(b); ok("bouton " + s, pris() == [(s,)])
panneau.historique(None, "Poser"); clic(panneau.outils["retablir"]); ok("bouton retablir", pris() == [("retablir",)])
for a, s in zip(panneau.menu_plus.actions(), ("creer_fichier", "ouvrir_fichier", "a_propos")):
    a.trigger(); ok("menu « %s »" % a.text(), pris() == [(s,)])
panneau.liste_filieres.setCurrentIndex(1); panneau.liste_filieres.activated.emit(1); ok("choisir une filière", pris() == [("filiere_choisie", "f2")])
panneau.montrer_filieres(FILIERES, "f1")
ok("type_courant : None en sélection", panneau.type_courant() is None)
clic(panneau.outils["ouvrage"]); ok("outil ouvrage", pris() == [("outil", "ouvrage")] and panneau.type_courant() is None)
capture("05_palette_pretraitement")
ok("pas de famille « Autour »", list(panneau.familles) == [t for t, _n in c.FAMILLES])
for i, (table, nom) in enumerate(c.FAMILLES):
    clic(panneau.familles[table]); etroit("palette " + nom)
    ok("famille %s : une tuile par type" % nom, sum(k[0] == table for k in panneau.tuiles) == len(c.types_de(table)) and panneau.grilles.currentIndex() == i)
    if i: capture("05_palette_%d_%s" % (i, table))
ok("changer de famille n'émet rien", pris() == [])
coupes = []
for i, (table, nom) in enumerate(c.FAMILLES):
    clic(panneau.familles[table]); vus = []
    for t in c.types_de(table):
        tuile = panneau.tuiles[table, t.code]; petite = tuile.fontMetrics()
        vus.append(tuple(tuile.lignes(petite, tuile.width() - 4)))
        if vus[-1][-1].endswith("…"): coupes.append(" ".join(vus[-1]))
    ok("tuiles de %s : textes tous différents" % nom, len(set(vus)) == len(vus))
print("     libellés abrégés :", coupes)
clic(panneau.familles["anc_regard"]); clic(panneau.tuiles["anc_regard", "visite"])
ok("choisir une tuile", pris() == [("type_choisi", "anc_regard", "visite")] and panneau.type_courant() == ("anc_regard", "visite") and panneau.tuiles["anc_regard", "visite"].isChecked())
capture("06_palette_regard_choisi")
clic(panneau.outils["conduite"]); ok("outil conduite, eaux usées d'avance", pris() == [("outil", "conduite")] and panneau.type_courant() == (c.CONDUITE, "eaux_usees") and panneau.lignes["eaux_usees"].isChecked())
capture("07_conduites"); etroit("conduites")
clic(panneau.lignes["drain_ep"]); ok("choisir une conduite", pris() == [("type_choisi", c.CONDUITE, "drain_ep")] and panneau.type_courant() == (c.CONDUITE, "drain_ep") and not panneau.lignes["eaux_usees"].isChecked())
clic(panneau.outils["ouvrage"]); ok("la palette garde son dernier choix", panneau.type_courant() == ("anc_regard", "visite"))
clic(panneau.outils["conduite"]); ok("la liste des conduites garde son dernier choix", panneau.type_courant() == (c.CONDUITE, "drain_ep"))
clic(panneau.outils["selection"]); pris()

# ---------------------------------------------------------------- une fiche pour chaque type
larges, sans_titre, n = [], [], 0
for (table, code), t in c.TYPES.items():
    panneau.montrer_objet(objet(table, code, ident="x%d" % n)); n += 1
    if fiche().titre.text() != t.libelle: sans_titre.append(code)
    if not etroit(code): larges.append(code)
    if table != c.AUTOUR and champ("type").currentData() != code: sans_titre.append(code + " (liste)")
ok("chaque type du catalogue affiche sa fiche", not sans_titre, "%d types %s" % (n, sans_titre))
ok("aucune fiche ne déborde", not larges, str(larges))
tous = {"anc_pretraitement": "fosse_toutes_eaux", "anc_traitement": "tranchees_epandage", "anc_dispositif_agree": "microstation", "anc_regard": "visite",
        "anc_evacuation": "rejet", "anc_ventilation": "primaire", c.CONDUITE: "eaux_usees", c.AUTOUR: "puits"}
for table, code in tous.items():
    panneau.montrer_objet(objet(table, code, ident="c" + table)); capture("10_fiche_" + table)
    z = panneau.milieu.currentWidget(); barre = z.verticalScrollBar()
    if barre.maximum():
        barre.setValue(barre.maximum()); capture("10_fiche_%s_bas" % table)
ok("aucun champ technique dans les fiches", not any({"id", "id_filiere", "id_debut", "id_fin", "fid"} & set(f) for f in pn.FICHES.values()))
def tranchees(table, code, **v):
    panneau.montrer_objet(objet(table, code, ident="t" + table + code, **v)); app.processEvents()
    return [k for k in pn.TRANCHEES if k in fiche().champs and not champ(k).isHidden()]
ok("tranchées d'épandage : les trois champs", tranchees("anc_traitement", "tranchees_epandage") == list(pn.TRANCHEES))
ok("drains et patte d'araignée aussi", tranchees("anc_traitement", "drains") == tranchees("anc_traitement", "patte_d_araignee") == list(pn.TRANCHEES))
ok("filtre à sable : aucun champ de tranchée", tranchees("anc_traitement", "filtre_sable_vertical_draine") == [] and not champ("surface_m2").isHidden() and not champ("longueur_m").isHidden(), tranchees("anc_traitement", "filtre_sable_vertical_draine")); capture("10_fiche_filtre_a_sable")
ok("filtre à sable déjà rempli : le champ reste visible", tranchees("anc_traitement", "filtre_sable_vertical_draine", nb_tranchees=4) == ["nb_tranchees"])
ok("évacuation : tranchées d'infiltration seulement", tranchees("anc_evacuation", "tranchees_infiltration") == ["nb_tranchees"] and tranchees("anc_evacuation", "puits_infiltration") == [])
panneau.montrer_objet(objet(c.AUTOUR, "puits")); ok("Autour : fiche courte", any("Reçu dans un fichier" in l.text() for l in fiche().findChildren(QLabel)) and not fiche().champs)
ok("aucun signal pendant les fiches", pris() == [])

# ---------------------------------------------------------------- matériaux : une liste pour les conduites, une autre pour les fosses
materiaux = lambda: [champ("materiau").itemText(i) for i in range(champ("materiau").count())]
panneau.montrer_objet(objet(c.CONDUITE, "eaux_usees")); tuyau = materiaux(); capture("10_materiau_conduite")
panneau.montrer_objet(objet("anc_pretraitement", "fosse_toutes_eaux")); cuve = materiaux()
ok("matériaux des conduites et des fosses", {"PVC", "PVC annelé", "Fonte", "Acier", "Terre cuite"} <= set(tuyau) and "Maçonné" not in tuyau and "Maçonné" in cuve and "PVC" not in cuve, "%s | %s" % (tuyau, cuve))

# ---------------------------------------------------------------- valeurs reçues
panneau.montrer_objet(objet("anc_pretraitement", "fosse_toutes_eaux", volume_m3=1053.125, materiau="bois", annee_pose=1998, constat="suppose", etat_service="abandon", precision_xy="Z"))
ok("valeur hors liste affichée et gardée", champ("materiau").currentText() == "bois" and champ("materiau").currentData() == "bois" and champ("precision_xy").currentData() == "Z")
ok("réel affiché avec virgule, sans perte", champ("volume_m3").text() == "1053,125" and champ("annee_pose").text() == "1998")
ok("état sans bouton : aucun enfoncé, une ligne le dit", not any(b.isChecked() for b in fiche().boutons_etat.values()) and fiche().avis.isVisible() and "aucun bouton" in fiche().avis.text(), fiche().avis.text())
capture("11_hors_liste_etat_inconnu")
for k in ("volume_m3", "materiau", "annee_pose"):
    champ(k).setFocus(); app.processEvents()
ok("passer dans les champs n'émet rien", pris() == [])
panneau.montrer_objet(objet("anc_regard", "truc_inconnu")); ok("type hors liste affiché et gardé", fiche().titre.text() == "truc_inconnu" and champ("type").currentData() == "truc_inconnu")
panneau.montrer_objet(objet("anc_regard", "visite", constat=None, etat_service=None))
ok("état vide", fiche().avis.text() == "État non renseigné." and champ("volume_m3").text() == "" and champ("volume_m3").placeholderText() == "Non renseigné" and champ("type_reseau").currentText() == "Non renseigné")
ok("type : pas de « Non renseigné » proposé", champ("type").findText("Non renseigné") < 0)
avant = champ("type").currentIndex()
app.sendEvent(champ("type"), QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
ok("la molette ne change pas une liste", champ("type").currentIndex() == avant and pris() == [])

# ---------------------------------------------------------------- saisies
A = objet("anc_pretraitement", "fosse_toutes_eaux", "A", volume_m3=3.0, rotation=0.0)
B = objet("anc_pretraitement", "fosse_septique", "B", volume_m3=2.0)
panneau.montrer_objet(None); panneau.montrer_objet(A)
saisir(champ("volume_m3"), "4,5"); ok("rien n'est émis pendant la frappe", pris() == [])
entree(champ("volume_m3")); champ("annee_pose").setFocus(); app.processEvents()
ok("virgule : un seul signal après Entrée puis perte de la main", pris() == [("modifie", "A", {"volume_m3": 4.5})])
panneau.montrer_objet(A); ok("écriture refusée : l'ancienne valeur revient", champ("volume_m3").text() == "3")
saisir(champ("volume_m3"), "3.0"); entree(champ("volume_m3")); ok("même valeur : rien", pris() == [] and champ("volume_m3").text() == "3")
saisir(champ("volume_m3"), "5.25"); champ("annee_pose").setFocus(); app.processEvents(); ok("point accepté, émis à la perte de la main", pris() == [("modifie", "A", {"volume_m3": 5.25})])
saisir(champ("annee_pose"), "2019"); entree(champ("annee_pose")); r = pris(); ok("entier émis en int", r == [("modifie", "A", {"annee_pose": 2019})] and type(r[0][2]["annee_pose"]) is int)
for faux in ("abc", "nan", "-2", "1e999"):
    saisir(champ("volume_m3"), faux); entree(champ("volume_m3")); ok("saisie refusée et signalée : " + faux, pris() == [] and champ("volume_m3").property("faux") is True)
capture("12_saisie_refusee")
panneau.montrer_objet(None); panneau.montrer_objet(A)
saisir(champ("volume_m3"), ""); entree(champ("volume_m3")); ok("vider envoie None", pris() == [("modifie", "A", {"volume_m3": None})])
panneau.montrer_objet(A)
saisir(champ("volume_m3"), "7,"); panneau.montrer_objet(A)
ok("recharger garde la saisie en cours", champ("volume_m3").text() == "7," and pris() == [])
panneau.montrer_filieres(FILIERES, "f1"); panneau.historique("x", None); panneau.resume("y")
ok("les autres mises à jour aussi", champ("volume_m3").text() == "7," and pris() == [])
panneau.montrer_objet(B); app.processEvents(); ok("autre objet : saisie abandonnée sans signal", champ("volume_m3").text() == "2" and pris() == [])
panneau.montrer_objet(A)
saisir(champ("volume_m3"), "6"); clic(fiche().boutons_etat["projete"])
r = pris(); ok("valeur tapée puis clic sur un état : les deux, dans l'ordre", r == [("modifie", "A", {"volume_m3": 6.0}), ("modifie", "A", {"constat": None, "etat_service": "projete"})], str(r))
ok("bouton d'état enfoncé", fiche().boutons_etat["projete"].isChecked())
clic(fiche().boutons_etat["projete"]); ok("état déjà choisi : rien", pris() == [] and fiche().boutons_etat["projete"].isChecked())
clic(fiche().findChild(QPushButton, "tourner+15")); clic(fiche().findChild(QPushButton, "tourner+15"))
ok("deux +15° s'ajoutent", pris() == [("modifie", "A", {"rotation": 15.0}), ("modifie", "A", {"rotation": 30.0})])
panneau.montrer_objet(None); panneau.montrer_objet(A); clic(fiche().findChild(QPushButton, "tourner-15")); ok("−15° depuis 0 donne 345", pris() == [("modifie", "A", {"rotation": 345.0})])
saisir(champ("volume_m3"), "8"); clic(panneau.outils["annuler"] if panneau.outils["annuler"].isEnabled() else panneau.bouton_imprimer)
r = pris(); ok("la saisie part avant l'action d'un bouton", r[0] == ("modifie", "A", {"volume_m3": 8.0}) and len(r) == 2, str(r))
saisir(champ("volume_m3"), "9"); clic(panneau.outils["ouvrage"])
r = pris(); ok("la saisie part avant le changement d'outil", r == [("modifie", "A", {"volume_m3": 9.0}), ("outil", "ouvrage")], str(r))
clic(panneau.outils["selection"]); pris()
for s in ("dupliquer", "supprimer"):
    clic(fiche().findChild(QPushButton, s)); ok("fiche : " + s, pris() == [(s, "A")])
champ("materiau").setCurrentIndex(1); champ("materiau").activated.emit(1); ok("choisir dans une liste", pris() == [("modifie", "A", {"materiau": "beton"})])
com = champ("commentaire"); com.setFocus(); app.processEvents(); QTest.keyClicks(com, "ligne 1"); QTest.keyClick(com, Qt.Key.Key_Return); QTest.keyClicks(com, "ligne 2")
ok("commentaire : rien pendant la frappe", pris() == [])
champ("volume_m3").setFocus(); app.processEvents(); ok("commentaire : retours à la ligne gardés", pris() == [("modifie", "A", {"commentaire": "ligne 1\nligne 2"})])
ok("libellé du commentaire", fiche().champs["commentaire"].libelle == "Commentaire (non transmis)")
panneau.montrer_objet(objet(c.CONDUITE, "eaux_usees", "K", diametre_mm=100))
saisir(champ("fil_eau_amont"), "-0,35"); entree(champ("fil_eau_amont")); ok("fil d'eau négatif accepté", pris() == [("modifie", "K", {"fil_eau_amont": -0.35})])
for s in ("inverser", "supprimer"):
    clic(fiche().findChild(QPushButton, s)); ok("conduite : " + s, pris() == [(s, "K")])

R = objet("anc_regard", "visite", "R", volume_m3=1.0)
panneau.montrer_objet(R); saisir(champ("volume_m3"), "abc"); panneau.montrer_objet(A); panneau.montrer_objet(R)
ok("saisie abandonnée : ne revient pas après une autre table", champ("volume_m3").text() == "1" and pris() == [], champ("volume_m3").text())

# ---------------------------------------------------------------- boucle réelle : panneau -> gestes -> magasin -> panneau
gpkg = sortie / "panneau.gpkg"
for x in sortie.glob("panneau.gpkg*"): x.unlink()
shutil.copy(c.MODELE, gpkg)
couches = {t: QgsVectorLayer("%s|layername=%s" % (gpkg, t), t, "ogr") for t in c.TABLES}
m = Magasin(couches); fi = g.nouvel_id()
m.appliquer([(None, {"table": c.FILIERE, "id": fi, "v": dict(id=fi, numero="F-1", nature_plan="schema_indicatif", dessine_par="spanc", insee_commune="03066"), "pts": [(732000.0, 6560000.0)]})], "Filière")
ops = g.poser(fi, "anc_pretraitement", "fosse_toutes_eaux", (732000.0, 6560000.0), "vu", volume_m3=3.0); m.appliquer(ops, "Poser"); fosse = ops[0][1]["id"]
courant = [fosse]
def recharger():
    panneau.montrer_filieres([(fi, "F-1")], fi)
    panneau.historique(m.peut_annuler, m.peut_retablir)
    panneau.montrer_objet(next((o for o in m.objets(fi) if o["id"] == courant[0]), None))
m.change.connect(recharger)
ecrire = lambda i, v: m.appliquer(g.modifier(m.objets(fi), i, **v), "Modifier")
panneau.modifie.connect(ecrire)
lu = lambda: m.present("anc_pretraitement", fosse)["v"]
panneau.montrer_objet(None); recharger(); pris()
saisir(champ("volume_m3"), "4,5"); clic(fiche().boutons_etat["projete"]); app.processEvents()
ok("boucle : volume et état écrits", lu()["volume_m3"] == 4.5 and lu()["etat_service"] == "projete" and champ("volume_m3").text() == "4,5" and fiche().boutons_etat["projete"].isChecked())
pris(); clic(fiche().findChild(QPushButton, "tourner+15")); clic(fiche().findChild(QPushButton, "tourner+15"))
ok("boucle : deux +15°", lu()["rotation"] == 30.0 and champ("rotation").text() == "30")
saisir(champ("annee_pose"), "2020"); entree(champ("annee_pose")); ok("boucle : entier écrit", lu()["annee_pose"] == 2020)
i = champ("type").findData("fosse_septique"); champ("type").setCurrentIndex(i); champ("type").activated.emit(i); app.processEvents()
ok("boucle : type changé, en-tête à jour", lu()["type"] == "fosse_septique" and fiche().titre.text() == "Fosse septique")
saisir(champ("volume_m3"), "2"); champ("annee_pose").setFocus(); app.processEvents(); ok("boucle : perte de la main écrit", lu()["volume_m3"] == 2.0)
com = champ("commentaire"); com.setFocus(); QTest.keyClicks(com, "note"); champ("volume_m3").setFocus(); app.processEvents(); ok("boucle : commentaire écrit", lu()["commentaire"] == "note")
capture("13_boucle")
pris()
m.annuler(); app.processEvents(); ok("boucle : annuler recharge la fiche sans rien émettre", champ("commentaire").toPlainText() == "" and pris() == [])
panneau.modifie.disconnect(ecrire)

# ---------------------------------------------------------------- fenêtres
def pendant(appel, action):
    def jouer():
        d = app.activeModalWidget()
        try: action(d)
        except Exception:
            erreurs_qt.append(sys.exc_info()[1]); traceback.print_exc()
            if d: d.reject()
    QTimer.singleShot(100, jouer)
    return appel()

def voir(nom, puis):
    def f(d):
        capture(nom, d); ok("%s : hauteur < 680" % nom, d.height() < 680, "%d x %d" % (d.width(), d.height())); puis(d)
    return f

echap = lambda d: QTest.keyClick(d, Qt.Key.Key_Escape)
ok("réglages : Échap = None", pendant(lambda: pn.demander_reglages(panneau, {}), echap) is None)
def regler(d):
    b = bouton(d, "Enregistrer"); ok("réglages : refus sans nom ni métier", not b.isEnabled()); saisir(d.findChild(QWidget, "redacteur"), " S. D. "); ok("réglages : refus sans organisme ni métier", not b.isEnabled())
    l = d.findChild(QWidget, "metier"); ok("réglages : 13 métiers, constructeur et délégataire compris", {"constructeur", "delegataire"} <= {l.itemData(i) for i in range(l.count())} and sum(bool(l.itemData(i)) for i in range(l.count())) == 13, str(l.count()))
    saisir(d.findChild(QWidget, "organisme"), "SPANC fictif"); ok("réglages : refus sans métier", not b.isEnabled()); l = d.findChild(QWidget, "metier"); l.setCurrentIndex(l.findData("spanc")); clic(b)
ok("réglages : saisie", pendant(lambda: pn.demander_reglages(panneau, {}), voir("20_reglages", regler)) == {"redacteur": "S. D.", "organisme": "SPANC fictif", "metier": "spanc", "questions": True, "distance": 300})
def onglet_avert(d):
    t = d.findChild(QWidget, "distance"); ok("réglages : la distance suit la case", t.value() == 75 and not t.isEnabled()); d.findChild(QWidget, "questions").setChecked(True); t.setValue(80)
    d.findChild(QTabWidget).setCurrentIndex(1); capture("20c_reglages_avertissement", d); ok("réglages : « À propos » en bas", bouton(d, "À propos").isVisible())
    vu = []
    def fermer_a_propos():
        a = app.activeModalWidget()
        if a is None or a is d: QTimer.singleShot(100, fermer_a_propos); return
        vu.append(type(a).__name__); a.reject()
    QTimer.singleShot(200, fermer_a_propos); clic(bouton(d, "À propos")); ok("réglages : « À propos » s'ouvre, puis les réglages restent avec la saisie", vu == ["FenetreAPropos"] and d.isVisible() and t.value() == 80, (vu, d.isVisible(), t.value()))
    clic(bouton(d, "Enregistrer"))
ok("réglages : distance réglée gardée", pendant(lambda: pn.demander_reglages(panneau, dict(redacteur="S. D.", organisme="SPANC fictif", metier="spanc", questions=False, distance=75)), onglet_avert)["distance"] == 80)
ok("réglages : case décochée gardée", pendant(lambda: pn.demander_reglages(panneau, dict(redacteur="S. D.", organisme="SPANC fictif", metier="spanc", questions=False)), voir("20b_reglages", lambda d: clic(bouton(d, "Enregistrer"))))["questions"] is False)
ok("export : Échap = None", pendant(lambda: pn.demander_export(panneau, "9 ouvrages et 9 conduites", []), echap) is None)
ok("export : GML d'avance", pendant(lambda: pn.demander_export(panneau, "9 ouvrages et 9 conduites, la commune et le métier de celui qui a dessiné", []), voir("21_export", lambda d: clic(bouton(d, "Enregistrer…")))) == "gml")
alertes = ["La commune est absente ou mal formée.", "Deux conduites ont un bout qui ne touche ni ouvrage ni conduite."] * 4
def gpk(d):
    clic(d.findChild(QWidget, "gpkg")); capture("22_export_alertes", d); ok("export avec alertes : hauteur < 680", d.height() < 680, str(d.height())); clic(bouton(d, "Enregistrer…"))
ok("export : GeoPackage", pendant(lambda: pn.demander_export(panneau, "9 ouvrages et 9 conduites", alertes), gpk) == "gpkg")
entree_fenetre = lambda d: QTest.keyClick(d, Qt.Key.Key_Return)
ok("export : Entrée enregistre en GML", pendant(lambda: pn.demander_export(panneau, "1 ouvrage", []), entree_fenetre) == "gml")
ok("export : GeoPackage puis Entrée", pendant(lambda: pn.demander_export(panneau, "1 ouvrage", []), lambda d: (clic(d.findChild(QWidget, "gpkg")), entree_fenetre(d))) == "gpkg")
ok("remplacer : Entrée n'écrase rien", pendant(lambda: pn.demander_remplacer(panneau, "F-1"), entree_fenetre) is False)
ok("remplacer : Échap = False", pendant(lambda: pn.demander_remplacer(panneau, "F-1"), echap) is False)
ok("remplacer : oui", pendant(lambda: pn.demander_remplacer(panneau, "F-1"), voir("23_remplacer", lambda d: clic(bouton(d, "Remplacer")))) is True)

for nom, appel, bouton_oui, code in (("24_meme_numero", lambda: pn.demander_meme(panneau, "F-3"), "C'est la même : remplacer", "remplacer"),
                                      ("25_signer", lambda: pn.demander_signer(panneau, "Dessiné par SPANC fictif, le 10/03/2026"), "Signer et exporter", "signer")):
    ok("%s : Échap = None" % nom, pendant(appel, echap) is None)
    ok("%s : réponse" % nom, pendant(appel, voir(nom, lambda d: clic(bouton(d, bouton_oui)))) == code)
ok("même numéro : importer à part", pendant(lambda: pn.demander_meme(panneau, "F-3"), lambda d: clic(bouton(d, "Non : importer à part"))) == "apart")
ok("même numéro : Entrée n'écrase rien", pendant(lambda: pn.demander_meme(panneau, "F-3"), entree_fenetre) is None)
ok("signer : exporter sans signer", pendant(lambda: pn.demander_signer(panneau, ""), lambda d: clic(bouton(d, "Exporter sans signer"))) == "sans")
pendant(lambda: pn.montrer_notes(panneau, "Import", ["Conduite : longueur nulle (2 cas)."] + ["1 objet existant gardé : le fichier contient un projet."] * 30), voir("26_notes", lambda d: clic(bouton(d, "Fermer"))))

f = {"table": c.FILIERE, "id": "f9", "v": dict(id="f9", numero="F-3", nature_plan="schema_indicatif", dessine_par="prestataire", commentaire="x", idu="y"), "pts": [(0, 0)]}
d = pn.FicheFiliere(panneau, f, neuve=True); d.show(); app.processEvents()
appels = []; d.chercher.connect(lambda: appels.append("chercher")); d.supprimer.connect(lambda: appels.append("supprimer"))
ok("nouvelle : « Créer », pas de « Supprimer »", d.bouton_ok.text() == "Créer" and not d.bouton_supprimer.isVisible() and d.windowTitle() == "Nouvelle filière")
capture("24_filiere_neuve", d)
clic(d.bouton_ok); ok("OK refusé sans code INSEE", d.isVisible() and d.erreur.isVisible())
capture("25_filiere_refus", d)
for faux in ("0306", "ABCDE", "2C001", "030661"):
    saisir(d.commune, faux); clic(d.bouton_ok); ok("OK refusé : " + faux, d.isVisible())
clic(d.bouton_chercher); ok("Chercher émet le signal", appels == ["chercher"])
saisir(d.commune, ""); d.commune_trouvee(None, None); ok("commune non trouvée", d.nom_commune.text() == "Commune non trouvée : saisissez le code INSEE.")
d.commune_trouvee("03310", "Vichy"); ok("commune trouvée", d.commune.text() == "03310" and d.nom_commune.text() == "Vichy")
saisir(d.commune, "2b033"); d.commune_trouvee("03310", "Vichy"); ok("un code saisi à la main n'est pas écrasé", d.commune.text() == "2b033" and "gardé" in d.nom_commune.text())
capture("26_filiere_code_garde", d)
saisir(d.capacite, "abc"); clic(d.bouton_ok); ok("OK refusé : capacité fausse", d.isVisible() and "Capacité" in d.erreur.text())
saisir(d.capacite, "5"); clic(d.bouton_ok)
v = d.valeurs()
ok("OK accepté (2B) et valeurs", not d.isVisible() and v == {"numero": "F-3", "insee_commune": "2B033", "nature_plan": "schema_indicatif", "capacite_eh": 5}, str(v))
f["v"].update(numero=None, insee_commune="99001", nature_plan="autre_chose", dessine_par=None, capacite_eh=None)
d = pn.FicheFiliere(panneau, f); d.show(); app.processEvents(); d.supprimer.connect(lambda: appels.append("supprimer"))
ok("existante : « Enregistrer » et « Supprimer la filière »", d.bouton_ok.text() == "Enregistrer" and d.bouton_supprimer.isVisible())
clic(d.bouton_supprimer); ok("supprimer la filière : signal, fenêtre laissée au plugin", appels[-1] == "supprimer" and d.isVisible())
v = d.valeurs(); ok("vide = None, hors liste gardée", v == {"numero": None, "insee_commune": "99001", "nature_plan": "autre_chose", "capacite_eh": None}, str(v))
capture("27_filiere_existante", d); d.reject()
d = pn.FicheFiliere(panneau, {"table": c.FILIERE, "id": "f8", "v": {"id": "f8"}, "pts": [(0, 0)]}, neuve=True)
ok("nature du plan toujours remplie", d.valeurs()["nature_plan"] == "schema_indicatif" and d.nature.findText("Non renseigné") < 0)
ok("les fenêtres n'émettent rien sur le panneau", pris() == [])

# ---------------------------------------------------------------- icônes absentes, puis thème sombre
vraies = pn.ICONES
fenetre.hide(); fenetre, panneau = neuf(sortie / "pas_d_icones")
panneau.montrer_filieres(FILIERES, "f1"); panneau.resume("8 ouvrages, 7 conduites · Bureau d'études"); capture("30_sans_icones"); etroit("sans icônes")
ok("sans icônes : les boutons gardent leur texte", all(b.icon().isNull() and b.text() and b.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly for b in panneau.outils.values()))
pn.ICONES = vraies
sombre = QPalette()
for role, coul in (("Window", "#31363b"), ("WindowText", "#eff0f1"), ("Base", "#232629"), ("AlternateBase", "#31363b"), ("Text", "#eff0f1"), ("Button", "#3b4045"), ("ButtonText", "#eff0f1"),
                   ("Highlight", "#3daee9"), ("HighlightedText", "#101010"), ("Mid", "#6a7075"), ("Dark", "#1b1e20"), ("Light", "#50565c"), ("PlaceholderText", "#8a9095"), ("Link", "#5fc0f0"),
                   ("ToolTipBase", "#31363b"), ("ToolTipText", "#eff0f1")):
    sombre.setColor(getattr(QPalette.ColorRole, role), QColor(coul))
for groupe_role in ("WindowText", "Text", "ButtonText"):
    sombre.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, groupe_role), QColor("#6f757a"))
app.setPalette(sombre)
fenetre.hide(); fenetre, panneau = neuf()
panneau.sans_fichier(True); capture("40_sombre_accueil"); panneau.sans_fichier(False)
panneau.montrer_filieres(FILIERES, "f1"); panneau.resume("8 ouvrages, 7 conduites · SPANC"); panneau.historique("Poser", None); capture("41_sombre_selection")
panneau.montrer_objet(objet("anc_pretraitement", "fosse_toutes_eaux", volume_m3=3.0, materiau="beton")); capture("42_sombre_fiche")
panneau.montrer_objet(objet(c.CONDUITE, "eaux_usees", constat="suppose", etat_service="projete")); capture("43_sombre_fiche_conduite")
clic(panneau.outils["ouvrage"]); clic(panneau.tuiles["anc_pretraitement", "fosse_toutes_eaux"]); capture("44_sombre_palette")
clic(panneau.outils["conduite"]); capture("45_sombre_conduites")
pendant(lambda: pn.demander_export(panneau, "9 ouvrages et 9 conduites", alertes[:2]), voir("46_sombre_export", echap))
pendant(lambda: pn.demander_reglages(panneau, dict(redacteur="Seraf", organisme="SPANC fictif", metier="spanc")), voir("47_sombre_reglages", echap))

ok("aucune exception dans les réactions aux clics", not erreurs_qt, str(erreurs_qt[:3]))
print(Qgis.QGIS_VERSION, ":", "%d essai(s) ratés %s" % (len(rates), rates) if rates else "tout est bon")
sys.stdout.flush(); os._exit(bool(rates))
