"""Faux relais pour l'appli Monitoring (J2) : sert les routes du contrat VERSION 2
(~/Projet/monitoring/working/contrat_api.md + jalons/J1/etat.md § 5) sur 127.0.0.1:8497, avec un jeton de TEST.

    venv/bin/python faux_relais/faux_relais.py [--port 8497] [--variante ok|...] [--duree 3]

Routes (toutes avec « Authorization: Bearer <jeton> », sinon 401) :
  GET  /v2/etat                   version 2 (page_vide, pilotage, serveur_principal, controles, actions_en_cours,
                                  dernieres_actions, pastilles normal|modif|relance|gardien|eteint)
  POST /v2/action                 202 / 400 / 403 / 409 ; ordre SIMULÉ qui avance en 3 s : en attente (1 s), pris par
                                  le gardien (pastille « gardien », violet), fini (dernieres_actions, ok / message)
  GET  /v2/journal/<service>      journaux FACTICES (aucun vrai journal), masquage déjà appliqué (« «masqué» »)
  GET  /v2/batterie?h=            7 jours de relevés factices mais réalistes (décharge ~6 %/h, charge qui ralentit,
                                  PC éteint 4 h après une batterie vide), repères, phases, prévision
  GET  /v2/conso?h=               les watts des mêmes relevés
  v0.7 (lot 1) : GET /v2/historique?jours=, GET /v2/sauvegardes (SAUVEGARDE_FAMILLE_VIEILLE), GET /v2/vitesse?ko=
  bloc-notes (18/12/2026) : POST /v2/note (faux_notes.py : fichier d'ESSAI, 200 / 400 / 413 / 429 / 500)
Variantes de /v2/etat : ok, panne, attention, nulls, muet (aucune réponse), pastilles (les 5 couleurs + icône
Tailscale à la fois), vide (page d'accueil d'Orbit vide).
Routes d'essai (hors contrat, seulement ici, sans jeton) :
  POST /_variante/<nom>           change de variante à chaud
  POST /_actions/<mode>           normal | echec (l'ordre finit en échec) | sans_gardien (personne ne prend l'ordre)
  POST /_reinitialiser            oublie les ordres et leurs effets
  POST /_note/<mode>              normal | ecriture (500) | trop (429) | reinitialiser
Le jeton attendu : variable MONITORING_JETON_TEST (défaut « jeton-de-test »). Aucune donnée réelle.
"""
import argparse
import copy
import json
import math
import os
import random
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

JETON = os.environ.get("MONITORING_JETON_TEST", "jeton-de-test")
VARIANTES = ("ok", "panne", "attention", "nulls", "muet", "pastilles", "vide")
MODES_ACTIONS = ("normal", "echec", "sans_gardien")
DUREE_ACTION_S = float(os.environ.get("MONITORING_DUREE_ACTION", "3"))
DELAI_GARDIEN_S = 15          # contrat : ordre non pris en 15 s -> ok:false « aucun gardien n'a pris l'ordre »
SITES_IDS = ("devis", "site", "orbit", "cloud")
SERVICES_RELANCER = ("devis-gardien", "cloud-ensemble", "tailscale-orbit", "tailscale-famille", "tailscale-cloud")
JOURNAUX = {"devis": "serveur.log", "devis-gardien": "gardien.log", "site-familial": "serveur.log",
            "orbit": "orbit.log", "relais": "relais.log", "tailscale-orbit": "tailscale_orbit.log",
            "tailscale-famille": "tailscale_famille.log", "tailscale-cloud": "tailscale_cloud.log",
            "cloud-ensemble": "ensemble.log",
            # B7 : journaux des gardiens (même liste blanche que le relais, monitoring_journal.JOURNAUX)
            "orbit-gardien": "gardien.log", "famille-gardien": "gardien.log", "cloud-gardien": "gardien.log",
            "devis-ordres": "ordres.log"}


def _iso(t):
    """epoch ou datetime -> ISO local sans fuseau."""
    if isinstance(t, (int, float)):
        t = datetime.fromtimestamp(t)
    return t.replace(microsecond=0).isoformat()


def _h(delta_s=0):
    return _iso(datetime.now() - timedelta(seconds=delta_s))


