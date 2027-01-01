"""Faux relais du jalon J23 (lot A) : GET /v3/claude avec « lancee » / « epinglee », POST /v3/claude/lancer |
arreter | epingler, GET /v3/systeme avec « a_verifier » et l'action root « verifier », POST /v3/systeme/verifier.

Formes et codes : ceux du départ J23 (jalons/J23_lancer_claude/depart.md, lot S) :
  lancee : null | {"ou": "serveur", "tmux": "<nom>", "mort": bool} | {"ou": "ailleurs"} ; epinglee : bool
  POST /v3/claude/lancer {"sessions": [uuid…] (1..10)} -> 200 {"resultats": [{"session", "etat":
       "lancee|deja_lancee|echec", "raison"?}]} ; 400 liste vide / uuid invalide ; inconnue -> échec « inconnue »
  POST /v3/claude/arreter {"session", "confirme": true} -> 200 / 400 / 404 (pas lancée par le serveur) / 409 (ailleurs)
  POST /v3/claude/epingler {"session", "epinglee": bool} -> 200
  POST /v3/systeme/verifier {"confirme": true} -> 202 / 400 / 409 / 503 (mêmes codes que maj)
Aucun réseau : c'est un « faire_ » du client commun (requetes.Acces). Données FICTIVES. Mode « ancien relais »
(ancien=True) : aucun des nouveaux champs, routes en 404.
"""
import json
import re
import threading
import time

RE_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
PREFIXE = "monitoring-serveur-claude-"


def uuid(i):
    return f"5f0c1e2a-{i:04d}-4c3b-9a01-{i:012d}"


def tok(total):
    return {"entree": 1, "sortie": 2, "cache_lecture": max(0, total - 3), "cache_creation": 0, "total": total,
            "exact": True, "messages": 3}


def disc(i, titre, vivante=False, lancee=None, epinglee=False, jours=0):
    d = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 86400 * jours - 600 * i))
    x = {"id": f"d{i:07d}", "session": uuid(i), "titre": titre, "vivante": vivante,
         "etat": "au_travail" if vivante else "fermee", "debut": d, "derniere_activite": d, "dossier": "~/Projet",
         "source_titre": "nom donné", "tokens": tok(120000 + 1000 * i), "agents": [], "processus": [],
         "cpu": 1.5 if vivante else 0, "ram_mo": 310.0 if vivante else 0, "lancee": lancee, "epinglee": epinglee}
    if vivante:
        x["processus"] = [{"pid": 4000 + i, "ppid": 1, "nom": "2.1.355-8943e0b", "nom_lisible": "Claude Code 2.1.355",
                           "principal": True, "cpu": 1.5, "ram_mo": 310.0, "duree_s": 3600}]
    return x


def serveur(i, mort=False):
    return {"ou": "serveur", "tmux": PREFIXE + uuid(i)[:8], "mort": mort}


def reponse_claude():
    """Discussions FICTIVES : 1 lancée sur le serveur (épinglée), 1 ouverte ailleurs, 1 lancée mais claude sorti en
    erreur, des fermées (une épinglée), un titre très long."""
    m = [disc(1, "claude serveur", vivante=True, lancee=serveur(1), epinglee=True),
         disc(2, "monitoring 3.3 : onglet Claude", vivante=True, lancee={"ou": "ailleurs"}),
         disc(3, "Orbit : relief de Mars", lancee=serveur(3, mort=True)),
         disc(4, "cartable : version installée", epinglee=True, jours=1),
         disc(5, "Cloud : page des journaux plus aérée " + "avec un titre beaucoup trop long pour la colonne " * 3,
              jours=2),
         disc(6, "Site familial : rubrique recettes", jours=3)]
    o = [disc(7, "Orbit : thème Pulsar", jours=4), disc(8, "Orbit : captures e2e", jours=9)]
    return {"disponible": True, "message": "", "heure": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "lancer": {"permis": True, "raison": None}, "epinglees_max": 20,
            "supprimer": {"permis": True, "raison": None},
            "totaux": {"jour": dict(tok(2_400_000), depuis=time.strftime("%Y-%m-%dT00:00:00")),
                       "semaine": dict(tok(31_000_000), depuis="2026-12-29T09:00:00")},
            "projets": [{"nom": "monitoring", "vivantes": 2, "tokens": tok(900000), "discussions": m},
                        {"nom": "Orbit", "vivantes": 0, "tokens": tok(300000), "discussions": o}],
            "autres_processus": [], "lecture": {"partiel": False}, "reprise": None}


