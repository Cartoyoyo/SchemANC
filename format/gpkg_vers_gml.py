# -*- coding: utf-8 -*-
"""Convertit un GeoPackage Flash-ANC en GML d'échange Flash-ANC (structure inspirée de StaR-Elec).

Usage, avec le Python de QGIS :  python-qgis-ltr.bat gpkg_vers_gml.py entree.gpkg sortie.gml [producteur]
Le GeoPackage est lu sans être modifié. La conversion refuse tout ce que la lecture du GML refuserait : toutes les erreurs sont affichées et aucun fichier n'est écrit.
Elle avertit, sans refuser, de ce qui paraît faux et de ce qui ne sera pas transmis.
"""
import datetime, html, math, re, sys
from pathlib import Path

VERSION = "1.0"
class Refus(Exception): """Export refusé : le message dit pourquoi."""
LISIBLES = ("0.3", "0.2", "0.1")   # versions plus anciennes que l'on sait encore lire ; la 1.0 ajoute des métiers à la 0.3 : la 0.2 ajoute anc_environnement, la 0.3 ajoute organisme et date_dessin, sur la filière et sur chaque objet
ADRESSE = "https://github.com/Cartoyoyo/Flash-ANC/gml/"
NS = ADRESSE + VERSION.split(".")[0] + ".0"    # une adresse par version majeure : les 1.x gardent .../gml/1.0

def versions():
    """Les versions lues en entier : de la première de la même majeure à celle des outils."""
    majeur, mineur = VERSION.split(".")
    return ["%s.%d" % (majeur, i) for i in range(int(mineur) + 1)]

XSD = "flash_anc.xsd"
# table du GeoPackage -> (classe GML, classe StaR-Elec dont elle s'inspire)
CLASSES = {"anc_filiere": ("Filiere", "ReseauUtilite"), "anc_regard": ("Regard", "Regard"), "anc_pretraitement": ("Pretraitement", "Conteneur"), "anc_traitement": ("Traitement", "Conteneur"),
 "anc_dispositif_agree": ("DispositifAgree", "Conteneur et Materiel"), "anc_evacuation": ("Evacuation", "Conteneur ou NoeudReseau"), "anc_ventilation": ("Ventilation", "NoeudReseau"), "anc_environnement": ("Environnement", "aucune"),
 "anc_canalisation": ("Canalisation", "Cheminement"), "anc_contour": ("GeometrieSupplementaire", "GeometrieSupplementaire")}
# champ -> (élément GML, unité ou None)
ELEMENTS = {"numero": ("Numero", None), "nature_plan": ("NaturePlan", None), "dessine_par": ("DessinePar", None), "organisme": ("Organisme", None), "date_dessin": ("DateDessin", None), "insee_commune": ("CodeInsee", None), "capacite_eh": ("CapaciteEH", None), "type": ("Type", None),
 "constat": ("Constat", None), "etat_service": ("Statut", None), "type_reseau": ("TypeReseau", None), "sens": ("Sens", None), "materiau": ("Materiau", None), "diametre_mm": ("Diametre", "mm"),
 "mode_circulation": ("ModeCirculation", None), "fil_eau_amont": ("FilEauAmont", "m"), "fil_eau_aval": ("FilEauAval", "m"), "volume_m3": ("Volume", "m3"), "annee_pose": ("AnneePose", None),
 "surface_m2": ("Superficie", "m2"), "longueur_m": ("Longueur", "m"), "largeur_m": ("Largeur", "m"), "nb_tranchees": ("NombreTranchees", None), "tranchee_long_m": ("LongueurTranchee", "m"),
 "tranchee_larg_m": ("LargeurTranchee", "m"), "fabricant": ("Fabricant", None), "modele": ("Modele", None), "num_agrement": ("NumeroAgrement", None), "milieu": ("Milieu", None), "eau_consommation": ("EauConsommation", None),
 "rotation": ("Rotation", "deg"), "taille_m": ("Taille", "m"), "precision_xy": ("PrecisionXY", None), "precision_z": ("PrecisionZ", None), "commentaire": ("Commentaire", None)}
