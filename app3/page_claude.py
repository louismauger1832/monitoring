"""Onglet Claude de Monitoring 3.0 (J3 lot P, 24/12/2026) : arbre Projet → discussion → agents → processus, tokens.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin (Louis, besoins 1, 8, 22, 24) : voir d'un coup d'œil, rangées par projet, les discussions Claude sous le
  nom qu'il leur a donné, leurs agents (et sous-agents) et les processus qu'elles font tourner, avec la consommation
  en tokens par agent et par discussion, et les totaux du jour et de la semaine du forfait ; ouvrir l'Avancement
  (tableau 8489) en un clic.
  Ce qui ne doit jamais arriver : un nombre inventé (le relais donne null tant qu'un journal n'est pas lu en entier :
  on écrit « lecture en cours », jamais une estimation) ; une ligne qui saute sous la souris quand une discussion
  devient active ; une demande quand l'onglet n'est pas affiché.
  Règles toujours vraies :
    1. Les nombres affichés sont ceux du relais ; null -> « lecture en cours » ; exact = false -> « ≈ » (minimum sûr :
       une ligne trop longue a été sautée par le relais).
    2. L'ordre de l'arbre est pris à l'ouverture de l'onglet ; ensuite un élément garde sa place, un nouveau
       s'ajoute à la fin de son parent, un élément disparu reste grisé jusqu'à la prochaine ouverture.
    3. Le réseau passe par le client commun (requetes.Acces, fils à part) ; sondage seulement onglet visible : 3 s tant
       que la lecture du relais est partielle, 10 s ensuite (le relais garde sa réponse 10 s).
  Architecture : même liste dessinée que Processus (Tableau, mode arbre), l'arbre est reconstruit depuis la réponse
  puis FUSIONNÉ avec l'arbre affiché (rangs gardés), au lieu d'un QTreeWidget qui reconstruit et déplace tout.
J22 lot B (01/01/2027, retour de Louis n° 7) : TOUTES les discussions (le relais n'a plus de fenêtre de 48 h quand il
envoie « vivante » pour chacune), REPLIÉES par défaut ; un clic n'importe où sur une ligne qui a des enfants la
déplie / replie (Entrée et Espace aussi) ; l'état déplié est gardé d'un relevé à l'autre (self.deplies, seule
source). Règles ajoutées :
    4. Un clic = un basculement ; un double-clic = UN basculement aussi (sinon un double-clic « pour ouvrir »
       refermerait la ligne : deux actions opposées au même endroit). Qt 6 livre le 2e appui d'un double-clic comme un
       appui ordinaire puis un événement « double-clic » : DeplierAuClic reconnaît ce 2e appui à l'heure de
       l'événement (même ligne, moins que l'intervalle de double-clic du système après le 1er) et ne rebascule pas ;
       aucun minuteur, aucun délai ajouté.
    5. Noms des processus lisibles : « nom_lisible » du relais s'il est là, sinon nom_lisible() ci-dessous (table
       fermée, repli sur le nom brut) ; le nom brut reste dans le détail et l'infobulle.
  Architecture : le tableau commun (ui.listes.Tableau) n'est ni modifié (d'autres pages s'en servent) ni dérivé
  (un seul composant de liste) : un filtre d'événements de la page change seulement le geste de la souris et du
  clavier sur les lignes qui ont des enfants.
J23 lot A (01/01/2027, choix de Louis) : lancer des discussions en Remote Control sur le serveur, sans redémarrage.
  Besoin : Louis coche des discussions et clique « Lancer en Remote Control (N) » ; sur chaque ligne il voit si la
  discussion tourne sur le serveur, ailleurs (terminal web, PC) ou pas ; il peut l'arrêter (si le serveur l'a
  lancée), la marquer « Toujours au démarrage » (épingle) et l'ouvrir dans le Terminal de l'appli.
  Règles (départ J23) : R1 jamais lancée deux fois (le relais répond « déjà lancée » ; ici une discussion lancée ou
  ouverte ailleurs ne peut pas être cochée) ; R2 rien ne part sans un clic, Arrêter demande une confirmation ; R3
  chaque action a un résultat visible SUR SA LIGNE (colonne Remote Control) et dans la barre d'actions, jamais
  silencieux ; R4 « Arrêter » seulement pour une discussion lancée PAR LE SERVEUR ; « ouverte ailleurs » n'est pas
  arrêtable d'ici. Plus les règles de la 3.0 : rien ne bouge sous la souris (colonne Remote Control à largeur fixe,
  toujours là ; barre d'actions à hauteur fixe ; boutons à place et largeur fixes, activés / grisés) ; jamais deux
  actions différentes au même endroit (« Confirmer » est dans la barre d'actions, jamais sous le menu de la ligne) ;
  double-clic = UNE demande (une demande en vol par route, bouton grisé pendant ; le 2e appui d'un double-clic sur
  une case ne la décoche pas) ; relais ancien (champs « lancee » absents, route 404) : actions grisées AVEC la raison.
  Architecture : comme pour le geste de dépliage (règle 4), le tableau commun n'est ni modifié ni dérivé : un 2e
  filtre d'événements de la page (ColonneServeur) dessine la colonne Remote Control (case, état, épingle, « ⋯ ») par
  dessus la peinture du tableau et reçoit ses clics. Une seule source par état : self.coches (cases),
  self.en_cours (demandes en vol par discussion), self.resultats (dernier résultat par discussion, gardé jusqu'à ce
  que le relais le confirme, 30 s au plus, ou jusqu'à la prochaine action pour un échec), la réponse du relais pour
  le reste. Comparé à : des QCheckBox posées sur les lignes (rejeté : le tableau est dessiné, elles ne suivraient ni
  le défilement ni le repli) ; les actions seulement dans la carte Détail (rejeté : pas de choix multiple).
3.4 (01/01/2027, Louis : « Confirmer doit apparaître plus visiblement ; le bouton Lancer doit varier selon l'état »,
  puis « supprimer des discussions »). Règles : UN bouton d'action à place et largeur fixes dont le texte et le style
  suivent les cases (mode() : rien -> grisé « Cocher des discussions » ; arrêtées -> « Lancer en Remote Control (N) »,
  primaire ; lancées sur le serveur, même en erreur -> « Arrêter (N) », danger ; mélange -> grisé « Sélection
  mixte ») ; « Supprimer (N) » à sa droite, actif seulement pour des arrêtées ; toute confirmation (arrêt,
  suppression, depuis la barre ou le menu de ligne) s'ouvre dans la barre même, peinte en bandeau teinté danger, avec
  un bouton PLEIN rouge juste à droite (jamais sous le curseur du clic qui l'ouvre) ; oubliée par Échap, onglet quitté,
  6 s, ou si une cible change d'état ; une confirmation = UNE série de N demandes l'une après l'autre (le serveur en
  prend une par demande), chaque résultat sur sa ligne. Une case dont l'état change au relevé est DÉCOCHÉE (le geste
  voulu au clic ne devient jamais un autre). Corbeille : bouton « Corbeille (N) » de l'en-tête, panneau figé pendant
  qu'il est ouvert, « Restaurer » par discussion. Routes absentes : tout grisé avec la raison.
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import re
import time
from datetime import datetime

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QMenu, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from .page_batterie import TexteBorne
from .page_processus import conf_de, cpu_txt, fenetre_reduite, ram_txt
from .page_tailscale import BoutonFixe
from .requetes import Acces, en_dict
from .ui import cartes, theme
from .ui.cartes import TexteStatut
from .ui.listes import CONFIRMATION_S, Colonne, LignesParesseuses, Tableau
from .ui.theme import duree_txt, nombre, pluriel
from .vue_ensemble import borner

AVANCEMENT = "http://100.64.0.10:8489/#avancement"
PERIODE_S = 10.0
PERIODE_PARTIEL_S = 3.0
LECTURE = "lecture en cours"
JOURS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
ETATS_DISCUSSION = {"au_travail": ("au travail", "ok_txt"), "au_repos": ("au repos", "doux"),
                    "attente": ("attend Louis", "att_txt"), "fermee": ("fermée", "discret"),
                    "inconnu": ("ouverte", "doux")}
ETATS_AGENT = {"en_cours": ("en cours", "ok_txt"), "fini": ("fini", "doux"), "echec": ("échec", "danger_txt"),
               "limite": ("limite atteinte", "att_txt"), "arrete": ("arrêté", "doux")}
COLONNES = [Colonne("nom", "Projet · discussion · agent · processus", 0, "g", False),
            Colonne("rc", "Remote Control", 172, "g", False),          # J23 : toujours là (rien ne bouge)
            Colonne("etat", "État", 104, "g", False, 600), Colonne("cpu", "CPU %", 60, "d", False, 640),
            Colonne("ram", "RAM", 76, "d", False, 700), Colonne("tokens", "Tokens", 96, "d", False)]
NOMS_TOKENS = (("entree", "entrée"), ("sortie", "sortie"), ("cache_lecture", "cache lu"),
               ("cache_creation", "écrit"))


# ------------------------------------------------------------------ J23 : lancement en Remote Control (fonctions pures)
PREFIXE_TMUX_SERVEUR = "monitoring-serveur-claude-"
MAX_LANCER = 10                        # contrat : 1 à 10 discussions par demande
GARDE_RESULTAT_S = 30.0                # un résultat réussi reste affiché jusqu'à ce que le relais le confirme (≤ 30 s)
RE_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
# libellés courts (la colonne garde sa largeur à 904 px en police à chasse fixe) ; le détail est dans l'infobulle
# et la carte Détail
TEXTES_LANCEMENT = {"serveur": ("sur serveur", "ok_txt"), "mort": ("en erreur", "danger_txt"),
                    "ailleurs": ("ailleurs", "att_txt"), "arretee": ("arrêtée", "discret"),
                    None: ("—", "discret")}
TEXTES_RESULTAT = {"lancee": ("lancée", "ok_txt"), "deja_lancee": ("déjà lancée", "att_txt"),
                   "arretee": ("arrêt fait", "ok_txt"), "supprimee": ("supprimée", "ok_txt"),
                   "echec": ("échec", "danger_txt")}
EN_COURS = {"lancer": "lancement…", "arreter": "arrêt…", "epingler": "épingle…", "supprimer": "suppression…"}
RELAIS_ANCIEN = "Le relais ne propose pas encore le lancement en Remote Control (relais à mettre à jour)."
# 3.4 (01/01/2027, Louis) : UN bouton d'action qui suit la sélection, « Supprimer (N) » à sa droite, confirmation dans
# un bandeau teinté danger juste à côté, corbeille restaurable.
SUPPR_ANCIEN = "Le relais ne propose pas encore la suppression (relais à mettre à jour)."
GROUPE = {"arretee": "lancer", "serveur": "arreter", "mort": "arreter"}    # état de la ligne -> geste possible
TEXTES_ACTION = ("Cocher des discussions", "Lancer en Remote Control (10)", "Arrêter (10)", "Sélection mixte",
                 "Lancement…", "Arrêt…", "Suppression…")
MIXTE = ("Sélection mixte : coche des discussions du même état, arrêtées pour les lancer ou les supprimer, lancées "
         "sur le serveur pour les arrêter.")
CONFIRMER = {"arreter": "Confirmer l'arrêt", "supprimer": "Confirmer la suppression"}


def etat_lancement(d):
    """« lancee » du relais -> "serveur" | "mort" | "ailleurs" | "arretee", ou None si le relais ne l'envoie pas."""
    if not isinstance(d, dict) or "lancee" not in d:
        return None
    l = d.get("lancee")
    if l is None:
        return "arretee"
    if isinstance(l, dict) and l.get("ou") == "serveur":
        return "mort" if l.get("mort") else "serveur"
    return "ailleurs"                  # {"ou": "ailleurs"} ou forme inconnue : jamais lançable, jamais arrêtable


def tmux_de(d):
    """Nom de la session tmux d'une discussion lancée par le serveur (préfixe vérifié), sinon None."""
    l = d.get("lancee") if isinstance(d, dict) else None
    n = l.get("tmux") if isinstance(l, dict) and l.get("ou") == "serveur" else None
    return n if isinstance(n, str) and n.startswith(PREFIXE_TMUX_SERVEUR) and len(n) <= 80 else None


def session_de(d):
    u = d.get("session") if isinstance(d, dict) else None
    return u if isinstance(u, str) and RE_UUID.match(u) else None


