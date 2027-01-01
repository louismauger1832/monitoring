"""Faux relais du J22 lot A (tests test_j22_a_*.py et captures_J22A.py) : état du flux et réponses des routes, au
format du relais actuel PLUS les champs ajoutés par le lot S du J22 (S1 `depuis` des sites et services, S2
`arretable` des processus, S4 `id` / `nom_choisi` / `type_choisi` de /v3/tailscale et POST /v3/tailscale/appareil).
`sans_s=True` : comme l'ancien relais (ces champs absents). Aucune donnée réelle, aucun secret, jeton de test.
"""
import math
import threading
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

T0 = 1798822800.0                                  # 01/01/2027 18:40 (heure du « serveur » des tests)

SERVICES = ["devis", "devis-gardien", "site-familial", "orbit", "relais", "terminal", "tailscale-orbit",
            "tailscale-famille", "tailscale-cloud", "cloud-ensemble", "tailscale-monitoring", "cloud-gardien",
            "orbit-gardien", "famille-gardien", "devis-ordres", "tableau-agents", "monitoring-releve", "charge"]
SYSTEME = ["tailscaled", "smbd", "ssh", "nginx", "php8.4-fpm", "mariadb", "redis-server"]


def iso(t):
    return datetime.fromtimestamp(t).isoformat(timespec="seconds")


def services(sans_s=False, t=T0, inactifs=()):
    res = []
    for i, n in enumerate(SERVICES + SYSTEME):
        actif = "inactive" if n in inactifs else "active"
        d = {"nom": n, "portee": "systeme" if n in SYSTEME else "utilisateur", "actif": actif,
             "demarrage": "enabled", "memoire_mo": 40 + i, "relancable": False}
        # relais actuel : « depuis » ISO ; S1 : epoch (s). Les deux formes sont lues.
        debut = t - (3 * 86400 + 4 * 3600 if i % 3 == 0 else 2 * 3600 + 60 * i if i % 3 == 1 else 50 * 60)
        if actif == "active":
            d["depuis"] = (iso(debut) if sans_s else int(debut)) if n != "redis-server" else None
        else:
            d["depuis"] = None
        res.append(d)
    return res


def sites(sans_s=False, t=T0, orbit_en_panne=False):
    liste = [("devis", "Devis", ["devis", "devis-gardien"]), ("site", "Site familial", ["site-familial"]),
             ("orbit", "Orbit", ["orbit"]), ("cloud", "Cloud", ["cloud-ensemble", "nginx"])]
    res = []
    for k, (sid, nom, svc) in enumerate(liste):
        panne = orbit_en_panne and sid == "orbit"
        s = {"id": sid, "nom": nom, "adresse": f"https://{sid}.exemple", "local": {"code": 502 if panne else 200,
             "ms": 4 + k}, "https": {"code": 502 if panne else 200, "ms": 60 + k}, "pastille": None, "services": svc}
        if not sans_s:
            s["depuis"] = None if panne else int(t - (86400 * (k + 1) + 3600 * k))
        res.append(s)
    return res


def proc(pid, nom, cpu, user="louis", groupe="autres", unite=None, arretable=None, ram=120.0, debut=None,
         sans_s=False):
    p = {"pid": pid, "ppid": 1, "nom": nom, "user": user, "cpu": cpu, "ram_mo": ram,
         "debut": int(debut if debut is not None else T0 - 3600 - pid), "groupe": groupe, "unite": unite,
         "fils": 1, "etat": "S"}
    if not sans_s and arretable is not None:
        p["arretable"] = arretable
    return p


