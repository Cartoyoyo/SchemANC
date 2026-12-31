# -*- coding: utf-8 -*-
"""Géométrie et gestes de dessin, sans QGIS. Coordonnées en Lambert 93, en mètres.

Un OBJET est un dictionnaire {"table", "id", "v": {champ: valeur}, "pts": [(x, y), …]}. Un contour a "anneaux" à la place de "pts".
Un GESTE renvoie une liste d'opérations (avant, apres) : avant=None crée, apres=None supprime. Rien n'est écrit ici : magasin.appliquer s'en charge.
Les objets reçus ne sont jamais modifiés sur place.

Le format n'enregistre pas les points d'accroche : ils se retrouvent par la position. Un bout de conduite tient à un ouvrage s'il est sur une de ses
entrées ou sorties, ou si id_debut / id_fin le dit. Un piquage est un sommet commun aux deux conduites (un lien vers une conduite est interdit).
La ventilation et la gaine électrique font exception : elles s'accrochent aussi n'importe où sur le pourtour du dessin d'un ouvrage.
"""
import math
import uuid

from .catalogue import AUTOUR, CONDUITE, CONTOUR, FILIERE, OUVRAGES, RESEAU_DU_TYPE, TYPES, type_de, valeurs_etat

TOL_PORT = 0.3      # m : un bout reçu d'un autre logiciel est réputé sur le port en dessous de cette distance
TOL_SOMMET = 0.005  # m : deux sommets confondus
SECS = {"ventilation", "gaine_electrique", "gaine_alimentation"}    # un ouvrage posé dessus ne les coupe pas
LIBRES = {"ventilation", "gaine_electrique"}   # conduites qui s'accrochent aussi au pourtour d'un dessin


def nouvel_id():
    return str(uuid.uuid4())


def copie(o, **v):
    """Copie d'un objet, avec des valeurs changées."""
    n = {"table": o["table"], "id": o["id"], "v": dict(o["v"], **v)}
    if "anneaux" in o:
        n["anneaux"] = [list(a) for a in o["anneaux"]]
    else:
        n["pts"] = list(o["pts"])
    return n


def est_ouvrage(o):
    return o["table"] in OUVRAGES


def taille(o):
    t = type_de(o)
    return o["v"].get("taille_m") or (t.taille if t else 2.0)


def demi(o):
    """Demi-hauteur du dessin, en fraction du côté."""
    t = type_de(o)
    return t.demi if t else 0.5


# ---------------------------------------------------------------- repère de l'icône
def vers_carte(o, u, w):
    """Point de la carte d'un point de l'icône ; u vers la droite, w vers le haut, en fraction du côté, centre = 0."""
    x, y = o["pts"][0]
    a, c = math.radians(o["v"].get("rotation") or 0.0), taille(o)
    return x + c * (u * math.cos(a) + w * math.sin(a)), y + c * (w * math.cos(a) - u * math.sin(a))


def vers_icone(o, p):
    x, y = o["pts"][0]
    a, c = math.radians(o["v"].get("rotation") or 0.0), taille(o)
    dx, dy = (p[0] - x) / c, (p[1] - y) / c
    return dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)


def ports(o):
    """[(genre, x, y)] : entrées (E), sorties (S), raccords (R)."""
    t = type_de(o)
    return [(g, *vers_carte(o, (x - 50) / 100, (50 - y) / 100)) for g, x, y in (t.ports if t else ())]


def carre(o):
    """Regard à quatre côtés : toutes ses entrées et sorties se valent."""
    return sum(z[0] == "R" for z in ports(o)) == 2


def _port(o, genre, vers, pris=()):
    """Numéro du port du genre voulu (E, S, ou "" = tous) le plus proche du point « vers » ; None si l'ouvrage n'en a pas."""
    c = [(i in pris, math.dist(vers, (x, y)), i) for i, (g, x, y) in enumerate(ports(o)) if not genre or g == genre or carre(o)]
    return min(c)[2] if c else None


def port_proche(o, p, tol=TOL_PORT):
    """Numéro du port de l'ouvrage à moins de tol du point, ou None."""
    d, i = min(((math.dist(p, (x, y)), i) for i, (_g, x, y) in enumerate(ports(o))), default=(tol, None))
    return i if d < tol else None


