# -*- coding: utf-8 -*-
"""Gestes sur la carte : choisir, déplacer, tourner, poser, tracer. L'outil lit les objets et émet des gestes ; il n'écrit rien.

L'aperçu montre le résultat exact du geste : il vient des mêmes fonctions de gestes.py que l'écriture.
"""
import math
from pathlib import Path

from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsPointXY, QgsProject
from qgis.gui import QgsMapCanvasItem, QgsMapTool
from qgis.PyQt.QtCore import QEvent, QPointF, QRectF, Qt, pyqtSignal
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen, QPolygonF

from . import gestes as g
from .catalogue import CONDUITE, CONTOUR, ETAT_POSE, TYPES, type_de

COULEURS = {"eaux_usees": "#d10000", "eaux_pluviales": "#0050d8", "tranchee_drainante": "#1e88e5", "drain_ep": "#1e88e5", "epandage_ep": "#00a0b0", "tranchee_filtrante_traitement": "#2e8b2e", "tranchee_filtrante": "#2e8b2e"}
VIOLET, ORANGE, BLEU, ROUGE = "#7b2fbf", "#e07b00", "#2a6a9e", "#d10000"
PORTEE = 12      # pixels : distance d'accroche et de clic
GLISSE = 5       # pixels : en dessous, un appui reste un clic
POIGNEE = 26     # pixels entre le bord de l'ouvrage et la poignée de rotation


class Calque(QgsMapCanvasItem):
    """Tout ce que l'outil dessine par-dessus la carte."""

    def __init__(self, outil):
        super().__init__(outil.canvas())
        self.outil = outil
        self.setZValue(100)

    def boundingRect(self):
        c = self.outil.canvas()
        return QRectF(0, 0, c.width(), c.height())

    def updatePosition(self):
        self.setPos(QPointF(0, 0))
        self.update()

    def paint(self, peintre, _option=None, _widget=None):
        peintre.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.outil.peindre(peintre)


