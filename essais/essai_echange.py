# -*- coding: utf-8 -*-
"""Essai de l'échange, sans fenêtre : python-qgis essais/essai_echange.py <dossier de sortie>. Il faut git et ..\\Flash-ANC."""
import hashlib, os, re, shutil, sqlite3, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RACINE = Path(__file__).resolve().parent.parent
FLASH = RACINE.parent / "Flash-ANC"
sys.path.insert(0, str(RACINE.parent))
from osgeo import gdal, ogr, osr
from qgis.core import Qgis, QgsApplication, QgsVectorLayer
app = QgsApplication([], False); app.initQgis()
intrus = sys.modules["gpkg_vers_gml"] = type(sys)("gpkg_vers_gml")   # le module d'un autre plugin, qui doit rester
chemins = list(sys.path)
from SchemANC import catalogue as c, echange as e, gestes as g
from SchemANC.magasin import Magasin
temporaires, creer = [], tempfile.mkdtemp
tempfile.mkdtemp = lambda *a, **k: temporaires.append(creer(*a, **k)) or temporaires[-1]   # pour vérifier qu'aucun ne reste

sortie = Path(sys.argv[1]).resolve() / str(Qgis.QGIS_VERSION_INT)
shutil.rmtree(sortie, ignore_errors=True); sortie.mkdir(parents=True)
rates = []


def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail)
    if not vrai:
        rates.append(nom)


def refuse(nom, action, morceau=""):
    try:
        action(); ok(nom, False, "aucun refus")
    except e.ErreurEchange as x:
        ok(nom, morceau in str(x), "| " + str(x).replace("\n", " / ")[:150])


def travail(nom):
    f = sortie / (nom + ".gpkg")
    shutil.copy(c.MODELE, f)
    return f, Magasin({t: QgsVectorLayer("%s|layername=%s" % (f, t), t, "ogr") for t in c.TABLES})


def plat(o, sans=("idu", "commentaire")):
    """Objet comparable : sans les champs donnés, coordonnées au millimètre."""
    return (o["table"], o["id"], tuple(sorted((k, v) for k, v in o["v"].items() if k not in sans and v not in (None, ""))),
            tuple((round(x, 3), round(y, 3)) for a in (o.get("anneaux") or [o["pts"]]) for x, y in a))


def image(objets, sans=("idu", "commentaire")):
    return sorted((plat(o, sans) for o in objets), key=lambda z: z[:2])


def tout(m, sans=()):
    return image([o for f in m.filieres() for o in [f] + m.objets(f["id"])], sans)


def empreinte(f):
    return hashlib.sha256(Path(f).read_bytes()).hexdigest()


def git(rev):
    return subprocess.run([shutil.which("git") or os.path.join(os.environ["ProgramFiles"], "Git", "cmd", "git.exe"), "-C", str(FLASH), "show", rev], capture_output=True, check=True).stdout


def etats():
    return [bool(m.GetUseExceptions()) for m in (gdal, ogr, osr)]


def regler(*v):
    for m, actif in zip((gdal, ogr, osr), v):
        (m.UseExceptions if actif else m.DontUseExceptions)()