def processus(sans_s=False):
    """Un mélange réaliste : Claude (session principale protégée, enfants arrêtables), sites, services, root."""
    s = sans_s
    return [
        proc(4101, "claude", 31.0, groupe="claude", unite="terminal.service", arretable=False, ram=520, sans_s=s),
        proc(4188, "node", 12.5, groupe="claude", unite="terminal.service", arretable=True, ram=310, sans_s=s),
        proc(4190, "chromium", 9.0, groupe="claude", unite="terminal.service", arretable=True, ram=640, sans_s=s),
        proc(1201, "python3", 6.0, groupe="site", unite="devis.service", arretable=False, ram=90, sans_s=s),
        proc(1202, "uvicorn", 4.0, groupe="site", unite="orbit.service", arretable=False, ram=150, sans_s=s),
        proc(1300, "python3", 3.5, groupe="service", unite="relais.service", arretable=False, ram=70, sans_s=s),
        proc(5001, "pytest", 2.5, groupe="autres", unite=None, arretable=True, ram=200, sans_s=s),
        proc(1310, "python3", 1.5, groupe="service", unite="batterie-releve.service", arretable=True, ram=30,
             sans_s=s),
        proc(5002, "sleep", 0.0, groupe="autres", arretable=True, ram=1, sans_s=s),
        proc(812, "tailscaled", 1.0, user="root", groupe="systeme", unite="tailscaled.service", arretable=False,
             ram=60, sans_s=s),
        proc(1, "systemd", 0.2, user="root", groupe="systeme", unite="init.scope", arretable=False, ram=12, sans_s=s),
        proc(700, "sshd", 0.0, user="root", groupe="systeme", unite="ssh.service", arretable=False, ram=8, sans_s=s),
    ]


def appareils(sans_s=False):
    """/v3/tailscale : l'appareil partagé « pcgo688ptpgl » a le nom de son compte (« Louis Factice ») à tort."""
    apps = [
        {"id": "nSRV1CNTRL", "nom": "atelier", "ip": "100.64.0.10", "os": "linux", "proprietaire": "Louis Factice",
         "partage": False, "role": "serveur", "en_ligne": True, "actif": False, "vu": None, "vu_il_y_a_s": None},
        {"id": "nPCFIXE1CNTRL", "nom": "pc-fixe", "ip": "100.64.0.22", "os": "windows",
         "proprietaire": "louis.factice@exemple.fr", "partage": False, "role": "appareil", "en_ligne": True,
         "actif": True, "vu": None, "vu_il_y_a_s": None},
        {"id": "nLYCEE1CNTRL", "nom": "pc-portable", "ip": "100.64.0.21", "os": "windows",
         "proprietaire": "Louis Factice", "partage": False, "role": "appareil", "en_ligne": False, "actif": False,
         "vu": "2027-01-01T17:00:00", "vu_il_y_a_s": 5400},
        {"id": "nPARTAGE1CNTRL", "nom": "pcgo688ptpgl", "ip": "100.64.0.25", "os": "windows",
         "proprietaire": "Louis Factice", "partage": True, "role": "appareil", "en_ligne": True, "actif": False,
         "vu": None, "vu_il_y_a_s": None},
        {"id": "nIPHONE1CNTRL", "nom": "iphone-13", "ip": "100.64.0.26", "os": "ios",
         "proprietaire": "Louis Factice", "partage": False, "role": "appareil", "en_ligne": False, "actif": False,
         "vu": "2026-12-31T09:00:00", "vu_il_y_a_s": 120000},
    ]
    for a in apps:
        if sans_s:
            a.pop("id")
        else:
            a["nom_choisi"], a["type_choisi"] = None, None
    return apps


