# -*- coding: utf-8 -*-
"""Export et import Flash-ANC, en GML ou en GeoPackage. Le fichier reçu n'est jamais modifié."""
import contextlib
import datetime
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import uuid
from collections import Counter
from pathlib import Path

from osgeo import gdal, ogr, osr

from . import gestes
from .catalogue import AUTOUR, CONDUITE, CONTOUR, FAMILLES, FILIERE, FORMAT, LISTES, MODELE, OUVRAGES, RECENTES, REDACTEUR, SIGNES, TABLES

SQLITE = b"SQLite format 3\x00"
LIENS = ("id_debut", "id_fin")
_CACHE = {}


class ErreurEchange(Exception):
    """Message destiné à l'utilisateur."""


# ---------------------------------------------------------------- GDAL et convertisseurs de format/
@contextlib.contextmanager
def _gdal():
    """Exceptions de GDAL actives pendant l'appel, puis état d'avant : les autres plugins le partagent."""
    avant = [(m, m.GetUseExceptions()) for m in (gdal, ogr, osr)]
    for m, _e in avant:
        m.UseExceptions()
    try:
        yield
    finally:
        for m, actif in avant:
            (m.UseExceptions if actif else m.DontUseExceptions)()


def _charger(nom):
    spec = importlib.util.spec_from_file_location("schemanc_format_" + nom, str(FORMAT / (nom + ".py")))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _convertisseurs():
    """(gpkg_vers_gml, gml_vers_gpkg), sans trace dans sys.path ni sys.modules."""
    if "conv" not in _CACHE:
        chemins, autre = list(sys.path), sys.modules.pop("gpkg_vers_gml", None)
        try:
            vers_gml = sys.modules["gpkg_vers_gml"] = _charger("gpkg_vers_gml")   # gml_vers_gpkg l'importe sous ce nom
            _CACHE["conv"] = vers_gml, _charger("gml_vers_gpkg")
        finally:
            sys.path[:] = chemins
            sys.modules.pop("gpkg_vers_gml", None)
            if autre is not None:
                sys.modules["gpkg_vers_gml"] = autre
    return _CACHE["conv"]


def _champs():
    """{table: [(champ, conversion, obligatoire)]}, lu dans le modèle."""
    if "champs" not in _CACHE:
        types = {ogr.OFTInteger: int, ogr.OFTInteger64: int, ogr.OFTReal: float}
        ds = gdal.OpenEx(str(MODELE), gdal.OF_VECTOR | gdal.OF_READONLY)
        res = {}
        for table in TABLES:
            d = ds.GetLayerByName(table).GetLayerDefn()
            champs = [d.GetFieldDefn(i) for i in range(d.GetFieldCount())]
            res[table] = [(c.GetName(), types.get(c.GetType(), str), not c.IsNullable()) for c in champs]
        _CACHE["champs"] = res
    return _CACHE["champs"]


def _en_dossier(travail, echec):
    """travail(dossier temporaire) ; toute erreur devient ErreurEchange, le dossier est toujours effacé."""
    dossier = Path(tempfile.mkdtemp(prefix="schemanc_"))
    try:
        with _gdal():
            return travail(dossier)
    except ErreurEchange as e:
        message = str(e)
    except Exception as e:
        message = "%s : %s" % (echec, e)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
    raise ErreurEchange(message)


# ---------------------------------------------------------------- contrôles
def _nb(n, un, plusieurs):
    return un if n == 1 else plusieurs % n


def date_correcte(v):
    """Vrai si la date est vide, ou écrite AAAA-MM-JJ et réelle."""
    try:
        return not v or datetime.date.fromisoformat(str(v)).isoformat() == str(v)
    except ValueError:
        return False


def _hors_liste(o):
    """Champs de l'objet dont le code n'est pas dans la liste de Flash-ANC."""
    res = []
    for champ, v in o["v"].items():
        nom = o["table"] + ".type" if champ == "type" else "precision" if champ in ("precision_xy", "precision_z") else "materiau_conduite" if champ == "materiau" and o["table"] == CONDUITE else champ
        if nom in LISTES and v not in (None, "") and v not in dict(LISTES[nom]):
            res.append(champ)
    return res


