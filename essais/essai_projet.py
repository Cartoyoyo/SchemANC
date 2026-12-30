# -*- coding: utf-8 -*-
"""Essai de projet.py, sans fenêtre : python-qgis essais/essai_projet.py <dossier de sortie>. Tout se passe sur des copies."""
import hashlib, json, os, shutil, sqlite3, subprocess, sys, threading, time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
# Pas de mode « offscreen » sous Windows : sous Qt6 il abîme les lettres des icônes. Aucune fenêtre ne s'ouvre (pas d'interface).
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if os.name == "nt" else "offscreen")
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE.parent))
from qgis.core import (Qgis, QgsApplication, QgsBlockingNetworkRequest, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsExpression,
                       QgsExpressionContext, QgsExpressionContextUtils, QgsFeature, QgsGeometry, QgsMapRendererSequentialJob, QgsMapSettings,
                       QgsPointXY, QgsProject, QgsRectangle, QgsVectorLayer)
from qgis.PyQt.QtCore import QEventLoop, QLocale, QSize, QTimer, QUrl
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtNetwork import QNetworkRequest
QLocale.setDefault(QLocale(QLocale.Language.French, QLocale.Country.France))
app = QgsApplication([], False); app.initQgis()
app.setFont(QFont("Arial"))
from SchemANC import catalogue as c, gestes as g, projet as pr
from SchemANC.magasin import ErreurMagasin, Magasin

V = str(Qgis.QGIS_VERSION_INT // 100)
sortie = Path(sys.argv[1]).resolve() / V
shutil.rmtree(sortie, ignore_errors=True)
dos = sortie / "Dossier d'essai é à ç"
dos.mkdir(parents=True)
rates, non_verifie = [], []


def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail)
    if not vrai: rates.append(nom)


def leve(f):
    try:
        f()
    except ErreurMagasin as e:
        return str(e)
    return None


def depuis_git(rev, nom):
    p = sortie / nom
    git = shutil.which("git") or str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git" / "cmd" / "git.exe")
    p.write_bytes(subprocess.check_output([git, "-C", str(RACINE.parent / "Flash-ANC"), "show", rev]))
    return p


def requete(fichier, sql, args=()):
    with closing(sqlite3.connect(fichier)) as x:
        return x.execute(sql, args).fetchall()


empreinte = lambda p: hashlib.sha1(Path(p).read_bytes()).hexdigest()
v01 = depuis_git("a678a19:telechargement/flash_anc_exemple.gpkg", "v01.gpkg")
demo = depuis_git("HEAD:exemples/geopackage/flash_anc_demonstration.gpkg", "demo.gpkg")

# ---------------------------------------------------------------- fichier
neuf = str(dos / "filières neuves.gpkg")
ok("créer un fichier", pr.creer_fichier(neuf) == neuf and empreinte(neuf) == empreinte(c.MODELE))
ok("pas d'écrasement sans ecraser=True", leve(lambda: pr.creer_fichier(neuf)) is not None)
Path(neuf + "-wal").write_bytes(b"reste")
pr.creer_fichier(neuf, ecraser=True)
ok("écraser retire le -wal resté", not os.path.exists(neuf + "-wal") and empreinte(neuf) == empreinte(c.MODELE))
try:
    pr.creer_fichier(sortie / "absent" / "x.gpkg"); msg = None
except OSError as e:
    msg = str(e)
ok("dossier absent : message, attrapable en OSError", bool(msg), msg or "")
ok("aucun fichier temporaire laissé", sorted(p.name for p in dos.iterdir()) == ["filières neuves.gpkg"])
ok("niveau 0.3", pr.niveau(neuf) == "0.3" and pr.controler_fichier(neuf) is None and pr.niveau(demo) == "0.3")
ok("niveau 0.1 : message", pr.niveau(v01) == "0.1" and bool(pr.controler_fichier(v01)), pr.controler_fichier(v01))
(sortie / "faux.gpkg").write_bytes(b"pas une base" * 100)
with closing(sqlite3.connect(sortie / "autre.gpkg")) as x: x.execute("create table t(a)")
shutil.copy(c.MODELE, sortie / "srs.gpkg")
with closing(sqlite3.connect(sortie / "srs.gpkg")) as x, x: x.execute("update gpkg_geometry_columns set srs_id = 4326 where table_name = 'anc_regard'")
shutil.copy(c.MODELE, sortie / "champ.gpkg")
with closing(sqlite3.connect(sortie / "champ.gpkg")) as x, x: x.execute("alter table anc_traitement drop column longueur_m")
for nom in ("absent.gpkg", "faux.gpkg", "autre.gpkg", "srs.gpkg", "champ.gpkg"):
    m = pr.controler_fichier(sortie / nom)
    ok("refus : %s" % nom, pr.niveau(sortie / nom) is None and bool(m), m)
