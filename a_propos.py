# -*- coding: utf-8 -*-
"""Fenêtre « À propos » de SchémANC."""
from configparser import ConfigParser
from pathlib import Path

from qgis.PyQt.QtCore import QRect, Qt, QUrl
from qgis.PyQt.QtGui import QColor, QDesktopServices, QFont, QIcon, QLinearGradient, QPainter
from qgis.PyQt.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

ICI = Path(__file__).resolve().parent
DEPOT = "https://github.com/Cartoyoyo/SchemANC"
README = DEPOT + "#readme"
LINKEDIN = "https://www.linkedin.com/in/ylaloux/"
LARGEUR = 580

PRESENTATION = (
    "SchémANC sert à dessiner des filières d'assainissement non collectif sur la carte, à les "
    "imprimer, à les transmettre et à tenir à jour l'inventaire de votre patrimoine ANC.",
    "Chaque ouvrage est un symbole standardisé : il y en a 67. Vous les reliez par 11 types de "
    "conduites, qui suivent les ouvrages que vous déplacez : rouge pour les eaux usées, bleu "
    "pour les eaux pluviales, gris pour la ventilation.",
    "Le plugin produit un plan PDF à l'échelle et échange la filière au format ouvert "
    "Flash-ANC, en GML ou en GeoPackage.",
    "Il s'adresse aux SPANC, aux bureaux d'études, aux constructeurs et aux installateurs.",
)
A_SAVOIR = (
    "Les fichiers sont des schémas indicatifs.",
    "L'export ne contient ni nom de personne ni parcelle.",
)


def version():
    """Version écrite dans metadata.txt."""
    lu = ConfigParser(interpolation=None)
    lu.read(ICI / "metadata.txt", encoding="utf-8")
    return lu.get("general", "version")


def ouvrir(url):
    """Ouvre une adresse dans le navigateur."""
    QDesktopServices.openUrl(QUrl(url))


class Bandeau(QWidget):
    """Bandeau bleu : icône, nom et rôle du plugin."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(96)

    def paintEvent(self, _evenement):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fond = QLinearGradient(0, 0, self.width(), 0)
        fond.setColorAt(0, QColor("#1d4e77"))
        fond.setColorAt(1, QColor("#2a6a9e"))
        p.fillRect(self.rect(), fond)
        QIcon(str(ICI / "icones" / "schemanc.svg")).paint(p, QRect(20, 16, 64, 64))
        p.setPen(QColor("white"))
        police = QFont(self.font())
        police.setPixelSize(30)
        police.setBold(True)
        p.setFont(police)
        p.drawText(QRect(102, 16, self.width() - 110, 40), Qt.AlignmentFlag.AlignVCenter, "SchémANC")
        police.setPixelSize(14)
        police.setBold(False)
        p.setFont(police)
        p.drawText(QRect(102, 56, self.width() - 110, 24), Qt.AlignmentFlag.AlignVCenter,
                   "L'assainissement non collectif, dessiné dans QGIS")
        p.end()


def _badge(texte, couleur, url):
    b = QPushButton(texte)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setToolTip(url)
    b.setAutoDefault(False)
    b.setStyleSheet(
        "QPushButton {background: %s; color: white; border: none; border-radius: 4px; padding: 4px 10px;}"
        "QPushButton:hover, QPushButton:focus {text-decoration: underline;}" % couleur
    )
    b.clicked.connect(lambda _coche=False: ouvrir(url))
    return b


def _texte(html):
    lbl = QLabel(html)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    lbl.setWordWrap(True)
    lbl.linkActivated.connect(lambda url: ouvrir(url))
    return lbl


class FenetreAPropos(QDialog):
    """Présentation du plugin, limites, auteur et liens."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("À propos de SchémANC")
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        page.addWidget(Bandeau())
        corps = QVBoxLayout()
        corps.setContentsMargins(20, 14, 20, 16)
        corps.setSpacing(10)
        page.addLayout(corps)

        badges = QHBoxLayout()
        badges.setSpacing(6)
        for texte, couleur, url in (
            ("Version " + version(), "#2a6a9e", DEPOT),
            ("QGIS 3.44 et 4", "#3d7a2a", "https://qgis.org"),
            ("Licence GPL v3", "#555f68", "https://www.gnu.org/licenses/gpl-3.0.html"),
            ("Format Flash-ANC 1.0", "#9a5300", "https://github.com/Cartoyoyo/Flash-ANC"),
        ):
            badges.addWidget(_badge(texte, couleur, url))
        badges.addStretch()
        corps.addLayout(badges)

        for paragraphe in PRESENTATION:
            corps.addWidget(_texte("<p align='justify'>%s</p>" % paragraphe))

        encadre = _texte("<b>À savoir</b><br>" + "<br>".join(A_SAVOIR))
        encadre.setObjectName("a_savoir")
        encadre.setStyleSheet(
            "QLabel#a_savoir {background: #fdf0dc; color: #3a2600; border: 1px solid #e08a1e;"
            " border-left: 5px solid #e08a1e; border-radius: 4px; padding: 8px 10px;}"
        )
        corps.addWidget(encadre)

        corps.addWidget(_texte(
            "<p align='justify'>Le format et les symboles des ouvrages viennent de Flash-ANC 1.0 "
            "du 27/12/2026, sous Licence Ouverte Etalab 2.0.</p>"
        ))
        corps.addWidget(_texte("Auteur : Yoan Laloux · <a href='%s'>LinkedIn</a>" % LINKEDIN))

        boutons = QHBoxLayout()
        documentation = QPushButton("Documentation (README)")
        documentation.setToolTip(README)
        documentation.setAutoDefault(False)
        documentation.clicked.connect(lambda _coche=False: ouvrir(README))
        fermer = QPushButton("Fermer")
        fermer.setDefault(True)
        fermer.clicked.connect(self.reject)
        boutons.addWidget(documentation)
        boutons.addStretch()
        boutons.addWidget(fermer)
        corps.addSpacing(4)
        corps.addLayout(boutons)

        self.ensurePolished()
        self.setFixedSize(LARGEUR, page.totalHeightForWidth(LARGEUR))
