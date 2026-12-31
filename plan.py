# -*- coding: utf-8 -*-
"""Plan d'une filière : mise en page A4 (carte, légende, nord, échelle), aperçu et PDF.

La mise en page vit dans un projet à part, avec des copies filtrées des couches : les couches de l'utilisateur ne changent jamais.
"""
import re
import tempfile
from pathlib import Path

from qgis.core import (Qgis, QgsCoordinateReferenceSystem, QgsFillSymbol, QgsLayoutExporter, QgsLayoutItem, QgsLayoutItemLabel, QgsLayoutItemMap, QgsLayoutItemPicture,
                       QgsLayoutItemPolygon, QgsLayoutItemShape, QgsLayoutPoint, QgsLayoutSize, QgsMapLayer, QgsMapRendererParallelJob, QgsMapSettings, QgsPrintLayout, QgsProject, QgsRectangle, QgsSettings, QgsTextFormat,
                       QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtCore import QPointF, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QFont, QFontMetricsF, QPixmap, QPolygonF
from qgis.PyQt.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                                 QSizePolicy, QVBoxLayout)

from .catalogue import AUTOUR, CONDUITE, CONTOUR, OUVRAGES, TYPES, derniere_modif, etat_de, libelle, phrase_signature, type_de
from .gestes import emprise

MM = Qgis.LayoutUnit.Millimeters
ECHELLES = (50, 100, 200, 250, 500)                                  # choix de la fenêtre
ECHELLES_AUTO = ECHELLES + (1000, 2000, 2500, 5000, 10000, 25000, 50000, 100000)
MARGE, ECART, PIED = 8.0, 3.0, 5.0                                   # mm : bord de page, entre carte et colonne, mention du bas
MARGE_CARTE = (15.0, 16.0)                                           # mm libres autour du dessin : étiquettes, nord, barre d'échelle
# dessus d'abord
ORDRE_CARTE = ["anc_regard", "anc_ventilation", "anc_dispositif_agree", "anc_pretraitement", "anc_traitement", "anc_evacuation", AUTOUR, CONDUITE, CONTOUR]
DPI_FOND = 200
BAS_ENTETE, BAS_ECART = 60.0, 6.0                                     # mm, bandeau du portrait : largeur de l'en-tête, blanc avant la légende
MENTION = "Schéma indicatif, sans valeur de plan de récolement"


class ErreurPlan(Exception):
    """Message destiné à l'utilisateur."""


# ---------------------------------------------------------------- échelle
def echelle_auto(objets, largeur_mm, hauteur_mm):
    """Dénominateur de la plus grande échelle ronde qui fait tenir les objets dans une carte de cette taille."""
    b = emprise(objets, 0.0)
    if b is None:
        return ECHELLES_AUTO[0]
    w, h = largeur_mm - 2 * MARGE_CARTE[0], hauteur_mm - 2 * MARGE_CARTE[1]
    return next((e for e in ECHELLES_AUTO if (b[2] - b[0]) * 1000 / e <= w and (b[3] - b[1]) * 1000 / e <= h), ECHELLES_AUTO[-1])


def _fraction(e):
    return "1/%s" % format(e, ",d").replace(",", " ")


# ---------------------------------------------------------------- texte
def _police(gras=False):
    f = QFont("Arial")
    f.setBold(gras)
    return f


def _interligne(pt):
    return pt * 25.4 / 72 * 1.2


def _couper(texte, pt, largeur, gras=False, casser=False):
    """Lignes du texte à la largeur donnée (mm). None si un mot ne tient pas et qu'on ne casse pas les mots."""
    f = _police(gras)
    f.setPixelSize(1000)
    m = QFontMetricsF(f)
    tient = lambda s: m.horizontalAdvance(s) * pt * 25.4 / 72 / 1000 <= largeur
    lignes = [""]
    for mot in str(texte).split():
        essai = (lignes[-1] + " " + mot).strip()
        if tient(essai):
            lignes[-1] = essai
            continue
        if not tient(mot):
            if not casser:
                return None
            while not tient(mot) and len(mot) > 1:
                n = next((i for i in range(len(mot) - 1, 0, -1) if tient(mot[:i])), 1)
                lignes.append(mot[:n])
                mot = mot[n:]
        lignes.append(mot)
    return [l for l in lignes if l]


