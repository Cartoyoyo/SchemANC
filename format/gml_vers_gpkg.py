# -*- coding: utf-8 -*-
"""Convertit un GML d'échange Flash-ANC en GeoPackage Flash-ANC, avec les icônes et les listes de choix du modèle.

Usage, avec le Python de QGIS :  python-qgis-ltr.bat gml_vers_gpkg.py entree.gml sortie.gpkg
Le GML est contrôlé en entier avant l'écriture. S'il y a une erreur, elles sont toutes affichées et aucun fichier n'est créé.
Ce qui paraît faux sans empêcher la lecture est signalé par un avertissement.
Un fichier de sortie qui existe déjà n'est jamais remplacé.
"""
import os, re, shutil, sys, uuid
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
# éléments que GML donne à tout objet, ajoutés par des logiciels : ignorés. Le nombre est leur place dans l'ordre du schéma.
DE_GML = {"metaDataProperty": 0, "description": 1, "descriptionReference": 2, "identifier": 3, "name": 4, "boundedBy": 5, "location": 6}
XSI = "{http://www.w3.org/2001/XMLSchema-instance}"
# ce qu'un lien peut porter, en plus ou à la place de rien : les attributs habituels de XLink
ATTRIBUTS_LIEN = tuple(XLINK + a for a in ("href", "type", "role", "arcrole", "title", "show", "actuate")) + (GML + "remoteSchema", "nilReason")
# les lettres de la norme XML : « ² » ou « ½ » n'en sont pas, les accents oui
LETTRES = "A-Z_a-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02ff\u0370-\u037d\u037f-\u1fff\u200c-\u200d\u2070-\u218f\u2c00-\u2fef\u3001-\ud7ff\uf900-\ufdcf\ufdf0-\ufffd\U00010000-\U000effff"
ID_XML = re.compile("[%s][%s.0-9\u00b7\u0300-\u036f\u203f-\u2040-]*" % (LETTRES, LETTRES))    # un identifiant XML ne commence pas par un chiffre
BLANCS = " \t\r\n"    # les seuls blancs de XML : une espace insécable est un caractère comme un autre
XSI_PERMIS = ("schemaLocation", "noNamespaceSchemaLocation")
# les attributs dont le schéma ôte les blancs de bord ; les autres (l'unité d'une mesure) sont comparés tels quels
AJUSTES = ("id", "href", "srsName", "srsDimension", "count")
REPERE_2154 = r"([A-Za-z][!-~]*[:/])?2154"    # « EPSG:2154 », une adresse urn: ou http: qui finit par 2154, ou « 2154 »

def morceaux(t):
    """Les nombres d'une liste, séparés par des blancs XML."""
    return re.findall(r"[^ \t\r\n]+", t or "")

class Erreurs(Exception): pass

class Element:
    """Un élément XML : nom « {adresse}nom », attributs, texte d'avant le premier enfant, enfants."""
    def __init__(self, tag, attributs): self.tag, self.attributs, self.text, self.enfants, self.melange = tag, attributs, None, [], False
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
        e = Element(nom(n), {nom(k): v.strip(BLANCS) if k.split("}")[-1] in AJUSTES else v for k, v in attributs.items()})
        (pile[-1].enfants if pile else racine).append(e); pile.append(e)
    def texte(t):
        if not pile[-1].enfants: pile[-1].text = (pile[-1].text or "") + t
        elif t.strip(BLANCS): pile[-1].melange = True    # du texte entre deux éléments
    p.buffer_text = True
    p.StartDoctypeDeclHandler = p.EntityDeclHandler = p.UnparsedEntityDeclHandler = p.ExternalEntityRefHandler = refuser
    p.StartElementHandler, p.CharacterDataHandler = debut, texte
    p.EndElementHandler = lambda _n: pile.pop()
    p.Parse(brut, True)
    return racine[0]

