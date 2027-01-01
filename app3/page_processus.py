"""Onglet Processus de Monitoring 3.0 (J3 lot P, 24/12/2026) : liste triable, fiche, Root, Historique, « Arrêter ».

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin (Louis, besoins 3, 6, 7, 22, 33) : face à un processeur saturé, voir le coupable, depuis quand il tourne, et
  pouvoir l'arrêter en 2 clics ; voir les processus de Claude marqués « Claude » ; les processus root à part ;
  retrouver ce qui a démarré, s'est arrêté ou a fait un pic sur un mois.
  Ce qui ne doit jamais arriver : une ligne qui change de place au moment du clic (on arrêterait le mauvais
  processus) ; un double-clic qui arrête un processus ; une fenêtre figée par le réseau ; un arrêt envoyé à un PID
  réutilisé ; des données mobiles dépensées pour un onglet que Louis ne regarde pas.
  Règles toujours vraies :
    1. Le réseau ne passe JAMAIS dans le fil de l'interface : toutes les demandes passent par LE client commun
       (requetes.Acces, fils à part), au plus une liste en vol à la fois ; la réponse revient par un signal Qt.
    2. La règle d'ordre commune (ui/listes.py, OrdreStable) : liste gelée tant que la souris est dessus ou qu'une
       confirmation d'arrêt est en cours (rien ne bouge, nouveau en bas, terminé grisé à sa place) ; sinon
       reclassée à chaque relevé avec un écart minimal (un pic remonte en tête au relevé suivant), terminés retirés.
    3. Un arrêt vise UN processus précis : clé (pid, début) ; la demande porte {nom, debut} vus à l'écran ; le relais
       refuse (409) si le PID a changé de propriétaire. Deux clics À DEUX ENDROITS : « Arrêter » devient « Annuler »
       sous le curseur et « Confirmer l'arrêt » apparaît à côté ; un double-clic tombe donc sur « Annuler » (aucun
       délai ajouté : c'est la disposition qui protège). La confirmation s'annule si la sélection change ou au bout
       de CONFIRMATION_S. La raison d'un refus est montrée telle que le relais la donne.
    4. On ne demande rien quand l'onglet n'est pas affiché (minuteur arrêté sur hideEvent, fenêtre réduite ignorée).
    5. Root : liste seule ; « Arrêter » grisé tant que le programme root n'est pas installé (sudo par Louis).
    6. (J22, demande de Louis du 01/01/2027) D'abord ce qu'il PEUT arrêter : dans chaque vue, les processus
       arrêtables viennent en premier (dans l'ordre de la règle 2), puis un intitulé « Ne peuvent pas être arrêtés
       depuis l'appli » (s'il y a deux groupes) et les autres. UNE seule source de tri (OrdreStable) ; le groupe n'est qu'une partition
       stable de cet ordre, faite à l'affichage (lignes_visibles). Arrêtable = champ `arretable` du relais (même
       critère que le POST d'arrêt, lot S2) ; relais plus ancien sans ce champ : repli prudent (root, système, sites
       et services = non arrêtables). L'intitulé ne se choisit pas (clic ignoré, le clavier le saute) : filtre SauterIntitules sur le
       Tableau commun (pas de 2e composant de liste).
  Architecture retenue : liste DESSINÉE (ui.listes.Tableau, une seule peinture des lignes visibles) dont l'ordre
  appartient à la page (comparé à : TableauSimple du lot B, un widget par cellule, ~2 400 widgets recréés toutes les
  2 s, rejeté ; QTableView + modèle trié, rejeté car son tri dynamique déplace les lignes sous la souris).
Navigation depuis la Vue d'ensemble : filtrer({"pid", "nom", "debut"} | {"tri": "cpu" | "ram"} | {"historique": t}).
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import time
from datetime import datetime
from urllib.parse import quote

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from .requetes import DELAI_ORDRE_S, Acces, en_dict
from .ui import cartes, listes, theme
from .ui.cartes import SousOnglets, TexteStatut
from .ui.graphique import Graphique, Serie
from .ui.listes import CONFIRMATION_S, Colonne, LignesParesseuses, OrdreStable, Tableau
from .ui.theme import duree_txt, nombre

PERIODE_LISTE_MS = 2000          # /v3/processus : toutes les 2 s, onglet visible seulement
PERIODE_COURBE_S = 60            # courbes du groupe de la fiche
PERIODE_HISTORIQUE_S = 60        # événements + courbe CPU de l'Historique
EVENEMENTS_N = 5000
TYPES_EVENEMENTS = ("proc_debut", "proc_fin", "pic")
PERIODES = (("1 h", 3600), ("6 h", 6 * 3600), ("24 h", 86400), ("7 j", 7 * 86400), ("30 j", 30 * 86400))
TEXTE_ROOT = "Arrêt des processus root : programme root à installer (sudo par Louis)."
GROUPES = {"site": "Site", "service": "Service", "claude": "Claude", "systeme": "Système", "autres": "Autres"}
ECARTS = {"cpu": listes.ECART_ORDRE, "ram": 20.0}  # écart minimal (points de CPU, Mo) ; autres colonnes : exact


def conf_de(conf):
    """lire_conf d'un dict de réglages partagé (Fenetre.conf : mis à jour sur place par choisir_connexion)."""
    return lambda: (conf.get("relais"), conf.get("jeton"))


def fenetre_reduite(w):
    win = w.window()
    return win is not None and bool(win.windowState() & Qt.WindowState.WindowMinimized)


# ================================================================================================ formats
def heure_txt(t, maintenant=None, secondes=False):
    """« 12:03 » aujourd'hui, « 23/12 12:03 » avant, « 23/12/2025 12:03 » une autre année."""
    if not isinstance(t, (int, float)) or isinstance(t, bool) or t <= 0:
        return "—"
    d = datetime.fromtimestamp(t)
    n = datetime.fromtimestamp(maintenant if maintenant else time.time())
    h = d.strftime("%H:%M:%S" if secondes else "%H:%M")
    if d.date() == n.date():
        return h
    if d.year == n.year:
        return d.strftime("%d/%m ") + h
    return d.strftime("%d/%m/%Y ") + h


def ram_txt(mo):
    if not isinstance(mo, (int, float)) or isinstance(mo, bool):
        return "—"
    if mo >= 1024:
        return f"{nombre(mo / 1024, 1)} Go"
    return f"{nombre(mo, 0 if mo >= 10 else 1)} Mo"


def cpu_txt(v):
    return nombre(v, 1) if isinstance(v, (int, float)) and not isinstance(v, bool) else "—"


def cle_de(p):
    """Identité d'un processus : (pid, début). Un PID réutilisé est un AUTRE processus."""
    return (p.get("pid"), p.get("debut"))


