"""Onglet Terminal (J5 lot T) : sessions SSH vers le serveur, en onglets, qui restent ouvertes quand on change de page.

Besoin de Louis (besoins 5, 26) : « taper des commandes moi-même » ; « ne pas mettre de temps d'inactivité, je m'en
sers pour /rc des discussions Claude » ; plusieurs onglets ; reste ouvert en changeant de page.
Fondations et règles : app3/terminal/__init__.py. La page ne garde AUCUN état de session : elle lit le gestionnaire
(terminal.sessions) et la session choisie ; ses boutons appellent la session. Rien ne se connecte tout seul : la
première connexion part d'un clic (Connecter, Entrée dans le terminal, « + »).

    PageTerminal(conf, gestion=None, cible=None)
      gestion : terminal.sessions.Sessions (défaut : celui de l'appli) ; cible : terminal.ssh.Cible (défaut : l'hôte
      du relais réglé, compte louis, port 22)
"""
import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QMenu, QMessageBox, QVBoxLayout, QWidget

from .terminal import ssh as terminal_ssh
from .terminal.barre import TONS, BarreSessions
from .terminal.liste import DialogueSessions
from .terminal.sessions import sessions
from .terminal.vue import Vue, police_mono
from .ui import cartes, theme

# J23 : le clic droit copie / colle ; Ctrl+Maj+C / Ctrl+V et Maj+Page haut (historique, comme la molette) marchent
# toujours, retirés de la ligne pour qu'elle tienne entière en vif à 1366 px (test_terminal.py::test_aide_entiere_en_vif)
AIDE = ("Clic droit : copie la sélection, sinon colle · Maj+clic droit : menu · Ctrl+Maj+T : onglet · "
        "Ctrl+Page haut/bas : voisin · double-clic sur un onglet : renommer")


class _Retour(QObject):
    """Ramène dans le fil de l'interface le résultat d'un travail réseau fait dans un fil (liste, arrêt tmux)."""
    fini = Signal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fini.connect(lambda rappel, res: rappel(*res))

    def lancer(self, travail, rappel):
        threading.Thread(target=lambda: self._faire(travail, rappel), daemon=True).start()

    def _faire(self, travail, rappel):
        try:
            res = travail()
        except Exception:   # noqa: BLE001
            res = (None, "Erreur pendant la lecture.")
        self.fini.emit(rappel, res)                  # _RETOUR n'est jamais détruit (sans parent, gardé ici)


_RETOUR = []


def retour():
    """Le relais des travaux réseau de la page : un seul, sans parent, jamais détruit (un fil peut donc toujours y
    émettre)."""
    if not _RETOUR:
        _RETOUR.append(_Retour())
    return _RETOUR[0]


class BoutonUnGeste(cartes.Bouton):
    """Bouton dont un DOUBLE-CLIC compte pour UN geste (C5, 🟡 3) : le 2e clic d'un double-clic ne déclenche rien.

    Pourquoi : quand la connexion échoue tout de suite (port fermé, refus), « Connecter » redevient actif
    (« Reconnecter ») avant le 2e clic d'un double-clic, au même endroit : sans cela, un double-clic lançait deux
    tentatives (deux mots de passe essayés…). La règle tient sans aucun délai écrit ici : c'est le système (Windows,
    Qt) qui décide qu'un 2e appui fait partie d'un double-clic et l'annonce par MouseButtonDblClick ; cet appui-là
    n'arme jamais le bouton. Un clic séparé, plus lent, réessaie normalement ; le clavier (Espace) n'est pas touché."""

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if self.isDown():                    # appui déjà reçu juste avant le double-clic : désarmé
                self.setDown(False)
            e.accept()                           # jamais de mousePressEvent : le relâchement ne cliquera pas
            return
        super().mouseDoubleClickEvent(e)


LARGEUR_ETROITE = 1200      # page plus étroite : bouton « Sessions (3)… » (la ligne d'état garde ≥ 200 px)