def resume_resultats(res):
    """« 2 lancées · 1 déjà lancée · 1 échec (journal introuvable) » depuis [(etat, raison)]."""
    n = {}
    raisons = []
    for e, r in res:
        n[e] = n.get(e, 0) + 1
        if e == "echec" and r and r not in raisons:
            raisons.append(r)
    m = []
    if n.get("lancee"):
        m.append(pluriel(n["lancee"], "lancée", "lancées"))
    if n.get("deja_lancee"):
        m.append(pluriel(n["deja_lancee"], "déjà lancée", "déjà lancées"))
    if n.get("echec"):
        m.append(pluriel(n["echec"], "échec") + (f" ({' ; '.join(raisons[:3])})" if raisons else ""))
    return " · ".join(m) or "aucune réponse"


# ------------------------------------------------------------------ formats
def compact(n):
    """12 345 -> « 12,3 k » ; 1 234 567 -> « 1,23 M »."""
    if not isinstance(n, (int, float)) or isinstance(n, bool):
        return None
    if n < 1000:
        return nombre(n)
    if n < 1e6:
        return f"{nombre(n / 1000, 1 if n < 1e5 else 0)} k"
    if n < 1e9:
        return f"{nombre(n / 1e6, 2 if n < 1e7 else 1)} M"
    return f"{nombre(n / 1e9, 2)} G"


def tokens_txt(t, partiel=False):
    """Texte d'un bloc tokens du relais : None -> « lecture en cours » si la lecture est partielle, sinon « — »."""
    if not isinstance(t, dict) or t.get("total") is None:
        return LECTURE if partiel or isinstance(t, dict) else "—"
    v = compact(t["total"])
    return ("≈ " + v) if t.get("exact") is False else v


def depuis_txt(iso):
    try:
        d = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return ""
    if d.date() == datetime.now().date():
        return f"depuis {d.strftime('%H:%M')}"
    return f"depuis {JOURS[d.weekday()]} {d.strftime('%d/%m')} à {d.strftime('%H:%M')}"


def heure_iso(iso):
    try:
        d = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return "—"
    if d.date() == datetime.now().date():
        return d.strftime("%H:%M")
    return d.strftime("%d/%m %H:%M")


# ------------------------------------------------------------------ noms lisibles (repli si le relais n'envoie pas
# « nom_lisible ») : le nom d'un processus sous Linux est coupé à 15 caractères (« npm exec @playw »).
# COPIE EXACTE de la table et des règles du relais (tension_servs/monitoring_v3_claude.py, seule source ; suggestion e
# du relecteur, J22) : avec un ancien relais, l'appli donne les mêmes noms. Test d'égalité :
# tests_serveur/test_J22_lotS.py::test_S5_e_meme_table_dans_l_appli. Ne pas modifier ici sans modifier le relais.
NOMS_LISIBLES = {
    "claude": "Claude Code", "node": "Node.js", "node-MainThread": "Node.js", "MainThread": "Node.js",
    "sh": "Commande shell", "dash": "Commande shell", "bash": "Shell bash", "zsh": "Shell zsh",
    "python": "Python", "python3": "Python", "pytest": "Tests (pytest)", "py.test": "Tests (pytest)",
    "tmux: server": "tmux (serveur)", "tmux: client": "tmux (client)", "tmux": "tmux",
    "chrome": "Navigateur Chromium", "chromium": "Navigateur Chromium", "headless_shell": "Navigateur Chromium (sans écran)",
    "chrome_crashpad": "Chromium (rapport de plantage)", "firefox": "Navigateur Firefox",
    "npm": "npm", "npx": "npx (outil npm)", "uv": "uv (Python)", "uvx": "uvx (outil Python)",
    "git": "Git", "rg": "Recherche (ripgrep)", "grep": "Recherche (grep)", "find": "Recherche de fichiers (find)",
    "timeout": "Minuterie (timeout)", "sleep": "Attente (sleep)", "curl": "Requête web (curl)", "ssh": "Connexion SSH",
    "tail": "Lecture de fichier (tail)", "cat": "Lecture de fichier (cat)", "sed": "Traitement de texte (sed)",
    "awk": "Traitement de texte (awk)", "sort": "Tri (sort)", "head": "Début de fichier (head)",
    "ps": "Liste des processus (ps)", "pstree": "Arbre des processus (pstree)", "ss": "Ports réseau (ss)",
    "systemctl": "Services (systemctl)", "journalctl": "Journaux (journalctl)", "sqlite3": "Base SQLite",
    "ffmpeg": "Vidéo (ffmpeg)", "convert": "Images (ImageMagick)", "pip": "pip (paquets Python)",
}
# commandes « npm exec <paquet> » (comm coupé à 15 caractères : « npm exec @playw ») : début du paquet -> nom humain
# (début du paquet, nom humain, nom court pour la lignée : « node » lancé par ce paquet = « <court> (moteur Node.js) »)
# SEULE table des noms lisibles (suggestion e du relecteur, J22) : l'appli (app3/page_claude.py) en garde une COPIE
# exacte pour son repli sur un ancien relais ; test d'égalité : tests_serveur/test_J22_lotS.py.
NPM_EXEC = (("@playw", "Navigateur d'essai (Playwright)", "Playwright"),
            ("playwright", "Navigateur d'essai (Playwright)", "Playwright"),
            ("@wonde", "Desktop Commander (MCP)", "Desktop Commander"), ("@modelc", "Serveur MCP", "MCP"),
            ("@anthr", "Outil Anthropic", "Anthropic"), ("mcp", "Serveur MCP", "MCP"))
NOEUDS = ("node", "node-MainThread", "MainThread")   # moteurs Node.js : nommés d'après leur lignée
_RE_VERSION_CLAUDE = re.compile(r"^(\d+\.\d+\.\d+)(?:-[0-9A-Za-z.]*)?$")


def _npm_exec(n):
    """« npm exec @playw » -> (nom humain, nom court) ; None si ce n'est pas un « npm exec »."""
    if not n.startswith("npm exec "):
        return None
    paquet = n[len("npm exec "):].strip()
    for debut, lisible, court in NPM_EXEC:
        if paquet.startswith(debut):
            return lisible, court
    return (f"Outil npm ({paquet}…)" if paquet else "Outil npm"), (paquet or "npm")


def nom_lisible(nom, ancetres=()):
    """Nom humain d'un processus d'après son nom court /proc/<pid>/comm (J22 S5) :
    « 2.1.355-8943e0b » -> « Claude Code 2.1.355 » (le programme natif de Claude Code porte sa version pour nom) ;
    « npm exec @playw » -> « Navigateur d'essai (Playwright) » ; « node-MainThread » -> « Node.js », ou
    « Playwright (moteur Node.js) » si un de ses ancêtres (noms bruts, du plus proche au plus lointain) est
    « npm exec @playw » (règle par lignée) ; « sh » -> « Commande shell »… ; nom inconnu : rendu tel quel (jamais
    vide : « ? » si le nom manque)."""
    if not isinstance(nom, str) or not nom.strip():
        return "?"
    n = nom.strip()
    if n in NOEUDS:
        for a in ancetres or ():
            o = _npm_exec(a.strip()) if isinstance(a, str) else None
            if o is not None:
                return f"{o[1]} (moteur Node.js)"
    if n in NOMS_LISIBLES:
        return NOMS_LISIBLES[n]
    m = _RE_VERSION_CLAUDE.match(n)
    if m:
        return f"Claude Code {m.group(1)}"
    o = _npm_exec(n)
    if o is not None:
        return o[0]
    if re.match(r"^python3\.\d+$", n):
        return "Python"
    if n.startswith("tmux"):
        return "tmux"
    if n.startswith(("chrome", "chromium")):
        return "Navigateur Chromium"
    return n


def nommer_processus(liste):
    """Pose « _nom » sur chaque processus d'une liste (nom_lisible du relais, sinon repli avec la lignée)."""
    par_pid = {p.get("pid"): p for p in liste if isinstance(p, dict)}
    for p in liste:
        if not isinstance(p, dict):
            continue
        if p.get("nom_lisible"):
            p["_nom"] = str(p["nom_lisible"])
            continue
        ancetres, vus, q = [], set(), par_pid.get(p.get("ppid"))
        while q is not None and q.get("pid") not in vus and len(ancetres) < 8:
            vus.add(q.get("pid"))
            ancetres.append(q.get("nom"))
            q = par_pid.get(q.get("ppid"))
        p["_nom"] = nom_lisible(p.get("nom"), ancetres)
    return liste


# ------------------------------------------------------------------ reprise au démarrage (champ « reprise »)
REPRISE_MAX_S = 24 * 3600


def _epoch(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    try:
        return datetime.fromisoformat(str(v)).timestamp()
    except (TypeError, ValueError):
        return None


def textes_reprise(r, maintenant):
    """(texte, texte des échecs, infobulle) ; ("", "", "") si absent, illisible ou vieux de plus de 24 h."""
    if not isinstance(r, dict):
        return "", "", ""
    t = _epoch(r.get("date"))
    if t is None or not (0 <= maintenant - t < REPRISE_MAX_S):
        return "", "", ""
    ok = [x for x in r.get("relancees") or [] if isinstance(x, dict)]
    ko = [x for x in r.get("echecs") or [] if isinstance(x, dict)]
    heure = datetime.fromtimestamp(t).strftime("%H:%M")
    texte = f"Reprise au démarrage ({heure}) : {pluriel(len(ok), 'discussion relancée', 'discussions relancées')}"
    deja = [x for x in r.get("deja_la") or [] if isinstance(x, dict)]
    if deja:
        texte += f" · {pluriel(len(deja), 'déjà ouverte', 'déjà ouvertes')}"
    echecs = ""
    if ko:
        echecs = f"{pluriel(len(ko), 'échec')} : " + " · ".join(
            f"{x.get('titre') or x.get('id') or '?'} ({x.get('raison') or 'raison inconnue'})" for x in ko)
    bulle = "\n".join([texte] + [f"relancée : {x.get('titre') or x.get('id')}" for x in ok]
                      + [f"échec : {x.get('titre') or x.get('id')} — {x.get('raison') or 'raison inconnue'}" for x in ko])
    return texte, echecs, bulle


# ------------------------------------------------------------------ arbre (fonctions pures, testées seules)
def noeud(cle, genre, donnees, enfants=None):
    return {"cle": cle, "genre": genre, "d": donnees, "enfants": list(enfants or []), "gris": False}


def agents_en_arbre(did, agents):
    """Agents d'une discussion -> nœuds, sous-agents sous leur agent parent (parent = id d'agent ou de session)."""
    par_id = {a.get("id"): noeud(("a", did, a.get("id")), "agent", a) for a in agents if a.get("id")}
    racines = []
    for a in agents:
        n = par_id.get(a.get("id"))
        if n is None:
            continue
        parent = par_id.get(a.get("parent"))
        if parent is not None and parent is not n:
            parent["enfants"].append(n)
        else:
            racines.append(n)
    return racines


def construire(rep):
    """Réponse de /v3/claude -> liste de nœuds Projet (ordre du relais)."""
    projets = []
    for p in rep.get("projets") or []:
        nom = str(p.get("nom") or "Projet")
        enf = []
        for d in p.get("discussions") or []:
            did = d.get("id")
            sous = agents_en_arbre(did, d.get("agents") or [])
            sous += [noeud(("x", did, x.get("pid")), "processus", x)
                     for x in nommer_processus(list(d.get("processus") or []))]
            enf.append(noeud(("d", did), "discussion", d, sous))
        projets.append(noeud(("p", nom), "projet", p, enf))
    autres = rep.get("autres_processus") or []
    if autres:
        projets.append(noeud(("p", "_autres"), "autres", {"nom": "Autres processus Claude"},
                             [noeud(("x", "_", x.get("pid")), "processus", x) for x in nommer_processus(list(autres))]))
    return projets


def griser(n):
    n = dict(n, gris=True)
    n["enfants"] = [griser(e) for e in n["enfants"]]
    return n


def fusionner(ancien, nouveau, rangs):
    """Garde les places (règle 2) : enfants rangés par rang de première apparition ; ce qui a disparu reste, grisé.
    rangs : {clé: rang} complété sur place pour les nouvelles clés."""
    vieux = {n["cle"]: n for n in ancien}
    res = []
    for n in nouveau:
        if n["cle"] not in rangs:
            rangs[n["cle"]] = len(rangs)
        v = vieux.get(n["cle"])
        n = dict(n, enfants=fusionner(v["enfants"] if v else [], n["enfants"], rangs))
        res.append(n)
    vus = {n["cle"] for n in nouveau}
    res += [griser(v) for k, v in vieux.items() if k not in vus]
    res.sort(key=lambda n: rangs.get(n["cle"], 1e9))
    return res


def ranger(noeuds, rangs):
    """Rangs pris dans l'ordre du relais (ouverture de l'onglet)."""
    for n in noeuds:
        rangs.setdefault(n["cle"], len(rangs))
        ranger(n["enfants"], rangs)


# ------------------------------------------------------------------ geste : un clic sur la ligne = déplier / replier
class DeplierAuClic(QObject):
    """Geste de l'onglet Claude (règle 4), posé en FILTRE sur LE tableau commun (pas de 2e composant de liste) : un
    appui n'importe où sur une ligne qui a des enfants la choisit ET la bascule ; le 2e appui d'un double-clic et
    l'événement « double-clic » ne rebasculent pas ; Entrée / Espace basculent la ligne choisie. Les lignes sans
    enfants et tout le reste gardent le comportement commun."""

    def __init__(self, tableau):
        super().__init__(tableau)
        self.t = tableau
        self._dernier_appui = (None, -1e12)       # (clé, heure de l'événement en ms) du dernier basculement
        tableau.installEventFilter(self)

    def _ligne_sous(self, y):
        i = self.t.ligne_a(y)
        return self.t.lignes[i] if i >= 0 else None

    def _deuxieme_appui(self, cle, t_ms):
        """Vrai si cet appui est le 2e d'un double-clic sur la même ligne (heure de l'événement, pas un minuteur)."""
        cle0, t0 = self._dernier_appui
        return cle0 == cle and 0 <= t_ms - t0 < QGuiApplication.styleHints().mouseDoubleClickInterval()

    def eventFilter(self, obj, e):
        if obj is not self.t:
            return False
        genre = e.type()
        if genre == QEvent.Type.MouseButtonPress and e.button() == Qt.MouseButton.LeftButton \
                and e.position().y() >= self.t.h_tete:
            l = self._ligne_sous(e.position().y())
            if l is None or not l.get("enfants"):
                return False
            self.t.setFocus()
            t = e.timestamp()
            if self._deuxieme_appui(l["cle"], t):
                self._dernier_appui = (None, -1e12)     # un 3e appui rapide rebascule (triple = 2 clics)
            else:
                self._dernier_appui = (l["cle"], t)
                self.t.basculer.emit(l["cle"])
            self.t.choisir(l["cle"])
            return True
        if genre == QEvent.Type.MouseButtonDblClick:
            l = self._ligne_sous(e.position().y())
            return bool(l is not None and l.get("enfants"))   # le 1er appui a déjà basculé (règle 4)
        if genre == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) \
                and self.t.selection is not None:
            l = self.t.ligne(self.t.selection)
            if l is not None and l.get("enfants"):
                self.t.basculer.emit(l["cle"])
                return True
        return False


