# -*- coding: utf-8 -*-
"""Panneau de droite et fenêtres de choix. Aucune couche n'est lue ni écrite : des objets entrent, des signaux sortent."""
import math
import re
from contextlib import contextmanager
from pathlib import Path

from qgis.PyQt.QtCore import QEvent, QPoint, QRectF, QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QCursor, QIcon, QPainter, QPalette, QPen, QPixmap
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import (QTabWidget, QSpinBox, QGroupBox, QAbstractButton, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QFrame, QGridLayout, QHBoxLayout, QLabel,
                                 QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from .catalogue import AUTOUR, CONDUITE, ETATS, FAMILLES, LISTES, METIERS, RECENTES, REDACTEUR, etat_de, libelle as libelle_de, phrase_signature, type_de, types_de, valeurs_etat

ICONES = Path(__file__).resolve().parent / "icones"
PLAQUE = QColor("#f4f4f4")   # fond clair sous les icônes noires, quel que soit le thème
VIDE = "Non renseigné"
INSEE = re.compile(r"(\d\d|2[AB])\d{3}")

# champ -> (libellé, genre, liste, unité) ; genre : liste, reel, signe (réel, négatif permis), entier, texte, long
CHAMPS = {
    "type": ("Type", "liste", None, ""),
    "volume_m3": ("Volume", "reel", None, "m³"),
    "surface_m2": ("Surface", "reel", None, "m²"),
    "longueur_m": ("Longueur", "reel", None, "m"),
    "largeur_m": ("Largeur", "reel", None, "m"),
    "nb_tranchees": ("Nombre de tranchées", "entier", None, ""),
    "tranchee_long_m": ("Longueur d'une tranchée", "reel", None, "m"),
    "tranchee_larg_m": ("Largeur d'une tranchée", "reel", None, "m"),
    "milieu": ("Milieu récepteur", "liste", "milieu", ""),
    "fabricant": ("Fabricant", "texte", None, ""),
    "modele": ("Modèle", "texte", None, ""),
    "num_agrement": ("Numéro d'agrément", "texte", None, ""),
    "capacite_eh": ("Capacité", "entier", None, "EH"),
    "materiau": ("Matériau", "liste", "materiau", ""),
    "diametre_mm": ("Diamètre", "entier", None, "mm"),
    "mode_circulation": ("Écoulement", "liste", "mode_circulation", ""),
    "fil_eau_amont": ("Fil d'eau amont", "signe", None, "m"),
    "fil_eau_aval": ("Fil d'eau aval", "signe", None, "m"),
    "sens": ("Sens de l'eau", "liste", "sens", ""),
    "type_reseau": ("Réseau", "liste", "type_reseau", ""),
    "annee_pose": ("Année de pose", "entier", None, ""),
    "rotation": ("Orientation", "signe", None, "°"),
    "taille_m": ("Taille du dessin", "reel", None, "m"),
    "precision_xy": ("Précision en plan", "liste", "precision", ""),
    "precision_z": ("Précision en altitude", "liste", "precision", ""),
    "commentaire": ("Commentaire (non transmis)", "long", None, ""),
}
_FIN = ("rotation", "taille_m", "precision_xy", "precision_z", "commentaire")
# champs de chaque table, dans l'ordre de la fiche
FICHES = {
    "anc_pretraitement": ("type", "volume_m3", "materiau", "annee_pose") + _FIN,
    "anc_traitement": ("type", "surface_m2", "longueur_m", "largeur_m", "nb_tranchees", "tranchee_long_m", "tranchee_larg_m", "annee_pose") + _FIN,
    "anc_dispositif_agree": ("type", "fabricant", "modele", "num_agrement", "capacite_eh", "annee_pose") + _FIN,
    "anc_regard": ("type", "type_reseau", "volume_m3") + _FIN,
    "anc_evacuation": ("type", "milieu", "surface_m2", "nb_tranchees") + _FIN,
    "anc_ventilation": ("type",) + _FIN,
    CONDUITE: ("type", "materiau", "diametre_mm", "mode_circulation", "fil_eau_amont", "fil_eau_aval", "type_reseau", "sens", "precision_xy", "precision_z", "commentaire"),
}

# champs de tranchée : montrés pour ces types seulement, et pour les autres s'ils sont déjà remplis (fichier reçu, type changé)
TRANCHEES = ("nb_tranchees", "tranchee_long_m", "tranchee_larg_m")
AVEC_TRANCHEES = {"anc_traitement": ("tranchees_epandage", "epandage_non_precise", "drains", "patte_d_araignee"), "anc_evacuation": ("tranchees_infiltration",)}

# Les thèmes de QGIS ne règlent pas bien les couleurs de boutons de la palette : tout part de la couleur du texte et de celle de la sélection.
STYLE = """
QPushButton[choix="true"], QToolButton[choix="true"] { border: 1px solid $bord; border-radius: 3px; background: transparent; color: $encre; padding: 4px 1px; }
QPushButton[choix="true"]:hover, QToolButton[choix="true"]:hover { border-color: $accent; }
QPushButton[choix="true"]:checked, QToolButton[choix="true"]:checked, QPushButton#imprimer { background: $accent; color: $sur_accent; border: 1px solid $accent; border-radius: 3px; }
QToolButton[choix="true"] { padding: 1px; }
QToolButton[choix="true"]:disabled { color: $bord; }
QPushButton#imprimer { padding: 7px; font-weight: bold; }
QPushButton#imprimer:disabled { background: transparent; color: $bord; border-color: $bord; }
QPushButton#lien { border: none; background: none; color: $encre; text-decoration: underline; padding: 0 2px; }
QPushButton#lien:disabled { color: $bord; }
QLineEdit[faux="true"] { border: 2px solid #d32f2f; }
QFrame#projet { background: #2a6a9e; border-radius: 6px; }
QLabel#titre_projet, QLabel#nom_projet, QLabel#titre_echange { color: white; background: transparent; }
QLabel#nom_projet { font-weight: bold; }
QLabel#titre_projet, QLabel#titre_echange, QLabel#titre_filiere { font-size: 8pt; }
QToolButton[bande="true"] { border: 1px solid rgba(255, 255, 255, 120); border-radius: 4px; background: transparent; color: white; padding: 0; }
QToolButton[bande="true"]:hover { border-color: white; background: rgba(255, 255, 255, 40); }
QToolButton[bande="true"][legende="true"] { padding: 3px 2px; font-size: 8pt; }
QToolButton[bande="true"]:disabled { color: rgba(255, 255, 255, 100); border-color: rgba(255, 255, 255, 50); }
QToolButton#plus { border: none; }
QPushButton#fiche { padding: 2px 8px; }
QPushButton#fiche:disabled { color: $bord; }
QFrame#filiere { background: $fond; border: 1px solid $bord; border-radius: 6px; }
"""


BLEU = "#2a6a9e"      # la couleur de SchémANC : celle de son icône
# Icônes colorées pâles : claires sur le bandeau bleu, plus soutenues sur le fond clair des outils.
PALES_BANDE = {"nouveau_projet": "#c4f0c8", "charger_projet": "#ffe4a3", "importer": "#bfe2ff", "exporter": "#ffc9bd"}
PALES = {"selection": "#74a7e0", "filiere": "#7fc08a", "ouvrage": "#e8ab68", "conduite": "#e08b8b", "modifier": "#ad93d6", "effacer": "#e290ab",
         "annuler": "#8fa9bd", "retablir": "#8fa9bd", "fiche": "#74a7e0"}


def _icone_teinte(fichier, couleur, coche=None):
    """Icône SVG repeinte : « couleur » au repos, « coche » quand le bouton est enfoncé, voilée quand il est grisé. None si le fichier manque."""
    rendu = QSvgRenderer(str(fichier)) if fichier.is_file() else None
    if rendu is None or not rendu.isValid():
        return None
    icone = QIcon()
    for teinte, mode, etat in ((couleur, QIcon.Mode.Normal, QIcon.State.Off), (coche or couleur, QIcon.Mode.Normal, QIcon.State.On),
                               (_voile(couleur, 90), QIcon.Mode.Disabled, QIcon.State.Off)):
        image = QPixmap(48, 48)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        rendu.render(p)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(image.rect(), QColor(teinte))
        p.end()
        icone.addPixmap(image, mode, etat)
    return icone


def _voile(couleur, opacite):
    c = QColor(couleur)
    c.setAlpha(opacite)
    return c


# ---------------------------------------------------------------- petites briques
def _ecrit(v):
    """Valeur affichée dans une zone de saisie."""
    if v is None:
        return ""
    return ("%.10g" % v).replace(".", ",") if isinstance(v, float) else str(v)


def _lit(texte, genre):
    """(valeur, message d'erreur) d'une saisie."""
    texte = texte.strip()
    if not texte:
        return None, None
    if genre in ("texte", "long"):
        return texte, None
    try:
        x = float("".join(texte.split()).replace(",", "."))
    except ValueError:
        return None, "Écrivez un nombre."
    if not math.isfinite(x):
        return None, "Écrivez un nombre."
    if genre == "entier":
        if x != int(x) or not 0 <= x <= 8388607:
            return None, "Écrivez un nombre entier positif."
        return int(x), None
    if genre == "reel" and x < 0:
        return None, "Écrivez un nombre positif."
    return x, None


def _bouton(texte, action=None, **proprietes):
    b = QPushButton(texte)
    b.setAutoDefault(False)
    for k, v in proprietes.items():
        b.setProperty(k, v)
    if action:
        b.clicked.connect(lambda _=False: action())
    return b


def _texte(texte="", gras=False):
    l = QLabel(texte)
    l.setWordWrap(True)
    l.setTextFormat(Qt.TextFormat.PlainText)
    l.setMinimumWidth(1)
    if gras:
        f = l.font()
        f.setBold(True)
        l.setFont(f)
    return l


def _defilement(contenu):
    z = QScrollArea()
    z.setWidget(contenu)
    z.setWidgetResizable(True)
    z.setFrameShape(QFrame.Shape.NoFrame)
    z.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    z.setMinimumHeight(60)
    return z


def _dessine_icone(p, chemin, zone):
    """Icône d'ouvrage (SVG) ou trait de conduite (PNG), centrée dans la zone."""
    chemin = str(chemin)
    if chemin.replace("\\", "/").endswith("traitement/drains.svg"):   # en vignette, le trait resserré des drains est illisible
        chemin = str(ICONES / "drains_vignette.svg")
    if chemin.endswith(".svg"):
        rendu = QSvgRenderer(chemin)
        if rendu.isValid():
            cote = min(zone.width(), zone.height())
            rendu.render(p, QRectF(zone.center().x() - cote / 2, zone.center().y() - cote / 2, cote, cote))
        return
    image = QPixmap(chemin)
    if not image.isNull():
        e = min(zone.width() / image.width(), zone.height() / image.height())
        w, h = image.width() * e, image.height() * e
        p.drawPixmap(QRectF(zone.center().x() - w / 2, zone.center().y() - h / 2, w, h), image, QRectF(image.rect()))


def _lignes(texte, mesure, largeur, maximum=2):
    """Coupe un libellé en lignes qui tiennent dans la largeur ; la dernière est abrégée."""
    res, ligne = [], ""
    for mot in re.findall(r"[^\s-]+-?|-", texte):
        essai = ligne + ("" if not ligne or ligne.endswith("-") else " ") + mot
        if ligne and mesure.horizontalAdvance(essai) > largeur:
            res.append(ligne)
            ligne = mot
        else:
            ligne = essai
    res.append(ligne)
    if len(res) > maximum:
        res = res[:maximum - 1] + [" ".join(res[maximum - 1:])]
    return [mesure.elidedText(l, Qt.TextElideMode.ElideRight, int(largeur)) for l in res]


class Choix(QAbstractButton):
    """Tuile d'un ouvrage (icône au-dessus) ou ligne d'une conduite (trait à gauche)."""
    tire = pyqtSignal(QPoint, bool)     # position à l'écran, relâché

    def __init__(self, type_, ligne=False):
        super().__init__()
        self.type_, self.ligne = type_, ligne
        self._appui, self._tire = None, False
        self.encre, self.accent = QColor("black"), QColor("#308cc6")   # couleurs du thème, données par le panneau
        self.setCheckable(True)
        self.setText(type_.libelle if ligne else type_.court)
        self.setToolTip(type_.libelle)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Preferred if ligne else QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        if not ligne:
            police = self.font()
            police.setPointSizeF(police.pointSizeF() * 0.88)
            self.setFont(police)

    # tuile tirée vers la carte : la souris reste à la tuile jusqu'au relâchement
    def mousePressEvent(self, e):
        super().mousePressEvent(e)
        self._appui, self._tire = e.pos() if e.button() == Qt.MouseButton.LeftButton and not self.ligne else None, False

    def mouseMoveEvent(self, e):
        if self._appui is not None and not self._tire and (e.pos() - self._appui).manhattanLength() >= 10:
            self._tire = True
            image = QPixmap(40, 40)
            image.fill(Qt.GlobalColor.transparent)
            p = QPainter(image)
            _dessine_icone(p, self.type_.icone, QRectF(0, 0, 40, 40))
            p.end()
            self.setCursor(QCursor(image))
        if self._tire:
            self.tire.emit(self.mapToGlobal(e.pos()), False)
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        tire, self._tire, self._appui = self._tire, False, None
        if not tire:
            super().mouseReleaseEvent(e)
            return
        self.setDown(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tire.emit(self.mapToGlobal(e.pos()), True)

    def sizeHint(self):
        h = self.fontMetrics().height()
        return QSize(200, max(30, 2 * h + 4)) if self.ligne else QSize(70, 44 + 3 * h + 6)

    def lignes(self, mesure, largeur):
        """Texte tel qu'il est dessiné."""
        return _lignes(self.text(), mesure, largeur, 2 if self.ligne else 3)

    def minimumSizeHint(self):
        return QSize(60, self.sizeHint().height())

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        choisi = self.isChecked()
        vif = choisi or self.underMouse() or self.hasFocus()
        p.setPen(QPen(self.accent if vif else _voile(self.encre, 80), 2 if choisi else 1))
        p.setBrush(_voile(self.accent, 70) if choisi else _voile(self.encre, 10))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 3, 3)
        mesure = p.fontMetrics()
        h = mesure.height()
        if self.ligne:
            plaque = QRectF(7, (self.height() - 18) / 2, 66, 18)
            zone = QRectF(plaque.right() + 8, 0, self.width() - plaque.right() - 12, self.height())
            drapeau = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        else:
            plaque = QRectF((self.width() - 46) / 2, 4, 46, 40)
            zone = QRectF(2, plaque.bottom() + 1, self.width() - 4, 3 * h + 1)
            drapeau = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(PLAQUE)
        p.drawRoundedRect(plaque, 3, 3)
        _dessine_icone(p, self.type_.icone, plaque.adjusted(2, 2, -2, -2))
        p.setPen(self.encre)
        p.drawText(zone, int(drapeau.value if hasattr(drapeau, "value") else drapeau), "\n".join(self.lignes(mesure, zone.width())))
        p.end()


class Plaque(QWidget):
    """Icône de l'en-tête de fiche, sur fond clair."""

    def __init__(self):
        super().__init__()
        self.chemin = None
        self.setFixedSize(46, 46)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(PLAQUE)
        p.drawRoundedRect(QRectF(self.rect()), 4, 4)
        if self.chemin:
            _dessine_icone(p, self.chemin, QRectF(self.rect()).adjusted(3, 3, -3, -3))
        p.end()


class Liste(QComboBox):
    """Liste déroulante que la molette ne change pas, et qui n'élargit pas le panneau."""

    def __init__(self):
        super().__init__()
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        e.ignore()

    def remplir(self, paires, valeur, vide=True):
        """Paires (code, libellé). Une valeur hors liste est ajoutée telle quelle ; un vide est proposé si la valeur est vide ou si vide=True."""
        paires = list(paires)
        if vide or valeur is None:
            paires.insert(0, (None, VIDE))
        if valeur is not None and valeur not in [c for c, _l in paires]:
            paires.append((valeur, str(valeur)))
        if paires != [(self.itemData(i), self.itemText(i)) for i in range(self.count())]:
            self.clear()
            for code, libelle in paires:
                self.addItem(libelle, code)
        self.setCurrentIndex([c for c, _l in paires].index(valeur))


class NomCoupe(QLabel):
    """Nom sur une ligne : coupé au milieu par « … » quand la place manque."""

    def __init__(self):
        super().__init__()
        self._plein = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setMinimumWidth(1)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def poser(self, texte):
        self._plein = texte
        self._couper()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._couper()

    def _couper(self):
        self.setText(self.fontMetrics().elidedText(self._plein, Qt.TextElideMode.ElideMiddle, max(self.width() - 2, 1)))


class Long(QPlainTextEdit):
    """Commentaire : la saisie se termine quand la zone perd la main."""
    fini = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setFixedHeight(3 * self.fontMetrics().height() + 14)
        self.setTabChangesFocus(True)
        self.setPlaceholderText(VIDE)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if e.reason() != Qt.FocusReason.PopupFocusReason:   # le menu « Copier / Coller » ne termine pas la saisie
            self.fini.emit()


# ---------------------------------------------------------------- un champ de fiche
class Champ:
    """Zone de saisie d'un champ : garde la valeur reçue (base) et n'émet que ce qui change."""

    def __init__(self, fiche, cle):
        self.fiche, self.cle, self.base = fiche, cle, None
        self.libelle, self.genre, self.liste, self.unite = CHAMPS[cle]
        if cle == "type":
            self.liste = fiche.table + ".type"
        elif cle == "materiau" and fiche.table == CONDUITE:
            self.liste = "materiau_conduite"
        if self.genre == "liste":
            self.zone = Liste()
            self.zone.activated.connect(lambda _i: self.valider())
        elif self.genre == "long":
            self.zone = Long()
            self.zone.fini.connect(self.valider)
        else:
            self.zone = QLineEdit()
            self.zone.setPlaceholderText(VIDE)
            self.zone.setMinimumWidth(40)
            self.zone.editingFinished.connect(self.valider)
            self.zone.textEdited.connect(lambda _t: self._signaler(None))
        self.zone.setObjectName(cle)
        self.widgets = [self.zone]      # avec son nom et son unité, posés par la fiche

    def montrer(self, oui):
        for w in self.widgets:
            w.setVisible(oui)

    def _modifie(self):
        return self.zone.document().isModified() if self.genre == "long" else self.zone.isModified()

    def _afficher(self, v):
        if self.genre == "long":
            self.zone.setPlainText("" if v is None else str(v))
            self.zone.document().setModified(False)
        else:
            self.zone.setText(_ecrit(v))   # setText remet isModified à False
        self._signaler(None)

    def _signaler(self, erreur):
        if self.genre == "long":
            return
        if bool(self.zone.property("faux")) != bool(erreur):
            self.zone.setProperty("faux", bool(erreur))
            self.zone.style().unpolish(self.zone)
            self.zone.style().polish(self.zone)
        self.zone.setToolTip(erreur or "")

    def remplir(self, v, meme):
        v = None if v == "" else v
        self.base = v
        if self.genre == "liste":
            self.zone.remplir(LISTES.get(self.liste, ()), v, vide=self.cle != "type")
        elif not (meme and self._modifie()):   # la saisie en cours sur le même objet est gardée
            self._afficher(v)

    def valider(self):
        if self.fiche.panneau._remplissage:
            return
        if self.genre == "liste":
            v = self.zone.currentData()
        else:
            if not self._modifie():
                return
            v, erreur = _lit(self.zone.toPlainText() if self.genre == "long" else self.zone.text(), self.genre)
            if erreur is None and self.cle == "taille_m" and v == 0:
                erreur = "Écrivez un nombre plus grand que 0."
            if erreur:
                self._signaler(erreur)
                return
        change = v != self.base
        self.base = v
        if self.genre != "liste":
            self._afficher(v)   # avant d'émettre : Entrée puis perte de la main n'émettent qu'une fois
        if change:
            self.fiche.panneau.modifie.emit(self.fiche.ident, {self.cle: v})


# ---------------------------------------------------------------- la fiche d'une table
class Fiche(QWidget):
    def __init__(self, panneau, table):
        super().__init__()
        self.panneau, self.table, self.ident, self.v, self.champs = panneau, table, None, {}, {}
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 4, 0)
        tete = QHBoxLayout()
        self.plaque, self.titre, self.famille = Plaque(), _texte(gras=True), _texte()
        titres = QVBoxLayout()
        titres.setSpacing(0)
        titres.addWidget(self.titre)
        titres.addWidget(self.famille)
        self.signature = _texte()      # posée ou changée en dernier par
        titres.addWidget(self.signature)
        tete.addWidget(self.plaque)
        tete.addLayout(titres, 1)
        col.addLayout(tete)
        if table == AUTOUR:
            col.addWidget(_texte("Reçu dans un fichier : SchémANC le garde."))
            col.addStretch(1)
            return
        rangee = QHBoxLayout()
        rangee.setSpacing(2)
        self.etats, self.boutons_etat = QButtonGroup(self), {}
        for cle, (libelle, _c, _s) in ETATS.items():
            b = _bouton(libelle, lambda c=cle: self._etat(c), choix=True)
            b.setCheckable(True)
            b.setMinimumWidth(1)
            self.etats.addButton(b)
            self.boutons_etat[cle] = b
            rangee.addWidget(b, len(libelle) + 4)
        col.addLayout(rangee)
        self.avis = _texte()
        col.addWidget(self.avis)

        grille = QGridLayout()
        grille.setColumnStretch(1, 1)
        for i, cle in enumerate(FICHES[table]):
            c = self.champs[cle] = Champ(self, cle)
            nom = _texte(c.libelle)
            c.widgets.append(nom)
            if c.genre == "long":
                grille.addWidget(nom, 2 * i, 0, 1, 3)
                grille.addWidget(c.zone, 2 * i + 1, 0, 1, 3)
                continue
            nom.setFixedWidth(98)
            grille.addWidget(nom, 2 * i, 0)
            if cle == "rotation":
                ligne = QHBoxLayout()
                ligne.setSpacing(3)
                ligne.addWidget(c.zone, 1)
                ligne.addWidget(QLabel("°"))
                for pas, texte in ((-15, "−15°"), (15, "+15°")):
                    b = _bouton(texte, lambda p=pas: self._tourner(p))
                    b.setFixedWidth(b.fontMetrics().horizontalAdvance(texte) + 14)
                    b.setObjectName("tourner%+d" % pas)
                    ligne.addWidget(b)
                grille.addLayout(ligne, 2 * i, 1, 1, 2)
            else:
                grille.addWidget(c.zone, 2 * i, 1, 1, 1 if c.unite else 2)
                if c.unite:
                    unite = QLabel(c.unite)
                    c.widgets.append(unite)
                    grille.addWidget(unite, 2 * i, 2)
        col.addLayout(grille)

        bas = QHBoxLayout()
        premier = ("Inverser le sens", "inverser") if table == CONDUITE else ("Dupliquer", "dupliquer")
        for texte, signal in (premier, ("Supprimer", "supprimer")):
            b = _bouton(texte, lambda s=signal: self._agir(s))
            b.setObjectName(signal)
            bas.addWidget(b)
        col.addLayout(bas)
        col.addStretch(1)

    def remplir(self, objet):
        meme = self.ident == objet["id"]
        self.ident, self.v = objet["id"], dict(objet["v"])
        t = type_de(objet)
        self.plaque.chemin = t.icone if t else None
        self.plaque.update()
        self.titre.setText(t.libelle if t else str(self.v.get("type") or VIDE))
        self.famille.setText("Conduite" if self.table == CONDUITE else dict(FAMILLES).get(self.table, "Autour"))
        self.signature.setText(phrase_signature(self.v))
        self.signature.setVisible(bool(self.signature.text()))
        if self.table == AUTOUR:
            return
        self._montrer_etat()
        for cle, c in self.champs.items():
            c.remplir(self.v.get(cle), meme)
            if cle in TRANCHEES and self.table in AVEC_TRANCHEES:
                c.montrer(self.v.get("type") in AVEC_TRANCHEES[self.table] or self.v.get(cle) not in (None, ""))

    def _montrer_etat(self):
        cle = etat_de({"v": self.v})
        self.etats.setExclusive(False)
        for k, b in self.boutons_etat.items():
            b.setChecked(k == cle)
        self.etats.setExclusive(True)
        constat, service = self.v.get("constat"), self.v.get("etat_service")
        if cle is None:
            dit = ["%s : %s" % (nom, dict(LISTES.get(liste, ())).get(x, x)) for nom, liste, x in (("constat", "constat", constat), ("service", "etat_service", service)) if x]
            self.avis.setText("État reçu (%s) : aucun bouton ne correspond." % ", ".join(dit) if dit else "État non renseigné.")
        self.avis.setVisible(cle is None)

    def valider(self):
        for c in self.champs.values():
            if c.genre != "liste":
                c.valider()

    def _etat(self, cle):
        ident = self.ident
        self._montrer_etat()   # le clic a déjà coché le bouton : la saisie en cours part d'abord
        self.valider()
        if self.ident != ident:
            return
        nouveau = valeurs_etat(cle)
        change = {k: x for k, x in nouveau.items() if (self.v.get(k) or None) != x}
        self.v.update(nouveau)
        self._montrer_etat()
        if change:
            self.panneau.modifie.emit(ident, change)

    def _tourner(self, pas):
        ident = self.ident
        self.valider()
        if self.ident != ident:
            return
        c = self.champs["rotation"]
        try:
            angle = float(c.base or 0)
        except (TypeError, ValueError):
            angle = 0.0
        c.base = (angle + pas) % 360.0
        c._afficher(c.base)
        self.panneau.modifie.emit(ident, {"rotation": c.base})

    def _agir(self, signal):
        ident = self.ident
        self.valider()
        getattr(self.panneau, signal).emit(ident)