def points(e):
    try: v = [gv.nombre(float, x) for x in morceaux(e.text)] if e is not None else []
    except ValueError: raise ValueError("coordonnées incorrectes")
    if len(v) % 2: raise ValueError("coordonnées incorrectes")
    return [(v[i], v[i + 1]) for i in range(0, len(v), 2)]

def suite(e):
    """Les points d'une ligne ou d'un anneau : une liste « posList », ou des « pos » à la suite."""
    liste = e.find(GML + "posList") if e is not None else None
    if liste is not None or e is None: return points(liste)
    return [p for x in e.findall(GML + "pos") for p in points(x)]

# l'intérieur d'une géométrie GML : la suite des éléments permise, écrite « nom nom nom »
PROPRIETES = r"(metaDataProperty )*(description )?(descriptionReference )?(identifier )?(name )*"
POINTS = r"(posList |coordinates |(pos |pointProperty |pointRep ){%d,})"
CONTENU = {"Point": PROPRIETES + r"(pos |coordinates )", "LineString": PROPRIETES + POINTS % 2, "Polygon": PROPRIETES + r"(exterior )?(interior )*",
           "exterior": r"LinearRing ", "interior": r"LinearRing ", "LinearRing": PROPRIETES + POINTS % 4}
REPERE = ("srsName", "srsDimension", "axisLabels", "uomLabels")
PERMIS = {"Point": (GML + "id",) + REPERE, "LineString": (GML + "id",) + REPERE, "Polygon": (GML + "id",) + REPERE, "LinearRing": (GML + "id",) + REPERE,
          "pos": REPERE, "posList": REPERE + ("count",), "coordinates": ("decimal", "cs", "ts")}

# les attributs de lien dont GML limite les valeurs
VALEURS = {XLINK + "type": ("simple",), XLINK + "show": ("new", "replace", "embed", "other", "none"), XLINK + "actuate": ("onLoad", "onRequest", "other", "none"), "owns": ("true", "false", "1", "0")}

def version_recente(racine):
    """« 1.3 » si le fichier annonce une version 1.x plus récente que celle des outils ; None sinon. 1.10 est plus récente que 1.2."""
    for m in racine:
        for o in m:
            if o.tag == ANC + "Metadonnees":
                e = o.find(ANC + "VersionModele"); v = re.fullmatch(r"([0-9]{1,4})\.([0-9]{1,4})", (getattr(e, "text", None) or "").strip(BLANCS))
                majeur, mineur = (int(x) for x in gv.VERSION.split("."))
                if v and int(v[1]) == majeur and int(v[2]) > mineur: return v[0]
    return None