# ---------------------------------------------------------------- éléments de la mise en page
def _placer(plan, item, x, y, w, h):
    item.attemptMove(QgsLayoutPoint(x, y, MM))
    item.attemptResize(QgsLayoutSize(w, h, MM))
    plan.addLayoutItem(item)
    return item


def _texte(plan, lignes, x, y, w, pt, gras=False, centre=False, nom=""):
    """Texte déjà coupé en lignes ; renvoie sa hauteur."""
    t = QgsLayoutItemLabel(plan)
    f = QgsTextFormat()
    f.setFont(_police(gras))
    f.setSize(pt)
    f.setSizeUnit(Qgis.RenderUnit.Points)
    t.setTextFormat(f)
    t.setText("\n".join(lignes).replace("[%", "[ %"))   # [% … %] serait lu comme une expression
    t.setMarginX(0)
    t.setMarginY(0)
    if centre:
        t.setHAlign(Qt.AlignmentFlag.AlignRight if centre == "droite" else Qt.AlignmentFlag.AlignHCenter)
    h = _interligne(pt) * max(1, len(lignes))
    t.setId(nom)
    _placer(plan, t, x, y, w + 0.8, h + 0.6)
    return h


def _symbole(fond=None, trait=None):
    p = {"style": "solid" if fond else "no", "color": fond or "255,255,255,0", "outline_style": "solid" if trait else "no"}
    if trait:
        p.update(outline_color=trait, outline_width="0.25", outline_width_unit="MM")
    return QgsFillSymbol.createSimple(p)


def _rectangle(plan, x, y, w, h, fond=None, trait=None, nom=""):
    r = QgsLayoutItemShape(plan)
    r.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
    r.setSymbol(_symbole(fond, trait))
    r.setId(nom)
    return _placer(plan, r, x, y, w, h)


def _nord(plan, x, y):
    """Flèche du nord : le haut de la carte est le nord de la grille."""
    _rectangle(plan, x - 4, y - 1, 8, 15, fond="255,255,255,210")
    f = QgsLayoutItemPolygon(QPolygonF([QPointF(x, y), QPointF(x + 2.2, y + 5), QPointF(x + 0.3, y + 4), QPointF(x + 0.3, y + 9),
                                        QPointF(x - 0.3, y + 9), QPointF(x - 0.3, y + 4), QPointF(x - 2.2, y + 5)]), plan)
    f.setSymbol(_symbole("0,0,0,255"))
    plan.addLayoutItem(f)
    _texte(plan, ["N"], x - 3, y + 9.5, 6, 9, centre=True)


def _barre(plan, x, y, echelle):
    """Barre d'échelle de longueur ronde, 40 mm au plus. y = le trait."""
    metres = max((l for l in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000) if l * 1000 / echelle <= 40), default=1)
    mm = metres * 1000 / echelle
    _rectangle(plan, x - 2, y - 6.5, max(mm, 14) + 4, 8.5, fond="255,255,255,210")
    _rectangle(plan, x, y - 0.2, mm, 0.4, fond="0,0,0,255", nom="barre")
    for a in (x, x + mm - 0.3):
        _rectangle(plan, a, y - 1.8, 0.3, 2, fond="0,0,0,255")
    _texte(plan, ["%d m" % metres], x, y - 5.8, 20, 8)


# ---------------------------------------------------------------- légende
def _entrees(objets):
    """[(icône ou None, libellé)] des seuls types présents, dans l'ordre du catalogue ; les conduites en dernier."""
    presents = {(o["table"], o["v"].get("type")) for o in objets if o["table"] != CONTOUR}
    rang = {cle: i for i, cle in enumerate(TYPES)}
    tables = OUVRAGES + [CONDUITE]
    res = []
    for table, code in sorted(presents, key=lambda c: (tables.index(c[0]), rang.get(c, len(rang)), str(c[1]))):
        t = TYPES.get((table, code))
        res.append((t.icone, t.libelle) if t else (None, str(code or "Sans type")))
    return res


