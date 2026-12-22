"""v0.9 (J10 lot D) : réponses FACTICES de GET /v2/latence?h= et GET /v2/certificats pour le faux relais (mêmes champs
que tension_servs/monitoring_latence.py et monitoring_certificats.py). Aucune donnée réelle.
Mode des certificats : « ok » (défaut : tous valables 60-85 j) ou « alerte » (famille 9 j = orange, cloud 2 j = rouge,
Orbit refusé) ; POST /_certificats/ok|alerte."""
import math
import random
from datetime import datetime, timedelta

SITES = [  # id, nom, local moyen (ms), HTTPS moyen (ms), domaine
    ("devis", "Serveur de devis", 14, 190, "atelier.tailnet-exemple.ts.net"),
    ("site", "Site familial", 9, 160, "famille.tailnet-exemple.ts.net"),
    ("orbit", "Orbit", 22, 240, "orbit.tailnet-exemple.ts.net"),
    ("cloud", "Cloud (Nextcloud)", 85, 420, "cloud.tailnet-exemple.ts.net"),
]
MODE = {"certificats": "ok"}


def changer_mode(nom):
    if nom in ("ok", "alerte"):
        MODE["certificats"] = nom
        return True
    return False


def _moy(v):
    v = [x for x in v if x is not None]
    return round(sum(v) / len(v)) if v else None


def _p95(v):
    v = sorted(x for x in v if x is not None)
    return v[min(len(v) - 1, int(round(.95 * (len(v) - 1))))] if v else None


def latence(h=24):
    maintenant = datetime.now().replace(microsecond=0)
    pas = 120 * max(1, -(-(h * 3600 // 120) // 360)) if h <= 24 else 900 * max(1, -(-(h * 3600 // 900) // 360))
    n = h * 3600 // pas
    rnd = random.Random(h)              # même courbe d'un appel à l'autre (captures stables)
    sites = []
    for k, (sid, nom, loc, htt, _) in enumerate(SITES):
        pts = []
        for i in range(n, -1, -1):
            t = maintenant - timedelta(seconds=i * pas)
            heure = t.hour + t.minute / 60
            vague = 1 + .35 * math.sin((heure - 14) / 24 * 2 * math.pi)
            l = round(loc * vague * rnd.uniform(.8, 1.3))
            ht = round(htt * vague * rnd.uniform(.85, 1.25))
            if rnd.random() < .015:
                ht = round(ht * rnd.uniform(3, 6))           # pic (Wi-Fi, sauvegarde)
            if sid == "orbit" and 3 * 3600 < i * pas < 3 * 3600 + 25 * 60:
                l = ht = None                                  # coupure d'Orbit il y a ~3 h (relance)
            if sid == "cloud" and rnd.random() < .01:
                ht = None
            pts.append({"t": t.isoformat(), "local": l, "https": ht})
        loc_v = [p["local"] for p in pts]
        htt_v = [p["https"] for p in pts]

        def stats(v):
            return {"derniere_ms": v[-1], "moyenne_ms": _moy(v), "max_ms": max((x for x in v if x is not None),
                                                                                default=None), "p95_ms": _p95(v)}
        sites.append({"id": sid, "nom": nom, "local": stats(loc_v), "https": stats(htt_v), "nb": len(pts),
                      "sans_reponse_local": sum(1 for v in loc_v if v is None),
                      "sans_reponse_https": sum(1 for v in htt_v if v is None), "points": pts})
    return {"heure": maintenant.isoformat(), "h": h, "pas_s": pas,
            "depuis": (maintenant - timedelta(days=7)).isoformat(), "garde_j": 7, "sites": sites}


def certificats():
    maintenant = datetime.now().replace(microsecond=0)
    jours = {"devis": 69.3, "site": 69.4, "orbit": 63.2, "cloud": 85.9}
    if MODE["certificats"] == "alerte":
        jours = {"devis": 69.3, "site": 9.4, "orbit": None, "cloud": 2.2}
    sites = []
    for sid, nom, _, _, domaine in SITES:
        j = jours[sid]
        if j is None:
            sites.append({"id": sid, "nom": nom, "domaine": domaine, "expire_le": None, "jours_restants": None,
                          "emetteur": None, "valide": False, "niveau": "panne",
                          "erreur": "Certificat refusé : Hostname mismatch"})
            continue
        niveau = "panne" if j < 3 else "attention" if j < 14 else "ok"
        sites.append({"id": sid, "nom": nom, "domaine": domaine,
                      "expire_le": (maintenant + timedelta(days=j)).isoformat(), "jours_restants": j,
                      "emetteur": "Let's Encrypt YE1", "valide": True, "niveau": niveau, "erreur": None})
    if MODE["certificats"] == "alerte":
        resume = {"niveau": "panne", "texte": "Orbit : Certificat refusé : Hostname mismatch"}
    else:
        resume = {"niveau": "ok", "texte": "Tous valables (le plus proche : Orbit, 63 j)"}
    return {"heure": maintenant.isoformat(), "verifie": maintenant.isoformat(), "cache_s": 21600,
            "seuils_j": {"attention": 14, "panne": 3}, "resume": resume, "sites": sites}