# ================================================================================================ /v2/etat
def etat_ok():
    """Exemple du contrat v2 complété (mêmes champs, mêmes types)."""
    def service(nom, portee, port=None, memoire=None, depuis_s=520000, actif="active", demarrage="enabled",
                relancable=None):
        if relancable is None:   # E3 (J2) : vrai seulement pour les services « Relancer seul » (Q3)
            relancable = nom in SERVICES_RELANCER
        return {"nom": nom, "portee": portee, "actif": actif, "demarrage": demarrage, "depuis": _h(depuis_s),
                "memoire_mo": memoire, "port": port, "relancable": relancable}

    services = [
        service("devis", "utilisateur", 8000, 61, 432000),
        service("devis-gardien", "utilisateur", None, 18, 432000),
        service("site-familial", "utilisateur", 8080, 74, 300000),
        service("orbit", "utilisateur", 8470, 112, 86000),
        service("relais", "utilisateur", 8095, 29, 612000, relancable=False),
        service("terminal", "utilisateur", 8097, 35, 612000, relancable=False),
        service("tailscale-orbit", "utilisateur", None, 41, 612000),
        service("tailscale-famille", "utilisateur", None, 39, 612000),
        service("tailscale-cloud", "utilisateur", None, 40, 90000),
        service("cloud-ensemble", "utilisateur", 8092, 33, 50000),
        service("tailscaled", "systeme", None, 52, 612000),
        service("smbd", "systeme", 445, 22, 612000),
        service("ssh", "systeme", 22, 9, 612000),
        service("nginx", "systeme", 8090, 14, 90000),
        service("php8.4-fpm", "systeme", None, 96, 90000),
        service("mariadb", "systeme", 3306, 128, 90000),
        service("redis-server", "systeme", None, 11, 90000),
        service("nextcloud-cron.timer", "systeme", None, None, 90000),
        service("batterie-releve.timer", "utilisateur", None, None, 612000, relancable=False),
    ]
    dern = BATTERIE.dernier()
    return {
        "version": 2,
        "heure": _h(),
        "duree_mesure_ms": 850,
        "resume": {"niveau": "ok", "texte": "Tout fonctionne"},
        "sites": [
            {"id": "devis", "nom": "Serveur de devis", "adresse": "https://atelier.tailnet-exemple.ts.net",
             "local": {"code": 200, "ms": 12}, "https": {"code": 200, "ms": 140},
             "pastille": {"etat": "normal", "message": "", "depuis": _h(400000)},
             "services": ["devis", "devis-gardien"], "pilotable": True,
             "avertissement": "Utilisé par le patron : prévenir avant une coupure.",
             "page_vide": None, "pilotage": "serveur"},
            {"id": "site", "nom": "Site familial", "adresse": "https://famille.tailnet-exemple.ts.net",
             "local": {"code": 200, "ms": 9}, "https": {"code": 200, "ms": 118},
             "pastille": {"etat": "normal", "message": "", "depuis": _h(260000)},
             "services": ["site-familial", "tailscale-famille"], "pilotable": True,
             "avertissement": "La famille s'en sert : coupure visible par tous.", "page_vide": None,
             "pilotage": "serveur"},
            {"id": "orbit", "nom": "Orbit", "adresse": "https://orbit.tailnet-exemple.ts.net",
             "local": {"code": 200, "ms": 15}, "https": {"code": 200, "ms": 162},
             "pastille": {"etat": "normal", "message": "", "depuis": _h(86000)},
             "services": ["orbit", "tailscale-orbit"], "pilotable": True, "avertissement": "",
             "page_vide": False, "pilotage": "serveur"},
            {"id": "cloud", "nom": "Cloud (Nextcloud)", "adresse": "https://cloud.tailnet-exemple.ts.net",
             "local": {"code": 200, "ms": 31}, "https": {"code": 200, "ms": 205},
             "pastille": None,
             "services": ["nginx", "php8.4-fpm", "mariadb", "redis-server", "tailscale-cloud", "cloud-ensemble"],
             "pilotable": True,
             "avertissement": "Off coupe seulement l'accès par Tailscale (tailscale-cloud) : Nextcloud continue "
                              "de tourner sur le serveur.",
             "page_vide": None, "pilotage": "acces"},
        ],
        "services": services,
        "tailscale": {
            "appareils": [
                {"nom": "atelier", "ip": "100.64.0.10", "os": "linux", "en_ligne": True, "role": "serveur",
                 "vu": None, "publie": ["https://atelier.tailnet-exemple.ts.net -> 8000", ":8443 -> 8097"]},
                {"nom": "orbit", "ip": "100.64.0.11", "os": "linux", "en_ligne": True, "role": "serveur",
                 "vu": None, "publie": ["https://orbit.tailnet-exemple.ts.net -> 8470", ":8443 -> 8097"]},
                {"nom": "famille", "ip": "100.64.0.12", "os": "linux", "en_ligne": True, "role": "serveur",
                 "vu": None, "publie": ["https://famille.tailnet-exemple.ts.net -> 8080", ":8443 -> 8097"]},
                {"nom": "cloud", "ip": "100.64.0.13", "os": "linux", "en_ligne": True, "role": "serveur",
                 "vu": None, "publie": ["https://cloud.tailnet-exemple.ts.net -> 8090", "/ensemble -> 8092"]},
                {"nom": "pc-fixe", "ip": "100.64.0.22", "os": "windows", "en_ligne": True, "role": "appareil",
                 "vu": None, "publie": []},
                {"nom": "pc-portable", "ip": "100.64.0.21", "os": "windows", "en_ligne": False, "role": "appareil",
                 "vu": _h(7200), "publie": []},
            ],
            "dns": "100.100.100.100", "dns_ok": True, "serveur_principal": "atelier",
        },
        "ssh": {"actif": "active", "port": 22, "ecoute": True, "sessions": 5},
        "systeme": {
            "nom": "serveur", "demarre_depuis_s": 612000, "charge": [0.56, 0.27, 0.16], "coeurs": 2, "fils": 4,
            "ram_mo": {"utilise": 2578, "total": 7299}, "swap_mo": {"utilise": 420, "total": 11631},
            "disque_go": {"utilise": 42, "total": 226}, "temperature_c": 48.0,
            "conso_w": round(dern[3], 1) if dern[4] == "decharge" else None,     # null hors décharge (E3)
            "batterie": {"niveau": dern[1], "etat": dern[4]}, "linger": True, "capot": "ignore",
        },
        "sauvegardes": [
            {"site": "devis", "taille_o": 2516582, "derniere": _h(72000)},
            {"site": "site", "taille_o": 18350080, "derniere": _h(80000)},
            {"site": "orbit", "taille_o": 734003, "derniere": _h(160000)},
        ],
        "controles": [
            {"id": "terminal_local", "libelle": "Terminal web (local)", "attendu": 403, "code": 403, "ok": True},
            {"id": "terminal_8443", "libelle": "Terminal :8443 atelier", "attendu": 403, "code": 403, "ok": True},
            {"id": "terminal_8443_orbit", "libelle": "Terminal :8443 orbit", "attendu": 403, "code": 403, "ok": True},
            {"id": "terminal_8443_famille", "libelle": "Terminal :8443 famille", "attendu": 403, "code": 403,
             "ok": True},
            {"id": "relais", "libelle": "Relais (port 8095 en écoute)", "attendu": "ecoute", "code": None, "ok": True},
            {"id": "ensemble_local", "libelle": "Ensemble (local)", "attendu": 200, "code": 200, "ok": True},
            {"id": "ensemble_https", "libelle": "Ensemble (HTTPS cloud)", "attendu": 200, "code": 200, "ok": True},
            {"id": "index_80", "libelle": "Index atelier :80", "attendu": 200, "code": 200, "ok": True},
            {"id": "orbit_page", "libelle": "Page d'accueil d'Orbit", "attendu": "non vide", "code": 200, "ok": True},
        ],
        "actions_en_cours": {},
        "dernieres_actions": [],
    }


def _site(e, i):
    return next(s for s in e["sites"] if s["id"] == i)


def _svc(e, nom):
    return next(s for s in e["services"] if s["nom"] == nom)


def etat_variante(nom):
    e = etat_ok()
    if nom == "panne":
        e["resume"] = {"niveau": "panne", "texte": "Orbit ne répond plus"}
        o = _site(e, "orbit")
        o["local"] = {"code": None, "ms": None}
        o["https"] = {"code": 502, "ms": 3010}
        o["page_vide"] = None
        _svc(e, "orbit").update(actif="failed", memoire_mo=None, depuis=_h(240))
        c = next(c for c in e["controles"] if c["id"] == "orbit_page")
        c.update(code=None, ok=None)
    elif nom == "attention":
        e["resume"] = {"niveau": "attention", "texte": "Site familial : modifications en cours ; service "
                                                       "cloud-ensemble inactive ; disque presque plein"}
        _site(e, "site")["pastille"] = {"etat": "modif", "message": "Nouvelle rubrique photos", "depuis": _h(1800)}
        e["systeme"]["disque_go"] = {"utilise": 207, "total": 226}
        e["systeme"]["temperature_c"] = 71.5
        e["systeme"]["charge"] = [1.84, 1.2, 0.9]
        _svc(e, "cloud-ensemble").update(actif="inactive", memoire_mo=None, port=None)
        for c in e["controles"]:
            if c["id"].startswith("ensemble"):
                c.update(code=502, ok=False)
    elif nom == "pastilles":
        # les 5 couleurs + l'icône Tailscale d'un coup : orange (Claude), gris (éteint par Louis), violet (gardien),
        # Tailscale (appareil du cloud hors ligne) ; le rouge est dans la variante « panne »
        e["resume"] = {"niveau": "attention", "texte": "Orbit : relance automatique par le gardien ; "
                                                       "appareil Tailscale cloud hors ligne"}
        _site(e, "devis")["pastille"] = {"etat": "modif", "message": "V3.53 : nouvelle page compta",
                                         "depuis": _h(2400)}
        s = _site(e, "site")
        s["pastille"] = {"etat": "eteint", "message": "Éteint par Louis", "depuis": _h(5400)}
        s["local"] = {"code": None, "ms": None}
        s["https"] = {"code": 502, "ms": 88}
        _svc(e, "site-familial").update(actif="inactive", memoire_mo=None, depuis=_h(5400))
        o = _site(e, "orbit")
        o["pastille"] = {"etat": "gardien", "message": "Relance automatique (panne)", "depuis": _h(25), "par": "gardien"}
        o["local"] = {"code": None, "ms": None}
        o["https"] = {"code": 502, "ms": 140}
        o["page_vide"] = None
        _svc(e, "orbit").update(actif="activating", memoire_mo=None, depuis=_h(20))
        c = _site(e, "cloud")
        c["https"] = {"code": None, "ms": None}
        ap = next(a for a in e["tailscale"]["appareils"] if a["nom"] == "cloud")
        ap.update(en_ligne=False, vu=_h(600))
        _svc(e, "tailscale-cloud").update(actif="failed", memoire_mo=None, depuis=_h(600))
    elif nom == "vide":
        e["resume"] = {"niveau": "attention", "texte": "Orbit : page d'accueil vide"}
        _site(e, "orbit")["page_vide"] = True
        next(c for c in e["controles"] if c["id"] == "orbit_page").update(ok=False)
    elif nom == "nulls":
        e["resume"] = {"niveau": "panne", "texte": "Serveur de devis ne répond pas ; Site familial ne répond pas ; "
                                                  "Orbit ne répond pas ; Cloud (Nextcloud) ne répond pas"}
        e["duree_mesure_ms"] = None
        for s in e["sites"]:
            s["local"] = {"code": None, "ms": None}
            s["https"] = None
            s["pastille"] = None
            s["adresse"] = None
            s["page_vide"] = None
        for s in e["services"]:
            s.update(memoire_mo=None, port=None, depuis=None, demarrage=None)
        for a in e["tailscale"]["appareils"]:
            a.update(ip=None, os=None, vu=None, publie=None)
        e["tailscale"].update(dns=None, dns_ok=None, serveur_principal=None)
        e["ssh"] = {"actif": None, "port": None, "ecoute": None, "sessions": None}
        e["systeme"] = {k: None for k in e["systeme"]}
        e["systeme"]["nom"] = "serveur"
        e["sauvegardes"] = [{"site": "devis", "taille_o": None, "derniere": None}]
        for c in e["controles"]:
            c.update(code=None, ok=None)
    return e


