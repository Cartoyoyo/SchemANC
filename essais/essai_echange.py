# -*- coding: utf-8 -*-
"""Essai de l'échange, sans fenêtre : python-qgis essais/essai_echange.py <dossier de sortie>. Il faut git et ..\\Flash-ANC."""
import hashlib, math, os, re, shutil, sqlite3, subprocess, sys, tempfile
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
demo = sortie / "demo.gpkg"; demo.write_bytes(git("HEAD:exemples/geopackage/flash_anc_demonstration.gpkg"))
ancien = sortie / "ancien_0.1.gml"; ancien.write_bytes(git("a678a19:telechargement/flash_anc_exemple.gml"))
vrai_ancien = sortie / "ancien_0.1.gpkg"; vrai_ancien.write_bytes(git("a678a19:telechargement/flash_anc_demonstration.gpkg"))
sources = {"ancien_gpkg": vrai_ancien, "exemple": FLASH / "exemples" / "gml" / "flash_anc_exemple.gml", "demo": demo, "ancien": ancien}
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

# ------------------------------------------------------------ ventilation accrochée au pourtour : position et lien gardés
_f, mv = travail("travail_ventilation")
fv = {"table": c.FILIERE, "id": "f-v", "v": dict(id="f-v", numero="F-V", nature_plan="schema_indicatif", organisme="SPANC fictif", date_dessin="2026-03-10", insee_commune="03066"), "pts": [(X, Y)]}
mv.appliquer([(None, fv)], "Nouvelle filière")
for t, code, xy in (("anc_pretraitement", "fosse_toutes_eaux", (X, Y)), ("anc_ventilation", "primaire", (X + 8, Y + 6))):
    mv.appliquer(g.poser("f-v", t, code, xy, "vu"), "Poser")
haut = g.pourtour(next(z for z in mv.objets("f-v") if z["table"] == "anc_pretraitement"), (X + 0.7, Y + 9))[1]
pts = [g.accroche(mv.objets("f-v"), p, 0.4, code="ventilation") for p in (haut, (X + 8, Y + 6))]
mv.appliquer(g.tracer(mv.objets("f-v"), "f-v", "ventilation", pts, "vu"), "Tracer")
dessine = next(z for z in mv.objets("f-v") if z["table"] == c.CONDUITE)
for sorte in ("gml", "gpkg"):
    f = sortie / ("ventilation." + sorte); e.exporter(mv, fv, f, sorte)
    relu = next(z for z in e.lire(f)[0]["objets"] if z["table"] == c.CONDUITE)
    ok("%s : bout au pourtour gardé, avec son lien" % sorte, math.dist(relu["pts"][0], dessine["pts"][0]) < 0.002 and relu["v"]["id_debut"] == dessine["v"]["id_debut"] is not None, str(relu["pts"]))

# gaine électrique de la maison au bord de la fosse, ventilation du bord de la fosse à la maison : le lien vers la maison est permis
mv.appliquer(g.poser("f-v", "anc_environnement", "habitation", (X - 20, Y), "vu"), "Poser")
de = lambda t: next(z for z in mv.objets("f-v") if z["table"] == t)
for code, depart, arrivee in (("gaine_electrique", ("anc_environnement", (1, 0)), ("anc_pretraitement", (-0.7, 9))), ("ventilation", ("anc_pretraitement", (-0.9, -9)), ("anc_environnement", (0, -30)))):
    a, b = (g.pourtour(de(t), (de(t)["pts"][0][0] + dx, de(t)["pts"][0][1] + dy))[1] for t, (dx, dy) in (depart, arrivee))
    pa = g.accroche(mv.objets("f-v"), a, 0.4, code=code)
    mv.appliquer(g.tracer(mv.objets("f-v"), "f-v", code, [pa, g.accroche(mv.objets("f-v"), b, 0.4, code=code, depuis=a, pris=pa["ouvrage"])], "vu"), "Tracer")