def _bouts_libres(objets):
    """Nombre de conduites dont l'arrivée ne touche ni ouvrage ni autre conduite. Le départ est souvent la maison, qui n'est pas dessinée."""
    ouvrages = [o for o in objets if o["table"] in OUVRAGES]
    ids = {o["id"] for o in ouvrages}
    conduites = [o for o in objets if o["table"] == CONDUITE]
    a_juger = [k for k in conduites if not str(k["v"].get("type")).startswith("gaine")]    # une gaine part souvent de la maison

    def touche(k, lien, i):
        p = k["pts"][i]
        return (k["v"].get(lien) in ids or any(gestes.port_proche(o, p) is not None for o in ouvrages)
                or any(abs(p[0] - x) <= gestes.TOL_SOMMET and abs(p[1] - y) <= gestes.TOL_SOMMET for c in conduites if c is not k for x, y in c["pts"]))

    return sum(not touche(k, "id_fin", -1) for k in a_juger)


def _non_signee(filiere):
    """Flash-ANC exige l'organisme qui a dessiné et la date du dessin. Phrase qui dit quoi faire, ou None."""
    v = filiere["v"]
    manque = [nom for champ, nom in (("organisme", "l'organisme qui a dessiné"), ("date_dessin", "la date du dessin")) if not str(v.get(champ) or "").strip()]
    return "Il manque %s : c'est obligatoire. Ouvrez la fiche de la filière et cliquez « Signer »." % " et ".join(manque) if manque else None


def verifier(objets, filiere):
    """Phrases d'alerte à montrer avant l'export ; liste vide si tout va bien."""
    res, v = [], filiere["v"]
    commune = str(v.get("insee_commune") or "")
    if not commune:
        res.append("La commune manque.")
    elif not re.fullmatch(r"\d{5}|2[AB]\d{3}", commune):
        res.append("Le code commune « %s » est mal formé." % commune)
    if not v.get("nature_plan"):
        res.append("La nature du plan manque.")
    if _non_signee(filiere):
        res.append(_non_signee(filiere))
    if not all(date_correcte(o["v"].get("date_dessin")) for o in [filiere] + objets):
        res.append("Une date de dessin est mal écrite.")
    familles = [t for t, _n in FAMILLES]
    if not any(o["table"] in familles for o in objets):
        res.append("La filière ne contient aucun ouvrage.")
    hors = [(o, _hors_liste(o)) for o in [filiere] + objets]
    n = sum(1 for o, h in hors if o["table"] in OUVRAGES and ("type" in h or not o["v"].get("type")))
    if n:
        res.append(_nb(n, "1 ouvrage a un type hors liste.", "%d ouvrages ont un type hors liste."))
    n = sum(len(h) for _o, h in hors) - sum(1 for o, h in hors if o["table"] in OUVRAGES and "type" in h)
    if n:
        res.append(_nb(n, "1 autre valeur est hors liste.", "%d autres valeurs sont hors liste."))
    n = _bouts_libres(objets)
    if n:
        res.append(_nb(n, "1 conduite n'arrive sur rien.", "%d conduites n'arrivent sur rien."))
    return res + _avertir([filiere] + objets)


def _avertir(objets):
    """Les avertissements de Flash-ANC, regroupés : « Conduite : longueur nulle (2 cas). », sans les identifiants."""
    vers_gml = _convertisseurs()[0]
    geometrie = lambda o: ogr.CreateGeometryFromWkt(_wkt(o)) if o.get("anneaux") or o.get("pts") else None
    n = Counter()
    for phrase in vers_gml.avertissements([(o["table"], str(o["id"]), o["v"], geometrie(o)) for o in objets]):
        m = re.match(r"(.+?) [^ ]* : (.*)$", phrase)
        n["%s : %s" % (m.group(1).capitalize(), m.group(2)) if m else phrase] += 1
    return ["%s (%d cas)." % (p, k) if k > 1 else p + "." for p, k in n.items()]


def a_resigner(filiere, objets, moi, supprime=False):
    """True si la filière a été changée ici après sa signature : un objet signé par mon organisme à une date plus récente que celle de la filière, ou le
    même jour alors qu'elle porte un autre organisme. Un travail plus ancien que la signature de la filière n'est pas une modification.
    Une suppression ne laisse aucune signature : supprime la signale."""
    mien, v = str(moi.get("organisme") or ""), filiere["v"]
    le, sien = str(v.get("date_dessin") or ""), str(v.get("organisme") or "")
    apres = lambda jour: jour > le or (jour == le and sien != mien)
    if not mien:
        return supprime
    if supprime and apres(str(moi.get("date_dessin") or "")):
        return True
    return any(o["table"] in SIGNES and o["v"].get("organisme") == mien and apres(str(o["v"].get("date_dessin") or "")) for o in objets)