# « Superficie » et pas « Surface » : GDAL et QGIS prennent une balise Surface pour une géométrie et perdent la valeur
RECENTES = {"anc_environnement"}   # ajoutée le 27/12/2026 : un GeoPackage fait avant ne l'a pas, on le lit quand même
SANS_SIGNATURE = ("0.2", "0.1")   # versions qui ne demandaient pas qui a dessiné
SIGNATURE = ("organisme", "date_dessin")   # obligatoires sur la filière depuis la 0.3 : qui a dessiné, et quand
DATES = {"date_dessin"}   # écrites AAAA-MM-JJ
NON_ECHANGES = {"idu"}   # la parcelle reste dans le GeoPackage : elle permet de retrouver le propriétaire (décision du 27/12/2026)
# ce que chaque version a apporté : un fichier plus ancien ne le connaît pas, et son absence n'est pas une suppression
APPORTS = {"0.2": ({"anc_environnement"}, ()), "0.3": (set(), SIGNATURE)}

def apports_apres(version):
    """(tables, champs) apparus après cette version."""
    rang = lambda v: tuple(int(x) for x in v.split("."))
    apres = [a for v, a in APPORTS.items() if version and rang(v) > rang(version)]
    return {t for tables, _c in apres for t in tables}, {c for _t, champs in apres for c in champs}

LIENS = {"id_filiere": "filiere", "id_debut": "ouvragedebut", "id_fin": "ouvragefin"}   # liens internes : xlink:href="#..."
ordre = lambda champs: [c for c in LIENS if c in champs] + [c for c in ELEMENTS if c in champs]

# ------------------------------------------------------------------ règles communes à l'export et à la lecture (gml_vers_gpkg les importe d'ici)
INSEE = re.compile(r"[0-9]{5}|2[AB][0-9]{3}")   # 03066, 2A004 ; 00000 reste accepté pour les exemples fictifs
LISTE_DU_CHAMP = {"precision_xy": "precision", "precision_z": "precision"}

IDENTIFIANT = re.compile(r"[0-9A-Za-z_.-]+")   # le reste (espace, accolade, accent…) est impossible ou risqué dans un identifiant XML
ENTIER, REEL = re.compile(r"[+-]?[0-9]+"), re.compile(r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?")
ENTIER_MESURE = re.compile(r"[+-]?[0-9]+(\.0*)?")   # un diamètre peut s'écrire « 110 » ou « 110.0 »
JOUR = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})(Z|[+-](0[0-9]|1[0-3]):[0-5][0-9]|[+-]14:00)?")   # date d'un fichier : fuseau permis
MAX = 10 ** 9
BORNES = {"annee_pose": (1800, 2100), "rotation": (-MAX, MAX), "fil_eau_amont": (-1000, 5000), "fil_eau_aval": (-1000, 5000)}   # les autres nombres : de 0 à MAX
LAMBERT93 = (0, 6000000, 1300000, 7200000)   # la France métropolitaine, largement : des degrés ou une autre projection n'y tombent jamais

def nombre(genre, texte, mesure=False):
    """Le nombre écrit dans un fichier d'échange. ValueError pour « nan », « inf », « 1_000 », « 3,5 » ou des chiffres non latins.
    mesure : entier avec une unité (diamètre), que le schéma XSD laisse écrire « 110.0 »."""
    if mesure and genre is int and ENTIER_MESURE.fullmatch(texte): return int(texte.split(".")[0])
    if not (ENTIER if genre is int else REEL).fullmatch(texte): raise ValueError(texte)
    v = genre(texte)
    if not math.isfinite(v): raise ValueError(texte)
    return v

def texte(v):
    """Texte à transmettre : sans espace au début ni à la fin, avec une seule sorte de retour à la ligne."""
    return str(v).replace("\r\n", "\n").replace("\r", "\n").strip()

def liste_du_champ(table, champ):
    """Nom de la liste de valeurs d'un champ. Une conduite et une fosse n'ont pas les mêmes matériaux."""
    if champ == "type": return table + ".type"
    if (table, champ) == ("anc_canalisation", "materiau"): return "materiau_conduite"
    return LISTE_DU_CHAMP.get(champ, champ)

