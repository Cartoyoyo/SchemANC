# -*- coding: utf-8 -*-
"""Qui a dessiné, et quand : python-qgis essais/essai_signature.py <dossier de sortie>. Il faut git."""
import os, shutil, subprocess, sys
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE.parent)); sys.dont_write_bytecode = True
from qgis.core import Qgis, QgsApplication, QgsProject, QgsVectorLayer
app = QgsApplication([], True); app.initQgis()
from SchemANC import catalogue as c, echange as e, gestes as g, panneau as pn, plan, projet
from SchemANC.magasin import Magasin
sortie = Path(sys.argv[1]).resolve() / str(Qgis.QGIS_VERSION_INT); shutil.rmtree(sortie, ignore_errors=True); sortie.mkdir(parents=True)
rates = []
def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail)
    if not vrai: rates.append(nom)
NOM, ORG = "Zorglub Témoin", "Entreprise Fictive & Fils"
ouvrir = lambda f: Magasin({t: QgsVectorLayer("%s|layername=%s" % (f, t), t, "ogr") for t in c.TABLES})
textes = lambda f, m: " | ".join(t for t, _c, _g in plan._entete(m.present(c.FILIERE, f), "Commune fictive", m.objets(f)))

# fichier de travail fait avant la version 0.3 (modèle 0.2), avec une filière dedans
vieux = sortie / "vieux 0.2.gpkg"; vieux.write_bytes(subprocess.run([shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe", "-C", str(RACINE), "show", "b1580e5:format/flash_anc_modele.gpkg"], capture_output=True, check=True).stdout)
from osgeo import ogr; ogr.UseExceptions()
d = ogr.Open(str(vieux), 1); l = d.GetLayerByName(c.FILIERE); x = ogr.Feature(l.GetLayerDefn()); x["id"] = "f1"; x["numero"] = "F-1"; x["nature_plan"] = "schema_indicatif"; x["insee_commune"] = "03001"; x["dessine_par"] = "prestataire"
x.SetGeometry(ogr.CreateGeometryFromWkt("POINT (700000 6600000)")); l.CreateFeature(x); x = l = d = None
ok("un fichier 0.2 s'ouvre", projet.niveau(vieux) == "0.2" and projet.controler_fichier(vieux) is None, projet.controler_fichier(vieux) or "")
P = QgsProject(); m = Magasin(projet.ouvrir(P, vieux)); f = m.present(c.FILIERE, "f1")
ok("colonnes ajoutées, filière intacte", projet.niveau(vieux) == "0.3" and f["v"]["numero"] == "F-1" and all(f["v"].get(k, 0) is None for k in ("organisme", "date_dessin", "redacteur")), str(f["v"]))
n = len(m.couches[c.FILIERE].fields()); m2 = ouvrir(vieux); ok("seconde ouverture : rien à ajouter", len(m2.couches[c.FILIERE].fields()) == n)
ok("filière sans date : le plan n'en invente pas", "le " not in textes("f1", m) and "20" not in textes("f1", m).replace("F-1", ""), textes("f1", m))
for sorte in ("gml", "gpkg"):
    try: e.exporter(m, f, sortie / ("refus." + sorte), sorte); ok("export %s sans organisme ni date refusé" % sorte, False)
    except e.ErreurEchange as x: ok("export %s sans organisme ni date refusé" % sorte, "Signer" in str(x) and not (sortie / ("refus." + sorte)).exists(), str(x))
neuf = sortie / "modele03.gpkg"; projet.creer_fichier(neuf); m3 = ouvrir(neuf); lot = e.lire(vieux)[0]; m3.appliquer(e.ops_import(m3, lot), "Importer"); f3 = m3.present(c.FILIERE, "f1")
ok("vieille filière importée dans un fichier 0.3 : vide, rien d'inventé", f3["v"]["organisme"] is None and f3["v"]["date_dessin"] is None, str(f3["v"]))
m3.appliquer([(f3, g.copie(f3, organisme=ORG, date_dessin="2026-03-10"))], "Signer"); m3.annuler(); ok("signer puis annuler dans un fichier 0.3", m3.present(c.FILIERE, "f1")["v"]["organisme"] is None)
m.appliquer([(f, g.copie(f, organisme=ORG, redacteur=NOM, date_dessin="2026-03-10"))], "Signer")
SERAF = dict(redacteur=NOM, organisme=ORG, date_dessin="2026-03-10"); YOAN = dict(redacteur="Yoann Repère", organisme="SPANC Fictif", date_dessin="2026-06-02")
m.appliquer(g.signer(g.poser("f1", "anc_pretraitement", "fosse_toutes_eaux", (700005.0, 6600000.0), "vu"), SERAF), "Poser")
lu = ouvrir(vieux).present(c.FILIERE, "f1")["v"]; ok("écrit dans le fichier et relu", (lu["organisme"], lu["redacteur"], lu["date_dessin"]) == (ORG, NOM, "2026-03-10"), str(lu))
t = textes("f1", m); ok("plan : nom, organisme, métier, date du dessin", all(s in t for s in (NOM, ORG, "(Prestataire)", "le 10/03/2026")), t)
m.annuler(); m.annuler(); ok("annuler", m.present(c.FILIERE, "f1")["v"]["redacteur"] is None); m.retablir(); m.retablir(); ok("rétablir", m.present(c.FILIERE, "f1")["v"]["redacteur"] == NOM)

# plusieurs mains : seul l'objet visé change de nom
ob = lambda: m.objets("f1"); par = lambda n: {z["id"] for z in ob() if z["v"].get("redacteur") == n}; pt = lambda x, y=0: {"xy": (700000.0 + x, 6600000.0 + y)}
for a, b in ((10, 20), (20, 30)): m.appliquer(g.signer(g.tracer(ob(), "f1", "eaux_usees", [pt(a), pt(b)], "vu"), SERAF), "Tracer")
k1, k2 = (z["id"] for z in ob() if z["table"] == c.CONDUITE); ok("tout à Seraf : pas de « Modifié »", len(par(NOM)) == 3 and "Modifié" not in textes("f1", m))
m.appliquer(g.signer(g.poser_sur(ob(), "f1", "anc_regard", "visite", (700015.0, 6600000.1), "vu", 0.5), YOAN), "Poser"); r = next(z["id"] for z in ob() if z["table"] == "anc_regard")
ok("regard posé sur une conduite : elle est coupée et reste à Seraf", par("Yoann Repère") == {r} and len(par(NOM)) == 4, str(len(par(NOM))))
m.appliquer(g.signer(g.modifier(ob(), k2, diametre_mm=125), YOAN, k2), "Modifier"); ok("conduite modifiée : à Yoan", par("Yoann Repère") == {r, k2})
m.appliquer(g.signer(g.deplacer(ob(), r, (700015.0, 6600001.0), 0.1), YOAN, r), "Déplacer"); ok("conduites qui suivent un regard déplacé : à Seraf", par("Yoann Repère") == {r, k2})
fo = next(z["id"] for z in ob() if z["table"] == "anc_pretraitement"); m.appliquer(g.signer(g.supprimer(ob(), r), YOAN, r), "Supprimer"); ok("regard effacé : rien d'autre ne change de nom", par("Yoann Repère") == {k2}); m.annuler()
t = textes("f1", m); ok("plan : dessiné par l'un, modifié par l'autre", "Dessiné par " + NOM in t and "Modifié par Yoann Repère, SPANC Fictif, le 02/06/2026" in t, t)

# export : le nom ne sort jamais
f = m.present(c.FILIERE, "f1")
for sorte in ("gml", "gpkg"):
    s = sortie / ("envoi." + sorte); r = e.exporter(m, f, s, sorte); o = s.read_bytes()
    ok("%s : aucun nom de technicien" % sorte, not any(z in o for z in (b"Zorglub", "Repère".encode(), b"redacteur", "Témoin".encode())) and any("technicien" in z for z in r["notes"]), str(r["notes"]))
    ok("%s : organisme et date transmis" % sorte, b"Entreprise Fictive" in o and b"2026-03-10" in o)
    lot = e.lire(s)[0]; ok("%s : relu à l'identique" % sorte, lot["filiere"]["v"]["organisme"] == ORG and lot["filiere"]["v"]["date_dessin"] == "2026-03-10")
    neuf = sortie / ("recu_%s.gpkg" % sorte); projet.creer_fichier(neuf); mr = ouvrir(neuf); mr.appliquer(e.ops_import(mr, lot), "Importer"); t = textes("f1", mr)
    ok("%s : la filière reçue ne montre aucun technicien d'ici" % sorte, ORG in t and "10/03/2026" in t and NOM not in t, t)
    m.appliquer(e.ops_import(m, lot, remplacer=True), "Remplacer"); ok("%s : même dessin remplacé, le nom reste" % sorte, m.present(c.FILIERE, "f1")["v"]["redacteur"] == NOM)
lot["filiere"]["v"]["date_dessin"] = "2026-09-01"; m.appliquer(e.ops_import(m, lot, remplacer=True), "Remplacer"); ok("dessin plus récent reçu : l'ancien nom part", m.present(c.FILIERE, "f1")["v"]["redacteur"] is None)
m.annuler(); f = m.present(c.FILIERE, "f1"); ok("et revient en annulant", f["v"]["redacteur"] == NOM)
ok("travail importé d'un collègue : nom non repris, sans alerte technique", "redacteur" not in e.lire(vieux)[0]["filiere"]["v"] and not any("redacteur" in z for z in e.lire(vieux)[0]["notes"]))
f["v"]["date_dessin"] = "10 mars"; ok("date mal écrite signalée", any("mal écrite" in z for z in e.verifier(m.objets("f1"), f)))

# un fichier reçu garde l'organisme et la date de chaque objet
lot = e.lire(sortie / "envoi.gml")[0]; org = {z["id"]: (z["v"].get("organisme"), z["v"].get("date_dessin")) for z in lot["objets"]}
ok("reçu : chaque objet garde l'organisme et la date", org[k2] == ("SPANC Fictif", "2026-06-02") and org[k1] == (ORG, "2026-03-10"), str(org[k2]))
t = textes("f1", mr); ok("reçu : modification visible, sans nom", "Modifié par SPANC Fictif, le 02/06/2026" in t and "Repère" not in t, t)
# fiche : la signature se lit, ne se saisit pas
f = m.present(c.FILIERE, "f1"); d = pn.FicheFiliere(None, f, moi=dict(YOAN, dessine_par="spanc")); ok("filière signée : pas de bouton « Signer », rien ne change", d.bouton_signer.isHidden() and g.copie(f, **d.valeurs()) == f and NOM in d.signature.text())
vide = g.copie(f, redacteur=None, organisme=None, date_dessin=None); d = pn.FicheFiliere(None, vide, moi=dict(YOAN, dessine_par="spanc")); ok("filière sans signature : proposée, pas imposée", not d.bouton_signer.isHidden() and g.copie(vide, **d.valeurs()) == vide)
d.bouton_signer.click(); n = g.copie(vide, **d.valeurs()); ok("« Signer » : réglage inscrit, métier déjà connu gardé", n["v"]["redacteur"] == "Yoann Repère" and n["v"]["dessine_par"] == "prestataire" and d.bouton_signer.isHidden(), str(n["v"]))
part = g.copie(f, redacteur=None, date_dessin=None); d = pn.FicheFiliere(None, part, moi=dict(YOAN, dessine_par="spanc")); d.bouton_signer.click(); n = g.copie(part, **d.valeurs())["v"]
ok("reçue d'un autre organisme sans date : seule la date est ajoutée", n["organisme"] == ORG and n["date_dessin"] == "2026-06-02" and n["redacteur"] is None, str(n))
print("%s : %s" % (Qgis.QGIS_VERSION, "%d raté(s) %s" % (len(rates), rates) if rates else "tout est bon")); sys.stdout.flush(); os._exit(1 if rates else 0)