# ---------------------------------------------------------------- le panneau
class Panneau(QDockWidget):
    filiere_choisie = pyqtSignal(str)
    nouvelle = pyqtSignal()
    importer = pyqtSignal()
    exporter = pyqtSignal()
    fiche_filiere = pyqtSignal()
    effacer_filiere = pyqtSignal()
    outil = pyqtSignal(str)
    type_choisi = pyqtSignal(str, str)
    type_tire = pyqtSignal(QPoint, bool)    # tuile tirée vers la carte : position à l'écran, relâchée
    modifie = pyqtSignal(str, dict)
    inverser = pyqtSignal(str)
    dupliquer = pyqtSignal(str)
    supprimer = pyqtSignal(str)
    annuler = pyqtSignal()
    retablir = pyqtSignal()
    imprimer = pyqtSignal()
    a_propos = pyqtSignal()
    reglages = pyqtSignal()
    creer_fichier = pyqtSignal()
    ouvrir_fichier = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__("SchémANC", parent)
        self.setObjectName("SchemANC")
        self._remplissage = 0
        self._objet = None
        self._outil = "selection"
        self._type_ouvrage = None
        self._type_conduite = "eaux_usees"
        self._filiere = None
        self.pages = QStackedWidget()
        self.pages.addWidget(self._page_dessin())
        self.pages.addWidget(self._page_accueil())
        self.setWidget(self.pages)
        self._teindre()
        with self._sans_signal():
            self._montrer_milieu()
            self.historique(None, None)
            self._activer()

    # ------------------------------------------------------------ construction
    def _bloc(self, nom, titre):
        """Cadre titré : (cadre, sa colonne)."""
        cadre = QFrame()
        cadre.setObjectName(nom)
        col = QVBoxLayout(cadre)
        col.setContentsMargins(8, 5, 8, 7)
        col.setSpacing(4)
        entete = QLabel(titre)
        entete.setObjectName("titre_" + nom)
        col.addWidget(entete)
        return cadre, col

    def _icone(self, fichier, bulle, signal=None):
        """Bouton à icône blanche du bandeau « projet »."""
        b = QToolButton()
        b.setIcon(QIcon(str(ICONES / (fichier + ".svg"))))
        b.setIconSize(QSize(18, 18))
        b.setFixedSize(28, 28)
        b.setToolTip(bulle)
        b.setAccessibleName(bulle)
        b.setProperty("bande", True)
        if signal:
            b.clicked.connect(lambda _=False: self._emettre(signal))
        return b

    def _legende(self, fichier, texte, bulle, signal):
        """Bouton du bandeau « projet » : icône pâle, nom dessous."""
        b = QToolButton()
        b.setText(texte)
        b.setToolTip(bulle)
        b.setAccessibleName(bulle)
        b.setProperty("bande", True)
        b.setProperty("legende", True)
        icone = _icone_teinte(ICONES / (fichier + ".svg"), PALES_BANDE[fichier])
        if icone:
            b.setIcon(icone)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon if icone else Qt.ToolButtonStyle.ToolButtonTextOnly)
        b.setIconSize(QSize(18, 18))
        b.setFixedHeight(46)
        b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        b.clicked.connect(lambda _=False: self._emettre(signal))
        return b

    def _bloc_projet(self):
        """En haut : le nom du fichier de travail et les réglages. Dessous : « Projet » (nouveau, ouvrir) et « Échange » (importer, exporter)."""
        cadre = QFrame()
        cadre.setObjectName("projet")
        col = QVBoxLayout(cadre)
        col.setContentsMargins(8, 6, 8, 8)
        col.setSpacing(4)
        ligne = QHBoxLayout()
        ligne.setSpacing(4)
        self.nom_projet = NomCoupe()
        self.nom_projet.setObjectName("nom_projet")
        ligne.addWidget(self.nom_projet, 1)
        self.bouton_reglages = self._icone("reglages", "Réglages : technicien ou initiales, organisme, métier et questions", "reglages")
        ligne.addWidget(self.bouton_reglages)
        self.bouton_plus = QToolButton()
        self.bouton_plus.setObjectName("plus")
        self.bouton_plus.setText("⋯")
        self.bouton_plus.setToolTip("Projet, à propos")
        self.bouton_plus.setProperty("bande", True)
        self.bouton_plus.setFixedSize(22, 28)
        self.menu_plus = QMenu(self.bouton_plus)
        for texte, signal in (("Nouveau projet…", "creer_fichier"), ("Charger un projet…", "ouvrir_fichier"), ("À propos…", "a_propos")):
            self.menu_plus.addAction(texte).triggered.connect(lambda _=False, s=signal: self._emettre(s))
        self.bouton_plus.clicked.connect(lambda _=False: self.menu_plus.popup(self.bouton_plus.mapToGlobal(self.bouton_plus.rect().bottomLeft())))
        ligne.addWidget(self.bouton_plus)
        col.addLayout(ligne)

        self.bouton_nouveau = self._legende("nouveau_projet", "Nouveau", "Nouveau projet", "creer_fichier")
        self.bouton_charger = self._legende("charger_projet", "Ouvrir", "Charger un projet", "ouvrir_fichier")
        self.bouton_importer = self._legende("importer", "Importer", "Importer une filière reçue (GML ou GeoPackage Flash-ANC)", "importer")
        self.bouton_exporter = self._legende("exporter", "Exporter", "Exporter la filière choisie (GML ou GeoPackage Flash-ANC)", "exporter")
        groupes = QHBoxLayout()
        groupes.setSpacing(12)
        for nom, titre, boutons in (("projet", "PROJET", (self.bouton_nouveau, self.bouton_charger)),
                                    ("echange", "ÉCHANGE", (self.bouton_importer, self.bouton_exporter))):
            pile = QVBoxLayout()
            pile.setSpacing(2)
            entete = QLabel(titre)
            entete.setObjectName("titre_" + nom)
            pile.addWidget(entete)
            ligne = QHBoxLayout()
            ligne.setSpacing(4)
            for b in boutons:
                ligne.addWidget(b)
            pile.addLayout(ligne)
            groupes.addLayout(pile, 1)
        col.addLayout(groupes)
        return cadre

    def _bloc_filiere(self):
        """La filière courante : liste, fiche et résumé."""
        cadre, col = self._bloc("filiere", "FILIÈRE")
        self.liste_filieres = Liste()
        self.liste_filieres.activated.connect(self._choisir_filiere)
        self.bouton_choisir = _bouton("Choisir", lambda: self._choisir_outil("choisir" if self.bouton_choisir.isChecked() else "selection"))
        self.bouton_choisir.setObjectName("fiche")     # même habit que « Fiche »
        self.bouton_choisir.setProperty("choix", True)
        self.bouton_choisir.setCheckable(True)
        self.bouton_choisir.setFixedHeight(26)
        self.bouton_choisir.setToolTip("Choisir une filière sur la carte : cliquez son rond ou un de ses ouvrages")
        icone = _icone_teinte(ICONES / "selection.svg", PALES["selection"])
        if icone:
            self.bouton_choisir.setIcon(icone)
        self.bouton_fiche = self._action("Fiche", "fiche_filiere")
        self.bouton_fiche.setObjectName("fiche")
        self.bouton_fiche.setProperty("choix", True)
        self.bouton_fiche.setFixedHeight(26)
        self.bouton_fiche.setToolTip("Fiche de la filière : numéro, commune, nature du plan, capacité ; qui a dessiné, et quand")
        icone = _icone_teinte(ICONES / "fiche.svg", PALES["fiche"])
        if icone:
            self.bouton_fiche.setIcon(icone)
        ligne = QHBoxLayout()
        ligne.setSpacing(4)
        ligne.addWidget(self.liste_filieres, 1)
        ligne.addWidget(self.bouton_choisir)
        ligne.addWidget(self.bouton_fiche)
        col.addLayout(ligne)
        self.texte_resume = _texte()
        col.addWidget(self.texte_resume)
        return cadre

    def _page_dessin(self):
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(6, 6, 6, 6)
        col.setSpacing(5)

        col.addWidget(self._bloc_projet())
        col.addWidget(self._bloc_filiere())

        ligne = QHBoxLayout()
        ligne.setSpacing(3)
        self.outils, self.groupe_outils = {}, QButtonGroup(self)
        for nom, texte in (("selection", "Sélection"), ("filiere", "Filière"), ("ouvrage", "Ouvrage"), ("conduite", "Conduite"), ("modifier", "Modifier"), ("effacer", "Effacer"), ("annuler", "Annuler"), ("retablir", "Rétablir")):
            if nom == "modifier":
                col.addLayout(ligne)
                ligne = QHBoxLayout()
                ligne.setSpacing(3)
            b = self.outils[nom] = QToolButton()
            b.setText(texte)
            b.setToolTip(texte)
            b.setProperty("choix", True)
            grand = nom in ("selection", "filiere", "ouvrage", "conduite")
            b.setFixedHeight(52 if grand else 28)
            b.setIconSize(QSize(20, 20) if grand else QSize(16, 16))
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if nom in ("annuler", "retablir"):
                b.clicked.connect(lambda _=False, s=nom: self._emettre(s))
                ligne.addWidget(b, 2)
            else:
                b.setCheckable(True)
                self.groupe_outils.addButton(b)
                b.clicked.connect(self._nouvelle if nom == "filiere" else (lambda _=False, n=nom: self._corriger(n)) if nom in ("modifier", "effacer") else lambda _=False, n=nom: self._choisir_outil(n))
                ligne.addWidget(b, 4)
        col.addLayout(ligne)
        self.bouton_nouvelle = self.outils["filiere"]
        self.outils["modifier"].setToolTip("Ouvrir la fiche de l'objet choisi")
        self.outils["effacer"].setToolTip("Effacer l'objet choisi. Si rien n'est choisi : cliquez ensuite les objets à effacer")
        self.bouton_nouvelle.setToolTip("Nouvelle filière : cliquez ensuite son emplacement sur la carte")

        self.milieu = QStackedWidget()
        self.aide = _texte()
        self.aide.setAlignment(Qt.AlignmentFlag.AlignTop)
        page_aide = QWidget()
        dedans = QVBoxLayout(page_aide)
        dedans.setContentsMargins(0, 0, 0, 0)
        dedans.addWidget(self.aide)
        self.bouton_effacer_filiere = self._action("Effacer toute la filière…", "effacer_filiere")
        dedans.addWidget(self.bouton_effacer_filiere)
        dedans.addStretch(1)
        self.milieu.addWidget(page_aide)
        self.milieu.addWidget(self._page_palette())
        self.milieu.addWidget(self._page_conduites())
        self.fiches = {}
        col.addWidget(self.milieu, 1)

        self.bouton_imprimer = self._action("Imprimer le plan", "imprimer")
        self.bouton_imprimer.setObjectName("imprimer")
        col.addWidget(self.bouton_imprimer)
        return page

    def _page_palette(self):
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 0, 0)
        grille = QGridLayout()
        grille.setSpacing(3)
        self.familles, self.grilles, self.tuiles = {}, QStackedWidget(), {}
        groupe = QButtonGroup(self)
        for i, (table, nom) in enumerate(FAMILLES):
            b = self.familles[table] = _bouton(nom, lambda n=i: self.grilles.setCurrentIndex(n), choix=True)
            b.setCheckable(True)
            b.setMinimumWidth(1)
            groupe.addButton(b)
            grille.addWidget(b, i // 3, i % 3)
            contenu = QWidget()
            tuiles = QGridLayout(contenu)
            tuiles.setContentsMargins(0, 0, 0, 0)
            tuiles.setSpacing(3)
            for j, t in enumerate(types_de(table)):
                tuile = self.tuiles[table, t.code] = Choix(t)
                tuile.clicked.connect(lambda _=False, a=table, c=t.code: self._choisir_type(a, c))
                tuile.tire.connect(lambda pos, lache, a=table, c=t.code: self._tirer(a, c, pos, lache))
                tuiles.addWidget(tuile, j // 4, j % 4)
            for k in range(4):
                tuiles.setColumnStretch(k, 1)
            tuiles.setRowStretch(tuiles.rowCount(), 1)
            self.grilles.addWidget(_defilement(contenu))
        self.familles[FAMILLES[0][0]].setChecked(True)
        col.addLayout(grille)
        col.addWidget(self.grilles, 1)
        return page

    def _page_conduites(self):
        contenu = QWidget()
        col = QVBoxLayout(contenu)
        col.setContentsMargins(0, 0, 4, 0)
        col.setSpacing(3)
        self.lignes = {}
        for t in types_de(CONDUITE):
            b = self.lignes[t.code] = Choix(t, ligne=True)
            b.clicked.connect(lambda _=False, c=t.code: self._choisir_type(CONDUITE, c))
            col.addWidget(b)
        col.addStretch(1)
        return _defilement(contenu)

    def _page_accueil(self):
        page = QWidget()
        col = QVBoxLayout(page)
        col.addStretch(1)
        col.addWidget(_texte("SchémANC", gras=True))
        col.addWidget(_texte("Le dessin s'enregistre dans un projet SchémANC (un fichier GeoPackage). Créez un projet, ou chargez un projet déjà commencé."))
        self.bouton_creer = self._action("Nouveau projet", "creer_fichier")
        self.bouton_ouvrir = self._action("Charger un projet", "ouvrir_fichier")
        col.addWidget(self.bouton_creer)
        col.addWidget(self.bouton_ouvrir)
        col.addStretch(2)
        lien = self._action("À propos", "a_propos")
        lien.setObjectName("lien")
        col.addWidget(lien, 0, Qt.AlignmentFlag.AlignRight)
        return page

    def _action(self, texte, signal):
        return _bouton(texte, lambda: self._emettre(signal))

    def _teindre(self):
        """Applique les couleurs du thème en cours aux boutons, aux tuiles et aux icônes."""
        pal = self.palette()
        encre, accent = pal.color(QPalette.ColorRole.WindowText), pal.color(QPalette.ColorRole.Highlight)
        sur_accent = pal.color(QPalette.ColorRole.HighlightedText)
        clair = pal.color(QPalette.ColorRole.Window).lightness() > 128
        style = STYLE.replace("$fond", "white" if clair else "rgba(%d, %d, %d, 18)" % encre.getRgb()[:3])
        style = style.replace("$bord", "rgba(%d, %d, %d, 90)" % encre.getRgb()[:3]).replace("$encre", encre.name())
        style = style.replace("$sur_accent", sur_accent.name()).replace("$accent", accent.name())
        if style == self.pages.styleSheet():
            return
        self.pages.setStyleSheet(style)
        for b in list(self.tuiles.values()) + list(self.lignes.values()):
            b.encre, b.accent = encre, accent
            b.update()
        self._icones_outils(sur_accent)

    def _icones_outils(self, sur_accent):
        """Icônes des outils, colorées pâles, et claires quand l'outil est en cours. Fichier absent : le bouton garde son texte."""
        for nom, b in self.outils.items():
            icone = _icone_teinte(ICONES / (nom + ".svg"), PALES[nom], sur_accent)
            if icone is None:
                b.setIcon(QIcon())
                b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
                continue
            b.setIcon(icone)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if nom in ("annuler", "retablir") else Qt.ToolButtonStyle.ToolButtonTextBesideIcon if nom in ("modifier", "effacer") else Qt.ToolButtonStyle.ToolButtonTextUnderIcon)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(self, "outils"):
            QTimer.singleShot(0, self._teindre)   # après que le thème a fini de s'appliquer

    # ------------------------------------------------------------ gestes de l'utilisateur
    def _valider_saisie(self):
        """La valeur tapée part avant l'action : un clic sur certains boutons ne retire pas la main à la zone de saisie."""
        page = self.milieu.currentWidget()
        if isinstance(page, QScrollArea) and isinstance(page.widget(), Fiche):
            page.widget().valider()

    def _emettre(self, signal):
        self._valider_saisie()
        getattr(self, signal).emit()

    def _choisir_filiere(self, i):
        ident = self.liste_filieres.itemData(i)
        if ident is None or ident == self._filiere:
            return
        self._valider_saisie()   # la saisie part tant que l'ancienne filière est chargée
        self._filiere = ident
        self.filiere_choisie.emit(ident)

    def _nouvelle(self, _=False):
        self._emettre("nouvelle")
        with self._sans_signal():
            self._montrer_milieu()      # le bouton reste enfoncé seulement si la carte attend l'emplacement

    def _corriger(self, nom):
        """Modifier et Effacer : le plugin décide selon l'objet choisi, le panneau suit."""
        self._valider_saisie()
        self.outil.emit(nom)
        with self._sans_signal():
            self._montrer_milieu()

    def _choisir_outil(self, nom):
        self._valider_saisie()
        self.montrer_outil(nom)
        self.outil.emit(nom)

    def _tirer(self, table, code, pos, lache):
        if self.type_courant() != (table, code):
            self._choisir_type(table, code)
        self.type_tire.emit(pos, lache)

    def _choisir_type(self, table, code):
        with self._sans_signal():
            if table == CONDUITE:
                self._type_conduite = code
            else:
                self._type_ouvrage = (table, code)
            self._cocher_types()
        self.type_choisi.emit(table, code)

    # ------------------------------------------------------------ affichage (aucun signal)
    @contextmanager
    def _sans_signal(self):
        self._remplissage += 1
        try:
            yield
        finally:
            self._remplissage -= 1

    def _cocher_types(self):
        for cle, tuile in self.tuiles.items():
            tuile.setChecked(cle == self._type_ouvrage)
        for code, ligne in self.lignes.items():
            ligne.setChecked(code == self._type_conduite)

    def _fiche(self, table):
        """Zone de défilement de la fiche d'une table, construite une seule fois et jamais détruite."""
        if table not in self.fiches:
            self.fiches[table] = _defilement(Fiche(self, table))
            self.milieu.addWidget(self.fiches[table])
        return self.fiches[table]

    def _aide(self, texte):
        self.aide.setText(texte)
        self.milieu.setCurrentIndex(0)

    def _montrer_milieu(self):
        o = self._objet
        self.bouton_effacer_filiere.setVisible(self._outil == "effacer" and self._filiere is not None)
        if self._outil == "point":
            self._aide("Cliquez maintenant sur la carte, à l'emplacement de la filière.\n\nSa fiche s'ouvrira ensuite. Pour abandonner : « Sélection ».")
        elif self._outil == "choisir":
            self._aide("Cliquez sur la carte le rond ou un ouvrage de la filière voulue.\n\nPour abandonner : Échap.")
        elif self._outil == "aucun" and self._filiere is not None:
            self._aide("Un autre outil de QGIS est en cours.\n\nCliquez « Sélection », « Ouvrage » ou « Conduite » pour reprendre le dessin.")
        elif self._outil == "effacer":
            self._aide("Cliquez sur la carte l'ouvrage ou la conduite à effacer. Pour toute une filière, cliquez son rond.\n\nCtrl+Z annule. « Sélection » pour arrêter.")
            self.bouton_effacer_filiere.setText("Effacer toute la filière %s…" % self.liste_filieres.currentText())
        elif self._outil == "ouvrage":
            self.milieu.setCurrentIndex(1)
        elif self._outil == "conduite":
            self.milieu.setCurrentIndex(2)
        elif o is not None and (o["table"] in FICHES or o["table"] == AUTOUR):
            zone = self._fiche(o["table"])
            fiche = zone.widget()
            autre = fiche.ident != o["id"]
            fiche.remplir(o)
            self.milieu.setCurrentWidget(zone)
            if autre:
                zone.verticalScrollBar().setValue(0)
        elif self._filiere is None:
            self._aide("Zoomez sur le lieu, puis cliquez « Filière » pour en créer une.\n\nVous pouvez aussi importer un fichier.")
        else:
            self._aide("Cliquez un ouvrage ou une conduite sur la carte : sa fiche s'ouvre ici.\n\nPour dessiner, choisissez « Ouvrage » ou « Conduite » au-dessus.")
        self.groupe_outils.setExclusive(False)
        for nom in ("selection", "filiere", "ouvrage", "conduite", "modifier", "effacer"):
            self.outils[nom].setChecked(nom == {"point": "filiere", "choisir": "selection"}.get(self._outil, self._outil))
        self.groupe_outils.setExclusive(True)
        self.bouton_choisir.setChecked(self._outil == "choisir")
        self._cocher_types()

    def _activer(self):
        oui = self._filiere is not None
        for w in (self.bouton_exporter, self.bouton_choisir, self.bouton_fiche, self.bouton_imprimer, self.outils["ouvrage"], self.outils["conduite"], self.outils["modifier"], self.outils["effacer"]):
            w.setEnabled(oui)

    def montrer_filieres(self, filieres, ident):
        with self._sans_signal():
            self.liste_filieres.clear()
            for i, texte in filieres:
                self.liste_filieres.addItem(texte, i)
            self.liste_filieres.setPlaceholderText("Choisissez une filière" if filieres else "Aucune filière")
            self.liste_filieres.setCurrentIndex(self.liste_filieres.findData(ident) if ident is not None else -1)
            self._filiere = self.liste_filieres.currentData()
            self._activer()
            if self._filiere is None:
                self._objet = None
                if self._outil != "point":
                    self._outil = "selection"
            # une fiche affichée n'est pas rechargée ici : montrer_objet le fait avec l'objet à jour
            if self._filiere is None or self.milieu.currentIndex() == 0:
                self._montrer_milieu()

    def resume(self, texte):
        self.texte_resume.setText(texte)

    def montrer_objet(self, objet):
        with self._sans_signal():
            for zone in self.fiches.values():   # la saisie abandonnée sur un autre objet ne revient pas
                if objet is None or zone.widget().ident != objet["id"]:
                    zone.widget().ident = None
            self._objet = objet
            self._montrer_milieu()

    def montrer_outil(self, nom):
        """"selection", "choisir" (une filière), "ouvrage", "conduite", "point" (emplacement d'une filière) ou "aucun" (QGIS tient un autre outil)."""
        with self._sans_signal():
            self._outil = nom
            self._montrer_milieu()

    def historique(self, annuler, retablir):
        for nom, verbe, libelle in (("annuler", "Annuler", annuler), ("retablir", "Rétablir", retablir)):
            b = self.outils[nom]
            b.setEnabled(libelle is not None)
            b.setToolTip("%s : %s" % (verbe, libelle) if libelle else verbe)

    def type_courant(self):
        """(table, code) à dessiner avec l'outil en cours, ou None."""
        if self._outil == "conduite":
            return CONDUITE, self._type_conduite
        return self._type_ouvrage if self._outil == "ouvrage" else None

    def montrer_projet(self, chemin):
        """Nom du fichier de travail dans le bandeau ; chemin complet en infobulle."""
        self.nom_projet.poser(Path(chemin).stem)
        self.nom_projet.setToolTip(chemin)

    def sans_fichier(self, oui):
        with self._sans_signal():
            self.pages.setCurrentIndex(1 if oui else 0)


# ---------------------------------------------------------------- fenêtres
class _Carte(QAbstractButton):
    """Grand bouton à deux lignes : titre en gras, explication dessous."""

    def __init__(self, titre, explication):
        super().__init__()
        self.setText(titre)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 8, 12, 8)
        col.setSpacing(2)
        for w in (_texte(titre, gras=True), _texte(explication)):
            w.setFixedWidth(360)   # largeur connue d'avance : la hauteur d'un texte sur plusieurs lignes est juste
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            col.addWidget(w)

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        choisi = self.isChecked() if self.isCheckable() else self.hasFocus()
        p.setPen(QPen(pal.color(QPalette.ColorRole.Highlight if choisi or self.underMouse() or self.hasFocus() else QPalette.ColorRole.Mid), 2 if choisi else 1))
        p.setBrush(pal.color(QPalette.ColorRole.Base))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 4, 4)
        p.end()