GEOMETRIES = {"anc_canalisation": ("LINESTRING", 2), "anc_contour": ("POLYGON", 4)}   # les autres tables : un point
PAS_UN_OUVRAGE = ("anc_filiere", "anc_contour", "anc_canalisation")
INTERDITS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")   # impossibles dans un fichier XML
NOMS = {"anc_filiere": "filière", "anc_regard": "regard", "anc_pretraitement": "prétraitement", "anc_traitement": "traitement", "anc_dispositif_agree": "dispositif agréé", "anc_evacuation": "évacuation",
 "anc_ventilation": "ventilation", "anc_environnement": "environnement", "anc_canalisation": "conduite", "anc_contour": "contour"}

def modele_lu(modele=None):
    """(champs, listes) du GeoPackage modèle : champs[table] = {nom: (type, obligatoire)} ; listes[liste] = codes. Cherché à côté des outils."""
    from osgeo import gdal, ogr
    if modele is None:
        ici = Path(__file__).resolve().parent
        # dans le dépôt : modeles/ ; copié à côté des outils (comme dans SchémANC) : même dossier
        modele = next((p for p in (ici.parent.parent / "modeles" / "flash_anc_modele.gpkg", ici / "flash_anc_modele.gpkg") if p.exists()), None)
        if not modele: raise Refus("modèle flash_anc_modele.gpkg introuvable")
    ds = gdal.OpenEx(str(modele), gdal.OF_VECTOR | gdal.OF_READONLY); genre = {ogr.OFTInteger: int, ogr.OFTReal: float}; champs, listes = {}, {}
    for table in CLASSES:
        d = ds.GetLayerByName(table).GetLayerDefn(); champs[table] = {f.GetName(): (genre.get(f.GetType(), str), not f.IsNullable()) for f in (d.GetFieldDefn(k) for k in range(d.GetFieldCount()))}
    for f in ds.GetLayerByName("anc_liste_valeurs"): listes.setdefault(f["liste"], set()).add(f["code"])
    return champs, listes

def vide(v):
    return v is None or not str(v).strip()

def version_gpkg(ds):
    """La version de Flash-ANC inscrite dans le GeoPackage (table anc_metadonnees) ; None pour un fichier d'avant la livraison 1.01."""
    couche = ds.GetLayerByName("anc_metadonnees")
    if couche is None or couche.GetLayerDefn().GetFieldIndex("cle") < 0 or couche.GetLayerDefn().GetFieldIndex("valeur") < 0: return None
    couche.ResetReading()
    for f in couche:
        if f["cle"] == "version_modele": return f["valeur"]

def plus_recente(version):
    """True pour une version 1.x plus récente que ces outils. Une version majeure plus récente est refusée."""
    m = re.fullmatch(r"([0-9]{1,4})\.([0-9]{1,4})", str(version or "").strip())
    if not m: return False
    lue, ici = tuple(int(x) for x in m.groups()), tuple(int(x) for x in VERSION.split("."))
    if lue[0] > ici[0]: raise Refus("fichier de la version %s de Flash-ANC, que ces outils ne savent pas lire : mettez-les à jour" % version)
    return lue > ici

def ignorer_inconnu(objets, champs, listes):
    """Fichier d'une version 1.x plus récente : un code inconnu est ignoré, pas refusé. objets = [(table, identifiant, valeurs)], vidées sur place.
    Renvoie (ignores, phrases) ; ignores = [(identifiant, champ)], champ None pour un objet à ne pas lire. Un code obligatoire de la filière
    (nature_plan) reste tel quel, et sera refusé : sa liste est figée jusqu'à la 2.0."""
    ignores, phrases, partis = [], [], set()
    for table, i, v in objets:
        for c, (_genre, obligatoire) in champs[table].items():
            codes = listes.get(liste_du_champ(table, c))
            if not codes or vide(v.get(c)) or str(v[c]) in codes: continue
            if not obligatoire: phrases.append("%s : valeur inconnue « %s » ignorée dans %s" % (NOMS[table], v[c], c)); ignores.append((i, c)); v[c] = None
            elif table != "anc_filiere": phrases.append("%s : type inconnu « %s », objet ignoré" % (NOMS[table], v[c])); partis.add(i)
    partis |= {i for t, i, v in objets if t == "anc_contour" and str(v.get("id_ouvrage") or "") in partis}
    for table, i, v in objets:
        for c in ("id_debut", "id_fin"):
            if str(v.get(c) or "") in partis: ignores.append((i, c)); v[c] = None
    return ignores + [(i, None) for i in partis], phrases