def structure(racine, tolere=False):
    """tolere : fichier d'une version plus récente, les classes, éléments et attributs inconnus ne sont pas des erreurs."""
    # sinon : ce que le schéma XSD de la version courante refuse et que la lecture des champs ne voit pas (ordre, attributs, texte perdu, identifiants)
    ko, ids = [], set()
    nom = lambda e: e.tag.split("}")[-1]

    def attributs(e, ou, permis=()):
        for a in e.attributs:
            if a in permis and a in VALEURS and e.attributs[a].strip(BLANCS) not in VALEURS[a]: ko.append("%s : valeur non permise pour l'attribut %s (%s)" % (ou, a.split("}")[-1], e.attributs[a]))
            if a not in permis and a not in tuple(XSI + x for x in XSI_PERMIS) and not tolere or a == XSI + "nil": ko.append("%s : attribut %s non prévu" % (ou, a.split("}")[-1]))

    def identifiant(e, ou, obligatoire=False):
        i = e.get(GML + "id")
        if i is None:    # GML le laisse facultatif ; Flash-ANC ne l'exige que sur ses objets, pour les liens
            if obligatoire: ko.append("%s : gml:id manque" % ou)
            return
        if not ID_XML.fullmatch(i): ko.append("%s : gml:id « %s » incorrect : il commence par une lettre ou « _ », sans espace ni « : »" % (ou, i))
        elif i in ids: ko.append("%s : gml:id « %s » utilisé deux fois" % (ou, i))
        ids.add(i)

    def sans_texte(e, ou):
        if e.melange or (e.text or "").strip(BLANCS): ko.append("%s : texte en dehors des éléments" % ou)

    def ordre(e, ou, rangs):
        """rangs : {nom complet : place}. Seul geometriesupplementaire se répète."""
        dernier = -100
        for x in e:
            r = DE_GML[nom(x)] - 50 if x.tag.startswith(GML) and nom(x) in DE_GML else rangs.get(x.tag)
            if r is None: continue    # élément non prévu : la lecture le refuse
            if r < dernier or r == dernier and nom(x) not in ("geometriesupplementaire", "metaDataProperty", "name", "featureMember"): ko.append("%s : élément %s en double ou pas à sa place" % (ou, nom(x)))
            dernier = r

    def forme(g, ou):
        n = nom(g); ou = "%s, %s" % (ou, n)
        attributs(g, ou, PERMIS.get(n, ()))
        for a in ("srsDimension", "count"):
            if g.get(a) is not None and not re.fullmatch(r"\+?0*[1-9][0-9]*", g.get(a)): ko.append("%s : %s n'est pas un nombre entier positif (%s)" % (ou, a, g.get(a)))
        if n in ("pos", "posList", "coordinates"):
            if len(g): ko.append("%s : élément mal formé" % ou)
            return
        if n not in CONTENU: return    # pointProperty et consorts : la lecture ne les lit pas et refuse la géométrie
        sans_texte(g, ou)
        suite_noms = "".join((nom(x) if x.tag.startswith(GML) else "?") + " " for x in g)
        if not re.fullmatch(CONTENU[n], suite_noms): ko.append("%s : contenu non prévu (%s)" % (ou, suite_noms.strip() or "vide")); return
        for x in g:
            if x.tag.startswith(GML) and nom(x) in DE_GML: propriete(x, ou)
            else: forme(x, ou)

    def boite(x, ou):
        """gml:boundedBy : une enveloppe à deux coins, ou « Null »."""
        ou = "%s, boundedBy" % ou; attributs(x, ou, ("nilReason",)); sans_texte(x, ou)
        formes = [nom(y) if y.tag.startswith(GML) else "?" for y in x]
        if formes not in (["Envelope"], ["EnvelopeWithTimePeriod"], ["Null"]): ko.append("%s : une enveloppe « Envelope » est attendue" % ou); return
        if formes == ["Null"]: return
        e = x.enfants[0]; periode = formes == ["EnvelopeWithTimePeriod"]; attributs(e, ou, REPERE + ("frame",) * periode); sans_texte(e, ou)
        coins = " ".join(nom(y) if y.tag.startswith(GML) else "?" for y in e)
        if periode and coins.endswith(" beginPosition endPosition"): coins = coins[:-len(" beginPosition endPosition")]
        elif periode: coins = "?"
        if coins not in ("lowerCorner upperCorner", "pos pos", "coordinates"): ko.append("%s : il faut « lowerCorner » puis « upperCorner »" % ou); return
        for y in e:
            if y.tag in (GML + "beginPosition", GML + "endPosition"): continue
            attributs(y, ou, REPERE if y.tag != GML + "coordinates" else PERMIS["coordinates"])
            if len(y): ko.append("%s : élément mal formé" % ou)
            elif y.tag != GML + "coordinates" and not all(gv.REEL.fullmatch(v) for v in morceaux(y.text)): ko.append("%s : coordonnées illisibles" % ou)

    def propriete(x, ou):
        """Les éléments que GML donne à tout objet. Les outils ne s'en servent pas, mais ils vérifient leur forme, comme le schéma."""
        n = nom(x)
        if n == "boundedBy": boite(x, ou); return
        if n == "location": ko.append("%s : gml:location est un élément abandonné par GML, retirez-le" % ou); return
        permis = {"name": ("codeSpace",), "identifier": ("codeSpace",), "description": ATTRIBUTS_LIEN}
        attributs(x, "%s, %s" % (ou, n), permis.get(n, ATTRIBUTS_LIEN + ("owns", "about")))
        if len(x): ko.append("%s : gml:%s ne contient pas d'autre élément" % (ou, n))
        if n == "identifier" and x.get("codeSpace") is None: ko.append("%s : gml:identifier demande l'attribut codeSpace" % ou)

    attributs(racine, "FeatureCollection", (GML + "id",)); identifiant(racine, "FeatureCollection"); sans_texte(racine, "FeatureCollection")
    membres = []
    ordre(racine, "FeatureCollection", {GML + "featureMember": 0, GML + "featureMembers": 1})
    for m in racine:
        if m.tag in (GML + "featureMember", GML + "featureMembers"):
            sans_texte(m, nom(m))
            attributs(m, nom(m), ("owns",) + (ATTRIBUTS_LIEN if m.tag == GML + "featureMember" else ()))
            if m.tag == GML + "featureMember" and len(m) > 1: ko.append("un featureMember ne contient qu'un objet")
            membres += list(m)
        elif m.tag.startswith(GML) and nom(m) in DE_GML: propriete(m, "FeatureCollection")
        else: ko.append("élément %s non prévu à la racine" % nom(m))
    champs = list(gv.LIENS.values()) + ["geometriesupplementaire"] + [n for n, _u in gv.ELEMENTS.values()] + ["Geometrie", "Surface2D"]
    rangs = {ANC + n: k for k, n in enumerate(champs)}
    entete = {ANC + n: k for k, n in enumerate(("DateCreation", "Producteur", "VersionModele", "SRS"))}
    for o in membres:
        if not o.tag.startswith(ANC): continue    # déjà refusé par la lecture
        ou = "%s %s" % (nom(o), o.get(GML + "id", "sans identifiant"))
        meta = o.tag == ANC + "Metadonnees"
        if tolere and not meta and nom(o) not in TABLE: identifiant(o, ou); continue    # classe d'une version plus récente
        attributs(o, ou, (GML + "id",)); identifiant(o, ou, not meta); sans_texte(o, ou)
        ordre(o, ou, entete if meta else rangs)
        for e in o:
            if e.tag.startswith(GML) and nom(e) in DE_GML: propriete(e, ou); continue
            n = nom(e)
            connu = n in LIEN or n in CHAMP or n in ("geometriesupplementaire", "Geometrie", "Surface2D") or meta and e.tag in entete
            if tolere and e.tag.startswith(ANC) and not connu: continue
            if not e.tag.startswith(ANC) or meta and e.tag not in entete: ko.append("%s : élément %s non prévu" % (ou, n)); continue
            if n in ("Geometrie", "Surface2D"):
                attributs(e, ou, ATTRIBUTS_LIEN + ("owns",)); sans_texte(e, ou)
                if len(e) != 1: ko.append("%s : %s contient une forme, et une seule" % (ou, n))
                for g in e: identifiant(g, "%s, %s" % (ou, nom(g))); forme(g, ou)
                continue
            if n in LIEN or n == "geometriesupplementaire":
                attributs(e, ou, ATTRIBUTS_LIEN + ("owns",))
                if len(e) or e.text: ko.append("%s : le lien %s ne contient rien, pas même un blanc" % (ou, n))
                continue
            attributs(e, ou, ("uom",) if gv.ELEMENTS.get(CHAMP.get(n, (None,))[0], (None, None))[1] else ())
            if len(e): ko.append("%s : élément %s mal formé" % (ou, n))
        if meta:
            for n in ("DateCreation", "VersionModele", "SRS"):
                if o.find(ANC + n) is None: ko.append("%s : %s manque" % (ou, n))
            d = o.find(ANC + "DateCreation")
            if d is not None:
                try:
                    j = gv.JOUR.fullmatch((d.text or "").strip(BLANCS))
                    gv.jour(j.group(1) if j else "")
                except ValueError: ko.append("%s : DateCreation n'est pas une date écrite AAAA-MM-JJ (%s)" % (ou, (d.text or "").strip(BLANCS)))
    return ko