# ---------------------------------------------------------------- export
def _texte(v):
    """Texte accepté par XML, sans blancs autour ; None s'il ne reste rien."""
    return re.sub("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", str(v)).strip() or None


def _a_exporter(filiere, objets):
    """Copies sans parcelle, commentaires ni liens cassés, et les phrases qui le disent."""
    tous = [filiere] + objets
    ouvrages = {o["id"] for o in objets if o["table"] in OUVRAGES}
    parcelle = any(o["v"].get("idu") for o in tous)
    commentaires = sum(1 for o in tous if str(o["v"].get("commentaire") or "").strip())
    copies, liens = [], 0
    for o in tous:
        c = gestes.copie(o, idu=None, commentaire=None)
        for lien in LIENS:
            if c["v"].get(lien) and c["v"][lien] not in ouvrages:
                c["v"][lien] = None
                liens += 1
        copies.append(c)
    notes = ["La parcelle n'est pas transmise."] if parcelle else []
    if any(o["v"].get(REDACTEUR) for o in tous):
        notes.append("Le nom du technicien n'est pas transmis.")
    if commentaires:
        notes.append(_nb(commentaires, "1 commentaire n'est pas transmis.", "%d commentaires ne sont pas transmis."))
    if liens:
        notes.append(_nb(liens, "1 lien vers un ouvrage absent est retiré.", "%d liens vers des ouvrages absents sont retirés."))
    return copies, notes


def _wkt(o):
    xy = lambda l: ", ".join("%r %r" % (float(x), float(y)) for x, y in l)
    if "anneaux" in o:
        return "POLYGON (%s)" % ", ".join("(%s)" % xy(a) for a in o["anneaux"])
    return ("LINESTRING (%s)" if o["table"] == CONDUITE else "POINT (%s)") % xy(o["pts"])


def _ecrire_gpkg(cible, objets):
    """Copie neuve du modèle avec ces seuls objets."""
    champs = _champs()
    shutil.copyfile(MODELE, cible)
    ds = gdal.OpenEx(str(cible), gdal.OF_VECTOR | gdal.OF_UPDATE)
    ds.StartTransaction()
    for o in objets:
        couche = ds.GetLayerByName(o["table"])
        f = ogr.Feature(couche.GetLayerDefn())
        for nom, conversion, obligatoire in champs[o["table"]]:
            v = o["v"].get(nom)
            if v is not None:
                v = _texte(v) if conversion is str else conversion(v)
            if v is None and obligatoire:
                v = ""
            if v is not None:
                f.SetField(nom, v)
        f.SetGeometry(ogr.CreateGeometryFromWkt(_wkt(o)))
        couche.CreateFeature(f)
    ds.CommitTransaction()
    couche = f = ds = None


def _refus(erreur, intro):
    liste = erreur.args[0]
    suite = "" if len(liste) <= 5 else "\n… %d erreurs en tout." % len(liste)
    return ErreurEchange(intro + "\n" + "\n".join(liste[:5]) + suite)


def _produire_gml(source, cible):
    """Convertit, puis relit : un GML que le destinataire refuserait ne sort pas."""
    vers_gml, vers_gpkg = _convertisseurs()
    vers_gml.convertir(source, cible, "SchémANC")
    champs = {t: {n: (c, obl) for n, c, obl in l} for t, l in _champs().items()}
    listes = {nom: {code for code, _l in l} for nom, l in LISTES.items()}
    try:
        vers_gpkg.lire(cible, champs, listes)
    except vers_gpkg.Erreurs as e:
        raise _refus(e, "Le GML serait refusé par le destinataire. Corrigez d'abord la filière :")