restes = [x.name for x in list(sortie.rglob("*-wal")) + list(sortie.rglob("*-shm"))]
ok("le contrôle ne crée ni -wal ni -shm", not restes, str(restes))
ok("chemin UNC sans exception", pr.niveau(r"\\serveur-absent\partage\x.gpkg") is None)

# ---------------------------------------------------------------- mise à niveau
modele = sortie / "modele.gpkg"; shutil.copy(c.MODELE, modele)   # jamais de lecture SQLite directe dans format/
vieux = dos / "ancien été.gpkg"
shutil.copy(v01, vieux)
comptes = lambda f: {t: requete(f, "select count(*) from %s" % t)[0][0] for t in c.TABLES if t != c.AUTOUR}
avant, h = comptes(vieux), empreinte(vieux)
verrou = sqlite3.connect(vieux); verrou.execute("begin exclusive")
m = leve(lambda: pr.mettre_a_niveau(vieux))
verrou.rollback(); verrou.close()
ok("fichier verrouillé : message, rien n'est changé", bool(m) and empreinte(vieux) == h, m or "")
ok("aucune sauvegarde ne reste après l'échec", not list(dos.glob("*sauvegarde*")), str([x.name for x in dos.glob("*sauvegarde*")]))
ok("ouvrir refuse un 0.1 sans le changer", bool(leve(lambda: pr.ouvrir(QgsProject(), vieux))) and empreinte(vieux) == h)
sauve = pr.mettre_a_niveau(vieux)
ok("sauvegarde à côté, en 0.1, mêmes objets", sauve and Path(sauve).parent == dos and pr.niveau(sauve) == "0.1" and comptes(sauve) == avant, Path(sauve).name)
ok("fichier en 0.2, mêmes objets", pr.niveau(vieux) == "0.2" and comptes(vieux) == avant, str(avant))
ok("second appel : rien", pr.mettre_a_niveau(vieux) is None and len(list(dos.glob("*sauvegarde*"))) == 1)
table = lambda f: requete(f, "select * from pragma_table_info('anc_environnement')")
ok("table identique au modèle", table(vieux) == table(modele), "" if table(vieux) == table(modele) else str((table(vieux), table(modele))))
listes = lambda f: sorted(requete(f, "select liste, code, icone from anc_liste_valeurs"), key=str)   # les libellés du fichier restent les siens
ok("mêmes codes et icônes que le modèle", listes(vieux) == listes(modele))
commentaires = lambda f: requete(f, "select column_name, description from gpkg_data_columns where table_name = 'anc_environnement' order by 1")
ok("descriptions des champs reprises", commentaires(vieux) == commentaires(modele))
ok("style de la nouvelle table", requete(vieux, "select count(*) from layer_styles where f_table_name = 'anc_environnement'")[0][0] == 1)
ok("base intègre", requete(vieux, "pragma integrity_check")[0][0] == "ok")
P = QgsProject.instance()
P.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
couches = pr.ouvrir(P, str(vieux))
mag = Magasin(couches)
fil = mag.filieres()[0]["id"]
ops = g.poser(fil, c.AUTOUR, "puits", (700001.0, 6600001.0), "vu")
mag.appliquer(ops, "Poser")
ok("un objet « Autour » s'écrit après la mise à niveau", mag.present(c.AUTOUR, ops[0][1]["id"]) is not None)
del mag

# un 0.1 en mode WAL, lu par un autre logiciel pendant la mise à niveau
wal = dos / "ancien wal.gpkg"; shutil.copy(v01, wal)
lecteur = sqlite3.connect(wal); lecteur.execute("pragma journal_mode=wal"); lecteur.execute("update anc_liste_valeurs set libelle = 'dans le journal' where liste = 'sens'"); lecteur.commit()
lecteur.execute("select count(*) from anc_regard").fetchall()
ok("0.1 en mode WAL reconnu", pr.niveau(wal) == "0.1")
s2 = pr.mettre_a_niveau(wal)
ok("0.1 en mode WAL : à niveau, contenu du journal gardé", pr.niveau(wal) == "0.2" and requete(s2, "select distinct libelle from anc_liste_valeurs where liste = 'sens'") == [("dans le journal",)]
   and requete(wal, "select distinct libelle from anc_liste_valeurs where liste = 'sens'") == [("dans le journal",)] and requete(wal, "pragma integrity_check")[0][0] == "ok")
lecteur.close()

