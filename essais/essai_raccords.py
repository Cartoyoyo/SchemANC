# -*- coding: utf-8 -*-
"""Pose d'un ouvrage sur une conduite, sans QGIS : python essais/essai_raccords.py. Chaque conduite doit finir reliée, bout sur un port."""
import math, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from SchemANC import catalogue as c, gestes as g
rates = []
def ok(nom, vrai, detail=""):
    print("OK  " if vrai else "RATÉ", nom, detail)
    if not vrai: rates.append(nom)
F = "f"
def applique(objets, ops):
    d = {o["id"]: o for o in objets}
    for a, b in ops:
        assert (a is None) or d[a["id"]] == a
        if b is None: del d[a["id"]]
        else: d[b["id"]] = b
    return list(d.values())
def ligne(objets, *pts, code="eaux_usees", tol=0.4):
    acc = []
    for i, p in enumerate(pts): acc.append((g.accroche(objets, p, tol, bout="E", depuis=acc[-1]["xy"]) if i else g.accroche(objets, p, tol)) if i in (0, len(pts) - 1) else None); acc[-1] = acc[-1] or {"xy": p}
    return applique(objets, g.tracer(objets, F, code, acc, "vu"))
def pose(objets, table, code, xy, tol=0.4): return applique(objets, g.poser_sur(objets, F, table, code, xy, "vu", tol))
K = lambda ob: [o for o in ob if o["table"] == c.CONDUITE]
O = lambda ob: [o for o in ob if g.est_ouvrage(o)]
def coherent(ob):
    """Tout lien désigne un ouvrage présent et le bout est exactement sur un de ses ports."""
    d = {o["id"]: o for o in ob}
    for k in K(ob):
        assert k["id"] == k["v"]["id"] and len(k["pts"]) > 1 and all(math.dist(a, b) > 1e-6 for a, b in zip(k["pts"], k["pts"][1:])), k
        for l, i in (("id_debut", 0), ("id_fin", -1)):
            if k["v"].get(l):
                o = d[k["v"][l]]; libre = k["v"]["type"] in g.LIBRES and g.au_pourtour(o)
                assert g.port_proche(o, k["pts"][i], 1e-6) is not None or libre and g.pourtour(o, k["pts"][i])[0] < 1e-6, (l, k)
        assert not k["v"].get("id_debut") or k["v"]["id_debut"] != k["v"].get("id_fin"), k
    return True
R, FTE, EP = ("anc_regard", "visite"), ("anc_pretraitement", "fosse_toutes_eaux"), ("anc_traitement", "tranchees_epandage")