# ------------------------------------------------------------ les trois fichiers de Flash-ANC
demo = sortie / "demo.gpkg"; demo.write_bytes(git("HEAD:telechargement/flash_anc_demonstration.gpkg"))
ancien = sortie / "ancien_0.1.gml"; ancien.write_bytes(git("a678a19:telechargement/flash_anc_exemple.gml"))
vrai_ancien = sortie / "ancien_0.1.gpkg"; vrai_ancien.write_bytes(git("a678a19:telechargement/flash_anc_demonstration.gpkg"))
sources = {"ancien_gpkg": vrai_ancien, "exemple": FLASH / "telechargement" / "flash_anc_exemple.gml", "demo": demo, "ancien": ancien}
for nom, source in sources.items():
    avant_dossier, avant_fichier = sorted(os.listdir(source.parent)), empreinte(source)
    lots = e.lire(source)
    ok("%s : source intacte, rien à côté" % nom, sorted(os.listdir(source.parent)) == avant_dossier and empreinte(source) == avant_fichier)
    lus = Counter(o["table"] for l in lots for o in [l["filiere"]] + l["objets"])
    if source.suffix == ".gml":   # comptage indépendant de lire
        classes = {"Filiere": "anc_filiere", "Regard": "anc_regard", "Pretraitement": "anc_pretraitement", "Traitement": "anc_traitement", "DispositifAgree": "anc_dispositif_agree",
                   "Evacuation": "anc_evacuation", "Ventilation": "anc_ventilation", "Environnement": "anc_environnement", "Canalisation": "anc_canalisation", "GeometrieSupplementaire": "anc_contour"}
        attendu = Counter(classes[x] for x in re.findall(r"<anc:(\w+) gml:id", source.read_text("utf-8")) if x in classes)
    else:
        base = sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True)
        tables = {r[0] for r in base.execute("select table_name from gpkg_contents")}
        attendu = Counter({t: n for t in c.TABLES if t in tables for n in [base.execute("select count(*) from %s" % t).fetchone()[0]] if n})
        base.close()
    ok("%s : tous les objets sont lus" % nom, lus == attendu, "%d filière(s), %d objets ; notes : %s" % (len(lots), sum(lus.values()), sorted({n for l in lots for n in l["notes"]})))
    fichier, m = travail("travail_" + nom)
    for l in lots:
        m.appliquer(e.ops_import(m, l), "Importer")
    ok("%s : import sans écart" % nom, tout(m) == image([o for l in lots for o in [l["filiere"]] + l["objets"]], ()))
    ecarts, alertes, notes = [], Counter(), set()
    for i, l in enumerate(lots[:3] if nom == "ancien_gpkg" else lots):   # la démonstration 0.1 : trois filières suffisent, l'essai reste court
        if not l["filiere"]["v"].get("organisme"):     # fichier 0.1 : à signer avant de renvoyer
            f0 = m.present(c.FILIERE, l["filiere"]["id"]); m.appliquer([(f0, g.copie(f0, organisme="SPANC fictif", date_dessin="2026-03-10"))], "Signer")
            l["filiere"]["v"].update(organisme="SPANC fictif", date_dessin="2026-03-10")
        fi = l["filiere"]["id"]
        dites = e.verifier(m.objets(fi), l["filiere"])
        alertes.update(dites)
        if dites:
            print("     ", nom, l["filiere"]["v"]["numero"], [(k["v"]["type"], k["v"].get("id_debut") and "lié", k["v"].get("id_fin") and "lié") for k in m.objets(fi) if k["table"] == c.CONDUITE and e._bouts_libres([k] + [o for o in m.objets(fi) if o is not k and o["id"] != k["id"]])])
        attendu_lot = image([l["filiere"]] + l["objets"])
        for sorte in ("gml", "gpkg"):
            f = sortie / ("%s_%d.%s" % (nom, i, sorte))
            bilan = e.exporter(m, l["filiere"], f, sorte)
            notes.update(bilan["notes"])
            relu = e.lire(f)
            n = Counter(o["table"] for o in l["objets"])
            if (len(relu) != 1 or image([relu[0]["filiere"]] + relu[0]["objets"], ()) != attendu_lot
                    or (bilan["conduites"], bilan["autour"], bilan["ouvrages"] + bilan["autour"]) != (n["anc_canalisation"], n["anc_environnement"], sum(n[t] for t in c.OUVRAGES))):
                ecarts.append((l["filiere"]["v"]["numero"], sorte))
            texte = f.read_bytes()
            if sorte == "gml" and (b"Commentaire" in texte or b"Parcelle" in texte or b"idu" in texte):
                ecarts.append(("fuite", sorte))
    ok("%s : export GML et GPKG sans écart" % nom, not ecarts, str(ecarts[:5]))
    print("     alertes de verifier :", dict(alertes), "; notes d'export :", sorted(notes))

# ------------------------------------------------------------ une filière dessinée ici
fichier, m = travail("travail_dessin")
X, Y = 732000.0, 6560000.0
fi = g.nouvel_id()
filiere = {"table": c.FILIERE, "id": fi, "v": dict(id=fi, numero="F-1", nature_plan="schema_indicatif", dessine_par="spanc", organisme="SPANC fictif", date_dessin="2026-03-10", insee_commune="03066", idu="03066000AB0001", commentaire="secret"), "pts": [(X, Y)]}
m.appliquer([(None, filiere)], "Nouvelle filière")


def pose(table, code, x, y, **v):
    ops = g.poser(fi, table, code, (x, y), "vu", **v); m.appliquer(ops, "Poser"); return ops[0][1]["id"]


def acc(i, n):
    o = next(o for o in m.objets(fi) if o["id"] == i)
    return {"xy": g.ports(o)[n][1:], "ouvrage": i, "port": n}


def trace(pts):
    ops = g.tracer(m.objets(fi), fi, "eaux_usees", pts, "vu"); m.appliquer(ops, "Tracer"); return next(b["id"] for a, b in ops if a is None)