def au_pourtour(o):
    """Une conduite libre peut-elle s'accrocher au pourtour de ce dessin ? Un ouvrage de ventilation et une descente de toiture gardent leur seul point central."""
    return est_ouvrage(o) and o["table"] != "anc_ventilation" and o["v"].get("type") != "descente_toiture"


def pourtour(o, p):
    """(distance, (x, y)) : point du pourtour du dessin le plus proche de p."""
    t, h = type_de(o), demi(o)
    coins = (t.contour if t else ()) or ((-0.5, h), (0.5, h), (0.5, -h), (-0.5, -h))
    pts = [vers_carte(o, u, w) for u, w in coins]
    return min(_projete(p, a, b) for a, b in zip(pts, pts[1:] + pts[:1]))


# ---------------------------------------------------------------- ce qui est sous la souris
def _projete(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l = dx * dx + dy * dy
    u = 0.0 if l == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l))
    q = a[0] + u * dx, a[1] + u * dy
    return math.dist(p, q), q


def distance(objets, p):
    """Mètres entre un point et le plus proche des objets : centre d'un ouvrage, trait d'une conduite, rond d'une filière."""
    return min((_projete(p, a, b)[0] for o in objets if o["table"] != CONTOUR for a, b in zip(o["pts"], o["pts"][1:] or o["pts"])), default=math.inf)


def _dans(o, p):
    """Le point est-il sous le dessin de l'ouvrage ?"""
    u, w = vers_icone(o, p)
    return abs(u) <= 0.5 and abs(w) <= demi(o)


def accroche(objets, p, tol, sauf=None, bout="S", depuis=None, code=None, pris=None):
    """Point d'accroche le plus proche : port d'un ouvrage d'abord, conduite ensuite. None si rien à moins de tol.

    Un clic n'importe où sur un ouvrage vaut un clic sur sa sortie (bout="S", départ d'une conduite) ou sur son entrée (bout="E", arrivée ;
    depuis = point précédent du tracé).

    code : type de la conduite tracée. Une conduite libre (LIBRES) s'accroche, après les entrées et sorties, au point du pourtour visé ; pris : ouvrage
    déjà tenu par son autre bout, qu'elle ne reprend pas.

    {"xy": (x, y), "ouvrage": id, "port": n}  ou  {"xy": (x, y), "ouvrage": id} (pourtour)  ou  {"xy": (x, y), "conduite": id, "segment": i}
    """
    res, d0, libre = None, tol, code in LIBRES
    for o in objets:
        if est_ouvrage(o) and not (libre and o["id"] == pris):
            for i, (_g, x, y) in enumerate(ports(o)):
                d = math.dist(p, (x, y))
                if d < d0:
                    d0, res = d, {"xy": (x, y), "ouvrage": o["id"], "port": i}
    if res:
        return res
    if libre:
        bords = [(*pourtour(o, p), o["id"]) for o in objets if au_pourtour(o) and o["id"] != pris]
        d, xy, ident = min(bords, key=lambda z: z[0], default=(tol, None, None))
        if d < tol:
            return {"xy": xy, "ouvrage": ident}
    dessous = [o for o in objets if est_ouvrage(o) and o["table"] != AUTOUR and ports(o) and _dans(o, p) and not (depuis and _dans(o, depuis))
               and not (libre and o["id"] == pris)]
    if dessous:
        o = min(dessous, key=taille)
        if libre and au_pourtour(o):
            return {"xy": pourtour(o, p)[1], "ouvrage": o["id"]}
        n = _port(o, bout, depuis or p)
        if n is None:
            n = _port(o, "", depuis or p)
        return {"xy": ports(o)[n][1:], "ouvrage": o["id"], "port": n}
    d0 = tol * 0.8
    for o in objets:
        if o["table"] == CONDUITE and o["id"] != sauf:
            for i, (a, b) in enumerate(zip(o["pts"], o["pts"][1:])):
                d, q = _projete(p, a, b)
                if d < d0:
                    d0 = d
                    res = {"xy": next((s for s in (a, b) if math.dist(s, q) < tol / 3), q), "conduite": o["id"], "segment": i}
    return res