# ---------------------------------------------------------------- couches du projet
couches = pr.ouvrir(P, str(demo))   # remplace le fichier précédent
ordre = lambda p: [n.layer().name() for n in p.layerTreeRoot().findGroup(pr.GROUPE).findLayers()]
attendu = [n for _t, n in pr.NOMS]
ok("toutes les tables", set(couches) == set(c.TABLES) and all(l.isValid() for l in couches.values()))
ok("un seul groupe, en haut, dans l'ordre", [x.name() for x in P.layerTreeRoot().children()] == [pr.GROUPE] and ordre(P) == attendu, ", ".join(ordre(P)))
ok("seules les couches du plugin restent", len(P.mapLayers()) == len(c.TABLES))


def categories(couche):
    r = couche.renderer()
    liste = r.categories()
    return len(liste)


ok("styles par type", all(couches[t].renderer().type() == "categorizedSymbol" and categories(couches[t]) == len(c.types_de(t)) for t in c.OUVRAGES + [c.CONDUITE]))
ok("étiquettes sur les ouvrages ; conduites en obstacle", all(couches[t].labelsEnabled() == (t in c.OUVRAGES + [c.CONDUITE]) for t in c.TABLES)
   and not couches[c.CONDUITE].labeling().settings().drawLabels)
ok("ouvrir deux fois : mêmes couches", pr.ouvrir(P, str(demo))["anc_regard"] is couches["anc_regard"] and len(P.mapLayers()) == len(c.TABLES))
m = leve(lambda: pr.ouvrir(P, str(sortie / "faux.gpkg")))
ok("ouvrir un faux fichier : message, projet intact", bool(m) and len(P.mapLayers()) == len(c.TABLES))
r = pr.retrouver(P)
ok("retrouver", r is not None and all(r[t] is couches[t] for t in c.TABLES))
clone = couches["anc_regard"].clone(); clone.setSubsetString("1 = 0"); P.addMapLayer(clone, False); P.layerTreeRoot().insertLayer(0, clone)
ok("retrouver ignore une copie filtrée", pr.retrouver(P)["anc_regard"] is couches["anc_regard"])
P.removeMapLayer(clone.id())

# enregistrement et réouverture
travail = dos / "mes filières.gpkg"
shutil.copy(demo, travail)
couches = pr.ouvrir(P, str(travail))
qgz = str(dos / "projet été.qgz")
ok("enregistrer le projet", P.write(qgz))
relu = QgsProject()
ok("relire le projet", relu.read(qgz))
r = pr.retrouver(relu)
ok("retrouver après réouverture", r is not None and set(r) == set(c.TABLES))
if r:
    ok("ordre et noms conservés", ordre(relu) == attendu)
    ok("styles et étiquettes conservés", all(r[t].labelsEnabled() and r[t].labeling().settings().fieldName == couches[t].labeling().settings().fieldName for t in c.OUVRAGES)
       and r["anc_regard"].renderer().type() == "categorizedSymbol")
    ok("les données se relisent", len(Magasin(r).filieres()) == len(Magasin(couches).filieres()), str(len(Magasin(r).filieres())))
relu.clear(); del relu, r
ailleurs = sortie / "projet_deplace"; ailleurs.mkdir()
shutil.copy(qgz, ailleurs / "p.qgz"); shutil.copy(travail, sortie / "mis_de_cote.gpkg")
texte_qgz = ailleurs / "p.qgz"
import zipfile
with zipfile.ZipFile(texte_qgz) as z:
    contenu = {n: z.read(n) for n in z.namelist()}
with zipfile.ZipFile(texte_qgz, "w") as z:
    for n, d in contenu.items():
        z.writestr(n, d.replace("mes filières.gpkg".encode(), b"disparu.gpkg") if n.endswith(".qgs") else d)
casse = QgsProject(); casse.read(str(texte_qgz))
ok("fichier déplacé : retrouver renvoie None", pr.retrouver(casse) is None, "%d couches invalides" % sum(not l.isValid() for l in casse.mapLayers().values()))
ok("ouvrir remplace les couches invalides", pr.ouvrir(casse, str(travail)) and pr.retrouver(casse) is not None and len(casse.mapLayers()) == len(c.TABLES))
casse.clear()
ok("projet vide : retrouver None", pr.retrouver(QgsProject()) is None)