ob = pose(ligne([], (0, 0), (20, 0)), *R, (8, 0.3)); k = K(ob); r = O(ob)[0]
ok("regard au milieu : conduite coupée et reliée", coherent(ob) and len(k) == 2 and k[0]["v"]["id_fin"] == r["id"] == k[1]["v"]["id_debut"] and r["pts"][0] == (8, 0) and k[0]["pts"][0] == (0, 0) and k[1]["pts"][-1] == (20, 0))
ob = pose(ob, *FTE, (3, -0.5)); ob = pose(ob, *EP, (20.4, 0.2)); k = K(ob)
ok("fosse au milieu, épandage au bout : une chaîne complète", coherent(ob) and len(k) == 3 and sum(bool(z["v"]["id_debut"]) + bool(z["v"]["id_fin"]) for z in k) == 5, [z["pts"] for z in k])
e = O(ob)[-1]; ok("épandage dans le prolongement, conduite non raccourcie", any(z["pts"][-1] == (20, 0) for z in k) and e["pts"][0][0] > 27)
ob = pose(ligne([], (0, 0), (0, -20)), *FTE, (0.2, -10)); f = O(ob)[0]; E, S = g.ports(f)
ok("fosse alignée sur l'eau, entrée en amont", coherent(ob) and E[2] > S[2] and abs(E[1]) < 1e-3, f["v"]["rotation"])
ob = pose(ligne([], (0, 0), (10, 0), (10, -10)), *R, (10.2, 0.1)); ok("regard sur un coude", coherent(ob) and len(K(ob)) == 2 and O(ob)[0]["pts"][0] == (10, 0) and all(len(z["pts"]) == 2 for z in K(ob)))
ob = pose(ligne([], (0, 0), (10, 0)), *R, (0.1, 0)); ok("regard au départ d'une conduite", coherent(ob) and K(ob)[0]["v"]["id_debut"] == O(ob)[0]["id"] and K(ob)[0]["pts"][0] == (0, 0))
ob = ligne(ligne([], (0, 0), (20, 0)), (10, -8), (10, 0.1)); ob = pose(ob, *R, (10, 0.2)); ok("regard sur un piquage : trois conduites reliées", coherent(ob) and len(K(ob)) == 3 and sum(z["v"]["id_fin"] == O(ob)[0]["id"] for z in K(ob)) == 2)
ob = pose(ligne([], (0, 0), (20, 0), code="gaine_electrique"), *R, (10, 0)); ok("une gaine n'est pas coupée", len(K(ob)) == 1 and not K(ob)[0]["v"].get("id_fin"))
ob = pose(ligne([], (0, 0), (20, 0)), "anc_ventilation", "primaire", (10, 0.1)); ok("une ventilation ne coupe pas la conduite", len(K(ob)) == 1)
ob = pose(ligne([], (0, 0), (20, 0)), *R, (10, 3)); ok("à côté de la conduite : pose libre", len(K(ob)) == 1 and O(ob)[0]["pts"][0] == (10, 3) and coherent(ob))
# ventilation : accroche n'importe où sur le pourtour d'un ouvrage
V = "ventilation"
def vise(ob, p, **k): return g.accroche(ob, p, 0.4, code=V, **k)
def sur(o, a, d=1e-6): return a is not None and a.get("ouvrage") == o["id"] and "port" not in a and g.pourtour(o, a["xy"])[0] < d
ob = pose(pose(pose([], *FTE, (0, 0)), "anc_ventilation", "primaire", (10, 8)), "anc_regard", "descente_toiture", (20, 0))
f, vp, dc = O(ob); haut = g.pourtour(f, (0.7, 5))[1]
a = vise(ob, (haut[0], haut[1] + 0.2)); ok("ventilation : clic près du haut de la fosse", sur(f, a) and abs(a["xy"][0] - haut[0]) < 0.01 and a["xy"][1] > 0.4, a)
a = vise(ob, (0.7, haut[1] - 0.3)); ok("ventilation : clic dans la fosse, au pourtour le plus proche", sur(f, a) and math.dist(a["xy"], haut) < 0.01, a)
E = g.ports(f)[0]; a = vise(ob, (E[1], E[2] + 0.1)); ok("ventilation : une entrée ou une sortie reste prioritaire", a.get("port") == 0 and a["xy"] == E[1:], a)
a = g.accroche(ob, (0.7, haut[1] - 0.3), 0.4, code="eaux_usees"); ok("eaux usées : toujours sur une sortie", a.get("port") is not None, a)
for o, nom in ((vp, "ventilation primaire"), (dc, "descente de toiture")):
    a = vise(ob, (o["pts"][0][0] + 0.2, o["pts"][0][1] + 0.2)); ok(nom + " : toujours au centre", a.get("ouvrage") == o["id"] and math.dist(a["xy"], o["pts"][0]) < 1e-6, a)
a = vise(ob, (haut[0], haut[1] + 0.1), pris=f["id"]); ok("ventilation : ne reprend pas l'ouvrage de son autre bout", a is None, a)
a = vise(ob, (E[1], E[2]), pris=f["id"]); ok("ventilation : ni par son entrée", a is None, a)
ob = ligne_v = applique(ob, g.tracer(ob, F, V, [vise(ob, (haut[0], haut[1] + 0.1)), vise(ob, vp["pts"][0])], "vu")); k = K(ob)[0]
ok("ventilation tracée : liée aux deux ouvrages", coherent(ob) and (k["v"]["id_debut"], k["v"]["id_fin"]) == (f["id"], vp["id"]))
bout = lambda ob: K(ob)[0]["pts"][0]
ou = lambda ob: g.vers_icone(next(z for z in O(ob) if z["id"] == f["id"]), bout(ob)); u0 = ou(ob)
for nom, gs in (("déplacée", dict(xy=(1, -2))), ("tournée", dict(rotation=90.0)), ("agrandie", dict(taille_m=6.0))):
    ob2 = applique(ob, g.transformer(ob, f["id"], **gs)); ok("fosse %s : le bout reste à sa place sur le dessin" % nom, coherent(ob2) and math.dist(ou(ob2), u0) < 1e-6 and bout(ob2) != bout(ob))