def sous(objets, p, tol):
    """Identifiant de l'objet sous le point : le plus petit ouvrage, sinon la conduite la plus proche."""
    pris = []
    for o in objets:
        if est_ouvrage(o):
            u, w = vers_icone(o, p)
            m = tol / taille(o) / 2
            if abs(u) <= 0.5 + m and abs(w) <= demi(o) + m:
                pris.append((taille(o), o["id"]))
    conduites = [(d, o["id"]) for o in objets if o["table"] == CONDUITE for d in [min(_projete(p, a, b)[0] for a, b in zip(o["pts"], o["pts"][1:]))] if d < tol]
    if pris and conduites and min(pris)[0] > 10 * tol and min(conduites)[0] < tol / 2:   # une conduite fine posée sur un grand ouvrage reste cliquable
        return min(conduites)[1]
    return min(pris)[1] if pris else min(conduites)[1] if conduites else None


def sommet_sous(conduite, p, tol):
    d, i = min((math.dist(p, s), i) for i, s in enumerate(conduite["pts"]))
    return i if d < tol else None


# ---------------------------------------------------------------- gestes
def _ops(objets, neufs):
    """Opérations à partir des objets changés {id: objet}."""
    av = {o["id"]: o for o in objets}
    return [(av.get(i), n) for i, n in neufs.items() if av.get(i) != n]


def bouts_tenus(objets, ouvrage):
    """[(conduite, "id_debut" ou "id_fin", index du bout, port ou None)] : bouts qui doivent suivre l'ouvrage."""
    res = []
    for k in objets:
        if k["table"] != CONDUITE:
            continue
        for lien, i in (("id_debut", 0), ("id_fin", -1)):
            autre = k["v"].get(lien)
            if autre and autre != ouvrage["id"]:
                continue
            n = port_proche(ouvrage, k["pts"][i])
            if n is not None or autre == ouvrage["id"]:
                res.append((k, lien, i, n))
    return res


def _bouts_libres(objets):
    return [(k, lien, i) for k in objets if k["table"] == CONDUITE for lien, i in (("id_debut", 0), ("id_fin", -1)) if not k["v"].get(lien)]


def coller(objets, o, tol):
    """Position de l'ouvrage qui amène une de ses entrées ou sorties sur le bout de conduite libre le plus proche ; la sienne sinon."""
    x, y = o["pts"][0]
    d, dx, dy = min(((math.dist(k["pts"][i], (px, py)), k["pts"][i][0] - px, k["pts"][i][1] - py) for k, _l, i in _bouts_libres(objets) for _g, px, py in ports(o)), default=(tol, 0.0, 0.0))
    return (x + dx, y + dy) if d < tol else (x, y)


def _relie(objets, neufs, o):
    """Les bouts libres posés exactement sur une entrée ou une sortie de l'ouvrage prennent le lien."""
    for k, lien, i in _bouts_libres([neufs.get(z["id"]) or z for z in objets]):
        if port_proche(o, k["pts"][i], TOL_SOMMET) is not None:
            neufs[k["id"]] = copie(k, **{lien: o["id"]})


def transformer(objets, ident, xy=None, **valeurs):
    """Déplace, tourne, agrandit ou change le type d'un ouvrage ; conduites accrochées et contours suivent."""
    o = next(z for z in objets if z["id"] == ident)
    n = copie(o, **valeurs)
    if xy is not None:
        n["pts"] = [tuple(xy)]
    if n["v"].get("type") != o["v"].get("type") and "taille_m" not in valeurs:
        n["v"]["taille_m"] = type_de(n).taille
    neufs, pn, meme_type = {ident: n}, ports(n), n["v"].get("type") == o["v"].get("type")
    for k, lien, i, port in bouts_tenus(objets, o):
        q = neufs.get(k["id"]) or copie(k)
        libre = k["v"].get("type") in LIBRES
        if libre and port is not None and math.dist(k["pts"][i], ports(o)[port][1:]) >= TOL_SOMMET * 2:
            port = None    # accrochée au pourtour, près d'une entrée ou d'une sortie mais pas dessus
        if port is not None and not meme_type:
            p = pn[min(port, len(pn) - 1)][1:] if pn else n["pts"][0]
        elif port is not None and math.dist(k["pts"][i], ports(o)[port][1:]) < TOL_SOMMET * 2:
            p = pn[port][1:]
        else:
            p = vers_carte(n, *vers_icone(o, k["pts"][i]))
            if libre and not meme_type and au_pourtour(n):
                p = pourtour(n, p)[1]    # autre dessin : le point le plus proche de son pourtour
            elif libre and not meme_type and pn:
                p = pn[0][1:]            # ce dessin n'a qu'un point central
        q["pts"][i] = tuple(p)
        neufs[k["id"]] = q
    if meme_type and taille(o) == taille(n):   # le contour réel tourne et se déplace avec l'ouvrage, mais ne change pas de taille
        for c in objets:
            if c["table"] == CONTOUR and c["v"].get("id_ouvrage") == ident:
                q = copie(c)
                q["anneaux"] = [[vers_carte(n, *vers_icone(o, p)) for p in a] for a in c["anneaux"]]
                neufs[c["id"]] = q
    _relie(objets, neufs, n)
    return _ops(objets, neufs)


