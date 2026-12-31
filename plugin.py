# -*- coding: utf-8 -*-
"""Assemblage : relie le panneau, l'outil de la carte, le magasin et le projet QGIS."""
import datetime
import re
from pathlib import Path

from qgis.core import Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject, QgsRectangle
from qgis.PyQt.QtCore import QObject, Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import QAbstractButton, QAction, QApplication, QFileDialog, QMessageBox, QPushButton

from . import gestes as g
from . import projet
from .catalogue import AUTOUR, CONDUITE, CONTOUR, FILIERE, METIERS, OUVRAGES, REDACTEUR, derniere_modif, phrase_signature
from .magasin import ErreurMagasin, Magasin

ICI = Path(__file__).resolve().parent
REGLAGE = "schemanc/"
DISTANCE = 300    # mètres : au-delà de la filière en cours, ou en deçà d'une autre, on demande « nouvelle ou existante ? »
FRANCE = (100000.0, 6050000.0, 1240000.0, 7110000.0)    # métropole, en Lambert 93


class SchemANC(QObject):
    def __init__(self, iface):
        super().__init__()
        self.iface = iface
        self.panneau = self.outil = self.magasin = self.action = None
        self.filiere = None          # identifiant de la filière courante
        self._attente = None         # valeurs d'une filière neuve, en attente de son emplacement
        self._communes = {}
        self._redessin = QTimer(self)
        self._redessin.setSingleShot(True)
        self._redessin.setInterval(500)
        self._redessin.timeout.connect(self._redessiner)

    # ------------------------------------------------------------ vie du plugin
    def initGui(self):
        self.action = QAction(QIcon(str(ICI / "icones" / "schemanc.svg")), "SchémANC", self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setToolTip("Dessiner une filière d'assainissement non collectif")
        self.action.triggered.connect(self.montrer)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("SchémANC", self.action)
        self.autres_actions = []
        for texte, f in (("Réglages…", lambda _=False: self.reglages(True)), ("À propos…", lambda _=False: self.a_propos())):
            a = QAction(texte, self.iface.mainWindow())
            a.triggered.connect(f)
            self.iface.addPluginToMenu("SchémANC", a)
            self.autres_actions.append(a)

    def unload(self):
        self.iface.removeToolBarIcon(self.action)
        self.iface.removePluginMenu("SchémANC", self.action)
        for a in self.autres_actions:
            self.iface.removePluginMenu("SchémANC", a)
            a.deleteLater()
        self.action.deleteLater()
        self._redessin.stop()
        if self.panneau:
            p = QgsProject.instance()
            for signal, f in ((p.readProject, self._projet_change), (p.cleared, self._projet_change), (p.layersWillBeRemoved, self._couches_retirees)):
                signal.disconnect(f)
            self.panneau.visibilityChanged.disconnect(self._visible)     # le panneau l'émet encore pendant sa destruction
            self.iface.mapCanvas().mapToolSet.disconnect(self._outil_change)
            self.iface.mapCanvas().unsetMapTool(self.outil)
            self.outil.fermer()
            self.iface.removeDockWidget(self.panneau)
            self.panneau.deleteLater()
            self.panneau = self.outil = self.magasin = None

    def _construire(self):
        from .outils import OutilDessin
        from .panneau import Panneau
        self.panneau = p = Panneau(self.iface.mainWindow())
        self.outil = o = OutilDessin(self.iface.mapCanvas())
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, p)
        p.visibilityChanged.connect(self._visible)
        p.filiere_choisie.connect(self._filiere_choisie)
        p.nouvelle.connect(self.nouvelle)
        p.importer.connect(self.importer)
        p.exporter.connect(self.exporter)
        p.fiche_filiere.connect(self.fiche)
        p.effacer_filiere.connect(lambda: self._effacer_filiere(self.filiere))
        p.outil.connect(self.prendre)
        p.type_choisi.connect(lambda table, code: self.prendre("conduite" if table == CONDUITE else "ouvrage"))
        p.type_tire.connect(self._tirer)
        p.modifie.connect(lambda i, v: self.ecrire(g.modifier(self.outil.objets, i, **v), "Modifier", i))
        p.inverser.connect(lambda i: self.ecrire(g.inverser(self.outil.objets, i), "Inverser le sens", i))
        p.dupliquer.connect(self._dupliquer)
        p.supprimer.connect(o.effacer)
        p.annuler.connect(self.annuler)
        p.retablir.connect(self.retablir)
        p.imprimer.connect(self.imprimer)
        p.a_propos.connect(self.a_propos)
        p.reglages.connect(lambda: self.reglages(True))
        p.creer_fichier.connect(self.creer_fichier)
        p.ouvrir_fichier.connect(self.ouvrir_fichier)
        o.geste.connect(self.ecrire)
        o.confirmer = self._confirmer_lieu
        o.choisi.connect(lambda _i: self._fiche_objet())
        o.point.connect(self._placer)
        o.filiere_visee.connect(self._effacer_filiere)
        o.trouver = self._filiere_sous
        o.filiere_cliquee.connect(self._filiere_cliquee)
        o.abandon.connect(lambda: self.prendre("selection"))
        o.aide.connect(lambda t: self.iface.statusBarIface().showMessage(t))
        o.annuler.connect(self.annuler)
        o.retablir.connect(self.retablir)
        self.iface.mapCanvas().mapToolSet.connect(self._outil_change)
        q = QgsProject.instance()
        q.readProject.connect(self._projet_change)
        q.cleared.connect(self._projet_change)
        q.layersWillBeRemoved.connect(self._couches_retirees)

    def montrer(self, oui=True):
        neuf = self.panneau is None
        if neuf:
            if not oui:
                return
            self._construire()
        self.panneau.setVisible(oui)
        if oui:
            self.panneau.raise_()
        if neuf:
            self._projet_change()
        if oui:
            self._rouvrir()
        if neuf:
            self.reglages()

    def _visible(self, oui):
        self.action.setChecked(oui or not self.panneau.isHidden())
        if self.panneau.isHidden() and self.iface.mapCanvas().mapTool() is self.outil:     # panneau fermé : la carte retrouve ses outils
            self.iface.mapCanvas().unsetMapTool(self.outil)

    # ------------------------------------------------------------ messages
    def dire(self, texte, niveau=Qgis.MessageLevel.Info, duree=5):
        self.iface.messageBar().pushMessage("SchémANC", texte, niveau, duree)

    def alerter(self, texte):
        self.dire(str(texte), Qgis.MessageLevel.Warning, 8)

    # ------------------------------------------------------------ fichier de travail
    def _projet_change(self, *_):
        couches = projet.retrouver(QgsProject.instance())
        self._brancher(couches)

    def _couches_retirees(self, ids):
        if self.magasin and any(c.id() in ids for c in self.magasin.couches.values()):
            self._brancher(None)

    def _brancher(self, couches):
        self.magasin = self.filiere = self._attente = None
        self._effaces = set()     # filières où un objet a été effacé : une suppression ne laisse aucune signature
        try:
            if couches:
                self.magasin = Magasin(couches, self)
                self.magasin.change.connect(self._recharger)
                self.magasin.change.connect(self._redessin.start)
        except ErreurMagasin as e:
            self.alerter(e)
        self.panneau.sans_fichier(self.magasin is None)
        if self.magasin is None and self.iface.mapCanvas().mapTool() is self.outil:
            self.iface.mapCanvas().unsetMapTool(self.outil)
        self._recharger()
        if self.magasin:
            chemin = next(iter(couches.values())).source().split("|")[0]
            self.panneau.montrer_projet(chemin)
            self._reglages().setValue(REGLAGE + "fichier", chemin)     # le dernier ouvert : il reviendra
            f = self.magasin.filieres()
            if f:
                self.ouvrir_filiere(f[0]["id"], zoom=False)
            if self.iface.mapCanvas().mapTool() is not self.outil:
                self.panneau.montrer_outil("aucun")

    def _dossier(self, sorte="dossier"):
        return QgsApplication.instance() and self._reglages().value(REGLAGE + sorte, str(Path.home()))

    @staticmethod
    def _reglages():
        from qgis.core import QgsSettings
        return QgsSettings()

    def _choisir_chemin(self, titre, filtre, nom=None):
        """Chemin choisi, ou None. nom : proposer d'enregistrer sous ce nom."""
        d = Path(self._dossier())
        f = QFileDialog.getSaveFileName(self.panneau, titre, str(d / nom), filtre) if nom else QFileDialog.getOpenFileName(self.panneau, titre, str(d), filtre)
        if not f[0]:
            return None
        self._reglages().setValue(REGLAGE + "dossier", str(Path(f[0]).parent))
        c = Path(f[0])
        if nom and c.suffix.lower() != Path(nom).suffix:     # nom complété : la fenêtre n'a pas pu demander s'il existe déjà
            c = c.with_name(c.name + Path(nom).suffix)
            if c.exists() and QMessageBox.question(self.panneau, titre, "Le fichier %s existe déjà. Le remplacer ?" % c.name) != QMessageBox.StandardButton.Yes:
                return None
        if nom and any(Path(l.source().split("|")[0]) == c for l in QgsProject.instance().mapLayers().values()):
            self.alerter("Ce fichier est ouvert dans le projet. Choisissez un autre nom.")
            return None
        return c

    def creer_fichier(self):
        dossier, nom, n = Path(self._dossier()), "filieres_anc.gpkg", 1
        while (dossier / nom).exists():     # proposer un nom libre : jamais un dessin déjà fait
            n += 1
            nom = "filieres_anc_%d.gpkg" % n
        c = self._choisir_chemin("Nouveau projet", "GeoPackage (*.gpkg)", nom)
        if c:
            try:
                projet.creer_fichier(c, ecraser=True)    # la fenêtre d'enregistrement a déjà demandé la confirmation
            except OSError as e:
                self.alerter("Le fichier ne peut pas être créé : %s" % e)
                return
            self._ouvrir(c)

    def ouvrir_fichier(self):
        c = self._choisir_chemin("Charger un projet", "GeoPackage (*.gpkg)")
        if c:
            self._ouvrir(c)

    def _rouvrir(self):
        """À l'ouverture du panneau : le dernier fichier revient, sans aucune question."""
        if self.magasin or any(c.customProperty(projet.PROP) for c in QgsProject.instance().mapLayers().values()):
            return     # le projet QGIS a déjà ses couches SchémANC : on n'y touche pas
        chemin = self._reglages().value(REGLAGE + "fichier", "")
        if chemin and Path(chemin).is_file():
            self._ouvrir(Path(chemin), auto=True)

    def _ouvrir(self, chemin, auto=False):
        """auto : réouverture du dernier fichier ; rien n'est demandé, et un projet QGIS déjà rempli garde sa vue."""
        faute = projet.controler_fichier(chemin)
        if faute and not auto and projet.niveau(chemin) == "0.1":
            if QMessageBox.question(self.panneau, "Fichier Flash-ANC 0.1", "Ce fichier est en version 0.1. SchémANC doit y ajouter une table. Une copie de sauvegarde est faite à côté. Continuer ?") != QMessageBox.StandardButton.Yes:
                return
            try:
                copie = projet.mettre_a_niveau(chemin)
            except projet.ErreurProjet as e:
                self.alerter(e)
                return
            if copie:
                self.dire("Fichier mis à niveau. Ancienne version gardée : %s" % Path(copie).name, duree=10)
            faute = projet.controler_fichier(chemin)
        if faute:
            self.alerter(faute)
            return
        p = QgsProject.instance()
        demander = lambda: QMessageBox.question(self.panneau, "Système de coordonnées", "SchémANC dessine en Lambert 93. Le projet est dans un autre système : les entrées et sorties ne tomberont pas pile sur les icônes. Passer le projet en Lambert 93 ?") == QMessageBox.StandardButton.Yes
        vide = not p.mapLayers()
        if not projet.scr(p, (lambda: False) if auto else demander) and auto:
            self.alerter("Le projet QGIS n'est pas en Lambert 93 : les entrées et sorties ne tomberont pas pile sur les icônes.")
        if vide:
            projet.fonds(p)
        try:
            self._brancher(projet.ouvrir(p, chemin))
        except projet.ErreurProjet as e:
            self.alerter(e)
            return
        if auto and not vide:
            return
        if self.filiere:
            self.prendre("selection")
        cadrer = self.zoomer if self.filiere else (lambda: self._cadrer(*FRANCE)) if vide else None
        if cadrer:
            cadrer()
            QTimer.singleShot(300, lambda: self.magasin and cadrer())      # QGIS recadre lui-même un projet vide, juste après l'ajout des couches

    # ------------------------------------------------------------ réglages
    def reglages(self, redemander=False):
        """Technicien, organisme et métier de la personne qui dessine : demandés une fois, puis changés par le menu."""
        lus = {k: self._reglages().value(REGLAGE + k, "") or "" for k in (REDACTEUR, "organisme", "metier")}
        lus["questions"], lus["distance"] = self._questions(), self._seuil()
        if redemander or not lus[REDACTEUR] or not lus["organisme"] or lus["metier"] not in METIERS:
            from .panneau import demander_reglages
            lus = demander_reglages(self.panneau or self.iface.mainWindow(), lus) or lus
            for k, x in lus.items():
                self._reglages().setValue(REGLAGE + k, x)
        if self.panneau:
            self._resume()

    def _moi(self, filiere=False):
        """Signature du réglage, à la date du jour ; avec le métier pour une filière."""
        lire = lambda k: self._reglages().value(REGLAGE + k, "") or None
        v = {REDACTEUR: lire(REDACTEUR), "organisme": lire("organisme"), "date_dessin": datetime.date.today().isoformat()}
        return dict(v, dessine_par=lire("metier")) if filiere else v

    # ------------------------------------------------------------ filières
    def _objet_filiere(self):
        return self.magasin.present(FILIERE, self.filiere) if self.magasin and self.filiere else None

    def _recharger(self):
        """Après chaque changement des données : listes, outil, fiche."""
        m = self.magasin
        f = m.filieres() if m else []
        if self.filiere not in [o["id"] for o in f]:
            self.filiere = f[0]["id"] if f else None
        self.panneau.montrer_filieres([(o["id"], o["v"].get("numero") or "Sans numéro") for o in f], self.filiere)
        self.outil.reperes = {o["id"]: o["pts"][0] for o in f}
        self.outil.charger(self.filiere, m.objets(self.filiere) if self.filiere else [])
        self.panneau.historique(m.peut_annuler if m else None, m.peut_retablir if m else None)
        if not self.filiere and self.outil.mode in ("ouvrage", "conduite"):
            self.outil.regler("selection")
            self.panneau.montrer_outil("selection")
        self._resume()
        self._fiche_objet()

    def _compte(self, joint=", "):
        n = lambda x, mot: "%d %s%s" % (x, mot, "s" if x > 1 else "")
        o = self.outil.objets
        autour = sum(z["table"] == AUTOUR for z in o)
        texte = joint.join((n(sum(z["table"] in OUVRAGES for z in o) - autour, "ouvrage"), n(sum(z["table"] == CONDUITE for z in o), "conduite")))
        return texte + (", %d autour" % autour if autour else "")

    def _redessiner(self):
        """Second dessin, carte au repos : QGIS 3.44 garde parfois l'ancienne image des étiquettes après un changement."""
        if self.iface.mapCanvas().isDrawing():
            self._redessin.start()
        elif self.magasin:
            for c in self.magasin.couches.values():
                c.triggerRepaint()

    def _resume(self):
        f = self._objet_filiere()
        if f:
            metier = METIERS.get(f["v"].get("dessine_par"), "")
            self.panneau.resume(self._compte() + (" · " + metier if metier else ""))
        else:
            self.panneau.resume("Aucune filière" if self.magasin else "")

    def _fiche_objet(self):
        i = self.outil.sel
        self.panneau.montrer_objet(next((o for o in self.outil.objets if o["id"] == i), None))

    def ouvrir_filiere(self, ident, zoom=True):
        self.filiere = ident
        self.outil.choisir(None)
        self._recharger()
        if zoom:
            self.zoomer()

    def zoomer(self):
        f = self._objet_filiere()
        e = g.emprise(self.outil.objets) or (g.emprise([f], 15.0) if f else None)
        if e:
            self._cadrer(*e)

    def _cadrer(self, *e):
        c = self.iface.mapCanvas()
        t = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:2154"), c.mapSettings().destinationCrs(), QgsProject.instance())
        r = t.transformBoundingBox(QgsRectangle(*e))
        r.scale(1.15)
        c.setExtent(r)
        c.refresh()

    def _filiere_choisie(self, ident):
        self.ouvrir_filiere(ident)
        if self.iface.mapCanvas().mapTool() is not self.outil:
            self.prendre("selection")

    def _filiere_sous(self, p, tol):
        """Filière dont le rond, un ouvrage ou une conduite est sous le point, ou None."""
        rond = self.outil._repere(p, tol)
        if rond:
            return rond
        dessins = {o["id"]: (f["id"], o) for f in self.magasin.filieres() for o in self.magasin.objets(f["id"]) if o["table"] != CONTOUR}
        i = g.sous([o for _f, o in dessins.values()], p, tol)
        return dessins[i][0] if i else None

    def _filiere_cliquee(self, ident):
        """Bouton « Choisir » : la filière cliquée devient la filière en cours et sa fiche s'ouvre ; la carte ne bouge pas."""
        self.ouvrir_filiere(ident, zoom=False)
        self.prendre("selection")
        self.fiche()

    def _numero_suivant(self):
        n = [int(m.group(1)) for f in self.magasin.filieres() for m in [re.fullmatch(r"F-(\d+)", f["v"].get("numero") or "")] if m]
        return "F-%d" % (max(n, default=0) + 1)

    def nouvelle(self):
        if not self.magasin:
            return
        self.reglages()
        self._attente = dict(numero=self._numero_suivant(), nature_plan="schema_indicatif", **self._moi(True))
        self.panneau.montrer_outil("point")
        self._prendre_carte("point")

    def _questions(self):
        """Réglage « nouvelle filière ou existante ? » : demandé tant qu'il n'est pas décoché."""
        return self._reglages().value(REGLAGE + "questions", True, type=bool)

    def _seuil(self):
        """La distance réglée pour la question, en mètres."""
        return self._reglages().value(REGLAGE + "distance", DISTANCE, type=int)

    def _distance(self, f, p):
        return g.distance([f] + self.magasin.objets(f["id"]), p)

    def _voisine(self, p, sauf=None):
        """(filière la plus proche du point à moins de la distance réglée, sa distance) ; (None, 0) s'il n'y en a pas."""
        d, f = min(((self._distance(f, p), f) for f in self.magasin.filieres() if f["id"] != sauf), key=lambda z: z[0], default=(0, None))
        return (f, d) if f and d < self._seuil() else (None, 0)

    def _confirmer_lieu(self, x, y):
        """Avant de poser un ouvrage ou de commencer une conduite. Vrai : on dessine, dans la filière en cours, qui a pu changer."""
        f = self._objet_filiere()
        if not f or not self._questions():
            return True
        metres = self._distance(f, (x, y))
        if metres <= self._seuil():
            return True
        from .panneau import demander_loin
        voisine, a_cote = self._voisine((x, y), sauf=f["id"])
        nom = lambda z: z["v"].get("numero") or "sans numéro"
        reponse = demander_loin(self.panneau, nom(f), metres, nom(voisine) if voisine else None, a_cote)
        if reponse == "voisine":
            self.ouvrir_filiere(voisine["id"], zoom=False)
        elif reponse == "nouvelle":     # le point cliqué devient l'emplacement de la filière ; le clic suivant dessine
            self.reglages()     # demandés s'ils manquent : sans organisme, la filière ne s'exporte pas
            self._creer(dict(numero=self._numero_suivant(), nature_plan="schema_indicatif", **self._moi(True)), x, y)
        return reponse in ("continuer", "voisine")

    def _creer(self, v, x, y):
        """Nouvelle filière à cet endroit : sa fiche s'ouvre ; vrai si elle est créée."""
        i = g.nouvel_id()
        f = {"table": FILIERE, "id": i, "v": dict(v, id=i), "pts": [(x, y)]}
        if not self._fiche(f, neuve=True):
            return False
        self.filiere = i
        self._recharger()
        return True

    def _placer(self, x, y):
        """Emplacement cliqué : la commune est cherchée, puis la fiche s'ouvre."""
        v, self._attente = self._attente, None
        self.outil.regler("selection")
        if v is None:
            return
        voisine, metres = self._voisine((x, y)) if self._questions() else (None, 0)
        if voisine:
            from .panneau import demander_pres
            reponse = demander_pres(self.panneau, voisine["v"].get("numero") or "sans numéro", metres)
            if reponse == "modifier":
                self.ouvrir_filiere(voisine["id"], zoom=False)
                self.prendre("ouvrage")
                return
            if reponse != "nouvelle":
                self.panneau.montrer_outil("selection")
                return
        if self._creer(v, x, y):
            self.prendre("ouvrage")
        else:
            self.panneau.montrer_outil("selection")

    def fiche(self):
        f = self._objet_filiere()
        if f:
            self._fiche(f)

    def _fiche(self, f, neuve=False):
        """Fiche d'une filière ; vrai si elle est enregistrée."""
        from .panneau import FicheFiliere
        modif = None if neuve else derniere_modif(f, self.magasin.objets(f["id"]))
        d = FicheFiliere(self.panneau, f, neuve=neuve, moi=self._moi(True), modif=phrase_signature(modif, "Modifié") if modif else "")
        ouverte = [True]

        def trouvee(code, nom):
            if ouverte[0]:
                d.commune_trouvee(code, nom)
                if code:
                    self._communes[code] = nom
        d.chercher.connect(lambda: projet.chercher_commune(*f["pts"][0], trouvee))
        if neuve and not f["v"].get("insee_commune"):
            QTimer.singleShot(0, lambda: ouverte[0] and projet.chercher_commune(*f["pts"][0], trouvee))
        if not neuve:
            d.supprimer.connect(lambda: self._supprimer_filiere(f, d))
        oui = d.exec()
        ouverte[0] = False
        valeurs = d.valeurs()
        d.deleteLater()
        if not oui:
            return False
        n = g.copie(f, **valeurs)
        return self.ecrire([(None if neuve else f, n)], "Nouvelle filière" if neuve else "Modifier la filière")

    def _effacer_filiere(self, ident):
        """Outil « Effacer » : bouton du panneau, ou clic sur le rond d'une filière."""
        f = self.magasin.present(FILIERE, ident) if self.magasin and ident else None
        if f and self._supprimer_filiere(f):
            self.prendre("selection")

    def _supprimer_filiere(self, f, fenetre=None):
        """Demande confirmation ; vrai si la filière est supprimée."""
        o = self.magasin.objets(f["id"])
        n = sum(z["table"] != CONTOUR for z in o)
        contenu = " et ses %d objets" % n if n > 1 else " et son objet" if n else ""
        b = QMessageBox.StandardButton
        if QMessageBox.question(fenetre or self.panneau, "Effacer la filière", "Effacer la filière %s%s ? Vous pourrez annuler avec Ctrl+Z." % (f["v"].get("numero") or "sans numéro", contenu), b.Yes | b.No, b.No) != b.Yes:
            return False
        if fenetre:
            fenetre.reject()
        return self.ecrire(g.supprimer_filiere(o, f), "Effacer la filière")

    # ------------------------------------------------------------ outils
    def prendre(self, nom):
        """Bouton d'outil du panneau, ou type choisi dans la palette."""
        if not self.magasin or not self.filiere:
            self._attente = None
            self.outil.regler("selection")
            self.panneau.montrer_outil("selection")
            if self.magasin and nom != "selection":
                self.dire("Cliquez d'abord « Filière » pour en créer une.")
            return
        self._attente = None
        if nom == "effacer" and self.outil.sel:
            self.outil.effacer(self.outil.sel)
            return
        if nom == "modifier":
            nom = "selection"
        self.panneau.montrer_outil(nom)
        if nom != "selection":
            self.outil.choisir(None)
        self._prendre_carte(nom, self.panneau.type_courant() if nom != "selection" else None)

    def _tirer(self, pos, lache):
        """Tuile de la palette tirée sur la carte. Une fois l'ouvrage posé, sa fiche s'ouvre."""
        v = self.iface.mapCanvas().viewport()
        q = v.mapFromGlobal(pos)
        if self.outil.glisser(q if v.rect().contains(q) else None, lache):
            self.prendre("modifier")

    def _prendre_carte(self, mode, type_=None):
        self.outil.regler(mode, type_)
        c = self.iface.mapCanvas()
        if c.mapTool() is not self.outil:
            c.setMapTool(self.outil)
        self.outil._dire()
        if mode != "selection":
            c.setFocus()

    def _outil_change(self, nouveau, _ancien=None):
        """L'utilisateur a pris un autre outil de QGIS : le panneau ne montre plus d'outil de pose."""
        if nouveau is not self.outil and self.panneau:
            self._attente = None
            self.outil.regler("selection")
            self.panneau.montrer_outil("aucun")

    # ------------------------------------------------------------ gestes
    def ecrire(self, ops, libelle, ident=None):
        """Écrit un geste, signé du nom du réglage sur l'objet visé (voir gestes.signer)."""
        self._rendre_clavier()
        ops = g.signer(ops, self._moi(), ident)
        try:
            fait = self.magasin.appliquer(ops, libelle)
            if any(b is None and a and a["table"] != CONTOUR for a, b in ops):
                self._effaces.add(self.filiere)
            return fait
        except ErreurMagasin as e:
            self.alerter(e)
            self._recharger()
            return False

    def _rendre_clavier(self):
        """Après un bouton du panneau, le clavier revient à la carte : Ctrl+Z y annule notre geste, pas celui de la couche active."""
        f = QApplication.focusWidget()
        if isinstance(f, QAbstractButton) and self.panneau.isAncestorOf(f):
            self.iface.mapCanvas().setFocus()

    def _dupliquer(self, ident):
        ops = g.dupliquer(self.outil.objets, ident)
        if self.ecrire(ops, "Dupliquer"):
            self.outil.choisir(ops[0][1]["id"])

    def _historique(self, faire, mot):
        if not self.magasin:
            return
        try:
            fait = faire()
            if fait:
                self.iface.statusBarIface().showMessage("%s : %s" % (mot, fait))
        except ErreurMagasin as e:
            self.alerter(e)

    def annuler(self):
        self._historique(self.magasin and self.magasin.annuler, "Annulé")

    def retablir(self):
        self._historique(self.magasin and self.magasin.retablir, "Rétabli")

    # ------------------------------------------------------------ échange et plan
    def importer(self):
        from . import echange
        from .panneau import demander_meme, demander_remplacer, montrer_notes
        if not self.magasin:
            return
        c = self._choisir_chemin("Importer une filière", "Flash-ANC (*.gml *.gpkg)")
        if not c:
            return
        try:
            lots = echange.lire(c)
            notes, recu = [], []
            for lot in lots:
                remplacer = echange.deja_la(self.magasin, lot)
                numero = lot["filiere"]["v"].get("numero") or "Sans numéro"
                if remplacer and not demander_remplacer(self.panneau, numero):
                    continue
                voisine = None if remplacer else echange.meme_numero(self.magasin, lot)
                if voisine:
                    choix = demander_meme(self.panneau, numero)
                    if not choix:
                        continue
                    if choix == "remplacer":
                        echange.rattacher(lot, voisine["id"])
                        remplacer = True
                self.magasin.appliquer(echange.ops_import(self.magasin, lot, remplacer), "Importer %s" % numero)
                self._effaces.discard(lot["filiere"]["id"])     # la filière vient d'être remplacée : ses effacements d'avant ne comptent plus
                recu.append(lot["filiere"]["id"])
                notes += lot["notes"]
        except (echange.ErreurEchange, ErreurMagasin) as e:
            self.alerter(e)
            return
        if recu:
            self.ouvrir_filiere(recu[0])
            self.prendre("selection")
            notes = list(dict.fromkeys(notes))     # les remarques communes à tout le fichier reviennent à chaque filière
            self.dire(" ".join(["%d filière%s importée%s." % (len(recu), *(["s" if len(recu) > 1 else ""] * 2))] + notes[:3]), duree=10)
            if notes:
                montrer_notes(self.panneau, "Import", notes)

    def exporter(self):
        from . import echange
        from .panneau import demander_export
        f = self._objet_filiere()
        if not f:
            return
        o = self.outil.objets
        sorte = demander_export(self.panneau, self._compte(" et ") + ", la commune, et le métier, l'organisme et la date du dessin", echange.verifier(o, f))
        if not sorte:
            return
        nom = re.sub(r"[^\w-]+", "_", f["v"].get("numero") or "filiere")
        c = self._choisir_chemin("Exporter la filière", "GML (*.gml)" if sorte == "gml" else "GeoPackage (*.gpkg)", "%s.%s" % (nom, sorte))
        if not c or not self._resigner(f):
            return
        try:
            r = echange.exporter(self.magasin, f, c, sorte)
        except (echange.ErreurEchange, OSError) as e:
            self.alerter(e)
            return
        self.dire(" ".join(["Fichier enregistré : %s." % c.name] + r["notes"][:3]), Qgis.MessageLevel.Success, 10)

    def _resigner(self, f):
        """Avant l'export d'une filière changée après sa signature : propose de la signer. False = ne pas exporter."""
        from . import echange
        from .panneau import demander_signer
        actuelle = self.magasin.present(FILIERE, f["id"])
        if not actuelle or not echange.a_resigner(actuelle, self.magasin.objets(f["id"]), self._moi(), f["id"] in self._effaces):
            return True
        choix = demander_signer(self.panneau, phrase_signature(actuelle["v"]))
        if choix != "signer":
            return choix == "sans"
        if not self._moi()["organisme"]:
            self.reglages(redemander=True)
        moi = self._moi(filiere=True)
        if not moi["organisme"]:
            self.alerter("La filière n'est pas signée : l'organisme manque dans les réglages.")
            return False
        try:
            self.magasin.appliquer([(actuelle, g.copie(actuelle, **moi))], "Signer la filière")
        except ErreurMagasin as e:
            self.alerter(e)
            return False
        self._effaces.discard(f["id"])
        return True

    def imprimer(self):
        from .plan import FenetrePlan
        f = self._objet_filiere()
        if not f:
            return
        if not self.outil.objets:
            self.dire("Dessinez d'abord un ouvrage : le plan est vide.")
            return
        code = f["v"].get("insee_commune") or ""
        if code and code not in self._communes:
            self._communes[code] = ""
            projet.nom_commune(code, lambda c, nom: nom and self._communes.update({code: nom}))
            t = datetime.datetime.now() + datetime.timedelta(seconds=2)     # le nom arrive en général en une demi-seconde ; sinon le plan affiche le code
            while not self._communes[code] and datetime.datetime.now() < t:
                QgsApplication.processEvents()
        d = FenetrePlan(self.magasin, f, self._communes.get(code) or "", projet.couches_fonds(QgsProject.instance()), self.panneau, differe=True)
        d.exec()
        if d.fichier:
            self._plan_enregistre(d.fichier)
        d.deleteLater()

    def _plan_enregistre(self, fichier):
        """Message de QGIS avec un bouton pour ouvrir le dossier du PDF."""
        barre = self.iface.messageBar()
        m = barre.createMessage("SchémANC", "Plan enregistré : %s" % fichier.name)
        b = QPushButton("Ouvrir le dossier")
        b.clicked.connect(lambda _=False: (QDesktopServices.openUrl(QUrl.fromLocalFile(str(fichier.parent))), barre.popWidget(m)))
        m.layout().addWidget(b)
        barre.pushWidget(m, Qgis.MessageLevel.Success, 30)

    def a_propos(self):
        from .a_propos import FenetreAPropos
        FenetreAPropos(self.panneau or self.iface.mainWindow()).exec()