def geometrie(e, table):
    forme, mini = FORME.get(table, ("Point", 1)); g = e.find(GML + forme)
    if g is None: raise ValueError("géométrie %s attendue" % forme)
    pile = [g]    # la projection et la dimension peuvent être écrites sur la forme, l'anneau ou les points
    while pile:
        x = pile.pop(); repere, dim = x.get("srsName"), x.get("srsDimension")
        if repere is not None and not re.fullmatch(REPERE_2154, repere): raise ValueError("projection autre que EPSG:2154")
        if dim is not None and not re.fullmatch(r"\+?0*2", dim): raise ValueError("coordonnées en 2D attendues")
        pile.extend(x.enfants)
    if forme == "Polygon":
        if len(g.findall(GML + "exterior")) != 1: raise ValueError("un seul contour extérieur attendu")
        suites = [suite(a.find(GML + "LinearRing")) for a in g.findall(GML + "exterior") + g.findall(GML + "interior")]
    else: suites = [points(g.find(GML + "pos")) if forme == "Point" else suite(g)]
    x = gv.faute_points(table, suites)
    if x: raise ValueError(x)
    ecrit = ["(%s)" % ", ".join("%r %r" % p for p in s) for s in suites]
    return "POLYGON (%s)" % ", ".join(ecrit) if forme == "Polygon" else "%s %s" % (forme.upper(), ecrit[0])