# ================================================================================================ ordres simulés
class Monde:
    """Ordres simulés et leurs effets sur l'état (pastilles, codes, services). Un verrou : appels concurrents."""

    def __init__(self, variante="ok", duree=DUREE_ACTION_S):
        self.variante = variante
        self.mode = "normal"
        self.duree = duree
        self.verrou = threading.Lock()
        self.ordres = {}            # id -> {"cible", "sens", "debut" (epoch), "mode", "avant" (pastille)}
        self.finies = []            # dernieres_actions, la plus récente en premier
        self.eteints = set()        # sites éteints par un Off réussi
        self.pastilles = {}         # cible -> pastille imposée après un ordre (restauration modif / relance)
        self.relances = {}          # service -> epoch de la dernière relance réussie
        self.compteur = 0

    def reinitialiser(self):
        with self.verrou:
            self.ordres.clear()
            self.finies.clear()
            self.eteints.clear()
            self.pastilles.clear()
            self.relances.clear()

    # -- avancement --------------------------------------------------------------------------------------------
    def _avancer(self, base):
        now = time.time()
        for i, o in list(self.ordres.items()):
            age = now - o["debut"]
            if o["mode"] == "sans_gardien":
                if age >= DELAI_GARDIEN_S * self.duree / 3:
                    self._finir(i, o, False, "Aucun gardien n'a pris l'ordre.", now)
                continue
            if age >= self.duree:
                if o["mode"] == "echec":
                    msg = {"on": "Le site ne répond pas après le démarrage (3 essais).",
                           "off": "Le service refuse de s'arrêter.",
                           # B2 : message long (120 caractères) pour vérifier qu'il se lit en entier
                           "relancer": "Arrêt raté : le site répond toujours après 30 s ; services redémarrés dans "
                                       "l'ordre, l'ancienne version tourne encore là."}[o["sens"]]
                    self._finir(i, o, False, msg, now)
                else:
                    self._appliquer(o, now)
                    msg = {"on": "Allumé, répond en local", "off": "Éteint", "relancer": "Relancé, répond en local"}
                    if o["cible"] in SERVICES_RELANCER:
                        msg = {"relancer": "Service relancé (active)"}
                    if o["cible"] == "cloud":
                        msg = {"on": "Accès rétabli (tailscale-cloud)", "off": "Accès coupé (tailscale-cloud)",
                               "relancer": "tailscale-cloud relancé, HTTPS 200"}
                    self._finir(i, o, True, msg[o["sens"]], now)

    def _appliquer(self, o, now):
        c, sens = o["cible"], o["sens"]
        if c in SITES_IDS:
            if sens == "off":
                self.eteints.add(c)
            else:
                self.eteints.discard(c)
            avant = o["avant"]
            if avant and avant.get("etat") in ("modif", "relance"):
                self.pastilles[c] = avant                     # remet la pastille de Claude d'avant
            elif sens == "off":
                self.pastilles[c] = {"etat": "eteint", "message": "Éteint par Louis", "depuis": _iso(now)}
            else:
                self.pastilles[c] = {"etat": "normal", "message": "", "depuis": _iso(now)}
        else:
            self.relances[c] = now

    def _finir(self, i, o, ok, message, now):
        del self.ordres[i]
        self.finies.insert(0, {"id_action": i, "cible": o["cible"], "sens": o["sens"], "ok": ok, "message": message,
                               "debut": _iso(o["debut"]), "fin": _iso(now), "duree_s": round(now - o["debut"])})
        del self.finies[10:]

    # -- état ----------------------------------------------------------------------------------------------------
    def etat(self):
        with self.verrou:
            e = etat_variante(self.variante)
            if self.variante == "nulls":
                return e
            self._avancer(e)
            now = time.time()
            for c in self.eteints:
                self._effet_eteint(e, c)
            for c, p in self.pastilles.items():
                s = _site(e, c)
                if s["pastille"] is not None:
                    s["pastille"] = dict(p)
            for nom, t in self.relances.items():
                _svc(e, nom).update(actif="active", depuis=_iso(t))
            for i, o in self.ordres.items():
                pris = o["mode"] != "sans_gardien" and now - o["debut"] >= self.duree / 3
                e["actions_en_cours"][o["cible"]] = {"sens": o["sens"], "debut": _iso(o["debut"]), "id_action": i,
                                                     "source": "v2", "etape": "pris" if pris else "en_attente"}
                if pris:
                    self._effet_pris(e, o)
            e["dernieres_actions"] = copy.deepcopy(self.finies)
            if e["actions_en_cours"] and e["resume"]["niveau"] == "ok":
                e["resume"] = {"niveau": "attention", "texte": "Action en cours depuis Monitoring"}
            return e

    @staticmethod
    def _effet_eteint(e, c):
        s = _site(e, c)
        if c == "cloud":                         # pilotage « accès » : Nextcloud tourne, la publication est coupée
            s["https"] = {"code": None, "ms": None}
            _svc(e, "tailscale-cloud").update(actif="inactive", memoire_mo=None)
            return
        s["local"] = {"code": None, "ms": None}
        s["https"] = {"code": 502, "ms": 90}
        if s.get("page_vide") is not None:
            s["page_vide"] = None
        _svc(e, s["services"][0]).update(actif="inactive", memoire_mo=None)

    @staticmethod
    def _effet_pris(e, o):
        """Le gardien a pris l'ordre : pastille violette (sauf pastille de Claude), service qui redémarre."""
        c = o["cible"]
        if c in SITES_IDS:
            s = _site(e, c)
            if s["pastille"] is not None and s["pastille"]["etat"] not in ("modif", "relance"):
                s["pastille"] = {"etat": "gardien", "message": f"Monitoring : {o['sens']}", "depuis": _iso(o["debut"]),
                                 "par": "gardien"}
            if o["sens"] in ("off", "relancer") and c != "cloud":
                s["local"] = {"code": None, "ms": None}
                _svc(e, s["services"][0]).update(actif="deactivating" if o["sens"] == "off" else "activating")
            if c == "cloud":
                _svc(e, "tailscale-cloud").update(actif="activating")
        else:
            _svc(e, c).update(actif="activating", depuis=_iso(time.time()))

    # -- ordre -----------------------------------------------------------------------------------------------------
    def action(self, corps):
        """(code HTTP, réponse) selon le contrat v2 § 5.2."""
        if not isinstance(corps, dict):
            return 400, {"erreur": "Corps illisible : JSON {\"cible\", \"sens\"} attendu."}
        cible, sens = corps.get("cible"), corps.get("sens")
        if sens not in ("on", "off", "relancer"):
            return 400, {"erreur": "Sens inconnu : on, off ou relancer."}
        with self.verrou:
            e = etat_variante(self.variante)
            noms = {s["nom"]: s for s in e["services"]}
            if not isinstance(cible, str) or (cible not in SITES_IDS and cible not in noms):
                return 400, {"erreur": "Cible inconnue."}
            if cible in ("terminal", "relais"):
                return 403, {"erreur": f"« {cible} » n'est jamais piloté depuis Monitoring."}
            if cible not in SITES_IDS:
                if noms[cible]["portee"] == "systeme":
                    return 403, {"erreur": f"« {cible} » est un service système : interdit depuis Monitoring."}
                if cible not in SERVICES_RELANCER:
                    return 403, {"erreur": f"« {cible} » se pilote par son site, pas seul."}
                if sens != "relancer":
                    return 403, {"erreur": f"Seul « relancer » est permis sur « {cible} »."}
            self._avancer(e)
            occupe = next((i for i, o in self.ordres.items() if o["cible"] == cible), None)
            if occupe:
                return 409, {"erreur": "Une action est déjà en cours sur cette cible", "id_action": occupe}  # E2
            now = time.time()
            self.compteur += 1
            i = f"a-{datetime.fromtimestamp(now):%Y%m%d-%H%M%S}-{cible}-{self.compteur}"
            avant = None
            if cible in SITES_IDS:
                avant = self.pastilles.get(cible) or _site(e, cible)["pastille"]
            self.ordres[i] = {"cible": cible, "sens": sens, "debut": now, "mode": self.mode, "avant": avant}
            return 202, {"ok": True, "id_action": i, "cible": cible, "sens": sens,
                         "duree_max_s": 60 if cible in SERVICES_RELANCER or cible == "cloud" else 120}