def connexions_logs(site, t=T0, ecart=517):
    """/v3/logs/<site> : des lignes variées (pages normales, masquées, inconnues, erreurs, appareils absents)."""
    pages = [("GET", "/", 200, 12), ("GET", "/login", 200, 76), ("POST", "/login", 303, 140),
             ("GET", "/index.php/204", 204, 505), ("PROPFIND", "/remote.php/dav/files/…", 207, 88),
             ("GET", "(masquée)", 403, 3), ("GET", "(inconnue)", 404, 2), ("GET", "/apps/files/", 200, 230),
             ("GET", "/ocs/v2.php/apps/notifications/api/v2/notifications", 200, 41), ("GET", "/status.php", 500, 1200)]
    apps = [("pc-fixe", "100.64.0.22", "Louis"), ("pc-portable", "100.64.0.21", "Louis"),
            (None, "100.64.0.25", None), ("iphone-13", "100.64.0.26", "Louis")]
    res = []
    for i in range(60):
        m, p, c, ms = pages[(i * 7) % len(pages)]
        a = apps[(i * 3) % len(apps)]
        res.append({"t": t - 40 - i * ecart, "heure": iso(t - 40 - i * ecart), "ip": a[1], "appareil": a[0],
                    "proprietaire": a[2], "methode": m, "page": p, "code": c, "ms": ms})
    comptes = {}
    for c in res:
        k = (c["appareil"], c["ip"], c["proprietaire"])
        n, der = comptes.get(k, (0, c["t"]))
        comptes[k] = (n + 1, max(der, c["t"]))
    appareils_ = [{"appareil": k[0], "ip": k[1], "proprietaire": k[2], "nb": n, "derniere": iso(der)}
                  for k, (n, der) in sorted(comptes.items(), key=lambda kv: -kv[1][0])]
    return {"site": site, "nom": site, "source": "nginx" if site == "cloud" else "site", "installe": True,
            "nb": len(res), "tronque": False, "connexions": res, "appareils": appareils_, "message": ""}