def poser(filiere, table, code, xy, etat, objets=(), **valeurs):
    """Nouvel ouvrage. taille_m est écrite, pour que le destinataire retrouve les mêmes entrées et sorties."""
    i = nouvel_id()
    v = dict(id=i, id_filiere=filiere, type=code, rotation=0.0, taille_m=TYPES[table, code].taille, **valeurs_etat(etat))
    v.update(valeurs)
    o = {"table": table, "id": i, "v": v, "pts": [tuple(xy)]}
    neufs = {i: o}
    _relie(objets, neufs, o)
    return _ops(objets, neufs)


def _cap(a, b):
    """Rotation qui aligne l'ouvrage sur le trajet de l'eau, de a vers b."""
    return math.degrees(math.atan2(a[1] - b[1], b[0] - a[0])) % 360


def _rogner(o, pts, genre, pris):
    """Morceau de conduite qui touche l'ouvrage par son DERNIER point : ce qui passe sous le dessin est enlevé, le bout va sur un port.
    Renvoie (points, enlevés) ; points = None s'il ne reste rien."""
    garde, enleves = list(pts[:-1]), [pts[-1]]
    while len(garde) > 1 and _dans(o, garde[-1]):
        enleves.append(garde.pop())
    n = _port(o, genre, garde[-1], pris)
    p = ports(o)[n][1:]
    if math.dist(garde[-1], p) < TOL_SOMMET or len(garde) == 1 and _dans(o, garde[0]):
        return None, enleves + garde
    pris.append(n)
    return garde + [p], enleves