class OutilDessin(QgsMapTool):
    choisi = pyqtSignal(object)         # identifiant ou None
    geste = pyqtSignal(object, str, object)     # opérations, libellé, identifiant de l'objet visé (None : celui qui est créé)
    point = pyqtSignal(float, float)    # mode « point » : position de la nouvelle filière, en Lambert 93
    filiere_visee = pyqtSignal(str)     # mode « effacer » : clic sur le repère d'une filière
    filiere_cliquee = pyqtSignal(str)   # mode « choisir » : filière à mettre en cours
    abandon = pyqtSignal()      # mode « choisir » : Échap
    aide = pyqtSignal(str)
    annuler = pyqtSignal()
    retablir = pyqtSignal()

    def __init__(self, canvas):
        super().__init__(canvas)
        self.mode, self.type, self.etat, self.filiere = "selection", None, ETAT_POSE, None
        self.objets, self.sel = [], None
        self._trace, self._souris, self._accroche = [], None, None
        self._maison = QIcon(str(Path(__file__).parent / "icones" / "filiere_clair.svg")).pixmap(96, 96)
        self._appui, self._glisse, self._apercu, self._muet, self._pan = None, None, [], False, False
        self._porte = None      # ouvrage emmené par le bout de conduite qu'on tire
        self.reperes = {}      # {identifiant: position} de toutes les filières
        self.trouver = None      # fonction (point, tolérance) : filière dessinée sous le point, ou None
        self.confirmer = None      # fonction (x, y) : faux, on ne dessine pas là (« nouvelle filière ou existante ? »)
        self._icones, self._cible = {}, None      # _cible : objet sous la souris en mode « effacer »
        self._vers = self._depuis = None
        self.calque = Calque(self)
        self.calque.hide()
        canvas.destinationCrsChanged.connect(self._reperes)
        self._reperes()

    # ------------------------------------------------------------ vie de l'outil
    def fermer(self):
        """À appeler quand le plugin se décharge."""
        self.canvas().destinationCrsChanged.disconnect(self._reperes)
        self.canvas().scene().removeItem(self.calque)
        self.calque = None

    def activate(self):
        super().activate()
        self.canvas().installEventFilter(self)
        self.calque.show()
        self._dire()

    def deactivate(self):
        self.canvas().removeEventFilter(self)
        self._oublier()
        if self.calque:
            self.calque.hide()
        super().deactivate()

    def eventFilter(self, _o, e):
        """Ctrl+Z, Suppr et Échap viennent ici tant que l'outil est actif, avant les raccourcis de QGIS."""
        if e.type() == QEvent.Type.ShortcutOverride and self._raccourci(e):
            e.accept()
            return True
        return False

    def _reperes(self):
        l93, carte = QgsCoordinateReferenceSystem("EPSG:2154"), self.canvas().mapSettings().destinationCrs()
        self._vers = QgsCoordinateTransform(carte, l93, QgsProject.instance())
        self._depuis = QgsCoordinateTransform(l93, carte, QgsProject.instance())

    def regler(self, mode, type_=None):
        """mode : selection, choisir (une filière), ouvrage, conduite, effacer ou point ; type_ : (table, code)."""
        self.mode, self.type = mode, type_
        self._oublier()
        self.setCursor(Qt.CursorShape.ArrowCursor if mode == "selection" else Qt.CursorShape.CrossCursor)
        self._dire()

    def charger(self, filiere, objets):
        """Objets de la filière courante, après chaque changement."""
        self.filiere, self.objets = filiere, objets
        if self.sel and not self._objet(self.sel):
            self.choisir(None)
        self._oublier(garder_trace=True)

    def choisir(self, ident):
        if ident != self.sel:
            self.sel = ident
            self.choisi.emit(ident)
        self._dire()
        self.redessiner()

    def _oublier(self, garder_trace=False):
        if not garder_trace:
            self._trace = []
        self._appui, self._glisse, self._apercu, self._accroche, self._pan, self._cible = None, None, [], None, False, None
        self._porte = None
        self.redessiner()

    def redessiner(self):
        if self.calque:
            self.calque.update()

    def _objet(self, ident):
        return next((o for o in self.objets if o["id"] == ident), None)

    def _dire(self, texte=None):
        if texte is None:
            o = self._objet(self.sel)
            nom = TYPES[self.type].court if self.type in TYPES else ""
            texte = {
                "point": "Cliquez l'emplacement de la filière sur la carte.",
                "choisir": "Cliquez le rond ou un ouvrage de la filière voulue. Échap : abandonner.",
                "effacer": "Cliquez l'ouvrage, la conduite ou le rond d'une filière à effacer. Ctrl+Z : annuler.",
                "ouvrage": "Cliquez pour poser : %s." % nom if nom else "Choisissez un ouvrage dans le panneau.",
                "conduite": ("Cliquez les coudes, puis l'arrivée. Clic droit : terminer. Retour arrière : enlever un point. Échap : abandonner." if self._trace
                             else "Cliquez le départ : %s. Tracez dans le sens de l'eau." % nom if nom else "Choisissez une conduite dans le panneau."),
            }.get(self.mode) or ("Cliquez un ouvrage ou une conduite. Glissez le fond pour déplacer la carte." if o is None
                                 else "Glissez un point pour le déplacer : au bout relié, l'ouvrage suit (Maj : détacher). Double-clic : ajouter un coude. Clic droit sur un coude : l'enlever." if o["table"] == CONDUITE
                                 else "Glissez pour déplacer : les conduites suivent. Suppr pour effacer.")
        self.aide.emit(texte)

    # ------------------------------------------------------------ repères
    def _l93(self, pos):
        p = self._vers.transform(self.toMapCoordinates(pos))
        return p.x(), p.y()

    def _ecran(self, xy):
        p = self.calque.toCanvasCoordinates(self._depuis.transform(QgsPointXY(*xy)))
        return QPointF(p.x(), p.y())

    def _metres(self, pixels=PORTEE):
        """Longueur en mètres, au milieu de la carte, d'un nombre de pixels."""
        c = self.canvas().rect().center()
        a, b = self._l93(c), self._l93(c + type(c)(100, 0))
        return math.dist(a, b) * pixels / 100

    def _poignee(self, o):
        """Position à l'écran de la poignée de rotation."""
        c, h = self._ecran(o["pts"][0]), self._ecran(g.vers_carte(o, 0, g.demi(o)))
        d = math.hypot(h.x() - c.x(), h.y() - c.y()) or 1.0
        k = (d + POIGNEE) / d
        return QPointF(c.x() + (h.x() - c.x()) * k, c.y() + (h.y() - c.y()) * k)

    # ------------------------------------------------------------ souris
    def canvasPressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self.mode != "selection":
            return
        p, tol, o = self._l93(e.pos()), self._metres(), self._objet(self.sel)
        self._appui, self._glisse = (e.pos(), p), None
        if o and g.est_ouvrage(o):
            q = self._poignee(o)
            if math.hypot(q.x() - e.pos().x(), q.y() - e.pos().y()) < PORTEE:
                self._glisse = ("tourner", o["id"])
                return
        if o and o["table"] == CONDUITE:
            i = g.sommet_sous(o, p, tol)
            if i is not None:
                self._glisse = ("sommet", o["id"], i)
                return
        ident = self._dessous(p, tol)
        vise = self._objet(ident)
        if ident != self.sel:
            self.choisir(ident)
        self._glisse = ("deplacer", ident) if vise and g.est_ouvrage(vise) else ("rien", ident) if ident else ("carte",)

    def canvasMoveEvent(self, e):
        p, tol = self._l93(e.pos()), self._metres()
        self._souris = p
        if self.mode in ("ouvrage", "conduite"):
            self._survol(p, tol)
        elif self.mode == "effacer":
            self._cible = self._dessous(p, tol) or self._repere(p, tol)
        elif self._appui and self._glisse:
            d = e.pos() - self._appui[0]
            if self._apercu or self._pan or math.hypot(d.x(), d.y()) >= GLISSE:
                self._tirer(e, p, tol)
        self.redessiner()

    def _survol(self, p, tol):
        if self.mode == "conduite":
            a = self._vise(p, tol)
            if (a or {}).get("ouvrage", (a or {}).get("conduite")) != (self._accroche or {}).get("ouvrage", (self._accroche or {}).get("conduite")):
                vise = self._objet(a.get("ouvrage") or a.get("conduite")) if a else None
                t = type_de(vise) if vise else None
                self._dire("Accroche : %s" % (t.court if t else vise["v"].get("type")) if vise else None)
            self._accroche = a
        elif self.type in TYPES and self.filiere:
            self._apercu = self._ops_pose(p, tol)

    def _dessous(self, p, tol):
        return g.sous([z for z in self.objets if z["table"] != CONTOUR], p, tol)

    def _repere(self, p, tol):
        """Filière dont le repère est sous la souris, ou None."""
        d, i = min(((math.dist(p, xy), i) for i, xy in self.reperes.items()), default=(tol, None))
        return i if d < tol else None

    def _poser(self, p, tol):
        """Vrai si l'ouvrage est posé."""
        if not (self.type in TYPES and self.filiere):
            return False
        if self.confirmer and not self.confirmer(*p):
            self._apercu = []
            self._dire()
            return False
        ops = self._ops_pose(p, tol)
        self._apercu = []
        self.geste.emit(ops, "Poser : %s" % TYPES[self.type].court, None)
        self.choisir(next(b["id"] for a, b in ops if a is None))
        self._dire()
        return True

    def glisser(self, pos, lache):
        """Tuile de la palette tirée sur la carte. pos : point de la carte en pixels, None si la souris est ailleurs. Vrai si l'ouvrage est posé."""
        if self.mode != "ouvrage":
            return False
        self._apercu, pose = [], False
        if pos is not None:
            p, tol = self._l93(pos), self._metres()
            if lache:
                pose = self._poser(p, tol)
            else:
                self._survol(p, tol)
        self.redessiner()
        return pose

    def _vise(self, p, tol):
        """Accroche du tracé en cours : sortie d'un ouvrage au départ, entrée à l'arrivée."""
        code = self.type[1] if self.type else None
        if self._trace:
            return g.accroche(self.objets, p, tol, bout="E", depuis=self._trace[-1]["xy"], code=code, pris=self._trace[0].get("ouvrage"))
        return g.accroche(self.objets, p, tol, code=code)

    def _ops_pose(self, p, tol):
        return g.poser_sur(self.objets, self.filiere, *self.type, p, self.etat, tol)

    def _tirer(self, e, p, tol):
        quoi = self._glisse[0]
        if quoi == "carte":
            self._pan = True
            self.canvas().panAction(e)
            return
        if quoi == "rien":
            return
        o = self._objet(self._glisse[1])
        if quoi == "deplacer":
            x, y = o["pts"][0]
            self._apercu = g.deplacer(self.objets, o["id"], (x + p[0] - self._appui[1][0], y + p[1] - self._appui[1][1]), tol)
        elif quoi == "tourner":
            x, y = o["pts"][0]
            a = math.degrees(math.atan2(p[0] - x, p[1] - y)) % 360
            libre = e.modifiers() & Qt.KeyboardModifier.ShiftModifier
            self._apercu = g.transformer(self.objets, o["id"], rotation=round(a, 1) if libre else round(a / 5) * 5.0 % 360)
            self._dire("Orientation : %g°. Maj : au dixième de degré." % self._apercu[0][1]["v"]["rotation"] if self._apercu else None)
        elif quoi == "sommet":
            a = o["pts"][self._glisse[2]]
            maj = e.modifiers() & Qt.KeyboardModifier.ShiftModifier
            porte = None if maj else g.tirer_bout(self.objets, o["id"], self._glisse[2], (a[0] + p[0] - self._appui[1][0], a[1] + p[1] - self._appui[1][1]))
            if porte:       # pas d'accroche ici : le dessin qu'on emmène reprendrait son propre bout
                (self._porte, self._apercu), self._accroche = porte, None
                return
            self._porte = None
            bout = self._glisse[2] in (0, len(o["pts"]) - 1)
            self._accroche = g.accroche(self.objets, p, tol, sauf=o["id"], bout="E" if self._glisse[2] else "S", depuis=o["pts"][-2 if self._glisse[2] else 1],
                                        code=o["v"].get("type"), pris=o["v"].get("id_debut" if self._glisse[2] else "id_fin")) if bout else None
            self._apercu = g.deplacer_sommet(self.objets, o["id"], self._glisse[2], self._accroche or {"xy": p})

    def canvasReleaseEvent(self, e):
        if self._muet:          # relâchement qui suit un double-clic
            self._muet = False
            return
        if e.button() == Qt.MouseButton.RightButton:
            self._clic_droit(e)
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        p, tol = self._l93(e.pos()), self._metres()
        if self.mode == "point":
            self.point.emit(*p)
        elif self.mode == "choisir":
            ident = self.trouver(p, tol) if self.trouver else None
            if ident:
                self.filiere_cliquee.emit(ident)
            else:
                self._dire("Aucune filière ici. Cliquez son rond ou un de ses ouvrages. Échap : abandonner.")
        elif self.mode == "ouvrage":
            self._poser(p, tol)
        elif self.mode == "effacer":
            self._cible, ident = None, self._dessous(p, tol)
            if ident:
                self.effacer(ident)
            elif self._repere(p, tol):
                self.filiere_visee.emit(self._repere(p, tol))
        elif self.mode == "conduite":
            if self.type in TYPES and self.filiere:
                if not self._trace and self.confirmer and not self.confirmer(*p):     # demandé au départ : le tracé n'est pas perdu
                    return
                a = self._vise(p, tol)
                self._trace.append(a or {"xy": p})
                if a and len(self._trace) > 1:
                    self._finir()
                else:
                    self._dire()
        elif self._glisse:
            quoi, ident, ops = self._glisse[0], self._glisse[1] if len(self._glisse) > 1 else None, self._apercu
            if self._porte:     # c'est l'ouvrage qui a été déplacé : la signature va sur lui
                quoi, ident = "deplacer", self._porte
            if self._pan:
                self.canvas().panActionEnd(e.pos())
            self._oublier()
            if ops:
                self.geste.emit(ops, {"deplacer": "Déplacer", "tourner": "Tourner", "sommet": "Déplacer un coude"}[quoi], ident)
            self._dire()
        self.redessiner()

    def _clic_droit(self, e):
        if self.mode == "conduite":
            self._finir()
        elif self.mode == "ouvrage":
            self._apercu = []
        else:
            o = self._objet(self.sel)
            i = g.sommet_sous(o, self._l93(e.pos()), self._metres()) if o and o["table"] == CONDUITE else None
            ops = g.retirer_sommet(self.objets, o["id"], i) if i is not None else []
            if ops:
                self.geste.emit(ops, "Enlever un coude", o["id"])

    def canvasDoubleClickEvent(self, e):
        self._muet = True
        if self.mode == "conduite":
            self._finir()
        elif self.mode == "selection":
            p, tol = self._l93(e.pos()), self._metres()
            o = self._objet(self.sel)
            if o and o["table"] == CONDUITE and g.sous([o], p, tol) and g.sommet_sous(o, p, tol / 2) is None:
                a = g.accroche([o], p, tol)
                if a:
                    self.geste.emit(g.ajouter_sommet(self.objets, o["id"], a["xy"]), "Ajouter un coude", o["id"])
            self._oublier()

    def _finir(self):
        """Écrit la conduite en cours. Un seul point : on abandonne."""
        ops = g.tracer(self.objets, self.filiere, self.type[1], self._trace, self.etat) if len(self._trace) > 1 else []
        self._trace = []
        if ops:
            self.geste.emit(ops, "Tracer : %s" % TYPES[self.type].court, None)
            self.choisir(next(b["id"] for a, b in ops if a is None and b["table"] == CONDUITE))
        self._dire()
        self.redessiner()

    # ------------------------------------------------------------ clavier
    def _raccourci(self, e):
        """Nom de l'action du clavier, ou None. L'outil ne prend que les touches dont il se sert à cet instant."""
        ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        maj = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        t = e.key()
        if ctrl and t == Qt.Key.Key_Z:
            return "retablir" if maj else "annuler"
        if ctrl and t == Qt.Key.Key_Y:
            return "retablir"
        if ctrl:
            return None
        if t == Qt.Key.Key_Escape:
            return "echap"
        if t == Qt.Key.Key_Backspace and self._trace:
            return "reculer"
        if t in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._trace:
            return "finir"
        return "supprimer" if t in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.sel and self.mode == "selection" else None

    def keyPressEvent(self, e):
        quoi = self._raccourci(e)
        if quoi is None:
            return
        e.ignore()      # sinon QGIS efface aussi les objets choisis de la couche active (touches Suppr et Retour arrière)
        if quoi in ("annuler", "retablir"):
            if quoi == "annuler" and self._trace:
                quoi = "reculer"
            else:
                getattr(self, quoi).emit()
                return
        if quoi == "reculer":
            self._trace.pop()
            self._dire()
        elif quoi == "finir":
            self._finir()
        elif quoi == "supprimer":
            self.effacer(self.sel)
        elif self.mode == "choisir":
            self.abandon.emit()
        elif self._trace or self._apercu or self._glisse:
            self._oublier()
            self._dire()
        else:
            self.choisir(None)
        self.redessiner()

    def effacer(self, ident):
        o = self._objet(ident)
        if o:
            t = type_de(o)
            self.geste.emit(g.supprimer(self.objets, ident), "Supprimer : %s" % (t.court if t else o["v"].get("type")), ident)

    # ------------------------------------------------------------ dessin
    def peindre(self, q):
        for _a, b in self._apercu:
            if b is not None:
                self._fantome(q, b)
        o = next((b for _a, b in self._apercu if b and b["id"] == self.sel), None) or self._objet(self.sel)
        if o and self.mode != "point":
            self._cadre(q, o)
        if self._cible and self._objet(self._cible):
            self._cadre(q, self._objet(self._cible), ROUGE)
        elif self._cible in self.reperes:
            q.setPen(QPen(QColor(ROUGE), 3))
            q.setBrush(Qt.BrushStyle.NoBrush)
            q.drawEllipse(self._ecran(self.reperes[self._cible]), 13, 13)
        if self.mode == "conduite":
            q.setPen(QPen(QColor(BLEU), 1.6))
            q.setBrush(QBrush(QColor("white")))
            for z in self.objets:
                if g.est_ouvrage(z):
                    for _g, x, y in g.ports(z):
                        q.drawEllipse(self._ecran((x, y)), 3.5, 3.5)
            if self._trace and self._souris:
                fin = self._accroche["xy"] if self._accroche else self._souris
                self._ligne(q, [z["xy"] for z in self._trace] + [fin], self.type[1])
        if self.mode == "point":
            self._consigne(q)
        if self._accroche:
            q.setPen(QPen(QColor(ORANGE), 3))
            q.setBrush(Qt.BrushStyle.NoBrush)
            q.drawEllipse(self._ecran(self._accroche["xy"]), 8, 8)

    def _consigne(self, q):
        """Emplacement attendu : bandeau en haut de la carte, et une maison qui suit la souris."""
        texte, police = "Cliquez sur la carte, à l'emplacement de la filière", QFont(self.canvas().font())
        police.setPointSizeF(12)
        police.setBold(True)
        q.setFont(police)
        large, haut = q.fontMetrics().horizontalAdvance(texte) + 36, q.fontMetrics().height() + 18
        cadre = QRectF((self.canvas().width() - large) / 2, 14, large, haut)
        q.setPen(QPen(QColor("white"), 2))
        q.setBrush(QBrush(QColor(BLEU)))
        q.drawRoundedRect(cadre, 6, 6)
        q.drawText(cadre, Qt.AlignmentFlag.AlignCenter, texte)
        if self._souris:
            p = self._ecran(self._souris)
            q.drawEllipse(QPointF(p.x() + 26, p.y() - 26), 19, 19)
            q.drawPixmap(QRectF(p.x() + 13, p.y() - 39, 26, 26), self._maison, QRectF(self._maison.rect()))

    def _ligne(self, q, pts, code):
        q.setPen(QPen(QColor(COULEURS.get(code, "#404040")), 3))
        q.setBrush(Qt.BrushStyle.NoBrush)
        q.drawPolyline(QPolygonF([self._ecran(z) for z in pts]))

    def _fantome(self, q, o):
        if o["table"] == CONDUITE:
            self._ligne(q, o["pts"], o["v"].get("type"))
        elif o["table"] != CONTOUR and type_de(o):
            t = type_de(o)
            if t.icone not in self._icones:
                self._icones[t.icone] = QIcon(str(t.icone)).pixmap(256, 256)
            c, b = self._ecran(o["pts"][0]), self._ecran(g.vers_carte(o, 0.5, 0))
            n = 2 * math.hypot(b.x() - c.x(), b.y() - c.y())
            q.save()
            q.translate(c)
            q.rotate(math.degrees(math.atan2(b.y() - c.y(), b.x() - c.x())))
            q.setOpacity(0.75)
            q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            q.drawPixmap(QRectF(-n / 2, -n / 2, n, n), self._icones[t.icone], QRectF(self._icones[t.icone].rect()))
            q.restore()

    def _cadre(self, q, o, teinte=None):
        teinte = QColor(teinte or VIOLET)
        voile = QColor(teinte)
        voile.setAlpha(110)
        q.setBrush(Qt.BrushStyle.NoBrush)
        if o["table"] == CONDUITE:
            q.setPen(QPen(voile, 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            q.drawPolyline(QPolygonF([self._ecran(z) for z in o["pts"]]))
            q.setPen(QPen(teinte, 1.8))
            q.setBrush(QBrush(QColor("white")))
            for z in o["pts"]:
                q.drawEllipse(self._ecran(z), 4.5, 4.5)
            return
        d = g.demi(o)
        q.setPen(QPen(teinte, 3 if self.mode == "effacer" else 1.6, Qt.PenStyle.DashLine))
        q.drawPolygon(QPolygonF([self._ecran(g.vers_carte(o, u, w)) for u, w in ((-.5, d), (.5, d), (.5, -d), (-.5, -d))]))
        if self.mode == "selection":
            h, p = self._ecran(g.vers_carte(o, 0, d)), self._poignee(o)
            q.setPen(QPen(QColor(VIOLET), 1.8))
            q.drawLine(h, p)
            q.setBrush(QBrush(QColor("white")))
            q.drawEllipse(p, 7, 7)