# ================================================================================================ batterie
CAPACITE = 54.4
TROU = 20 * 60
SEUIL_BAS = 3


class Batterie:
    """7 jours de relevés factices toutes les 5 min (epoch, %, Wh, W, etat), finissant au dernier multiple de 5 min.
    Programme (du plus ancien au plus récent) : pleine, décharges à ~6 %/h (3,3 W), charges qui ralentissent vers
    100 %, une batterie vide suivie de 4 h PC éteint, et une charge en cours à la fin."""
    PROGRAMME = [("pleine", 1200), ("decharge", 540, -6.2), ("charge",), ("pleine", 1200),
                 ("decharge", 930, -6.4), ("trou", 240), ("charge",), ("pleine", 1500), ("decharge", 420, -5.8),
                 ("charge",), ("pleine", 1700), ("decharge", 360, -6.1), ("charge",), ("pleine", 840),
                 ("decharge", 425, -6.3), ("charge_en_cours", 70)]

    def __init__(self):
        self._cache = (None, None)

    def releves(self):
        fin = int(time.time() // 300 * 300) + 2
        if self._cache[0] == fin:
            return self._cache[1]
        alea = random.Random(20261201)
        brut = []          # (minutes depuis le début, pct flottant, w, etat) ; None = trou
        m, pct = 0, 100.0
        for ph in self.PROGRAMME:
            genre = ph[0]
            if genre == "trou":
                m += ph[1]
                brut.append(None)
                continue
            if genre in ("charge", "charge_en_cours"):
                limite = ph[1] if genre == "charge_en_cours" else 10 ** 6
                k = 0
                while pct < 100 and k < limite:
                    vitesse = 27.0 if pct < 80 else max(4.0, 27.0 - (pct - 80) * 1.15)   # % / h
                    pct = min(100.0, pct + vitesse / 12)
                    m += 5
                    k += 5
                    brut.append((m, pct, vitesse * CAPACITE / 100 + alea.uniform(-.3, .3), "charge"))
                continue
            for _ in range(ph[1] // 5):
                m += 5
                if genre == "pleine":
                    brut.append((m, 100.0, 0.0, "pleine"))
                else:
                    r = ph[2] * (1 + alea.uniform(-.06, .06))
                    w = -r * CAPACITE / 100
                    if alea.random() < .04:
                        w, r = w * 2.6, r * 2.6           # pic de conso (une compilation, une sauvegarde…)
                    pct = max(1.0, pct + r / 12)
                    brut.append((m, pct, w, "decharge"))
        debut = fin - m * 60
        rel = []
        for x in brut:
            if x is None:
                continue
            mm, p, w, et = x
            rel.append((debut + mm * 60, int(round(p)), round(p * CAPACITE / 100 + alea.uniform(-.05, .05), 2),
                        round(abs(w), 2), et))
        self._cache = (fin, rel)
        return rel

    def dernier(self):
        return self.releves()[-1]

    # -- calculs (mêmes règles que linux/bin/batterie_historique.py et la fenêtre batterie.pyw) -------------------
    @staticmethod
    def pente_pct(pts):
        n = len(pts)
        mx, my = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
        den = sum((p[0] - mx) ** 2 for p in pts)
        return sum((p[0] - mx) * (p[1] - my) for p in pts) / den * 3600 if den else 0.0

    @staticmethod
    def pente_wh(pts):
        n = len(pts)
        mx, my = sum(p[0] for p in pts) / n, sum(p[2] for p in pts) / n
        den = sum((p[0] - mx) ** 2 for p in pts)
        return sum((p[0] - mx) * (p[2] - my) for p in pts) / den * 3600 if den else 0.0

    @staticmethod
    def segment_actuel(rel):
        seg = [rel[-1]]
        for r in reversed(rel[:-1]):
            if r[4] != seg[0][4] or seg[0][0] - r[0] > TROU:
                break
            seg.insert(0, r)
        return seg

    @staticmethod
    def assez(seg):
        return len(seg) >= 3 and seg[-1][0] - seg[0][0] >= 600

    def dernier_segment(self, rel, voulu):
        i = len(rel) - 1
        while i >= 0:
            if rel[i][4] == voulu:
                seg = self.segment_actuel(rel[:i + 1])
                if self.assez(seg):
                    return seg
                i -= len(seg)
            else:
                i -= 1
        return None

    def calcul(self, seg, u0, t0):
        if seg[-1][4] == "charge":
            recent = [p for p in seg if p[0] >= seg[-1][0] - 1800]
            if self.assez(recent):
                seg = recent
        r = self.pente_pct(seg)
        d = {"r": r, "w": self.pente_wh(seg), "seg": seg, "u0": u0, "t0": t0, "t_bas": None, "t_vide": None,
             "t_plein": None}
        if r < -0.05:
            d["t_vide"] = u0 / -r
            if u0 > SEUIL_BAS:
                d["t_bas"] = (u0 - SEUIL_BAS) / -r
        elif r > 0.05:
            d["t_plein"] = (100 - u0) / r
        return d

    @staticmethod
    def points_remarquables(vus, avant):
        ev, prec, bas_signale = [], avant, False
        for r in vus:
            if prec is not None:
                if r[0] - prec[0] > TROU:
                    ev.append((prec[0], prec[1], "trou", f"pas de relevé jusqu'au {_court(r[0])} (PC éteint ou en "
                                                         f"veille) ; {prec[1]} % avant, {r[1]} % après"))
                    bas_signale = False
                a, b = prec[4], r[4]
                if a != b:
                    if b == "charge":
                        c = prec if a == "decharge" and r[0] - prec[0] <= TROU else r
                        ev.append((c[0], c[1], "creux", "branché : début de charge (creux)"))
                    elif b == "pleine" and a == "charge":
                        ev.append((r[0], r[1], "pic", "fin de charge : pleine (pic)"))
                    elif b == "decharge":
                        texte = ("débranché pendant la charge : début de décharge (pic)" if a == "charge"
                                 else "débranché : début de décharge")
                        c = prec if a == "pleine" else r
                        ev.append((c[0], c[1], "decharge", texte))
                    elif b == "pleine":
                        ev.append((r[0], r[1], "pic", "branché, batterie pleine"))
            if r[1] <= SEUIL_BAS and r[4] == "decharge" and not bas_signale:
                ev.append((r[0], r[1], "bas", f"entre 0 et {SEUIL_BAS} % : à brancher tout de suite"))
                bas_signale = True
            if r[1] > SEUIL_BAS + 2:
                bas_signale = False
            prec = r
        return ev

    @staticmethod
    def nom_repere(code, texte):
        if code == "pic":
            return "Charge finie" if texte.startswith("fin") else "Branché, déjà pleine"
        if code == "decharge":
            return "Débranché en charge" if "pendant la charge" in texte else "Débranché"
        return {"creux": "Branché", "bas": f"Sous {SEUIL_BAS} %", "trou": "PC éteint", "retour": "PC rallumé"}.get(
            code, texte)

    def analyse(self, h):
        rel = self.releves()
        der = rel[-1]
        maintenant = der[0]
        vus = [r for r in rel if r[0] >= maintenant - h * 3600] or [der]
        avant = next((r for r in reversed(rel) if r[0] < vus[0][0]), None)
        if avant is not None and vus[0][0] - avant[0] > TROU:
            avant = None
        ev = self.points_remarquables(vus, avant)
        reps = [{"t": t, "pct": p, "code": c, "nom": self.nom_repere(c, x), "texte": x} for t, p, c, x in ev]
        for e in [e for e in reps if e["code"] == "trou"]:
            apres = next((r for r in vus if r[0] > e["t"]), None)
            meme = next((x for x in reps if apres and x["t"] == apres[0]), None)
            if meme:
                meme["nom"] = "PC rallumé · " + meme["nom"].lower()
            elif apres:
                reps.append({"t": apres[0], "pct": apres[1], "code": "retour", "nom": "PC rallumé",
                             "texte": "relevés repris"})
        reps.sort(key=lambda e: e["t"])
        for k, e in enumerate(reps):
            e["lettre"] = _lettre(k)
        # phases : d'un repère au suivant (ou à maintenant)
        bornes = list(reps)
        if not bornes or bornes[0]["t"] > vus[0][0]:
            bornes.insert(0, {"t": vus[0][0], "pct": vus[0][1], "code": "debut", "lettre": ""})
        phases = []
        for k, b in enumerate(bornes):
            fin = bornes[k + 1] if k + 1 < len(bornes) else None
            t1 = fin["t"] if fin else der[0]
            pts = [r for r in vus if b["t"] <= r[0] <= t1]
            if b["code"] == "trou":
                genre = "eteint"
            else:
                sens = [r[4] for r in (pts[1:] or pts)]
                genre = {"creux": "charge", "decharge": "decharge", "pic": "pleine", "bas": "decharge"}.get(b["code"])
                if genre is None:
                    genre = max(("decharge", "charge", "pleine"), key=sens.count) if sens else "pleine"
            r = w = None
            if genre != "eteint" and len(pts) >= 2 and pts[-1][0] > pts[0][0]:
                r, w = round(self.pente_pct(pts), 2), round(self.pente_wh(pts), 2)
            phases.append({"lettre": b["lettre"], "debut": _iso(b["t"]), "fin": _iso(t1), "u0": b["pct"],
                           "u1": fin["pct"] if fin else der[1], "genre": genre, "r": r, "w": w})
        # prévision
        prev = None
        if der[4] == "pleine":
            dech = self.dernier_segment(rel, "decharge")
            if dech:
                d = self.calcul(dech, 100, der[0])
                prev = ("derniere_decharge", d)
        else:
            seg = self.segment_actuel(rel)
            if self.assez(seg):
                prev = ("segment", self.calcul(seg, der[1], der[0]))
        prevision = None
        if prev:
            base, d = prev
            t0 = d["t0"]
            prevision = {"base": base, "r": round(d["r"], 2), "w": round(d["w"], 2), "u0": d["u0"], "t0": _iso(t0),
                         "sur_s": int(d["seg"][-1][0] - d["seg"][0][0]),
                         "t_bas": _iso(t0 + d["t_bas"] * 3600) if d["t_bas"] is not None else None,
                         "t_vide": _iso(t0 + d["t_vide"] * 3600) if d["t_vide"] is not None else None,
                         "t_plein": _iso(t0 + d["t_plein"] * 3600) if d["t_plein"] is not None else None}
        trous = [{"debut": _iso(a[0]), "fin": _iso(b[0])} for a, b in zip(vus, vus[1:]) if b[0] - a[0] > TROU]
        hi = max(vus, key=lambda r: (r[1], -r[0]))
        lo = min(vus, key=lambda r: (r[1], r[0]))
        return {"h": h, "heure": _h(), "seuil_bas": SEUIL_BAS, "capacite_estimee_wh": CAPACITE,
                "maintenant": {"releve": _iso(der[0]), "pct": der[1], "wh": der[2],
                               "w": der[3] if der[4] != "pleine" else 0.0, "etat": der[4]},
                "points": [{"t": _iso(r[0]), "pct": r[1], "wh": r[2], "w": r[3], "etat": r[4]} for r in vus][-2000:],
                "trous": trous,
                "reperes": [{"lettre": e["lettre"], "t": _iso(e["t"]), "pct": e["pct"], "code": e["code"],
                             "nom": e["nom"], "texte": e["texte"]} for e in reps],
                "phases": phases,
                "extremes": {"max": {"t": _iso(hi[0]), "pct": hi[1]}, "min": {"t": _iso(lo[0]), "pct": lo[1]}},
                "prevision": prevision}

    def conso(self, h):
        rel = self.releves()
        der = rel[-1]
        vus = [r for r in rel if r[0] >= der[0] - h * 3600]

        def stats(genre):
            ws = [r[3] for r in vus if r[4] == genre]
            if not ws:
                return {"moyenne": None, "min": None, "max": None, "n": 0}
            return {"moyenne": round(sum(ws) / len(ws), 2), "min": round(min(ws), 2), "max": round(max(ws), 2),
                    "n": len(ws)}
        energie = sum(b[3] * (b[0] - a[0]) / 3600 for a, b in zip(vus, vus[1:])
                      if a[4] == b[4] == "decharge" and b[0] - a[0] <= TROU)
        return {"h": h, "instantane": {"w": der[3] if der[4] != "pleine" else None, "etat": der[4],
                                       "mesure": der[4] in ("charge", "decharge")},
                "points": [{"t": _iso(r[0]), "w": r[3] if r[4] != "pleine" else None, "etat": r[4]} for r in vus],
                "decharge": stats("decharge"), "charge": stats("charge"),
                "energie_sortie_wh": round(energie, 1), "sans_mesure": sum(1 for r in vus if r[4] == "pleine")}


def _court(t):
    return datetime.fromtimestamp(t).strftime("%d/%m %H:%M")


def _lettre(i):
    nom, k = "", i
    while True:
        nom = chr(ord("A") + k % 26) + nom
        k = k // 26 - 1
        if k < 0:
            return nom


BATTERIE = Batterie()


# ================================================================================================ journaux factices
MODELES = {
    "devis": ["GET /api/sante 200 2 ms", "GET / 200 14 ms", "POST /api/devis 201 88 ms", "GET /static/app.js 304 1 ms",
              "GET /api/documents 200 21 ms", "POST /api/connexion 200 35 ms token=«masqué»",
              "WARNING lent : GET /api/compta 1840 ms", "GET /api/compta 200 412 ms", "POST /api/pdf 200 930 ms"],
    "devis-gardien": ["contrôle http://127.0.0.1:8000/api/sante : 200 en 3 ms", "contrôle OK (12 h sans panne)",
                      "sauvegarde quotidienne faite (2,4 Mo)", "contrôle http://127.0.0.1:8000/api/sante : 200 en 4 ms"],
    "site-familial": ["GET / 200 9 ms", "GET /api/messages 200 18 ms", "POST /api/messages 201 25 ms",
                      "GET /photos/ 200 41 ms", "connexion acceptée (membre n° 3)", "Authorization: Bearer «masqué»",
                      "GET /api/sante 200 1 ms"],
    "orbit": ["GET /api/sante 200 1 ms", "GET / 200 6 ms", "GET /assets/index.js 200 3 ms",
              "GET /textures/terrains/dunes2/n3.bin 200 48 ms", "POST /api/mesures 204 2 ms",
              "WARNING mesure lente reçue : 41 ips sur pc-fixe", "GET /api/tableau 200 12 ms",
              "ERROR Traceback (most recent call last): fichier de terrain absent, repli sur le niveau 2"],
    "relais": ["GET /etat 200 (tension_servs.exe)", "GET /v2/etat 200 en 812 ms (monitoring)",
               "GET /v2/batterie?h=24 200", "POST /v2/action 202 relancer orbit (monitoring, pc-fixe)",
               "GET /v2/etat 401 jeton refusé (100.64.0.21)", "Bearer «masqué» refusé"],
    "tailscale-orbit": ["tailscaled: wgengine: Reconfig: configuring router", "magicsock: derp-4 connected",
                        "serve: https://orbit.tailnet-exemple.ts.net -> http://127.0.0.1:8470",
                        "health: ok", "netmap: 9 peers"],
    "tailscale-famille": ["magicsock: derp-4 connected", "serve: https://famille.tailnet-exemple.ts.net -> 8080",
                          "health: ok", "netmap: 9 peers", "WARNING dns: résolveur 100.100.100.100 lent (310 ms)"],
    "tailscale-cloud": ["serve: https://cloud.tailnet-exemple.ts.net -> 8090", "magicsock: derp-4 connected",
                        "health: ok", "serve: /ensemble -> 8092", "netmap: 9 peers"],
    "cloud-ensemble": ["GET /ensemble/ 200 4 ms", "salon ouvert (2 personnes)", "synchro lecture 00:41:12",
                       "GET /ensemble/api/salon 200 2 ms", "WARNING websocket fermé (délai dépassé)"],
    "orbit-gardien": ["passage : orbit répond (200)", "ordre a-20261202-101500-orbit pris : relancer orbit",
                      "pastille orbit : gardien « Monitoring : relance »", "ordre fini en 12 s : ok : Relancé en 12 s",
                      "pastille orbit : normal"],
    "famille-gardien": ["passage : site répond (200)", "passage : site répond (200)",
                        "WARNING site muet (1/3)", "passage : site répond (200)"],
    "cloud-gardien": ["passage : cloud répond (200), tailscale-cloud active",
                      "ordre a-20261202-101800-tailscale-cloud pris : relancer tailscale-cloud",
                      "ordre fini en 4 s : ok : tailscale-cloud relancé en 4 s"],
    "devis-ordres": ["gardien devis (ordres seulement) démarré", "ordre a-20261202-102000-devis-gardien pris",
                     "ordre fini en 3 s : ok : devis-gardien relancé en 3 s"],
}


def journal(service, n, source):
    rnd = random.Random(hash(service) & 0xffff)
    modeles = MODELES[service]
    t = datetime.now()
    lignes = []
    for k in range(min(n, 1200)):
        t -= timedelta(seconds=rnd.randint(4, 95))
        msg = modeles[(k * 7 + rnd.randint(0, len(modeles) - 1)) % len(modeles)]
        if source == "systemd":
            lignes.append(f"{t:%b %d %H:%M:%S} serveur {service}[{3100 + len(service)}]: {msg}")
        else:
            lignes.append(f"{t:%Y-%m-%d %H:%M:%S} {msg}")
    lignes.reverse()
    return lignes


# ================================================================================================ v0.7 (lot 1)
# v0.8 (J9 lot C) : tailscale.appareils[].presence (tension_servs/monitoring_presence.py), données factices ;
# PRESENCE = False : relais d'avant v0.8 (champ absent).
PRESENCE = True
_PRESENCE = {   # nom -> (suivi, depuis il y a s, approx, vu_en_ligne il y a s, passages sur 7 j)
    "atelier": (True, 612000, False, None, 1), "orbit": (True, 612000, False, None, 1),
    "famille": (True, 612000, False, None, 1), "cloud": (True, 90000, False, None, 2),
    "pc-fixe": (True, 2 * 3600 + 600, False, None, 9), "pc-portable": (False, 7200, False, 7200, 5),
}


def avec_presence(e):
    if not PRESENCE or not isinstance(e, dict) or not isinstance(e.get("tailscale"), dict):
        return e
    e = dict(e)
    apps = []
    for a in e["tailscale"].get("appareils") or []:
        x = _PRESENCE.get(a.get("nom")) if isinstance(a, dict) else None
        if x is not None and a.get("en_ligne") is not None:
            suivi, depuis_s, approx, vu_s, n = x
            if suivi != a["en_ligne"]:             # variante qui change l'état : comme le vrai relais, depuis = null
                depuis_s, approx, vu_s = None, False, (None if a["en_ligne"] else 60)
            a = dict(a, presence={"suivi": suivi, "depuis": _h(depuis_s) if depuis_s is not None else None,
                                  "approx": approx, "vu_en_ligne": _h(vu_s) if vu_s is not None else None,
                                  "passages_7j": n, "suivi_depuis": _h(26 * 86400)})
        apps.append(a)
    e["tailscale"] = dict(e["tailscale"], appareils=apps)
    return e


# Sauvegarde du site familial trop vieille si SAUVEGARDE_FAMILLE_VIEILLE (tests de l'alerte) ; données factices.
SAUVEGARDE_FAMILLE_VIEILLE = False


def historique_v07(jours):
    """Mêmes champs que tension_servs/monitoring_historique.py (données factices)."""
    def ev(il_y_a_h, qui, site, cible, quoi, resultat, detail="", duree=None, source="ordres"):
        return {"quand": _h(il_y_a_h * 3600), "qui": qui, "site": site, "cible": cible, "quoi": quoi,
                "resultat": resultat, "detail": detail, "duree_s": duree, "source": source}
    tous = [
        ev(0.02, "louis", "orbit", "orbit", "Relancer Orbit", "en_cours", "pris par le gardien"),
        ev(0.6, "claude", "devis", "devis", "Travaux en cours", "en_cours", "Monitoring v0.7", source="statut"),
        ev(2, "louis", "site", "site", "Éteindre Site familial", "ok", "Éteint (jusqu'au prochain démarrage du PC)", 1),
        ev(2.2, "louis", "site", "site", "Allumer Site familial", "ok", "Allumé", 1),
        ev(9, "gardien", "orbit", "orbit", "Panne détectée", "echec", "site muet depuis 11:42", source="gardien"),
        ev(8.9, "gardien", "orbit", "orbit", "Relance automatique", "en_cours", "orbit", source="gardien"),
        ev(8.8, "gardien", "orbit", "orbit", "Site revenu", "ok", "3 min, relancé, cause panne", source="gardien"),
        ev(20, "claude", "orbit", "tailscale-orbit", "Relancer tailscale-orbit", "ok", "tailscale-orbit relancé en 1 s", 1),
        ev(30, "louis", "cloud", "cloud", "Relancer Cloud (Nextcloud)", "echec", "aucun gardien n'a pris l'ordre", 15),
        ev(52, "claude", "devis", "devis", "Mise en service (relance demandée)", "ok", "V3.52 : essai", source="gardien"),
        ev(70, "gardien", "devis", "devis", "Relance automatique réussie", "ok", "hors ligne 4 min, relancé 1 fois",
           source="gardien"),
        ev(100, "gardien", "cloud", "cloud", "Gardien démarré", "info", source="gardien"),
        ev(400, "gardien", "devis", "devis", "Gardien démarré", "info", source="gardien"),
    ]
    garder = sorted((e for e in tous if e["quand"] >= _h(jours * 86400)), key=lambda e: e["quand"], reverse=True)
    compte = {q: sum(1 for e in garder if e["qui"] == q) for q in ("louis", "claude", "gardien")}
    return {"jours": jours, "heure": _h(), "nb": len(garder), "compte": compte, "evenements": garder}


def sauvegardes_v07():
    """Mêmes champs que tension_servs/monitoring_sauvegardes.py (données factices)."""
    fam_h = 61.5 if SAUVEGARDE_FAMILLE_VIEILLE else 4.8
    el = [
        {"id": "devis", "nom": "Serveur de devis", "derniere": _h(173 * 3600),
         "age_h": 173.0, "controle": _h(25 * 60), "taille_o": 2494464, "nb": 1, "max_h": 2, "etat": "ok",
         "detail": "contrôlée il y a 25 min ; archive refaite à chaque modification"},
        {"id": "site", "nom": "Site familial", "derniere": _h(fam_h * 3600),
         "age_h": fam_h, "controle": None, "taille_o": 1196032, "nb": 9, "max_h": 50,
         "etat": "vieille" if SAUVEGARDE_FAMILLE_VIEILLE else "ok",
         "detail": "plus vieille que 50 h" if SAUVEGARDE_FAMILLE_VIEILLE else "copie de la base (30 gardées)"},
        {"id": "orbit", "nom": "Orbit", "derniere": _h(11.2 * 3600), "age_h": 11.2,
         "controle": None, "taille_o": 448643072, "nb": 2, "max_h": 336, "etat": "ok",
         "detail": "copies N-1 et N-2 à chaque démarrage d'Orbit"},
        {"id": "cloud", "nom": "Cloud (Nextcloud) : base et réglages", "derniere": None,
         "age_h": None, "controle": None, "taille_o": None, "nb": 0, "max_h": None, "etat": "desactivee",
         "detail": "minuteur désactivé (voulu) : copie de la base à la main"},
    ]
    mauvais = [e for e in el if e["etat"] in ("vieille", "absente", "erreur")]
    return {"heure": _h(), "elements": el,
            "resume": {"niveau": "attention" if mauvais else "ok",
                       "texte": (", ".join(e["nom"] for e in mauvais) + " : à regarder") if mauvais else
                       "Sauvegardes à jour"},
            "disque_externe": {"present": False,
                               "detail": "aucun disque externe : les copies sont sur le même SSD que le système"}}


# ================================================================================================ serveur HTTP
class Gestion(BaseHTTPRequestHandler):
    monde = None
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # silencieux (tests, captures)
        pass

    def _json(self, code, obj):
        corps = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def _autorise(self):
        self._noter_signature()
        return self.headers.get("Authorization", "") == f"Bearer {JETON}"

    def _noter_signature(self):
        """Lot P : en-têtes X-Monitoring-* reçus, gardés (100 derniers) dans monde.signatures pour les tests."""
        sig = {k: self.headers.get(k) for k in ("X-Monitoring-Appareil", "X-Monitoring-Version",
                                               "X-Monitoring-Utilisateur")}
        liste = self.monde.__dict__.setdefault("signatures", [])
        liste.append(dict(sig, chemin=self.path, methode=self.command))
        del liste[:-100]

    def _muet(self):
        if self.monde.variante == "muet":
            time.sleep(30)  # le client doit abandonner au bout de son délai (8 s dans l'appli)
            return True
        return False

    def do_GET(self):
        if self._muet():
            return
        if not self._autorise():
            return self._json(401, {"erreur": "Jeton manquant ou invalide."})
        u = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == "/v2/etat":
            return self._json(200, avec_presence(self.monde.etat()))       # v0.8 (J9 lot C)
        if u.path.startswith("/v2/journal/"):
            service = urllib.parse.unquote(u.path[len("/v2/journal/"):])
            try:
                n = int(q.get("n", ["200"])[0])
            except ValueError:
                return self._json(400, {"erreur": "n doit être un nombre entre 1 et 1000."})
            if not 1 <= n <= 1000:
                return self._json(400, {"erreur": "n doit être entre 1 et 1000."})
            if service not in JOURNAUX:
                return self._json(404, {"erreur": f"Journal « {service} » hors de la liste blanche."})
            source = "systemd" if q.get("source", [""])[0] == "systemd" else "fichier"
            lignes = journal(service, n, source)
            return self._json(200, {"service": service, "source": source,
                                    "fichier": JOURNAUX[service] if source == "fichier" else None, "heure": _h(),
                                    "lignes": lignes, "masquees": sum(1 for x in lignes if "«masqué»" in x),   # E9
                                    "tronque": False,   # A8 : limite de 1 Mo seulement
                                    "lignes_coupees": sum(1 for x in lignes if len(x) >= 500)})
        if u.path in ("/v2/batterie", "/v2/conso"):
            try:
                h = int(q.get("h", ["24"])[0])
            except ValueError:
                return self._json(400, {"erreur": "h doit être un nombre d'heures entre 1 et 168."})
            if not 1 <= h <= 168:
                return self._json(400, {"erreur": "h doit être entre 1 et 168."})
            return self._json(200, BATTERIE.analyse(h) if u.path == "/v2/batterie" else BATTERIE.conso(h))
        if u.path == "/v2/incidents":                       # J7 : mêmes champs que tension_servs/monitoring_incidents.py
            try:
                jours = int(q.get("jours", ["7"])[0])
            except ValueError:
                return self._json(400, {"erreur": "jours doit être entre 1 et 90"})
            if not 1 <= jours <= 90:
                return self._json(400, {"erreur": "jours doit être entre 1 et 90"})
            inc = [{"debut": "2026-12-01T22:05", "fin": "2026-12-01T22:09", "duree_min": 4.0, "action": "relancé (1 fois)", "cause": "panne"},
                   {"debut": "2026-11-29T13:44", "fin": "2026-11-29T15:54", "duree_min": 130.0, "action": "remis en marche", "cause": "arret_volontaire"}]
            sites = [{"id": "devis", "nom": "Serveur de devis", "surveille_depuis": "2026-11-02T14:40:09", "minutes_observees": jours * 1440,
                      "minutes_hors_ligne": 4.0, "disponibilite": round(100 * (1 - 4 / (jours * 1440)), 2), "nb": 2, "incidents": inc},
                     {"id": "site", "nom": "Site familial", "surveille_depuis": "2026-12-03T09:37:19", "minutes_observees": 400,
                      "minutes_hors_ligne": 0, "disponibilite": 100.0, "nb": 0, "incidents": []},
                     {"id": "orbit", "nom": "Orbit", "surveille_depuis": "2026-12-03T09:37:19", "minutes_observees": 400,
                      "minutes_hors_ligne": 0, "disponibilite": 100.0, "nb": 0, "incidents": []},
                     {"id": "cloud", "nom": "Cloud (Nextcloud)", "surveille_depuis": None, "minutes_observees": 0,
                      "minutes_hors_ligne": 0, "disponibilite": None, "nb": 0, "incidents": []}]
            return self._json(200, {"jours": jours, "heure": _h(), "sites": sites})
        if u.path == "/v2/historique":                     # v0.7 lot 1 : tension_servs/monitoring_historique.py
            try:
                jours = int(q.get("jours", ["7"])[0])
            except ValueError:
                return self._json(400, {"erreur": "jours doit être entre 1 et 90"})
            if not 1 <= jours <= 90:
                return self._json(400, {"erreur": "jours doit être entre 1 et 90"})
            return self._json(200, historique_v07(jours))
        if u.path == "/v2/sauvegardes":                    # v0.7 lot 1 : tension_servs/monitoring_sauvegardes.py
            return self._json(200, sauvegardes_v07())
        if u.path in ("/v2/securite", "/v2/majsys", "/v2/disque"):   # v0.8 (J9 lot A) : faux_systeme_v08.py
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_systeme_v08
            return self._json(200, faux_systeme_v08.repondre(u.path))
        if u.path in ("/v2/processus", "/v2/reseau"):      # v0.8 (J9 lot B) : données factices (faux_ressources.py)
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_ressources
            if u.path == "/v2/processus":
                return self._json(200, faux_ressources.processus())
            h = q.get("h", ["6"])[0]
            if not h.isdigit() or not 1 <= int(h) <= 24:
                return self._json(400, {"erreur": "h doit être entre 1 et 24 (heures)"})
            return self._json(200, faux_ressources.reseau(int(h)))
        if u.path == "/v2/agents":                         # v0.9.2 (J10 lot K) : faux_agents.py
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_agents
            return self._json(200, faux_agents.reponse())
        if u.path == "/v2/supervision":                    # v0.9 (J10 lot F) : faux_supervision.py
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_supervision
            return self._json(*faux_supervision.reponse())
        if u.path == "/v2/programmation":                  # v0.9 (J10 lot E) : faux_actions_v09.py
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_actions_v09
            return self._json(200, faux_actions_v09.PROG.liste())
        if u.path in ("/v2/latence", "/v2/certificats"):   # v0.9 (J10 lot D) : données factices (faux_latence.py)
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_latence
            if u.path == "/v2/certificats":
                return self._json(200, faux_latence.certificats())
            h = q.get("h", ["24"])[0]
            if not h.isdigit() or not 1 <= int(h) <= 168:
                return self._json(400, {"erreur": "h doit être entre 1 et 168 (heures)"})
            return self._json(200, faux_latence.latence(int(h)))
        if u.path == "/v2/vitesse":                        # v0.7 lot 1 : 0 = aller-retour JSON, sinon N Ko de zéros
            try:
                ko = int(q.get("ko", ["0"])[0] or 0)
            except ValueError:
                ko = -1
            if not 0 <= ko <= 8192:
                return self._json(400, {"erreur": "ko doit être entre 0 et 8192"})
            if ko == 0:
                return self._json(200, {"ok": True, "heure": _h()})
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(ko * 1024))
            self.end_headers()
            self.wfile.write(bytes(ko * 1024))
            return None
        return self._json(404, {"erreur": "Route inconnue."})

    def do_POST(self):
        longueur = int(self.headers.get("Content-Length") or 0)
        brut = self.rfile.read(longueur) if longueur else b""
        if self.path.startswith("/_variante/"):
            nom = self.path.rsplit("/", 1)[-1]
            if nom in VARIANTES:
                self.monde.variante = nom
                return self._json(200, {"ok": True, "variante": nom})
            return self._json(400, {"erreur": "Variante inconnue."})
        if self.path.startswith("/_actions/"):
            nom = self.path.rsplit("/", 1)[-1]
            if nom in MODES_ACTIONS:
                self.monde.mode = nom
                return self._json(200, {"ok": True, "mode": nom})
            return self._json(400, {"erreur": "Mode inconnu."})
        if self.path == "/_reinitialiser":
            self.monde.reinitialiser()
            return self._json(200, {"ok": True})
        if self.path.startswith("/_systeme/"):              # v0.8 (J9 lot A) : ok | alerte | non_installe
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_systeme_v08
            ok = faux_systeme_v08.changer_mode(self.path.rsplit("/", 1)[-1])
            return self._json(200 if ok else 400, {"ok": ok})
        if self.path.startswith("/_programmation/"):        # v0.9 (J10 lot E) : vide | exemples
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_actions_v09
            ok = faux_actions_v09.changer(self.path.rsplit("/", 1)[-1])
            return self._json(200 if ok else 400, {"ok": ok})
        if self.path.startswith("/_supervision/"):          # v0.9 (J10 lot F) : normal | relance | suspendu | ancien
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_supervision
            ok = faux_supervision.changer(self.path.rsplit("/", 1)[-1])
            return self._json(200 if ok else 400, {"ok": ok})
        if self.path.startswith("/_certificats/"):          # v0.9 (J10 lot D) : ok | alerte
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_latence
            ok = faux_latence.changer_mode(self.path.rsplit("/", 1)[-1])
            return self._json(200 if ok else 400, {"ok": ok})
        if self.path.startswith("/_note/"):                 # bloc-notes (18/12/2026) : normal | ecriture | trop
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_notes
            ok = faux_notes.changer(self.path.rsplit("/", 1)[-1])
            return self._json(200 if ok else 400, {"ok": ok})
        if self._muet():
            return
        if not self._autorise():
            return self._json(401, {"erreur": "Jeton manquant ou invalide."})
        if self.path.split("?")[0] == "/v2/note":            # bloc-notes (18/12/2026) : faux_notes.py
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_notes
            return self._json(*faux_notes.post(brut, longueur, self.headers.get("X-Monitoring-Appareil")))
        if self.path.split("?")[0] in ("/v2/rapide", "/v2/programmation"):   # v0.9 (J10 lot E)
            if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
                sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import faux_actions_v09
            return self._json(*faux_actions_v09.post(self.path.split("?")[0], brut, self.monde))
        if self.path.split("?")[0] == "/v2/action":
            if longueur > 1000:
                return self._json(400, {"erreur": "Corps trop long (1000 octets au plus)."})
            try:
                corps = json.loads(brut.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                return self._json(400, {"erreur": "Corps illisible : JSON attendu."})
            code, rep = self.monde.action(corps)
            return self._json(code, rep)
        return self._json(404, {"erreur": "Route inconnue."})


def demarrer(port=8497, variante="ok", hote="127.0.0.1", duree=DUREE_ACTION_S):
    """Démarre le faux relais dans un fil d'exécution (tests, captures). Renvoie le serveur (server.shutdown()).
    serveur.monde : ordres simulés ; serveur.variante["nom"] reste disponible (compatibilité J1)."""
    monde = Monde(variante, duree)
    classe = type("GestionLocale", (Gestion,), {"monde": monde})
    serveur = ThreadingHTTPServer((hote, port), classe)
    serveur.daemon_threads = True
    serveur.monde = monde
    serveur.variante = _VarianteDict(monde)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur


class _VarianteDict(dict):
    """serveur.variante["nom"] = "panne" (tests J1) -> monde.variante."""

    def __init__(self, monde):
        super().__init__()
        self.monde = monde

    def __getitem__(self, k):
        return self.monde.variante

    def __setitem__(self, k, v):
        self.monde.variante = v


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--port", type=int, default=8497)
    p.add_argument("--variante", choices=VARIANTES, default="ok")
    p.add_argument("--duree", type=float, default=DUREE_ACTION_S, help="durée d'un ordre simulé (s)")
    a = p.parse_args()
    serveur = demarrer(a.port, a.variante, duree=a.duree)
    print(f"Faux relais v2 sur http://127.0.0.1:{a.port} (variante {a.variante}, ordres en {a.duree:g} s)", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        serveur.shutdown()
        sys.exit(0)


if __name__ == "__main__":
    main()