liees = lambda objets: sorted((z["v"]["type"], z["v"]["id_debut"], z["v"]["id_fin"], [tuple(round(x, 2) for x in p) for p in z["pts"]]) for z in objets if z["table"] == c.CONDUITE)
ok("maison : les deux conduites sont liées des deux côtés", len(liees(mv.objets("f-v"))) == 3 and all(l[1] and l[2] for l in liees(mv.objets("f-v"))), str(liees(mv.objets("f-v"))))
ok("maison : verifier ne signale rien", e.verifier(mv.objets("f-v"), fv) == [], str(e.verifier(mv.objets("f-v"), fv)))
for sorte in ("gml", "gpkg"):
    f = sortie / ("maison." + sorte); bilan = e.exporter(mv, fv, f, sorte); relu = e.lire(f)[0]
    ok("maison %s : positions et liens gardés, aucune note" % sorte, liees(relu["objets"]) == liees(mv.objets("f-v")) and not bilan["notes"] and not relu["notes"], str((bilan["notes"], relu["notes"])))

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

# ------------------------------------------------------------ projet, même numéro, version future, nouvelle signature
garde = m
def neuf(nom):
    f, m = travail(nom)
    for l in e.lire(FLASH / "exemples" / "gml" / "flash_anc_exemple.gml"):
        m.appliquer(e.ops_import(m, l), "Importer")
    return m


def lot_de(m, fi):
    """Le lot que donnerait un fichier contenant cette filière telle qu'elle est."""
    return {"filiere": g.copie(m.present(c.FILIERE, fi)), "objets": [g.copie(o) for o in m.objets(fi)], "notes": [], "ignores": []}


def recevoir(m, lot, nom):
    """Importe par-dessus, rend les objets, vérifie que l'annulation redonne l'état de départ."""
    avant = tout(m)
    m.appliquer(e.ops_import(m, lot, True), "Importer")
    apres = {(o["table"], o["id"]): o for o in [m.present(c.FILIERE, lot["filiere"]["id"])] + m.objets(lot["filiere"]["id"])}
    f = m.present(c.FILIERE, lot["filiere"]["id"]); gml = sortie / (nom + ".gml")
    e.exporter(m, f, gml, "gml")
    ok("%s : le résultat s'exporte et se relit" % nom, len(e.lire(gml)) == 1)
    if tout(m) != avant:     # un import qui ne change rien ne s'ajoute pas à la pile d'annulation
        m.annuler(); ok("%s : l'annulation redonne le départ" % nom, tout(m) == avant)
        m.retablir()
    return apres


m = neuf("projet_seul")
fi = next(f["id"] for f in m.filieres() if any(o["table"] == c.CONDUITE for o in m.objets(f["id"])) and any(o["table"] == c.CONTOUR for o in m.objets(f["id"])))
depart = {(o["table"], o["id"]) for o in m.objets(fi)}
ouvrages = [o for o in m.objets(fi) if o["table"] in c.OUVRAGES]
# projet seul : un seul ouvrage neuf, projeté
lot = lot_de(m, fi); un = g.copie(ouvrages[0], etat_service="projete", constat=None); un["id"] = un["v"]["id"] = "neuf-projet"
lot["objets"], lot["filiere"]["v"]["organisme"] = [un], "Bureau d'études"
r = recevoir(m, lot, "projet seul")
ok("projet seul : rien d'existant n'est supprimé", depart <= set(r) and (un["table"], "neuf-projet") in r, "%d avant, %d après" % (len(depart), len(r) - 1))
ok("projet seul : la filière garde sa signature", r[(c.FILIERE, fi)]["v"]["organisme"] != "Bureau d'études")
ok("projet seul : la note le dit", any("contient un projet" in n for n in lot["notes"]), lot["notes"])
# projet mêlé : le même identifiant passe en « projeté », un autre existant est absent du fichier
m = neuf("projet_mele")
lot = lot_de(m, fi)
vise = next(o for o in lot["objets"] if o["table"] == "anc_traitement")
enleve = next(o for o in lot["objets"] if o["table"] in c.OUVRAGES and o["id"] != vise["id"])
type_avant = vise["v"]["type"]
vise["v"].update(etat_service="projete", constat=None, type="microstation")
lot["objets"] = [o for o in lot["objets"] if o is not enleve]
r = recevoir(m, lot, "projet mêlé")
ok("projet mêlé : l'existant visé par le projet ne change pas", r[(vise["table"], vise["id"])]["v"]["type"] == type_avant and r[(vise["table"], vise["id"])]["v"]["etat_service"] != "projete")
ok("projet mêlé : l'existant absent reste", (enleve["table"], enleve["id"]) in r)
ok("projet mêlé : un seul contour par ouvrage", max(Counter(o["v"]["id_ouvrage"] for k, o in r.items() if k[0] == c.CONTOUR).values()) == 1)
# projet réalisé : plus rien de projeté, le remplacement normal reprend
lot = lot_de(m, fi)
lot["objets"] = [o for o in lot["objets"] if o["id"] != enleve["id"]]
for o in lot["objets"]:
    for k in ("id_debut", "id_fin"):
        if o["v"].get(k) == enleve["id"]:
            o["v"][k] = None