def _encadre(texte):
    l = _texte(texte)
    l.setStyleSheet("background: #fff3cd; color: #4d3b00; border: 1px solid #e0c56e; border-radius: 3px; padding: 8px;")
    return l


def _cadre_reglage(titre):
    """Cadre titré à bordure de couleur, comme dans la configuration de CanaPlan, aux couleurs de SchémANC."""
    g = QGroupBox(titre)
    g.setStyleSheet("QGroupBox { border: 2px solid %s; border-radius: 4px; margin-top: 10px; padding-top: 6px; font-weight: bold; } "
                    "QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; color: %s; }" % (BLEU, BLEU))
    return g


def demander_reglages(parent, actuels):
    """{"redacteur", "organisme", "metier", "questions", "distance"}, ou None si la fenêtre est fermée. actuels : mêmes clés, valeurs vides permises."""
    d = QDialog(parent)
    d.setWindowTitle("Réglages")
    d.setWindowIcon(QIcon(str(ICONES / "schemanc.svg")))
    d.setFixedWidth(480)
    col = QVBoxLayout(d)
    onglets = QTabWidget()
    col.addWidget(onglets)

    def onglet(titre):
        page = QWidget()
        dedans = QVBoxLayout(page)
        onglets.addTab(page, titre)
        return dedans

    page = onglet("Technicien")
    cadre = _cadre_reglage("Qui dessine ?")
    grille = QGridLayout(cadre)
    grille.setColumnStretch(1, 1)
    nom, organisme, metier = QLineEdit(actuels.get(REDACTEUR) or ""), QLineEdit(actuels.get("organisme") or ""), Liste()
    nom.setObjectName(REDACTEUR)
    nom.setPlaceholderText("Seraf, ou S. D.")
    organisme.setObjectName("organisme")
    organisme.setPlaceholderText("Votre service, votre entreprise, ou Particulier")
    metier.setObjectName("metier")
    metier.remplir(list(METIERS.items()), actuels.get("metier") or None)
    for i, (texte, w) in enumerate((("Technicien ou initiales :", nom), ("Organisme :", organisme), ("Métier :", metier))):
        grille.addWidget(QLabel(texte), i, 0)
        grille.addWidget(w, i, 1)
    page.addWidget(cadre)
    page.addWidget(_encadre("Le nom ou les initiales restent dans votre fichier et sur le plan imprimé. L'export ne transmet que l'organisme, le métier et la date."))
    page.addStretch(1)

    page = onglet("Avertissement")
    cadre = _cadre_reglage("Filière proche")
    grille = QGridLayout(cadre)
    grille.setColumnStretch(1, 1)
    questions = QCheckBox("Me demander : nouvelle filière ou existante ?")
    questions.setObjectName("questions")
    questions.setChecked(actuels.get("questions", True))
    distance = QSpinBox()
    distance.setObjectName("distance")
    distance.setRange(1, 5000)
    distance.setSuffix(" m")
    distance.setValue(actuels.get("distance") or 300)
    distance.setEnabled(questions.isChecked())
    questions.toggled.connect(distance.setEnabled)
    grille.addWidget(questions, 0, 0, 1, 2)
    grille.addWidget(QLabel("Distance :"), 1, 0)
    grille.addWidget(distance, 1, 1)
    page.addWidget(cadre)
    page.addWidget(_encadre("La question vient quand vous dessinez plus loin que cette distance de la filière en cours, "
                            "ou placez une filière plus près que cette distance d'une autre."))
    page.addStretch(1)

    bas = QHBoxLayout()

    def a_propos():
        from .a_propos import FenetreAPropos
        FenetreAPropos(d).exec()
    bas.addWidget(_bouton("À propos", a_propos))
    bas.addStretch(1)
    ok = _bouton("Enregistrer", d.accept)
    ok.setDefault(True)
    bas.addWidget(ok)
    bas.addWidget(_bouton("Annuler", d.reject))
    col.addLayout(bas)

    def juger(*_a):
        ok.setEnabled(bool(nom.text().strip() and organisme.text().strip() and metier.currentData()))
    nom.textChanged.connect(juger)
    organisme.textChanged.connect(juger)
    metier.currentIndexChanged.connect(juger)
    juger()
    oui = d.exec()
    d.setParent(None)
    if not oui:
        return None
    return {REDACTEUR: nom.text().strip(), "organisme": organisme.text().strip(), "metier": metier.currentData(),
            "questions": questions.isChecked(), "distance": distance.value()}