def _ranger(entrees, largeur, colonnes, pt, hauteur, casser=False):
    """Place chaque entrée : [(colonne, y, icône, lignes, hauteur)] ou None si la légende ne tient pas."""
    lc = (largeur - (colonnes - 1) * 2) / colonnes
    hi, lh = pt * 0.55, _interligne(pt)
    col, y, res = 0, 0.0, []
    for icone, nom in entrees:
        lignes = _couper(nom, pt, lc - hi * 1.5 - 1.2, casser=casser)
        if lignes is None:
            return None
        h = max(hi, lh * len(lignes))
        if y + h > hauteur:
            col, y = col + 1, 0.0
            if col >= colonnes or h > hauteur:
                return None
        res.append((col, y, icone, lignes, h))
        y += h + lh * 0.25
    return res


def _entete(filiere, commune, objets=()):
    """[(texte, corps, gras)] du haut de la colonne."""
    v = filiere["v"]
    l = [("Filière %s" % (v.get("numero") or "sans numéro"), 12, True)]
    if commune:
        l.append((commune, 8.5, False))
    elif v.get("insee_commune"):
        l.append(("Commune %s (code INSEE)" % v["insee_commune"], 8.5, False))
    if v.get("nature_plan"):
        l.append((libelle("nature_plan", v["nature_plan"]), 8.5, False))
    modif = derniere_modif(filiere, objets)
    # jamais la date d'impression : elle ferait croire à un dessin récent
    l += [(s, 8.5, False) for s in (phrase_signature(v, metier=libelle("dessine_par", v["dessine_par"]) if v.get("dessine_par") else None), phrase_signature(modif, "Modifié") if modif else "") if s]
    return l


def _disposer(entrees, entete, hauteur):
    """Paysage : la légende est une colonne à droite. Choisit sa largeur, le nombre de colonnes et le corps : la première disposition qui tient."""
    l0, l1, l2 = 68, 88, 112
    essais = [(l0, 1, 8.5), (l0, 1, 8), (l0, 1, 7), (l0, 2, 7), (l0, 2, 6), (l1, 2, 6), (l1, 2, 5.5), (l2, 3, 5.5), (l2, 3, 5)]
    essais += [(l2, n, pt / 10) for pt in range(48, 14, -2) for n in (3, 4)]
    for largeur, colonnes, pt in essais:
        utile = largeur - 6
        tete = [(_couper(t, c, utile, g, casser=True), c, g) for t, c, g in entete]
        haut = 3 + sum(len(l) * _interligne(c) + 0.6 for l, c, _g in tete) + 3 + _interligne(10) + 1.5
        places = _ranger(entrees, utile, colonnes, pt, hauteur - haut - 21, casser=pt < 5)
        if places is not None:
            return largeur, colonnes, pt, tete, places
    raise ErreurPlan("La légende ne tient pas sur la page.")


def _disposer_bas(entrees, entete, largeur):
    """Portrait : la légende est un bandeau en bas, l'en-tête à gauche. Renvoie (hauteur du bandeau, colonnes, corps, en-tête, places) : le plus grand texte qui laisse la place à la carte."""
    tete = [(_couper(t, c, BAS_ENTETE, g, casser=True), c, g) for t, c, g in entete]
    gauche = 3 + sum(len(l) * _interligne(c) + 0.6 for l, c, _g in tete) + 21
    utile, titre = largeur - 6 - BAS_ENTETE - BAS_ECART, 3 + _interligne(10) + 1.5
    essais = [(c, pt, 75) for c, pt in ((2, 8.5), (3, 8.5), (3, 8), (3, 7), (4, 7), (4, 6))] + [(4, pt / 10, 130) for pt in range(70, 14, -5)]
    for colonnes, pt, maxi in essais:
        for h in range(4, int(maxi - titre - 2)):      # la hauteur la plus faible : les colonnes sont équilibrées
            places = _ranger(entrees, utile, colonnes, pt, h, casser=pt < 5)
            if places is not None:
                return max(gauche, titre + h + 2), colonnes, pt, tete, places
    raise ErreurPlan("La légende ne tient pas sur la page.")