fosse = pose("anc_pretraitement", "fosse_toutes_eaux", X, Y, volume_m3=3.0, commentaire="secret 2")
reg = pose("anc_regard", "visite", X + 10, Y)
k1 = trace([acc(fosse, 1), acc(reg, 0)])
con = g.nouvel_id()
m.appliquer([(None, {"table": c.CONTOUR, "id": con, "v": dict(id=con, id_ouvrage=fosse, commentaire="secret 3"), "anneaux": [[(X - 2, Y - 1), (X + 2, Y - 1), (X + 2, Y + 1), (X - 2, Y - 1)]]})], "Contour")
ok("verifier : rien à dire", e.verifier(m.objets(fi), filiere) == [], str(e.verifier(m.objets(fi), filiere)))
k3 = trace([{"xy": (X + 5, Y + 12)}, {"xy": (X + 5, Y + 30)}])
ok("verifier : une conduite libre", e.verifier(m.objets(fi), filiere) == ["1 conduite n'arrive sur rien."])
k4 = trace([acc(reg, 1), {"xy": (X + 14, Y)}]); k5 = trace([{"xy": (X + 14, Y)}, acc(fosse, 0)])
ok("verifier : un sommet commun touche", e.verifier(m.objets(fi), filiere) == ["1 conduite n'arrive sur rien."], str(e.verifier(m.objets(fi), filiere)))
mauvaise = g.copie(filiere, insee_commune="3066")
ok("verifier : commune mal formée ou absente", "mal formé" in e.verifier(m.objets(fi), mauvaise)[0] and "manque" in e.verifier(m.objets(fi), g.copie(filiere, insee_commune=""))[0])
m.appliquer(g.supprimer(m.objets(fi), k3), "Supprimer")

# lien cassé, caractère interdit en XML, géométrie changée
k = next(o for o in m.objets(fi) if o["id"] == k1)
m.appliquer([(k, g.copie(k, id_fin="nulle-part", materiau="terre_cuite"))], "Casser")
r = next(o for o in m.objets(fi) if o["id"] == fosse)
m.appliquer([(r, g.copie(r, materiau="beton"))], "Matériau")
photo = tout(m)
for sorte in ("gml", "gpkg"):
    f = sortie / ("dessin." + sorte)
    bilan = e.exporter(m, filiere, f, sorte)
    lot = e.lire(f)[0]
    ok("%s : parcelle, commentaires et lien cassé signalés" % sorte, bilan["notes"] == ["La parcelle n'est pas transmise.", "3 commentaires ne sont pas transmis.", "1 lien vers un ouvrage absent est retiré."], str(bilan))
    ok("%s : rien de privé dans le fichier" % sorte, b"secret" not in f.read_bytes() and b"03066000AB0001" not in f.read_bytes() and b"nulle-part" not in f.read_bytes())
ok("l'export ne change pas le fichier de travail", tout(m) == photo)
couche = QgsVectorLayer("%s|layername=anc_regard" % (sortie / "dessin.gpkg"), "r", "ogr")
ok("GPKG exporté : styles et emprise pour QGIS", couche.isValid() and couche.renderer().type() != "singleSymbol" and couche.extent().contains(couche.getFeature(1).geometry().boundingBox()), couche.extent().toString(1))

# refus d'export : l'ancien fichier reste
bon = sortie / "dessin.gml"; h = empreinte(bon)
actuelle = m.present(c.FILIERE, fi)
m.appliquer([(actuelle, g.copie(actuelle, insee_commune=""))], "Sans commune")
refuse("GML sans commune refusé", lambda: e.exporter(m, filiere, bon, "gml"), "La commune manque.")
ok("l'ancien GML est intact", empreinte(bon) == h)
e.exporter(m, filiere, sortie / "sans_commune.gpkg", "gpkg")
relu = e.lire(sortie / "sans_commune.gpkg")[0]
ok("GPKG sans commune : écrit et relu", relu["filiere"]["v"]["insee_commune"] == "")
m.annuler()
pris = open(bon, "rb")
refuse("fichier ouvert : refus clair", lambda: e.exporter(m, filiere, bon, "gml"), "Impossible d'écrire")
pris.close()
ok("l'ancien GML est intact, pas de reste", empreinte(bon) == h and not list(sortie.glob(".schemanc_*")))
refuse("export sur le fichier de travail refusé", lambda: e.exporter(m, filiere, fichier, "gpkg"), "fichier de travail")
(sortie / "occupe.gpkg-wal").write_bytes(b"")
refuse("export sur un fichier ouvert (-wal) refusé", lambda: e.exporter(m, filiere, sortie / "occupe.gpkg", "gpkg"), "ouvert")
refuse("dossier absent", lambda: e.exporter(m, filiere, sortie / "pas" / "la.gml", "gml"), "Impossible d'écrire")