# ---------------------------------------------------------------- étiquettes = gestes.etiquette
gpkg = sortie / "etiquettes.gpkg"; shutil.copy(c.MODELE, gpkg)
pe = QgsProject(); ce = pr.ouvrir(pe, str(gpkg))
etats = [(x, s) for x in (None, "", "vu", "suppose", "bizarre") for s in (None, "", "en_service", "abandon", "projete")]
valeurs = [None, 0.0, 0.2, 3.0, 4.5, 6.41, 12.345678, 1234.5, 99999.96, 100.0, 1000.0, 10000.0, 100000.0, 0.001, -2.5]
total, fautes, types_vus, temoin = 0, [], 0, 0
for t in c.OUVRAGES:
    couche = ce[t]
    champs = couche.fields()
    noms = [x.name() for x in champs]
    codes = [x.code for x in c.types_de(t)] + ["inconnu_d_ailleurs", ""]
    types_vus += len(codes) - 2
    cas = [dict(type=k, constat=a, etat_service=s, volume_m3=3.0, surface_m2=25.0) for k in codes for a, s in etats]
    cas += [dict(type=k, constat=None, etat_service="projete", volume_m3=a, surface_m2=b) for k in codes for a, b in [(v, None) for v in valeurs] + [(None, v) for v in valeurs] + [(3.0, 20.0)]]
    entites = []
    for i, v in enumerate(cas):
        f = QgsFeature(champs)
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(700000 + i % 100, 6600000)))
        for n, x in dict(v, id="%s-%d" % (t, i), id_filiere="f").items():
            if n in noms and x is not None:
                f[n] = x
        entites.append(f)
    fait, _l = couche.dataProvider().addFeatures(entites)
    assert fait, couche.dataProvider().errors()
    pal = couche.labeling().settings()
    expr = QgsExpression(pal.fieldName)
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(couche))
    mg = Magasin(ce)
    expr.prepare(ctx)
    for f in couche.getFeatures():
        ctx.setFeature(f)
        recu = expr.evaluate(ctx)
        o = mg._objet(t, f)
        voulu = g.etiquette(o)
        total += 1
        temoin += recu != g.etiquette(g.copie(o, constat=None, etat_service="projete"))
        recu = (recu or "").replace("\n", " ")
        if expr.hasEvalError() or recu != voulu:
            fautes.append((t, o["v"], recu, voulu, expr.evalErrorString()))
    dist = QgsExpression(pal.dataDefinedProperties().property(type(pal).Property.LabelDistance).expressionString())
    dist.prepare(ctx)
    mauvaises = []
    for f in couche.getFeatures():
        ctx.setFeature(f)
        d = dist.evaluate(ctx)
        if dist.hasEvalError() or d is None or not 0 < float(d) <= 0.51 * g.taille(mg._objet(t, f)) + 0.12:
            mauvaises.append((t, f["type"], d, dist.evalErrorString()))
    ok("distance des étiquettes : %s" % t, not mauvaises, str(mauvaises[:2]))
ok("étiquettes égales à gestes.etiquette", not fautes and total > 4000, "%d entités, %d types, %d écarts %s" % (total, types_vus, len(fautes), fautes[:3]))
ok("témoin : la comparaison sait échouer", temoin > 0, str(temoin))
pe.clear()

# ---------------------------------------------------------------- rendu de la démonstration
P.clear(); P.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
couches = pr.ouvrir(P, str(demo))
mag = Magasin(couches)
filieres = mag.filieres()


def rendu(calques, etendue, largeur, hauteur, nom=None, attendre=120000):
    s = QgsMapSettings(); s.setLayers(calques); s.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
    s.setOutputSize(QSize(largeur, hauteur)); s.setOutputDpi(96); s.setBackgroundColor(QColor("white")); s.setExtent(etendue)
    s.setFlag(Qgis.MapSettingsFlag.Antialiasing, True); s.setFlag(Qgis.MapSettingsFlag.DrawLabeling, True)
    j = QgsMapRendererSequentialJob(s); boucle = QEventLoop(); j.finished.connect(boucle.quit); QTimer.singleShot(attendre, boucle.quit)
    j.start(); boucle.exec()
    if j.isActive(): j.cancel()
    im = j.renderedImage()
    if nom: im.save(str(sortie / nom))
    res = j.takeLabelingResults()
    return im, [x.labelText.replace("\n", " ") for x in res.allLabels() if x.labelText] if res else [], s.scale()


def calques(p):
    return [n.layer() for n in p.layerTreeRoot().findLayers() if n.isVisible()]


def cadre(objets, largeur, hauteur, echelle=None):
    x0, y0, x1, y1 = g.emprise(objets, 3.0)
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    par_px = 0.0254 / 96 * echelle if echelle else max((x1 - x0) / largeur, (y1 - y0) / hauteur)
    return QgsRectangle(mx - largeur * par_px / 2, my - hauteur * par_px / 2, mx + largeur * par_px / 2, my + hauteur * par_px / 2)