# ---------------------------------------------------------------- couches
def _copie_filtree(couche, filtre):
    c = couche.clone()
    deja = c.subsetString()
    if not c.setSubsetString("(%s) AND (%s)" % (deja, filtre) if deja else filtre):
        raise ErreurPlan("La couche « %s » ne peut pas être filtrée." % couche.name())
    c.setScaleBasedVisibility(False)
    return c


def _etiquettes(couche, echelle):
    if not couche.labelsEnabled() or couche.labeling() is None:
        from . import projet
        projet.etiqueter(couche)
    etiquetage = couche.labeling()
    if echelle > 500 and isinstance(etiquetage, QgsVectorLayerSimpleLabeling):
        # à l'écran elles s'arrêtent au 1/500 ; sur le plan on garde celles qui ne se chevauchent pas
        reglages = etiquetage.settings()
        reglages.scaleVisibility = False
        placement = reglages.placementSettings()
        placement.setOverlapHandling(Qgis.LabelOverlapHandling.PreventOverlap)
        reglages.setPlacementSettings(placement)
        couche.setLabeling(QgsVectorLayerSimpleLabeling(reglages))


def _couches(magasin, filiere, objets, echelle):
    cite = lambda x: "'%s'" % str(x).replace("'", "''")
    ids = [o["id"] for o in objets if o["table"] in OUVRAGES]
    res = []
    presentes = {o["table"] for o in objets}
    for table in ORDRE_CARTE:
        if table not in presentes:      # copier une couche et son style prend un quart de seconde
            continue
        if table == CONTOUR:
            if not ids:
                continue
            c = _copie_filtree(magasin.couches[table], '"id_ouvrage" IN (%s)' % ", ".join(map(cite, ids)))
        else:
            c = _copie_filtree(magasin.couches[table], '"id_filiere" = %s' % cite(filiere["id"]))
        if table in OUVRAGES:
            _etiquettes(c, echelle)
        res.append(c)
    return res


# ---------------------------------------------------------------- plan
def credits(fonds):
    """Mention des sources des fonds de plan : celles que la couche annonce, sinon le nom de la couche pour un service en ligne."""
    res = []
    for f in fonds:
        source = f.source().lower()
        dits = [z for z in f.metadata().rights() if z] or [z for z in (f.serverProperties().attribution(),) if z]
        if "cadastralparcels" in source:     # servi par l'IGN : le nommer, on ne le prend pas pour un « fond IGN »
            dits = ["cadastre (DGFiP / IGN)"]
        elif "data.geopf.fr" in source or "wxs.ign.fr" in source:
            dits = ["© IGN, Géoplateforme"]
        elif "openstreetmap" in source or "osm" in source or "openstreetmap" in f.name().lower():
            dits = ["© contributeurs OpenStreetMap"]
        elif "google" in source:
            dits = ["© Google"]
        elif not dits and "http" in source:
            dits = [f.name()]
        res += [z for z in dits if z not in res]
    return res


LOCALES = {"ogr", "memory", "delimitedtext", "spatialite", "virtual"}
_en_cours = set()     # rendus lancés : gardés jusqu'à leur fin, même annulés, car en détruire un bloquerait QGIS


def separer(fonds):
    """(couches dessinées directement sur le plan, couches à charger en arrière-plan) : à partir du premier fond en ligne, tout passe en image."""
    fonds = list(fonds)
    n = next((i for i, f in enumerate(fonds) if f.type() != QgsMapLayer.LayerType.VectorLayer or f.providerType() not in LOCALES), len(fonds))
    return fonds[:n], fonds[n:]