def _controler_gml(filiere, copies):
    """Les refus les plus probables, dits simplement avant la conversion."""
    for champ, phrase in (("insee_commune", "La commune manque."), ("nature_plan", "La nature du plan manque.")):
        if not filiere["v"].get(champ):
            raise ErreurEchange(phrase)
    if not all(date_correcte(o["v"].get("date_dessin")) for o in copies):
        raise ErreurEchange("Une date de dessin est mal écrite : il faut AAAA-MM-JJ. Corrigez-la dans la table d'attributs.")
    if not all(re.fullmatch(r"[\w.\-]+", str(o["id"])) for o in copies):
        raise ErreurEchange("Un identifiant contient des caractères interdits en GML (accolade, espace…). Exportez en GeoPackage.")


def _controler_destination(magasin, chemin):
    travail = {c.source().split("|")[0] for c in magasin.couches.values()}
    if chemin.exists() and any(os.path.exists(s) and os.path.samefile(s, chemin) for s in travail):
        raise ErreurEchange("C'est votre fichier de travail. Choisissez un autre nom.")
    if any(Path(str(chemin) + s).exists() for s in ("-wal", "-journal")):
        raise ErreurEchange("Ce fichier est ouvert ailleurs. Fermez-le ou choisissez un autre nom.")


def _remplacer(source, chemin):
    """Met le fichier à sa place en une fois : un échec laisse l'ancien intact."""
    attente = chemin.with_name(".schemanc_%s.tmp" % uuid.uuid4().hex)
    try:
        shutil.copyfile(source, attente)
        os.replace(attente, chemin)
    except OSError:
        raise ErreurEchange("Impossible d'écrire %s. Fermez ce fichier ou choisissez un autre dossier." % chemin.name)
    finally:
        with contextlib.suppress(OSError):
            attente.unlink()


def exporter(magasin, filiere, chemin, sorte):
    """Écrit cette filière seule ; sorte = "gml" ou "gpkg". Renvoie {"ouvrages", "conduites", "autour", "notes"}."""
    if sorte not in ("gml", "gpkg"):
        raise ValueError(sorte)
    chemin = Path(chemin)
    actuelle = magasin.present(FILIERE, filiere["id"])
    if actuelle is None:
        raise ErreurEchange("Cette filière n'existe plus dans le fichier.")
    objets = magasin.objets(actuelle["id"])
    _controler_destination(magasin, chemin)
    if _non_signee(actuelle):
        raise ErreurEchange(_non_signee(actuelle))
    copies, notes = _a_exporter(actuelle, objets)
    travail_source = next(iter(magasin.couches.values())).source().split("|")[0]
    if plus_recent(travail_source):    # fichier de travail d'une version 1.x plus récente : ce que SchémANC ne connaît pas ne part pas, et c'est dit
        vers_gml = _convertisseurs()[0]
        champs, listes = vers_gml.modele_lu(MODELE)
        perdus, phrases = vers_gml.ignorer_inconnu([(o["table"], o["id"], o["v"]) for o in copies], champs, listes)
        partis = {i for i, champ in perdus if champ is None}
        copies = [o for o in copies if o["id"] not in partis]
        notes += ["Fichier d'une version de Flash-ANC plus récente que SchémANC : ce qui est inconnu n'est pas transmis."] + phrases
    if sorte == "gml":
        _controler_gml(actuelle, copies)

    def travail(dossier):
        produit = dossier / "filiere.gpkg"
        _ecrire_gpkg(produit, copies)
        if sorte == "gml":
            _produire_gml(produit, dossier / "filiere.gml")
            produit = dossier / "filiere.gml"
        _remplacer(produit, chemin)

    _en_dossier(travail, "L'export a échoué")
    n = Counter(o["table"] for o in objets)
    return {"ouvrages": sum(n[t] for t, _l in FAMILLES), "conduites": n[CONDUITE], "autour": n[AUTOUR], "notes": notes}