richesse = sorted(filieres, key=lambda f: -len({o["table"] for o in mag.objets(f["id"])}))
for i, f in enumerate(richesse[:3]):
    objets = mag.objets(f["id"])
    im, textes, ech = rendu(calques(P), cadre(objets, 1400, 1000), 1400, 1000, "filiere_%d.png" % (i + 1))
    voulus = [g.etiquette(o) for o in objets if o["table"] in c.OUVRAGES]
    manque = list(voulus)
    for t in textes:
        if t in manque: manque.remove(t)
    ok("filière %s : toutes les étiquettes sur l'image" % f["v"].get("numero"), ech <= 500 and not manque, "1/%.0f, %d attendues, manque %s" % (ech, len(voulus), manque))
objets = mag.objets(richesse[0]["id"])
for ech, visible in ((400, True), (500, True), (600, False)):
    _im, textes, e = rendu(calques(P), cadre(objets, 700, 500, ech), 700, 500, "echelle_%d.png" % ech)
    ok("au 1/%d : étiquettes %s" % (ech, "visibles" if visible else "cachées"), bool(textes) == visible, "%d (1/%.1f)" % (len(textes), e))

# une filière dessinée comme à la main : volumes, surfaces, états, un ouvrage tourné
P.clear(); P.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
main = sortie / "main.gpkg"; shutil.copy(c.MODELE, main)
couches = pr.ouvrir(P, str(main)); mag = Magasin(couches); fil = g.nouvel_id()


def pose(table, code, x, y, etat, **v):
    ops = g.poser(fil, table, code, (700000 + x, 6600000 + y), etat, **v); mag.appliquer(ops, "Poser"); return ops[0][1]["id"]


ids = [pose("anc_regard", "controle", 0, 0, "vu"), pose("anc_pretraitement", "fosse_toutes_eaux", 5, 0, "projete", volume_m3=4.5),
       pose("anc_regard", "repartition", 10, 0, "suppose"), pose("anc_traitement", "tranchees_epandage", 21, 0, "projete", surface_m2=45.0),
       pose("anc_pretraitement", "bac_a_graisse", 3, 6, "hors_service", volume_m3=0.2, rotation=90.0)]
for a, b in zip(ids[:4], ids[1:4]):
    pa, pb = g.ports(mag.present(*[(t, a) for t in c.OUVRAGES if mag.present(t, a)][0])), g.ports(mag.present(*[(t, b) for t in c.OUVRAGES if mag.present(t, b)][0]))
    mag.appliquer(g.tracer(mag.objets(fil), fil, "eaux_usees", [{"xy": pa[-1 if len(pa) < 2 else 1][1:], "ouvrage": a}, {"xy": pb[0][1:], "ouvrage": b}], "vu"), "Tracer")
objets = mag.objets(fil)
for ech in (150, 250):
    _im, textes, _e = rendu(calques(P), cadre(objets, 1200, 700, ech), 1200, 700, "a_la_main_%d.png" % ech)
    ok("filière avec volumes et états au 1/%d" % ech, sorted(textes) == sorted(g.etiquette(o) for o in objets if o["table"] in c.OUVRAGES), str(textes))

# les exemples Flash-ANC, à l'échelle où QGIS les montre à l'écran
exemple = depuis_git("HEAD:exemples/geopackage/flash_anc_exemple.gpkg", "exemple.gpkg")
for source, nom in ((exemple, "exemple"), (demo, "demo")):
    P.clear(); P.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
    couches = pr.ouvrir(P, str(source)); mag = Magasin(couches)
    for f in mag.filieres()[:3]:
        objets = mag.objets(f["id"])
        for ech in (300, 200):
            _im, textes, _e = rendu(calques(P), cadre(objets, 1100, 600, ech), 1100, 600, "%s_%s_%d.png" % (nom, f["v"]["numero"], ech))
            voulus = [g.etiquette(o) for o in objets if o["table"] in c.OUVRAGES]
            ok("%s %s au 1/%d : chaque ouvrage a son étiquette" % (nom, f["v"]["numero"], ech), not [t for t in voulus if t not in textes])

# le canevas suit-il un changement d'état écrit par le magasin ?
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtTest import QTest
P.clear(); P.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
suivi = sortie / "suivi.gpkg"; shutil.copy(c.MODELE, suivi)
couches = pr.ouvrir(P, str(suivi)); mag = Magasin(couches); fil = g.nouvel_id()
fosse = pose("anc_pretraitement", "fosse_toutes_eaux", 0, 0, "projete", volume_m3=4.5)
toile = QgsMapCanvas(); toile.resize(700, 500); toile.setCachingEnabled(True); toile.setParallelRenderingEnabled(True)
toile.setDestinationCrs(P.crs()); toile.setLayers(calques(P)); toile.setExtent(cadre(mag.objets(fil), 700, 500, 300)); toile.show()