def fautes(table, vals, champs, listes, ancienne=False):
    """[(champ, motif)] : « manque », « code », « date », « insee », « entier », « nombre » (hors limites) ou « id ». champs = ceux de la table ; ancienne : fichier 0.1 ou 0.2."""
    res = []
    for c, (genre, obligatoire) in champs.items():
        v = vals.get(c)
        if vide(v):
            if obligatoire and not (ancienne and table == "anc_filiere" and c in SIGNATURE): res.append((c, "manque"))
            continue
        if c in NON_ECHANGES: continue
        codes = listes.get(liste_du_champ(table, c))
        if codes and ancienne and c == "materiau": codes = codes | listes["materiau"]   # avant la 0.3, une seule liste de matériaux
        if codes and str(v) not in codes: res.append((c, "code"))
        elif c in DATES:
            try: jour(str(v))
            except ValueError: res.append((c, "date"))
        elif c == "insee_commune" and not ancienne and not INSEE.fullmatch(str(v)): res.append((c, "insee"))
        elif c == "id" and not IDENTIFIANT.fullmatch(str(v)): res.append((c, "id"))
        elif genre is int and isinstance(v, float) and not v.is_integer(): res.append((c, "entier"))    # une base peut garder 110,5 dans une colonne entière
        elif genre in (int, float) and not (isinstance(v, (int, float)) and BORNES.get(c, (0, MAX))[0] <= v <= BORNES.get(c, (0, MAX))[1]): res.append((c, "nombre"))
    return res

def lien_faux(champ, cible):
    """None si le lien convient ; « absent » ou « type ». champ : id_filiere, id_debut, id_fin ou id_ouvrage ; cible : table de l'objet désigné."""
    if cible is None: return "absent"
    mauvais = cible != "anc_filiere" if champ == "id_filiere" else cible in ("anc_filiere", "anc_contour") if champ == "id_ouvrage" else cible in PAS_UN_OUVRAGE
    return "type" if mauvais else None

def limites(champ):
    return "de %d à %d" % BORNES[champ] if champ in BORNES else "0 ou plus"

def faute_points(table, suites):
    """Ce qui ne va pas dans une position, ou None. suites : les points, anneau par anneau pour un contour."""
    forme, mini = GEOMETRIES.get(table, ("POINT", 1))
    for pts in suites or [[]]:
        if len(pts) < mini or forme == "POINT" and len(pts) != 1 or not all(math.isfinite(x) for p in pts for x in p[:2]): return "géométrie incomplète"
        if forme == "POLYGON" and tuple(pts[0][:2]) != tuple(pts[-1][:2]): return "contour non fermé"
        if not all(LAMBERT93[0] <= p[0] <= LAMBERT93[2] and LAMBERT93[1] <= p[1] <= LAMBERT93[3] for p in pts): return "position hors de France métropolitaine : les coordonnées ne sont pas en Lambert 93"

def faute_geometrie(table, g):
    """Ce qui empêche d'écrire la position, ou None."""
    forme = GEOMETRIES.get(table, ("POINT", 1))[0]
    if g is None or g.IsEmpty(): return "pas de position (géométrie vide)"
    if g.GetGeometryName() != forme: return "géométrie %s au lieu de %s" % (g.GetGeometryName(), forme)
    return faute_points(table, [p.GetPoints() or [] for p in ([g.GetGeometryRef(k) for k in range(g.GetGeometryCount())] if forme == "POLYGON" else [g])])

def jour(v):
    """La date telle quelle si elle est écrite AAAA-MM-JJ et qu'elle existe ; ValueError sinon."""
    if len(v) != 10 or datetime.date.fromisoformat(v).isoformat() != v: raise ValueError(v)
    return v