r = recevoir(m, lot, "projet réalisé")
ok("réalisé : l'absent est supprimé", (enleve["table"], enleve["id"]) not in r)
# un objet projeté d'ici, absent du fichier suivant, est supprimé
m = neuf("projet_retire")
lot = lot_de(m, fi); un = g.copie(ouvrages[0], etat_service="projete", constat=None); un["id"] = un["v"]["id"] = "neuf-projet"
lot["objets"].append(un); m.appliquer(e.ops_import(m, lot, True), "Importer")
lot = lot_de(m, fi); lot["objets"] = [o for o in lot["objets"] if o["id"] != "neuf-projet"]
r = recevoir(m, lot, "projet retiré")
ok("un projet abandonné disparaît", (un["table"], "neuf-projet") not in r and depart <= set(r))

# même numéro, identifiant différent
m = neuf("meme_numero")
f = m.present(c.FILIERE, fi)


def autre(numero, commune, ident="autre-filiere"):
    lot = lot_de(m, fi); lot["objets"] = []
    lot["filiere"]["id"] = lot["filiere"]["v"]["id"] = ident
    lot["filiere"]["v"].update(numero=numero, insee_commune=commune)
    return lot


lot = autre(f["v"]["numero"], f["v"]["insee_commune"])
voisine = e.meme_numero(m, lot)
ok("même numéro et même commune : reconnue", voisine and voisine["id"] == fi)
ok("numéro autre, commune autre, ou vide : pas reconnue", not any(e.meme_numero(m, autre(*x)) for x in (("Z-99", f["v"]["insee_commune"]), (f["v"]["numero"], "63000"), (None, f["v"]["insee_commune"]), (f["v"]["numero"], None))))
lot = lot_de(m, fi); lot["filiere"]["id"] = lot["filiere"]["v"]["id"] = "autre-filiere"
lot["ignores"] = [("autre-filiere", "commentaire")]
for o in lot["objets"]:
    if "id_filiere" in o["v"]:
        o["v"]["id_filiere"] = "autre-filiere"
e.rattacher(lot, fi)
ok("rattacher suit aussi ce qui a été ignoré", lot["ignores"] == [(fi, "commentaire")])
r = recevoir(m, lot, "même numéro")
ok("rattachée : l'identifiant d'ici reste, pas de doublon", m.present(c.FILIERE, "autre-filiere") is None and len(r) == len(depart) + 1)
m.appliquer(e.ops_import(m, autre(f["v"]["numero"], f["v"]["insee_commune"])), "Importer à part")
ok("deux candidates : aucune n'est choisie", e.meme_numero(m, autre(f["v"]["numero"], f["v"]["insee_commune"], "troisieme")) is None)

