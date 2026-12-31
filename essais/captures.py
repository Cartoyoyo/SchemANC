# -*- coding: utf-8 -*-
"""Captures du README, dans le vrai programme QGIS : qgis --profiles-path <temporaire> --code essais/captures.py.

Filière FICTIVE sur la photo aérienne de l'IGN. Le bâtiment est public (une mairie de village) : aucune propriété privée au premier plan, pas de cadastre.
"""
import os, sys, traceback
from pathlib import Path
from qgis.core import QgsProject, QgsRectangle, QgsSettings
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, QRect, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QImage, QMouseEvent, QPainter, QPalette
from qgis.PyQt.QtTest import QTest
from qgis.PyQt.QtWidgets import QApplication, QFileDialog, QLineEdit, QMessageBox, QPushButton, QTabWidget, QToolButton
from qgis.utils import iface
sortie = Path(os.environ["SCHEMANC_ESSAI"]); sortie.mkdir(parents=True, exist_ok=True)
RACINE = Path(os.environ["SCHEMANC_RACINE"]); sys.path.insert(0, str(RACINE.parent))
journal = open(str(sortie / "journal.txt"), "w", encoding="utf-8", buffering=1)
import faulthandler; faulthandler.dump_traceback_later(500, file=journal, exit=True)     # bloqué : dire où, puis sortir
attendre = QTest.qWait

CENTRE = (648030, 6571469)     # Lambert 93 : devant le bâtiment, le terrain libre est à l'est


def photo_ign():
    """Dans le groupe « Fond de plan », seule la photo aérienne reste allumée."""
    for n in QgsProject.instance().layerTreeRoot().findGroup("Fond de plan").findLayers(): n.setItemVisibilityChecked(n.name().startswith("Photo"))


