# -*- coding: utf-8 -*-
"""Fichier de travail et projet QGIS : création, contrôle, mise à niveau, couches, étiquettes, fonds de plan, système, communes."""
import functools
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

from qgis.core import (Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsExpression, QgsMarkerLineSymbolLayer,
                       QgsMarkerSymbol, QgsMessageLog, QgsNetworkAccessManager,
                       QgsPalLayerSettings, QgsPointXY, QgsProject, QgsProperty, QgsProviderRegistry, QgsRasterLayer, QgsSymbolLayer, QgsTextBufferSettings,
                       QgsTextFormat, QgsVectorLayer, QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtCore import QRectF, QTimer, QUrl
from qgis.PyQt.QtGui import QColor, QImage, QPainter
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtXml import QDomDocument

from .catalogue import AUTOUR, CONDUITE, CONTOUR, ETATS, FILIERE, MODELE, OUVRAGES, RECENTES, SIGNES, TABLES, types_de
from .magasin import ErreurMagasin

GROUPE, GROUPE_FOND = "SchémANC", "Fond de plan"
PROP, PROP_FOND = "schemanc/table", "schemanc/fond"
# de haut en bas dans la légende : le haut se dessine par-dessus
NOMS = [("anc_regard", "Regards"), ("anc_pretraitement", "Prétraitements"), ("anc_traitement", "Traitements"), ("anc_dispositif_agree", "Dispositifs agréés"),
        ("anc_evacuation", "Évacuations"), ("anc_ventilation", "Ventilations"), (CONDUITE, "Conduites"), (AUTOUR, "Autour"), (CONTOUR, "Contours"), (FILIERE, "Filières")]
ECHELLE_ETIQUETTES = 500
SANS_SENS = ("ventilation", "gaine_alimentation", "gaine_electrique")   # pas d'eau : pas de flèche
API_COMMUNES = "https://geo.api.gouv.fr/communes"
WMTS = "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=%s&STYLE=%s&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=%s"
# (clé, nom, couche IGN, style, format, zoom maximal, visible), de haut en bas
FONDS = [("cadastre", "Cadastre (IGN)", "CADASTRALPARCELS.PARCELLAIRE_EXPRESS", "PCI vecteur", "image/png", 19, True),
         ("photo", "Photo aérienne (IGN)", "ORTHOIMAGERY.ORTHOPHOTOS", "normal", "image/jpeg", 19, False),
         ("plan", "Plan IGN, de loin", "GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2", "normal", "image/png", 19, True)]
PLAN_DE_LOIN = 3000    # le Plan IGN s'efface à partir du 1/3000 : le cadastre prend le relais


class ErreurProjet(ErreurMagasin, OSError):
    """Message pour l'utilisateur. Aussi une OSError : l'appelant d'une écriture de fichier l'attrape."""


# ---------------------------------------------------------------- le fichier
def _base(chemin):
    """Connexion SQLite en lecture seule, qui ne laisse aucun fichier à côté. Pas de resolve() : un lecteur réseau doit garder sa lettre."""
    uri = Path(os.path.abspath(chemin)).as_uri()
    if not uri.startswith("file:///"):   # chemin UNC \\serveur\partage
        uri = "file:////" + uri[len("file://"):]
    # sans journal -wal le fichier est complet : « immutable » évite d'en créer un (le modèle est en mode WAL)
    fige = "" if os.path.exists(str(chemin) + "-wal") else "&immutable=1"
    return closing(sqlite3.connect(uri + "?mode=ro" + fige, uri=True, timeout=5))


def _champs(c, table):
    return {l[1] for l in c.execute('pragma table_info("%s")' % table)}


def _examiner(chemin):
    """(version "0.3", "0.2", "0.1" ou None, message ou None)."""
    faux = "Ce fichier n'est pas un GeoPackage Flash-ANC."
    if not os.path.isfile(chemin):
        return None, "Le fichier n'existe pas."
    try:
        with _base(MODELE) as m, _base(chemin) as c:
            presentes = {n for (n,) in c.execute("select table_name from gpkg_contents")}
            if FILIERE not in presentes:
                return None, faux
            for t in TABLES + ["anc_liste_valeurs"]:
                if t not in presentes:
                    if t == AUTOUR:
                        continue
                    return None, "%s Il manque la table %s." % (faux, t)
                manque = _champs(m, t) - _champs(c, t) - (set(RECENTES) if t in SIGNES else set())
                if manque:
                    return None, "%s Dans la table %s, il manque : %s." % (faux, t, ", ".join(sorted(manque)))
            complet = all(set(RECENTES) <= _champs(c, t) for t in SIGNES if t in presentes)      # sinon le magasin ajoute ces colonnes à l'ouverture
            if c.execute("select 1 from gpkg_geometry_columns where table_name like 'anc~_%' escape '~' and srs_id <> 2154").fetchone():
                return None, "Les couches de ce fichier ne sont pas en Lambert 93 (EPSG:2154)."
    except (sqlite3.Error, OSError, ValueError) as e:
        return None, "Le fichier est occupé par un autre logiciel. Réessayez." if "locked" in str(e) else faux
    if AUTOUR in presentes:
        return "0.3" if complet else "0.2", None
    return "0.1", "Ce fichier est en version 0.1. Il faut le mettre à niveau avant de l'ouvrir."


def niveau(chemin):
    """"0.3" (tables de la 0.3, inchangées en 1.0), "0.2", "0.1", ou None si ce n'est pas un fichier Flash-ANC lisible."""
    return _examiner(str(chemin))[0]


def controler_fichier(chemin):
    """None si le fichier peut être ouvert, sinon le message à afficher (un fichier 0.1 a un message)."""
    message = _examiner(str(chemin))[1]
    if message:
        return message
    from . import echange
    try:
        echange.plus_recent(chemin)
    except echange.ErreurEchange as e:    # version majeure plus récente
        return str(e)


def creer_fichier(chemin, ecraser=False):
    """Copie neuve du modèle. Lève ErreurProjet si le fichier existe et que ecraser est faux, ou s'il est impossible d'écrire."""
    chemin = str(chemin)
    if os.path.exists(chemin) and not ecraser:
        raise ErreurProjet("Ce fichier existe déjà.")
    temp = None
    try:
        fd, temp = tempfile.mkstemp(suffix=".gpkg", dir=os.path.dirname(os.path.abspath(chemin)))
        os.close(fd)
        shutil.copyfile(MODELE, temp)
        for reste in ("-wal", "-shm", "-journal"):   # un reste de l'ancien fichier abîmerait le nouveau
            if os.path.exists(chemin + reste):
                os.remove(chemin + reste)
        os.replace(temp, chemin)
    except OSError:
        raise ErreurProjet("Impossible de créer le fichier. Le dossier est protégé, ou le fichier est ouvert ailleurs.")
    finally:
        if temp and os.path.exists(temp):
            os.remove(temp)
    return chemin


def _copier_base(source, cible):
    """Copie SQLite en une fois (journal WAL compris). Abandonne si la cible reste verrouillée."""
    fin = time.monotonic() + 15

    def suivre(*_a):
        if time.monotonic() > fin:
            raise sqlite3.OperationalError("database is locked")

    with closing(sqlite3.connect(source, timeout=5)) as s, closing(sqlite3.connect(cible, timeout=5)) as d:
        s.backup(d, pages=200, progress=suivre, sleep=0.1)


def _ajouter_autour(fichier):
    """Ajoute à un fichier 0.1 la table anc_environnement, ses listes et son style, repris du modèle."""
    from osgeo import ogr
    copie = os.path.join(os.path.dirname(fichier), "modele.gpkg")
    shutil.copyfile(MODELE, copie)   # GDAL n'ouvre jamais le modèle du plugin : il est en mode WAL
    with ogr.ExceptionMgr(useExceptions=True):
        modele = ogr.Open(copie)
        source = modele.GetLayerByName(AUTOUR)
        ds = ogr.Open(fichier, 1)
        couche = ds.CreateLayer(AUTOUR, source.GetSpatialRef(), source.GetGeomType(), ["GEOMETRY_NAME=geom", "FID=fid"])
        definition = source.GetLayerDefn()
        for i in range(definition.GetFieldCount()):
            couche.CreateField(definition.GetFieldDefn(i))
        couche = source = definition = ds = modele = None
    with _base(MODELE) as m, closing(sqlite3.connect(fichier)) as c, c:
        connues = set(c.execute("select liste, code from anc_liste_valeurs"))
        lignes = [l for l in m.execute("select liste, code, libelle, classe_star_elec, code_septik, icone from anc_liste_valeurs order by fid") if l[:2] not in connues]
        c.executemany("insert into anc_liste_valeurs (liste, code, libelle, classe_star_elec, code_septik, icone) values (?, ?, ?, ?, ?, ?)", lignes)
        if c.execute("select 1 from sqlite_master where name = 'layer_styles'").fetchone():
            style = m.execute("select f_table_catalog, f_table_schema, f_table_name, f_geometry_column, styleName, styleQML, styleSLD, useAsDefault, description, owner, ui, update_time"
                              " from layer_styles where f_table_name = ?", (AUTOUR,)).fetchone()
            c.execute("insert into layer_styles (f_table_catalog, f_table_schema, f_table_name, f_geometry_column, styleName, styleQML, styleSLD, useAsDefault, description, owner, ui, update_time)"
                      " values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", style)


def mettre_a_niveau(chemin):
    """Ajoute à un fichier 0.1 la table des éléments autour. Renvoie le chemin de la sauvegarde, ou None si rien à faire. Le fichier change en entier ou pas du tout."""
    chemin = str(chemin)
    version, message = _examiner(chemin)
    if version is None:
        raise ErreurProjet(message)
    if version != "0.1":
        return None
    racine, ext = os.path.splitext(chemin)
    sauvegarde, n = "%s_sauvegarde_0.1%s" % (racine, ext), 1
    while os.path.exists(sauvegarde):
        n += 1
        sauvegarde = "%s_sauvegarde_0.1 (%d)%s" % (racine, n, ext)
    complete = False
    try:
        _copier_base(chemin, sauvegarde)
        complete = True
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            essai = os.path.join(d, "niveau.gpkg")
            _copier_base(sauvegarde, essai)
            _ajouter_autour(essai)
            _copier_base(essai, chemin)
    except Exception as e:
        if not complete and os.path.exists(sauvegarde):
            os.remove(sauvegarde)
        raise ErreurProjet("La mise à niveau du fichier a échoué. Le fichier n'a pas changé. Détail : %s" % e)
    return sauvegarde


# ---------------------------------------------------------------- les couches du projet
def _fichier(couche):
    return os.path.normcase(os.path.abspath(QgsProviderRegistry.instance().decodeUri("ogr", couche.source()).get("path", "")))


def _jeux(projet):
    """{fichier: {table: couche valide}} des couches du plugin dans l'arbre. Une copie filtrée ne remplace jamais l'originale."""
    jeux = {}
    couches = [n.layer() for n in projet.layerTreeRoot().findLayers()]
    couches = [c for c in couches if c is not None and c.customProperty(PROP) and c.isValid()]
    for couche in sorted(couches, key=lambda c: bool(c.subsetString())):
        jeux.setdefault(_fichier(couche), {}).setdefault(couche.customProperty(PROP), couche)
    return jeux


def retrouver(projet):
    """{table: couche} d'un projet où SchémANC est déjà ouvert. None si absent, incomplet, ou fichier déplacé."""
    return next((j for f, j in _jeux(projet).items() if os.path.isfile(f) and all(t in j for t in TABLES)), None)


def _style_modele(couche, table):
    with _base(MODELE) as m:
        qml = m.execute("select styleQML from layer_styles where f_table_name = ?", (table,)).fetchone()[0]
    doc = QDomDocument()
    doc.setContent(qml)
    ok, message = couche.importNamedStyle(doc)
    if not ok:
        raise ErreurProjet("Le style de la couche %s ne se charge pas : %s" % (table, message))


def _flecher(couche):
    """Au milieu de chaque conduite d'eau dont le sens suit le tracé : un triangle blanc à bord noir, vers l'aval."""
    rendu = couche.renderer().clone()
    categories = rendu.categories()
    noms = QgsSymbolLayer.Property
    fond = getattr(noms, "PropertyFillColor", None) or noms.FillColor
    bord = getattr(noms, "PropertyStrokeColor", None) or noms.StrokeColor
    for i, categorie in enumerate(categories):
        if categorie.value() in SANS_SENS:
            continue
        # transparent de base : la légende (sans entité) garde un trait simple ; la couleur vient de « sens »
        rien = "0,0,0,0"
        triangle = QgsMarkerSymbol.createSimple({"name": "triangle", "color": rien, "outline_color": rien, "outline_width": "0.2", "angle": "90"})
        triangle.setSizeUnit(Qgis.RenderUnit.MapUnits)
        triangle.setSize(0.9)
        forme = triangle.symbolLayer(0)
        for propriete, couleur in ((fond, "255,255,255,255"), (bord, "0,0,0,255")):
            forme.setDataDefinedProperty(propriete, QgsProperty.fromExpression("if(coalesce(\"sens\", '') = 'trace', '%s', '%s')" % (couleur, rien)))
        fleche = QgsMarkerLineSymbolLayer(True)   # la flèche tourne avec la ligne
        fleche.setPlacements(Qgis.MarkerLinePlacement.CentralPoint)
        fleche.setSubSymbol(triangle)
        symbole = categorie.symbol().clone()
        symbole.appendSymbolLayer(fleche)
        rendu.updateCategorySymbol(i, symbole)
    couche.setRenderer(rendu)


def ouvrir(projet, chemin):
    """Ajoute le groupe « SchémANC » en haut du projet et renvoie {table: couche}. Un fichier 0.1 est refusé (voir mettre_a_niveau)."""
    chemin = os.path.abspath(str(chemin))
    message = controler_fichier(chemin)
    if message:
        raise ErreurProjet(message)
    deja = _jeux(projet).get(os.path.normcase(chemin), {})
    if all(t in deja for t in TABLES):
        return deja
    anciennes = [c for c in projet.mapLayers().values() if c.customProperty(PROP)]
    if any(c.isValid() and c.isEditable() and c.isModified() for c in anciennes):
        raise ErreurProjet("Enregistrez d'abord les modifications des couches SchémANC.")
    couches = {}
    for table, nom in NOMS:
        couche = QgsVectorLayer("%s|layername=%s" % (chemin, table), nom, "ogr")
        if not couche.isValid():
            raise ErreurProjet("QGIS n'ouvre pas la table %s de ce fichier." % table)
        _style_modele(couche, table)
        if table == CONDUITE:
            _flecher(couche)
        couche.setCustomProperty(PROP, table)
        etiqueter(couche)
        couches[table] = couche
    if anciennes:
        projet.removeMapLayers([c.id() for c in anciennes])
    racine = projet.layerTreeRoot()
    groupe = racine.findGroup(GROUPE)
    if groupe is not None and not groupe.findLayers():
        racine.removeChildNode(groupe)
    groupe = racine.insertGroup(0, GROUPE)
    for table, _nom in NOMS:
        projet.addMapLayer(couches[table], False)
        groupe.addLayer(couches[table])
    return couches


# ---------------------------------------------------------------- les étiquettes
def _nombre(champ):
    """Comme '%g' avec une virgule : 6 chiffres significatifs, sans zéros en trop."""
    r = "round(\"%s\", to_int(5 - floor(log10(abs(\"%s\")))))" % (champ, champ)
    # un nombre rond passe par to_int : sous Qt6, to_string(100000.0) donne « 1e+05 »
    return "replace(to_string(if({r} = to_int({r}), to_int({r}), {r})), '.', ',')".format(r=r)


def expression_etiquette(table, champs):
    """gestes.etiquette écrit en expression QGIS, pour une table d'ouvrages qui a ces champs. Seuls des retours à la ligne s'ajoutent."""
    q = QgsExpression.quotedString
    connus = types_de(table)
    court = "CASE %s END" % " ".join('WHEN "type" = %s THEN %s' % (q(t.code), q(t.court)) for t in connus)
    suite = []   # seconde ligne : mesures et état, qui ne se coupent pas
    for champ, unite in (("volume_m3", "m³"), ("surface_m2", "m²")):
        if champ in champs:
            suite.append("CASE WHEN coalesce(\"%s\", 0) <> 0 THEN ' ' || %s || ' %s' ELSE '' END" % (champ, _nombre(champ), unite))
    if table != AUTOUR:
        cas = " ".join("WHEN coalesce(\"constat\", '') = %s AND coalesce(\"etat_service\", '') = %s THEN %s" % (q(c or ""), q(s or ""), q(" (%s)" % nom.lower()))
                       for cle, (nom, c, s) in ETATS.items() if cle != "vu")
        suite.append("CASE %s ELSE '' END" % cas)
    nom = "wordwrap(%s, 19)" % court
    if suite:
        reste = "trim(%s)" % " || ".join(suite)
        nom += " || CASE WHEN %s = '' THEN '' ELSE '\\n' || %s END" % (reste, reste)
    return "CASE WHEN coalesce(\"type\", '') IN (%s) THEN %s ELSE coalesce(\"type\", '') END" % (", ".join(q(t.code) for t in connus), nom)


@functools.lru_cache(maxsize=None)
def _demi_hauteur(icone):
    """Du centre au bas du dessin, en fraction du côté : 0.5 pour un dessin qui remplit son carré, moins pour une cuve plate."""
    image = QImage(100, 100, QImage.Format.Format_ARGB32)
    image.fill(0)
    peintre = QPainter(image)
    QSvgRenderer(str(icone)).render(peintre, QRectF(0, 0, 100, 100))
    peintre.end()
    bas = next((y for y in range(99, 49, -1) if any(image.pixel(x, y) >> 24 & 255 for x in range(100))), 99)
    return max(0.15, (bas + 1 - 50) / 100)


def _obstacle(couche):
    """Aucun texte : la couche compte seulement comme obstacle pour les étiquettes des autres."""
    pal = QgsPalLayerSettings()
    pal.drawLabels = False
    obstacle = pal.obstacleSettings()
    obstacle.setIsObstacle(True)
    obstacle.setFactor(2.0)
    pal.setObstacleSettings(obstacle)
    couche.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    couche.setLabelsEnabled(True)


def etiqueter(couche):
    """Étiquettes d'une couche d'ouvrages. Les conduites ne portent pas de texte mais les étiquettes les évitent. Rien sur les autres couches."""
    table = couche.customProperty(PROP) or QgsProviderRegistry.instance().decodeUri("ogr", couche.source()).get("layerName")
    if table == CONDUITE:
        _obstacle(couche)
    if table not in OUVRAGES:
        return
    pal = QgsPalLayerSettings()
    pal.fieldName = expression_etiquette(table, [c.name() for c in couche.fields()])
    pal.isExpression = True
    pal.placement = Qgis.LabelPlacement.OrderedPositionsAroundPoint
    position = Qgis.LabelPredefinedPointPosition
    points = pal.pointSettings()
    # pas de côtés : la distance est une demi-hauteur. Les coins servent quand le dessous et le dessus sont pris.
    points.setPredefinedPositionOrder([position.BottomMiddle, position.TopMiddle, position.BottomRight, position.BottomLeft, position.TopRight, position.TopLeft])
    # distance en mètres : du centre au bord du dessin (taille comme gestes.taille ; dessin tourné : on suit son bas)
    cas = lambda valeur, sinon: "CASE %s ELSE %s END" % (" ".join('WHEN "type" = %s THEN %s' % (QgsExpression.quotedString(t.code), valeur(t)) for t in types_de(table)), sinon)
    defaut = cas(lambda t: t.taille, 2)
    hauteur = cas(lambda t: _demi_hauteur(t.icone), 0.45)
    distance = ('coalesce(nullif("taille_m", 0), %s) * CASE WHEN abs(sin(radians(coalesce("rotation", 0)))) < 0.5 THEN %s ELSE 0.5 END + 0.12'
                % (defaut, hauteur))
    pal.distUnits = Qgis.RenderUnit.MapUnits
    pal.dist = 1.0
    proprietes = pal.dataDefinedProperties()
    proprietes.setProperty(QgsPalLayerSettings.Property.LabelDistance, QgsProperty.fromExpression(distance))
    pal.setDataDefinedProperties(proprietes)
    obstacle = pal.obstacleSettings()   # l'icône est évitée ; au-delà de 0.2, les étiquettes finissent par se couvrir entre elles
    obstacle.setIsObstacle(True)
    obstacle.setFactor(0.2)
    pal.setObstacleSettings(obstacle)
    placement = pal.placementSettings()
    placement.setOverlapHandling(Qgis.LabelOverlapHandling.AllowOverlapIfRequired)
    pal.scaleVisibility = True
    pal.minimumScale = ECHELLE_ETIQUETTES + 1   # le 1/500 lui-même reste étiqueté
    pal.maximumScale = 0
    pal.multilineAlign = Qgis.LabelMultiLineAlignment.Center
    texte = QgsTextFormat()
    texte.setSize(8)
    texte.setColor(QColor("#1d1d1d"))
    fond = QgsTextBufferSettings()
    fond.setEnabled(True)
    fond.setSize(0.7)
    fond.setColor(QColor("white"))
    texte.setBuffer(fond)
    pal.setFormat(texte)
    couche.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    couche.setLabelsEnabled(True)


# ---------------------------------------------------------------- fonds et système de coordonnées
def fonds(projet):
    """Groupe « Fond de plan » en bas : cadastre, photo aérienne et Plan IGN. Aucun accès au réseau à l'ajout. Renvoie [cadastre, photo, plan]."""
    racine = projet.layerTreeRoot()
    presents = {c.customProperty(PROP_FOND): c for c in projet.mapLayers().values() if c.customProperty(PROP_FOND)}
    res = []
    for cle, nom, ign, style, image, zmax, visible in FONDS:
        couche = presents.get(cle)
        if couche is None:
            url = WMTS % (ign, style, image)   # espace brute : QGIS 3.44 encoderait « %20 » une seconde fois
            url = bytes(QUrl.toPercentEncoding(url, b":/?{}")).decode()
            couche = QgsRasterLayer("type=xyz&url=%s&zmin=0&zmax=%d" % (url, zmax), nom, "wms")
            couche.setCustomProperty(PROP_FOND, cle)
            meta = couche.metadata()
            meta.setRights(["© IGN – Géoplateforme"])
            couche.setMetadata(meta)
            if cle == "cadastre":
                couche.setOpacity(0.5)      # le dessin doit rester plus fort que le fond
            if cle == "plan":
                couche.setScaleBasedVisibility(True)
                couche.setMinimumScale(0)
                couche.setMaximumScale(PLAN_DE_LOIN)
            groupe = racine.findGroup(GROUPE_FOND) or racine.addGroup(GROUPE_FOND)
            projet.addMapLayer(couche, False)
            noeud = groupe.addLayer(couche)
            noeud.setItemVisibilityChecked(visible)
        res.append(couche)
    return res


def couches_fonds(projet):
    """Couches affichées dans QGIS, du dessus au dessous, sans celles de SchémANC ni le Plan IGN (il ne se dessine que de loin)."""
    racine = projet.layerTreeRoot()
    res = []
    for c in racine.layerOrder():
        noeud = racine.findLayer(c.id())
        if noeud and noeud.isVisible() and c.isValid() and c.isSpatial() and not c.customProperty(PROP) and c.customProperty(PROP_FOND) != "plan":
            res.append(c)
    return res


def scr(projet, demander):
    """À appeler AVANT ouvrir et fonds. Projet vide : Lambert 93. Sinon demander() avant de changer. Vrai si le projet est en Lambert 93."""
    l93 = QgsCoordinateReferenceSystem("EPSG:2154")
    if projet.crs() != l93:
        if projet.mapLayers() and not demander():
            return False
        projet.setCrs(l93)
    return True


# ---------------------------------------------------------------- les communes
_reponses = set()   # garde les réponses en vie jusqu'à leur arrivée


def _rendre(fini, code, nom):
    """Appelle fini sans laisser sortir d'erreur (la fenêtre qui attendait peut être fermée)."""
    try:
        fini(code, nom)
    except Exception as e:
        QgsMessageLog.logMessage("Recherche de commune : %s" % e, "SchémANC", Qgis.MessageLevel.Warning)


def _demander(url, fini):
    requete = QNetworkRequest(QUrl(url))
    requete.setTransferTimeout(8000)
    reponse = QgsNetworkAccessManager.instance().get(requete)
    _reponses.add(reponse)

    def recu():
        _reponses.discard(reponse)
        code = nom = None
        try:
            if reponse.error() == QNetworkReply.NetworkError.NoError:
                donnees = json.loads(bytes(reponse.readAll()).decode("utf-8"))
                commune = donnees[0] if isinstance(donnees, list) else donnees
                code, nom = str(commune["code"]), str(commune["nom"])
        except (ValueError, KeyError, IndexError, TypeError, RuntimeError):
            code = nom = None
        reponse.deleteLater()
        _rendre(fini, code, nom)

    reponse.finished.connect(recu)


def chercher_commune(x, y, fini):
    """Commune au point Lambert 93. Appelle plus tard fini(code_insee, nom), ou fini(None, None). Seules les coordonnées partent."""
    try:
        vers = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:2154"), QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
        p = vers.transform(QgsPointXY(x, y))
        _demander("%s?lat=%.5f&lon=%.5f&fields=code,nom&format=json" % (API_COMMUNES, p.y(), p.x()), fini)
    except Exception:
        QTimer.singleShot(0, lambda: _rendre(fini, None, None))


def nom_commune(code, fini):
    """Nom d'un code INSEE. Appelle plus tard fini(code, nom), ou fini(None, None). Seul le code part."""
    code = str(code or "").strip().upper()
    if not re.fullmatch(r"(\d\d|2[AB])\d{3}", code):
        QTimer.singleShot(0, lambda: _rendre(fini, None, None))
        return
    _demander("%s/%s?fields=code,nom&format=json" % (API_COMMUNES, code), fini)