def lus():
    QTest.qWait(1200); toile.waitWhileRendering(); QTest.qWait(300)
    res = toile.labelingResults(False)
    return [x.labelText.replace("\n", " ") for x in res.allLabels() if x.labelText] if res else []


ok("canevas : étiquette de départ", lus() == ["Fosse toutes eaux 4,5 m³ (projeté)"])
for etat, fin in (("suppose", " (supposé)"), ("vu", ""), ("hors_service", " (hors service)")):
    mag.appliquer(g.modifier(mag.objets(fil), fosse, **c.valeurs_etat(etat)), "État")
    r = lus()
    ok("canevas : état %s affiché" % etat, r == ["Fosse toutes eaux 4,5 m³" + fin], str(r))
toile.hide()

# flèches de sens, et légende sans flèche
from qgis.core import QgsRenderContext
P.clear(); P.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
fleches = sortie / "fleches.gpkg"; shutil.copy(c.MODELE, fleches)
couches = pr.ouvrir(P, str(fleches)); mag = Magasin(couches); fil = g.nouvel_id()


def conduite(code, points, **v):
    ops = g.tracer(mag.objets(fil), fil, code, [{"xy": (700000 + x, 6600000 + y)} for x, y in points], "vu")
    for _a, o in ops:
        o["v"].update(v)
    mag.appliquer(ops, "Tracer")


conduite("eaux_usees", [(-10, 6), (10, 6)])                      # vers l'est
conduite("eaux_pluviales", [(10, 2), (-10, 2)])                  # vers l'ouest
conduite("eaux_usees", [(-6, -12), (-6, -1)])                    # vers le nord
conduite("eaux_usees", [(-10, -16), (10, -16)], sens="inconnu")
conduite("eaux_usees", [(-2, -8), (10, -8)], sens=None)
conduite("ventilation", [(-2, -4), (10, -4)])
image_fleches = rendu([couches[c.CONDUITE]], QgsRectangle(699987, 6599981, 700013, 6600009), 520, 560, "fleches.png")[0]
s = 20.0   # pixels par mètre


def blanc(x, y):
    return QColor(image_fleches.pixel(int((x + 13) * s), int((9 - y) * s))).lightness() > 245


ok("flèche au milieu des conduites « sens du tracé »", blanc(0, 6) and blanc(0, 2) and blanc(-6, -6.5))
ok("pas de flèche : sens inconnu ou vide, ventilation", not (blanc(0, -16) or blanc(4, -8) or blanc(4, -4)))
brut = QgsVectorLayer("%s|layername=%s" % (fleches, c.CONDUITE), "brut", "ogr")
pr._style_modele(brut, c.CONDUITE)


def vignettes(couche):
    r = couche.renderer()
    liste = r.categories()
    return [x.symbol().asImage(QSize(48, 24)) for x in liste]


differentes = [i for i, (a, b) in enumerate(zip(vignettes(couches[c.CONDUITE]), vignettes(brut))) if a != b]
ok("légende : mêmes vignettes que le modèle", not differentes, str(differentes))


def chevauchements(echelle, objets):
    """(étiquettes posées sur l'icône d'un autre ouvrage, nombre d'étiquettes) au rendu."""
    s_ = QgsMapSettings(); s_.setLayers(calques(P)); s_.setDestinationCrs(P.crs()); s_.setOutputSize(QSize(1100, 600)); s_.setOutputDpi(96)
    s_.setExtent(cadre(objets, 1100, 600, echelle)); s_.setFlag(Qgis.MapSettingsFlag.DrawLabeling, True)
    j = QgsMapRendererSequentialJob(s_); j.start(); j.waitForFinished()
    res = j.takeLabelingResults(); etiquettes = [x for x in res.allLabels() if x.labelText]
    n = 0
    for x in etiquettes:
        for o in objets:
            if o["table"] in c.OUVRAGES:
                px, py = o["pts"][0]; d = g.taille(o) * 0.3
                propre = x.layerID == couches[o["table"]].id() and x.featureId == next(f.id() for f in couches[o["table"]].getFeatures() if f["id"] == o["id"])
                if not propre and x.labelRect.intersects(QgsRectangle(px - d, py - d, px + d, py + d)):
                    n += 1; break
    paires = sum(1 for i, a in enumerate(etiquettes) for b in etiquettes[i + 1:] if a.labelRect.intersects(b.labelRect) and a.labelRect.intersect(b.labelRect).area() > 0.3)
    return n, len(etiquettes), paires