# ---------------------------------------------------------------- lecture
def _points(g, table):
    """{"pts": …} ou {"anneaux": …} en 2D ; None si la géométrie manque ou ne convient pas."""
    if g is None or g.IsEmpty():
        return None
    g = g.Clone()
    g.FlattenTo2D()
    forme = {CONTOUR: ogr.wkbPolygon, CONDUITE: ogr.wkbLineString}.get(table, ogr.wkbPoint)
    if g.GetGeometryType() in (ogr.wkbMultiPoint, ogr.wkbMultiLineString, ogr.wkbMultiPolygon) and g.GetGeometryCount() == 1:
        g = g.GetGeometryRef(0).Clone()
    if g.GetGeometryType() != forme:
        return None
    xy = lambda l: [(p[0], p[1]) for p in l.GetPoints()]
    if table == CONTOUR:
        anneaux = [xy(g.GetGeometryRef(i)) for i in range(g.GetGeometryCount())]
        anneaux = [a if a[0] == a[-1] else a + a[:1] for a in anneaux]
        return {"anneaux": anneaux} if all(len(a) >= 4 for a in anneaux) else None
    pts = xy(g)
    return {"pts": pts} if len(pts) >= (2 if table == CONDUITE else 1) else None


def _objets_du_gpkg(chemin, notes):
    """Tous les objets du fichier, avec les seuls champs du modèle."""
    try:
        ds = gdal.OpenEx(str(chemin), gdal.OF_VECTOR | gdal.OF_READONLY)
    except RuntimeError:
        raise ErreurEchange("Ce fichier est abîmé, ou ce n'est pas un GeoPackage Flash-ANC.")
    manque = [t for t in TABLES if t != AUTOUR and ds.GetLayerByName(t) is None]
    if manque:
        raise ErreurEchange("Ce GeoPackage n'est pas un fichier Flash-ANC : la table « %s » manque." % manque[0])
    if ds.GetLayerByName(AUTOUR) is None:
        notes.append("Fichier d'avant la version 0.2 : il ne décrit pas ce qui entoure l'installation.")
    objets, inconnus, perdus, illisibles = [], set(), 0, 0
    for table in TABLES:
        couche = ds.GetLayerByName(table)
        if couche is None:
            continue
        scr = couche.GetSpatialRef()
        if scr is None or scr.GetAuthorityCode(None) != "2154":
            raise ErreurEchange("Ce fichier n'est pas en Lambert 93 (EPSG:2154).")
        d = couche.GetLayerDefn()
        presents = {d.GetFieldDefn(i).GetName() for i in range(d.GetFieldCount())}
        inconnus |= presents - {n for n, _c, _o in _champs()[table]} - {REDACTEUR}
        for f in couche:
            v = {}
            for nom, conversion, obligatoire in _champs()[table]:
                x = f.GetField(nom) if nom in presents and f.IsFieldSetAndNotNull(nom) else None
                if x is not None:
                    try:
                        x = conversion(x)
                    except (ValueError, TypeError):
                        x, illisibles = None, illisibles + 1
                if x in (None, "") and nom in ("id", "type"):
                    raise ErreurEchange("Un objet de la table « %s » n'a pas de %s." % (table, "type" if nom == "type" else "identifiant"))
                v[nom] = "" if x is None and obligatoire else x
            forme = _points(f.GetGeometryRef(), table)
            if forme is None:
                perdus += 1
            else:
                objets.append(dict(table=table, id=v["id"], v=v, **forme))
    if inconnus:
        notes.append("Des champs inconnus ne sont pas repris : %s." % ", ".join(sorted(inconnus)))
    if perdus:
        notes.append(_nb(perdus, "1 objet sans position correcte est ignoré.", "%d objets sans position correcte sont ignorés."))
    if illisibles:
        notes.append(_nb(illisibles, "1 valeur illisible est ignorée.", "%d valeurs illisibles sont ignorées."))
    return objets


def _lots(objets, notes):
    """Range les objets par filière."""
    if any(n > 1 for n in Counter(o["id"] for o in objets).values()):
        raise ErreurEchange("Ce fichier donne le même identifiant à plusieurs objets.")
    lots = {o["id"]: {"filiere": o, "objets": []} for o in objets if o["table"] == FILIERE}
    if not lots:
        raise ErreurEchange("Ce fichier ne contient aucune filière.")
    lot_de, orphelins = {}, 0
    for o in objets:   # les contours viennent en dernier : leur ouvrage est déjà rangé
        if o["table"] == FILIERE:
            continue
        lot = lot_de.get(o["v"]["id_ouvrage"]) if o["table"] == CONTOUR else lots.get(o["v"]["id_filiere"])
        if lot is None:
            orphelins += 1
        else:
            lot["objets"].append(o)
            lot_de[o["id"]] = lot
    if orphelins:
        notes.append(_nb(orphelins, "1 objet sans filière est ignoré.", "%d objets sans filière sont ignorés."))
    for lot in lots.values():
        lot["notes"] = list(notes)
        ouvrages = {o["id"] for o in lot["objets"] if o["table"] in OUVRAGES}
        n = sum(1 for o in lot["objets"] for l in LIENS if o["v"].get(l) and o["v"][l] not in ouvrages)
        if n:
            lot["notes"].append(_nb(n, "1 lien mène à un ouvrage absent.", "%d liens mènent à des ouvrages absents."))
        n = sum(len(_hors_liste(o)) for o in [lot["filiere"]] + lot["objets"])
        if n:
            lot["notes"].append(_nb(n, "1 valeur hors liste est gardée.", "%d valeurs hors liste sont gardées."))
    return list(lots.values())