def raccorder(objets, o, tol):
    """Ouvrage posé sur une conduite : elle est coupée, et chaque morceau est relié à l'ouvrage (id_debut, id_fin). Au bout libre d'une conduite,
    l'ouvrage se place dans son prolongement. o = l'ouvrage à la position voulue, sans conduite reliée. None s'il n'est sur aucune conduite."""
    genres = {z[0] for z in ports(o)}
    if not genres or o["table"] in (AUTOUR, "anc_ventilation"):
        return None
    c = o["pts"][0]
    tuyaux = [k for k in objets if k["table"] == CONDUITE and k["v"].get("type") not in SECS]
    portee = max(tol, 0.9 * demi(o) * taille(o))
    d, q = min(((math.dist(c, s), s) for k in tuyaux for s in k["pts"]), default=(tol, None))
    if d >= tol:
        d, q = min((_projete(c, a, b) for k in tuyaux for a, b in zip(k["pts"], k["pts"][1:])), default=(portee, None))
        if d >= portee:
            return None
        q = next((s for k in tuyaux for s in k["pts"] if math.dist(s, q) < TOL_SOMMET), q)
    # tout ce qui passe, arrive ou part à cet endroit
    coupes, arrivees, departs = [], [], []
    for k in tuyaux:
        pts = k["pts"]
        if math.dist(pts[-1], q) < TOL_SOMMET:
            arrivees += [] if k["v"].get("id_fin") else [k]
        elif math.dist(pts[0], q) < TOL_SOMMET:
            departs += [] if k["v"].get("id_debut") else [k]
        else:
            e, i = min((_projete(q, a, b)[0], i) for i, (a, b) in enumerate(zip(pts, pts[1:])))
            if e < TOL_SOMMET:
                suite = i + 2 if math.dist(pts[i + 1], q) < TOL_SOMMET else i + 1
                coupes.append((k, pts[:i + 1] + [q], [q] + pts[suite:]))
    if not (coupes or arrivees or departs) or (coupes or arrivees) and "E" not in genres or (coupes or departs) and "S" not in genres:
        return None
    a, b = coupes[0][1][-2:] if coupes else arrivees[0]["pts"][-2:] if arrivees else departs[0]["pts"][:2]
    cap = _cap(a, b)
    n = copie(o, rotation=round(((cap + 45) % 90 - 45) % 360 if carre(o) else cap, 2) % 360)
    n["pts"] = [q]
    if not coupes and len(arrivees) + len(departs) == 1:    # un seul bout libre : la conduite garde sa longueur
        x, y = ports(n)[_port(n, "E", a) if arrivees else _port(n, "S", b)][1:]
        n["pts"] = [(2 * q[0] - x, 2 * q[1] - y)]
    neufs, enleves, pris = {o["id"]: n}, [], []

    def arrive(pts):
        r, e = _rogner(n, pts, "E", pris)
        enleves.extend(e)
        return r

    def part(pts):
        r, e = _rogner(n, pts[::-1], "S", pris)
        enleves.extend(e)
        return r and r[::-1]
    for k, avant, apres in coupes:
        avant, apres = arrive(avant), part(apres)
        if avant:
            neufs[k["id"]] = dict(copie(k, id_fin=o["id"], fil_eau_aval=None), pts=avant)
        if apres:
            i = nouvel_id() if avant else k["id"]
            neufs[i] = dict(copie(k, id=i, id_debut=o["id"], fil_eau_amont=None), id=i, pts=apres)
        if not avant and not apres:
            neufs[k["id"]] = None
    for k in arrivees:
        r = arrive(k["pts"])
        neufs[k["id"]] = dict(copie(k, id_fin=o["id"]), pts=r) if r else None
    for k in departs:
        r = part(k["pts"])
        neufs[k["id"]] = dict(copie(k, id_debut=o["id"]), pts=r) if r else None
    # piquages sur un sommet enlevé : ils rejoignent l'ouvrage
    for k in tuyaux:
        if k["id"] not in neufs:
            for lien, i, genre, voisin in (("id_debut", 0, "S", 1), ("id_fin", -1, "E", -2)):
                if not k["v"].get(lien) and any(math.dist(k["pts"][i], s) < TOL_SOMMET for s in enleves):
                    z = neufs.get(k["id"]) or copie(k)
                    z["pts"][i] = ports(n)[_port(n, genre, z["pts"][voisin])][1:]
                    z["v"][lien] = o["id"]
                    neufs[k["id"]] = z
    return _ops(objets, neufs)


def poser_sur(objets, filiere, table, code, xy, etat, tol):
    """Pose avec accroche : sur une conduite si l'ouvrage est dessus, sinon une entrée ou une sortie contre un bout de conduite proche."""
    o = poser(filiere, table, code, xy, etat)[0][1]
    ops = raccorder(objets, o, tol)
    if ops is None:
        o["pts"] = [coller(objets, o, tol)]
        neufs = {o["id"]: o}
        _relie(objets, neufs, o)
        ops = _ops(objets, neufs)
    return ops


def deplacer(objets, ident, xy, tol):
    """Déplace un ouvrage. Amené sur une conduite, il s'y insère comme à la pose ; celles qu'il tient déjà le suivent."""
    o = next(z for z in objets if z["id"] == ident)
    n = copie(o)
    n["pts"] = [tuple(xy)]
    tenus = {k["id"] for k, *_r in bouts_tenus(objets, o)}
    libres = [z for z in objets if z["id"] not in tenus]
    ops = raccorder(libres, n, tol)
    if ops is None:
        return transformer(objets, ident, xy=coller(libres, n, tol))
    pose = next((b for _a, b in ops if b and b["id"] == ident), o)
    neufs = {b["id"]: b for _a, b in transformer(objets, ident, xy=pose["pts"][0], rotation=pose["v"].get("rotation"))}    # conduites tenues et contours
    neufs.update({(b or a)["id"]: b for a, b in ops})
    return _ops(objets, neufs)