# ------------------------------------------------------------------ J23 : colonne Remote Control (dessin et clics)
class ColonneServeur(QObject):
    """2e filtre sur LE tableau commun (posé APRÈS DeplierAuClic, donc consulté avant lui) : dessine, dans la colonne
    « rc » des lignes de discussion, la case à cocher, l'état de lancement, l'épingle et « ⋯ », par-dessus la
    peinture du tableau ; reçoit les clics de la case et de « ⋯ », le clic droit et la touche Menu. Toutes les
    places sont RÉSERVÉES sur chaque ligne de discussion (rien ne bouge quand un état change). Une ligne porte ses
    données dans l["rc"] = {"coche", "actif", "texte", "ton", "epingle"} (et leur reflet dans la cellule cachée
    « _rc », pour que le tableau repeigne la ligne quand elles changent)."""
    CASE, EPINGLE, MENU = 16, 16, 24

    def __init__(self, page, tableau):
        super().__init__(tableau)
        self.page, self.t = page, tableau
        self._dernier = (None, None, -1e12)       # (clé, zone, heure de l'événement) du dernier appui traité
        tableau.installEventFilter(self)

    # ---- géométrie (repère du tableau)
    def colonne(self):
        for c, x, l in self.t.colonnes_visibles():
            if c.cle == "rc":
                return x, l
        return None

    def zones(self, i):
        """{"case", "texte", "epingle", "menu"} -> QRectF de la ligne i, ou {} hors colonne."""
        col = self.colonne()
        if col is None or i < 0:
            return {}
        x, l = col
        y, h = self.t.y_de(i), self.t.h_ligne
        return {"case": QRectF(x, y + (h - self.CASE) / 2, self.CASE, self.CASE),
                "texte": QRectF(x + self.CASE + 8, y, max(0, l - self.CASE - 8 - self.EPINGLE - self.MENU - 6), h),
                "epingle": QRectF(x + l - self.MENU - self.EPINGLE - 2, y + (h - self.EPINGLE) / 2, self.EPINGLE,
                                  self.EPINGLE),
                "menu": QRectF(x + l - self.MENU, y, self.MENU, h)}

    def zone_a(self, pos):
        """(ligne, clé, zone) sous pos : zone « case » (marge de 5 px autour) ou « menu », sinon None."""
        i = self.t.ligne_a(pos.y())
        if i < 0:
            return None, None, None
        l = self.t.lignes[i]
        if not l.get("rc"):
            return l, l["cle"], None
        z = self.zones(i)
        if not z:
            return l, l["cle"], None
        if z["case"].adjusted(-5, -6, 5, 6).contains(pos):
            return l, l["cle"], "case"
        if z["menu"].adjusted(0, 0, 6, 0).contains(pos):
            return l, l["cle"], "menu"
        return l, l["cle"], None

    # ---- événements
    def eventFilter(self, obj, e):
        if obj is not self.t:
            return False
        genre = e.type()
        if genre == QEvent.Type.Paint:
            self.t.paintEvent(e)                   # la peinture commune d'abord, puis la colonne par-dessus
            self.peindre(e)
            return True
        if genre == QEvent.Type.MouseButtonPress and e.button() == Qt.MouseButton.LeftButton:
            l, cle, zone = self.zone_a(e.position())
            if zone is None:
                return False
            t = e.timestamp()
            c0, z0, t0 = self._dernier
            if c0 == cle and z0 == zone and 0 <= t - t0 < QGuiApplication.styleHints().mouseDoubleClickInterval():
                self._dernier = (None, None, -1e12)       # 2e appui d'un double-clic : déjà traité (un 3e rejoue)
                return True
            self._dernier = (cle, zone, t)
            self.t.setFocus()
            if zone == "case":
                self.page.basculer_case(cle)
            else:
                self.page.choisir(cle)
                self.page.menu_discussion(cle, self._sous_ligne(l, e.position().x()))
            return True
        if genre == QEvent.Type.MouseButtonDblClick:
            _l, _c, zone = self.zone_a(e.position())
            return zone is not None
        if genre == QEvent.Type.ContextMenu:
            i = self.t.ligne_a(e.pos().y())
            l = self.t.lignes[i] if i >= 0 else None
            if l is not None and l.get("rc"):
                self.page.choisir(l["cle"])
                self.page.menu_discussion(l["cle"], self._sous_ligne(l, e.pos().x()))
                return True
            return False
        if genre == QEvent.Type.KeyPress and self.t.selection is not None:
            l = self.t.ligne(self.t.selection)
            if l is None or not l.get("rc"):
                return False
            menu = e.key() == Qt.Key.Key_Menu or (e.key() == Qt.Key.Key_F10 and
                                                  e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if menu:
                self.page.menu_discussion(l["cle"], self._sous_ligne(l, self.t.width() / 2))
                return True
            if e.key() == Qt.Key.Key_Space and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.page.basculer_case(l["cle"])
                return True
        return False

    def _sous_ligne(self, l, x):
        """Point GLOBAL juste SOUS la ligne : le menu ne s'ouvre jamais sous le curseur (le 2e clic d'un double-clic
        ne tombe pas sur une de ses actions)."""
        i = self.t._index.get(l["cle"], -1)
        y = self.t.y_de(i) + self.t.h_ligne + 2 if i >= 0 else 0
        return self.t.mapToGlobal(QPoint(int(x), int(y)))

    # ---- dessin
    def peindre(self, e):
        if not self.t.lignes or self.colonne() is None:
            return
        p = QPainter(self.t)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setClipRect(QRectF(0, self.t.h_tete, self.t.largeur_utile(), self.t.height() - self.t.h_tete)
                      .intersected(QRectF(e.rect())))
        premier, dernier = self.t._visibles()
        vif = theme.est_vif()
        f = self.t.f
        fm = QFontMetricsF(f)
        p.setFont(f)
        for i in range(premier, dernier):
            l = self.t.lignes[i]
            d = l.get("rc")
            if not d:
                continue
            z = self.zones(i)
            self._case(p, z["case"], d["coche"], d["actif"], vif)
            p.setFont(f)
            p.setPen(theme.c("eteint_txt" if l.get("gris") else d["ton"]))
            p.drawText(z["texte"], int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                       fm.elidedText(d["texte"], Qt.TextElideMode.ElideRight, z["texte"].width()))
            if d["epingle"]:
                self._epingle(p, z["epingle"])
            self._points(p, z["menu"], i == self.t.survol)
        p.end()

    @staticmethod
    def _case(p, r, coche, actif, vif):
        acc = theme.c("accent")
        bord = theme.c("doux") if actif else theme.alpha(theme.c("doux"), .35)
        p.save()
        if vif:
            p.setPen(QPen(acc if (coche and actif) else bord, 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r.adjusted(1, 1, -1, -1))
        else:
            p.setPen(QPen(acc if coche else bord, 1.4))
            p.setBrush(acc if (coche and actif) else (theme.alpha(acc, .35) if coche else Qt.BrushStyle.NoBrush))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
        if coche:
            coul = acc if vif else theme.couleur_css("#ffffff")
            p.setPen(QPen(coul, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            c = r.center()
            p.drawPolyline([QPointF(c.x() - 4, c.y()), QPointF(c.x() - 1, c.y() + 3), QPointF(c.x() + 4, c.y() - 3)])
        p.restore()

    @staticmethod
    def _epingle(p, r):
        """Épingle (punaise) : tête ronde et pointe, couleur d'accent ; dit « Toujours au démarrage »."""
        p.save()
        acc = theme.c("accent_txt")
        p.setPen(QPen(acc, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(acc)
        cx, haut = r.center().x(), r.top() + 1
        tete = QPainterPath()
        tete.addEllipse(QPointF(cx, haut + 4), 3.6, 3.6)
        p.drawPath(tete)
        p.drawLine(QPointF(cx - 5, haut + 8.5), QPointF(cx + 5, haut + 8.5))
        p.drawLine(QPointF(cx, haut + 8.5), QPointF(cx, r.bottom() - 0.5))
        p.restore()

    @staticmethod
    def _points(p, r, survol):
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.c("texte" if survol else "doux"))
        c = r.center()
        for dx in (-5, 0, 5):
            p.drawEllipse(QPointF(c.x() + dx, c.y()), 1.6, 1.6)
        p.restore()


# ------------------------------------------------------------------ 3.4 : barre d'actions, bandeau, corbeille
class BarreActions(QWidget):
    """Barre d'actions à hauteur fixe. Pendant une confirmation (arrêt, suppression), elle se peint en BANDEAU teinté
    danger sur toute sa largeur (rien ne bouge : seuls la teinte et les boutons de la place réservée changent)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.danger = False

    def poser_danger(self, oui):
        if oui != self.danger:
            self.danger = oui
            self.update()

    def paintEvent(self, e):
        if not self.danger:
            return
        cote, gap = theme.m("page_cote"), theme.m("grille_gap")
        r = QRectF(cote - 10, 0.5, self.width() - 2 * cote + 20, self.height() - gap - 1)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = theme.c("danger")
        vif = theme.est_vif()
        p.setPen(QPen(d if vif else theme.alpha(d, .55), 1))
        p.setBrush(theme.alpha(d, .09 if vif else .13))
        if vif:
            p.drawRect(r)
        else:
            p.drawRoundedRect(r, 12, 12)
        p.end()


class BoutonPlein(BoutonFixe):
    """« Confirmer l'arrêt / la suppression » : bouton PLEIN rouge (le plus visible de la page)."""

    def _theme(self, *_a):
        vif = theme.est_vif()
        fond = theme.c("danger" if vif else "danger_txt")
        texte = theme.c("sur_accent")
        survol = fond.darker(115)
        self.setStyleSheet(f"QPushButton {{ background: {fond.name()}; border: 1px solid {fond.name()}; "
                           f"color: {texte.name()}; }} QPushButton:hover {{ background: {survol.name()}; "
                           f"border-color: {survol.name()}; }}")
        super()._theme()


class PanneauCorbeille(QFrame):
    """Liste de la corbeille (popup SOUS le bouton « Corbeille », jamais sous le curseur) : une ligne par discussion,
    bouton « Restaurer ». Construite à l'ouverture et FIGÉE ensuite : une discussion restaurée garde sa ligne
    (« restaurée », bouton grisé), rien ne remonte sous la souris."""
    MAX = 200

    def __init__(self, page, elements):
        super().__init__(page, Qt.WindowType.Popup)
        self.page = page
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setObjectName("corbeille")
        fond, bord = theme.c("surface"), theme.c("bord")
        self.setStyleSheet(f"QFrame#corbeille {{ background: {fond.name()}; border: 1px solid "
                           f"rgba({bord.red()},{bord.green()},{bord.blue()},{bord.alpha()}); "
                           f"border-radius: {0 if theme.est_vif() else 10}px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        tete = cartes.Texte(f"Corbeille de l'onglet Claude · {pluriel(len(elements), 'discussion')}", "texte", 13, 650)
        lay.addWidget(tete)
        self.lignes = {}                        # session -> (texte d'état, bouton)
        if not elements:
            lay.addWidget(cartes.Texte("La corbeille est vide.", "doux", 12.5, 500))
        corps = QWidget()
        cl = QVBoxLayout(corps)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(6)
        for x in elements[:self.MAX]:
            s = x.get("session")
            ligne = QHBoxLayout()
            titre = str(x.get("titre") or "discussion")
            t = TexteBorne(2, "texte", 12.5, 500)
            t.setFixedWidth(340)
            t.setText(f"{titre}\n{x.get('projet') or '—'} · supprimée {heure_iso(x.get('supprimee_le'))}")
            etat = TexteBorne(1, "doux", 12, 500)
            etat.setFixedWidth(150)
            b = BoutonFixe("Restaurer", ("Restaurer", "Restauration…"))
            b.clicked.connect(lambda _c=False, s_=s: self.page.restaurer(s_))
            ligne.addWidget(t)
            ligne.addWidget(etat)
            ligne.addWidget(b)
            cl.addLayout(ligne)
            self.lignes[s] = (etat, b)
        if elements:
            zone = QScrollArea()
            zone.setWidgetResizable(True)
            zone.setWidget(corps)
            zone.setFrameShape(QFrame.Shape.NoFrame)
            zone.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            zone.setMinimumWidth(corps.sizeHint().width() + 14)
            zone.setMaximumHeight(360)
            zone.setMinimumHeight(min(360, 48 * min(len(elements), 7)))
            lay.addWidget(zone)
        self.rafraichir()

    def rafraichir(self):
        """État de chaque ligne depuis la page (seule source : page.restaurations, page.en_cours_corbeille)."""
        for s, (etat, b) in self.lignes.items():
            r = self.page.restaurations.get(s)
            en_vol = self.page.en_cours_corbeille == s
            t, role = ("restauration…", "doux") if en_vol else (
                ("restaurée", "ok_txt") if r == "ok" else ((f"échec : {r}", "danger_txt") if r else ("", "doux")))
            etat.setText(t)
            etat.definir_role(role)
            raison = self.page.raison_restaurer(s)
            b.setEnabled(raison is None and r != "ok")
            b.setToolTip(raison or ("Déjà restaurée" if r == "ok" else "Remettre la discussion dans l'onglet Claude"))


# ------------------------------------------------------------------ page
class PageClaude(QWidget):
    ouvrir_terminal = Signal(str, str)        # J23 : (session tmux lancée par le serveur, titre) -> onglet Terminal

    def __init__(self, etat, conf, parent=None, acces=None, horloge=time.time, ouvrir_lien=None):
        super().__init__(parent)
        self.etat = etat
        self.horloge = horloge
        self.ouvrir_lien = ouvrir_lien or (lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.acces = acces if acces is not None else Acces(conf_de(conf), self)
        self.rep = None
        self.erreur = None
        self.arbre = []
        self.rangs = {}
        self._a_ranger = True
        self.deplies = set()
        self._vus = set()                    # clés déjà vues (repli par défaut appliqué une seule fois)
        self.selection = None
        self.t_demande = 0.0
        self._index = {}
        # J23 : une seule source par état
        self.coches = {}                     # session -> groupe au clic ("lancer" | "arreter"), ordre des clics
        self.en_cours = {}                   # session -> "lancer" | "arreter" | "epingler" (demande en vol)
        self.resultats = {}                  # session -> {"etat", "raison", "t"} (dernier résultat, R3)
        self.epingles = {}                   # session -> {"v": bool, "t"} : réponse d'épingle pas encore relevée
        self.confirmation = None             # 3.4 : {"action": "arreter"|"supprimer", "sessions": [...]} en attente
        self.serie = None                    # 3.4 : {"action", "file": [...], "bilan": [...]} : N demandes, une à une
        self.routes_absentes = False         # une route J23 a répondu 404 : relais ancien
        self.suppr_absente = False           # 3.4 : /v3/claude/supprimer a répondu 404
        self.corbeille = None                # 3.4 : liste de GET /v3/claude/corbeille (None : pas encore lue)
        self.corbeille_erreur = None         # raison si la corbeille est illisible (route absente, panne)
        self.restaurations = {}              # session -> "ok" | raison de l'échec (panneau de la corbeille)
        self.en_cours_corbeille = None       # session dont la restauration est en vol
        self._panneau = None                 # panneau de la corbeille ouvert
        self.message = ("", "doux")          # barre d'actions
        self._menu = None                    # menu de ligne ouvert (un seul ; détruit à sa fermeture)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.outils = QWidget()
        o = QHBoxLayout(self.outils)
        self.statut = TexteStatut("Lecture des discussions…", droite=False)
        self.b_avancement = cartes.Bouton("Avancement ↗", "primaire")
        self.b_avancement.setToolTip(AVANCEMENT)
        self.b_avancement.clicked.connect(lambda: self.ouvrir_lien(self.lien()))
        o.addWidget(self.statut, 1)
        # J22 (ajout) : compte rendu de la reprise des discussions au démarrage du serveur (« reprise » du relais),
        # dans la barre d'outils (hauteur fixe : rien ne se décale quand il apparaît), échecs en rouge
        self.t_reprise = TexteStatut("", droite=False)
        self.t_reprise_echecs = TexteStatut("", "danger_txt", droite=False)
        o.addWidget(self.t_reprise, 1)
        o.addWidget(self.t_reprise_echecs, 1)
        self.b_corbeille = BoutonFixe("Corbeille", ("Corbeille (999)",))
        self.b_corbeille.clicked.connect(self.ouvrir_corbeille)
        o.addWidget(self.b_corbeille)
        o.addWidget(self.b_avancement)
        lay.addWidget(self.outils)
        # 3.4 : barre d'actions à hauteur fixe, deux rangées. 1re : bouton d'action (texte et style selon la
        # sélection) · « Supprimer (N) » · place réservée du bouton plein « Confirmer … » (juste à droite : l'œil est
        # déjà là, jamais sous le curseur du clic qui l'ouvre). 2e : message / question · place réservée d'« Annuler ».
        # Pendant une confirmation, la barre se peint en bandeau teinté danger.
        self.actions = BarreActions()
        va = QVBoxLayout(self.actions)
        va.setSpacing(4)
        r1, r2 = QHBoxLayout(), QHBoxLayout()
        r1.setSpacing(10)
        r2.setSpacing(10)
        self.b_action = BoutonFixe(TEXTES_ACTION[0], TEXTES_ACTION)
        self.b_action.clicked.connect(self.action)
        self.b_supprimer = BoutonFixe("Supprimer", ("Supprimer (10)",))
        self.b_supprimer.clicked.connect(self.armer_suppression)
        self.b_confirmer = BoutonPlein(CONFIRMER["arreter"], tuple(CONFIRMER.values()), "danger")
        self.b_annuler = BoutonFixe("Annuler", ("Annuler",))
        self.b_confirmer.clicked.connect(self.confirmer)
        self.b_annuler.clicked.connect(self.annuler_confirmation)
        self.t_message = TexteBorne(2, "doux", 12.5)
        for b in (self.b_confirmer, self.b_annuler):
            sp = b.sizePolicy()
            sp.setRetainSizeWhenHidden(True)
            b.setSizePolicy(sp)
            b.hide()
        r1.addWidget(self.b_action)
        r1.addWidget(self.b_supprimer)
        r1.addWidget(self.b_confirmer)
        r1.addStretch(1)
        r2.addWidget(self.t_message, 1, Qt.AlignmentFlag.AlignVCenter)
        r2.addWidget(self.b_annuler, 0, Qt.AlignmentFlag.AlignVCenter)
        va.addLayout(r1)
        va.addLayout(r2)
        self.actions.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        lay.addWidget(self.actions)
        self._t_conf = QTimer(self)
        self._t_conf.setSingleShot(True)
        self._t_conf.timeout.connect(self.annuler_confirmation)

        g = cartes.Grille()
        self.carte_arbre = cartes.Carte("Discussions", "toutes, repliées")
        self.tableau = Tableau(COLONNES, arbre=True)
        self._geste = DeplierAuClic(self.tableau)
        self._colonne_rc = ColonneServeur(self, self.tableau)      # J23 : après DeplierAuClic (consulté avant lui)
        self.tableau.minimum_lignes(6)
        self.tableau.vide = "Lecture des discussions…"
        self.tableau.choisi.connect(self.choisir)
        self.tableau.basculer.connect(self.basculer)
        self.tableau.active.connect(self.basculer)
        self.carte_arbre.corps.addWidget(self.tableau, 1)
        self.c_jour = cartes.CarteChiffre("Aujourd'hui", "tokens")
        self.c_semaine = cartes.CarteChiffre("Semaine du forfait", "tokens")
        self.d_jour = cartes.TexteLeger("", "doux", 12.5, 500)
        self.d_semaine = cartes.TexteLeger("", "doux", 12.5, 500)
        self.c_jour.corps.addWidget(self.d_jour)
        self.c_semaine.corps.addWidget(self.d_semaine)
        self.carte_detail = cartes.Carte("Détail", "")
        self.detail_titre = cartes.Texte("Choisis une ligne de l'arbre.", "texte", 15, 650)
        self.detail_titre.setWordWrap(True)
        self.carte_detail.corps.addWidget(self.detail_titre)
        self.detail_lignes = []
        for _ in range(8):
            t = cartes.Texte("", "doux", 12.5, 500)
            t.setWordWrap(True)
            self.detail_lignes.append(t)
            self.carte_detail.corps.addWidget(t)
        self.carte_detail.corps.addStretch(1)
        g.ajouter(self.carte_arbre, 0, 0, 3, 1)
        g.ajouter(self.c_jour, 0, 1)
        g.ajouter(self.c_semaine, 1, 1)
        g.ajouter(self.carte_detail, 2, 1)
        g.grille.setColumnStretch(0, 5)
        g.grille.setColumnStretch(1, 2)
        g.grille.setRowStretch(2, 1)
        lay.addWidget(g, 1)
        self._minuteur = QTimer(self)
        self._minuteur.setInterval(1000)
        self._minuteur.timeout.connect(self.tic)
        theme.coller(self, self._theme)
        self._theme()
        self._montrer_totaux()
        self._montrer_actions()

    def _theme(self, *_a):
        cote = theme.m("page_cote")
        self.outils.layout().setContentsMargins(cote, 0, cote, theme.m("grille_gap"))
        gap = theme.m("grille_gap")
        self.actions.layout().setContentsMargins(cote, 6, cote, gap + 6)
        self.actions.setFixedHeight(theme.m("bouton_h") + 4 + max(theme.m("bouton_h"), self.t_message.height())
                                    + 4 + 12 + gap)

    def lien(self):
        return str((self.rep or {}).get("tableau") or AVANCEMENT)

    # ---- visibilité
    def showEvent(self, e):
        super().showEvent(e)
        if not e.spontaneous():
            self._a_ranger = True
        if not self._minuteur.isActive():
            self._minuteur.start()
            self.tic()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._minuteur.stop()
        self.annuler_confirmation()          # J23 : quitter l'onglet oublie la confirmation d'arrêt
        if self._panneau is not None:
            try:
                self._panneau.close()
            except RuntimeError:
                pass

    def partiel(self):
        return bool(((self.rep or {}).get("lecture") or {}).get("partiel"))

    def tic(self):
        if not self.isVisible() or fenetre_reduite(self):
            return
        periode = PERIODE_PARTIEL_S if (self.rep is None or self.partiel()) else PERIODE_S
        if self.horloge() - self.t_demande >= periode or self._a_ranger:
            t0 = self.horloge()
            if self.acces.lire("/v3/claude", lambda c, d, e: self._recu(*en_dict(c, d, e), t_envoi=t0),
                               cle="claude") is not None:
                self.t_demande = t0

    def relire(self):
        """Relecture tout de suite (après une action), si l'onglet est affiché."""
        self.t_demande = -1e12
        self.tic()

    # ---- réponses
    def _recu(self, code, d, t_envoi=None):
        if code != 200 or not isinstance(d.get("projets"), list):
            self.erreur = d.get("erreur") or f"Réponse illisible ({code})."
            self._statut()
            if self.rep is None:
                self.tableau.vide = self.erreur
                self.tableau.definir([])
            return
        self.erreur = None
        self._t_envoi = self.horloge() if t_envoi is None else t_envoi
        self.rep = d = borner(d)
        nouveau = construire(d)
        if self._a_ranger:
            self._a_ranger = False
            self.rangs = {}
            ranger(nouveau, self.rangs)
            self.arbre = fusionner([], nouveau, self.rangs)
        else:
            self.arbre = fusionner(self.arbre, nouveau, self.rangs)
        self._replis_defaut(self.arbre)
        self._oublier_confirmes()
        self._montrer_arbre()
        self._montrer_totaux()
        self._statut()
        self._montrer_reprise()
        self._montrer_detail()
        self._montrer_actions()
        if self.corbeille is None and self.corbeille_erreur != SUPPR_ANCIEN:
            self.lire_corbeille()                # 3.4 : une fois au 1er relevé réussi, puis après chaque action

    def _replis_defaut(self, noeuds):
        """Première vue d'un élément : projets et agents dépliés ; discussions REPLIÉES (J22, n° 7), même ouvertes.
        Appliqué une seule fois par élément : ensuite seul le geste de Louis change self.deplies."""
        for n in noeuds:
            if n["cle"] not in self._vus:
                self._vus.add(n["cle"])
                if n["genre"] in ("projet", "agent"):
                    self.deplies.add(n["cle"])
            self._replis_defaut(n["enfants"])

    def basculer(self, cle):
        if cle in self.deplies:
            self.deplies.discard(cle)
        else:
            self.deplies.add(cle)
        self._montrer_arbre()

    # ---- J23 : discussions, cases, actions
    def _noeud(self, cle):
        """Nœud (même grisé) de la clé, cherché dans tout l'arbre (les lignes repliées n'ont pas de ligne affichée)."""
        pile = list(self.arbre)
        while pile:
            n = pile.pop()
            if n["cle"] == cle:
                return n
            pile.extend(n["enfants"])
        return None

    def _discussion(self, cle):
        n = self._noeud(cle)
        return n if n is not None and n["genre"] == "discussion" else None

    def _par_session(self):
        res = {}
        pile = list(self.arbre)
        while pile:
            n = pile.pop()
            if n["genre"] == "discussion" and not n["gris"] and session_de(n["d"]):
                res[session_de(n["d"])] = n
            pile.extend(n["enfants"])
        return res

    def routes_ok(self):
        """Vrai si le relais sait lancer (champ « lancee » présent) et qu'aucune route J23 n'a répondu 404."""
        if self.routes_absentes or self.rep is None:
            return False
        return any("lancee" in d for p in self.rep.get("projets") or [] for d in p.get("discussions") or [])

    def raison_lancer(self):
        """None si le relais sait lancer maintenant ; sinon pourquoi : relais ancien, ou « lancer » = {"permis":
        false, "raison"} de /v3/claude (relecture du lot S : griser AVANT le clic, pas attendre un 403)."""
        if not self.routes_ok():
            return RELAIS_ANCIEN
        l = (self.rep or {}).get("lancer")
        if isinstance(l, dict) and l.get("permis") is False:
            r = str(l.get("raison") or "lancement indisponible sur le serveur")[:200]
            return "Lancement impossible : " + r + ("" if r.endswith(".") else ".")
        return None

    def raison_case(self, n):
        """None si la discussion peut être cochée, sinon pourquoi (infobulle, barre d'actions). 3.4 : cochable si
        arrêtée (lancer, supprimer) OU lancée par le serveur, même en erreur (arrêter) ; jamais « ailleurs »."""
        if n is None or n["gris"]:
            return "La discussion n'apparaît plus dans le dernier relevé."
        if not self.routes_ok():
            return RELAIS_ANCIEN
        s = session_de(n["d"])
        if s is None:
            return "Identifiant de session absent : aucune action possible."
        if s in self.en_cours:
            return "Une demande est en cours pour cette discussion."
        e = etat_lancement(n["d"])
        if e == "ailleurs":
            return "Ouverte ailleurs (terminal web, PC) : ni lançable ni arrêtable d'ici."
        r = self.resultats.get(s)
        if r and e == "arretee" and r["etat"] in ("lancee", "deja_lancee"):
            return "Lancée à l'instant : en attente du prochain relevé."
        if r and e in ("serveur", "mort") and r["etat"] == "arretee":
            return "Arrêtée à l'instant : en attente du prochain relevé."
        if r and r["etat"] == "supprimee":
            return "Supprimée à l'instant : en attente du prochain relevé."
        if e == "arretee" and self.raison_lancer() is not None and self.raison_supprimer(n) is not None:
            return self.raison_lancer()
        return None if e in GROUPE else RELAIS_ANCIEN

    def basculer_case(self, cle):
        n = self._discussion(cle)
        s = session_de(n["d"]) if n is not None else None
        if s is not None and s in self.coches:
            del self.coches[s]
            self.message = ("", "doux")
        else:
            r = self.raison_case(n)
            if r is None and len(self.coches) >= MAX_LANCER:
                r = f"{MAX_LANCER} discussions au plus à la fois."
            if r is not None:
                self.message = (r, "att_txt")
            else:
                self.coches[s] = GROUPE[etat_lancement(n["d"])]
                self.resultats.pop(s, None)          # un nouveau choix efface l'ancien échec de la ligne
                self.message = ("", "doux")
        self._montrer_arbre()
        self._montrer_actions()
        return s is not None and s in self.coches

    def mode(self):
        """Mode du bouton d'action, calculé depuis les cases cochées (seule source) : "vide" | "lancer" |
        "arreter" | "mixte"."""
        g = set(self.coches.values())
        if not g:
            return "vide"
        return g.pop() if len(g) == 1 else "mixte"

    def action(self):
        """Clic sur le bouton d'action : lancer ou armer l'arrêt, selon la sélection."""
        m = self.mode()
        if m == "lancer":
            return self.lancer()
        if m == "arreter":
            return self.armer_arret()
        return None

    def cocher(self, session):
        """Cocher par identifiant de session (tests, captures) ; rend vrai si la case est cochée."""
        n = self._par_session().get(session)
        if n is None:
            return False
        if session in self.coches:
            return True
        return self.basculer_case(n["cle"])

    def lancer(self):
        """« Lancer en Remote Control (N) » : UNE demande pour toutes les cases (1 à 10) ; rien si une demande est
        déjà en vol, si une confirmation est ouverte ou si le relais ne sait pas lancer."""
        if self.mode() != "lancer" or self.raison_lancer() is not None or self.confirmation is not None \
                or self.serie is not None or self.acces.en_vol("claude_lancer") or len(self.coches) > MAX_LANCER:
            return None
        sessions = list(self.coches)
        n = self.acces.envoyer("/v3/claude/lancer", {"sessions": sessions},
                               lambda c, d, e: self._lancer_recu(sessions, *en_dict(c, d, e)), cle="claude_lancer")
        if n is None:
            return None
        for x in sessions:
            self.en_cours[x] = "lancer"
        self.message = (f"Lancement de {pluriel(len(sessions), 'discussion')} sur le serveur…", "doux")
        self._montrer_arbre()
        self._montrer_actions()
        return n

    def _heure(self):
        return datetime.fromtimestamp(self.horloge()).strftime("%H:%M")

    def _poser_resultat(self, session, etat, raison=""):
        self.resultats[session] = {"etat": etat, "raison": str(raison or "")[:200], "t": self.horloge()}

    def _lancer_recu(self, sessions, code, d):
        # Toutes les cases de la demande sont décochées, quel que soit le résultat (lu sur chaque ligne) : le bouton
        # redevient gris. Sinon, sur un réseau rapide, le 2e clic d'un double-clic relançait les échecs restés cochés
        # (trouvé par test_lancer_double_clic_une_demande_resultats_sur_les_lignes). Relancer = recocher (un geste).
        for x in sessions:
            self.coches.pop(x, None)
            if self.en_cours.get(x) == "lancer":
                del self.en_cours[x]
        res = []
        if code == 200 and isinstance(d.get("resultats"), list):
            vus = {}
            for r in d["resultats"]:
                if isinstance(r, dict) and r.get("session") in sessions:
                    e = r.get("etat") if r.get("etat") in ("lancee", "deja_lancee", "echec") else "echec"
                    vus[r["session"]] = (e, r.get("raison") or ("réponse illisible" if e == "echec" else ""))
            for x in sessions:
                e, raison = vus.get(x, ("echec", "pas de réponse du relais pour cette discussion"))
                self._poser_resultat(x, e, raison)
                res.append((e, raison))
            self.message = (f"Lancement à {self._heure()} : {resume_resultats(res)}.",
                            "danger_txt" if all(e == "echec" for e, _r in res) else
                            ("att_txt" if any(e == "echec" for e, _r in res) else "ok_txt"))
        else:
            if code == 404:
                self.routes_absentes = True
                raison = "relais à mettre à jour"
                self.message = (RELAIS_ANCIEN, "att_txt")
            elif code == 0:
                raison = "relais injoignable"
                self.message = ("Relais injoignable : rien n'est sûr. Recoche et relance : une discussion déjà "
                                "lancée ne le sera pas deux fois (réponse « déjà lancée »).", "danger_txt")
            else:
                raison = d.get("erreur") or f"refus du relais ({code})"
                self.message = (f"Lancement refusé : {raison}", "danger_txt")
            for x in sessions:
                self._poser_resultat(x, "echec", raison)
        self._montrer_arbre()
        self._montrer_detail()
        self._montrer_actions()
        self.relire()

    # ---- arrêter / supprimer (R2 : confirmation dans le bandeau ; R4 : seulement ce que le serveur a lancé)
    def raison_arret(self, n):
        if n is None or n["gris"]:
            return "La discussion n'apparaît plus dans le dernier relevé."
        if not self.routes_ok():
            return RELAIS_ANCIEN
        e = etat_lancement(n["d"])
        s = session_de(n["d"])
        if s is not None and s in self.en_cours:
            return "Une demande est en cours pour cette discussion."
        if e == "ailleurs":
            return "Ouverte ailleurs (terminal web, PC) : pas arrêtable d'ici."
        if e not in ("serveur", "mort") or s is None:
            return "Pas lancée par le serveur : rien à arrêter."
        return None

    def raison_supprimer(self, n):
        """None si la discussion peut aller à la corbeille : seulement une discussion arrêtée et fermée."""
        if n is None or n["gris"]:
            return "La discussion n'apparaît plus dans le dernier relevé."
        if not self.routes_ok() or self.suppr_absente or "supprimer" not in (self.rep or {}):
            return SUPPR_ANCIEN
        sp = self.rep.get("supprimer")
        if isinstance(sp, dict) and sp.get("permis") is False:
            r = str(sp.get("raison") or "suppression indisponible sur le serveur")[:200]
            return "Suppression impossible : " + r + ("" if r.endswith(".") else ".")
        s = session_de(n["d"])
        if s is None:
            return "Identifiant de session absent : impossible de la supprimer."
        if s in self.en_cours:
            return "Une demande est en cours pour cette discussion."
        e = etat_lancement(n["d"])
        if e == "ailleurs":
            return "Ouverte ailleurs (terminal web, PC) : la fermer d'abord."
        if e in ("serveur", "mort"):
            return "Lancée sur le serveur : l'arrêter d'abord."
        if n["d"].get("vivante"):
            return "Discussion ouverte : la fermer d'abord."
        return None

    def raison_suppression_selection(self):
        """None si « Supprimer (N) » est possible : des cases cochées, toutes arrêtées, toutes supprimables."""
        if self.mode() != "lancer":
            return "Coche des discussions arrêtées pour les supprimer (corbeille restaurable)."
        par = self._par_session()
        for s in self.coches:
            r = self.raison_supprimer(par.get(s))
            if r is not None:
                return r
        return None

    def _armer(self, action, sessions, question):
        self.confirmation = {"action": action, "sessions": list(sessions)}
        self._t_conf.start(CONFIRMATION_S * 1000)
        self.message = (question, "danger_txt")
        self._montrer_actions()
        return True

    def _occupe(self):
        return self.confirmation is not None or self.serie is not None or self.acces.en_vol("claude_lancer")

    def _refus(self, r):
        self.message = (r, "att_txt")
        self._montrer_actions()
        return False

    @staticmethod
    def _court(titre):
        t = str(titre or "discussion")
        return t if len(t) <= 40 else t[:39] + "…"

    def armer_arret(self):
        """« Arrêter (N) » : ouvre le bandeau de confirmation pour les cases cochées (toutes lancées sur le serveur)."""
        if self.mode() != "arreter" or self._occupe():
            return False
        par = self._par_session()
        for s in self.coches:
            r = self.raison_arret(par.get(s))
            if r is not None:
                return self._refus(r)
        return self._armer("arreter", list(self.coches), self._question("arreter", list(self.coches)))

    def demander_arret(self, cle):
        """Menu de la ligne « Arrêter… » : même bandeau, pour cette seule discussion."""
        n = self._discussion(cle)
        r = self.raison_arret(n) or ("Une autre action est en cours." if self._occupe() else None)
        if r is not None:
            return self._refus(r)
        s = session_de(n["d"])
        return self._armer("arreter", [s], self._question("arreter", [s]))

    def armer_suppression(self):
        """« Supprimer (N) » : bandeau de confirmation pour les cases cochées (toutes arrêtées)."""
        r = self.raison_suppression_selection() or ("Une autre action est en cours." if self._occupe() else None)
        if r is not None:
            return self._refus(r)
        return self._armer("supprimer", list(self.coches), self._question("supprimer", list(self.coches)))

    def demander_suppression(self, cle):
        """Menu de la ligne « Supprimer… »."""
        n = self._discussion(cle)
        r = self.raison_supprimer(n) or ("Une autre action est en cours." if self._occupe() else None)
        if r is not None:
            return self._refus(r)
        s = session_de(n["d"])
        return self._armer("supprimer", [s], self._question("supprimer", [s]))

    def _question(self, action, sessions):
        if action == "arreter":
            if len(sessions) == 1:
                return (f"Arrêter « {self._court(self._titre_session(sessions[0]))} » sur le serveur ? Sa session "
                        "tmux sera fermée ; elle reste reprenable.")
            return (f"Arrêter {len(sessions)} discussions sur le serveur ? Leurs sessions tmux seront fermées ; "
                    "elles restent reprenables.")
        if len(sessions) == 1:
            return (f"Supprimer « {self._court(self._titre_session(sessions[0]))} » ? Elle va dans la corbeille "
                    "de l'onglet, restaurable.")
        return f"Supprimer {len(sessions)} discussions ? Elles vont dans la corbeille de l'onglet, restaurables."

    @property
    def arret_arme(self):
        """Sessions dont l'arrêt attend « Confirmer » (lecture seule, tirée de self.confirmation)."""
        c = self.confirmation
        return list(c["sessions"]) if c is not None and c["action"] == "arreter" else None

    def annuler_confirmation(self):
        """Annuler, Échap (protocole du socle), minuteur de CONFIRMATION_S, onglet quitté ; vrai si annulée."""
        if self.confirmation is None:
            return False
        self.confirmation = None
        self._t_conf.stop()
        self.message = ("", "doux")
        self._montrer_actions()
        return True

    def confirmer(self):
        """« Confirmer l'arrêt / la suppression » : UNE série de N demandes, l'une après l'autre (le serveur prend une
        discussion par demande) ; chaque résultat sur sa ligne. Un 2e clic tombe à vide (confirmation consommée)."""
        c = self.confirmation
        if c is None:
            return None
        self.confirmation = None
        self._t_conf.stop()
        if self.serie is not None:
            return self._refus("Une série de demandes est déjà en cours.")
        for x in c["sessions"]:
            self.en_cours[x] = c["action"]
            self.coches.pop(x, None)
        self.serie = {"action": c["action"], "file": list(c["sessions"]), "bilan": []}
        self.message = (("Arrêt" if c["action"] == "arreter" else "Suppression") + " en cours…", "doux")
        self._montrer_arbre()
        self._montrer_actions()
        return self._suivant()

    confirmer_arret = confirmer

    def _suivant(self):
        sr = self.serie
        if sr is None:
            return None
        if not sr["file"]:
            self._fin_serie()
            return None
        s = sr["file"][0]
        route = "/v3/claude/arreter" if sr["action"] == "arreter" else "/v3/claude/supprimer"
        n = self.acces.envoyer(route, {"session": s, "confirme": True},
                               lambda c, d, e: self._serie_recu(s, *en_dict(c, d, e)), cle="claude_serie")
        if n is None:                          # impossible (une demande de la série déjà en vol) : attendre sa fin
            return None
        return n

    def _serie_recu(self, ses, code, d):
        sr = self.serie
        if sr is None or not sr["file"] or sr["file"][0] != ses:
            return
        sr["file"].pop(0)
        act = sr["action"]
        if self.en_cours.get(ses) == act:
            del self.en_cours[ses]
        if code == 200:
            self._poser_resultat(ses, "arretee" if act == "arreter" else "supprimee")
            sr["bilan"].append(("ok", ""))
        else:
            if act == "arreter":
                raison = {404: "pas lancée par le serveur (déjà arrêtée ?)",
                          409: "ouverte ailleurs : pas arrêtable d'ici", 0: "relais injoignable"}.get(code)
            else:
                raison = {404: "discussion introuvable", 409: "vivante ou lancée : l'arrêter d'abord",
                          0: "relais injoignable"}.get(code)
                if code == 404 and not str(d.get("erreur") or "").startswith("discussion"):
                    self.suppr_absente = True
                    raison = "relais à mettre à jour"
            if code in (400, 404, 409) and d.get("erreur") and raison != "relais à mettre à jour":
                raison = str(d["erreur"])
            raison = raison or d.get("erreur") or f"refus du relais ({code})"
            self._poser_resultat(ses, "echec", raison)
            sr["bilan"].append(("echec", raison))
        self._montrer_arbre()
        self._suivant()
        self._montrer_detail()
        self._montrer_actions()

    def _fin_serie(self):
        sr, self.serie = self.serie, None
        ok = sum(1 for e, _r in sr["bilan"] if e == "ok")
        ko = [r for e, r in sr["bilan"] if e == "echec"]
        mot = ("arrêtée", "arrêtées") if sr["action"] == "arreter" else ("supprimée", "supprimées")
        t = f"{'Arrêt' if sr['action'] == 'arreter' else 'Suppression'} à {self._heure()} : " + " · ".join(
            x for x in ((pluriel(ok, *mot) if ok else ""),
                        (pluriel(len(ko), "échec") + f" ({' ; '.join(list(dict.fromkeys(ko))[:3])})" if ko else ""))
            if x) + "."
        self.message = (t, "danger_txt" if ko and not ok else ("att_txt" if ko else "ok_txt"))
        self._montrer_actions()
        self.relire()
        if sr["action"] == "supprimer":
            self.lire_corbeille()

    # ---- corbeille (3.4)
    def lire_corbeille(self):
        if not self.isVisible():
            return None
        return self.acces.lire("/v3/claude/corbeille", lambda c, d, e: self._corbeille_recue(*en_dict(c, d, e)),
                               cle="claude_corbeille")

    def _corbeille_recue(self, code, d):
        if code == 200 and isinstance(d.get("discussions"), list):
            self.corbeille = [x for x in d["discussions"] if isinstance(x, dict) and session_de(x)][:1000]
            self.corbeille_erreur = None
        elif code == 404:
            self.corbeille, self.corbeille_erreur = None, SUPPR_ANCIEN
        else:
            self.corbeille_erreur = d.get("erreur") or ("relais injoignable" if code == 0 else f"réponse {code}")
        self._montrer_corbeille()

    def _montrer_corbeille(self):
        n = len(self.corbeille) if self.corbeille is not None else None
        t = f"Corbeille ({n})" if n is not None else "Corbeille"
        if self.b_corbeille.texte != t:
            self.b_corbeille.definir_texte(t)
        actif = self.corbeille is not None
        if self.b_corbeille.isEnabled() != actif:
            self.b_corbeille.setEnabled(actif)
        b = (f"Corbeille de l'onglet : {pluriel(n, 'discussion supprimée', 'discussions supprimées')}, restaurables"
             if actif else (self.corbeille_erreur or "Lecture de la corbeille…"))
        if self.b_corbeille.toolTip() != b:
            self.b_corbeille.setToolTip(b)

    def ouvrir_corbeille(self):
        """Panneau SOUS le bouton (jamais sous le curseur), figé pendant qu'il est ouvert."""
        if self.corbeille is None:
            return None
        if self._panneau is not None:
            try:
                self._panneau.close()
            except RuntimeError:
                pass
        self.restaurations = {}
        m = PanneauCorbeille(self, self.corbeille)
        m.destroyed.connect(lambda *_a, m_=m: setattr(self, "_panneau", None) if self._panneau is m_ else None)
        self._panneau = m
        m.adjustSize()
        b = self.b_corbeille
        pos = b.mapToGlobal(QPoint(b.width() - m.width(), b.height() + 4))
        m.move(pos)
        m.show()
        return m

    def raison_restaurer(self, s):
        if self.corbeille_erreur == SUPPR_ANCIEN:
            return SUPPR_ANCIEN
        if self.en_cours_corbeille is not None:
            return "Une restauration est en cours."
        return None

    def restaurer(self, session):
        if self.raison_restaurer(session) is not None or self.restaurations.get(session) == "ok":
            return None
        n = self.acces.envoyer("/v3/claude/restaurer", {"session": session},
                               lambda c, d, e: self._restaure(session, *en_dict(c, d, e)), cle="claude_restaurer")
        if n is not None:
            self.en_cours_corbeille = session
            self._rafraichir_panneau()
        return n

    def _restaure(self, ses, code, d):
        self.en_cours_corbeille = None
        titre = next((str(x.get("titre") or "discussion") for x in self.corbeille or [] if x.get("session") == ses),
                     "discussion")
        if code == 200:
            self.restaurations[ses] = "ok"
            self.message = (f"« {self._court(titre)} » restaurée à {self._heure()}.", "ok_txt")
        else:
            r = d.get("erreur") or {0: "relais injoignable", 404: "route absente (relais à mettre à jour)",
                                    409: "déjà présente dans l'onglet"}.get(code) or f"refus du relais ({code})"
            self.restaurations[ses] = str(r)[:120]
            self.message = (f"Restauration de « {self._court(titre)} » : échec ({r}).", "danger_txt")
        self._rafraichir_panneau()
        self._montrer_actions()
        self.lire_corbeille()
        self.relire()

    def _rafraichir_panneau(self):
        if self._panneau is not None:
            try:
                self._panneau.rafraichir()
            except RuntimeError:
                self._panneau = None

    def _raison_confirmation(self, action, n):
        return self.raison_arret(n) if action == "arreter" else self.raison_supprimer(n)

    def _titre_session(self, s):
        n = self._par_session().get(s)
        return str(n["d"].get("titre") or "discussion") if n is not None else "discussion"

    # ---- toujours au démarrage (épingle)
    def epinglee(self, n):
        """État de l'épingle : celui que le relais vient de répondre (en attente du relevé), sinon le relevé."""
        s = session_de(n["d"])
        if s in self.epingles:
            return self.epingles[s]["v"]
        return n["d"].get("epinglee") is True

    def raison_epingle(self, n):
        """None si « Toujours au démarrage » peut basculer ; sinon pourquoi (maximum « epinglees_max » du relais)."""
        s = session_de(n["d"]) if n is not None else None
        if n is None or n["gris"] or s is None:
            return "Discussion introuvable dans le dernier relevé."
        if not self.routes_ok():
            return RELAIS_ANCIEN
        if s in self.en_cours:
            return "Une demande est en cours pour cette discussion."
        mx = (self.rep or {}).get("epinglees_max")
        if not self.epinglee(n) and isinstance(mx, int) and not isinstance(mx, bool):
            nb = sum(1 for x in self._par_session().values() if self.epinglee(x))
            if nb >= mx:
                return f"{mx} discussions épinglées au plus : en retirer une d'abord."
        return None

    def basculer_epingle(self, cle):
        n = self._discussion(cle)
        r = self.raison_epingle(n)
        if r is not None:
            self.message = (r, "att_txt")
            self._montrer_actions()
            return None
        s = session_de(n["d"])
        if self.acces.en_vol("claude_epingler"):
            return None
        voulu = not self.epinglee(n)
        r = self.acces.envoyer("/v3/claude/epingler", {"session": s, "epinglee": voulu},
                               lambda c, d, e: self._epingle_recue(s, voulu, *en_dict(c, d, e)), cle="claude_epingler")
        if r is not None:
            self.en_cours[s] = "epingler"
            self._montrer_arbre()
            self._montrer_actions()
        return r

    def _epingle_recue(self, ses, voulu, code, d):
        if self.en_cours.get(ses) == "epingler":
            del self.en_cours[ses]
        titre = self._titre_session(ses)
        if code == 200:
            v = d.get("epinglee") if isinstance(d.get("epinglee"), bool) else voulu
            self.epingles[ses] = {"v": v, "t": self.horloge()}
            self.message = ((f"« {titre} » sera lancée à chaque démarrage du serveur." if v else
                             f"« {titre} » ne sera plus lancée au démarrage."), "ok_txt")
        else:
            if code == 404 and not d.get("erreur", "").startswith("discussion"):
                self.routes_absentes = True
            raison = d.get("erreur") or ("relais injoignable" if code == 0 else f"refus du relais ({code})")
            self.message = (f"« Toujours au démarrage » de « {titre} » : échec ({raison}).", "danger_txt")
        self._montrer_arbre()
        self._montrer_detail()
        self._montrer_actions()
        self.relire()

    # ---- ouvrir dans le Terminal
    def ouvrir_dans_terminal(self, cle):
        n = self._discussion(cle)
        nom = tmux_de(n["d"]) if n is not None and not n["gris"] else None
        if nom is None:
            self.message = ("Seule une discussion lancée par le serveur s'ouvre dans le Terminal.", "att_txt")
            self._montrer_actions()
            return False
        self.message = (f"Ouverture de « {n['d'].get('titre') or nom} » dans le Terminal…", "doux")
        self._montrer_actions()
        self.ouvrir_terminal.emit(nom, str(n["d"].get("titre") or ""))
        return True

    def resultat_terminal(self, ok, texte):
        """Réponse de l'onglet Terminal (fenetre.py) : toujours un message (R3)."""
        self.message = (texte, "doux" if ok else "danger_txt")
        self._montrer_actions()

    # ---- menu d'une ligne (« ⋯ », clic droit, touche Menu)
    def menu_discussion(self, cle, pos=None):
        """Menu de la discussion : Ouvrir dans le Terminal · Toujours au démarrage · Arrêter… Chaque action grisée
        porte sa raison en infobulle. Ouvert SOUS la ligne (jamais sous le curseur). Rend le QMenu."""
        n = self._discussion(cle)
        if n is None:
            return None
        if self._menu is not None:
            try:
                self._menu.close()                  # un seul menu à la fois (détruit à sa fermeture)
            except RuntimeError:
                pass
        m = QMenu(self)
        m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        m.destroyed.connect(lambda *_a, m_=m: setattr(self, "_menu", None) if self._menu is m_ else None)
        m.setToolTipsVisible(True)
        titre = str(n["d"].get("titre") or "discussion")
        titre = titre if len(titre) <= 60 else titre[:59] + "…"
        if n["gris"]:
            # Plus dans le dernier relevé (mise à la corbeille, fermée) : tout est grisé ; le DIRE en tête du menu,
            # sinon un menu entièrement gris ressemble à une panne (Louis, 02/01/2027).
            s = session_de(n["d"])
            dans = s is not None and any(session_de(x) == s for x in (self.corbeille or []))
            titre += " · dans la corbeille (Corbeille › Restaurer)" if dans else " · plus dans le dernier relevé"
        tete = m.addAction(titre)
        tete.setEnabled(False)
        m.addSeparator()
        nom = tmux_de(n["d"]) if not n["gris"] else None
        a = m.addAction("Ouvrir dans le Terminal", lambda: self.ouvrir_dans_terminal(cle))
        a.setEnabled(nom is not None)
        a.setToolTip(f"Rattacher la session tmux {nom}" if nom else
                     "Seule une discussion lancée par le serveur s'ouvre dans le Terminal.")
        a = m.addAction("Toujours au démarrage", lambda: self.basculer_epingle(cle))
        a.setCheckable(True)
        a.setChecked(self.epinglee(n))
        r = self.raison_epingle(n)
        a.setEnabled(r is None)
        a.setToolTip(r or "Lancée à chaque démarrage du serveur (épingle)")
        m.addSeparator()
        r = self.raison_arret(n)
        a = m.addAction("Arrêter…", lambda: self.demander_arret(cle))
        a.setEnabled(r is None)
        a.setToolTip(r or "Fermer sa session tmux sur le serveur (confirmation demandée)")
        r = self.raison_supprimer(n)
        a = m.addAction("Supprimer…", lambda: self.demander_suppression(cle))
        a.setEnabled(r is None)
        a.setToolTip(r or "Ranger la discussion dans la corbeille de l'onglet (restaurable, confirmation demandée)")
        self._menu = m
        if pos is not None:
            m.popup(pos)
        return m

    # ---- résultats gardés jusqu'à la confirmation du relais
    def _oublier_confirmes(self):
        """Un résultat réussi disparaît quand un relevé DEMANDÉ APRÈS lui le confirme (le relais garde sa réponse
        10 s), ou au bout de GARDE_RESULTAT_S ; un échec reste jusqu'à la prochaine action sur la ligne. Les cases qui
        ne peuvent plus être cochées (lancée ailleurs entre-temps) sont décochées (R1)."""
        par = self._par_session()
        maintenant = self.horloge()
        for s, r in list(self.resultats.items()):
            n = par.get(s)
            vieux = maintenant - r["t"] > GARDE_RESULTAT_S
            apres = self._t_envoi >= r["t"]
            e = etat_lancement(n["d"]) if n is not None else None
            confirme = n is not None and apres and (
                (r["etat"] in ("lancee", "deja_lancee") and e in ("serveur", "mort", "ailleurs"))
                or (r["etat"] == "arretee" and e == "arretee"))
            if r["etat"] != "echec" and (confirme or vieux or n is None):
                del self.resultats[s]
        for s, r in list(self.epingles.items()):
            n = par.get(s)
            if n is None or maintenant - r["t"] > GARDE_RESULTAT_S or (
                    self._t_envoi >= r["t"] and n["d"].get("epinglee") is r["v"]):
                del self.epingles[s]
        changees = []
        for s, g in list(self.coches.items()):
            n = par.get(s)
            if self.raison_case(n) is not None or GROUPE.get(etat_lancement(n["d"])) != g:
                del self.coches[s]             # 3.4 : état changé depuis le clic -> décochée (jamais un autre geste)
                changees.append(s)
        if changees and self.confirmation is None:
            self.message = (f"{pluriel(len(changees), 'discussion a changé', 'discussions ont changé')} d'état depuis "
                            "le clic : case décochée.", "att_txt")
        if self.confirmation is not None and any(
                self._raison_confirmation(self.confirmation["action"], par.get(s)) is not None
                for s in self.confirmation["sessions"]):
            self.annuler_confirmation()        # une cible a changé d'état pendant la question : on la retire

    def _rc(self, n):
        """Données de la colonne Remote Control d'une ligne de discussion (ColonneServeur les dessine)."""
        d = n["d"]
        ses = session_de(d)
        e = etat_lancement(d)
        texte, ton = TEXTES_LANCEMENT.get(e, TEXTES_LANCEMENT[None])
        bulle = {"serveur": f"Lancée par le serveur en Remote Control (tmux {tmux_de(d) or '?'}).",
                 "mort": f"Lancée par le serveur, mais claude s'est arrêté en erreur (tmux {tmux_de(d) or '?'}) : "
                         "« Ouvrir dans le Terminal » montre son message, « Arrêter » ferme la session.",
                 "ailleurs": "Ouverte ailleurs (terminal web, PC) : ni lançable ni arrêtable d'ici.",
                 "arretee": "Pas lancée : cocher la case puis « Lancer en Remote Control »."}.get(e, RELAIS_ANCIEN)
        r = self.resultats.get(ses) if ses else None
        if ses in self.en_cours:
            texte, ton = EN_COURS[self.en_cours[ses]], "doux"
        elif r is not None and r["etat"] in TEXTES_RESULTAT:
            texte, ton = TEXTES_RESULTAT[r["etat"]]
            if r["etat"] == "echec":
                texte = f"échec : {r['raison']}" if r["raison"] else "échec"
                bulle = f"Dernière action : échec ({r['raison'] or 'raison inconnue'})."
            else:
                bulle = f"Dernière action : {texte} (en attente du prochain relevé)."
        raison = self.raison_case(n)
        coche = ses is not None and ses in self.coches
        epingle = self.epinglee(n)
        bulle = ("Case : " + ("cochée" if coche else
                              (raison or ("cocher pour arrêter" if e in ("serveur", "mort") else
                                          "cocher pour lancer en Remote Control ou supprimer"))) + "\n" + bulle
                 + ("\nToujours au démarrage (épinglée)." if epingle else "") + "\n« ⋯ » ou clic droit : actions.")
        return {"coche": coche, "actif": raison is None or coche, "texte": texte, "ton": ton, "epingle": epingle}, bulle

    def _etat_bouton(self):
        """(texte, genre, raison si grisé, infobulle si actif) du bouton d'action : une seule fonction, lue depuis
        les cases cochées (mode), la confirmation ouverte et les demandes en vol."""
        n = len(self.coches)
        if self.acces.en_vol("claude_lancer"):
            return "Lancement…", "", "Lancement en cours.", None
        if self.serie is not None:
            return ("Arrêt…" if self.serie["action"] == "arreter" else "Suppression…"), "", "Demandes en cours.", None
        c = self.confirmation
        if c is not None and c["action"] == "arreter":
            return f"Arrêter ({len(c['sessions'])})", "danger", "Confirmation ouverte : « Confirmer l'arrêt » à droite.", None
        if self.rep is None:
            return TEXTES_ACTION[0], "", "Lecture des discussions…", None
        if not self.routes_ok():
            return TEXTES_ACTION[0], "", RELAIS_ANCIEN, None
        m = self.mode()
        occupe = "Confirmation ouverte." if c is not None else None
        if m == "vide":
            rl = self.raison_lancer()
            return TEXTES_ACTION[0], "", ("Coche des discussions arrêtées pour les lancer ou les supprimer, ou lancées "
                                          "sur le serveur pour les arrêter (10 au plus)."
                                          + (" " + rl if rl else "")), None
        if m == "mixte":
            return "Sélection mixte", "", MIXTE, None
        if m == "lancer":
            r = self.raison_lancer() or occupe
            return (f"Lancer en Remote Control ({n})", "" if r else "primaire", r,
                    f"Lancer {pluriel(n, 'discussion')} en Remote Control sur le serveur")
        return (f"Arrêter ({n})", "danger", occupe,
                f"Arrêter {pluriel(n, 'discussion')} sur le serveur (confirmation demandée)")

    def _montrer_actions(self):
        """Barre d'actions : bouton d'action selon la sélection, « Supprimer (N) », message (R3), bandeau de
        confirmation (bouton plein « Confirmer … » et « Annuler » dans leurs places réservées)."""
        texte, genre, raison, bulle = self._etat_bouton()
        b = self.b_action
        if (b.property("genre") or "") != genre:
            b.setProperty("genre", genre)
            b.definir_texte(texte)
        elif b.texte != texte:
            b.definir_texte(texte)
        if b.isEnabled() != (raison is None):
            b.setEnabled(raison is None)
        if b.toolTip() != (raison or bulle):
            b.setToolTip(raison or bulle)
        # « Supprimer (N) » : seulement des arrêtées cochées ; grisé sinon, avec la raison
        n = len(self.coches)
        c = self.confirmation
        rs = self.raison_suppression_selection() if self.rep is not None else "Lecture des discussions…"
        if rs is None and (self.serie is not None or self.acces.en_vol("claude_lancer")):
            rs = "Une autre action est en cours."
        if rs is None and c is not None and c["action"] != "supprimer":
            rs = "Confirmation ouverte."
        if c is not None and c["action"] == "supprimer":
            ts, rs = f"Supprimer ({len(c['sessions'])})", "Confirmation ouverte : « Confirmer la suppression » à droite."
        else:
            ts = f"Supprimer ({n})" if n and self.mode() == "lancer" else "Supprimer"
        if self.b_supprimer.texte != ts:
            self.b_supprimer.definir_texte(ts)
        if self.b_supprimer.isEnabled() != (rs is None):
            self.b_supprimer.setEnabled(rs is None)
        bs = rs or f"Ranger {pluriel(n, 'discussion')} dans la corbeille de l'onglet (restaurables)"
        if self.b_supprimer.toolTip() != bs:
            self.b_supprimer.setToolTip(bs)
        # bandeau
        ouvert = c is not None
        if ouvert and self.b_confirmer.texte != CONFIRMER[c["action"]]:
            self.b_confirmer.definir_texte(CONFIRMER[c["action"]])
        for w in (self.b_confirmer, self.b_annuler):
            if w.isHidden() == ouvert:
                w.setVisible(ouvert)
        self.actions.poser_danger(ouvert)
        t, role = self.message
        if not t:
            if self.rep is not None and not self.routes_ok():
                t, role = RELAIS_ANCIEN, "att_txt"
            elif self.mode() == "mixte":
                t, role = MIXTE, "att_txt"
            elif self.mode() == "lancer" and self.raison_lancer() is not None:
                t, role = self.raison_lancer(), "att_txt"
            elif self.mode() == "lancer":
                t, role = (f"{pluriel(n, 'discussion arrêtée cochée', 'discussions arrêtées cochées')} : les lancer "
                           "en Remote Control sur le serveur, ou les supprimer (corbeille restaurable).", "doux")
            elif self.mode() == "arreter":
                t, role = (f"{pluriel(n, 'discussion lancée cochée', 'discussions lancées cochées')} : « Arrêter » "
                           "ferme leurs sessions tmux sur le serveur (confirmation demandée).", "doux")
            else:
                t, role = ("Coche des discussions : arrêtées pour les lancer en Remote Control ou les supprimer, "
                           "lancées pour les arrêter ; « ⋯ » ou clic droit sur une ligne : autres actions.", "discret")
        if self.t_message.text() != t:
            self.t_message.setText(t)
        self.t_message.definir_role(role)
        self._montrer_corbeille()

    # ---- affichage
    def _montrer_reprise(self):
        t, te, bulle = textes_reprise((self.rep or {}).get("reprise"), self.horloge())
        for w, x in ((self.t_reprise, t), (self.t_reprise_echecs, te)):
            if w.text() != x:
                w.setText(x)
            if w.toolTip() != bulle:
                w.setToolTip(bulle)

    def _statut(self):
        if self.erreur:
            t, r = self.erreur, "danger_txt"
        elif self.rep is None:
            t, r = "Lecture des discussions…", "doux"
        elif not self.rep.get("disponible", True):
            t, r = str(self.rep.get("message") or "Journaux de Claude introuvables."), "att_txt"
        else:
            nd = sum(len(p.get("discussions") or []) for p in self.rep.get("projets") or [])
            viv = sum(1 for p in self.rep.get("projets") or [] for d in p.get("discussions") or [] if d.get("vivante"))
            srv = sum(1 for p in self.rep.get("projets") or [] for d in p.get("discussions") or []
                      if etat_lancement(d) in ("serveur", "mort"))
            t = (f"{nd} discussion{'s' if nd > 1 else ''} · {viv} ouverte{'s' if viv > 1 else ''}"
                 + (f" · {srv} sur le serveur" if srv else "")
                 + f" · relevé à {heure_iso(self.rep.get('heure'))}")
            if self.partiel():
                t += " · lecture des journaux en cours"
            r = "doux"
        if self.statut.role != r:
            self.statut.definir_role(r)
        if self.statut.text() != t:
            self.statut.setText(t)

    def _ligne(self, n, niveau):
        d, g = n["d"], n["genre"]
        partiel = self.partiel()
        cel, tons, bulle = {}, {}, None
        if g in ("projet", "autres"):
            nb = len(n["enfants"])
            cel = {"nom": str(d.get("nom") or "Projet"), "tokens": tokens_txt(d.get("tokens"), partiel)
                   if g == "projet" else ""}
            if g == "projet":
                cel["etat"] = f"{d.get('vivantes') or 0} ouverte{'s' if (d.get('vivantes') or 0) > 1 else ''}"
            else:
                cel["etat"] = f"{nb} processus"
        elif g == "discussion":
            et, ton = ETATS_DISCUSSION.get(d.get("etat") or "inconnu", (str(d.get("etat")), "doux"))
            cel = {"nom": str(d.get("titre") or "discussion"), "etat": et,
                   "cpu": cpu_txt(d.get("cpu")) if d.get("vivante") else "",
                   "ram": ram_txt(d.get("ram_mo")) if d.get("vivante") else "",
                   # ancienne discussion (hors de la fenêtre lue par le relais) : jamais « lecture en cours »
                   "tokens": "—" if d.get("hors_fenetre") and d.get("tokens") is None
                   else tokens_txt(d.get("tokens"), partiel)}
            tons["etat"] = ton
            rc, bulle_rc = self._rc(n)              # J23 : colonne Remote Control (dessinée par ColonneServeur)
            cel["_rc"] = "|".join(str(v) for v in (rc["coche"], rc["actif"], rc["texte"], rc["ton"], rc["epingle"]))
        elif g == "agent":
            et, ton = ETATS_AGENT.get(d.get("etat"), (str(d.get("etat") or "—"), "doux"))
            cel = {"nom": f"{d.get('description') or 'agent'}", "etat": et,
                   "tokens": tokens_txt(d.get("tokens"), partiel)}
            tons = {"etat": ton, "nom": "texte"}
        else:
            lisible = d.get("_nom") or nom_lisible(d.get("nom"))
            cel = {"nom": f"{lisible} · PID {d.get('pid')}", "etat": duree_txt(d.get("duree_s")),
                   "cpu": cpu_txt(d.get("cpu")), "ram": ram_txt(d.get("ram_mo"))}
            tons = {"nom": "doux"}
            if lisible != str(d.get("nom") or ""):
                bulle = f"{lisible} · PID {d.get('pid')} (nom système : {d.get('nom') or '?'})"
        if cel.get("tokens") == LECTURE:
            tons["tokens"] = "discret"
        elif isinstance(cel.get("tokens"), str) and cel["tokens"].startswith("≈"):
            tons["tokens"] = "att_txt"
        ligne = {"cle": n["cle"], "cellules": cel, "tons": tons, "niveau": niveau, "enfants": bool(n["enfants"]),
                 "deplie": n["cle"] in self.deplies, "gris": n["gris"], "fort": g in ("projet", "autres"),
                 "bulles": {"nom": bulle or cel.get("nom", "")}}
        if g == "discussion":
            ligne["rc"] = rc
            ligne["bulles"]["rc"] = bulle_rc
        return ligne

    def lignes(self):
        """Lignes de l'arbre, fabriquées seulement quand elles sont peintes ou lues (J6, D3 : 300 projets × 300
        discussions fabriquaient 1 800 lignes d'un coup, 0,4 s de gel) ; le parcours, lui, ne fait que noter l'ordre."""
        cles, places = [], {}
        self._index = {}

        def parcourir(noeuds, niveau):
            for n in noeuds:
                cles.append(n["cle"])
                places[n["cle"]] = (n, niveau)
                self._index[n["cle"]] = n
                if n["enfants"] and n["cle"] in self.deplies:
                    parcourir(n["enfants"], niveau + 1)
        parcourir(self.arbre, 0)
        return LignesParesseuses(cles, lambda c: self._ligne(*places[c]))

    def _montrer_arbre(self):
        lignes = self.lignes()
        if not lignes and self.rep is not None:
            self.tableau.vide = str(self.rep.get("message") or "Aucune discussion.")
        self.tableau.definir(lignes)
        self.tableau.selection = self.selection

    def _montrer_totaux(self):
        tot = (self.rep or {}).get("totaux") or {}
        for carte, ligne, cle, nom in ((self.c_jour, self.d_jour, "jour", "minuit"),
                                       (self.c_semaine, self.d_semaine, "semaine", "")):
            t = tot.get(cle) or {}
            if self.rep is None:
                carte.definir("…", "", "lecture des journaux")
                ligne.setText("")
                continue
            if t.get("total") is None:
                carte.definir("…", "", "lecture en cours (aucune estimation)")
                ligne.setText(depuis_txt(t.get("depuis")))
                continue
            v = compact(t["total"])
            carte.definir(("≈ " + v) if t.get("exact") is False else v, "tokens",
                          depuis_txt(t.get("depuis")) + ("" if t.get("exact", True) else " · minimum sûr"))
            ligne.setText(" · ".join(f"{n} {compact(t.get(k)) or '—'}" for k, n in NOMS_TOKENS))

    # ---- détail de la ligne choisie
    def choisir(self, cle):
        self.selection = cle
        self.tableau.choisir(cle, emettre=False)
        self._montrer_detail()

    def _montrer_detail(self):
        n = self._index.get(self.selection)
        lignes = []
        if n is None:
            titre = "Choisis une ligne de l'arbre."
        else:
            d, g = n["d"], n["genre"]
            partiel = self.partiel()
            if g == "projet":
                titre = f"Projet {d.get('nom')}"
                lignes.append(f"{pluriel(len(d.get('discussions') or []), 'discussion')} · "
                              f"{pluriel(d.get('vivantes') or 0, 'ouverte')}")
                lignes += self._tokens_detail(d.get("tokens"), partiel)
                if d.get("tokens_partiels_fenetre"):
                    lignes.append("Tokens des discussions récentes seulement (les anciennes ne sont pas comptées).")
            elif g == "discussion":
                titre = str(d.get("titre") or "discussion")
                et = ETATS_DISCUSSION.get(d.get("etat") or "inconnu", (str(d.get("etat")), ""))[0]
                lignes.append(f"{et} · dossier {d.get('dossier') or '—'} · "
                              + {"nom donné": "nom donné par Louis", "titre automatique": "titre automatique"}.get(
                                  d.get("source_titre"), "titre tiré du dossier"))
                lignes.append(f"Début {heure_iso(d.get('debut'))} · "
                              f"dernière activité {heure_iso(d.get('derniere_activite'))}")
                lignes.append(f"{pluriel(len(d.get('agents') or []), 'agent')} · {len(d.get('processus') or [])} processus"
                              + (f" · CPU {cpu_txt(d.get('cpu'))} % · RAM {ram_txt(d.get('ram_mo'))}"
                                 if d.get("vivante") else ""))
                if d.get("hors_fenetre") and d.get("tokens") is None:
                    lignes.append("Tokens : non comptés (ancienne discussion, hors de la fenêtre lue par le relais)")
                else:
                    lignes += self._tokens_detail(d.get("tokens"), partiel)
                    tp = tokens_txt(d.get("tokens_principal"), partiel)
                    ta = tokens_txt(d.get("tokens_agents"), partiel)
                    lignes.append(f"Session principale {tp} · agents {ta}")
                lignes.insert(1, self._detail_rc(n))         # J23 : lancement en Remote Control (visible d'abord)
            elif g == "agent":
                titre = str(d.get("description") or "agent")
                et = ETATS_AGENT.get(d.get("etat"), (str(d.get("etat") or "—"), ""))[0]
                lignes.append(f"{d.get('type') or 'agent'} · {et}"
                              + (" · arrière-plan" if d.get("arriere_plan") else ""))
                lignes.append(f"Début {heure_iso(d.get('debut'))} · durée {duree_txt(d.get('duree_s'))}"
                              + (f" · fin {heure_iso(d.get('fin'))}" if d.get("fin") else ""))
                if d.get("lot"):
                    lignes.append(f"Lot : {d.get('lot')}")
                lignes += self._tokens_detail(d.get("tokens"), partiel)
            elif g == "autres":
                titre = "Autres processus Claude"
                lignes.append("Processus du groupe Claude rattachés à aucune discussion ouverte.")
            else:
                titre = f"{d.get('_nom') or nom_lisible(d.get('nom'))} · PID {d.get('pid')}"
                lignes.append(("Processus principal de la discussion" if d.get("principal") else
                               f"Lancé par le PID {d.get('ppid')}") + f" · nom système « {d.get('nom') or '?'} »")
                lignes.append(f"CPU {cpu_txt(d.get('cpu'))} % · RAM {ram_txt(d.get('ram_mo'))} · "
                              f"depuis {duree_txt(d.get('duree_s'))}")
                lignes.append("Pour l'arrêter : onglet Processus (étiquette « Claude »).")
            if n["gris"]:
                lignes.insert(0, "N'apparaît plus dans le dernier relevé.")
        self.detail_titre.setText(titre)
        for i, t in enumerate(self.detail_lignes):
            t.setText(lignes[i] if i < len(lignes) else "")
            t.setVisible(i < len(lignes))

    def _detail_rc(self, n):
        e = etat_lancement(n["d"])
        if e is None:
            return "Remote Control : " + RELAIS_ANCIEN
        t = {"serveur": f"lancée par le serveur (tmux {tmux_de(n['d']) or '?'})",
             "mort": f"lancée par le serveur, claude arrêté en erreur (tmux {tmux_de(n['d']) or '?'})",
             "ailleurs": "ouverte ailleurs (pas arrêtable d'ici)", "arretee": "pas lancée"}[e]
        t = "Remote Control : " + t + (" · toujours au démarrage" if self.epinglee(n) else "")
        r = self.resultats.get(session_de(n["d"]))
        if r is not None:
            t += f" · dernière action : {TEXTES_RESULTAT.get(r['etat'], (r['etat'],))[0]}" + (
                f" ({r['raison']})" if r["raison"] else "")
        return t

    def _tokens_detail(self, t, partiel):
        if not isinstance(t, dict) or t.get("total") is None:
            return [f"Tokens : {LECTURE if partiel or isinstance(t, dict) else 'aucun journal lu'}"]
        res = [f"Tokens : {tokens_txt(t)} au total" + ("" if t.get("exact", True) else
                                                       " (minimum sûr : une ligne trop longue sautée)")]
        res.append(" · ".join(f"{n} {compact(t.get(k)) or '—'}" for k, n in NOMS_TOKENS)
                   + (f" · {t.get('messages')} messages" if t.get("messages") is not None else ""))
        return res