def _non_decrit(chemin, vers_gml):
    """(tables, champs) qu'un GeoPackage reçu n'a pas parce qu'il date d'une version plus ancienne."""
    tables, champs = vers_gml.apports_apres("0.0")
    try:
        ds = gdal.OpenEx(str(chemin), gdal.OF_VECTOR | gdal.OF_READONLY)
    except RuntimeError:
        return set(), set()    # la lecture qui suit dira que le fichier est abîmé
    filieres = ds.GetLayerByName(FILIERE)
    if filieres is None:
        return set(), set()
    d = filieres.GetLayerDefn()
    presents = {d.GetFieldDefn(i).GetName() for i in range(d.GetFieldCount())}
    return {t for t in tables if ds.GetLayerByName(t) is None}, champs - presents


def _plus_recent(chemin, vers_gml):
    """True pour un GeoPackage d'une version 1.x plus récente. Une version majeure plus récente est refusée."""
    try:
        ds = gdal.OpenEx(str(chemin), gdal.OF_VECTOR | gdal.OF_READONLY)
    except RuntimeError:
        return False    # la lecture qui suit dira que le fichier est abîmé
    try:
        return vers_gml.plus_recente(vers_gml.version_gpkg(ds))
    except vers_gml.Refus:
        raise ErreurEchange("Ce fichier vient d'une version majeure plus récente de Flash-ANC : mettez SchémANC à jour.")


def plus_recent(chemin):
    """True si ce GeoPackage est d'une version 1.x plus récente que SchémANC ; ErreurEchange pour une version majeure plus récente."""
    return _plus_recent(chemin, _convertisseurs()[0])


def _lire(chemin, dossier):
    copie, notes, ignores = dossier / "recu.gpkg", [], []
    with open(chemin, "rb") as f:
        debut = f.read(len(SQLITE))
    vers_gml, vers_gpkg = _convertisseurs()
    if debut == SQLITE:
        # lecture d'une copie : SQLite ne crée alors ni -wal ni -shm à côté du fichier reçu
        for suite in ("", "-wal", "-journal"):
            if os.path.exists(str(chemin) + suite):
                shutil.copyfile(str(chemin) + suite, str(copie) + suite)
        non_decrit, recente = _non_decrit(copie, vers_gml), _plus_recent(copie, vers_gml)
    else:
        brut = chemin.read_bytes()
        if not brut.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<") or b"\x00" in brut:
            raise ErreurEchange("Ce fichier n'est ni un GML ni un GeoPackage Flash-ANC.")
        infos = {}
        try:
            vers_gpkg.convertir(chemin, copie, MODELE, nouveautes=notes, ignores=ignores, fichier=infos)
        except vers_gpkg.Erreurs as e:
            raise _refus(e, "Ce GML n'est pas un fichier Flash-ANC correct :")
        except RuntimeError as e:
            if "UNIQUE" not in str(e):
                raise
            raise ErreurEchange("Ce fichier donne le même identifiant à plusieurs objets.")
        if infos.get("version") in vers_gml.LISIBLES:
            notes.append("Fichier de la version %s de Flash-ANC." % infos["version"])
        non_decrit, recente = vers_gml.apports_apres(infos.get("version")), False    # le GML plus récent est trié à la conversion
    objets = _objets_du_gpkg(copie, notes)
    if recente:    # GeoPackage d'une version 1.x plus récente : ce qui est inconnu est ignoré, et gardé ici
        champs, listes = vers_gml.modele_lu(MODELE)
        perdus, phrases = vers_gml.ignorer_inconnu([(o["table"], o["id"], o["v"]) for o in objets], champs, listes)
        ignores += perdus
        partis = {i for i, c in perdus if c is None}
        objets = [o for o in objets if o["id"] not in partis]
        notes += ["Fichier d'une version de Flash-ANC plus récente que SchémANC : ce qui est inconnu n'est pas repris."] + phrases
    notes += _avertir(objets)
    lots = _lots(objets, notes)
    for lot in lots:
        lot["ignores"] = ignores     # ce qu'une version plus récente apporte et qui n'a pas été lu : rien ne sera supprimé
        lot["non_decrit"] = non_decrit     # ce que la version du fichier ne sait pas décrire : rien ne sera supprimé non plus
    return lots