def geometrie(g, gid):
    pts = lambda x: " ".join("%s %s" % (repr(round(p[0], 3)), repr(round(p[1], 3))) for p in x.GetPoints()); a = 'srsName="EPSG:2154" srsDimension="2" gml:id="%s"' % gid; n = g.GetGeometryName()
    if n == "POINT": return "<gml:Point %s><gml:pos>%s</gml:pos></gml:Point>" % (a, pts(g))
    if n == "LINESTRING": return "<gml:LineString %s><gml:posList>%s</gml:posList></gml:LineString>" % (a, pts(g))
    if n == "POLYGON":
        an = ["<gml:LinearRing><gml:posList>%s</gml:posList></gml:LinearRing>" % pts(g.GetGeometryRef(i)) for i in range(g.GetGeometryCount())]
        return "<gml:Polygon %s><gml:exterior>%s</gml:exterior>%s</gml:Polygon>" % (a, an[0], "".join("<gml:interior>%s</gml:interior>" % x for x in an[1:]))
    raise ValueError("géométrie non prévue : " + n)

def controler(objets, champs, listes):
    """Toutes les erreurs qui feraient refuser le GML, en phrases simples. objets = [(table, identifiant, valeurs, géométrie, projection)]."""
    tables, numeros, filiere_de, ko = {}, {}, {}, []
    for table, i, v, _g, _p in objets:
        if i in tables: ko.append("identifiant en double : %s" % i)
        tables[i] = table
        if table == "anc_filiere": numeros[i] = str(v.get("numero") or "").strip() or "sans numéro (%s)" % i[:8]; filiere_de[i] = i
        elif table != "anc_contour": filiere_de[i] = str(v.get("id_filiere") or "")
    if not objets: ko.append("aucune filière ni ouvrage à exporter")
    ko += ["identifiants « %s » et « %s.geom » : le second est réservé à la géométrie du premier" % (i, i) for i in tables if i + ".geom" in tables]
    anciens, signer = False, False
    for table, i, v, g, projection in objets:
        f = filiere_de.get(str(v.get("id_ouvrage") or "") if table == "anc_contour" else i)
        ou = "filière %s" % numeros.get(f, "inconnue") + ("" if table == "anc_filiere" else ", %s%s (%s)" % (NOMS[table], " " + str(v["type"]) if v.get("type") else "", i[:8] or "sans identifiant"))
        sans_colonnes = table == "anc_filiere" and any(c not in v for c in SIGNATURE)
        anciens |= sans_colonnes
        for c, motif in fautes(table, v, champs[table], listes):
            if sans_colonnes and c in SIGNATURE: continue
            signer |= motif == "manque" and c in SIGNATURE
            ko.append("%s : %s" % (ou, {"manque": "%s manque" % c, "code": "%s : « %s » n'est pas dans la liste" % (c, v.get(c)), "date": "%s n'est pas une date écrite AAAA-MM-JJ (%s)" % (c, v.get(c)),
                "insee": "%s : « %s » n'est pas un code INSEE de 5 caractères (comme 03066 ou 2A004)" % (c, v.get(c)),
                "entier": "%s : %s doit être un nombre entier" % (c, v.get(c)), "nombre": "%s : %s est impossible (%s)" % (c, v.get(c), limites(c)), "id": "identifiant « %s » : seulement des lettres sans accent, des chiffres, « - », « _ » et « . »" % v.get(c)}[motif]))
        for c in ("id_filiere", "id_debut", "id_fin", "id_ouvrage"):
            if c not in champs[table] or vide(v.get(c)): continue
            motif = lien_faux(c, tables.get(str(v[c])))
            if motif: ko.append("%s : %s désigne un objet %s" % (ou, c, "absent du fichier" if motif == "absent" else "du mauvais type (%s)" % NOMS[tables[str(v[c])]]))
        ko += ["%s : %s contient un caractère interdit" % (ou, c) for c in champs[table] if isinstance(v.get(c), str) and INTERDITS.search(v[c])]
        x = faute_geometrie(table, g)
        if x: ko.append("%s : %s" % (ou, x))
        elif projection != "2154": ko.append("%s : la couche n'est pas en Lambert 93 (EPSG:2154)" % ou)
    if anciens: ko.insert(0, "ce GeoPackage date d'avant Flash-ANC 0.3 : la table anc_filiere n'a pas les champs organisme et date_dessin. Dans QGIS, ajoutez-lui ces deux champs texte, remplissez-les (date écrite AAAA-MM-JJ), puis relancez.")
    if signer: ko.append("à faire : dans QGIS, ouvrez la table anc_filiere et remplissez organisme et date_dessin, puis relancez.")
    return ko