def _ajoute_sommet(objets, neufs, ident, xy):
    """Piquage : un sommet commun est ajouté à la conduite visée, sauf s'il existe déjà."""
    k = neufs.get(ident) or copie(next(o for o in objets if o["id"] == ident))
    if min(math.dist(s, xy) for s in k["pts"]) > TOL_SOMMET:
        i = min((_projete(xy, a, b)[0], i) for i, (a, b) in enumerate(zip(k["pts"], k["pts"][1:])))[1]
        k["pts"].insert(i + 1, tuple(xy))
        neufs[ident] = k


def tracer(objets, filiere, code, points, etat):
    """Nouvelle conduite. points = [accroche ou {"xy"}] dans le sens de l'eau. [] si elle a moins de deux points distincts."""
    pts = [points[0]]
    for p in points[1:]:
        if math.dist(p["xy"], pts[-1]["xy"]) > TOL_SOMMET:
            pts.append(p)
    if len(pts) < 2:
        return []
    i = nouvel_id()
    v = dict(id=i, id_filiere=filiere, type=code, sens="trace", type_reseau=RESEAU_DU_TYPE.get(code), id_debut=pts[0].get("ouvrage"), id_fin=pts[-1].get("ouvrage"), **valeurs_etat(etat))
    neufs = {}
    for p in (pts[0], pts[-1]):
        if p.get("conduite"):
            _ajoute_sommet(objets, neufs, p["conduite"], p["xy"])
    neufs[i] = {"table": CONDUITE, "id": i, "v": v, "pts": [tuple(p["xy"]) for p in pts]}
    return _ops(objets, neufs)


def deplacer_sommet(objets, ident, index, point):
    """Déplace un sommet ; les conduites piquées dessus suivent, un bout prend ou perd son lien avec un ouvrage."""
    k = next(o for o in objets if o["id"] == ident)
    n, avant, xy = copie(k), k["pts"][index], tuple(point["xy"])
    fin = len(k["pts"]) - 1
    index = index % (fin + 1)
    n["pts"][index] = xy
    if index in (0, fin):
        n["v"]["id_debut" if index == 0 else "id_fin"] = point.get("ouvrage")
    neufs = {ident: n}
    if point.get("conduite"):
        _ajoute_sommet(objets, neufs, point["conduite"], xy)
    if 0 < index < fin:
        for o in objets:
            if o["table"] == CONDUITE and o["id"] != ident:
                for lien, i in (("id_debut", 0), ("id_fin", -1)):
                    if not o["v"].get(lien) and math.dist(o["pts"][i], avant) < TOL_SOMMET:
                        q = neufs.get(o["id"]) or copie(o)
                        q["pts"][i] = xy
                        neufs[o["id"]] = q
    return _ops(objets, neufs)


def tirer_bout(objets, ident, index, xy):
    """Bout tenu par un ouvrage, amené en xy : l'ouvrage suit, avec ses autres conduites et son contour. Renvoie (id de l'ouvrage, opérations) ;
    None pour un coude, un bout libre, une ventilation ou une gaine (leur bout glisse sur le pourtour)."""
    k = next(o for o in objets if o["id"] == ident)
    if index not in (0, len(k["pts"]) - 1) or k["v"].get("type") in LIBRES:
        return None
    i = 0 if index == 0 else -1
    for o in objets:
        if est_ouvrage(o) and any(z["id"] == ident and j == i for z, _l, j, _n in bouts_tenus(objets, o)):
            (x, y), (a, b) = o["pts"][0], k["pts"][i]
            return o["id"], transformer(objets, o["id"], xy=(x + xy[0] - a, y + xy[1] - b))
    return None


def ajouter_sommet(objets, ident, xy):
    neufs = {}
    _ajoute_sommet(objets, neufs, ident, tuple(xy))
    return _ops(objets, neufs)


def retirer_sommet(objets, ident, index):
    """Retire un coude. Les deux bouts restent."""
    k = next(o for o in objets if o["id"] == ident)
    if not 0 < index < len(k["pts"]) - 1:
        return []
    n = copie(k)
    del n["pts"][index]
    return _ops(objets, {ident: n})