# version future
m = neuf("version")
f = m.present(c.FILIERE, fi)
exporte = sortie / "version_1.0.gml"; e.exporter(m, f, exporte, "gml")
t = exporte.read_text("utf-8").replace("<anc:VersionModele>1.0<", "<anc:VersionModele>1.1<")
bloc = re.search(r"(?s)<anc:Traitement gml:id=.*?</anc:Traitement>", t).group(0)
t = t.replace(bloc, re.sub(r"<anc:Type>\w+", "<anc:Type>filtre_du_futur", bloc)).replace("<anc:Geometrie>", "<anc:Couleur>bleu</anc:Couleur><anc:Geometrie>", 1)
(sortie / "version_1.1.gml").write_text(t, "utf-8")
lot = e.lire(sortie / "version_1.1.gml")[0]
ok("1.1 : lue, l'inconnu signalé", any("1.1" in n for n in lot["notes"]) and any("filtre_du_futur" in n for n in lot["notes"]) and lot["ignores"], lot["notes"])
r = recevoir(m, lot, "version 1.1")
ok("1.1 : l'objet au type inconnu reste dans le fichier", depart <= set(r), "%d avant, %d après" % (len(depart), len(r) - 1))
ok("1.1 : la note le dit", any("ne lit pas" in n for n in lot["notes"]), lot["notes"][-1:])
liens = lambda objets: sorted((o["id"], o["v"].get("id_debut") or "", o["v"].get("id_fin") or "") for o in objets if o["table"] == c.CONDUITE)
avant_liens = liens(neuf("version_liens").objets(fi))
ok("1.1 : les conduites d'ici gardent leurs liens", liens(r.values()) == avant_liens, str([x for x in avant_liens if x not in liens(r.values())])[:150])
# un champ inconnu seul ne bloque aucune suppression
m = neuf("champ_inconnu")
lot = lot_de(m, fi); parti = next(o for o in lot["objets"] if o["table"] in c.OUVRAGES)
lot["objets"] = [o for o in lot["objets"] if o is not parti]; lot["ignores"] = [(lot["objets"][0]["id"], "")]
r = recevoir(m, lot, "champ inconnu")
ok("champ inconnu seul : l'absent est supprimé", (parti["table"], parti["id"]) not in r)
ok("aucune conduite ne pointe vers l'absent", not any(parti["id"] in (o["v"].get("id_debut"), o["v"].get("id_fin")) for o in r.values()))
# un projet abandonné auquel une conduite d'ici est reliée : le lien est vidé
m = neuf("projet_lie")
tuyau = next(o for o in m.objets(fi) if o["table"] == c.CONDUITE)
p1 = g.copie(ouvrages[0], etat_service="projete", constat=None); p1["id"] = p1["v"]["id"] = "neuf-projet"
m.appliquer([(None, p1), (tuyau, g.copie(tuyau, id_fin="neuf-projet"))], "Projet")
lot = lot_de(m, fi); lot["objets"] = [o for o in lot["objets"] if o["id"] not in ("neuf-projet", tuyau["id"])]
reste = g.copie(ouvrages[0], etat_service="projete", constat=None); reste["id"] = reste["v"]["id"] = "autre-projet"; lot["objets"].append(reste)
r = recevoir(m, lot, "projet lié")
ok("la conduite gardée ne pointe plus vers le projet parti", (c.CONDUITE, tuyau["id"]) in r and not r[(c.CONDUITE, tuyau["id"])]["v"].get("id_fin"))
# contour redessiné d'un ouvrage existant, dans un fichier qui contient un projet : un seul contour, le nouveau
m = neuf("contour")
lot = lot_de(m, fi); contour = next(o for o in lot["objets"] if o["table"] == c.CONTOUR)
nouveau = g.copie(contour); nouveau["id"] = nouveau["v"]["id"] = "contour-neuf"
p1 = g.copie(ouvrages[0], etat_service="projete", constat=None); p1["id"] = p1["v"]["id"] = "neuf-projet"
lot["objets"] = [o for o in lot["objets"] if o is not contour] + [nouveau, p1]
r = recevoir(m, lot, "contour redessiné")
siens = [o["id"] for k, o in r.items() if k[0] == c.CONTOUR and o["v"]["id_ouvrage"] == contour["v"]["id_ouvrage"]]
ok("contour redessiné : un seul, le nouveau", siens == ["contour-neuf"], siens)

# nouvelle signature
m = neuf("signature")
f, objets = m.present(c.FILIERE, fi), m.objets(fi)
moi = {"organisme": f["v"]["organisme"], "date_dessin": "2027-01-15", "redacteur": "A"}
etranger = dict(moi, organisme="Autre organisme")
ok("reçue et non modifiée : rien n'est demandé", not e.a_resigner(f, objets, etranger) and not e.a_resigner(f, objets, moi))
change = [g.copie(objets[0], organisme="Autre organisme", date_dessin="2027-01-15")] + objets[1:]
ok("modifiée par un autre organisme (le mien) : demandé", e.a_resigner(f, change, etranger))
ok("modifiée par mon organisme un autre jour : demandé", e.a_resigner(f, [g.copie(objets[0], date_dessin="2027-01-15")] + objets[1:], moi))
ok("modification faite par d'autres : rien", not e.a_resigner(f, change, dict(moi, organisme="Troisième")))
repris = g.copie(f, organisme="Bureau d'études", date_dessin="2027-02-01")      # reçue d'un bureau d'études qui l'a signée ; mes objets sont plus anciens
ok("reçue d'un autre, mes anciennes signatures : rien", not e.a_resigner(repris, objets, moi))
ok("même jour, filière d'un autre : demandé", e.a_resigner(g.copie(f, organisme="Bureau d'études"), objets, moi))
ok("suppression seule : demandé", e.a_resigner(f, objets, etranger, True) and e.a_resigner(f, objets, moi, True))
ok("suppression le jour de ma signature : rien", not e.a_resigner(f, objets, dict(moi, date_dessin=f["v"]["date_dessin"]), True))