def avertissements(objets):
    """Ce qui paraît faux sans empêcher l'échange. objets = [(table, identifiant, valeurs, géométrie)] ; renvoie des phrases, sans valeur saisie."""
    tables = {i: t for t, i, _v, _g in objets}
    filieres = {i: (i if t == "anc_filiere" else str(v.get("id_filiere") or "")) for t, i, v, _g in objets}
    res, demain = [], datetime.date.today() + datetime.timedelta(days=1)    # un jour de marge : l'expéditeur peut être en avance
    for table, i, v, g in objets:
        ou = "%s %s" % (NOMS[table], i[:8])
        if table == "anc_canalisation":
            debut, fin = str(v.get("id_debut") or ""), str(v.get("id_fin") or "")
            res += ["%s : relie un objet d'une autre filière (%s)" % (ou, NOMS[tables[c]]) for c in (debut, fin) if c in tables and filieres[c] != filieres[i]]
            if debut and debut == fin: res.append("%s : part du même objet qu'elle rejoint" % ou)
            if g is not None and len({p[:2] for p in g.GetPoints() or []}) < 2: res.append("%s : longueur nulle" % ou)
        if table == "anc_contour" and g is not None and not g.IsValid(): res.append("%s : le contour se croise ou un trou en sort" % ou)
        try:
            if datetime.date.fromisoformat(str(v.get("date_dessin") or "")) > demain: res.append("%s : la date du dessin est dans le futur" % ou)
        except ValueError: pass
    return res

def non_transmis(ds, champs):
    """Colonnes et tables ajoutées au GeoPackage, qui contiennent quelque chose : le GML ne les transmet pas."""
    res = []
    for k in range(ds.GetLayerCount()):
        couche = ds.GetLayer(k); nom = couche.GetName()
        if nom in ("anc_metadonnees", "anc_liste_valeurs", "layer_styles") or nom.startswith(("gpkg_", "qgis_", "rtree_")): continue
        if nom not in champs:
            if couche.GetFeatureCount(): res.append("table « %s » : elle n'est pas transmise" % nom)
            continue
        d = couche.GetLayerDefn()
        en_plus = [n for n in (d.GetFieldDefn(j).GetName() for j in range(d.GetFieldCount())) if n not in champs[nom]]
        if en_plus:
            couche.ResetReading(); lignes = [f.items() for f in couche]
            res += ["%s : la colonne « %s » n'est pas transmise" % (nom, n) for n in en_plus if any(not vide(v.get(n)) for v in lignes)]
            couche.ResetReading()
    return res