def modifier(objets, ident, **valeurs):
    """Change des champs. Rotation, taille et type d'un ouvrage passent par transformer, pour que les conduites suivent."""
    o = next(z for z in objets if z["id"] == ident)
    if est_ouvrage(o) and {"rotation", "taille_m", "type"} & set(valeurs):
        return transformer(objets, ident, **valeurs)
    n = copie(o, **valeurs)
    if o["table"] == CONDUITE and "type" in valeurs and "type_reseau" not in valeurs:
        n["v"]["type_reseau"] = RESEAU_DU_TYPE.get(valeurs["type"])
    return _ops(objets, {ident: n})


def inverser(objets, ident):
    k = next(o for o in objets if o["id"] == ident)
    n = copie(k, id_debut=k["v"].get("id_fin"), id_fin=k["v"].get("id_debut"), fil_eau_amont=k["v"].get("fil_eau_aval"), fil_eau_aval=k["v"].get("fil_eau_amont"))
    n["pts"].reverse()
    return _ops(objets, {ident: n})


def signer(ops, signature, ident=None):
    """Inscrit la signature sur le seul objet visé par le geste : ident, ou l'objet posé ou tracé. Ce qui suit tout seul (conduite coupée par un ouvrage
    posé dessus, conduite reliée à un ouvrage déplacé, contour) garde sa signature."""
    if ident is None:
        neufs = [b for a, b in ops if a is None and b["table"] not in (FILIERE, CONTOUR)]
        ident = next((b["id"] for b in sorted(neufs, key=lambda b: b["table"] == CONDUITE)), None)     # l'ouvrage posé, avant les morceaux de conduite
    return [(a, copie(b, **signature) if b and b["id"] == ident and b["table"] != CONTOUR and a != b else b) for a, b in ops]


def dupliquer(objets, ident):
    o = next(z for z in objets if z["id"] == ident)
    i, d = nouvel_id(), max(2.0, taille(o) * 0.6)
    n = copie(o, id=i)
    n["id"], n["pts"] = i, [(o["pts"][0][0] + d / 2, o["pts"][0][1] - d)]
    return [(None, n)]


def supprimer(objets, ident):
    """Supprime un ouvrage (avec son contour) ou une conduite. Les conduites reliées restent, leur lien est vidé."""
    neufs = {ident: None}
    for o in objets:
        if o["table"] == CONTOUR and o["v"].get("id_ouvrage") == ident:
            neufs[o["id"]] = None
        elif o["table"] == CONDUITE and o["id"] != ident:
            vides = {c: None for c in ("id_debut", "id_fin") if o["v"].get(c) == ident}
            if vides:
                neufs[o["id"]] = copie(o, **vides)
    return _ops(objets, neufs)


def supprimer_filiere(objets, filiere):
    """objets : ceux de la filière. Les contours et les conduites partent avant les ouvrages, la filière en dernier."""
    ordre = {CONTOUR: 0, CONDUITE: 1, FILIERE: 3}
    return [(o, None) for o in sorted(objets + [filiere], key=lambda o: ordre.get(o["table"], 2))]


def etiquette(o):
    """Texte à côté de l'ouvrage, comme sur le plan imprimé."""
    from .catalogue import etat_de
    t = type_de(o)
    if t is None:
        return o["v"].get("type") or ""
    s, v = t.court, o["v"]
    if v.get("volume_m3"):
        s += " %s m³" % ("%g" % v["volume_m3"]).replace(".", ",")
    if v.get("surface_m2"):
        s += " %s m²" % ("%g" % v["surface_m2"]).replace(".", ",")
    if o["table"] == AUTOUR:
        return s
    return s + {"projete": " (projeté)", "suppose": " (supposé)", "hors_service": " (hors service)"}.get(etat_de(o), "")


def emprise(objets, marge=3.0):
    """(xmin, ymin, xmax, ymax) des objets, icônes comprises ; None si vide."""
    b = []
    for o in objets:
        r = taille(o) / 2 if est_ouvrage(o) else 0.0
        b += [(x - r, y - r, x + r, y + r) for a in (o["anneaux"] if "anneaux" in o else [o["pts"]]) for x, y in a]
    return (min(z[0] for z in b) - marge, min(z[1] for z in b) - marge, max(z[2] for z in b) + marge, max(z[3] for z in b) + marge) if b else None