def demander_export(parent, resume, alertes):
    """"gml", "gpkg" ou None. resume complète « Le fichier contient … » ; alertes : phrases à vérifier."""
    d = QDialog(parent)
    d.setWindowTitle("Exporter la filière")
    d.setFixedWidth(440)
    col = QVBoxLayout(d)
    groupe, cartes = QButtonGroup(d), {}
    for code, titre, explication in (("gml", "GML", "Pour l'échange : le SPANC l'importe dans son logiciel."), ("gpkg", "GeoPackage", "Pour continuer le dessin dans QGIS.")):
        c = cartes[code] = _Carte(titre, explication)
        c.setObjectName(code)
        c.setCheckable(True)
        groupe.addButton(c)
        col.addWidget(c)
    cartes["gml"].setChecked(True)
    col.addWidget(_encadre("Le fichier contient %s. Il ne contient ni la parcelle, ni les commentaires, ni le nom du technicien." % resume.rstrip(". ")))
    if alertes:
        col.addWidget(_texte("À vérifier avant d'envoyer :", gras=True))
        liste = _texte("\n".join("• " + a for a in alertes))
        liste.setAlignment(Qt.AlignmentFlag.AlignTop)
        zone = _defilement(liste)
        zone.setFixedHeight(max(40, min(150, liste.heightForWidth(390) + 8)))
        col.addWidget(zone)
    boutons = QDialogButtonBox()
    boutons.addButton("Annuler", QDialogButtonBox.ButtonRole.RejectRole).setAutoDefault(False)
    enregistrer = boutons.addButton("Enregistrer…", QDialogButtonBox.ButtonRole.AcceptRole)
    boutons.accepted.connect(d.accept)
    boutons.rejected.connect(d.reject)
    col.addWidget(boutons)
    enregistrer.setDefault(True)
    ok = d.exec()
    d.setParent(None)
    return next(k for k, c in cartes.items() if c.isChecked()) if ok else None


