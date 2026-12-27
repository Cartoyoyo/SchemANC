# -*- coding: utf-8 -*-
"""Convertit un GML d'échange Flash-ANC en GeoPackage Flash-ANC, avec les icônes et les listes de choix du modèle.

Usage, avec le Python de QGIS :  python-qgis-ltr.bat gml_vers_gpkg.py entree.gml sortie.gpkg
Le GML est contrôlé en entier avant l'écriture. S'il y a une erreur, elles sont toutes affichées et aucun fichier n'est créé.
Un fichier de sortie qui existe déjà n'est jamais remplacé.
"""
import os, re, shutil, sys
from pathlib import Path
from xml.parsers import expat
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gpkg_vers_gml as gv

MODELE = Path(__file__).resolve().parent.parent / "telechargement" / "flash_anc_modele.gpkg"
GML, XLINK, ANC = "{http://www.opengis.net/gml/3.2}", "{http://www.w3.org/1999/xlink}", "{%s}" % gv.NS
TABLE = {c: t for t, (c, _e) in gv.CLASSES.items()}
CHAMP = {n: (c, u) for c, (n, u) in gv.ELEMENTS.items()}
LIEN = {n: c for c, n in gv.LIENS.items()}
FORME = {"anc_canalisation": ("LineString", 2), "anc_contour": ("Polygon", 4)}

class Erreurs(Exception): pass

class Element:
    """Un élément XML : nom « {adresse}nom », attributs, texte d'avant le premier enfant, enfants."""
    def __init__(self, tag, attributs): self.tag, self.attributs, self.text, self.enfants = tag, attributs, None, []
    def __iter__(self): return iter(self.enfants)
    def __len__(self): return len(self.enfants)
    def get(self, nom, defaut=None): return self.attributs.get(nom, defaut)
    def findall(self, tag): return [e for e in self.enfants if e.tag == tag]
    def find(self, *tags):
        """Premier élément au bout du chemin, ou None."""
        e = self
        for tag in tags:
            e = next((x for x in e.enfants if x.tag == tag), None)
            if e is None: return None
        return e
    def iter(self, tag):
        pile = [self]
        while pile:
            e = pile.pop()
            if e.tag == tag: yield e
            pile.extend(reversed(e.enfants))

def analyser(brut):
    """Lit le XML sans rien charger d'autre : un DOCTYPE ou une entité déclarée arrête la lecture (fichiers piégés)."""
    nom = lambda n: "{" + n if "}" in n else n
    p, pile, racine = expat.ParserCreate(namespace_separator="}"), [], []
    def refuser(*_a): raise Erreurs(["DOCTYPE et entités XML refusés"])
    def debut(n, attributs):
        e = Element(nom(n), {nom(k): v for k, v in attributs.items()})
        (pile[-1].enfants if pile else racine).append(e); pile.append(e)
    def texte(t):
        if not pile[-1].enfants: pile[-1].text = (pile[-1].text or "") + t
    p.buffer_text = True
    p.StartDoctypeDeclHandler = p.EntityDeclHandler = p.UnparsedEntityDeclHandler = p.ExternalEntityRefHandler = refuser
    p.StartElementHandler, p.CharacterDataHandler = debut, texte
    p.EndElementHandler = lambda _n: pile.pop()
    p.Parse(brut, True)
    return racine[0]

def points(e):
    try: v = [gv.nombre(float, x) for x in (e.text or "").split()] if e is not None else []
    except ValueError: raise ValueError("coordonnées incorrectes")
    if len(v) % 2: raise ValueError("coordonnées incorrectes")
    return [(v[i], v[i + 1]) for i in range(0, len(v), 2)]

def geometrie(e, table):
    forme, mini = FORME.get(table, ("Point", 1)); g = e.find(GML + forme)
    if g is None: raise ValueError("géométrie %s attendue" % forme)
    if not re.search(r"(^|[:/])2154$", g.get("srsName", "")): raise ValueError("projection autre que EPSG:2154")
    if g.get("srsDimension", "2") != "2": raise ValueError("coordonnées en 2D attendues")
    if forme == "Polygon":
        if len(g.findall(GML + "exterior")) != 1: raise ValueError("un seul contour extérieur attendu")
        suites = [points(a.find(GML + "LinearRing", GML + "posList")) for a in g.findall(GML + "exterior") + g.findall(GML + "interior")]
    else: suites = [points(g.find(GML + ("pos" if forme == "Point" else "posList")))]
    x = gv.faute_points(table, suites)
    if x: raise ValueError(x)
    ecrit = ["(%s)" % ", ".join("%r %r" % p for p in s) for s in suites]
    return "POLYGON (%s)" % ", ".join(ecrit) if forme == "Polygon" else "%s %s" % (forme.upper(), ecrit[0])