def sans_champs_j23(rep):
    rep.pop("lancer", None)
    rep.pop("epinglees_max", None)
    rep.pop("supprimer", None)
    for p in rep.get("projets") or []:
        for d in p.get("discussions") or []:
            d.pop("lancee", None)
            d.pop("epinglee", None)
    return rep


class FauxClaude:
    """État vivant d'un faux relais /v3/claude : les POST le changent, comme le vrai (R1 : jamais deux fois)."""

    def __init__(self, ancien=False, latence_s=0.0):
        self.ancien = ancien
        self.latence_s = latence_s
        self.rep = reponse_claude()
        self.posts = []
        self.code_force = None             # code imposé aux POST (panne, 500…)
        self.verrou = threading.Lock()
        self.suppr_ancien = False          # 3.4 : relais J23 sans les routes de suppression (404)
        self.corbeille = [{"session": uuid(90), "projet": "Orbit", "titre": "Orbit : ancien essai de relief",
                           "supprimee_le": "2026-12-31T10:00:00", "_d": disc(90, "Orbit : ancien essai de relief",
                                                                           jours=5), "_p": 1}]

    def _disc(self, session):
        for p in self.rep["projets"]:
            for d in p["discussions"]:
                if d.get("session") == session:
                    return d
        return None

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        if self.latence_s:
            time.sleep(self.latence_s)
        with self.verrou:
            if methode == "GET" and chemin == "/v3/claude":
                r = json.loads(json.dumps(self.rep))
                r["heure"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                if self.suppr_ancien:
                    r.pop("supprimer", None)
                return 200, (sans_champs_j23(r) if self.ancien else r), 50
            if methode == "GET" and chemin == "/v3/claude/corbeille":
                if self.ancien or self.suppr_ancien:
                    return 404, {"erreur": "Route inconnue"}, 5
                return 200, {"discussions": [{k: v for k, v in x.items() if not k.startswith("_")}
                                             for x in self.corbeille]}, 5
            if methode == "POST" and chemin.startswith("/v3/claude/"):
                self.posts.append((chemin, json.loads(json.dumps(corps))))
                if self.ancien:
                    return 404, {"erreur": "Route inconnue"}, 5
                if self.suppr_ancien and chemin in ("/v3/claude/supprimer", "/v3/claude/restaurer"):
                    return 404, {"erreur": "Route inconnue"}, 5
                if self.code_force is not None:
                    return self.code_force, {"erreur": f"refus {self.code_force} (essai)"}, 5
                return self._post(chemin[len("/v3/claude/"):], corps or {})
        return 404, {"erreur": "Route inconnue"}, 0

    def _post(self, action, c):
        if action == "lancer":
            s = c.get("sessions")
            if not isinstance(s, list) or not 1 <= len(s) <= 10 or not all(isinstance(x, str) and RE_UUID.match(x)
                                                                           for x in s):
                return 400, {"erreur": "liste de sessions vide ou invalide"}, 5
            res = []
            for x in dict.fromkeys(s):
                d = self._disc(x)
                if d is None:
                    res.append({"session": x, "etat": "echec", "raison": "inconnue"})
                elif d.get("lancee") is not None:
                    res.append({"session": x, "etat": "deja_lancee"})
                elif d["titre"].startswith("Site familial"):
                    res.append({"session": x, "etat": "echec", "raison": "journal .jsonl introuvable"})
                else:
                    d["lancee"] = {"ou": "serveur", "tmux": PREFIXE + x[:8], "mort": False}
                    res.append({"session": x, "etat": "lancee"})
            return 200, {"resultats": res}, 5
        if action == "arreter":
            x = c.get("session")
            if not isinstance(x, str) or not RE_UUID.match(x) or c.get("confirme") is not True:
                return 400, {"erreur": "session invalide ou confirmation absente"}, 5
            d = self._disc(x)
            if d is None or d.get("lancee") is None:
                return 404, {"erreur": "discussion pas lancée par le serveur"}, 5
            if d["lancee"].get("ou") != "serveur":
                return 409, {"erreur": "discussion ouverte ailleurs : pas arrêtable d'ici"}, 5
            d["lancee"] = None
            return 200, {"ok": True}, 5
        if action == "supprimer":
            x = c.get("session")
            if not isinstance(x, str) or not RE_UUID.match(x) or c.get("confirme") is not True:
                return 400, {"erreur": "session invalide ou confirmation absente"}, 5
            for ip, p in enumerate(self.rep["projets"]):
                for d in p["discussions"]:
                    if d.get("session") == x:
                        if d.get("vivante") or d.get("lancee") is not None:
                            return 409, {"erreur": "discussion vivante ou lancée : l'arrêter d'abord"}, 5
                        p["discussions"].remove(d)
                        self.corbeille.append({"session": x, "projet": p["nom"], "titre": d["titre"],
                                               "supprimee_le": time.strftime("%Y-%m-%dT%H:%M:%S"), "_d": d, "_p": ip})
                        return 200, {"ok": True}, 5
            return 404, {"erreur": "discussion inconnue"}, 5
        if action == "restaurer":
            x = c.get("session")
            for e in self.corbeille:
                if e["session"] == x:
                    if self._disc(x) is not None:
                        return 409, {"erreur": "déjà présente"}, 5
                    self.corbeille.remove(e)
                    self.rep["projets"][e["_p"]]["discussions"].append(e["_d"])
                    return 200, {"ok": True}, 5
            return 409, {"erreur": "pas dans la corbeille"}, 5
        if action == "epingler":
            x = c.get("session")
            if not isinstance(x, str) or not RE_UUID.match(x) or not isinstance(c.get("epinglee"), bool):
                return 400, {"erreur": "demande invalide"}, 5
            d = self._disc(x)
            if d is None:
                return 404, {"erreur": "discussion inconnue"}, 5
            d["epinglee"] = c["epinglee"]
            return 200, {"session": x, "epinglee": c["epinglee"]}, 5
        return 404, {"erreur": "Route inconnue"}, 5


# ------------------------------------------------------------------ Système
def bloc_verif(en_cours=False, fin="2026-12-30T08:00:00", code=0, etape="fini"):
    return {"en_cours": en_cours, "debut": "2026-12-30T07:59:00" if not en_cours else time.strftime("%Y-%m-%dT%H:%M:%S"),
            "fin": None if en_cours else fin, "code": None if en_cours else code,
            "etape": "apt-get update" if en_cours else etape}


def actions_root(verifier=True, en_cours=False, verif_en_cours=False, verif=None):
    """« actions_root » au format du relais du lot S (work/j23/tension_servs/monitoring_v4_systeme.py, etat()) :
    « verifier » ({en_cours, debut, fin, code, etape} | null), « verifier_en_cours », « occupe », actions.verifier ;
    verifier=False : programme / relais d'avant J23 (aucun de ces champs)."""
    occupe = en_cours or verif_en_cours
    a = {"installe": True, "conforme": True, "message": "installé, conforme à la copie relue",
         "maj_en_cours": en_cours, "arret_en_attente": False, "verifier_en_cours": verif_en_cours,
         "verifier": verif if verif is not None else bloc_verif(verif_en_cours), "occupe": occupe,
         "maj": {"en_cours": False, "debut": "2027-01-01T18:00:00", "fin": "2027-01-01T18:03:00", "code": 0,
                 "etape": "fini", "redemarrage_requis": False},
         "dernier_journal": ["Lecture des listes de paquets…", "0 mis à jour, 0 nouvellement installés."],
         "actions": {}}
    occ = ("mise à jour en cours : attendre sa fin" if en_cours else "vérification en cours : attendre sa fin") \
        if occupe else None
    for x in ("maj", "verifier", "redemarrer", "eteindre"):
        a["actions"][x] = {"permis": not occupe, "raison": occ}
    if not verifier:
        for k in ("verifier_en_cours", "verifier", "occupe"):
            a.pop(k)
        a["actions"].pop("verifier")
    return a


def majsys(nb=0, age_h=50.0, a_verifier="auto"):
    m = {"nb": nb, "nb_securite": 0, "paquets": [{"nom": f"paquet{i}", "version": "2.0", "depuis": "1.0",
                                                   "securite": False} for i in range(nb)],
         "redemarrage": {"requis": False}, "derniere_maj": "2026-12-30T14:44:58",
         "verifie": time.strftime("%Y-%m-%dT%H:%M:%S"),
         "listes": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 3600 * age_h))
         if age_h is not None else None, "listes_age_h": age_h,
         "resume": {"niveau": "ok", "texte": "système à jour" if not nb else f"{nb} mises à jour"}}
    if a_verifier == "auto":
        m["a_verifier"] = age_h is None or age_h > 36
    elif a_verifier is not None:
        m["a_verifier"] = a_verifier
    return m