def lire(chemin):
    """GML ou GeoPackage -> [{"filiere", "objets", "notes"}], un lot par filière, identifiants gardés."""
    chemin = Path(chemin)
    if not chemin.is_file():
        raise ErreurEchange("Fichier introuvable : %s" % chemin)
    return _en_dossier(lambda dossier: _lire(chemin, dossier), "Impossible de lire ce fichier")


# ---------------------------------------------------------------- import
def deja_la(magasin, lot):
    return magasin.present(FILIERE, lot["filiere"]["id"]) is not None


def meme_numero(magasin, lot):
    """La seule filière du fichier de travail qui porte le même numéro et la même commune, sous un autre identifiant ; None sinon."""
    cle = lambda o: tuple(str(o["v"].get(k) or "").strip().upper() for k in ("numero", "insee_commune"))
    voulu = cle(lot["filiere"])
    if not all(voulu) or deja_la(magasin, lot):
        return None
    trouvees = [f for f in magasin.filieres() if cle(f) == voulu]
    return trouvees[0] if len(trouvees) == 1 else None


def rattacher(lot, ident):
    """La filière reçue prend l'identifiant de la filière locale reconnue par son numéro."""
    ancien = lot["filiere"]["id"]
    lot["ignores"] = [(ident if i == ancien else i, champ) for i, champ in lot.get("ignores") or []]
    lot["filiere"]["id"] = lot["filiere"]["v"]["id"] = ident
    for o in lot["objets"]:
        if "id_filiere" in o["v"]:
            o["v"]["id_filiere"] = ident


def _projete(o):
    return o["v"].get("etat_service") == "projete"