def etat_court(s):
    """Ligne d'état COURTE (elle tient en vif à 1366 px, sans « … ») ; le détail complet est dans l'infobulle."""
    e = s.etat
    if e == "connecte":
        if s.annonce:
            t = s.annonce.strip("─ ")
            return t[:1].upper() + t[1:]
        return f"Connecté à {terminal_ssh.heure(s.depuis)} · {s.mode_auth} · " + ("tmux" if s.tmux else "sans tmux")
    if e == "muet":
        return f"Serveur muet depuis {terminal_ssh.heure(s.depuis)} (réseau ?) : session gardée"
    if e == "perdu":
        return f"Connexion perdue à {terminal_ssh.heure(s.depuis)} : Reconnecter " + (
            "retrouve la session" if s.tmux else "ouvre un nouveau shell")
    if e == "erreur":
        return "Connexion impossible : détail dans l'infobulle"
    if e == "attente":
        return "Mot de passe nécessaire" if s.invite and s.invite[0] == "mdp" else (
            "Premier contact : vérifie l'empreinte" if s.invite else "En attente (validation Tailscale ?)")
    if e == "connexion":
        return f"Connexion à {s.cible.texte()} en cours"
    if e == "ferme":
        return f"Déconnecté à {terminal_ssh.heure(s.depuis)}" if s.message.startswith("Déconnecté") else (
            "Session terminée" if s.message.startswith("Session terminée") else "Pas connecté")
    return "Pas connecté"


def cible_par_defaut(conf):
    return terminal_ssh.cible_par_defaut(conf)