def demander_remplacer(parent, numero):
    """True si l'utilisateur veut remplacer la filière déjà présente."""
    m = QMessageBox(parent)
    m.setIcon(QMessageBox.Icon.Question)
    m.setWindowTitle("Filière déjà présente")
    m.setTextFormat(Qt.TextFormat.PlainText)
    m.setText("La filière « %s » est déjà dans votre fichier.\nVoulez-vous la remplacer par celle que vous importez ?" % (numero or "Sans numéro"))
    oui = m.addButton("Remplacer", QMessageBox.ButtonRole.AcceptRole)
    non = m.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
    m.setDefaultButton(non)
    m.setEscapeButton(non)
    m.exec()
    res = m.clickedButton() is oui
    m.setParent(None)
    return res


def _choisir(parent, titre, texte, boutons, defaut, icone=QMessageBox.Icon.Question):
    """Fenêtre à plusieurs réponses : boutons = [(code, libellé)] ; renvoie le code cliqué, None pour Annuler ou Échap."""
    m = QMessageBox(parent)
    m.setIcon(icone)
    m.setWindowTitle(titre)
    m.setTextFormat(Qt.TextFormat.PlainText)
    m.setText(texte)
    faits = {m.addButton(libelle, QMessageBox.ButtonRole.AcceptRole): code for code, libelle in boutons}
    non = m.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
    m.setDefaultButton(next((b for b, code in faits.items() if code == defaut), non))
    m.setEscapeButton(non)
    m.exec()
    res = faits.get(m.clickedButton())
    m.setParent(None)
    return res