def adresse_ancienne(racine):
    """La version 0.x dont les objets portent l'adresse, ou None. Leurs balises prennent alors l'adresse d'aujourd'hui.
    Un mélange d'adresses n'est pas touché : il sera refusé. L'adresse citée dans un commentaire ou un texte ne compte pas."""
    elements, adresses, pile = [], set(), [racine]
    while pile:
        e = pile.pop(); pile.extend(e.enfants)
        if e.tag.startswith("{" + gv.ADRESSE): elements.append(e); adresses.add(e.tag[1:e.tag.index("}")])
    version = next((a for a in gv.LISIBLES if adresses == {gv.ADRESSE + a}), None)
    if version:
        for e in elements: e.tag = ANC + e.tag.split("}", 1)[1]
    return version

def lire(entree, champs, listes, nouveautes=None, ignores=None, fichier=None):
    """Renvoie [(table, valeurs, wkt)] ou lève Erreurs. champs[table] = {nom: (type, obligatoire)} ; listes[liste] = codes.
    Fichier d'une version 1.x plus récente : ce qui est connu est lu, le reste est ignoré. nouveautes reçoit les phrases qui le disent,
    ignores les couples (identifiant, champ) : champ = None pour un objet entier ignoré (il n'est pas « absent » pour autant), le nom du champ
    pour une valeur ou un lien retiré d'un objet lu, "" pour un élément que cette version ne connaît pas.
    fichier : dictionnaire qui reçoit « version », celle qu'annonce le fichier lu."""
    try: brut = Path(entree).read_bytes()
    except OSError: raise Erreurs(["fichier introuvable ou illisible : %s" % entree])
    try: brut.decode("utf-8")
    except UnicodeDecodeError: raise Erreurs(["le fichier n'est pas écrit en UTF-8"])
    if b"\0" in brut: raise Erreurs(["le fichier n'est pas écrit en UTF-8"])
    try: racine = analyser(brut)    # un DOCTYPE ou une entité arrête l'analyse
    except expat.ExpatError as x: raise Erreurs(["XML illisible : %s" % x])
    if racine.tag != GML + "FeatureCollection": raise Erreurs(["ce fichier n'est pas une collection GML 3.2"])
    ancienne = adresse_ancienne(racine)    # fichier d'une version plus ancienne : même contenu, autre adresse
    ko, objets, table_de, contour_de, liens, entetes, pris = [], [], {}, {}, [], 0, {}
    recente = None if ancienne else version_recente(racine)
    if not ancienne: ko += structure(racine, bool(recente))    # les versions 0.x n'ont pas de schéma : on les lit comme avant
    perdus, sautes = {}, {}    # phrase -> nombre de fois ; identifiant GML -> table des objets ignorés
    def perdu(phrase, ident, champ=None):
        perdus[phrase] = perdus.get(phrase, 0) + 1
        if ignores is not None: ignores.append((ident, champ))
    for m in [x for x in racine if x.tag in (GML + "featureMember", GML + "featureMembers")]:
        for o in m:
            nom = o.tag.split("}")[-1]
            if not o.tag.startswith(ANC): ko.append("%s : objet qui n'appartient pas à Flash-ANC %s" % (nom, gv.VERSION)); continue
            if nom == "Metadonnees":
                v = getattr(o.find(ANC + "VersionModele"), "text", None); v = v and v.strip(BLANCS); entetes += 1
                if fichier is not None: fichier["version"] = v
                if v not in ([recente or ancienne] if recente or ancienne else gv.versions()):
                    plus = v and re.fullmatch(r"([0-9]{1,4})\.[0-9]{1,4}", v) and int(v.split(".")[0]) > int(gv.VERSION.split(".")[0])
                    ko.append("fichier de la version %s de Flash-ANC, que ces outils ne savent pas lire : mettez-les à jour" % v if plus else "version du modèle : %s, au lieu de %s" % (v, ancienne or gv.VERSION))
                s = getattr(o.find(ANC + "SRS"), "text", None)
                if s and s.strip(BLANCS) and not re.search(r"(^|[:/])2154$", s.strip(BLANCS)): ko.append("les métadonnées annoncent la projection %s au lieu de EPSG:2154" % s.strip(BLANCS))
                continue
            if nom not in TABLE:
                if recente:
                    g = o.get(GML + "id", ""); sautes[g] = None; perdu("objet d'une classe inconnue « %s » ignoré" % nom, g[2:] if re.match("id.", g) else g)
                    for e in o.findall(ANC + "geometriesupplementaire"): sautes[e.get(XLINK + "href", "")[1:]] = "anc_contour"
                else: ko.append("%s : classe inconnue" % nom)
                continue
            table, i = TABLE[nom], o.get(GML + "id", ""); ou = "%s %s" % (nom, i or "sans identifiant"); vals, wkt, info, illisibles = {}, None, champs[table], set()
            if not i: ko.append(ou)
            elif i in table_de: ko.append("%s : identifiant en double" % ou)
            table_de[i] = table; vals["id"] = i[2:] if re.match("id.", i) else i
            if i:    # « A12 » et « idA12 » donnent le même identifiant une fois « id » retiré
                if pris.get(vals["id"], i) != i: ko.append("deux objets ont le même identifiant : « %s » et « %s »" % (pris[vals["id"]], i))
                pris[vals["id"]] = i
            for e in o:
                n = e.tag.split("}")[-1]
                if e.tag.startswith(GML) and n in DE_GML: continue
                if n in ("geometriesupplementaire", *LIEN):
                    h = e.get(XLINK + "href", "")
                    if not h.startswith("#"): ko.append("%s : lien %s incorrect" % (ou, n)); continue
                    liens.append((ou, n, h[1:], table))
                    if n == "geometriesupplementaire":
                        if h[1:] in contour_de: ko.append("%s : contour déjà pris par un autre ouvrage" % ou)
                        contour_de[h[1:]] = vals["id"]
                    elif LIEN[n] in vals: ko.append("%s : lien %s en double" % (ou, n))
                    elif LIEN[n] in info: vals[LIEN[n]] = h[3:] if re.match("#id.", h) else h[1:]
                    elif recente: perdu("lien inconnu « %s » ignoré" % n, vals["id"], "")
                    else: ko.append("%s : lien %s non prévu" % (ou, n))
                    continue
                if n in ("Geometrie", "Surface2D"):
                    if wkt: ko.append("%s : deux géométries" % ou); continue
                    try: wkt = geometrie(e, table)
                    except (ValueError, AttributeError) as x: ko.append("%s : %s" % (ou, x))
                    continue
                c, u = CHAMP.get(n, (None, None))
                if c not in info:
                    if recente: perdu("champ inconnu « %s » ignoré" % n, vals["id"], "")
                    else: ko.append("%s : élément %s non prévu" % (ou, n))
                    continue
                if c in vals: ko.append("%s : élément %s en double" % (ou, n)); continue
                if len(e): ko.append("%s : élément %s mal formé" % (ou, n)); continue
                # un texte libre perd tous ses blancs de bord ; un code, une date ou un nombre, seulement ceux de XML, comme le schéma
                libre = info[c][0] is str and c != "insee_commune" and c not in gv.DATES and not listes.get(gv.liste_du_champ(table, c))
                t = (e.text or "").strip() if libre else (e.text or "").strip(BLANCS)
                if gv.vide(t):    # un texte libre vide vaut « absent », comme pour le schéma ; un code, une date ou un nombre vide reste une erreur
                    if info[c] == (str, False) and c not in ("organisme", "insee_commune") and c not in gv.DATES and not listes.get(gv.liste_du_champ(table, c)): continue
                    ko.append("%s : élément %s vide" % (ou, n)); continue
                if u and e.get("uom") != u: ko.append("%s : %s en « %s », unité attendue « %s »" % (ou, n, e.get("uom"), u)); continue
                try: vals[c] = t if info[c][0] is str else gv.nombre(info[c][0], t, mesure=bool(u))
                except ValueError: illisibles.add(c); ko.append("%s : %s doit être un nombre%s (%s)" % (ou, n, " entier" if info[c][0] is int else "", t))
            if wkt is None and not any(ou in k for k in ko): ko.append("%s : pas de géométrie" % ou)
            objets.append((table, vals, wkt, i, ou, illisibles))
    if recente:    # les codes inconnus, avant les liens : un objet ignoré emporte son contour et les liens qui y mènent
        gardes = []
        for objet in objets:
            table, vals, _w, i, ou, illisibles = objet
            inconnus = [c for c, motif in gv.fautes(table, vals, champs[table], listes) if motif == "code" and c not in illisibles]
            if table != "anc_filiere" and any(champs[table][c][1] for c in inconnus):
                c = next(c for c in inconnus if champs[table][c][1])
                sautes[i] = table; perdu("%s inconnu « %s » : objet ignoré" % (gv.ELEMENTS[c][0], vals[c]), vals["id"]); continue
            for c in inconnus:
                if not champs[table][c][1]: perdu("valeur inconnue « %s » ignorée dans %s" % (vals[c], gv.ELEMENTS[c][0]), vals["id"], c); del vals[c]
            gardes.append(objet)
        for _ou, n, cible, _source in liens:    # le contour d'un objet ignoré
            if n == "geometriesupplementaire" and contour_de.get(cible) in {v["id"] for _t, v, _w, i, _o, _x in objets if i in sautes}: sautes[cible] = "anc_contour"
        objets = [o for o in gardes if o[3] not in sautes]
        de = {o[4]: o[1] for o in objets}
        for ou, n, cible, _source in liens:
            if cible in sautes and ou in de and n in LIEN and de[ou].pop(LIEN[n], None) and ignores is not None:
                ignores.append((de[ou]["id"], LIEN[n]))    # le lien d'ici doit rester
        liens = [x for x in liens if x[0] in de and x[2] not in sautes]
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
            elif motif == "entier": ko.append("%s : %s doit être un nombre entier (%s)" % (ou, n, vals[c]))
            elif motif == "nombre": ko.append("%s : %s, valeur %s impossible (%s)" % (ou, n, vals[c], gv.limites(c)))
            elif motif == "id": ko.append("%s : identifiant incorrect, seulement des lettres sans accent, des chiffres, « - », « _ » et « . »" % ou)
            else: ko.append("%s : %s n'est pas un code INSEE de 5 caractères, comme 03066 ou 2A004 (%s)" % (ou, n, vals[c]))
    if objets and entetes != 1: ko.append("il faut un bloc Metadonnees, et un seul (%d dans ce fichier)" % entetes)
    if not objets: ko.append("aucune donnée Flash-ANC dans ce fichier")
    if ko: raise Erreurs(ko)
    if recente and nouveautes is not None:
        nouveautes.append("fichier de la version %s de Flash-ANC, plus récente que ces outils : ce qui est inconnu est ignoré, et manquera si vous renvoyez la filière" % recente)
        nouveautes += ["%s%s" % (p, " (%d fois)" % n if n > 1 else "") for p, n in perdus.items()]
    return [(t, v, w) for t, v, w, _i, _o, _x in objets]

