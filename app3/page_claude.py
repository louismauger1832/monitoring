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
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import re
import time
from datetime import datetime

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .page_processus import conf_de, cpu_txt, fenetre_reduite, ram_txt
from .requetes import Acces, en_dict
from .ui import cartes, theme
from .ui.cartes import TexteStatut
from .ui.listes import Colonne, LignesParesseuses, Tableau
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
            Colonne("etat", "État", 104, "g", False, 560), Colonne("cpu", "CPU %", 60, "d", False, 640),
            Colonne("ram", "RAM", 76, "d", False, 700), Colonne("tokens", "Tokens", 96, "d", False)]
NOMS_TOKENS = (("entree", "entrée"), ("sortie", "sortie"), ("cache_lecture", "cache lu"),
               ("cache_creation", "écrit"))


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


# ------------------------------------------------------------------ page
class PageClaude(QWidget):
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
        o.addWidget(self.b_avancement)
        lay.addWidget(self.outils)

        g = cartes.Grille()
        self.carte_arbre = cartes.Carte("Discussions", "toutes, repliées")
        self.tableau = Tableau(COLONNES, arbre=True)
        self._geste = DeplierAuClic(self.tableau)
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

    def _theme(self, *_a):
        cote = theme.m("page_cote")
        self.outils.layout().setContentsMargins(cote, 0, cote, theme.m("grille_gap"))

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

    def partiel(self):
        return bool(((self.rep or {}).get("lecture") or {}).get("partiel"))

    def tic(self):
        if not self.isVisible() or fenetre_reduite(self):
            return
        periode = PERIODE_PARTIEL_S if (self.rep is None or self.partiel()) else PERIODE_S
        if self.horloge() - self.t_demande >= periode or self._a_ranger:
            if self.acces.lire("/v3/claude", lambda c, d, e: self._recu(*en_dict(c, d, e)), cle="claude") is not None:
                self.t_demande = self.horloge()

    # ---- réponses
    def _recu(self, code, d):
        if code != 200 or not isinstance(d.get("projets"), list):
            self.erreur = d.get("erreur") or f"Réponse illisible ({code})."
            self._statut()
            if self.rep is None:
                self.tableau.vide = self.erreur
                self.tableau.definir([])
            return
        self.erreur = None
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
        self._montrer_arbre()
        self._montrer_totaux()
        self._statut()
        self._montrer_reprise()
        self._montrer_detail()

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
            t = (f"{nd} discussion{'s' if nd > 1 else ''} · {viv} ouverte{'s' if viv > 1 else ''}"
                 f" · relevé à {heure_iso(self.rep.get('heure'))}")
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
        return {"cle": n["cle"], "cellules": cel, "tons": tons, "niveau": niveau, "enfants": bool(n["enfants"]),
                "deplie": n["cle"] in self.deplies, "gris": n["gris"], "fort": g in ("projet", "autres"),
                "bulles": {"nom": bulle or cel.get("nom", "")}}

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

    def _tokens_detail(self, t, partiel):
        if not isinstance(t, dict) or t.get("total") is None:
            return [f"Tokens : {LECTURE if partiel or isinstance(t, dict) else 'aucun journal lu'}"]
        res = [f"Tokens : {tokens_txt(t)} au total" + ("" if t.get("exact", True) else
                                                       " (minimum sûr : une ligne trop longue sautée)")]
        res.append(" · ".join(f"{n} {compact(t.get(k)) or '—'}" for k, n in NOMS_TOKENS)
                   + (f" · {t.get('messages')} messages" if t.get("messages") is not None else ""))
        return res