# ================================================================================================ fiche
class Fiche(cartes.Carte):
    """Fiche du processus choisi : identité, lignée, unité, début ; courbes du groupe ; « Arrêter » en 2 clics à deux
    endroits (règle 3) : b_arreter (« Arrêter », puis « Annuler » au même endroit) et b_confirmer, à sa droite."""
    arreter_demande = Signal()
    confirmer_demande = Signal()
    TEXTES_BOUTON = ("Arrêter", "Annuler", "Arrêt en cours…")

    def __init__(self, parent=None):
        super().__init__("Fiche", None, parent)
        self.setMinimumWidth(340)
        self.vide = cartes.Texte("Choisis un processus dans la liste.", "doux", 13, 500)
        self.vide.setWordWrap(True)
        self.corps.addWidget(self.vide)
        self.contenu = QWidget()
        c = QVBoxLayout(self.contenu)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(4)
        ligne = QHBoxLayout()
        ligne.setSpacing(10)
        self.nom = cartes.Texte("", "texte", 18, 700)
        self.groupe = cartes.Etiquette("—")
        ligne.addWidget(self.nom, 1)
        ligne.addWidget(self.groupe, 0, Qt.AlignmentFlag.AlignVCenter)
        c.addLayout(ligne)
        self.vivant = cartes.TexteLeger("", "texte", 13, 600, "mono")
        c.addWidget(self.vivant)
        self.lignes = {}
        for cle in ("ident", "debut", "unite", "lignee", "enfants"):
            t = cartes.Texte("", "doux", 12.5, 500)
            t.setWordWrap(True)
            self.lignes[cle] = t
            c.addWidget(t)
        self.titre_courbes = cartes.Texte("", "discret", 12, 600)
        c.addSpacing(4)
        c.addWidget(self.titre_courbes)
        self.g_cpu = Graphique(interactif=True, hauteur_min="graph_min", largeur_min_s=600)
        self.g_ram = Graphique(interactif=True, hauteur_min="graph_min", largeur_min_s=600)
        self.g_cpu.vue_changee.connect(self.g_ram.suivre)
        self.g_ram.vue_changee.connect(self.g_cpu.suivre)
        c.addWidget(self.g_cpu, 1)
        c.addWidget(self.g_ram, 1)
        actions = QHBoxLayout()
        actions.setSpacing(16)
        self.b_arreter = cartes.Bouton("Arrêter", "danger")
        self.b_confirmer = cartes.Bouton("Confirmer l'arrêt", "danger")
        self.b_confirmer.hide()
        self.b_arreter.clicked.connect(self.arreter_demande.emit)
        self.b_confirmer.clicked.connect(self.confirmer_demande.emit)
        actions.addWidget(self.b_arreter)
        actions.addWidget(self.b_confirmer)
        actions.addStretch(1)
        c.addSpacing(4)
        c.addLayout(actions)
        self.message = cartes.Texte("", "doux", 12.5, 500)
        self.message.setWordWrap(True)
        c.addWidget(self.message)
        self.corps.addWidget(self.contenu, 1)
        self.contenu.hide()
        self.corps.addStretch(0)
        theme.coller(self, self._largeur_bouton)
        self._largeur_bouton()

    def _largeur_bouton(self, *_a):
        """« Arrêter » / « Annuler » / « Arrêt en cours… » : même largeur, même place (rien ne bouge sous la souris)."""
        b = self.b_arreter
        fm = QFontMetrics(b.font())
        self._l_bouton = max(fm.horizontalAdvance(f"[ {t} ]" if theme.est_vif() else t) for t in self.TEXTES_BOUTON) + 34
        b.setFixedWidth(self._l_bouton)

    def poser_bouton(self, texte, genre, actif):
        b = self.b_arreter
        if (b.property("genre") or "") != genre:
            b.setProperty("genre", genre)
            b.definir_texte(texte)              # repolit le style (couleur danger / neutre)
        elif b.texte != texte:
            b.definir_texte(texte)
        b.setFixedWidth(self._l_bouton)
        b.setEnabled(actif)

    def montrer_vide(self, texte="Choisis un processus dans la liste."):
        self.vide.setText(texte)
        self.vide.show()
        self.contenu.hide()

    def poser_message(self, texte, role="doux"):
        if self.message.role != role:
            self.message.definir_role(role)
        if self.message.text() != texte:
            self.message.setText(texte)


# ================================================================================================ page
COLONNES = [Colonne("nom", "Nom"), Colonne("pid", "PID", 64, "d"), Colonne("user", "Utilisateur", 92, "g", True, 780),
            Colonne("cpu", "CPU %", 62, "d"), Colonne("ram", "RAM", 76, "d"),
            Colonne("debut", "Démarré", 92, "d", True, 680), Colonne("duree", "Durée", 76, "d"),
            Colonne("groupe", "Groupe", 82, "g")]
COLONNES_EVENEMENTS = [Colonne("heure", "Heure", 96, "g", False), Colonne("type", "Événement", 92, "g", False),
                       Colonne("nom", "Nom", 0, "g", False), Colonne("detail", "Détail", 210, "g", False, 560)]
TRI_DESC = {"cpu", "ram", "debut", "duree"}       # sens du premier clic : les plus gros / récents en haut
TYPES_TXT = {"proc_debut": ("Démarré", "ok_txt"), "proc_fin": ("Arrêté", "doux"), "pic": ("Pic", "danger_txt")}


def valeur_tri(p, col):
    if col == "nom":
        return (str(p.get("nom") or "").casefold(), p.get("pid") or 0)
    if col == "user":
        return (str(p.get("user") or ""), str(p.get("nom") or "").casefold())
    if col == "groupe":
        return (str(p.get("groupe") or ""), str(p.get("nom") or "").casefold())
    if col == "ram":
        return p.get("ram_mo") or 0
    if col == "duree":
        return p.get("duree_s") or 0
    if col == "debut":
        return p.get("debut") or 0
    return p.get(col) or 0


def est_root(p):
    return p.get("user") == "root"


GROUPES_PROTEGES = ("systeme", "site", "service")   # repli sans champ `arretable` (relais d'avant le J22)
INTITULE = ("intitule", "non_arretables")             # clé de la ligne d'intitulé (jamais celle d'un processus)
TEXTE_INTITULE = "Ne peuvent pas être arrêtés depuis l'appli"
BULLE_INTITULE = ("Processus root, session Claude principale, sites (passer par l'onglet Sites), services "
                  "protégés, relais… La raison exacte est dans la fiche du processus.")


def arretable(p):
    """Vrai si le relais permet d'arrêter ce processus (règle 6) : son champ `arretable` s'il est là (même critère
    que le POST d'arrêt) ; sinon repli prudent : ni root, ni système, ni site, ni service."""
    a = p.get("arretable")
    if isinstance(a, bool):
        return a
    return not est_root(p) and p.get("groupe") not in GROUPES_PROTEGES