def _garder_l_existant(avant, apres, lot):
    """Un objet projeté ne remplace ni ne supprime un objet existant ; ce que la lecture a ignoré, ou que la version du fichier
    ne sait pas décrire, n'est pas absent. Renvoie les clés de avant à ne pas supprimer, et complète apres avec ce qui est gardé tel quel."""
    ignores = lot.get("ignores") or []
    tables, champs = lot.get("non_decrit") or ((), ())
    projet = any(_projete(o) for o in lot["objets"])
    for ident, champ in ignores:     # une valeur ou un lien non lu : ce qui est ici reste
        for cle, o in apres.items():
            if champ and cle[1] == ident and cle in avant:
                o["v"][champ] = avant[cle]["v"].get(champ)
    for cle, o in apres.items():    # un champ que la version du fichier n'a pas reste vide : la valeur d'ici reste
        for champ in champs:
            if cle in avant and champ in avant[cle]["v"] and o["v"].get(champ) in (None, ""):
                o["v"][champ] = avant[cle]["v"][champ]
    hors = {cle for cle in avant if cle[0] in tables and cle not in apres}
    partis = {cle[1] for cle in hors}
    for cle, o in apres.items():    # une conduite d'ici reliée à un objet que le fichier ne peut pas décrire le reste
        if cle[0] == CONDUITE and cle in avant:
            for lien in LIENS:
                if not o["v"].get(lien) and avant[cle]["v"].get(lien) in partis:
                    o["v"][lien] = avant[cle]["v"][lien]
    non_lus = {ident for ident, champ in ignores if champ is None}
    if not projet and not non_lus and not hors:
        return set()
    existants = {cle for cle, o in avant.items() if cle[0] not in (FILIERE, CONTOUR) and not _projete(o)}
    remplaces = {cle for cle in existants if projet and cle in apres and _projete(apres[cle])}
    absents = {cle for cle in avant if cle[0] not in (FILIERE, CONTOUR) and cle not in apres and (cle[1] in non_lus or projet and cle in existants)} | hors
    for cle in remplaces:
        apres[cle] = gestes.copie(avant[cle])
    intacts = {c[1] for c in remplaces}
    for cle in [c for c, o in apres.items() if c[0] == CONTOUR and o["v"].get("id_ouvrage") in intacts and c not in avant]:
        del apres[cle]      # le contour d'un projet ne s'ajoute pas à un ouvrage existant
    apportes = {o["v"].get("id_ouvrage") for c, o in apres.items() if c[0] == CONTOUR}     # un contour redessiné remplace l'ancien
    gardes = {c[1] for c in absents} | ({c[1] for c in existants} if projet else set())
    for cle, o in avant.items():     # les contours suivent leur ouvrage
        if cle[0] == CONTOUR:
            ouvrage = o["v"].get("id_ouvrage")
            if ouvrage in intacts or (cle not in apres and ouvrage in gardes and ouvrage not in apportes):
                absents.add(cle)
                apres.pop(cle, None)
    if projet:
        for cle in [c for c in avant if c[0] == FILIERE and c in apres]:     # la filière d'ici reste ; le fichier ne fait que la compléter
            recue = apres[cle]["v"]
            apres[cle] = gestes.copie(avant[cle], **{k: x for k, x in recue.items() if x not in (None, "") and avant[cle]["v"].get(k) in (None, "")})
    n = len(remplaces) + len([c for c in absents if c[0] != CONTOUR])
    if n:
        pourquoi = "le fichier contient un projet" if projet else "le fichier a des éléments que SchémANC ne lit pas" if non_lus else "sa version de Flash-ANC ne les décrit pas"
        lot["notes"].append(_nb(n, "1 objet existant gardé : %s." % pourquoi, "%%d objets existants gardés : %s." % pourquoi))
    return absents


def ops_import(magasin, lot, remplacer=False):
    """Opérations pour magasin.appliquer : crée la filière du lot, ou remplace celle qui porte le même identifiant."""
    ident = lot["filiere"]["id"]
    ancienne = magasin.present(FILIERE, ident)
    if ancienne and not remplacer:
        raise ErreurEchange("Cette filière est déjà dans votre fichier.")
    avant = {(o["table"], o["id"]): o for o in [ancienne] + magasin.objets(ident)} if ancienne else {}
    apres = {(o["table"], o["id"]): gestes.copie(o) for o in [lot["filiere"]] + lot["objets"]}
    if any(cle not in avant and magasin.present(*cle) for cle in apres):
        raise ErreurEchange("Import impossible : un identifiant de ce fichier est déjà pris dans votre fichier.")
    gardes = _garder_l_existant(avant, apres, lot) if ancienne else set()
    for cle, o in apres.items():    # la parcelle et les commentaires ne voyagent pas : ceux déjà saisis ici restent
        for champ in ("idu", "commentaire"):
            if cle in avant and not o["v"].get(champ) and avant[cle]["v"].get(champ):
                o["v"][champ] = avant[cle]["v"][champ]
        if cle in avant and cle[0] in SIGNES:    # le nom du technicien non plus : il reste si l'objet n'a pas été resigné ailleurs
            a = avant[cle]["v"]
            o["v"][REDACTEUR] = a.get(REDACTEUR) if all(a.get(k) == o["v"].get(k) for k in RECENTES) else None
    # un objet présent des deux côtés est MODIFIÉ : « supprimer puis créer » le même identifiant ne s'annulerait pas
    rang = {CONTOUR: 0, CONDUITE: 1}
    partent = sorted((c for c in avant if c not in apres and c not in gardes), key=lambda c: rang.get(c[0], 2))
    disparus = {c[1] for c in partent}
    for cle in list(apres) + [c for c in gardes if c not in apres]:     # aucune conduite ne pointe vers un objet qui part
        if cle[0] == CONDUITE:
            o = apres.get(cle) or avant[cle]
            morts = [k for k in LIENS if o["v"].get(k) in disparus]
            if morts:
                apres[cle] = gestes.copie(o, **dict.fromkeys(morts))
    return [(avant[c], None) for c in partent] + [(avant.get(c), o) for c, o in apres.items()]