def serie(nom, de, a, pas):
    """/v3/historique : séries régulières, avec des phases de décharge (batterie qui descend, watts > 0) et de
    charge, et un trou (PC éteint) de 20 h il y a 12 jours."""
    t0 = int(de // pas * pas)
    ts, vs = [], []
    t = t0
    while t < a:
        jours = (T0 - t) / 86400
        if not (11.5 < jours < 12.35):
            cycle = (t % (20 * 3600)) / (20 * 3600)          # cycle de 20 h : 12 h de décharge, 8 h de charge
            decharge = cycle < .6
            if nom == "batterie":
                v = 95 - 90 * (cycle / .6) if decharge else 5 + 90 * ((cycle - .6) / .4)
            elif nom == "conso":
                v = 2.6 + .8 * math.sin(t / 5000.0) if decharge else None
            elif nom == "rapl":
                v = 3.0
            elif nom == "cpu":
                v = 12 + 8 * math.sin(t / 3000.0)
            else:
                v = None
            if v is not None:
                ts.append(t)
                vs.append(round(v, 2))
        t += pas
    return {"serie": nom, "t": ts, "v": vs, "de": int(de), "a": int(a), "pas": pas, "nb": len(ts)}


class FauxRelais:
    """Transport factice (signature de requetes.faire) : réponses par route ; note chaque appel."""

    def __init__(self, sans_s=False):
        self.sans_s = sans_s
        self.appels = []
        self.apps = appareils(sans_s)
        self.rep_appareil = None            # (code, dict) imposés pour POST /v3/tailscale/appareil
        self.bloquer = None                 # threading.Event : les POST attendent (réseau lent)
        self.ecart_logs = 517               # secondes entre deux connexions des faux journaux
        self.verrou = threading.Lock()

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        with self.verrou:
            self.appels.append((methode, chemin, corps, threading.current_thread() is threading.main_thread()))
        u = urlsplit(chemin)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path
        if p == "/v3/processus":
            return 200, {"t": T0, "heure": iso(T0), "intervalle_s": 2.0, "nb": len(processus(self.sans_s)),
                         "cpu_total_pct": 34.0, "fils_logiques": 2, "processus": processus(self.sans_s)}, 10
        if p.startswith("/v3/processus/"):
            pid = int(p.split("/")[3])
            pr = next((x for x in processus() if x["pid"] == pid), None)
            if pr is None:
                return 404, {"erreur": "introuvable"}, 5
            return 200, dict(pr, duree_s=3600, lignee=[], enfants=[], nb_enfants=0, parent=None,
                             arretable=pr.get("arretable", False),
                             raison_refus=None if pr.get("arretable") else "processus protégé (essai)"), 10
        if p == "/v3/historique":
            return 200, serie(q.get("serie", ""), float(q.get("de", T0 - 86400)), float(q.get("a", T0)),
                              int(q.get("pas", 60))), 10
        if p == "/v3/evenements":
            return 200, {"evenements": [], "nb": 0, "tronque": False}, 5
        if p == "/v3/tailscale" and methode == "GET":
            apps = [dict(a) for a in self.apps]
            return 200, {"heure": iso(T0), "disponible": True, "message": "", "appareils": apps,
                         "connectes": [{"nom": "pc-fixe", "ip": "100.64.0.22", "proprietaire": "Louis Factice",
                                        "pourquoi": ["tailscale", "site:devis"], "sites": ["devis"],
                                        "derniere": iso(T0 - 60)}],
                         "nb_en_ligne": sum(1 for a in apps if a["en_ligne"])}, 10
        if p == "/v3/tailscale/appareil" and methode == "POST":
            if self.bloquer is not None:
                self.bloquer.wait(10)
            if self.rep_appareil is not None:
                return self.rep_appareil[0], dict(self.rep_appareil[1]), 10
            a = next((x for x in self.apps if x.get("id") == (corps or {}).get("id")), None)
            if a is None:
                return 404, {"erreur": "Appareil inconnu"}, 5
            nom, typ = corps.get("nom"), corps.get("type")
            if nom is not None and (not isinstance(nom, str) or len(nom) > 40):
                return 400, {"erreur": "nom : 40 caractères au plus"}, 5
            a["nom_choisi"], a["type_choisi"] = (nom or None), typ
            # contrat réel du relais (monitoring_v4_tailscale.py) : {"ok", "appareil": {"id", "nom_choisi", "type_choisi"}}
            return 200, {"ok": True, "appareil": {"id": a["id"], "nom_choisi": a["nom_choisi"], "type_choisi": typ}}, 10
        if p.startswith("/v3/logs/"):
            return 200, connexions_logs(p.rsplit("/", 1)[1], ecart=self.ecart_logs), 10
        if p.startswith("/v2/incidents"):
            return 200, {"jours": 7, "sites": []}, 5
        if p.startswith("/v2/historique"):
            return 200, {"jours": 7, "nb": 0, "evenements": []}, 5
        if p == "/v3/programmation":
            return 200, {"heure": iso(T0), "max": 20, "taches": []}, 5
        return 404, {"erreur": "Route inconnue"}, 0

    def posts(self, debut):
        return [a for a in self.appels if a[0] == "POST" and a[1].startswith(debut)]


def etat_flux(sans_s=False, t=T0, **plus):
    """État complet du flux /v3 (ce que lit la Vue d'ensemble)."""
    top = sorted(processus(sans_s), key=lambda x: -x["cpu"])[:5]
    d = {"v": 3, "t": t, "cpu": {"pct": 34.0, "par_fil": [30, 38], "charge": [0.7, 0.6, 0.5], "temp_c": 52},
         "ram": {"utilise_mo": 2869, "total_mo": 7299, "swap_mo": 0, "swap_total_mo": 11632},
         "batterie": {"pct": 64, "etat": "decharge", "secteur": False, "energie_wh": 34.1, "pleine_wh": 53.3,
                      "puissance_w": 2.9, "autonomie_min": 700, "sante_pct": 95, "cycles": 71},
         "conso_w": {"cpu_rapl": 3.15, "batterie": 2.9},
         "processus": {"t": t, "top": top, "nb": 212},
         "groupes": {"t": t, "liste": [{"id": "devis.service", "type": "site", "cpu": 6.0}]},
         "sites": sites(sans_s, t), "services": services(sans_s, t), "pastilles": {},
         "tailscale": {"dns_ok": True, "appareils": []}, "relais": {"frais": True}}
    d.update(plus)
    return d