def charger_fond(plan, fonds, fini):
    """Dessine les fonds en arrière-plan, à l'emprise de la carte du plan ; fini(image, erreurs) est appelé à la fin. Renvoie le rendu, pour annuler_fond."""
    carte = plan.itemById("carte")
    taille, reglages = carte.sizeWithUnits(), QgsMapSettings()
    copies = [f.clone() for f in fonds]
    reglages.setLayers(copies)
    reglages.setDestinationCrs(carte.crs())
    reglages.setTransformContext(QgsProject.instance().transformContext())
    reglages.setOutputDpi(DPI_FOND)
    reglages.setOutputSize(QSize(round(taille.width() / 25.4 * DPI_FOND), round(taille.height() / 25.4 * DPI_FOND)))
    reglages.setExtent(carte.extent())
    reglages.setBackgroundColor(QColor(255, 255, 255))
    rendu = QgsMapRendererParallelJob(reglages)
    rendu._copies, rendu._annule = copies, False
    noms = {f.id(): f.name() for f in copies}

    def termine():
        _en_cours.discard(rendu)
        if not rendu._annule:
            fini(rendu.renderedImage(), sorted({noms.get(e.layerID, "") for e in rendu.errors()} - {""}))
    rendu.finished.connect(termine)
    _en_cours.add(rendu)
    rendu.start()
    return rendu


def annuler_fond(rendu):
    if rendu in _en_cours:
        rendu._annule = True
        rendu.cancelWithoutBlocking()


def _projet_du_plan(magasin, filiere, objets, echelle, fonds):
    """(projet à part, couches de la carte, fonds) : copies filtrées des couches."""
    projet = QgsProject()
    projet.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
    moteur = projet.labelingEngineSettings()
    moteur.setDefaultTextRenderFormat(Qgis.TextRenderFormat.AlwaysText)
    projet.setLabelingEngineSettings(moteur)
    couches = _couches(magasin, filiere, objets, echelle)
    fonds = [f.clone() for f in fonds]
    couches += [f for f in fonds if f.isValid()]
    for c in couches:
        projet.addMapLayer(c, False)
    return projet, couches, fonds


def poser_fond(plan, chemin):
    """Image déjà dessinée à l'emprise de la carte, glissée dessous."""
    carte = plan.itemById("carte")
    carte.setBackgroundEnabled(False)
    dessous = QgsLayoutItemPicture(plan)
    dessous.setId("fond")
    dessous.setPicturePath(str(chemin))
    dessous.setResizeMode(QgsLayoutItemPicture.ResizeMode.Stretch)
    p, t = carte.positionWithUnits(), carte.sizeWithUnits()
    _placer(plan, dessous, p.x(), p.y(), t.width(), t.height())
    plan.moveItemToBottom(dessous)