ob2 = applique(ob, g.transformer(ob, f["id"], type="fosse_non_precisee")); ok("autre dessin : le bout va sur le nouveau pourtour", coherent(ob2) and g.pourtour(next(z for z in O(ob2) if z["id"] == f["id"]), bout(ob2))[0] < 1e-6)
ob2 = applique(ob, g.deplacer(ob, f["id"], (-3, -3), 0.4)); ok("fosse glissée : la ventilation suit", coherent(ob2) and math.dist(bout(ob2), bout(ob)) > 2)
bas = g.pourtour(f, (-0.7, -5))[1]; a = vise(ob, bas, sauf=k["id"], pris=vp["id"]); ob2 = applique(ob, g.deplacer_sommet(ob, k["id"], 0, a))
ok("bout glissé ailleurs sur le pourtour", coherent(ob2) and math.dist(bout(ob2), bas) < 0.01 and K(ob2)[0]["v"]["id_debut"] == f["id"])
ob = pose([], "anc_environnement", "habitation", (0, 0)); h = O(ob)[0]; haut = g.pourtour(h, (0, 30))[1]
ok("habitation : au bord oui, au milieu non", sur(h, vise(ob, (haut[0], haut[1] + 0.2))) and vise(ob, (0, 0)) is None)
# gaine électrique : la même accroche que la ventilation ; la gaine d'alimentation reste sur les entrées et sorties
h = O(ob)[0]; a = g.accroche(ob, (haut[0], haut[1] + 0.2), 0.4, code="gaine_electrique"); ok("gaine électrique : au bord de la maison", sur(h, a), a)
a = g.accroche(ob, (haut[0], haut[1] + 0.2), 0.4, code="gaine_alimentation"); ok("gaine d'alimentation : pas au bord", a is None, a)
ob = pose(pose([], *FTE, (0, 0)), "anc_environnement", "habitation", (0, 30)); f, h = O(ob)
a = g.accroche(ob, g.pourtour(h, (0.5, 0))[1], 0.4, code="gaine_electrique"); b = g.accroche(ob, (0.7, g.pourtour(f, (0.7, 5))[1][1]), 0.4, code="gaine_electrique", depuis=a["xy"], pris=h["id"])
ob = applique(ob, g.tracer(ob, F, "gaine_electrique", [a, b], "vu")); k = K(ob)[0]
ok("gaine électrique tracée de la maison au bord de la fosse", coherent(ob) and (k["v"]["id_debut"], k["v"]["id_fin"]) == (h["id"], f["id"]) and sur(f, b))
ob2 = applique(ob, g.transformer(ob, f["id"], rotation=90.0)); ok("fosse tournée : la gaine suit", coherent(ob2) and K(ob2)[0]["pts"][-1] != k["pts"][-1])
ob = pose(pose([], "anc_regard", "visite", (0, 0)), "anc_ventilation", "primaire", (10, 8)); r, vp = O(ob)
a = vise(ob, g.pourtour(r, (0.2, 3))[1]); ob = applique(ob, g.tracer(ob, F, V, [a, vise(ob, vp["pts"][0])], "vu"))
ob2 = applique(ob, g.transformer(ob, r["id"], type="descente_toiture")); ok("regard changé en descente de toiture : le bout va au centre", coherent(ob2) and math.dist(K(ob2)[0]["pts"][0], r["pts"][0]) < 1e-6, K(ob2)[0]["pts"])
# cliquer le milieu d'un ouvrage pour tracer
ob = pose(pose([], *FTE, (0, 0)), *R, (10, 0)); ob = ligne(ob, (0.2, 0.1), (10, 0.1)); k = K(ob)[0]
ok("tracer en cliquant le milieu des ouvrages", coherent(ob) and k["v"]["id_debut"] == O(ob)[0]["id"] and k["v"]["id_fin"] == O(ob)[1]["id"] and k["pts"][0][0] > 1 and k["pts"][-1][0] < 10, k["pts"])
# dessin réel de l'utilisateur : regards posés par-dessus, sans lien ; un petit glisser les raccorde
ob = []
for code, *pts in (("eaux_usees", (518.95, 324.8), (519.27, 318.83), (511.24, 304.94)), ("eaux_usees", (514.17, 332.73), (512.43, 332.84), (512.22, 323.83), (519.27, 318.83)), ("epandage_ep", (511.24, 304.94), (508.53, 299.62))): ob = applique(ob, g.tracer(ob, F, code, [{"xy": z} for z in pts], "vu"))
for x, y in ((519.25, 318.9), (512.4, 332.78)): ob = applique(ob, g.poser(F, *R, (x, y), "vu"))
r1, r2 = O(ob)
for r in (r1, r2): x, y = r["pts"][0]; ob = applique(ob, g.deplacer(ob, r["id"], (x + 0.1, y - 0.1), 0.4))
n = lambda r: sum((z["v"].get(l) == r["id"]) for z in K(ob) for l in ("id_debut", "id_fin")); ok("regards déjà posés : un glisser les raccorde", coherent(ob) and (n(r1), n(r2)) == (3, 2), (n(r1), n(r2), len(K(ob))))
av = {z["id"]: z for z in ob}; ob2 = applique(ob, g.deplacer(ob, r1["id"], (522, 317), 0.4)); ok("ensuite les conduites suivent", coherent(ob2) and len(K(ob2)) == len(K(ob)))
# ouvrage déjà relié, amené sur une autre conduite : il garde les siennes et prend la nouvelle, aligné
ob = pose(ligne([], (0, 0), (10, 0)), *R, (0.1, 0)); r = O(ob)[0]; ob = ligne(ob, (0, 30), (0, 10)); ob = applique(ob, g.deplacer(ob, r["id"], (0.2, 20), 0.4))
ok("ouvrage relié glissé sur une autre conduite", coherent(ob) and len(K(ob)) == 3 and n(r) == 3 and next(z for z in O(ob))["pts"][0][0] == 0, n(r))
ob = pose(ligne([], (0, 0), (10, 10)), *FTE, (20, 0)); f = O(ob)[0]; ob = applique(ob, g.deplacer(ob, f["id"], (5.1, 4.9), 0.4)); ok("fosse glissée sur une conduite en biais : alignée", coherent(ob) and len(K(ob)) == 2 and O(ob)[0]["v"]["rotation"] == 315, O(ob)[0]["v"]["rotation"])
# au hasard : jamais d'incohérence, quels que soient la forme, l'ouvrage et l'endroit
random.seed(4); types = [z for z in c.TYPES if z[0] in c.OUVRAGES]; n = coupes = 0
for _ in range(4000):
    ob = []
    for _ in range(random.randint(1, 3)): ob = ligne(ob, *[(random.uniform(0, 40), random.uniform(0, 30)) for _ in range(random.randint(2, 5))])
    for _ in range(3):
        k = random.choice(K(ob) or [None])
        if k is None: break
        i = random.randrange(len(k["pts"]) - 1); u = random.choice((0, 1, random.random())); a, b = k["pts"][i:i + 2]
        xy = tuple(a[j] + u * (b[j] - a[j]) + random.gauss(0, 0.2) for j in (0, 1)); av = len(K(ob)); ob = pose(ob, *random.choice(types), xy); coupes += len(K(ob)) > av; coherent(ob); n += 1
        r = random.choice(O(ob)); ob = applique(ob, g.deplacer(ob, r["id"], (r["pts"][0][0] + random.gauss(0, 3), r["pts"][0][1] + random.gauss(0, 3)), 0.4)); coherent(ob)
ok("poses au hasard sans incohérence", True, "%d poses, %d coupes" % (n, coupes))
print("%d raté(s) : %s" % (len(rates), rates) if rates else "tout est bon"); sys.exit(bool(rates))