def captures():
    import SchemANC
    from SchemANC import catalogue as c, gestes as g, panneau
    for x in list(sortie.glob("*.gpkg*")) + list(sortie.glob("*.gml")): x.unlink()
    pal = QApplication.palette(); pal.setColor(QPalette.ColorRole.Highlight, QColor("#0078d7")); pal.setColor(QPalette.ColorRole.HighlightedText, QColor("white")); QApplication.setPalette(pal)     # même bleu sur tous les PC
    fen = iface.mainWindow(); fen.resize(1366, 700); fen.show(); attendre(300)
    pl = SchemANC.classFactory(iface); pl.initGui(); QgsSettings().remove("schemanc"); QgsSettings().setValue("schemanc/dossier", str(sortie))
    vrais_reglages = panneau.demander_reglages
    panneau.demander_reglages = lambda p, a: dict(redacteur="Camille Exemple", organisme="Bureau d'études fictif", metier="bureau_etudes"); panneau.demander_remplacer = lambda p, n: True; panneau.demander_export = lambda *a: "gml"
    chemin = [str(sortie / "mes_filieres.gpkg")]
    QFileDialog.getSaveFileName = staticmethod(lambda p, t, d, f: (chemin[0], f)); QFileDialog.getOpenFileName = staticmethod(lambda p, t, d, f: (chemin[0], f))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    sys.excepthook = lambda t, x, tb: print("ERREUR", "".join(traceback.format_exception(t, x, tb)), file=journal, flush=True)      # QGIS les affiche sur la carte
    pl.action.trigger(); attendre(300); p, o, k = pl.panneau, pl.outil, iface.mapCanvas(); v = k.viewport()
    def photo(nom):
        attendre(1500); k.waitWhileRendering(); iface.messageBar().clearWidgets(); attendre(300)      # pas de message de QGIS sur l'image
        coin = k.mapTo(fen, QPoint(0, 0)); fen.grab(QRect(coin.x(), coin.y(), fen.width() - coin.x(), k.height())).save(str(sortie / (nom + ".png")))
    def bouton(texte, dans=None):
        return next(b for b in (dans or p).findChildren(QPushButton) + (dans or p).findChildren(QToolButton) if b.isVisible() and texte in b.text().replace("&", ""))
    appuie = lambda texte, dans=None: (QTest.mouseClick(bouton(texte, dans), Qt.MouseButton.LeftButton), attendre(80))
    G, R = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    def envoie(t, q, b, bs): QApplication.sendEvent(v, QMouseEvent(t, QPointF(q), QPointF(v.mapToGlobal(q)), b, bs, Qt.KeyboardModifier.NoModifier)); QApplication.processEvents()
    px = lambda x, y: QPoint(round(o._ecran((x, y)).x()), round(o._ecran((x, y)).y()))
    survol = lambda *xy: envoie(QEvent.Type.MouseMove, px(*xy), R, R)
    def clic(*xy): survol(*xy); envoie(QEvent.Type.MouseButtonPress, px(*xy), G, G); envoie(QEvent.Type.MouseButtonRelease, px(*xy), G, R); attendre(30)
    appuie("Nouveau projet"); attendre(600)
    X, Y = CENTRE; photo_ign()
    cadre = lambda: (k.setExtent(QgsRectangle(X - 21, Y - 16, X + 31, Y + 16)), k.refresh(), attendre(400))
    cadre()
    def remplir():
        d = QApplication.activeModalWidget()
        if d is None: QTimer.singleShot(200, remplir); return
        essais = []
        def creer():      # la recherche de la commune peut être lente, voire abandonnée après 8 s
            if QApplication.activeModalWidget() is not d: return      # fiche déjà fermée
            d.numero.setText("EXEMPLE"); essais.append(1)
            if len(essais) > 10 and not d.commune.text().strip(): d.commune.setText("23009")      # Auge, la commune de CENTRE
            if d.commune.text().strip(): bouton("Créer", d).click()
            QTimer.singleShot(1000, creer)
        QTimer.singleShot(2500, creer)
    appuie("Filière"); QTimer.singleShot(200, remplir); clic(X - 11, Y + 1); cadre()
    def poser(famille, court, x, y):
        if o.mode != "ouvrage": appuie("Ouvrage")
        appuie(famille); t = next(t for t in c.TYPES.values() if t.court == court)
        QTest.mouseClick(next(z for z in p.findChildren(panneau.Choix) if z.isVisible() and t.libelle in (z.toolTip(), z.text(), z.accessibleName())), G); attendre(50); clic(X + x, Y + y); return o.sel
    fosse = poser("Prétraitement", "Fosse toutes eaux", 2.5, 0); survol(X + 10, Y); photo("poser")
    rr = poser("Regards", "Regard de répartition", 10, 0); tr = poser("Traitement", "Tranchées d'épandage", 22, 0); poser("Ventilation", "Ventilation primaire", -9, 6)
    de = lambda i: next(z for z in o.objets if z["id"] == i); port = lambda i, n: g.ports(de(i))[n][1:]
    appuie("Conduite"); clic(X - 5, Y); clic(*port(fosse, 0)); clic(*port(fosse, 1)); clic(*port(rr, 0)); clic(*port(rr, 1)); survol(*port(tr, 0)); photo("relier"); clic(*port(tr, 0))
    appuie("Sélection"); clic(X + 2.5, Y); e = next(e for e in p.findChildren(QLineEdit) if e.isVisible() and e.isEnabled()); e.setFocus(); e.selectAll(); QTest.keyClicks(e, "4"); QTest.keyClick(e, Qt.Key.Key_Tab); attendre(100); photo("fiche")
    print([(z["table"], z["v"]["type"], [(round(a - X, 1), round(b - Y, 1)) for a, b in z["pts"]]) for z in o.objets], file=journal)
    chemin[0] = str(sortie / "recu.gml"); appuie("Exporter"); attendre(200); iface.messageBar().clearWidgets(); appuie("Importer"); cadre(); clic(X + 22, Y); photo("importer")
    iface.messageBar().clearWidgets()
    # la question « nouvelle filière ? » et les réglages : les fenêtres seules
    def fenetre(ouvrir, preparer=lambda d: None):
        """Image de la fenêtre qu'ouvre « ouvrir », fermée ensuite."""
        vu = []
        def prendre():
            d = QApplication.activeModalWidget()
            if d is None: QTimer.singleShot(100, prendre); return
            preparer(d); attendre(200); vu.append(d.grab().toImage()); d.reject()
        QTimer.singleShot(300, prendre); ouvrir(); return vu[0]
    fenetre(lambda: panneau.demander_loin(p, "EXEMPLE", 450, None)).save(str(sortie / "question.png"))
    reglages = lambda: vrais_reglages(p, dict(redacteur="Camille Exemple", organisme="Bureau d'études fictif", metier="bureau_etudes", questions=True, distance=300))
    deux = [fenetre(reglages, lambda d, i=i: d.findChild(QTabWidget).setCurrentIndex(i)) for i in (0, 1)]
    toile = QImage(deux[0].width() + deux[1].width() + 16, max(i.height() for i in deux), QImage.Format.Format_ARGB32); toile.fill(Qt.GlobalColor.transparent)
    q = QPainter(toile); q.drawImage(0, 0, deux[0]); q.drawImage(deux[0].width() + 16, 0, deux[1]); q.end(); toile.save(str(sortie / "reglages.png"))
    def plan():
        d = QApplication.activeModalWidget()
        if d is None: QTimer.singleShot(200, plan); return
        d.echelle.setCurrentIndex(d.echelle.findData(250)); attendre(1500); chemin[0] = str(sortie / "plan.pdf"); bouton("Enregistrer en PDF", d).click()
    QTimer.singleShot(300, plan); appuie("Imprimer le plan"); pl.unload()


def lancer():
    try: captures(); print("9.9.9 fini", file=journal)
    except Exception: print(traceback.format_exc(), file=journal)
    journal.flush(); os._exit(0)


QTimer.singleShot(1500, lancer)
