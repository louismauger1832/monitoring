"""Faux /v2/agents (v0.9.2, J10 lot K) : 14 agents réalistes sur 2 sessions, au format de
tension_servs/monitoring_agents.py (heures relatives à maintenant : les états restent crédibles)."""
import time
from datetime import datetime

S1, S2 = "c38f63cc", "5d57b11d"


def _iso(t):
    return None if t is None else datetime.fromtimestamp(t).strftime("%Y-%m-%dT%H:%M:%S")


ACTIONS = [("Bash", "Lancer les tests du lot"), ("Read", "Lit fenetre.py"), ("Edit", "Modifie agents.py"),
           ("Bash", "Contrôle 3.9 et taille des modules"), ("Read", "Lit contrat_api.md"),
           ("Write", "Écrit test_J10_lotK.py"), ("Bash", "Captures sombre et clair"), ("Grep", "Cherche dans les fichiers"),
           ("Skill", "relais-banc-essai"), ("Bash", "Relancer le relais d'essai 8496"), ("Edit", "Modifie NOTES.md"),
           ("Read", "Lit avancement.json")]

# (id, session, parent, description, type, état, début (min avant), durée (min), actions, lot)
AGENTS = [
    ("af27961a", S1, S1, "Onglet Monitoring : toile des agents", "general-purpose", "en_cours", 32, None, 41, "J10 lot K"),
    ("a044ac34", S1, S1, "Mise à jour : fermeture et fenêtre tkinter", "general-purpose", "en_cours", 58, None, 63, "J10 lot I"),
    ("a3d64813", S1, S1, "Intégrer le dodécaèdre 3D au fond", "general-purpose", "en_cours", 12, None, 18, "J10 lot L"),
    ("a7c0e911", S1, "a044ac34", "Chercher la cause du blocage de MiseAJour.exe", "Explore", "en_cours", 6, None, 9, None),
    ("a8414501", S1, S1, "Animations plus rapides et planches 3D", "general-purpose", "fini", 210, 48, 52, "J10 lot J"),
    ("a23b85f7", S1, S1, "Fond animé visible et lueur sans clignotement", "general-purpose", "fini", 400, 96, 102, "J10"),
    ("a3698b13", S1, S1, "Relecture générale J10", "relecteur", "fini", 150, 22, 31, "J10"),
    ("a0b86934", S1, S1, "Correcteur de la supervision", "correcteur", "attente", 140, None, 95, "J10 lot F"),
    ("ab6ed8c0", S1, S1, "Relecture du lot F, déjà en production", "relecteur", "limite", 260, 14, 22, "J10 lot F"),
    ("a29fb423", S1, S1, "Relecture du script batterie root", "relecteur", "fini", 600, 6, 12, None),
    ("a55fc22e", S2, S2, "Limite de charge TLP à 60 %", "linux-debian", "fini", 900, 3, 7, None),
    ("abad31b4", S2, S2, "Minuteur de charge batterie 80-90 %", "general-purpose", "echec", 980, 31, 21, None),
    ("a696c4bf", S2, S2, "Chercher une vue en graphe des agents", "claude-code-guide", "fini", 1020, 2, 4, None),
    ("a41a982d", S2, S2, "Testeur Monitoring : 2e passe v0.7", "testeur-monitoring", "fini", 1800, 74, 140, None),
]
MESSAGES = [(S1, "a0b86934", "Corrections du relecteur à appliquer", 100), (S1, "a044ac34", "Fenêtre à garder plus petite", 20),
            (S1, "af27961a", "Onglet renommé « Monitoring »", 8), ("a044ac34", "a7c0e911", "Regarde les verrous de fichiers", 5),
            (S2, "abad31b4", "Reprends avec le minuteur root", 970)]
LOTS = [("J10 lot F", "J10 lot F · Relais superviseur des gardiens", "en service"),
        ("J10 lot I", "J10 lot I · Mise à jour : fermeture fiable de Monitoring.exe", "en cours"),
        ("J10 lot J", "J10 lot J · Animations ~25 % plus rapides + planches 3D", "fini"),
        ("J10 lot K", "J10 lot K · Onglet « Monitoring » : vue en toile des agents", "en cours"),
        ("J10 lot L", "J10 lot L · Dodécaèdre 3D dans le fond", "en cours")]


def reponse(maintenant=None):
    m = maintenant or time.time()
    agents, liens = [], []
    for k, (aid, s, parent, desc, typ, etat, debut_min, duree_min, nb, lot) in enumerate(AGENTS):
        debut = m - debut_min * 60
        fin = debut + duree_min * 60 if duree_min is not None else None
        duree = int((fin or m) - debut) if etat != "attente" else int(debut_min * 60 - 1800)
        actions = []
        for i in range(min(8, nb)):
            o, t = ACTIONS[(k * 3 + i) % len(ACTIONS)]
            actions.append({"outil": o, "texte": t, "quand": _iso((fin or m) - i * 47 - 20)})
        recus = [{"de": de, "resume": r, "quand": _iso(m - mn * 60)} for de, vers, r, mn in MESSAGES if vers == aid]
        agents.append({"id": aid, "session": s, "parent": parent, "description": desc, "type": typ, "etat": etat,
                       "debut": _iso(debut), "fin": _iso(fin), "duree_s": duree, "nb_actions": nb,
                       "actions_approx": False, "actions": actions, "arriere_plan": True,
                       "rapport": _iso(fin) if etat == "fini" else None, "lot": lot, "messages": recus})
        liens.append({"de": parent, "vers": aid, "genre": "lancement", "resume": None, "quand": _iso(debut)})
    for de, vers, r, mn in MESSAGES:
        liens.append({"de": de, "vers": vers, "genre": "message", "resume": r, "quand": _iso(m - mn * 60)})
    return {"disponible": True, "message": "", "heure": _iso(m), "fenetre_h": 48,
            "sessions": [{"id": S1, "projet": "Projet", "debut": _iso(m - 30 * 3600), "derniere_activite": _iso(m - 4),
                          "active": True, "nb_agents": 10},
                         {"id": S2, "projet": "Projet linux", "debut": _iso(m - 26 * 3600),
                          "derniere_activite": _iso(m - 880 * 60), "active": False, "nb_agents": 4}],
            "agents": agents, "liens": liens,
            "lots": [{"id": i, "jalon": "J10", "nom": n, "etat": e} for i, n, e in LOTS],
            "jalons": [{"id": "J9", "nom": "J9 · v0.8 : sécurité SSH, mises à jour…", "etat": "fini (à construire)"},
                       {"id": "J10", "nom": "J10 · v0.9 : temps de réponse, certificats…", "etat": "fini (à construire)"}]}
