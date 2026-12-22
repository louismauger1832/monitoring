"""Faux relais, v0.9 (J10 lot E) : POST /v2/rapide et GET / POST /v2/programmation, données FACTICES.

- /v2/rapide : même validation que le vrai relais (monitoring_rapides.valider) ; sites_vert / relancer_gardiens ->
  202 puis, 1 s plus tard, une ligne dans dernieres_actions du faux /v2/etat (monde.finies) ; mesurer -> 200 (409 si
  moins de 10 s depuis la précédente). Rien n'est exécuté.
- /v2/programmation : le VRAI module monitoring_programmation (validation, 20 tâches) en mémoire seulement, avec 4
  tâches d'exemple ; aucun ordre déposé (le fil d'exécution n'est pas lancé).
Route d'essai sans jeton : POST /_programmation/vide | exemples.
"""
import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.expanduser("~/Projet/tension_servs"))
sys.dont_write_bytecode = True
import monitoring_programmation as MP  # noqa: E402
import monitoring_rapides as MR  # noqa: E402

PROG = MP.Programmation(None)
_derniere_mesure = {"t": 0.0}
MESSAGES = {"sites_vert": "1 pastille(s) remise(s) au vert (avant : devis orange)",
            "relancer_gardiens": "5/5 gardiens relancés et actifs"}


def exemples():
    """4 tâches d'exemple (dont une passée réussie et une en pause)."""
    PROG.taches.clear()
    hier = datetime.now() - timedelta(days=1)
    avant = hier - timedelta(days=1)
    for d in ({"cible": "orbit", "sens": "off", "heure": "23:30", "repetition": "chaque_jour"},
              {"cible": "orbit", "sens": "on", "heure": "07:00", "repetition": "chaque_jour"},
              {"cible": "devis", "sens": "relancer", "heure": "04:15", "repetition": "une_fois",
               "date": (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")},
              {"cible": "cloud", "sens": "relancer", "heure": "03:00", "repetition": "chaque_jour"}):
        PROG.modifier(json.dumps(dict(d, op="ajouter")).encode(), avant)
    t = PROG.taches
    t[0]["derniere"] = {"prevue": hier.strftime("%Y-%m-%dT23:30:00"), "quand": hier.strftime("%Y-%m-%dT23:30:12"),
                        "id_action": None, "ok": True, "message": "Éteint", "resultat": "ok"}
    t[1]["derniere"] = {"prevue": datetime.now().strftime("%Y-%m-%dT07:00:00"),
                        "quand": datetime.now().strftime("%Y-%m-%dT07:00:05"), "id_action": None, "ok": True,
                        "message": "Allumé, répond en local", "resultat": "ok"}
    t[3]["actif"] = False


exemples()


def _finir_plus_tard(monde, action, id_action):
    def fin():
        time.sleep(1.0)
        maintenant = datetime.now().isoformat(timespec="seconds")
        with monde.verrou:
            monde.finies.insert(0, {"id_action": id_action, "cible": MR.CIBLE[action], "sens": MR.SENS[action],
                                    "ok": True, "message": MESSAGES[action], "debut": maintenant, "fin": maintenant,
                                    "duree_s": 1})
            del monde.finies[10:]
    threading.Thread(target=fin, daemon=True).start()


def post(chemin, brut, monde):
    """(code, réponse) pour POST /v2/rapide et /v2/programmation."""
    if len(brut) > 1000:
        return 400, {"erreur": "Demande trop longue (1000 octets au plus)"}
    if chemin == "/v2/programmation":
        code, rep = PROG.modifier(brut)
        return code, rep
    code, action, erreur = MR.valider(brut)
    if code:
        return code, {"erreur": erreur}
    if action == "mesurer":
        t = time.monotonic()
        if _derniere_mesure["t"] and t - _derniere_mesure["t"] < MR.MESURE_ECART_S:
            return 409, {"erreur": f"Mesure déjà demandée il y a {int(t - _derniere_mesure['t'])} s"}
        _derniere_mesure["t"] = t
        return 200, {"ok": True, "action": "mesurer", "vides": ["etat"], "heure": datetime.now().isoformat()}
    id_action = f"a-{datetime.now():%Y%m%d-%H%M%S}-{MR.CIBLE[action]}"
    _finir_plus_tard(monde, action, id_action)
    return 202, {"ok": True, "id_action": id_action, "action": action, "cible": MR.CIBLE[action],
                 "sens": MR.SENS[action], "duree_max_s": 60}


def changer(mode):
    if mode == "vide":
        PROG.taches.clear()
        return True
    if mode == "exemples":
        exemples()
        return True
    return False