class SauterIntitules(QObject):
    """Lignes d'intitulé dans le Tableau COMMUN (Processus : arrêtables / non arrêtables ; Sites › Logs : un
    intitulé par jour), sans 2e composant de liste : un filtre d'événements posé sur le tableau. Une ligne
    {"intitule": True} (dessinée en pilule grise) ne se survole pas, ne se choisit pas (clic et double-clic
    ignorés) ; au clavier, elle est sautée dans le sens du déplacement."""

    def __init__(self, tableau):
        super().__init__(tableau)
        self.t = tableau
        self.avant = None                   # dernière sélection qui n'est pas un intitulé
        tableau.installEventFilter(self)
        tableau.choisi.connect(self._choisi)

    def intitule(self, i):
        t = self.t
        return 0 <= i < len(t.lignes) and bool(t.lignes[i].get("intitule"))

    def eventFilter(self, obj, e):
        typ = e.type()
        if typ in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseMove):
            i = self.t.ligne_a(e.position().y())
            if self.intitule(i):
                if typ == QEvent.Type.MouseMove:
                    if self.t.survol != -1:
                        self.t.survol = -1
                        self.t.update()
                    self.t.setCursor(Qt.CursorShape.ArrowCursor)
                else:
                    self.t.setFocus()
                return True
        return False

    def _choisi(self, cle):
        t = self.t
        i = t._index.get(cle, -1)
        if not self.intitule(i):
            self.avant = cle
            return
        a = t._index.get(self.avant, -1)
        j = i + 1 if a < i else i - 1
        if 0 <= j < len(t.lignes) and not self.intitule(j):
            t.choisir(t.lignes[j]["cle"])
        else:
            t.selection = self.avant
            t.update()


class ListeDifferentielle(object):
    """Liste des processus tenue à jour par /v3/processus?base=<t> (relais : tension_servs/monitoring_v4_processus).

    Règles : on n'envoie `base` que si la liste tenue est complète et cohérente ; une réponse complète
    (« differentiel » faux ou absent) remplace tout ; un différentiel s'applique sur la base qu'il annonce (sinon
    il est refusé) : partis retirés, nouveaux ajoutés ou remplacés (PID réutilisé), maj fusionnés ; duree_s,
    jamais envoyé dans maj, vaut t − début (heure absolue du relais : aucun arrondi qui se cumule) ; le nombre obtenu doit valoir « nb », sinon la liste est
    oubliée et la prochaine demande est complète. Jamais d'état faux : au moindre doute, on repart de zéro."""

    def __init__(self):
        self.t = None
        self.par_pid = {}
        self.nb_complets = 0
        self.nb_differentiels = 0

    def chemin(self):
        return "/v3/processus" if self.t is None else f"/v3/processus?base={self.t}"

    def oublier(self):
        self.t, self.par_pid = None, {}

    def appliquer(self, d):
        """Liste complète des processus après application de la réponse `d`, ou None (réponse illisible ou
        incohérente : la liste est oubliée)."""
        if not isinstance(d, dict):
            self.oublier()
            return None
        if d.get("differentiel"):
            if self.t is None or not isinstance(d.get("base"), (int, float)) or \
                    abs(float(d["base"]) - float(self.t)) > 0.05:
                self.oublier()
                return None
            par_pid = dict(self.par_pid)
            for pid in d.get("partis") or []:
                par_pid.pop(pid, None)
            for p in d.get("nouveaux") or []:
                if isinstance(p, dict) and isinstance(p.get("pid"), int):
                    par_pid[p["pid"]] = dict(p)
            for m in d.get("maj") or []:
                if isinstance(m, dict) and m.get("pid") in par_pid:
                    par_pid[m["pid"]] = dict(par_pid[m["pid"]], **m)
            if isinstance(d.get("nb"), int) and len(par_pid) != d["nb"]:
                self.oublier()
                return None
            self.nb_differentiels += 1
        else:
            if not isinstance(d.get("processus"), list):
                self.oublier()
                return None
            par_pid = {p["pid"]: dict(p) for p in d["processus"]
                       if isinstance(p, dict) and isinstance(p.get("pid"), int)}
            self.nb_complets += 1
        t = d.get("t")
        if not isinstance(t, (int, float)) or isinstance(t, bool):
            self.oublier()
            return list(par_pid.values())
        for p in par_pid.values():           # duree_s n'est pas dans maj : SEULE source = début absolu du relais
            if isinstance(p.get("debut"), (int, float)) and not isinstance(p.get("debut"), bool):
                p["duree_s"] = max(0, int(t - p["debut"]))
        self.t, self.par_pid = t, par_pid
        return list(par_pid.values())