def demander_meme(parent, numero):
    """"remplacer", "apart" ou None : un fichier reçu porte le numéro et la commune d'une filière, sous un autre identifiant."""
    return _choisir(parent, "Même numéro", "La filière reçue porte le numéro « %s » et la même commune qu'une filière de votre fichier, "
                    "mais un autre identifiant.\n\nEst-ce la même installation ? Si oui, la filière reçue remplace la vôtre." % numero,
                    [("remplacer", "C'est la même : remplacer"), ("apart", "Non : importer à part")], None)


def demander_signer(parent, signature):
    """"signer", "sans" ou None : la filière a été changée après sa signature. signature : la phrase de la signature actuelle."""
    return _choisir(parent, "Filière modifiée", "Cette filière a été modifiée après sa signature%s.\n\n"
                    "La signer à votre nom, à la date du jour ?" % (" (%s)" % signature if signature else ""),
                    [("signer", "Signer et exporter"), ("sans", "Exporter sans signer")], "signer")


def demander_loin(parent, numero, metres, voisine, a_cote=0):
    """"continuer", "voisine", "nouvelle" ou None : on dessine loin de la filière en cours. voisine : numéro d'une filière proche du point, ou None ; a_cote : sa distance."""
    boutons = [("continuer", "Continuer sur %s" % numero)] + ([("voisine", "Modifier %s" % voisine)] if voisine else []) + [("nouvelle", "Nouvelle filière")]
    return _choisir(parent, "Loin de la filière", "Vous dessinez à %d m de la filière %s.%s\n\nQue voulez-vous faire ?\n\nCette question se désactive dans les réglages."
                    % (metres, numero, "\nLa filière %s est à %d m de ce point." % (voisine, a_cote) if voisine else ""), boutons, "nouvelle")