def convertir(entree, sortie, producteur=None, date=None, modele=None, avis=None):
    """avis : liste à remplir avec les avertissements."""
    from osgeo import gdal, ogr
    ogr.UseExceptions()
    if producteur and INTERDITS.search(producteur): raise Refus("le nom du producteur contient un caractère interdit : rien n'a été écrit")
    if not Path(entree).is_file(): raise Refus("fichier introuvable : %s" % entree)
    if not Path(sortie).parent.is_dir(): raise Refus("le dossier de sortie n'existe pas : %s" % Path(sortie).parent)
    champs, listes = modele_lu(modele)
    try: ds = gdal.OpenEx(str(entree), gdal.OF_VECTOR | gdal.OF_READONLY)
    except RuntimeError: ds = None
    if ds is None: raise Refus("ce fichier n'est pas un GeoPackage, ou il est abîmé : %s" % entree)
    recente = plus_recente(version_gpkg(ds))
    objets, classes, contours, retires = [], [], {}, 0
    nid = lambda v: "id" + v
    for table, (classe, _c) in CLASSES.items():
        couche = ds.GetLayerByName(table)
        if couche is None:
            if table not in RECENTES: raise Refus("ce fichier n'est pas un GeoPackage Flash-ANC : la table %s manque" % table)
            continue
        srs = couche.GetSpatialRef(); projection = srs.GetAuthorityCode(None) if srs else None
        for f in couche:
            v = f.items(); i = str(v.get("id") or ""); retires += sum(1 for c in NON_ECHANGES if v.get(c)); g = f.GetGeometryRef()
            objets.append((table, i, v, g.Clone() if g else None, projection)); classes.append(classe)
            if table == "anc_contour": contours.setdefault(v.get("id_ouvrage"), []).append(nid(i))
    if recente:
        ignores, phrases = ignorer_inconnu([o[:3] for o in objets], champs, listes)
        partis = {i for i, c in ignores if c is None}
        classes = [k for o, k in zip(objets, classes) if o[1] not in partis]; objets = [o for o in objets if o[1] not in partis]
        contours = {k: [j for j in l if j[2:] not in partis] for k, l in contours.items() if k not in partis}
        if avis is not None: avis += ["fichier d'une version plus récente que ces outils : ce qui est inconnu n'est pas transmis"] + phrases
    ko = controler(objets, champs, listes)
    if ko: raise Refus("export refusé, rien n'a été écrit :\n - " + "\n - ".join(ko))
    if avis is not None: avis += avertissements([o[:4] for o in objets]) + non_transmis(ds, champs)
    x = ['<?xml version="1.0" encoding="UTF-8"?>', '<gml:FeatureCollection xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:anc="%s" xsi:schemaLocation="%s %s" gml:id="Flash-ANC">' % (NS, NS, XSD)]
    def ajoute(classe, i, corps): x.append('<gml:featureMember>\n <anc:%s gml:id="%s">\n%s\n </anc:%s>\n</gml:featureMember>' % (classe, i, "\n".join("  " + c for c in corps), classe))
    ajoute("Metadonnees", "Metadonnees", ["<anc:DateCreation>%s</anc:DateCreation>" % (date or datetime.date.today().isoformat())] + (["<anc:Producteur>%s</anc:Producteur>" % html.escape(producteur, quote=False)] if producteur else []) + ["<anc:VersionModele>%s</anc:VersionModele>" % VERSION, "<anc:SRS>EPSG:2154</anc:SRS>"])
    liens = len(contours and [j for l in contours.values() for j in l])
    for (table, ident, v, g, _p), classe in zip(objets, classes):
        i, c, k = nid(ident), [], 0
        for champ in ordre([n for n in champs[table] if n in v]):   # seulement les champs du modèle : une colonne ajoutée par un logiciel ne sort jamais
            val = v[champ]
            if vide(val): continue
            if champ in LIENS: liens += 1; k += 1; c.append("<anc:%s xlink:href=\"%s\"/>" % (LIENS[champ], html.escape("#" + nid(str(val))))); continue
            if isinstance(val, float) and champs[table][champ][0] is int: val = int(val)    # « 5.0 » s'écrit « 5 »
            n, u = ELEMENTS[champ]; c.append("<anc:%s%s>%s</anc:%s>" % (n, ' uom="%s"' % u if u else "", html.escape(repr(val) if isinstance(val, float) else texte(val), quote=False), n))
        c[k:k] = ['<anc:geometriesupplementaire xlink:href="#%s"/>' % j for j in contours.get(ident, [])]
        nom = "Surface2D" if table == "anc_contour" else "Geometrie"
        c.append("<anc:%s>%s</anc:%s>" % (nom, geometrie(g, i + ".geom"), nom))
        ajoute(classe, i, c)
    Path(sortie).write_text("\n".join(x + ["</gml:FeatureCollection>", ""]), "utf-8"); return len(objets), liens, retires

if __name__ == "__main__":
    if len(sys.argv) not in (3, 4): sys.exit(__doc__)
    if Path(sys.argv[2]).exists(): sys.exit("%s existe déjà : choisissez un autre nom" % sys.argv[2])
    avis = []
    try: print("%d objets, %d liens, %d parcelle(s) non transmise(s)" % convertir(*sys.argv[1:4], avis=avis))
    except Refus as x: sys.exit(str(x))
    if avis: print("À vérifier, %d avertissement(s) :" % len(avis)); print("\n".join(" - " + a for a in avis))