# avertissements regroupés
k = [o for o in m.objets(fi) if o["table"] == c.CONDUITE][:2]
m.appliquer([(o, dict(g.copie(o), pts=[o["pts"][0], o["pts"][0]])) for o in k], "Écraser")
dites = e.verifier(m.objets(fi), m.present(c.FILIERE, fi))
ok("avertissements regroupés, sans identifiant", "Conduite : longueur nulle (2 cas)." in dites and not any(o["id"][:8] in d for o in k for d in dites), dites)

m = garde

# ------------------------------------------------------------ fichiers plus anciens : ce que leur version ne décrit pas n'est pas supprimé
garde = m
for version, commit in (("0.1", "a678a19"), ("0.2", "584ba86"), ("0.3", "b745294")):
    for sorte in ("gml", "gpkg"):
        nom = "%s %s" % (sorte, version); p = sortie / ("exemple_%s.%s" % (version, sorte)); p.write_bytes(git("%s:telechargement/flash_anc_exemple.%s" % (commit, sorte)))
        m = neuf("ancien_%s_%s" % (sorte, version))
        lot = next(l for l in e.lire(p) if l["filiere"]["v"]["numero"] == "EX-1"); fi = lot["filiere"]["id"]
        ok("%s : même filière qu'ici" % nom, m.present(c.FILIERE, fi) is not None)
        autour = {o["id"] for o in m.objets(fi) if o["table"] == c.AUTOUR}
        signe = lambda: tuple(m.present(c.FILIERE, fi)["v"].get(k) for k in ("organisme", "date_dessin"))
        depart_signe = signe()
        r = recevoir(m, lot, "ancien %s" % nom)    # vérifie aussi que l'annulation redonne le départ
        ok("%s : ce qui entoure l'installation reste" % nom, autour and autour <= {o["id"] for o in m.objets(fi) if o["table"] == c.AUTOUR}, (autour,))
        ok("%s : l'organisme et la date restent" % nom, signe() == depart_signe and all(depart_signe), (depart_signe, signe()))
    f, m = travail("ancien_neuf_%s" % version)
    vide = tout(m)
    for l in e.lire(sortie / ("exemple_%s.gml" % version)):
        m.appliquer(e.ops_import(m, l), "Importer"); m.annuler()
    ok("gml %s dans un fichier neuf : l'annulation redonne le départ" % version, tout(m) == vide)
m = neuf("actuel_sans_autour")
fi = next(f["id"] for f in m.filieres() if f["v"]["numero"] == "EX-1")
lot = lot_de(m, fi); lot["objets"] = [o for o in lot["objets"] if o["table"] != c.AUTOUR]
r = recevoir(m, lot, "actuel sans autour")
ok("fichier actuel sans objet « Autour » : ils sont supprimés", not [k for k in r if k[0] == c.AUTOUR])
m = garde

# ------------------------------------------------------------ fichiers plus récents (tests/compatibilite de Flash-ANC) : jamais refusés en 1.x, rien de supprimé
garde = m
for sorte in ("gml", "gpkg"):
    m = neuf("futur_" + sorte)
    lot = e.lire(FLASH / "tests" / "compatibilite" / ("futur_1_9." + sorte))[0]; fi = lot["filiere"]["id"]
    avant = {o["id"] for o in m.objets(fi)}
    ok("futur 1.9 %s : lu, et signalé" % sorte, avant and any("plus récente" in n for n in lot["notes"]), lot["notes"][:3])
    recevoir(m, lot, "futur %s" % sorte)
    ok("futur 1.9 %s : rien n'est supprimé" % sorte, avant <= {o["id"] for o in m.objets(fi)}, avant - {o["id"] for o in m.objets(fi)})
refuse("GeoPackage 2.0", lambda: e.lire(FLASH / "tests" / "compatibilite" / "futur_2_0.gpkg"), "majeure plus récente")
m = garde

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