class FauxSysteme:
    """GET /v3/systeme (parties fictives) et POST /v3/systeme/<action> ; « verifier » rafraîchit les listes."""

    def __init__(self, nb=0, age_h=50.0, verifier=True, a_verifier="auto", code_verifier=202):
        from test_tailscale_systeme import rep_systeme
        self._base = rep_systeme
        self.m = majsys(nb, age_h, a_verifier)
        self.a_verifier = a_verifier
        self.ar = actions_root(verifier)
        self.code_verifier = code_verifier
        self.apres_verifier_nb = 3           # paquets trouvés par la vérification (cas réel de Louis : « 0 » faux)
        self.lectures_en_cours = 1           # lectures de /v3/systeme qui voient la vérification « en cours »
        self.reste_en_cours = None
        self.code_fin_verif = 0
        self.posts = []
        self.verrou = threading.Lock()
        self.suppr_ancien = False          # 3.4 : relais J23 sans les routes de suppression (404)
        self.corbeille = [{"session": uuid(90), "projet": "Orbit", "titre": "Orbit : ancien essai de relief",
                           "supprimee_le": "2026-12-31T10:00:00", "_d": disc(90, "Orbit : ancien essai de relief",
                                                                           jours=5), "_p": 1}]

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        with self.verrou:
            if methode == "POST" and chemin.startswith("/v3/systeme/"):
                self.posts.append((chemin, corps))
                if not (isinstance(corps, dict) and corps.get("confirme") is True):
                    return 400, {"erreur": "confirmation absente"}, 5
                if chemin.endswith("/verifier"):
                    if self.code_verifier != 202:
                        return self.code_verifier, {"erreur": f"refus {self.code_verifier} (essai)"}, 5
                    # comme le vrai : la date des listes change dès le DÉBUT d'apt-get update, le nombre ne change
                    # qu'à la fin ; la vérification finit après `lectures_en_cours` lectures de /v3/systeme
                    self.m = dict(self.m, listes_age_h=0.0, a_verifier=False)
                    self.ar = actions_root(verif_en_cours=True)
                    self.reste_en_cours = self.lectures_en_cours
                    return 202, {"ok": True}, 5
                return 202, {"ok": True}, 5
            if chemin == "/v3/systeme":
                if self.reste_en_cours is not None:
                    if self.reste_en_cours <= 0:
                        self.m = majsys(self.apres_verifier_nb, 0.0, self.a_verifier)
                        self.ar = actions_root(verif=bloc_verif(fin=time.strftime("%Y-%m-%dT%H:%M:%S"),
                                                                code=self.code_fin_verif,
                                                                etape="fini" if not self.code_fin_verif else
                                                                "apt-get update en erreur"))
                        self.reste_en_cours = None
                    else:
                        self.reste_en_cours -= 1
                r = self._base()
                r["majsys"] = json.loads(json.dumps(self.m))
                if self.ar is not None:
                    r["actions_root"] = json.loads(json.dumps(self.ar))
                if "a_verifier" in self.m:
                    r["a_verifier"] = self.m["a_verifier"]
                return 200, r, 50
        return 404, {"erreur": "Route inconnue"}, 0