def _nombre(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def detail_pic(det):
    """Colonne Détail d'un pic : « max 97,0 % · 42 s · chromium 71 % ». Un morceau dont le relais ne donne pas la
    valeur n'est pas écrit (D11 : jamais « max — % »)."""
    morceaux = []
    if _nombre(det.get("cpu_max")):
        morceaux.append(f"max {cpu_txt(det['cpu_max'])} %")
    if _nombre(det.get("duree_s")):
        morceaux.append(duree_txt(det["duree_s"]))
    coup = [c for c in det.get("coupables") or [] if isinstance(c, dict) and c.get("nom")]
    if coup:
        c = coup[0]
        morceaux.append(str(c["nom"]) + (f" {nombre(c['part_pct'])} %" if _nombre(c.get("part_pct")) else ""))
    return " · ".join(morceaux) or "—"


def meme_processus(cle, pid, debut):
    """La clé (pid, début) vise-t-elle ce processus ? (début à la seconde près : arrondis de relevés différents)."""
    if cle[0] != pid:
        return False
    return debut is None or cle[1] is None or abs(float(cle[1]) - float(debut)) <= 1


class PageProcessus(QWidget):
    """Onglet Processus. `conf` = Fenetre.conf (adresse, jeton : lus à chaque demande, jamais affichés) ; `acces` =
    le client commun de la fenêtre (un seul client réseau) ; à défaut, la page s'en crée un."""

    def __init__(self, etat, conf, parent=None, acces=None, horloge=time.time):
        super().__init__(parent)
        self.etat = etat
        self.horloge = horloge
        self.acces = acces if acces is not None else Acces(conf_de(conf), self)
        self.vue = "utilisateur"
        self.tri = ("cpu", True)
        self._a_trier = True                  # tri complet au prochain relevé (ouverture de l'onglet)
        self.ordre = OrdreStable()            # règle d'ordre commune (ui/listes.py)
        self.diff = ListeDifferentielle()     # /v3/processus?base= (G5 : ≤ 3 Mo/h onglet affiché)
        self._proc = {}                       # clé -> dernier dict reçu (lignes affichées + sélection)
        self._termines = set()                # clés affichées qui ne tournent plus
        self._morts = set()                   # arrêtés par nous ou introuvables (404) : grisés tout de suite
        self.releve = None                    # dernière réponse /v3/processus (sans la liste)
        self.erreur = None
        self.selection = None                 # clé choisie
        self.fiche_donnees = None
        self.courbe_cle = None                # (unité, heure de la demande)
        self.arret = None                     # None | {"cle", "etape": confirmer | envoi}
        self._a_montrer = None                # (pid, début) demandé par la Vue d'ensemble, montré dès qu'il est lu
        self._minuteur = QTimer(self)
        self._minuteur.setInterval(PERIODE_LISTE_MS)
        self._minuteur.timeout.connect(self.tic)
        self._minuteur_confirm = QTimer(self)
        self._minuteur_confirm.setSingleShot(True)
        self._minuteur_confirm.timeout.connect(self.annuler_arret)
        self.hist = {"periode": 86400, "evenements": None, "cpu": None, "charge": None, "t": 0, "types":
                     set(TYPES_EVENEMENTS), "choisi": None, "erreur": None, "demande": None, "centre": None}
        self.nb_peintures_liste = 0
        self.nb_releves = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.outils = QWidget()
        o = QHBoxLayout(self.outils)
        self.sous = SousOnglets((("utilisateur", "Utilisateur"), ("root", "Root"), ("historique", "Historique")))
        self.sous.change.connect(self.choisir_vue)
        self.filtre = QLineEdit()
        self.filtre.setPlaceholderText("Chercher un nom…")
        self.filtre.setClearButtonEnabled(True)
        self.filtre.setFixedWidth(220)
        self.filtre.textChanged.connect(self._filtre_change)
        self.statut = TexteStatut("")
        o.addWidget(self.sous)
        o.addSpacing(10)
        o.addWidget(self.filtre)
        o.addWidget(self.statut, 1)
        lay.addWidget(self.outils)
        self.vues = []                        # deux vues (liste, historique) : une seule montrée (pas une 2e pile)

        # -- vue liste (Utilisateur / Root)
        g = cartes.Grille()
        self.carte_liste = cartes.Carte("Processus hors root", "trié par CPU %")
        self.tableau = Tableau(COLONNES)
        self.tableau.minimum_lignes(6)
        self.tableau.tri = self.tri
        self.tableau.choisi.connect(self.choisir)
        self.intitules = SauterIntitules(self.tableau)
        self.tableau.tri_demande.connect(self.demander_tri)
        self.carte_liste.corps.addWidget(self.tableau, 1)
        aide = "Ordre gelé tant que la souris est sur la liste ; sinon reclassé à chaque relevé."
        self.aide = cartes.TexteLeger(aide, "discret", 12, 500)      # coupé par « … » si étroit (J6)
        self.aide.setToolTip(aide)                                     # texte complet en infobulle
        self.carte_liste.corps.addWidget(self.aide)
        self.fiche = Fiche()
        self.fiche.arreter_demande.connect(self.clic_arreter)
        self.fiche.confirmer_demande.connect(self.clic_confirmer)
        g.ajouter(self.carte_liste, 0, 0)
        g.ajouter(self.fiche, 0, 1)
        g.grille.setColumnStretch(0, 5)
        g.grille.setColumnStretch(1, 2)
        lay.addWidget(g, 1)
        self.vues.append(g)

        # -- vue Historique
        gh = cartes.Grille()
        self.carte_cpu = cartes.Carte("Processeur réel")
        self.carte_cpu.definir_legende([("processeur", "accent"), ("maximum de la minute", "accent2")])
        ligne = QHBoxLayout()
        ligne.setSpacing(6)
        self.periodes = SousOnglets([(str(s), t) for t, s in PERIODES], courant=str(86400))
        self.periodes.change.connect(lambda s: self.choisir_periode(int(s)))
        ligne.addWidget(self.periodes)
        ligne.addStretch(1)
        self.carte_cpu.corps.addLayout(ligne)
        self.g_hist_cpu = Graphique(interactif=True, hauteur_min="graph_hist_min", largeur_min_s=600)
        self.g_hist_charge = Graphique(interactif=True, hauteur_min="graph_min", largeur_min_s=600)
        self.g_hist_cpu.vue_changee.connect(self.g_hist_charge.suivre)
        self.g_hist_charge.vue_changee.connect(self.g_hist_cpu.suivre)
        self.carte_cpu.corps.addWidget(self.g_hist_cpu, 3)
        self.t_charge = cartes.Texte("Charge (file d'attente du processeur, pas un %)", "discret", 12, 600)
        self.carte_cpu.corps.addWidget(self.t_charge)
        self.carte_cpu.corps.addWidget(self.g_hist_charge, 2)
        self.carte_ev = cartes.Carte("Événements", "")
        types = QHBoxLayout()
        types.setSpacing(6)
        self.b_types = {}
        for typ in TYPES_EVENEMENTS:
            b = cartes.Bouton(TYPES_TXT[typ][0] + "s")
            b.setCheckable(True)
            b.setChecked(True)
            b.clicked.connect(lambda _=False, t=typ: self.basculer_type(t))
            self.b_types[typ] = b
            types.addWidget(b)
        types.addStretch(1)
        self.carte_ev.corps.addLayout(types)
        self.tableau_ev = Tableau(COLONNES_EVENEMENTS)
        self.tableau_ev.minimum_lignes(4)
        self.tableau_ev.choisi.connect(self.choisir_evenement)
        self.carte_ev.corps.addWidget(self.tableau_ev, 1)
        self.coupables_titre = cartes.Texte("", "discret", 12, 600)
        self.carte_ev.corps.addWidget(self.coupables_titre)
        self.coupables_zone = QWidget()
        self.coupables_lay = QHBoxLayout(self.coupables_zone)
        self.coupables_lay.setContentsMargins(0, 0, 0, 0)
        self.coupables_lay.setSpacing(6)
        self.coupables_lay.addStretch(1)
        self.boutons_coupables = []
        self.carte_ev.corps.addWidget(self.coupables_zone)
        self.coupables_titre.hide()
        self.coupables_zone.hide()
        gh.ajouter(self.carte_cpu, 0, 0)
        gh.ajouter(self.carte_ev, 0, 1)
        gh.grille.setColumnStretch(0, 1)
        gh.grille.setColumnStretch(1, 1)
        lay.addWidget(gh, 1)
        gh.hide()
        self.vues.append(gh)

        theme.coller(self, self._theme)
        self._theme()
        self._montrer_liste()
        self._montrer_fiche()

    def _theme(self, *_a):
        cote = theme.m("page_cote")
        self.outils.layout().setContentsMargins(cote, 0, cote, theme.m("grille_gap"))

    @property
    def _ordre(self):
        """Clés dans l'ordre affiché (toutes vues confondues) : celles de la règle d'ordre commune."""
        return self.ordre.cles

    # ------------------------------------------------------------------ réseau (règle 1)
    def _lire(self, chemin, recu, *ctx, cle=None):
        """GET par le client commun ; recu(code, dict, *ctx) dans le fil de l'interface. False si `cle` est en vol."""
        return self.acces.lire(chemin, lambda c, d, e: recu(*en_dict(c, d, e), *ctx), cle=cle) is not None

    def demander_liste(self):
        return self._lire(self.diff.chemin(), self._recu_liste, cle="liste")

    # ------------------------------------------------------------------ visibilité (règle 4)
    def showEvent(self, e):
        super().showEvent(e)
        if not e.spontaneous():
            self._a_trier = True              # ouverture de l'onglet : tri complet au prochain relevé
        if not self._minuteur.isActive():
            self._minuteur.start()
            self.tic()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._minuteur.stop()

    def tic(self):
        """Un pas du sondage : seulement si l'onglet est affiché (et la fenêtre pas réduite)."""
        if not self.isVisible() or fenetre_reduite(self):
            return
        if self.vue == "historique":
            if self.horloge() - self.hist["t"] >= PERIODE_HISTORIQUE_S:
                self.charger_historique()
            return
        self.demander_liste()
        if self.selection is not None and self.courbe_cle is not None and \
                self.horloge() - self.courbe_cle[1] >= PERIODE_COURBE_S:
            self._demander_courbe(self.courbe_cle[0])

    # ------------------------------------------------------------------ liste (règle 2)
    def gele(self):
        """Règle d'ordre : rien ne bouge tant que la souris est sur la liste ou qu'une confirmation est en cours."""
        return self.tableau.souris_dessus or self.arret is not None

    def _recu_liste(self, code, d):
        liste = self.diff.appliquer(d) if code == 200 else None
        if liste is None:
            if code == 200 and d.get("differentiel"):
                self.demander_liste()                  # différentiel incohérent : relire en entier (sans base)
                return
            self.erreur = d.get("erreur") or f"Liste illisible ({code})."
            self._statut()
            return
        self.erreur = None
        self.nb_releves += 1
        self.releve = {k: v for k, v in d.items() if k not in ("processus", "nouveaux", "maj", "partis")}
        vivants = {}
        for p in liste:
            if isinstance(p, dict) and isinstance(p.get("pid"), int):
                vivants[cle_de(p)] = p
        self._proc.update(vivants)
        self._ranger(vivants, complet=self._a_trier, gele=self.gele())
        self._a_trier = False
        self._montrer_liste()
        self._statut()
        if self._a_montrer is not None:
            self._montrer_demande(fin=True)
        if self.selection is not None:
            self._montrer_vivant()
            if self.selection in self._termines:
                self._montrer_bouton()

    def _ranger(self, vivants, complet=False, gele=False):
        """Applique la règle d'ordre commune ; garde en mémoire seulement les lignes affichées et la sélection."""
        col, desc = self.tri
        self.ordre.reclasser({k: valeur_tri(p, col) for k, p in vivants.items() if k not in self._morts}, desc,
                             gele=gele, complet=complet, ecart=ECARTS.get(col, 0))
        garder = set(self.ordre.cles)
        if self.selection is not None:
            garder.add(self.selection)
        self._proc = {k: v for k, v in self._proc.items() if k in garder}
        self._morts &= garder
        self._termines = {k for k in garder if k not in vivants} | self._morts

    def demander_tri(self, col, garder_sens=False, desc=None):
        """Clic d'en-tête (ou carte de la Vue d'ensemble) : tri complet sur la colonne, sans écart."""
        if desc is None:
            if garder_sens:
                desc = self.tri[1]
            elif self.tri[0] == col:
                desc = not self.tri[1]
            else:
                desc = col in TRI_DESC
        self.tri = (col, desc)
        self.tableau.definir_tri(col, desc)
        vivants = {k: p for k, p in self._proc.items() if k not in self._termines}
        self._ranger(vivants, complet=True)
        titre = next((c.titre for c in COLONNES if c.cle == col), col)
        self.carte_liste.definir_etiquette(f"trié par {titre}")
        self._montrer_liste()

    def choisir_vue(self, vue):
        self.vue = vue
        self.annuler_arret()
        if vue == "historique":
            self._montrer_vue(1)
            self.charger_historique()
        else:
            self._montrer_vue(0)
            self.carte_liste.definir_titre("Processus root" if vue == "root" else "Processus hors root")
            if self.selection is not None and self._proc.get(self.selection) is not None and \
                    est_root(self._proc[self.selection]) != (vue == "root"):
                self.choisir(None)
            self._montrer_liste()
            self._montrer_fiche()
            if self.isVisible():
                self.demander_liste()
        self._statut()

    def _montrer_vue(self, i):
        for k, v in enumerate(self.vues):
            if k != i:
                v.hide()
        self.vues[i].show()

    def _filtre_change(self, _t):
        if self.vue == "historique":
            self._montrer_evenements()
        else:
            self._montrer_liste()
        self._statut()

    def lignes_visibles(self):
        """Clés des processus montrés dans la vue courante (filtre de la vue et du champ de recherche) : arrêtables
        d'abord, puis les autres, chacun des deux groupes dans l'ordre de la règle commune (règle 6)."""
        texte = self.filtre.text().strip().casefold()
        root = self.vue == "root"
        oui, non = [], []
        for k in self._ordre:
            p = self._proc.get(k)
            if p is None or est_root(p) != root:
                continue
            if texte and texte not in str(p.get("nom") or "").casefold() and texte != str(p.get("pid")):
                continue
            (oui if arretable(p) else non).append(k)
        return oui + non

    def lignes_affichees(self):
        """Lignes du tableau : les processus de lignes_visibles, avec l'intitulé entre les deux groupes (seulement
        s'il y a deux groupes : la vue Root, toute non arrêtable, le dit déjà par sa fiche et son titre)."""
        cles = self.lignes_visibles()
        for i, k in enumerate(cles):
            if not arretable(self._proc[k]):
                return cles[:i] + [INTITULE] + cles[i:] if i else cles
        return cles

    def _ligne(self, k):
        if k == INTITULE:
            return {"cle": k, "intitule": True, "cellules": {"nom": TEXTE_INTITULE},
                    "pilules": {"nom": (TEXTE_INTITULE, "eteint")}, "bulles": {
                c.cle: BULLE_INTITULE for c in COLONNES}}
        p = self._proc[k]
        fini = k in self._termines
        g = p.get("groupe")
        pil = {"groupe": (GROUPES.get(g, str(g or "—")), "accent" if g == "claude" else
                          ("ok" if g == "site" else "eteint" if g in ("systeme", "autres") else "doux"))}
        return {"cle": k, "gris": fini, "pilules": pil,
                "cellules": {"nom": str(p.get("nom") or "?"), "pid": str(p.get("pid")),
                             "user": str(p.get("user") or ""), "cpu": "—" if fini else cpu_txt(p.get("cpu")),
                             "ram": "—" if fini else ram_txt(p.get("ram_mo")),
                             "debut": heure_txt(p.get("debut"), self.horloge()),
                             "duree": "terminé" if fini else duree_txt(p.get("duree_s"))},
                "tons": {"cpu": "fort" if (p.get("cpu") or 0) >= 50 and not fini else "texte"},
                "bulles": {"nom": f"{p.get('nom')} · unité {p.get('unite') or '—'}"}}

    def _montrer_liste(self):
        cles = self.lignes_affichees()
        self.tableau.vide = ("Chargement…" if self.releve is None and self.erreur is None else
                             (self.erreur or ("Aucun processus ne correspond." if self.filtre.text().strip()
                                              else "Aucun processus.")))
        self.tableau.definir(LignesParesseuses(cles, self._ligne))
        self.tableau.selection = self.selection
        self.nb_peintures_liste += 1

    def _statut(self):
        if self.vue == "historique":
            h = self.hist
            ev = h["evenements"]
            if h["erreur"]:
                t, r = h["erreur"], "danger_txt"
            elif ev is None:
                t, r = "Lecture de l'historique…", "doux"
            else:
                n = len(self._evenements_filtres())
                t = theme.pluriel(n, "événement") + (" · les plus récents seulement" if ev.get("tronque") else "")
                r = "doux"
        elif self.erreur:
            t, r = self.erreur, "danger_txt"
        elif self.releve is None:
            t, r = "Lecture des processus…", "doux"
        else:
            n = len(self.lignes_visibles())
            total = self.releve.get("cpu_total_pct")
            t = (f"{n} processus · relevé à {heure_txt(self.releve.get('t'), secondes=True)}"
                 + (f" · processeur {cpu_txt(total)} %" if total is not None else ""))
            r = "doux"
        if self.statut.role != r:
            self.statut.definir_role(r)
        if self.statut.text() != t:
            self.statut.setText(t)

    # ------------------------------------------------------------------ navigation (Vue d'ensemble)
    def filtrer(self, filtre):
        """{"pid", "nom", "debut"} : vue Utilisateur / Root du processus, ligne choisie et visible, fiche lue ;
        {"tri": "cpu" | "ram"} : liste triée sur cette colonne ; {"historique": t} : Historique centré sur t."""
        f = dict(filtre or {})
        if "historique" in f and isinstance(f["historique"], (int, float)):
            t = float(f["historique"])
            age = self.horloge() - t
            periode = next((s for _n, s in PERIODES if s >= age + 1800), PERIODES[-1][1])
            self.hist["centre"] = t
            if periode != self.hist["periode"]:
                self.hist["periode"] = periode
                self.periodes.choisir(str(periode))           # recharge (choisir_periode)
            if self.vue != "historique":
                self.sous.choisir("historique")               # charge (choisir_vue)
            else:
                self.charger_historique()
            return
        if "tri" in f:
            if self.vue == "historique":
                self.sous.choisir("utilisateur")
            self.demander_tri(str(f["tri"]), desc=f["tri"] in TRI_DESC)
            return
        if "pid" in f:
            self.filtre.clear()
            self._a_montrer = (f.get("pid"), f.get("debut"))
            if self.vue == "historique":
                self.sous.choisir("utilisateur")
            self._montrer_demande(fin=False)

    def _montrer_demande(self, fin):
        """Montre le processus demandé par la Vue d'ensemble s'il est dans la liste ; fin=True (un relevé vient
        d'arriver) : s'il n'y est pas, il s'est terminé entre-temps."""
        pid, debut = self._a_montrer
        k = next((k for k in self._ordre if meme_processus(k, pid, debut) and k not in self._termines), None)
        if k is None:
            if fin:
                self._a_montrer = None
                self.choisir(None)
                self.fiche.montrer_vide(f"Le processus PID {pid} s'est terminé entre-temps.")
            return
        self._a_montrer = None
        vue = "root" if est_root(self._proc[k]) else "utilisateur"
        if vue != self.vue:
            self.sous.choisir(vue)
        self.choisir(k)
        self.tableau.montrer(k)

    # ------------------------------------------------------------------ sélection et fiche
    def choisir(self, cle):
        if cle == INTITULE or (cle == self.selection and cle is not None):
            return
        self.annuler_arret()
        self.selection = cle
        self.fiche_donnees = None
        self.courbe_cle = None
        self.tableau.choisir(cle, emettre=False)
        self.fiche.g_cpu.definir([])
        self.fiche.g_ram.definir([])
        self.fiche.poser_message("")
        if cle is not None:
            self._lire(f"/v3/processus/{int(cle[0])}", self._recu_fiche, cle)
            p = self._proc.get(cle) or {}
            if p.get("unite"):
                self._demander_courbe(p["unite"])
        self._montrer_fiche()

    def _demander_courbe(self, unite):
        maintenant = self.horloge()
        self.courbe_cle = (unite, maintenant)
        self._lire("/v3/historique?serie=groupe:" + quote(unite, safe="@._:-")
                   + f"&de={int(maintenant - 12 * 3600)}&a={int(maintenant)}", self._recu_courbe, unite,
                   self.selection)

    def _recu_fiche(self, code, d, cle):
        if cle != self.selection:
            return                                   # réponse d'une sélection précédente
        if code == 200 and d.get("debut") is not None and abs(int(d["debut"]) - int(self.selection[1] or 0)) > 1:
            code, d = 404, {"erreur": "Ce PID appartient maintenant à un autre programme : liste à relire."}
        self.fiche_donnees = d if code == 200 else {"_erreur": d.get("erreur") or f"Fiche illisible ({code})."}
        if code == 404:
            self._morts.add(self.selection)
            self._termines.add(self.selection)
            self._montrer_liste()
        self._montrer_fiche()

    def _recu_courbe(self, code, d, unite, cle):
        if self.selection is None or cle != self.selection:
            return
        if code != 200 or not isinstance(d.get("t"), list):
            self.fiche.titre_courbes.setText(f"Courbes de {unite} : {d.get('erreur') or 'indisponibles'}")
            return
        ts = d["t"]
        cpu = list(zip(ts, d.get("cpu") or []))
        ram = list(zip(ts, d.get("ram_mo") or []))
        fin = self.horloge()
        self.fiche.g_cpu.definir([Serie("CPU du groupe", cpu, "accent", "%", 1)], maintenant=fin,
                                 debut=fin - 12 * 3600, ymin=0)
        self.fiche.g_ram.definir([Serie("RAM du groupe", ram, "accent2", "Mo", 0)], maintenant=fin,
                                 debut=fin - 12 * 3600, ymin=0)
        if not ts:
            self.fiche.g_cpu.message = self.fiche.g_ram.message = "Pas encore de mesure pour ce groupe"
        self.fiche.titre_courbes.setText(f"Groupe {unite} · 12 dernières heures")

    def _montrer_vivant(self):
        p = self._proc.get(self.selection)
        if p is None:
            return
        if self.selection in self._termines:
            t = "terminé"
        else:
            t = f"CPU {cpu_txt(p.get('cpu'))} % · RAM {ram_txt(p.get('ram_mo'))} · depuis {duree_txt(p.get('duree_s'))}"
        self.fiche.vivant.setText(t)

    def _montrer_fiche(self):
        f = self.fiche
        if self.selection is None or self._proc.get(self.selection) is None:
            f.montrer_vide("Choisis un processus dans la liste pour voir d'où il vient et l'arrêter."
                           if self.vue != "root" else "Choisis un processus root pour voir sa fiche.")
            return
        p = self._proc[self.selection]
        d = self.fiche_donnees or {}
        f.vide.hide()
        f.contenu.show()
        f.nom.setText(str(p.get("nom") or "?"))
        g = p.get("groupe")
        f.groupe.definir(GROUPES.get(g, str(g or "—")), "ok" if g == "site" else "neutre")
        self._montrer_vivant()
        parent = d.get("parent") or {}
        ident = f"PID {p.get('pid')} · {p.get('user') or '?'}"
        if parent:
            ident += f" · parent {parent.get('pid')} ({parent.get('nom')})"
        elif p.get("ppid"):
            ident += f" · parent {p.get('ppid')}"
        if d.get("etat") or p.get("etat"):
            ident += f" · état {d.get('etat') or p.get('etat')}"
        f.lignes["ident"].setText(ident)
        f.lignes["debut"].setText(f"Démarré {heure_debut_long(p.get('debut'))}")
        f.lignes["unite"].setText(f"Unité : {p.get('unite') or 'aucune (processus de session)'}")
        if d.get("_erreur"):
            f.lignes["lignee"].setText(d["_erreur"])
            f.lignes["enfants"].setText("")
        elif not d:
            f.lignes["lignee"].setText("Lignée : lecture…")
            f.lignes["enfants"].setText("")
        else:
            lig = [a.get("nom") for a in reversed(d.get("lignee") or [])] + [p.get("nom")]
            f.lignes["lignee"].setText("Lignée : " + " › ".join(str(x) for x in lig))
            n = d.get("nb_enfants") or 0
            tous = sorted({str(e.get("nom")) for e in (d.get("enfants") or [])})
            noms = ", ".join(tous[:6]) + (f" et {len(tous) - 6} autres" if len(tous) > 6 else "")
            fils = d.get("fils") or p.get("fils")
            f.lignes["enfants"].setText(theme.pluriel(n, "enfant") + (f" : {noms}" if noms else "")
                                        + (f" · {theme.pluriel(fils, 'fil')}" if fils else ""))
        if not p.get("unite"):
            f.titre_courbes.setText("Pas de courbe : processus hors unité systemd")
        elif self.courbe_cle is None:
            f.titre_courbes.setText("")
        self._montrer_bouton()

    def _montrer_bouton(self):
        f = self.fiche
        p = self._proc.get(self.selection) or {}
        d = self.fiche_donnees or {}
        if self.arret is not None and self.arret["cle"] == self.selection:
            if self.arret["etape"] == "confirmer":
                f.poser_bouton("Annuler", "", True)            # sous le curseur : un double-clic annule
                f.b_confirmer.setEnabled(True)
                f.b_confirmer.show()
                f.poser_message(f"« Confirmer l'arrêt » pour arrêter {p.get('nom')} (PID {p.get('pid')}) ; "
                                f"annulé tout seul dans {CONFIRMATION_S} s.", "att_txt")
            else:
                f.poser_bouton("Arrêt en cours…", "danger", False)
                f.b_confirmer.hide()
            return
        f.b_confirmer.hide()
        if est_root(p):
            f.poser_bouton("Arrêter", "danger", False)
            f.poser_message(TEXTE_ROOT, "doux")
        elif self.selection in self._termines:
            f.poser_bouton("Arrêter", "danger", False)
            if f.message.role not in ("ok_txt", "danger_txt"):
                f.poser_message("Processus terminé.", "doux")
        elif d.get("_erreur"):
            f.poser_bouton("Arrêter", "danger", False)
        elif not d:
            f.poser_bouton("Arrêter", "danger", False)
            if f.message.role not in ("ok_txt", "danger_txt"):
                f.poser_message("Lecture de la fiche…", "doux")
        elif not d.get("arretable", False):
            f.poser_bouton("Arrêter", "danger", False)
            if f.message.role not in ("ok_txt", "danger_txt"):
                f.poser_message(f"Arrêt impossible : {d.get('raison_refus') or 'refusé par le relais'}.", "doux")
        else:
            f.poser_bouton("Arrêter", "danger", True)
            if f.message.role not in ("ok_txt", "danger_txt"):
                f.poser_message("")

    # ------------------------------------------------------------------ arrêt (règle 3)
    def clic_arreter(self):
        """Bouton de gauche : « Arrêter » (1er temps) ou, pendant la confirmation, « Annuler »."""
        cle = self.selection
        if cle is None:
            return
        if self.arret is not None and self.arret["cle"] == cle:
            if self.arret["etape"] == "confirmer":
                self.annuler_arret()
            return
        self.arret = {"cle": cle, "etape": "confirmer"}
        self.fiche.poser_message("")
        self._minuteur_confirm.start(CONFIRMATION_S * 1000)
        self._montrer_bouton()

    def clic_confirmer(self):
        """Bouton de droite « Confirmer l'arrêt » (2e temps, à un autre endroit que le 1er)."""
        cle = self.selection
        if self.arret is None or self.arret["cle"] != cle or self.arret["etape"] != "confirmer":
            return
        self._minuteur_confirm.stop()
        p = self._proc.get(cle) or {}
        self.arret = {"cle": cle, "etape": "envoi"}
        self.fiche.poser_message(f"Arrêt de {p.get('nom')} (PID {cle[0]}) demandé…", "doux")
        self._montrer_bouton()
        n = self.acces.envoyer(f"/v3/processus/{int(cle[0])}/arreter", {"nom": p.get("nom"), "debut": cle[1]},
                               lambda c, d, e, k=cle, nom=p.get("nom"): self._recu_arret(*en_dict(c, d, e), k, nom),
                               DELAI_ORDRE_S, cle="arret")
        if n is None:
            self.arret = None
            self.fiche.poser_message("Un arrêt est déjà en cours : réessaie dans quelques secondes.", "danger_txt")
            self._montrer_bouton()

    def annuler_confirmation(self):
        """Échap (Cadre.keyPressEvent) : annule la confirmation d'arrêt en cours ; True si elle l'a fait."""
        if self.arret is not None and self.arret["etape"] == "confirmer":
            self.annuler_arret()
            return True
        return False

    def annuler_arret(self):
        self._minuteur_confirm.stop()
        if self.arret is not None and self.arret["etape"] == "confirmer":
            self.arret = None
            self.fiche.poser_message("")
            self._montrer_bouton()

    def _recu_arret(self, code, d, cle, nom):
        self.arret = None
        if code == 200 and d.get("ok"):
            duree = d.get("duree_s")
            msg = (f"{d.get('nom') or nom} (PID {d.get('pid', cle[0])}) : "
                   f"{d.get('message') or 'arrêté'}" + (f" en {nombre(duree, 1)} s." if duree else "."))
            role = "ok_txt"
            self._morts.add(cle)
            self._termines.add(cle)
        elif code == 0:
            msg, role = d.get("erreur") or "Relais injoignable.", "danger_txt"
        else:
            msg = d.get("erreur") or d.get("message") or f"Le relais a répondu {code}."
            role = "danger_txt"
        if cle == self.selection:
            self.fiche.poser_message(msg, role)
        self._montrer_liste()
        self._montrer_fiche()
        if self.isVisible():
            self.demander_liste()

    # ------------------------------------------------------------------ historique
    def choisir_periode(self, s):
        self.hist["periode"] = s
        self.charger_historique()

    def basculer_type(self, typ):
        types = self.hist["types"]
        if typ in types and len(types) > 1:
            types.discard(typ)
        else:
            types.add(typ)
        for t, b in self.b_types.items():
            b.setChecked(t in types)
        self.charger_historique()

    def charger_historique(self):
        """Trois lectures (événements, CPU, charge) ; une réponse d'une demande précédente est ignorée."""
        a = int(self.horloge())
        de = a - self.hist["periode"]
        self.hist["t"] = self.horloge()
        types = ",".join(t for t in TYPES_EVENEMENTS if t in self.hist["types"])
        ctx = {"de": de, "a": a, "types": types}
        self.hist["demande"] = ctx
        self._lire(f"/v3/evenements?de={de}&a={a}&type={types}&n={EVENEMENTS_N}", self._recu_historique,
                   "hist_ev", ctx)
        self._lire(f"/v3/historique?serie=cpu&de={de}&a={a}", self._recu_historique, "hist_cpu", ctx)
        self._lire(f"/v3/historique?serie=charge&de={de}&a={a}", self._recu_historique, "hist_charge", ctx)
        self._statut()

    def _recu_historique(self, code, d, cle, ctx):
        if ctx is not self.hist["demande"]:
            return
        if code != 200:
            self.hist["erreur"] = d.get("erreur") or f"Historique illisible ({code})."
            self._statut()
            if cle == "hist_ev":
                self.tableau_ev.vide = self.hist["erreur"]
                self.tableau_ev.definir([])
            return
        self.hist["erreur"] = None
        de, a = ctx.get("de"), ctx.get("a")
        if cle == "hist_ev":
            self.hist["evenements"] = d
            self._montrer_evenements()
        elif cle == "hist_cpu":
            pts = list(zip(d.get("t") or [], d.get("v") or []))
            series = [Serie("Processeur", pts, "accent", "%", 1, moyenne=True)]
            if d.get("max"):
                series.append(Serie("Maximum de la minute", list(zip(d["t"], d["max"])), "accent2", "%", 0,
                                    aire=False))
            self.g_hist_cpu.definir(series, maintenant=a, debut=de, fin=a, ymin=0, ymax=100)
            centre = self.hist.get("centre")
            if centre is not None:                      # clic sur la courbe 12 h de la Vue d'ensemble
                self.hist["centre"] = None
                marge = max(900, min(3600, (a - de) / 12))
                self.g_hist_cpu.suivre(centre - marge, centre + marge)
                self.g_hist_charge.suivre(centre - marge, centre + marge)
        else:
            pts = list(zip(d.get("t") or [], d.get("v") or []))
            self.g_hist_charge.definir([Serie("Charge", pts, "attention", "", 2)], maintenant=a, debut=de, fin=a,
                                       ymin=0)
        self._statut()

    def _evenements_filtres(self):
        ev = (self.hist["evenements"] or {}).get("evenements") or []
        texte = self.filtre.text().strip().casefold()
        if not texte:
            return ev
        res = []
        for e in ev:
            noms = [str(e.get("sujet") or "")]
            det = e.get("detail") or {}
            if e.get("type") == "pic":
                noms += [str(c.get("nom") or "") for c in det.get("coupables") or [] if isinstance(c, dict)]
            if any(texte in n.casefold() for n in noms):
                res.append(e)
        return res

    def _montrer_evenements(self):
        lignes = []
        maintenant = self.horloge()
        for i, e in enumerate(reversed(self._evenements_filtres())):      # plus récents en haut
            typ = e.get("type")
            det = e.get("detail") if isinstance(e.get("detail"), dict) else {}
            texte_type, ton = TYPES_TXT.get(typ, (str(typ), "doux"))
            if typ == "pic":
                coup = [c for c in det.get("coupables") or [] if isinstance(c, dict)]
                detail = detail_pic(det)
                nom = ", ".join(str(c.get("nom")) for c in coup[:3]) or str(e.get("sujet") or "—")
            elif typ == "proc_fin":
                detail = (f"PID {det.get('pid')} · vécu {duree_txt(det.get('duree_s'))}"
                          + (f" · max {cpu_txt(det.get('cpu_max'))} %" if _nombre(det.get("cpu_max")) else ""))
                nom = str(e.get("sujet") or det.get("nom") or "—")
            else:
                detail = (f"PID {det.get('pid')}" + (f" · {det.get('unite')}" if det.get("unite") else "")
                          + (f" · parent {det.get('parent')}" if det.get("parent") else ""))
                nom = str(e.get("sujet") or det.get("nom") or "—")
            lignes.append({"cle": (e.get("t"), typ, i), "cellules": {"heure": heure_txt(e.get("t"), maintenant),
                                                                      "type": texte_type, "nom": nom,
                                                                      "detail": detail},
                           "tons": {"type": ton, "nom": "texte"}, "bulles": {"detail": detail, "nom": nom},
                           "_ev": e})
        self._lignes_ev = {l["cle"]: l["_ev"] for l in lignes}
        self.tableau_ev.vide = ("Lecture…" if self.hist["evenements"] is None else
                                ("Aucun événement ne correspond." if self.filtre.text().strip()
                                 else "Aucun événement sur la période."))
        self.tableau_ev.definir(lignes)
        if self.hist["choisi"] not in self._lignes_ev:
            self.hist["choisi"] = None
            self._montrer_coupables(None)

    def choisir_evenement(self, cle):
        self.hist["choisi"] = cle
        e = self._lignes_ev.get(cle)
        self._montrer_coupables(e)
        if e is not None and e.get("type") == "pic":
            det = e.get("detail") or {}
            debut = det.get("debut") or e.get("t")
            fin = det.get("fin") or (debut + (det.get("duree_s") or 60))
            marge = max(300, (fin - debut))
            self.g_hist_cpu.suivre(debut - marge, fin + marge)
            self.g_hist_charge.suivre(debut - marge, fin + marge)

    def _montrer_coupables(self, e):
        for b in self.boutons_coupables:
            self.coupables_lay.removeWidget(b)
            b.deleteLater()
        self.boutons_coupables = []
        coup = [c for c in ((e or {}).get("detail") or {}).get("coupables") or [] if isinstance(c, dict)] \
            if e is not None and e.get("type") == "pic" else []
        if not coup:
            self.coupables_titre.hide()
            self.coupables_zone.hide()
            return
        self.coupables_titre.setText("Coupables du pic (clic : chercher ce nom)")
        for c in coup[:5]:
            part = f" · {nombre(c.get('part_pct'))} %" if c.get("part_pct") is not None else ""
            b = cartes.Bouton(f"{c.get('nom')}{part}")
            b.setToolTip(f"PID {c.get('pid')} · {c.get('unite') or 'hors unité'} · {nombre(c.get('cpu_s'), 1)} s de "
                         f"processeur pendant le pic")
            b.clicked.connect(lambda _=False, n=str(c.get("nom") or ""): self.chercher_coupable(n))
            self.coupables_lay.insertWidget(len(self.boutons_coupables), b)
            self.boutons_coupables.append(b)
        self.coupables_titre.show()
        self.coupables_zone.show()

    def chercher_coupable(self, nom):
        """Clic sur un coupable : l'historique montre ses démarrages / arrêts et ses autres pics."""
        self.filtre.setText(nom)


def heure_debut_long(t):
    if not isinstance(t, (int, float)) or isinstance(t, bool) or t <= 0:
        return "—"
    d = datetime.fromtimestamp(t)
    n = datetime.now()
    if d.date() == n.date():
        return f"aujourd'hui à {d.strftime('%H:%M:%S')}"
    return f"le {d.strftime('%d/%m/%Y')} à {d.strftime('%H:%M:%S')}"