for source, nom in ((exemple, "exemple"), (demo, "demo")):
    P.clear(); P.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
    couches = pr.ouvrir(P, str(source)); mag = Magasin(couches)
    for ech in (300, 500):
        total_n = [chevauchements(ech, mag.objets(f["id"])) for f in mag.filieres()]
        sur, sur_total, paires = (sum(x) for x in zip(*total_n))
        ok("%s au 1/%d : étiquettes qui se couvrent" % (nom, ech), paires <= sur_total * 0.005, "%d paires" % paires)
        ok("%s au 1/%d : étiquettes sur une autre icône" % (nom, ech), sur <= sur_total * (0.03 if ech == 300 else 0.1), "%d sur %d" % (sur, sur_total))

# ---------------------------------------------------------------- système de coordonnées
def jamais():
    raise AssertionError("question posée à tort")


p = QgsProject(); ok("projet vide : Lambert 93 sans question", pr.scr(p, jamais) and p.crs().authid() == "EPSG:2154")
p.addMapLayer(QgsVectorLayer("Point?crs=EPSG:4326", "x", "memory")); ok("déjà en Lambert 93 : pas de question", pr.scr(p, jamais))
p.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
ok("refus : rien ne change", pr.scr(p, lambda: False) is False and p.crs().authid() == "EPSG:4326")
ok("accord : Lambert 93", pr.scr(p, lambda: True) is True and p.crs().authid() == "EPSG:2154")

# ---------------------------------------------------------------- fonds de plan
p = QgsProject(); pr.scr(p, jamais)
ok("sans fond : liste vide", pr.couches_fonds(p) == [])
t0 = time.monotonic(); cadastre, photo, _plan = pr.fonds(p); duree = time.monotonic() - t0
ok("fonds ajoutés sans attendre", cadastre.isValid() and photo.isValid() and duree < 2, "%.2f s" % duree)
ok("« data.geopf.fr » dans la source", all("data.geopf.fr" in x.source() for x in (cadastre, photo)))
pr.ouvrir(p, str(demo))
ok("fond en bas, SchémANC en haut", [x.name() for x in p.layerTreeRoot().children()] == [pr.GROUPE, pr.GROUPE_FOND])
ok("cadastre coché, photo décochée", pr.couches_fonds(p) == [cadastre])
pr.fonds(p); ok("pas de doublon", len(p.mapLayers()) == len(c.TABLES) + 3)
noeud = p.layerTreeRoot().findLayer(photo.id()); noeud.setItemVisibilityChecked(True)
ok("deux fonds cochés, du dessus au dessous", pr.couches_fonds(p) == [cadastre, photo])
p.layerTreeRoot().findGroup(pr.GROUPE_FOND).setItemVisibilityChecked(False)
ok("groupe décoché : liste vide", pr.couches_fonds(p) == [])
sienne = QgsVectorLayer("Polygon?crs=EPSG:2154", "Bâtiments à moi", "memory"); p.addMapLayer(sienne); ok("couche affichée de l'utilisateur : reprise sur le plan", pr.couches_fonds(p) == [sienne])
p.layerTreeRoot().findLayer(sienne.id()).setItemVisibilityChecked(False); ok("couche masquée : pas reprise", pr.couches_fonds(p) == []); p.removeMapLayer(sienne.id())

point = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:2154"), QgsCoordinateReferenceSystem("EPSG:3857"), p).transform(QgsPointXY(700000, 6600000))
cote = 2 * 20037508.342789244 / 2 ** 19
col, lig = int((point.x() + 20037508.342789244) / cote), int((20037508.342789244 - point.y()) / cote)
reseau, vraie = True, pr.API_COMMUNES
if "hors_reseau" in sys.argv:   # tous les services distants remplacés par un port fermé
    pr.WMTS = pr.WMTS.replace("https://data.geopf.fr", "http://127.0.0.1:9")
    vraie = "http://127.0.0.1:9/communes"
for _cle, nom, ign, style, image, _z, _v in pr.FONDS:
    url = (pr.WMTS % (ign, style, image)).format(z=19, x=col, y=lig)
    b = QgsBlockingNetworkRequest(); err = b.get(QNetworkRequest(QUrl(url)), True)
    contenu = bytes(b.reply().content())
    if err == QgsBlockingNetworkRequest.ErrorCode.NoError or contenu:
        ok("tuile %s" % nom, contenu[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xdb", b"\xff\xd8\xff\xee"), "%d octets" % len(contenu))
    else:
        reseau = False
        non_verifie.append("tuiles (pas de réseau) : %s" % b.errorMessage())
if reseau:
    etendue = cadre(objets, 1000, 700, 450)
    rendu([photo], etendue, 1000, 700, "fond_photo.png")
    # le point fictif est en forêt : le cadastre se vérifie dans un bourg quelconque, aux échelles du dessin (au-delà du zoom 19)
    m = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), QgsCoordinateReferenceSystem("EPSG:2154"), p).transform(QgsPointXY(1.8720, 46.1710))
    for ech in (300, 100):
        dx, dy = 1000 * 0.0254 / 96 * ech / 2, 700 * 0.0254 / 96 * ech / 2
        im, _t, e = rendu([cadastre], QgsRectangle(m.x() - dx, m.y() - dy, m.x() + dx, m.y() + dy), 1000, 700, "fond_cadastre_%d.png" % ech)
        encre = sum(QColor(im.pixel(x, y)).lightness() < 245 for x in range(0, 1000, 5) for y in range(0, 700, 5))
        ok("le cadastre se dessine au 1/%d" % ech, encre > 200, "%d points colorés (1/%.0f)" % (encre, e))