def faire_plan(magasin, filiere, commune="", fonds=(), echelle=None, portrait=False, sources=None, reserve=None):
    """Mise en page A4 d'une filière. filiere : l'objet ; fonds : couches du dessus au dessous ; echelle : dénominateur, None = automatique.
    sources : couches à citer en bas de page (fonds par défaut) ; reserve : dictionnaire vide où garder les copies de couches
    d'un appel à l'autre, pour la même filière et les mêmes fonds.

    Attributs ajoutés : echelle (dénominateur), portrait, depasse (le dessin sort de la carte), legende (colonnes, corps en points).
    """
    objets = magasin.objets(filiere["id"])
    page_l, page_h = (210.0, 297.0) if portrait else (297.0, 210.0)
    bas = page_h - MARGE - PIED       # bas du cadre, au-dessus de la mention
    entrees, entete = _entrees(objets), _entete(filiere, commune, objets)
    if portrait:      # légende en bas : la carte garde toute la largeur
        carte_l = cadre_l = page_l - 2 * MARGE
        cadre_h, colonnes, pt, tete, places = _disposer_bas(entrees, entete, cadre_l)
        haut = bas - MARGE - ECART - cadre_h
        x0, y0 = MARGE, bas - cadre_h
    else:
        haut = cadre_h = bas - MARGE
        cadre_l, colonnes, pt, tete, places = _disposer(entrees, entete, haut)
        carte_l = page_l - 2 * MARGE - ECART - cadre_l
        x0, y0 = MARGE + carte_l + ECART, MARGE

    dessin = emprise(objets, 0.0) or emprise([filiere], 0.0)
    echelle = int(echelle) if echelle else echelle_auto(objets or [filiere], carte_l, haut)

    reserve = {} if reserve is None else reserve
    if (echelle > 500) not in reserve:      # les étiquettes changent au-delà du 1/500
        reserve[echelle > 500] = _projet_du_plan(magasin, filiere, objets, echelle, fonds)
    projet, couches, fonds = reserve[echelle > 500]

    plan = QgsPrintLayout(projet)
    plan._projet = projet   # le projet doit vivre aussi longtemps que la mise en page
    plan.initializeDefaults()
    plan.setName("Plan %s" % (filiere["v"].get("numero") or ""))
    plan.pageCollection().page(0).setPageSize(QgsLayoutSize(page_l, page_h, MM))

    carte = QgsLayoutItemMap(plan)
    carte.setId("carte")
    _placer(plan, carte, MARGE, MARGE, carte_l, haut)
    carte.setCrs(projet.crs())
    carte.setLayers(couches)
    carte.setKeepLayerSet(True)
    cx, cy = (dessin[0] + dessin[2]) / 2, (dessin[1] + dessin[3]) / 2
    w, h = carte_l * echelle / 1000, haut * echelle / 1000
    carte.setExtent(QgsRectangle(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
    carte.setFrameEnabled(True)

    _nord(plan, MARGE + carte_l - 7, MARGE + 4)
    _barre(plan, MARGE + 5, MARGE + haut - 4, echelle)

    # cadre : en-tête, légende, échelle
    _rectangle(plan, x0, y0, cadre_l, cadre_h, trait="0,0,0,255", nom="cadre")
    x = xl = x0 + 3
    y, utile = y0 + 3, cadre_l - 6
    large = BAS_ENTETE if portrait else utile
    for lignes, corps, gras in tete:
        y += _texte(plan, lignes, x, y, large, corps, gras) + 0.6
    y += 3
    if portrait:
        xl, y, utile = x + BAS_ENTETE + BAS_ECART, y0 + 3, utile - BAS_ENTETE - BAS_ECART
    y += _texte(plan, ["Légende"], xl, y, utile, 10, True) + 1.5
    lc, hi = (utile - (colonnes - 1) * 2) / colonnes, pt * 0.55
    for col, dy, icone, lignes, hl in places:
        a, b = xl + col * (lc + 2), y + dy
        if icone:
            image_ = QgsLayoutItemPicture(plan)
            image_.setPicturePath(str(icone))
            image_.setResizeMode(QgsLayoutItemPicture.ResizeMode.Zoom)
            image_.setPictureAnchor(QgsLayoutItem.ReferencePoint.Middle)
            _placer(plan, image_, a, b + (hl - hi) / 2, hi * 1.5, hi)
        _texte(plan, lignes, a + hi * 1.5 + 1.2, b + (hl - len(lignes) * _interligne(pt)) / 2, lc - hi * 1.5 - 1.2, pt, nom="legende")
    if not entrees:
        _texte(plan, ["Aucun ouvrage."], xl, y, utile, 8.5, nom="legende")
    projetes = sum(1 for o in objets if o["table"] in OUVRAGES and o["table"] != AUTOUR and etat_de(o) == "projete")
    if projetes:
        _texte(plan, ["Ouvrages projetés : %d" % projetes], x, bas - 18.5, large, 8.5)
    _texte(plan, ["Échelle %s (A4)" % _fraction(echelle)], x, bas - 14, large, 8.5, True)
    logo = QgsLayoutItemPicture(plan)
    logo.setPicturePath(str(Path(__file__).parent / "icones" / "schemanc.svg"))
    _placer(plan, logo, x, bas - 8, 6, 6)
    _texte(plan, ["Réalisé avec le plugin", "QGIS SchémANC"], x + 7.5, bas - 7.9, large - 7.5, 7)

    # bas de page
    y = bas + 1.2
    if filiere["v"].get("nature_plan") == "schema_indicatif":
        _texte(plan, [MENTION], MARGE, y, 110, 8)
    dits = credits(f for f in (fonds if sources is None else sources) if f.isValid())
    if dits:
        place = page_l - 2 * MARGE - 112
        f = _police()
        f.setPixelSize(1000)
        texte = QFontMetricsF(f).elidedText("Fond : " + " ; ".join(dits), Qt.TextElideMode.ElideRight, place / (7 * 25.4 / 72 / 1000))
        _texte(plan, [texte], MARGE + 111, y, place, 7, centre="droite")

    plan.echelle, plan.portrait, plan.legende = echelle, portrait, (colonnes, pt)
    e = carte.extent()
    b = emprise(objets, 0.0)
    plan.depasse = bool(b) and (b[0] < e.xMinimum() or b[1] < e.yMinimum() or b[2] > e.xMaximum() or b[3] > e.yMaximum())
    return plan


def exporter_pdf(plan, chemin):
    """PDF vectoriel ; le texte reste du texte."""
    r = QgsLayoutExporter.PdfExportSettings()
    r.dpi = 300
    r.textRenderFormat = Qgis.TextRenderFormat.AlwaysText
    r.rasterizeWholeImage = False
    r.forceVectorOutput = True
    if QgsLayoutExporter(plan).exportToPdf(str(chemin), r) != QgsLayoutExporter.ExportResult.Success:
        raise ErreurPlan("Le PDF ne peut pas être écrit. Fermez-le s'il est ouvert, puis recommencez.")


def image(plan, largeur_px):
    """Image de la page (aperçu)."""
    largeur_mm = plan.pageCollection().page(0).pageSize().width()
    return QgsLayoutExporter(plan).renderPageToImage(0, dpi=largeur_px * 25.4 / largeur_mm)


# ---------------------------------------------------------------- fenêtre
class _Apercu(QLabel):
    """Image gardée entière dans la place disponible."""

    def __init__(self):
        super().__init__()
        self._image = QPixmap()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(300, 240)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def montrer(self, pixmap):
        self._image = pixmap
        self._ajuster()

    def _ajuster(self):
        if self._image.isNull():
            self.clear()
        else:
            self.setPixmap(self._image.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._ajuster()


class FenetrePlan(QDialog):
    def __init__(self, magasin, filiere, commune, fonds, parent=None, differe=False):
        """differe : la fenêtre s'affiche d'abord, le plan se prépare ensuite."""
        super().__init__(parent)
        self.magasin, self.filiere, self.commune, self.fonds, self.plan = magasin, filiere, commune, list(fonds), None
        self.setWindowTitle("Imprimer le plan")
        self._dossier, self._numero, self._rendu = tempfile.TemporaryDirectory(prefix="schemanc_", ignore_cleanup_errors=True), 0, None
        self._reserve, self.fichier = {}, None      # fichier : PDF enregistré
        boite = QVBoxLayout(self)
        choix = QHBoxLayout()
        self.echelle = QComboBox()
        self.echelle.addItem("Automatique", 0)
        for e in ECHELLES:
            self.echelle.addItem(_fraction(e), e)
        self.format = QComboBox()
        self.format.addItem("A4 paysage", False)
        self.format.addItem("A4 portrait", True)
        for texte, w in (("Échelle :", self.echelle), ("Page :", self.format)):
            choix.addWidget(QLabel(texte))
            choix.addWidget(w)
        choix.addStretch()
        boite.addLayout(choix)
        self.apercu = _Apercu()
        boite.addWidget(self.apercu, 1)
        self.message = QLabel()
        self.message.setWordWrap(True)
        boite.addWidget(self.message)
        bas = QHBoxLayout()
        bas.addStretch()
        fermer = QPushButton("Fermer")
        fermer.clicked.connect(self.reject)
        self.enregistrer = QPushButton("Enregistrer en PDF…")
        self.enregistrer.setDefault(True)
        self.enregistrer.clicked.connect(self._demander)
        bas.addWidget(fermer)
        bas.addWidget(self.enregistrer)
        boite.addLayout(bas)
        self.resize(680, 560)
        self.echelle.currentIndexChanged.connect(self.actualiser)
        self.format.currentIndexChanged.connect(self.actualiser)
        if differe:
            self.enregistrer.setEnabled(False)
            self._dire("Préparation du plan…")
            self._depart = QTimer(self)
            self._depart.setSingleShot(True)
            self._depart.timeout.connect(self.actualiser)
            self._depart.start(100)
        else:
            self.actualiser()

    def _dire(self, texte, alerte=False):
        self.message.setStyleSheet("color: #b35900;" if alerte else "")
        self.message.setText(texte)

    @property
    def en_charge(self):
        """Un fond se charge encore."""
        return self._rendu is not None

    def _montrer(self):
        self.apercu.montrer(QPixmap.fromImage(image(self.plan, 1000 if self.plan.portrait else 1400)))

    def _dessiner(self):
        """Refait le plan et l'aperçu. Renvoie les fonds en ligne, qui restent à charger."""
        directs, en_ligne = separer(self.fonds)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.plan = faire_plan(self.magasin, self.filiere, self.commune, directs, self.echelle.currentData() or None, self.format.currentData(), self.fonds, self._reserve)
            self._montrer()
        except ErreurPlan as e:
            self.plan = None
            self.apercu.montrer(QPixmap())
            self._dire(str(e), True)
            return []
        finally:
            QApplication.restoreOverrideCursor()
        return en_ligne

    def _etat(self, manquants=()):
        if self.plan is None:
            return
        texte = "Échelle %s." % _fraction(self.plan.echelle)
        if self.en_charge:
            texte += " Chargement du fond affiché dans QGIS…"
        if manquants:
            texte += " Fond incomplet : %s." % ", ".join(manquants)
        if self.plan.depasse:
            texte += " Le dessin sort de la page : choisissez une échelle plus petite ou « Automatique »."
        self._dire(texte, self.plan.depasse or bool(manquants))

    def actualiser(self, *_a):
        """Le dessin s'affiche tout de suite ; les fonds en ligne arrivent ensuite, sans bloquer QGIS."""
        self._abandonner()
        en_ligne = self._dessiner()
        if en_ligne:
            self._rendu = charger_fond(self.plan, en_ligne, self._fond_pret)
        self._etat()
        self.enregistrer.setEnabled(self.plan is not None and not self.en_charge)

    def _fond_pret(self, image_, manquants):
        self._rendu = None
        self._numero += 1
        chemin = Path(self._dossier.name) / ("fond_%d.png" % self._numero)
        image_.save(str(chemin))
        poser_fond(self.plan, chemin)
        self._montrer()
        self._etat(manquants)
        self.enregistrer.setEnabled(self.plan is not None)

    def _abandonner(self):
        if self._rendu is not None:
            annuler_fond(self._rendu)
            self._rendu = None

    def done(self, resultat):
        if hasattr(self, "_depart"):
            self._depart.stop()
        self._abandonner()
        super().done(resultat)

    def _demander(self):
        reglages = QgsSettings()
        nom = "Filiere_%s.pdf" % re.sub(r'[\\/:*?"<>|]+', "_", str(self.filiere["v"].get("numero") or "plan"))
        propose = Path(reglages.value("schemanc/dossier", str(Path.home()))) / nom
        chemin = QFileDialog.getSaveFileName(self, "Enregistrer le plan", str(propose), "PDF (*.pdf)")[0]
        if not chemin:
            return
        if not chemin.lower().endswith(".pdf"):
            chemin += ".pdf"
            if Path(chemin).exists() and QMessageBox.question(self, "Enregistrer le plan", "Le fichier %s existe déjà. Le remplacer ?" % Path(chemin).name) != QMessageBox.StandardButton.Yes:
                return
        reglages.setValue("schemanc/dossier", str(Path(chemin).parent))
        self.enregistrer_pdf(chemin)

    def enregistrer_pdf(self, chemin):
        try:
            exporter_pdf(self.plan, chemin)
        except ErreurPlan as e:
            QMessageBox.warning(self, "Imprimer le plan", str(e))
            return
        self.fichier = Path(chemin)
        self.accept()