def permettre_vides(couche):
    """Fichier 0.1 ou 0.2 : on ne sait pas qui a dessiné ni quand. Les deux champs restent vides, à remplir ensuite ; rien n'est inventé."""
    from osgeo import ogr
    d = couche.GetLayerDefn()
    for c in gv.SIGNATURE:
        n = d.GetFieldIndex(c)
        if n >= 0 and not d.GetFieldDefn(n).IsNullable():
            f = ogr.FieldDefn(c, d.GetFieldDefn(n).GetType()); f.SetNullable(True); couche.AlterFieldDefn(n, f, ogr.ALTER_NULLABLE_FLAG)

def convertir(entree, sortie, modele=MODELE, avis=None, nouveautes=None, ignores=None, fichier=None):
    """avis : liste à remplir avec les avertissements. nouveautes, ignores, fichier : voir lire."""
    from osgeo import gdal, ogr
    ogr.UseExceptions(); sortie = Path(sortie)
    if sortie.exists(): raise Erreurs(["%s existe déjà : choisissez un autre nom" % sortie])
    if not sortie.parent.is_dir(): raise Erreurs(["le dossier de sortie n'existe pas : %s" % sortie.parent])
    neuf = []
    objets = lire(entree, *gv.modele_lu(modele), nouveautes=neuf, ignores=ignores, fichier=fichier)
    if nouveautes is not None: nouveautes += neuf
    tmp = sortie.with_name("%s_%s_en_cours.gpkg" % (sortie.stem, uuid.uuid4().hex[:12]))    # ce nom est neuf : il ne recouvre rien
    try: shutil.copyfile(modele, tmp)
    except OSError as x: raise Erreurs(["impossible d'écrire %s : %s" % (sortie, x.strerror)])
    try:
        ds = gdal.OpenEx(str(tmp), gdal.OF_VECTOR | gdal.OF_UPDATE)
        if any(t == "anc_filiere" and not all(v.get(c) for c in gv.SIGNATURE) for t, v, _w in objets): permettre_vides(ds.GetLayerByName("anc_filiere"))
        ds.StartTransaction()
        for table, vals, wkt in objets:
            c = ds.GetLayerByName(table); f = ogr.Feature(c.GetLayerDefn()); f.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
            for k, v in vals.items(): f.SetField(k, v)
            c.CreateFeature(f)
        ds.CommitTransaction(); c = f = ds = None; os.rename(tmp, sortie)
        if avis is not None: avis += neuf + gv.avertissements([(t, v["id"], v, ogr.CreateGeometryFromWkt(w)) for t, v, w in objets])
    finally:
        c = f = ds = None
        if tmp.exists(): tmp.unlink()
    return len(objets)

if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    avis = []
    try:
        print("%d objets écrits dans %s" % (convertir(*sys.argv[1:3], avis=avis), sys.argv[2]))
        if avis: print("À vérifier, %d avertissement(s) :" % len(avis)); print("\n".join(" - " + a for a in avis))
    except Erreurs as x: print("Conversion refusée, %d erreur(s) :" % len(x.args[0])); print("\n".join(" - " + k for k in x.args[0])); sys.exit(1)