def demander_pres(parent, numero, metres):
    """"modifier", "nouvelle" ou None : la nouvelle filière serait placée près d'une autre."""
    return _choisir(parent, "Filière proche", "La filière %s est à %d m de cet emplacement.\n\nVoulez-vous la modifier, ou créer une nouvelle filière ?"
                    "\n\nCette question se désactive dans les réglages." % (numero, metres), [("modifier", "Modifier %s" % numero), ("nouvelle", "Nouvelle filière")], "nouvelle")


def montrer_notes(parent, titre, notes):
    """Toutes les remarques d'un import, dans une liste qui défile."""
    d = QDialog(parent)
    d.setWindowTitle(titre)
    d.setFixedWidth(440)
    col = QVBoxLayout(d)
    col.addWidget(_texte("À vérifier :", gras=True))
    liste = _texte("\n".join("• " + n for n in notes))
    liste.setAlignment(Qt.AlignmentFlag.AlignTop)
    zone = _defilement(liste)
    zone.setFixedHeight(max(60, min(360, liste.heightForWidth(390) + 8)))
    col.addWidget(zone)
    boutons = QDialogButtonBox()
    boutons.addButton("Fermer", QDialogButtonBox.ButtonRole.AcceptRole)
    boutons.accepted.connect(d.accept)
    col.addWidget(boutons)
    d.exec()
    d.setParent(None)