# ------------------------------------------------------------ remplacer, annuler, rétablir
_f, m2 = travail("remplacer")
lot = e.lire(sortie / "dessin.gpkg")[0]
m2.appliquer(e.ops_import(m2, lot), "Importer")
ok("deja_la", e.deja_la(m2, lot))
refuse("filière déjà là sans remplacer", lambda: e.ops_import(m2, lot), "déjà")
o = m2.present("anc_pretraitement", fosse)
m2.appliquer([(o, g.copie(o, commentaire="à garder", volume_m3=9.0))], "Changer")
o = m2.present("anc_regard", reg); m2.appliquer(g.supprimer(m2.objets(fi), reg), "Ôter le regard")
m2.appliquer(g.poser(fi, "anc_ventilation", "primaire", (X, Y + 5), "vu"), "Ajouter")
avant = tout(m2)
ok("remplacer fait un geste", m2.appliquer(e.ops_import(m2, lot, remplacer=True), "Remplacer"))
apres = tout(m2)
ok("remplacer donne le contenu du fichier", tout(m2, ("idu", "commentaire")) == image([lot["filiere"]] + lot["objets"]) and m2.present("anc_pretraitement", fosse)["v"]["commentaire"] == "à garder")
m2.annuler(); ok("annuler le remplacement", tout(m2) == avant)
m2.retablir(); ok("rétablir le remplacement", tout(m2) == apres)
while m2.peut_annuler:
    m2.annuler()
ok("tout annuler vide le fichier", tout(m2) == [])

# identifiant pris par une autre filière
autre = e.lire(sortie / "dessin.gpkg")[0]
m2.appliquer(e.ops_import(m2, autre), "Importer")
double = {"filiere": g.copie(autre["filiere"], id="autre-filiere"), "objets": autre["objets"], "notes": []}
double["filiere"]["id"] = "autre-filiere"
refuse("identifiant déjà pris", lambda: e.ops_import(m2, double), "déjà pris")

# ------------------------------------------------------------ GPKG en mode WAL, avec une valeur encore dans le -wal
wal = sortie / "wal" / "recu.gpkg"; wal.parent.mkdir()
shutil.copy(sortie / "dessin.gpkg", wal)
gdal.SetConfigOption("OGR_SQLITE_JOURNAL", "WAL")
ds = gdal.OpenEx(str(wal), gdal.OF_VECTOR | gdal.OF_UPDATE)
gdal.SetConfigOption("OGR_SQLITE_JOURNAL", None)
couche = ds.GetLayerByName("anc_filiere"); f = couche.GetNextFeature(); f.SetField("numero", "WAL"); couche.SetFeature(f); couche.SyncToDisk()
a_cote = lambda: (sorted(os.listdir(wal.parent)), {p.name: empreinte(p) for p in wal.parent.iterdir() if not p.name.endswith("-shm")})
avant = a_cote()
ok("la valeur n'est que dans le -wal", (wal.parent / "recu.gpkg-wal").stat().st_size > 0 and b"WAL" not in wal.read_bytes()[100:])
ok("lecture d'un GPKG ouvert en WAL", e.lire(wal)[0]["filiere"]["v"]["numero"] == "WAL")
ok("WAL : rien de changé à côté", a_cote() == avant)
couche = f = ds = None
seul = sortie / "wal_ferme" / "recu.gpkg"; seul.parent.mkdir(); shutil.copy(wal, seul)
e.lire(seul); ok("WAL fermé : ni -wal ni -shm créés", os.listdir(seul.parent) == ["recu.gpkg"])

# ------------------------------------------------------------ GeoPackage 0.1, puis étrangers
vieux = sortie / "vieux.gpkg"; shutil.copy(sortie / "dessin.gpkg", vieux)
ds = gdal.OpenEx(str(vieux), gdal.OF_VECTOR | gdal.OF_UPDATE); ds.ExecuteSQL("DROP TABLE anc_environnement"); ds = None
lot = e.lire(vieux)[0]
ok("GPKG 0.1 lu, avec une note", image([lot["filiere"]] + lot["objets"], ()) == image([e.lire(sortie / "dessin.gpkg")[0]["filiere"]] + e.lire(sortie / "dessin.gpkg")[0]["objets"], ()) and "avant la version 0.2" in lot["notes"][0], str(lot["notes"]))
_f, m3 = travail("vieux_importe"); ok("GPKG 0.1 importé", m3.appliquer(e.ops_import(m3, lot), "Importer"))
etranger = sortie / "etranger.gpkg"
ds = gdal.GetDriverByName("GPKG").Create(str(etranger), 0, 0, 0, gdal.GDT_Unknown); ds.CreateLayer("routes"); ds = None
refuse("GeoPackage étranger", lambda: e.lire(etranger), "n'est pas un fichier Flash-ANC")