def lire(entree, champs, listes):
    """Renvoie [(table, valeurs, wkt)] ou lève Erreurs. champs[table] = {nom: (type, obligatoire)} ; listes[liste] = codes."""
    brut = Path(entree).read_bytes()
    if b"<!DOCTYPE" in brut or b"<!ENTITY" in brut: raise Erreurs(["DOCTYPE et entités XML refusés"])
    try: brut.decode("utf-8")
    except UnicodeDecodeError: raise Erreurs(["le fichier n'est pas écrit en UTF-8"])
    if b"\0" in brut: raise Erreurs(["le fichier n'est pas écrit en UTF-8"])
    ancienne = next((a for a in gv.LISIBLES if (gv.NS[:-len(gv.VERSION)] + a + '"').encode() in brut), None)   # fichier d'une version plus ancienne : même contenu, autre adresse
    if ancienne: brut = brut.replace((gv.NS[:-len(gv.VERSION)] + ancienne + '"').encode(), (gv.NS + '"').encode())
    try: racine = analyser(brut)
    except expat.ExpatError as x: raise Erreurs(["XML illisible : %s" % x])
    if racine.tag != GML + "FeatureCollection": raise Erreurs(["ce fichier n'est pas une collection GML 3.2"])
    ko, objets, table_de, contour_de, liens, entetes = [], [], {}, {}, [], 0
    for m in racine.iter(GML + "featureMember"):
        for o in m:
            nom = o.tag.split("}")[-1]
            if not o.tag.startswith(ANC): ko.append("%s : objet qui n'appartient pas à Flash-ANC %s" % (nom, gv.VERSION)); continue
            if nom == "Metadonnees":
                v = getattr(o.find(ANC + "VersionModele"), "text", None); entetes += 1
                if v != (ancienne or gv.VERSION): ko.append("version du modèle : %s, au lieu de %s" % (v, ancienne or gv.VERSION))
                continue
            if nom not in TABLE: ko.append("%s : classe inconnue" % nom); continue
            table, i = TABLE[nom], o.get(GML + "id", ""); ou = "%s %s" % (nom, i or "sans identifiant"); vals, wkt, info, illisibles = {}, None, champs[table], set()
            if not i: ko.append(ou)
            elif i in table_de: ko.append("%s : identifiant en double" % ou)
            table_de[i] = table; vals["id"] = i[2:] if re.match("id.", i) else i
            for e in o:
                n = e.tag.split("}")[-1]; t = (e.text or "").strip()
                if n in ("geometriesupplementaire", *LIEN):
                    h = e.get(XLINK + "href", "")
                    if not h.startswith("#"): ko.append("%s : lien %s incorrect" % (ou, n)); continue
                    liens.append((ou, n, h[1:], table))
                    if n == "geometriesupplementaire":
                        if h[1:] in contour_de: ko.append("%s : contour déjà pris par un autre ouvrage" % ou)
                        contour_de[h[1:]] = vals["id"]
                    elif LIEN[n] in vals: ko.append("%s : lien %s en double" % (ou, n))
                    elif LIEN[n] in info: vals[LIEN[n]] = h[3:] if re.match("#id.", h) else h[1:]
                    else: ko.append("%s : lien %s non prévu" % (ou, n))
                    continue
                if n in ("Geometrie", "Surface2D"):
                    if wkt: ko.append("%s : deux géométries" % ou); continue
                    try: wkt = geometrie(e, table)
                    except (ValueError, AttributeError) as x: ko.append("%s : %s" % (ou, x))
                    continue
                c, u = CHAMP.get(n, (None, None))
                if c not in info: ko.append("%s : élément %s non prévu" % (ou, n)); continue
                if c in vals: ko.append("%s : élément %s en double" % (ou, n)); continue
                if len(e): ko.append("%s : élément %s mal formé" % (ou, n)); continue
                if not t: ko.append("%s : élément %s vide" % (ou, n)); continue
                if u and e.get("uom") != u: ko.append("%s : %s en « %s », unité attendue « %s »" % (ou, n, e.get("uom"), u)); continue
                try: vals[c] = t if info[c][0] is str else gv.nombre(info[c][0], t)
                except ValueError: illisibles.add(c); ko.append("%s : %s n'est pas un nombre valable (%s)" % (ou, n, t))
            if wkt is None and not any(ou in k for k in ko): ko.append("%s : pas de géométrie" % ou)
            objets.append((table, vals, wkt, i, ou, illisibles))
    for ou, n, cible, source in liens:
        attendu = table_de.get(cible)
        if n == "geometriesupplementaire":   # lien inversé : écrit dans l'ouvrage, il donne id_ouvrage au contour
            motif = "absent" if attendu is None else "type" if attendu != "anc_contour" or gv.lien_faux("id_ouvrage", source) else None
        else: motif = gv.lien_faux(LIEN[n], attendu)
        if motif == "absent": ko.append("%s : %s mène à un objet absent (%s)" % (ou, n, cible))
        elif motif: ko.append("%s : %s mène à un objet du mauvais type (%s)" % (ou, n, cible))
    for table, vals, _w, i, ou, illisibles in objets:   # les mêmes règles que l'export
        if table == "anc_contour" and i in contour_de: vals["id_ouvrage"] = contour_de[i]
        for c, motif in gv.fautes(table, vals, champs[table], listes, ancienne in gv.SANS_SIGNATURE):
            if c in illisibles: continue
            n = gv.ELEMENTS.get(c, (c,))[0]
            if motif == "manque": ko.append("%s : %s manque" % (ou, "aucun ouvrage ne désigne ce contour, id_ouvrage" if c == "id_ouvrage" else c))
            elif motif == "code": ko.append("%s : code inconnu « %s » dans %s" % (ou, vals[c], n))
            elif motif == "date": ko.append("%s : %s n'est pas une date valable (%s)" % (ou, n, vals[c]))
            elif motif == "nombre": ko.append("%s : %s, valeur %s impossible (%s)" % (ou, n, vals[c], gv.limites(c)))
            elif motif == "id": ko.append("%s : identifiant incorrect, seulement des lettres sans accent, des chiffres, « - », « _ » et « . »" % ou)
            else: ko.append("%s : %s n'est pas un code INSEE de 5 caractères, comme 03066 ou 2A004 (%s)" % (ou, n, vals[c]))
    if objets and entetes != 1: ko.append("il faut un bloc Metadonnees, et un seul (%d dans ce fichier)" % entetes)
    if not objets: ko.append("aucune donnée Flash-ANC dans ce fichier")
    if ko: raise Erreurs(ko)
    return [(t, v, w) for t, v, w, _i, _o, _x in objets]