class PageTerminal(QWidget):
    def __init__(self, conf=None, gestion=None, cible=None, parent=None):
        super().__init__(parent)
        self.conf = conf if conf is not None else {}
        self.gestion = gestion if gestion is not None else sessions()
        self._cible = cible
        self.session = None                       # session affichée (= gestion.courante)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        g = cartes.Grille(self)
        lay.addWidget(g)
        self.carte = cartes.Carte("Terminal", self.cible().texte())
        g.ajouter(self.carte, 0, 0)
        g.grille.setRowStretch(0, 1)
        corps = self.carte.corps

        self.barre = BarreSessions(self.gestion)
        self.barre.choisi.connect(self.gestion.choisir)
        self.barre.fermer.connect(self.fermer)
        self.barre.nouveau.connect(self.nouvel_onglet)
        self.barre.renomme.connect(self.gestion.renommer)
        self.barre.menu.connect(self.menu_onglet)
        corps.addWidget(self.barre)

        # -- ligne d'état de la session affichée
        h = QHBoxLayout()
        h.setSpacing(10)
        self.pastille = cartes.Pastille("eteint")
        self.l_etat = cartes.TexteStatut("", "doux", 13, 500, droite=False)
        self.b_connecter = BoutonUnGeste("Connecter", "primaire")   # double-clic = une tentative (C5)
        self.b_connecter.clicked.connect(self.connecter)
        self.b_deconnecter = cartes.Bouton("Déconnecter")
        self.b_deconnecter.clicked.connect(self.deconnecter)
        h.addWidget(self.pastille, 0, Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(self.l_etat, 1)
        h.addWidget(self.b_connecter)
        h.addWidget(self.b_deconnecter)
        self._etroite = False
        self.b_sessions = cartes.Bouton("Sessions du serveur…")
        self.b_sessions.setToolTip("Sessions tmux ouvertes sur le serveur : en retrouver une (claude compris) ou en "
                                   "arrêter une")
        self.b_sessions.clicked.connect(self.ouvrir_liste)
        h.addWidget(self.b_sessions)
        self._retour = retour()
        # Sessions tmux détachées (claude laissé sur le serveur) : comptées sur le bouton, pour qu'aucune ne soit
        # oubliée. Source : la dernière liste lue sur le serveur + celles que Louis vient de laisser par le ×.
        self._detachees = set()             # noms lus sur le serveur, sans client attaché
        self._laissees = {}                 # nom laissé par un × ici -> n° de la dernière lecture demandée à ce moment
        self._lecture = 0                   # n° de lecture de la liste (une réponse plus ancienne ne retire rien)
        self._comptees = set()              # sessions déjà comptées à leur connexion (une lecture par connexion)
        self.n_detachees = 0
        # Les deux boutons restent TOUJOURS à leur place (activés ou grisés, jamais l'un à la place de l'autre) :
        # un double-clic sur Connecter ne peut pas tomber sur Déconnecter. Largeur fixe = le plus long des textes.
        theme.coller(self, lambda *_a: self._largeurs())
        self._largeurs()
        corps.addLayout(h)

        # -- premier contact : empreinte à confirmer
        self.p_hote = QWidget()
        vh = QVBoxLayout(self.p_hote)
        vh.setContentsMargins(0, 0, 0, 0)
        vh.setSpacing(6)
        self.l_hote = cartes.Texte("", "att_txt", 13)
        self.l_hote.setWordWrap(True)
        self.l_empreinte = cartes.Texte("", "texte", 13)
        self.l_empreinte.setFont(police_mono(13))
        self.l_empreinte.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.b_confiance = cartes.Bouton("Faire confiance et continuer", "primaire")
        self.b_confiance.clicked.connect(lambda: self.session.confirmer_hote(True))
        self.b_refus = cartes.Bouton("Annuler")
        self.b_refus.clicked.connect(lambda: self.session.confirmer_hote(False))
        hb = QHBoxLayout()
        hb.setSpacing(8)
        hb.addWidget(self.b_confiance)
        hb.addWidget(self.b_refus)
        hb.addStretch(1)
        vh.addWidget(self.l_hote)
        vh.addWidget(self.l_empreinte)
        vh.addLayout(hb)
        corps.addWidget(self.p_hote)

        # -- mot de passe (sans clé ssh utilisable) : jamais pré-rempli, vidé après usage
        self.p_mdp = QWidget()
        vm = QHBoxLayout(self.p_mdp)
        vm.setContentsMargins(0, 0, 0, 0)
        vm.setSpacing(10)
        self.l_mdp = cartes.Texte("", "texte", 13)
        self.e_mdp = QLineEdit()
        self.e_mdp.setEchoMode(QLineEdit.EchoMode.Password)
        self.e_mdp.returnPressed.connect(self._donner_mdp)
        self.b_retenir = cartes.Bouton("Retenir (Windows)")
        self.b_retenir.setCheckable(True)
        self.b_retenir.setToolTip("Gardé par le Gestionnaire d'identification de Windows (service Monitoring-ssh, le "
                                  "même que la 2.0)")
        self.b_mdp = cartes.Bouton("Se connecter", "primaire")
        self.b_mdp.clicked.connect(self._donner_mdp)
        self.b_mdp_annuler = cartes.Bouton("Annuler")
        self.b_mdp_annuler.clicked.connect(lambda: self.session.annuler_invite())
        vm.addWidget(self.l_mdp)
        vm.addWidget(self.e_mdp, 1)
        vm.addWidget(self.b_retenir)
        vm.addWidget(self.b_mdp)
        vm.addWidget(self.b_mdp_annuler)
        corps.addWidget(self.p_mdp)

        # -- le terminal
        self.vue = Vue()
        self.vue.demande_connexion.connect(self.connecter)
        self.vue.raccourci.connect(self._raccourci)
        self.vue.frappe.connect(self._remettre_aide)
        corps.addWidget(self.vue, 1)
        self.l_aide = cartes.TexteStatut(AIDE, "discret", 12, 500, droite=False)
        corps.addWidget(self.l_aide)

        self.gestion.courante_change.connect(self._courante)
        self.gestion.liste_change.connect(self._connexions_nouvelles)
        theme.coller(self, lambda *_a: self._montrer_etat())
        if not self.gestion.liste:
            self.gestion.nouvelle(self.cible())             # un onglet prêt, PAS connecté (rien ne part tout seul)
        self._courante()

    # ---------------------------------------------------------------- cible et onglets
    def cible(self):
        return self._cible if self._cible is not None else cible_par_defaut(self.conf)

    def nouvel_onglet(self):
        """« + » / Ctrl+Maj+T : nouvel onglet, connecté tout de suite (c'est un geste de Louis). Barre pleine : rien."""
        if self.barre.pleine():
            return None
        s = self.gestion.nouvelle(self.cible())
        s.redimensionner(*self.vue.colonnes_lignes())
        s.connecter()
        self.vue.setFocus()
        return s

    def fermer(self, s):
        """Fermer un onglet. Avec tmux : l'onglet se détache, la session tmux continue (claude compris) et se retrouve
        par « Sessions du serveur… » : rien n'est perdu, donc aucune question. Sans tmux : confirmation si une commande
        tourne (claude, vim…), pas devant une invite."""
        if s is None:
            return False
        if not s.tmux and s.commande_en_cours():
            r = QMessageBox.question(self, "Fermer l'onglet",
                                     f"Une commande tourne dans « {s.nom()} ». La fermer coupe la session et ce qui "
                                     "y tourne. Fermer quand même ?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                     QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return False
        laissee = bool(s.tmux) and s.ouverte
        nom = s.nom()
        if laissee:
            self._laissees[s.nom_tmux] = self._lecture
        self.gestion.fermer(s, self.cible())
        if laissee:
            self._noter(f"« {nom} » laissée sur le serveur (claude continue) · Sessions… pour la retrouver ou l'arrêter")
            self.actualiser_compteur()
        return True

    def fermer_et_arreter(self, s):
        """Menu de l'onglet : arrêter AUSSI la session tmux (et ce qui y tourne), après confirmation explicite."""
        if s is None or not (s.tmux and s.ouverte):
            return False
        r = QMessageBox.question(self, "Arrêter la session tmux",
                                 f"Arrêter la session tmux « {s.nom_tmux} » de « {s.nom()} » ? Tout ce qui y tourne "
                                 "(claude, /rc…) s'arrête et ne pourra pas être retrouvé.",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return False

        def fini():
            if s.etat in ("ferme", "perdu", "erreur") and s in self.gestion.liste:
                try:
                    s.change.disconnect(fini)
                except (RuntimeError, TypeError):
                    pass
                self.gestion.fermer(s, self.cible())
        s.change.connect(fini)
        s.arreter_et_deconnecter()
        return True

    # ---------------------------------------------------------------- sessions du serveur (geste explicite)
    def _transport(self):
        """Une connexion ouverte avec tmux (l'onglet affiché d'abord) : la liste passe par elle."""
        for s in [self.session] + [x for x in self.gestion.liste if x is not self.session]:
            if s is not None and s.ouverte and s.tmux and s.transport is not None:
                return s.transport
        return None

    def sessions_serveur(self, rappel):
        """rappel(liste | None, message) dans le fil de l'interface ; chaque liste lue met aussi le compteur à jour."""
        t = self._transport()
        if t is None:
            rappel(None, "Connecte d'abord un onglet (avec tmux) : la liste passe par sa connexion.")
            return

        self._lecture += 1
        numero = self._lecture

        def recue(infos, message=""):
            self._liste_recue(infos, numero)
            rappel(infos, message)
        self._retour.lancer(lambda: (terminal_ssh.lister_tmux(t), ""), recue)

    # ---------------------------------------------------------------- compteur des sessions détachées
    def _liste_recue(self, infos, numero):
        if infos is None:
            return
        noms = {i["nom"] for i in infos}
        self._detachees = {i["nom"] for i in infos if not i["attaches"]}
        for nom, avant in list(self._laissees.items()):
            if numero > avant and nom not in noms:   # arrêtée ailleurs (lecture demandée APRÈS le ×) : plus à compter
                del self._laissees[nom]
        self._compter()

    def _compter(self):
        ouvertes = {x.nom_tmux for x in self.gestion.liste}
        n = len((self._detachees | set(self._laissees)) - ouvertes)
        self.n_detachees = n
        texte = self._texte_sessions(n)
        if self.b_sessions.texte != texte:
            self.b_sessions.definir_texte(texte)
            self.b_sessions.setFixedWidth(self._largeur_sessions)   # definir_texte remet une largeur minimale
            self.b_sessions.setToolTip(
                "Sessions tmux ouvertes sur le serveur : en retrouver une (claude compris) ou en arrêter une" +
                (f"\n{theme.pluriel(n, 'session détachée')} : ce qui y tourne continue sur le serveur." if n else ""))

    def _texte_sessions(self, n):
        """Page étroite (< LARGEUR_ETROITE) : « Sessions (3)… », pour laisser ≥ 200 px à la ligne d'état."""
        if self._etroite:
            return "Sessions…" if not n else f"Sessions ({n})…"
        return "Sessions du serveur…" if not n else f"Sessions du serveur ({theme.pluriel(n, 'détachée')})…"

    def resizeEvent(self, e):
        super().resizeEvent(e)
        etroite = self.width() < LARGEUR_ETROITE
        if etroite != self._etroite:
            self._etroite = etroite
            self._largeurs()                             # largeur fixe propre à ce mode (rien ne bouge ensuite)
            self.b_sessions.texte = ""                   # forcer le nouveau texte
            self._compter()

    def actualiser_compteur(self):
        if self._transport() is not None:
            self.sessions_serveur(lambda *_a: None)
        else:
            self._compter()

    def _connexions_nouvelles(self):
        """À chaque connexion (tmux) d'un onglet : relire la liste (une fois par connexion)."""
        for x in self.gestion.liste:
            cle = (id(x), x.depuis)
            if x.etat == "connecte" and x.tmux and cle not in self._comptees:
                self._comptees.add(cle)
                self.actualiser_compteur()
                return

    def _noter(self, texte):
        """Note brève, non bloquante, à la place de la ligne d'aide (rien ne bouge) ; l'aide revient à la frappe."""
        self.l_aide.definir_role("accent_txt")      # C5 : 5,2:1 en pâle (« accent » : 2,5:1)
        self.l_aide.setText(texte)

    def _remettre_aide(self):
        if self.l_aide.text() != AIDE:
            self.l_aide.definir_role("discret")
            self.l_aide.setText(AIDE)

    def ouvrir_liste(self):
        d = DialogueSessions(self)
        d.open()
        return d

    def rattacher(self, info):
        """Reprendre la session tmux `info` dans un onglet. Si elle est déjà dans un onglet : on y va. Venant d'un
        autre PC, ou avec un client déjà attaché : signalé, Non par défaut."""
        deja = next((x for x in self.gestion.liste if x.nom_tmux == info["nom"]), None)
        if deja is not None:
            self.gestion.choisir(deja)
            return True
        raisons = []
        if info.get("pc") and info["pc"] != self.gestion.pc:
            raisons.append(f"elle a été ouverte depuis un autre PC ({info['pc']})")
        if info.get("attaches"):
            raisons.append("un autre client y est déjà attaché : vous la partagerez, ce que l'un tape, l'autre le voit")
        if raisons:
            r = QMessageBox.question(self, "Rattacher la session",
                                     f"« {info.get('titre') or info['nom']} » : " + " ; ".join(raisons) +
                                     ". Rattacher quand même ?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                     QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return False
        if self.barre.pleine():
            return False
        s = self.gestion.nouvelle(self.cible(), titre=info.get("titre") or "", nom_tmux=info["nom"])
        s.redimensionner(*self.vue.colonnes_lignes())
        s.connecter()
        self.vue.setFocus()
        return True

    def ouvrir_depuis_ailleurs(self, nom, titre=""):
        """J23 : entrée pour un autre onglet de l'appli (Claude › « Ouvrir dans le Terminal ») : rattacher la session
        tmux `nom`, lancée par le serveur, dans un onglet. Déjà dans un onglet : on y va (jamais deux onglets sur la
        même session). Sinon un onglet neuf qui se CONNECTE lui-même puis se rattache (rien d'autre n'est demandé :
        le geste de Louis est explicite et la session vient du serveur, pas d'un autre PC).
        Rend (vrai, message) ; (faux, raison) si rien n'a été fait."""
        if not isinstance(nom, str) or not nom.startswith(terminal_ssh.PREFIXE_TMUX):
            return False, "Nom de session tmux invalide."
        deja = next((x for x in self.gestion.liste if x.nom_tmux == nom), None)
        if deja is not None:
            self.gestion.choisir(deja)
            if not deja.ouverte and not deja.occupee:
                self.connecter()                 # onglet déjà là mais déconnecté : il se reconnecte (même session)
            self.vue.setFocus()
            return True, "Session déjà dans un onglet."
        if self.barre.pleine():
            return False, "Trop d'onglets ouverts dans le Terminal : ferme-en un."
        s = self.gestion.nouvelle(self.cible(), titre=titre or "", nom_tmux=nom)
        s.redimensionner(*self.vue.colonnes_lignes())
        s.connecter()
        self.vue.setFocus()
        return True, "Connexion puis rattachement…"

    def arreter_session_serveur(self, info, rappel):
        t = self._transport()
        if t is None:
            return False
        r = QMessageBox.question(self, "Arrêter la session tmux",
                                 f"Arrêter « {info.get('titre') or info['nom']} » sur le serveur ? Ce qui y tourne "
                                 f"({info.get('commande') or '?'}) s'arrête et ne pourra pas être retrouvé.",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return False
        def fini(ok):
            self._laissees.pop(info["nom"], None)
            self._detachees.discard(info["nom"])
            self._compter()
            self.actualiser_compteur()
            rappel(ok)
        self._retour.lancer(lambda: (terminal_ssh.arreter_tmux(t, info["nom"]),), fini)
        return True

    def menu_onglet(self, s, pos):
        m = QMenu(self)
        m.addAction("Renommer", lambda: self.barre.renommer(s))
        m.addAction("Fermer (la session tmux continue)" if s.tmux else "Fermer", lambda: self.fermer(s))
        a = m.addAction("Fermer et arrêter la session tmux…", lambda: self.fermer_et_arreter(s))
        a.setEnabled(bool(s.tmux and s.ouverte))
        m.addSeparator()
        m.addAction("Sessions du serveur…", self.ouvrir_liste)
        m.exec(pos)

    def _raccourci(self, quoi):
        if quoi == "nouveau":
            self.nouvel_onglet()
        elif quoi == "fermer":
            self.fermer(self.session)
        elif quoi in ("suivant", "precedent"):
            v = self.gestion.voisin(1 if quoi == "suivant" else -1)
            if v is not None:
                self.gestion.choisir(v)

    # ---------------------------------------------------------------- session affichée
    def _courante(self):
        s = self.gestion.courante
        if s is self.session:
            return
        if self.session is not None:
            for sig, slot in ((self.session.change, self._montrer_etat), (self.session.validation, self._validation)):
                try:
                    sig.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        self.session = s
        if s is not None:
            s.change.connect(self._montrer_etat)
            s.validation.connect(self._validation)
        self.vue.afficher(s)
        self._montrer_etat()
        if self.isVisible():
            self.vue.setFocus()

    def _largeurs(self):
        b = self.b_connecter
        garde = b.texte
        largeur = 0
        for t in ("Connecter", "Reconnecter"):
            b.definir_texte(t)
            largeur = max(largeur, b.sizeHint().width())
        b.definir_texte(garde)
        b.setFixedWidth(largeur)
        self._largeur_connecter = largeur
        self.b_deconnecter.setFixedWidth(self.b_deconnecter.sizeHint().width())
        b = self.b_sessions
        garde = b.texte
        largeur = 0
        for t in (self._texte_sessions(0), self._texte_sessions(88)):
            b.definir_texte(t)
            largeur = max(largeur, b.sizeHint().width())
        b.definir_texte(garde)
        b.setFixedWidth(largeur)                         # le compteur change sans rien déplacer
        self._largeur_sessions = largeur

    def connecter(self):
        s = self.session
        if s is None:
            return
        s.redimensionner(*self.vue.colonnes_lignes())
        s.connecter()
        self.vue.setFocus()

    def deconnecter(self):
        if self.session is not None:
            self.session.deconnecter()

    def _donner_mdp(self):
        mdp = self.e_mdp.text()
        self.e_mdp.clear()                    # le mot de passe tapé ne reste pas dans le champ
        if mdp and self.session is not None:
            self.session.donner_mdp(mdp, self.b_retenir.isChecked())

    def _validation(self, lien):
        QDesktopServices.openUrl(QUrl(lien))

    def _montrer_etat(self):
        s = self.session
        if s is None:
            return
        self.pastille.definir(TONS.get(s.etat, "eteint"))
        role = {"connecte": "doux", "muet": "att_txt", "perdu": "danger_txt", "erreur": "danger_txt",
                "attente": "att_txt", "connexion": "doux"}.get(s.etat, "doux")
        if s.annonce and s.etat == "connecte":
            role = "ok_txt"
        self.l_etat.definir_role(role)
        self.l_etat.setText(etat_court(s))
        self.l_etat.setToolTip(s.message)               # le détail complet
        texte = "Reconnecter" if s.etat in ("perdu", "erreur", "ferme") else "Connecter"
        if self.b_connecter.texte != texte:
            self.b_connecter.definir_texte(texte)
            self.b_connecter.setFixedWidth(self._largeur_connecter)
        actif = not s.ouverte and not s.occupee
        if self.b_connecter.isEnabled() != actif or self.b_connecter.property("genre") != ("primaire" if actif else ""):
            self.b_connecter.setEnabled(actif)
            self.b_connecter.setProperty("genre", "primaire" if actif else "")   # grisé : plus l'air d'un bouton bleu
            self.b_connecter.style().unpolish(self.b_connecter)
            self.b_connecter.style().polish(self.b_connecter)
        self.b_deconnecter.setEnabled(s.ouverte or s.occupee)
        inv = s.invite
        hote = inv is not None and inv[0] == "hote"
        mdp = inv is not None and inv[0] == "mdp"
        if hote:
            self.l_hote.setText(f"Premier contact avec {s.cible.hote} : vérifie que l'empreinte de sa clé ({inv[1]}) "
                                "est bien celle du serveur (sur le serveur : ssh-keygen -lf "
                                f"/etc/ssh/ssh_host_{inv[1].replace('ssh-', '')}_key.pub). Elle sera ensuite gardée.")
            self.l_empreinte.setText(inv[2])
        if mdp:
            self.l_mdp.setText(inv[1] or "Mot de passe nécessaire.")
            self.e_mdp.setPlaceholderText(f"mot de passe de {s.cible.utilisateur}")
        if self.p_hote.isHidden() == hote:
            self.p_hote.setVisible(hote)
        if self.p_mdp.isHidden() == mdp:
            self.p_mdp.setVisible(mdp)
            if mdp:
                self.e_mdp.setFocus()
            else:
                self.e_mdp.clear()
        self.carte.definir_etiquette(s.cible.texte())

    def showEvent(self, e):
        super().showEvent(e)
        self.vue.setFocus()