# ---------------------------------------------------------------- communes


def attendre(lancer, delai=12.0):
    """Liste des appels de fini (vide = jamais appelé)."""
    appels = []
    lancer(lambda code, nom: appels.append((code, nom)))
    immediat = len(appels)
    fin = time.monotonic() + delai
    while not appels and time.monotonic() < fin:
        app.processEvents(); time.sleep(0.01)
    for _ in range(30):
        app.processEvents(); time.sleep(0.005)
    assert immediat == 0, "fini appelé avant le retour"
    return appels


demandes = []


class Faux(BaseHTTPRequestHandler):
    def do_GET(self):
        demandes.append(self.path)
        code, corps = 200, b'[{"code":"03000","nom":"Commune Fictive"}]'
        if "/json" in self.path: corps = b"<html>non</html>"
        elif "/vide" in self.path: corps = b"[]"
        elif "/404" in self.path: code, corps = 404, b"{}"
        self.send_response(code); self.send_header("Content-Length", str(len(corps))); self.end_headers(); self.wfile.write(corps)

    def log_message(self, *a):
        pass


serveur = ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=serveur.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % serveur.server_address[1]
pr.API_COMMUNES = base + "/communes"
r = attendre(lambda f: pr.chercher_commune(700000, 6600000, f))
ok("commune (serveur local)", r == [("03000", "Commune Fictive")], str(r))
ok("seules les coordonnées partent", demandes and demandes[-1].startswith("/communes?lat=46.5") and demandes[-1].endswith("&fields=code,nom&format=json"), demandes[-1])
for cas in ("json", "vide", "404"):
    pr.API_COMMUNES = base + "/" + cas
    r = attendre(lambda f: pr.chercher_commune(700000, 6600000, f))
    ok("réponse mauvaise (%s) : (None, None) une fois" % cas, r == [(None, None)], str(r))
for code in (None, "", "3000", "abcde", "03000/../x"):
    n = len(demandes)
    r = attendre(lambda f: pr.nom_commune(code, f))
    ok("code mal formé %r : rien ne part" % code, r == [(None, None)] and len(demandes) == n)
pr.API_COMMUNES = base + "/communes"


def leve_toujours(code, nom):
    leves.append(code)
    raise RuntimeError("fenêtre détruite")


leves = []
pr.nom_commune("03000", leve_toujours)
fin = time.monotonic() + 5
while (not leves or pr._reponses) and time.monotonic() < fin:
    app.processEvents(); time.sleep(0.01)
ok("un fini qui lève une erreur ne casse rien", leves == ["03000"] and not pr._reponses)
serveur.shutdown()
pr.API_COMMUNES = "http://127.0.0.1:9/communes"
t0 = time.monotonic()
r = attendre(lambda f: pr.chercher_commune(700000, 6600000, f))
ok("sans réseau (simulé) : (None, None), sans bloquer", r == [(None, None)], "%.1f s" % (time.monotonic() - t0))
pr.API_COMMUNES = vraie
r = attendre(lambda f: pr.chercher_commune(700000, 6600000, f))
if r and r[0][0]:
    ok("commune réelle au point fictif", len(r) == 1, str(r))
    r2 = attendre(lambda f: pr.nom_commune(r[0][0], f))
    ok("nom_commune réel", r2 == r, str(r2))
else:
    non_verifie.append("API communes réelle : %s" % r)
    print("     pas de réponse de l'API réelle", r)

ok("rien ne reste à côté du modèle", sorted(x.name for x in (RACINE / "format").glob("*.gpkg*")) == ["flash_anc_modele.gpkg"])
print("Non vérifié :", non_verifie or "rien")
print(Qgis.QGIS_VERSION, ":", "%d essai(s) ratés : %s" % (len(rates), rates) if rates else "tout est bon")
print("Images :", sortie)
sys.stdout.flush(); os._exit(bool(rates))
