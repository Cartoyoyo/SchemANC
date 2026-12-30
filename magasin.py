# -*- coding: utf-8 -*-
"""Seul endroit du plugin qui écrit dans le GeoPackage de travail. Un geste touche plusieurs tables : tout passe, ou rien.

L'annulation de QGIS travaille couche par couche : elle ne peut pas défaire un ouvrage et ses conduites ensemble. Le magasin a donc la sienne.
"""
import re

from qgis.core import NULL, QgsFeature, QgsField, QgsFeatureRequest, QgsGeometry, QgsPointXY
from qgis.PyQt.QtCore import QMetaType, QObject, pyqtSignal

from .catalogue import CONDUITE, CONTOUR, FILIERE, OUVRAGES, RECENTES, REDACTEUR, SIGNES, TABLES


TEXTE = QMetaType.Type.QString


class ErreurMagasin(Exception):
    """Message destiné à l'utilisateur."""


def _vide(table, champ):
    """Valeur vide à écrire. Le modèle 0.3 refuse NULL pour l'organisme et la date de la filière : un ancien fichier importé reste vide jusqu'à sa signature."""
    return "" if table == FILIERE and champ in RECENTES else NULL


def _valeur(v):
    if v is None or v == NULL or (hasattr(v, "isNull") and v.isNull()):
        return None
    return v