# ------------------------------------------------------------ identifiant avec accolades
_f, m4 = travail("travail_accolades")
ac = {"table": c.FILIERE, "id": "{abc}", "v": dict(id="{abc}", numero="F-9", nature_plan="schema_indicatif", organisme="SPANC fictif", date_dessin="2026-03-10", insee_commune="03066"), "pts": [(X, Y)]}
m4.appliquer([(None, ac)], "Nouvelle filière")
refuse("accolades : GML refusé", lambda: e.exporter(m4, ac, sortie / "accolades.gml", "gml"), "accolade")
e.exporter(m4, ac, sortie / "accolades.gpkg", "gpkg")
ok("accolades : GPKG écrit, identifiant gardé", e.lire(sortie / "accolades.gpkg")[0]["filiere"]["id"] == "{abc}")

# ------------------------------------------------------------ fichiers faux
def faux(nom, contenu):
    f = sortie / nom; f.write_bytes(contenu); return f


texte = (sortie / "dessin.gml").read_text("utf-8")
refuse("fichier absent", lambda: e.lire(sortie / "rien.gml"), "introuvable")
refuse("fichier vide", lambda: e.lire(faux("vide.gml", b"")), "ni un GML")
refuse("fichier quelconque", lambda: e.lire(faux("image.gml", b"\x89PNG\r\n\x00\x00")), "ni un GML")
refuse("XML coupé", lambda: e.lire(faux("coupe.gml", texte[:600].encode())), "XML illisible")
refuse("autre XML", lambda: e.lire(faux("autre.gml", b"<a/>")), "GML")
refuse("DOCTYPE", lambda: e.lire(faux("doctype.gml", b"<!DOCTYPE a [<!ENTITY b 'c'>]><a/>")), "DOCTYPE")
refuse("code inconnu", lambda: e.lire(faux("code.gml", texte.replace(">fosse_toutes_eaux<", ">bidule<").encode())), "bidule")
refuse("mauvaise projection", lambda: e.lire(faux("scr.gml", texte.replace('srsName="EPSG:2154"', 'srsName="EPSG:4326"').encode())), "2154")
regard = re.search(r"<gml:featureMember>\s*<anc:Regard .*?</gml:featureMember>", texte, re.S).group(0)
jumeau = regard.replace('gml:id="id%s"' % reg, 'gml:id="%s"' % reg).replace('%s.geom' % reg, 'x.geom')
refuse("identifiant en double", lambda: e.lire(faux("double.gml", texte.replace(regard, regard + jumeau).encode())), "même identifiant")
refuse("SQLite abîmé", lambda: e.lire(faux("casse.gpkg", e.SQLITE + b"n'importe quoi" * 200)), "abîmé")
autre_base = sortie / "autre.gpkg"; b = sqlite3.connect(autre_base); b.execute("create table t(a)"); b.commit(); b.close()
refuse("autre base SQLite", lambda: e.lire(autre_base), "abîmé")
refuse("modèle sans filière", lambda: e.lire(c.MODELE), "aucune filière")

# ------------------------------------------------------------ rien ne traîne
ok("module d'un autre plugin intact", sys.modules.get("gpkg_vers_gml") is intrus)
ok("sys.path intact", sys.path == chemins)
for v in ((False, False, False), (True, True, True), (True, False, False), (False, True, False), (False, False, True)):
    regler(*v); depart = etats()
    e.lire(sortie / "dessin.gml"); e.exporter(m, filiere, sortie / "etat.gml", "gml")
    try:
        e.lire(sortie / "coupe.gml")
    except e.ErreurEchange:
        pass
    ok("exceptions GDAL remises : %s" % (depart,), etats() == depart, str(etats()))
ok("aucun dossier temporaire ne reste", temporaires and not [d for d in temporaires if os.path.exists(d)], "%d créés" % len(temporaires))
print(Qgis.QGIS_VERSION, ":", "%d essai(s) ratés" % len(rates) if rates else "tout est bon")
sys.stdout.flush(); os._exit(bool(rates))
