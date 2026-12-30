# -*- coding: utf-8 -*-
"""Catalogue Flash-ANC : types, icônes, tailles, entrées et sorties, listes de valeurs. Lu dans le dossier format, sans QGIS."""
import csv
import json
import sqlite3
from pathlib import Path
from urllib.parse import quote

ICI = Path(__file__).resolve().parent
FORMAT = ICI / "format"
MODELE = FORMAT / "flash_anc_modele.gpkg"

FILIERE, CONDUITE, CONTOUR, AUTOUR = "anc_filiere", "anc_canalisation", "anc_contour", "anc_environnement"
# familles de la palette, dans l'ordre du panneau. « Autour » n'y est pas (choix du 27/12/2026) : ces objets sont affichés et gardés, pas dessinés.
FAMILLES = [
    ("anc_pretraitement", "Prétraitement"),
    ("anc_traitement", "Traitement"),
    ("anc_dispositif_agree", "Agréés"),
    ("anc_regard", "Regards"),
    ("anc_evacuation", "Évacuation"),
    ("anc_ventilation", "Ventilation"),
]
OUVRAGES = [t for t, _n in FAMILLES] + [AUTOUR]
TABLES = [FILIERE] + OUVRAGES + [CONDUITE, CONTOUR]

# état affiché -> (libellé, constat, etat_service)
ETATS = {
    "vu": ("Vu", "vu", "en_service"),
    "suppose": ("Supposé", "suppose", "en_service"),
    "hors_service": ("Hors service", None, "abandon"),
    "projete": ("Projeté", None, "projete"),
}
ETAT_POSE = "suppose"    # état de tout nouvel objet, quel que soit le métier : le constat se confirme ensuite sur la fiche
# signature de la filière, de chaque ouvrage et de chaque conduite : un fichier fait avant Flash-ANC 0.3 n'a pas ces colonnes, elles sont ajoutées à l'ouverture
RECENTES = ["organisme", "date_dessin"]
SIGNES = [FILIERE] + OUVRAGES + [CONDUITE]
# nom de la personne qui a dessiné : colonne du fichier de travail et du plan imprimé, hors de Flash-ANC, donc jamais transmise
REDACTEUR = "redacteur"
SIGNATURE = (REDACTEUR, "organisme", "date_dessin")

RESEAU_DU_TYPE = {"eaux_usees": "assaeu", "eaux_pluviales": "assaep", "drain_ep": "assaep", "epandage_ep": "assaep"}


class Type:
    """Un type d'ouvrage ou de conduite."""

    __slots__ = ("table", "code", "libelle", "icone", "taille", "ports", "demi", "contour")

    def __init__(self, table, code, libelle, icone, taille, ports, demi=0.5, contour=()):
        self.table, self.code, self.libelle, self.icone, self.taille, self.ports = table, code, libelle, icone, taille, ports
        self.demi = demi    # demi-hauteur du dessin, en fraction du côté (voir essais/mesure_icones.py)
        self.contour = contour    # pourtour du dessin [(u, w), …], même repère (voir essais/mesure_icones.py)

    @property
    def court(self):
        """Libellé sans les parenthèses, pour les tuiles et les étiquettes."""
        return self.libelle.split(" (")[0]


def _types():
    res = {}
    demi, contours = ((json.loads(f.read_text("utf-8")) if f.exists() else {}) for f in (ICI / "icones" / "demi_hauteurs.json", ICI / "icones" / "contours.json"))
    with open(FORMAT / "icones" / "catalogue.csv", encoding="utf-8-sig", newline="") as f:
        for l in csv.DictReader(f, delimiter=";"):
            ports = []
            for p in l["entrees_sorties"].split():
                genre, xy = p.split(":")
                x, y = xy.split(",")
                ports.append((genre, float(x), float(y)))
            conduite = l["table"] == CONDUITE
            icone = FORMAT / "icones" / ("conduites/%s.png" % l["code"] if conduite else l["fichier"])
            res[l["table"], l["code"]] = Type(l["table"], l["code"], l["libelle"], icone, None if conduite else float(l["taille_m"]), ports, demi.get("%s/%s" % (l["table"], l["code"]), 0.5),
                                              contours.get("%s/%s" % (l["table"], l["code"]), ()))
    return res


def _listes():
    res = {}
    chemin = quote(MODELE.as_posix())
    c = sqlite3.connect("file://%s%s?mode=ro&immutable=1" % ("" if chemin.startswith("/") else "/", chemin), uri=True)    # C:/… et //serveur/…
    try:
        for liste, code, libelle in c.execute("select liste, code, libelle from anc_liste_valeurs order by fid"):
            res.setdefault(liste, []).append((code, libelle))
    finally:
        c.close()
    return res


TYPES = _types()
LISTES = _listes()   # {"materiau": [(code, libellé), …], …}
METIERS = dict(LISTES["dessine_par"])   # qui dessine : code -> libellé


def types_de(table):
    return [t for (tab, _c), t in TYPES.items() if tab == table]


def type_de(objet):
    return TYPES.get((objet["table"], objet["v"].get("type")))


def libelle(liste, code):
    return dict(LISTES.get(liste, ())).get(code, code or "")


def etat_de(objet):
    """Clé de ETATS, ou None si l'objet reçu a une combinaison qui ne correspond à aucun bouton (on n'y touche pas)."""
    v = objet["v"].get("constat") or None, objet["v"].get("etat_service") or None
    return next((k for k, (_l, c, s) in ETATS.items() if (c, s) == v), None)


def valeurs_etat(cle):
    _l, constat, service = ETATS[cle]
    return {"constat": constat, "etat_service": service}


def date_fr(iso):
    """2026-12-27 -> 27/12/2026 ; un texte d'une autre forme est rendu tel quel."""
    j = str(iso or "").split("-")
    return "/".join(reversed(j)) if [len(x) for x in j] == [4, 2, 2] else str(iso or "")


def phrase_signature(v, verbe="Dessiné", metier=None):
    """« Dessiné par Seraf, SPANC fictif, le 10/03/2026 » ; "" si rien n'est signé."""
    qui = ", ".join(str(v[k]) for k in (REDACTEUR, "organisme") if v.get(k))
    if metier and metier not in qui:
        qui = "%s (%s)" % (qui, metier) if qui else metier
    le = "le %s" % date_fr(v["date_dessin"]) if v.get("date_dessin") else ""
    return " ".join(x for x in (verbe, "par " + qui + ("," if le else "") if qui else "", le) if x) if qui or le else ""


def derniere_modif(filiere, objets):
    """Signature de l'objet changé en dernier par quelqu'un d'autre, ou un autre jour que le premier dessin ; None sinon."""
    f = filiere["v"]
    qui = lambda v: (v.get(REDACTEUR), v.get("organisme"))
    l = [o["v"] for o in objets if o["table"] in SIGNES and any(o["v"].get(k) for k in SIGNATURE)]
    l = [v for v in l if qui(v) != qui(f) or (v.get("date_dessin") or "") > (f.get("date_dessin") or "")]
    return max(l, key=lambda v: str(v.get("date_dessin") or ""), default=None)