class Magasin(QObject):
    change = pyqtSignal()          # les données ont changé (geste, annulation, import)
    MAX = 100

    def __init__(self, couches, parent=None):
        """couches : {nom de table: QgsVectorLayer} pour toutes les tables de TABLES, sur le même GeoPackage."""
        super().__init__(parent)
        manque = [t for t in TABLES if t not in couches]
        if manque:
            raise ErreurMagasin("Tables absentes du fichier : %s." % ", ".join(manque))
        self.couches = couches
        self._avant, self._apres = [], []
        self._completer()

    def _completer(self, tables=SIGNES):
        """Ajoute les colonnes de la signature qui manquent. Rien d'autre ne change dans le fichier."""
        for t in tables:
            if t in SIGNES:
                self._completer_table(self.couches[t])

    @staticmethod
    def _completer_table(c):
        manque = [n for n in RECENTES + [REDACTEUR] if c.fields().indexOf(n) < 0]
        if not manque or c.isEditable():
            return
        c.dataProvider().addAttributes([QgsField(n, TEXTE) for n in manque])
        c.dataProvider().clearErrors()      # fichier en lecture seule : le premier geste le dira
        c.updateFields()

    # ------------------------------------------------------------ lecture
    def _objet(self, table, f):
        noms = [c.name() for c in f.fields()]
        v = {n: _valeur(f[n]) for n in noms if n != "fid"}
        v.update({n: None for n in RECENTES if v.get(n) == ""})
        o, g = {"table": table, "id": v.get("id"), "v": v}, f.geometry()
        xy = lambda l: [(p.x(), p.y()) for p in l]
        if table == CONTOUR:
            poly = g.asMultiPolygon()[0] if g.isMultipart() else g.asPolygon()
            o["anneaux"] = [xy(a) for a in poly]
        elif table == CONDUITE:
            o["pts"] = xy(g.asMultiPolyline()[0] if g.isMultipart() else g.asPolyline())
        else:
            p = g.asMultiPoint()[0] if g.isMultipart() else g.asPoint()
            o["pts"] = [(p.x(), p.y())]
        return o

    def _lire(self, table, champ=None, valeurs=()):
        q = QgsFeatureRequest()
        if champ:
            if not valeurs:
                return []
            q.setFilterExpression('"%s" IN (%s)' % (champ, ", ".join("'%s'" % str(x).replace("'", "''") for x in valeurs)))
        return [self._objet(table, f) for f in self.couches[table].getFeatures(q) if f.hasGeometry()]

    def filieres(self):
        """Toutes les filières, triées par numéro (F-2 avant F-10)."""
        cle = lambda o: [(0, int(m), "") if m.isdigit() else (1, 0, m.lower()) for m in re.split(r"(\d+)", str(o["v"].get("numero") or "")) if m]
        return sorted(self._lire(FILIERE), key=cle)

    def objets(self, filiere):
        """Ouvrages, éléments autour, conduites et contours d'une filière."""
        res = [o for t in OUVRAGES + [CONDUITE] for o in self._lire(t, "id_filiere", [filiere])]
        return res + self._lire(CONTOUR, "id_ouvrage", [o["id"] for o in res])

    def present(self, table, ident):
        l = self._lire(table, "id", [ident])
        return l[0] if l else None

    # ------------------------------------------------------------ écriture
    def _fid(self, couche, ident):
        q = QgsFeatureRequest().setFilterExpression("\"id\" = '%s'" % str(ident).replace("'", "''"))
        q.setNoAttributes()
        return next((f.id() for f in couche.getFeatures(q)), None)

    def _geometrie(self, o):
        pt = lambda l: [QgsPointXY(*p) for p in l]
        if "anneaux" in o:
            return QgsGeometry.fromPolygonXY([pt(a) for a in o["anneaux"]])
        return QgsGeometry.fromPolylineXY(pt(o["pts"])) if o["table"] == CONDUITE else QgsGeometry.fromPointXY(QgsPointXY(*o["pts"][0]))

    def _ecrire(self, avant, apres):
        """Une opération sur une table. Lève ErreurMagasin si la base refuse."""
        o = apres or avant
        couche = self.couches[o["table"]]
        fournisseur = couche.dataProvider()
        fournisseur.clearErrors()
        champs = couche.fields()
        if avant is None:
            f = QgsFeature(champs)
            f.setGeometry(self._geometrie(apres))
            for i, c in enumerate(champs):
                if c.name() != "fid":
                    x = apres["v"].get(c.name())
                    if x is not None or _vide(o["table"], c.name()) == "":
                        f[i] = "" if x is None else x
            ok, _l = fournisseur.addFeatures([f])
        else:
            fid = self._fid(couche, avant["id"])
            if fid is None:
                raise ErreurMagasin("Un objet n'existe plus dans le fichier.")
            if apres is None:
                ok = fournisseur.deleteFeatures([fid])
            else:
                dif = {champs.indexOf(c): (_vide(o["table"], c) if x is None else x) for c, x in apres["v"].items() if avant["v"].get(c) != x and champs.indexOf(c) >= 0}
                ok = not dif or fournisseur.changeAttributeValues({fid: dif})
                if ok and (avant.get("pts"), avant.get("anneaux")) != (apres.get("pts"), apres.get("anneaux")):
                    ok = fournisseur.changeGeometryValues({fid: self._geometrie(apres)})
        if not ok or fournisseur.hasErrors():
            cause = " ".join(fournisseur.errors())
            vide = re.search(r"NOT NULL constraint failed: \w+\.(\w+)", cause)
            raise ErreurMagasin("Le champ « %s » est obligatoire." % vide.group(1) if vide else "Le fichier refuse l'écriture : %s" % (cause or "il est peut-être ouvert ailleurs."))

    def _passer(self, ops):
        tables = {(a or b)["table"] for a, b in ops}
        ouvertes = [self.couches[t].name() for t in tables if self.couches[t].isEditable()]
        if ouvertes:
            raise ErreurMagasin("Terminez d'abord l'édition de la couche « %s » dans QGIS." % ouvertes[0])
        self._completer(tables)
        faits = []
        try:
            for a, b in ops:
                self._ecrire(a, b)
                faits.append((a, b))
        except Exception:
            for a, b in reversed(faits):
                self._ecrire(b, a)
            raise
        finally:
            for t in tables:
                self.couches[t].updateExtents()
                self.couches[t].triggerRepaint()

    def appliquer(self, ops, libelle):
        """Écrit un geste et l'ajoute à l'historique. Renvoie False s'il n'y a rien à faire."""
        ops = [(a, b) for a, b in ops if a != b]
        if not ops:
            return False
        self._passer(ops)
        self._avant.append((libelle, ops))
        del self._avant[:-self.MAX]
        self._apres.clear()
        self.change.emit()
        return True

    def _intact(self, attendu, o):
        """L'objet du fichier est-il encore celui que le geste a laissé ? (il a pu être changé dans la table d'attributs)"""
        actuel = self.present(o["table"], o["id"])
        if attendu is None or actuel is None:
            return attendu is None and actuel is None
        # un texte vide et une valeur absente se valent : la base rend l'un pour l'autre
        proche = lambda a, b: a == b or a in (None, "") and b in (None, "") or (isinstance(a, float) or isinstance(b, float)) and None not in (a, b) and abs(a - b) < 1e-6
        plat = lambda x: [z for l in (x.get("anneaux") or [x["pts"]]) for p in l for z in p]
        g, h = plat(actuel), plat(attendu)
        return len(g) == len(h) and all(abs(a - b) < 1e-4 for a, b in zip(g, h)) and all(proche(actuel["v"].get(c), x) for c, x in attendu["v"].items())

    def _rejouer(self, pile, autre, sens):
        if not pile:
            return None
        libelle, ops = pile[-1]
        faire = [(b, a) for a, b in reversed(ops)] if sens < 0 else ops
        if not all(self._intact(a, a or b) for a, b in faire):
            self._avant.clear()
            self._apres.clear()
            self.change.emit()
            raise ErreurMagasin("Le dessin a été changé ailleurs : ce geste ne peut plus être annulé ou rétabli.")
        self._passer(faire)
        autre.append(pile.pop())
        self.change.emit()
        return libelle

    def annuler(self):
        """Libellé du geste défait, ou None."""
        return self._rejouer(self._avant, self._apres, -1)

    def retablir(self):
        return self._rejouer(self._apres, self._avant, 1)

    @property
    def peut_annuler(self):
        return self._avant[-1][0] if self._avant else None

    @property
    def peut_retablir(self):
        return self._apres[-1][0] if self._apres else None