class FicheFiliere(QDialog):
    """Fiche d'une filière (objet du magasin). neuve : filière pas encore écrite."""
    chercher = pyqtSignal()
    supprimer = pyqtSignal()

    def __init__(self, parent, filiere, *, neuve=False, moi=None, modif=""):
        """moi : signature du réglage, proposée à une filière non signée ; modif : phrase « Modifié par … »."""
        super().__init__(parent)
        v = filiere["v"]
        recu = {k: None if v.get(k) == "" else v.get(k) for k in ("numero", "insee_commune", "nature_plan", "capacite_eh")}
        self._capacite, self._a_la_main = recu["capacite_eh"], False
        self._moi, self._modif, self._signe = moi or {}, modif, {}
        self._signature = {k: v.get(k) for k in RECENTES + [REDACTEUR, "dessine_par"]}
        self.setWindowTitle("Nouvelle filière" if neuve else "Fiche de la filière")
        self.setFixedWidth(420)
        col = QVBoxLayout(self)
        grille = QGridLayout()
        grille.setColumnStretch(1, 1)
        col.addLayout(grille)

        self.numero = QLineEdit(_ecrit(recu["numero"]))
        self.numero.setPlaceholderText("Votre référence")
        self.commune = QLineEdit(_ecrit(recu["insee_commune"]))
        self.commune.setPlaceholderText("Code INSEE, 5 caractères")
        self.commune.textEdited.connect(lambda _t: setattr(self, "_a_la_main", True))
        self.bouton_chercher = _bouton("Chercher", self._chercher)
        self.nom_commune = _texte("La commune est trouvée à partir de la position sur la carte.")
        self.nom_commune.setMinimumHeight(2 * self.nom_commune.fontMetrics().lineSpacing() + 2)
        self.nature = Liste()
        self.nature.remplir(LISTES["nature_plan"], recu["nature_plan"] or "schema_indicatif", vide=False)   # obligatoire dans le fichier
        self.capacite = QLineEdit(_ecrit(recu["capacite_eh"]))
        self.capacite.setPlaceholderText(VIDE)

        ligne = QHBoxLayout()
        ligne.addWidget(self.commune, 1)
        ligne.addWidget(self.bouton_chercher)
        for i, nom in ((0, "Numéro"), (1, "Commune"), (3, "Nature du plan"), (4, "Capacité")):
            grille.addWidget(QLabel(nom), i, 0)
        grille.addWidget(self.numero, 0, 1, 1, 2)
        grille.addLayout(ligne, 1, 1, 1, 2)
        grille.addWidget(self.nom_commune, 2, 1, 1, 2)
        grille.addWidget(self.nature, 3, 1, 1, 2)
        grille.addWidget(self.capacite, 4, 1)
        grille.addWidget(QLabel("EH"), 4, 2)
        ligne = QHBoxLayout()
        self.signature = _texte()
        self.signature.setToolTip("Le nom vient de « Réglages ». Il n'est jamais transmis à l'export.")
        self.bouton_signer = _bouton("Signer", self._signer)
        ligne.addWidget(self.signature, 1)
        ligne.addWidget(self.bouton_signer)
        col.addLayout(ligne)
        self._montrer_signature()
        self.erreur = _encadre("")
        self.erreur.hide()
        col.addWidget(self.erreur)

        bas = QHBoxLayout()
        self.bouton_supprimer = _bouton("Supprimer la filière", self.supprimer.emit)
        bas.addWidget(self.bouton_supprimer)
        bas.addStretch(1)
        boutons = QDialogButtonBox()
        boutons.addButton("Annuler", QDialogButtonBox.ButtonRole.RejectRole).setAutoDefault(False)
        self.bouton_ok = boutons.addButton("Créer" if neuve else "Enregistrer", QDialogButtonBox.ButtonRole.AcceptRole)
        self.bouton_ok.setDefault(True)
        boutons.accepted.connect(self.accept)
        boutons.rejected.connect(self.reject)
        bas.addWidget(boutons)
        col.addLayout(bas)
        self.bouton_supprimer.setVisible(not neuve)

    def _chercher(self):
        self.nom_commune.setText("Recherche en cours…")
        self.chercher.emit()

    def commune_trouvee(self, code, nom):
        """Résultat de la recherche. Un code saisi à la main n'est pas écrasé."""
        saisi = self.commune.text().strip().upper()
        if not code:
            self.nom_commune.setText("Commune non trouvée : saisissez le code INSEE.")
        elif self._a_la_main and saisi and saisi != code:
            self.nom_commune.setText("À cet emplacement : %s %s. Votre code est gardé." % (code, nom or ""))
        else:
            self.commune.setText(code)
            self.nom_commune.setText(nom or "")

    def _signer(self):
        """Filière faite avant la signature, ou reçue sans auteur : elle prend celle du réglage, si l'utilisateur le demande."""
        v, moi = self._signature, self._moi
        a_moi = v.get("organisme") in (None, "", moi.get("organisme"))    # déjà signée par un autre organisme : seule la date est ajoutée
        self._signe = {k: x for k, x in moi.items() if not v.get(k) and (a_moi or k == "date_dessin")}
        self._signature.update(self._signe)
        self._montrer_signature()

    def _montrer_signature(self):
        v = self._signature
        phrases = [phrase_signature(v, metier=libelle_de("dessine_par", v["dessine_par"]) if v.get("dessine_par") else None), self._modif]
        self.signature.setText("\n".join(x for x in phrases if x) or "Personne n'a signé cette filière.")
        self.bouton_signer.setVisible(bool(self._moi.get("organisme")) and not all(v.get(k) for k in RECENTES) and v.get(REDACTEUR) in (None, "", self._moi.get(REDACTEUR)))

    def valeurs(self):
        """Champs montrés par la fiche, vide = None. La parcelle et le commentaire ne sont pas touchés."""
        capacite, erreur = _lit(self.capacite.text(), "entier")
        if erreur:   # seule une valeur reçue et non touchée passe avec une erreur : voir accept
            capacite = self._capacite
        return {"numero": self.numero.text().strip() or None, "insee_commune": self.commune.text().strip().upper() or None,
                "nature_plan": self.nature.currentData(), "capacite_eh": capacite, **self._signe}

    def accept(self):
        """Une saisie fausse garde la fenêtre ouverte."""
        erreur = _lit(self.capacite.text(), "entier")[1]
        if self.capacite.text() == _ecrit(self._capacite):
            erreur = None
        elif erreur:
            erreur = "Capacité : " + erreur[0].lower() + erreur[1:]
        if not INSEE.fullmatch(self.commune.text().strip().upper()):
            erreur = "Commune : écrivez le code INSEE, sur 5 caractères."
        self.erreur.setText(erreur or "")
        self.erreur.setVisible(bool(erreur))
        if not erreur:
            super().accept()
