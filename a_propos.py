# -*- coding: utf-8 -*-
"""Fenêtre « À propos » de SchémANC, sur le modèle de CanaPlan."""
from configparser import ConfigParser
from pathlib import Path

from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

ICI = Path(__file__).resolve().parent
IMAGES = ICI / "icones" / "a_propos"
DEPOT = "https://github.com/Cartoyoyo/SchemANC"
README = DEPOT + "/blob/main/README.md"
LINKEDIN = "https://www.linkedin.com/in/ylaloux/"
FLASH_ANC = "https://github.com/Cartoyoyo/Flash-ANC"
AUTEUR = "Yoan Laloux"
LARGEUR = 800

PRESENTATION = (
    "<p align='justify'>Réaliser un schéma de filière ANC clair, lisible et standardisé prend vite du temps. "
    "SchémANC simplifie ce travail. C'est l'implémentation libre du modèle d'échange Flash-ANC : "
    "une extension QGIS gratuite.</p>"
    "<p align='justify'>Vous dessinez directement sur la carte, dans un panneau à droite de QGIS. "
    "Le plugin sert à :</p>"
    "<ul>"
    "<li>créer des schémas de filières d'assainissement non collectif ;</li>"
    "<li>imprimer la filière sur une carte ;</li>"
    "<li>transmettre votre travail à celui qui en a besoin, sans qu'il ait à le redessiner ;</li>"
    "<li>tenir à jour l'inventaire de votre patrimoine ANC.</li>"
    "</ul>"
    "<p align='justify'>Le format et les symboles des ouvrages viennent de Flash-ANC, modèle 1.0 du 30/12/2026, "
    "sous Licence Ouverte Etalab 2.0.</p>"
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


def _trait():
    trait = QFrame()
    trait.setFrameShape(QFrame.Shape.HLine)
    trait.setFrameShadow(QFrame.Shadow.Sunken)
    return trait


def _liens(html):
    """Texte centré dont les liens passent par ouvrir()."""
    lbl = QLabel(html)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.linkActivated.connect(lambda url: ouvrir(url))
    return lbl


def _badges(*badges):
    """Rangée de badges cliquables : (nom de l'image, adresse)."""
    return _liens("&nbsp;&nbsp;".join(
        '<a href="%s"><img src="%s"></a>' % (url, (IMAGES / ("badge_%s.png" % nom)).as_posix())
        for nom, url in badges
    ))


class FenetreAPropos(QDialog):
    """Présentation du plugin, limites, auteur et liens."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("À propos de SchémANC")
        self.setModal(True)
        self.setMinimumWidth(LARGEUR)
        self.setWindowIcon(QIcon(str(ICI / "icones" / "schemanc.svg")))
        page = QVBoxLayout(self)
        page.setContentsMargins(24, 16, 24, 14)
        page.setSpacing(6)

        logo = QLabel()
        logo.setObjectName("logo")
        logo.setPixmap(QIcon(str(IMAGES / "logo_complet.svg")).pixmap(300, 78))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        page.addWidget(logo)
        page.addWidget(_badges(("qgis", "https://qgis.org"), ("flash_anc", FLASH_ANC), ("langue", README)))
        page.addWidget(_trait())

        presentation = QLabel(PRESENTATION)
        presentation.setTextFormat(Qt.TextFormat.RichText)
        presentation.setWordWrap(True)
        page.addWidget(presentation)

        encadre = QLabel("<b>À savoir</b> — " + " ".join(A_SAVOIR))
        encadre.setObjectName("a_savoir")
        encadre.setWordWrap(True)
        encadre.setAlignment(Qt.AlignmentFlag.AlignJustify)
        encadre.setStyleSheet(
            "QLabel#a_savoir {background: #FFF4E5; color: #6B4200; border: 1px solid #E0A040;"
            " border-radius: 4px; padding: 6px;}"
        )
        page.addWidget(encadre)
        page.addWidget(_trait())

        page.addWidget(_liens('<b>%s</b><br><a href="%s#historique">version %s</a>' % (AUTEUR, README, version())))
        page.addWidget(_badges(("github", DEPOT), ("linkedin", LINKEDIN)))
        page.addWidget(_trait())

        documentation = QPushButton("Documentation (README)")
        documentation.setToolTip(README)
        documentation.setAutoDefault(False)
        documentation.clicked.connect(lambda _coche=False: ouvrir(README))
        fermer = QPushButton("Fermer")
        fermer.setDefault(True)
        fermer.setFixedWidth(100)
        fermer.clicked.connect(self.accept)
        boutons = QHBoxLayout()
        boutons.addStretch()
        boutons.addWidget(documentation)
        boutons.addWidget(fermer)
        boutons.addStretch()
        page.addLayout(boutons)

        # hauteur exacte pour la largeur imposée (le sizeHint la surestime)
        self.ensurePolished()
        self.resize(LARGEUR, page.totalHeightForWidth(LARGEUR))
