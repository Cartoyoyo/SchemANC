# -*- coding: utf-8 -*-
"""Compatibilité entre versions. À passer avant toute publication, de SchémANC comme du format.

Usage :  python-qgis-ltr.bat essais/essai_versions.py [dossier de sortie]

1. Chaque version publiée de SchémANC (tags v1.01 et suivants) lit les fichiers d'aujourd'hui, et un fichier d'une version plus récente.
2. SchémANC ouvre comme fichier de travail un GeoPackage d'une version 1.x plus récente, sans le modifier, et exporte ce qu'il connaît.
3. Niveau « compatible » de la charte Flash-ANC : lire les GML d'essai, renvoyer un GML accepté par valider.py, avec les identifiants reçus."""
import io, os, re, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
FLASH = RACINE.parent / "Flash-ANC"
sys.path.insert(0, str(RACINE.parent)); sys.dont_write_bytecode = True
sortie = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()); sortie.mkdir(parents=True, exist_ok=True)
GIT = shutil.which("git") or os.path.join(os.environ.get("ProgramFiles", ""), "Git", "cmd", "git.exe")
FICHIERS = [FLASH / p for p in ("exemples/gml/flash_anc_exemple.gml", "exemples/geopackage/flash_anc_exemple.gpkg", "exemples/geopackage/flash_anc_demonstration.gpkg",
                                "tests/compatibilite/futur_1_9.gml", "tests/compatibilite/futur_1_9.gpkg")]
rates = []


def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, "" if vrai else detail)
    if not vrai:
        rates.append(nom)


# ------------------------------------------------------------ 1. les versions déjà publiées
LIRE = """import os, sys
sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
from qgis.core import QgsApplication
app = QgsApplication([], False); app.initQgis()
from SchemANC import echange
assert all(echange.lire(f) for f in sys.argv[2:])
sys.stdout.flush(); os._exit(0)
"""
tags = subprocess.run([GIT, "-C", str(RACINE), "tag", "--list", "v*"], capture_output=True, check=True, text=True).stdout.split()
tags = [t for t in tags if tuple(int(x) for x in re.findall(r"\d+", t)) >= (1, 1)]    # (1, 1) : v1.01, lue comme 1.1
ok("au moins une version publiée à comparer", tags)
for tag in tags:
    with tempfile.TemporaryDirectory() as d:
        archive = subprocess.run([GIT, "-C", str(RACINE), "archive", "--prefix=SchemANC/", tag], capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as t:
            t.extractall(d)
        r = subprocess.run([sys.executable, "-B", "-c", LIRE, d] + [str(f) for f in FICHIERS], capture_output=True, text=True, errors="replace", timeout=300)
        ok("SchémANC %s lit les %d fichiers" % (tag, len(FICHIERS)), r.returncode == 0, r.stderr[-400:])

# ------------------------------------------------------------ 2. un fichier plus récent ouvert comme fichier de travail
from qgis.core import QgsApplication, QgsProject
app = QgsApplication([], False); app.initQgis()
from osgeo import ogr
from SchemANC import catalogue as c, echange as e, projet
from SchemANC.magasin import Magasin

travail = sortie / "travail_1_9.gpkg"
shutil.copy(FLASH / "tests" / "compatibilite" / "futur_1_9.gpkg", travail)
def empreinte():
    """Les valeurs, pas les octets : {table: [(valeurs non vides, géométrie)]}. SchémANC ajoute ses colonnes de signature, vides."""
    ds = ogr.Open(str(travail))
    return {ds.GetLayer(i).GetName(): sorted(repr((sorted((k, v) for k, v in f.items().items() if v not in (None, "")), f.GetGeometryRef() and f.GetGeometryRef().ExportToWkt()))
                                             for f in ds.GetLayer(i)) for i in range(ds.GetLayerCount())}


depart = empreinte()
ds = ogr.Open(str(travail)); attendu = sum(ds.GetLayerByName(t).GetFeatureCount() for t in c.TABLES if t != c.FILIERE); ds = None
ok("fichier 1.9 accepté à l'ouverture", projet.controler_fichier(travail) is None, projet.controler_fichier(travail))
m = Magasin(projet.ouvrir(QgsProject.instance(), travail))
filieres = m.filieres()
objets = m.objets(filieres[0]["id"])
ok("tous les objets sont là, type inconnu compris", len(objets) == attendu and any(o["v"].get("type") == "type_nouveau" for o in objets), (len(objets), attendu))
ok("l'ouverture ne modifie pas le fichier", empreinte() == depart)
for sorte in ("gml", "gpkg"):
    cible = sortie / ("export_1_9." + sorte)
    try:
        r = e.exporter(m, filieres[0], cible, sorte)
        relu = e.lire(cible)[0]
        ok("export %s d'un fichier 1.9 : écrit, signalé et relu" % sorte, any("plus récente" in n for n in r["notes"]) and relu["objets"], r["notes"])
    except e.ErreurEchange as x:
        ok("export %s d'un fichier 1.9 : écrit, signalé et relu" % sorte, False, str(x)[:300])
ok("l'export ne modifie pas le fichier de travail", empreinte() == depart)
ok("fichier 2.0 refusé à l'ouverture", "plus récente" in str(projet.controler_fichier(FLASH / "tests" / "compatibilite" / "futur_2_0.gpkg")))

# ------------------------------------------------------------ 3. niveau « compatible » (identite_visuelle/CHARTE_UTILISATION.md de Flash-ANC)
from qgis.core import QgsVectorLayer
essais = sorted((FLASH / "tests" / "valides").glob("*.gml")) + [FLASH / "tests" / "compatibilite" / "futur_1_9.gml"]
ok("les GML d'essai sont là", len(essais) == 3, essais)
ident = lambda lot: sorted([lot["filiere"]["id"]] + [o["id"] for o in lot["objets"]])
for f in essais:
    try:
        lots = e.lire(f)
        if "futur" in f.name:
            ok("%s : ce qui est ignoré est dit" % f.name, any("plus récente" in n for n in lots[0]["notes"]), lots[0]["notes"])
        for i, lot in enumerate(lots):
            neuf = sortie / ("%s_%d.gpkg" % (f.stem, i)); shutil.copy(c.MODELE, neuf)
            m = Magasin({t: QgsVectorLayer("%s|layername=%s" % (neuf, t), t, "ogr") for t in c.TABLES})
            m.appliquer(e.ops_import(m, lot), "Importer")
            cible = neuf.with_suffix(".gml"); e.exporter(m, m.filieres()[0], cible, "gml")
            r = subprocess.run([sys.executable, "-B", str(FLASH / "outils" / "validation" / "valider.py"), str(cible)], capture_output=True, text=True, errors="replace", timeout=300)
            ok("%s, filière %d : le GML renvoyé est accepté par valider.py" % (f.name, i + 1), r.returncode == 0, (r.stdout + r.stderr)[-500:])
            ok("%s, filière %d : les identifiants reçus sont renvoyés" % (f.name, i + 1), ident(e.lire(cible)[0]) == ident(lot), (len(ident(e.lire(cible)[0])), len(ident(lot))))
    except e.ErreurEchange as x:
        ok("%s : lu, importé et renvoyé" % f.name, False, str(x)[:400])

print("%d essai(s) ratés" % len(rates) if rates else "tout est bon")
sys.stdout.flush(); os._exit(bool(rates))