def permettre_vides(couche):
    """Fichier 0.1 ou 0.2 : on ne sait pas qui a dessiné ni quand. Les deux champs restent vides, à remplir ensuite ; rien n'est inventé."""
    from osgeo import ogr
    d = couche.GetLayerDefn()
    for c in gv.SIGNATURE:
        n = d.GetFieldIndex(c)
        if n >= 0 and not d.GetFieldDefn(n).IsNullable():
            f = ogr.FieldDefn(c, d.GetFieldDefn(n).GetType()); f.SetNullable(True); couche.AlterFieldDefn(n, f, ogr.ALTER_NULLABLE_FLAG)

def convertir(entree, sortie, modele=MODELE):
    from osgeo import gdal, ogr
    ogr.UseExceptions(); sortie = Path(sortie)
    if sortie.exists(): raise Erreurs(["%s existe déjà : choisissez un autre nom" % sortie])
    objets = lire(entree, *gv.modele_lu(modele))
    tmp = sortie.with_name(sortie.stem + "_en_cours.gpkg"); shutil.copyfile(modele, tmp)
    try:
        ds = gdal.OpenEx(str(tmp), gdal.OF_VECTOR | gdal.OF_UPDATE)
        if any(t == "anc_filiere" and not all(v.get(c) for c in gv.SIGNATURE) for t, v, _w in objets): permettre_vides(ds.GetLayerByName("anc_filiere"))
        ds.StartTransaction()
        for table, vals, wkt in objets:
            c = ds.GetLayerByName(table); f = ogr.Feature(c.GetLayerDefn()); f.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
            for k, v in vals.items(): f.SetField(k, v)
            c.CreateFeature(f)
        ds.CommitTransaction(); c = f = ds = None; os.rename(tmp, sortie)
    finally:
        c = f = ds = None
        if tmp.exists(): tmp.unlink()
    return len(objets)

if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    try: print("%d objets écrits dans %s" % (convertir(*sys.argv[1:3]), sys.argv[2]))
    except Erreurs as x: print("Conversion refusée, %d erreur(s) :" % len(x.args[0])); print("\n".join(" - " + k for k in x.args[0])); sys.exit(1)
