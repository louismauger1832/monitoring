"""Fenêtre principale de Monitoring 3.0 : cadre du lot B (barre d'onglets, en-tête, pile animée), 10 pages, bandeau
« hors ligne », connexion.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin : Louis ouvre l'appli (souvent au lycée, sur le partage de connexion de son téléphone), voit tout de suite
  les chiffres vivants, change d'onglet à la souris ou au clavier ; quand le réseau tombe, il le voit avec l'heure des
  dernières données, et tout reprend seul quand le réseau revient. Jamais : une fenêtre figée par le réseau, un chiffre
  faux après une coupure, le jeton affiché, des données mobiles gaspillées.
  Règles toujours vraies :
    1. Le fil de l'interface ne touche jamais le réseau (client.Connexion = fil à part, messages passés par signal).
    2. Une seule source de vérité : etat.Etat ; un seul endroit l'écrit (Etat.recevoir) ; les pages lisent seulement.
    3. Après une coupure, rien n'est appliqué tant qu'un état complet n'est pas reçu (aucune différence sautée).
    4. Un seul endroit change l'onglet courant : Cadre.aller() (Fenetre EST un Cadre) ; clic, chiffres, Ctrl+chiffre
       et code y passent tous. Une seule pile (ui.cadre.PileAnimee), une seule gestion des touches (Cadre).
    5. Rien ne bouge sous la souris : le bandeau flotte par-dessus le bas de la fenêtre, il ne pousse rien ; l'état
       de la connexion dans la barre a une largeur fixe (les onglets ne bougent pas quand il change).
  Architecture retenue : fil réseau + état central + pages abonnées (comparé à : sondage QTimer de /v3/instantane
  dans le fil Qt, rejeté car il gèle l'interface et coûte ~14 Mo/h ; QNetworkAccessManager dans le fil Qt, rejeté
  car gzip en flux et lignes coupées à gérer à la main, et un traitement lent bloque quand même l'affichage).
  Clavier : 1 à 9 (et 0 = Réglages) seuls passent seulement si aucun champ de saisie ne les a pris (événement
  remonté jusqu'à la fenêtre : un champ, le futur terminal, les gardent) ; Ctrl+1 à Ctrl+0 (barre) marchent partout.
"""
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget

from . import client, nom_version, reglages
from .mise_a_jour import MiseAJour         # J7 : mise à jour GitHub, retour à la 2.0
from .etat import Etat
from .onglets import ONGLETS
from .pages import PageVide, sous_titre
from .ui import cartes, theme
from .ui.barre import ETATS
from .ui.cadre import Cadre
from .vue_ensemble import VueEnsemble
from .page_batterie import PageBatterie
from .requetes import Acces
from .page_claude import PageClaude
from .page_processus import PageProcessus
from .page_sites import PageSites
from .page_systeme import PageSysteme
from .page_tailscale import PageTailscale
from .page_terminal import PageTerminal
from . import alertes                                   # J5 lot B
from .page_blocnotes import PageBlocNotes                # J5 lot B
from .page_reglages import PageReglages                  # J5 lot B

EN_LIGNE, CONNEXION, HORS_LIGNE, FIGEES = ETATS       # textes d'état de la barre (sa largeur est prévue pour eux)


class Pont(QObject):
    """Fait passer les rappels du fil réseau au fil de l'interface (connexion Qt en file, ordre garanti)."""
    message = Signal(str, object)
    connexion = Signal(str, object)


def heure(t):
    return time.strftime("%H:%M:%S", time.localtime(t)) if t else None


class Bandeau(QWidget):
    """Bandeau flottant (ne pousse rien) : « Connexion… » ou « Hors ligne · dernières données à … ».
    Couleurs du thème, dessinées par paintEvent (aucune règle de feuille de style) : attention (orange) pendant une
    connexion ou des mesures figées, danger (rouge) hors ligne."""

    def __init__(self, etat, reessayer, parent=None):
        super().__init__(parent)
        self.etat = etat
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 10, 12, 10)
        lay.setSpacing(12)
        self.texte = cartes.Texte("", "att_txt", "texte_px", 500)
        self.texte.setWordWrap(True)
        self.bouton = cartes.Bouton("Réessayer")
        self.bouton.clicked.connect(reessayer)
        lay.addWidget(self.texte, 1)
        lay.addWidget(self.bouton)
        self._prochain = None               # heure locale du prochain essai (pas de compte à rebours : aucun minuteur)
        etat.connexion_change.connect(self._sur_connexion)
        etat.change.connect(self._sur_donnees)
        theme.coller(self, lambda *_a: self.update())
        self.hide()

    def ton(self):
        return "danger" if self.etat.connexion == "hors_ligne" else "attention"

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        ray = 0 if theme.est_vif() else 12
        couleur = theme.c(self.ton())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.c("surface"))                  # opaque : le bandeau flotte sur le contenu
        p.drawRoundedRect(r, ray, ray)
        p.setPen(QPen(theme.alpha(couleur, .5), 1))
        p.setBrush(theme.alpha(couleur, .14))
        p.drawRoundedRect(r, ray, ray)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(couleur)
        p.drawRoundedRect(QRectF(r.left() + 6, r.top() + 8, 4, r.height() - 16), 0 if theme.est_vif() else 2,
                          0 if theme.est_vif() else 2)
        p.end()

    def _sur_connexion(self):
        attente = self.etat.info.get("prochain_essai_s")
        self._prochain = time.time() + float(attente) if self.etat.connexion == "hors_ligne" and attente else None
        role = "danger_txt" if self.etat.connexion == "hors_ligne" else "att_txt"
        if self.texte.role != role:
            self.texte.definir_role(role)
        self.mettre_a_jour()
        self.update()

    def _sur_donnees(self, cles):
        if "*" in cles or "relais" in cles:
            self.mettre_a_jour()

    def fige(self):
        """En ligne mais le relevé du serveur ne mesure plus (relais.frais faux) : les chiffres affichés sont vieux."""
        return self.etat.connexion == "en_ligne" and bool(self.etat.donnees) and not self.etat.frais()

    def texte_actuel(self):
        e, info = self.etat.connexion, self.etat.info
        dernieres = heure(self.etat.derniere_donnee)
        suite = f" · dernières données à {dernieres}" if dernieres else " · aucune donnée reçue"
        if e in ("attente", "connexion"):
            return ("Reconnexion au relais…" + suite) if dernieres else "Connexion au relais…"
        if self.fige():
            t = self.etat.valeur("t")
            quand = f" depuis {heure(t)}" if isinstance(t, (int, float)) else ""
            return f"Mesures du serveur figées{quand} : le relevé ne répond plus (relais joignable)."
        if e == "hors_ligne":
            cause = info.get("message") or "Relais injoignable."
            essai = f" Nouvel essai à {heure(self._prochain)}." if self._prochain else ""
            return f"Hors ligne{suite} · {cause}{essai}"
        return ""

    def mettre_a_jour(self):
        visible = self.etat.connexion != "en_ligne" or self.fige()
        if visible:
            t = self.texte_actuel()
            if self.texte.text() != t:
                self.texte.setText(t)
                self.parent().placer_bandeau()
            if self.bouton.isHidden() == (self.etat.connexion == "hors_ligne"):
                self.bouton.setVisible(self.etat.connexion == "hors_ligne")
                self.parent().placer_bandeau()
        if visible != self.isVisible():
            self.setVisible(visible)
            if visible:
                self.raise_()
                self.parent().placer_bandeau()


class Fenetre(Cadre):
    """La fenêtre EST le cadre du lot B : onglet_change, courant, aller() et les touches viennent de Cadre."""

    def __init__(self, conf=None, etat=None, parent=None):
        super().__init__(ONGLETS, None, parent)
        self.conf = dict(conf if conf is not None else reglages.lire())
        self.etat = etat if etat is not None else Etat(self)
        self.connexion = None
        self.setWindowTitle(f"Monitoring {nom_version()}")      # J7 : « Monitoring 3.0 bêta »
        self.setMinimumSize(960, 600)
        self.pont = Pont(self)
        self.pont.message.connect(self.etat.recevoir, Qt.QueuedConnection)
        self.pont.connexion.connect(self.etat.connexion_changee, Qt.QueuedConnection)

        self.acces = Acces(lambda: (self.conf.get("relais"), self.conf.get("jeton")), self)   # LE client commun
        self.maj = MiseAJour(self)                     # J7 : relue seule dans le .exe Windows (8 s puis 30 min)
        self.maj.quitter.connect(self.quitter_pour_maj)
        self.pages = {}
        for o in ONGLETS:
            if o.cle == "vue":
                p = VueEnsemble(self.etat, self.acces, notifieur=alertes.pour_fenetre(self))   # J5 lot B
            elif o.cle == "batterie":
                p = PageBatterie(self.etat, self.acces)
            elif o.cle == "processus":
                p = PageProcessus(self.etat, self.conf, acces=self.acces)
            elif o.cle == "sites":
                p = PageSites(self.etat, self.conf, acces=self.acces)
            elif o.cle in ("tailscale", "systeme"):      # J4 lot A2
                p = (PageTailscale if o.cle == "tailscale" else PageSysteme)(self.etat, self.conf, acces=self.acces)
            elif o.cle == "terminal":                  # J5 lot T
                p = PageTerminal(self.conf)
            elif o.cle == "notes":                     # J5 lot B
                p = PageBlocNotes(self.etat, self.conf, acces=self.acces)
            elif o.cle == "claude":
                p = PageClaude(self.etat, self.conf, acces=self.acces)
            elif o.cle == "reglages":
                p = PageReglages(self.conf, self.etat, maj=self.maj)
                p.theme_choisi.connect(self.choisir_theme)
                p.connexion_choisie.connect(self.choisir_connexion)
            else:
                p = PageVide(o)
            self.pages[o.cle] = p
            self.ajouter_page(o.cle, p, sous_titre(o.cle), getattr(p, "droite", None))

        # J23 : Claude › « Ouvrir dans le Terminal » : le Terminal rattache la session tmux lancée par le serveur, puis
        # l'onglet Terminal est montré (par Cadre.aller, seul endroit qui change l'onglet) ; sinon la raison reste
        # affichée dans l'onglet Claude (R3)
        self.pages["claude"].ouvrir_terminal.connect(self.ouvrir_dans_terminal)
        self.bandeau = Bandeau(self.etat, self.reessayer, self)
        self.etat.connexion_change.connect(self._etat_barre)
        self.etat.change.connect(self._sur_donnees)
        self._etat_barre()

    def ouvrir_dans_terminal(self, nom_tmux, titre):
        ok, texte = self.pages["terminal"].ouvrir_depuis_ailleurs(nom_tmux, titre)
        self.pages["claude"].resultat_terminal(ok, texte if not ok else f"« {titre or nom_tmux} » : {texte}")
        if ok:
            self.aller("terminal")
        return ok

    def _etat_barre(self):
        e = self.etat.connexion
        if e == "en_ligne":
            if self.bandeau.fige():
                self.barre.definir_etat(FIGEES, "attention")
            else:
                self.barre.definir_etat(EN_LIGNE, "ok")
        elif e == "hors_ligne":
            self.barre.definir_etat(HORS_LIGNE, "danger")
        else:
            self.barre.definir_etat(CONNEXION, "attention")

    def _sur_donnees(self, cles):
        if "*" in cles or "relais" in cles:
            self._etat_barre()

    # ---- bandeau flottant
    def placer_bandeau(self):
        b = self.bandeau
        largeur = min(820, self.width() - 48)
        b.setFixedWidth(max(200, largeur))
        lay = b.layout()
        m = lay.contentsMargins()
        bouton = 0 if b.bouton.isHidden() else b.bouton.sizeHint().width() + lay.spacing()
        texte = b.texte.heightForWidth(b.width() - m.left() - m.right() - bouton)
        b.setFixedHeight(max(texte, b.bouton.sizeHint().height()) + m.top() + m.bottom())
        b.move((self.width() - b.width()) // 2, self.height() - b.height() - 16)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.placer_bandeau()
        if getattr(self, "_ombres_lancees", False):    # ombres des vues cachées refaites 0,5 s après la fin du geste
            if getattr(self, "_minuteur_ombres", None) is None:
                from PySide6.QtCore import QTimer
                self._minuteur_ombres = QTimer(self)
                self._minuteur_ombres.setSingleShot(True)
                self._minuteur_ombres.setInterval(500)
                self._minuteur_ombres.timeout.connect(self.preparer_ombres)
            self._minuteur_ombres.start()

    # ---- connexion
    def demarrer_connexion(self):
        self.arreter_connexion()
        self.connexion = client.Connexion(self.conf.get("relais"), self.conf.get("jeton"),
                                          self.pont.message.emit, self.pont.connexion.emit)
        self.connexion.demarrer()

    def arreter_connexion(self):
        if self.connexion is not None:
            self.connexion.arreter()
            self.connexion = None

    def reessayer(self):
        if self.connexion is not None:
            self.connexion.reessayer()

    def a_jour(self):
        """True quand des données du relais sont arrivées et que la connexion est vivante (tests, captures)."""
        return self.etat.connexion == "en_ligne" and bool(self.etat.donnees)

    # ---- réglages
    def choisir_theme(self, nom):
        self.conf["theme"] = nom
        theme.appliquer(QApplication.instance(), nom)
        self.preparer_ombres()
        reglages.ecrire(v3_theme=nom)
        self.pages["reglages"].montrer_conf(self.conf)

    def choisir_connexion(self, adresse, jeton):
        cles = {"relais": adresse or reglages.RELAIS_DEFAUT}
        if jeton:
            cles["jeton"] = jeton
        reglages.ecrire(**cles)
        self.conf.update(cles)
        self.pages["reglages"].montrer_conf(self.conf)
        self.demarrer_connexion()

    # ---- ombres des vues préparées d'avance (J6 : première ouverture d'une vue ≤ 100 ms)
    def preparer_ombres(self, delai_ms=40):
        """Compose, une vue cachée à la fois (une toutes les `delai_ms`, la fenêtre reste libre), les ombres des
        cartes de chaque vue : le calcul ne tombe plus au moment où Louis ouvre la vue. Relancé après un changement
        de thème ou de taille ; une vue déjà prête ne coûte presque rien (la clé de disposition est la même).
        Le minuteur est un ENFANT de la fenêtre (arrêté par closeEvent, détruit avec elle) : jamais de rappel vers
        une fenêtre détruite (une fermeture coupe tout ce qui peut encore la rappeler)."""
        from PySide6.QtCore import QTimer
        from .ui.cartes import Grille
        self._ombres_file = [g for cle, p in self.pages.items() if cle != self.courant for g in p.findChildren(Grille)]
        if getattr(self, "_minuteur_prep", None) is None:
            self._minuteur_prep = QTimer(self)
            self._minuteur_prep.setSingleShot(True)
            self._minuteur_prep.timeout.connect(self._preparer_suivante)
        self._minuteur_prep.setInterval(delai_ms)
        self._minuteur_prep.start()

    def _preparer_suivante(self):
        if not self._ombres_file or not self.isVisible():
            return
        g = self._ombres_file.pop(0)
        try:
            g.preparer_ombres()
        except RuntimeError:                           # grille détruite entre-temps
            pass
        self._minuteur_prep.start()

    def showEvent(self, ev):
        super().showEvent(ev)
        if not getattr(self, "_ombres_lancees", False):
            self._ombres_lancees = True
            self.preparer_ombres()

    def quitter_pour_maj(self):
        """J7 : MiseAJour.exe est lancé (ou en demande la sortie) : sortie propre (closeEvent), puis fin de l'appli."""
        from PySide6.QtCore import QTimer
        self.close()
        app = QApplication.instance()
        if app is not None:
            QTimer.singleShot(0, app.quit)

    def closeEvent(self, ev):
        self.maj.arreter()
        for m in (getattr(self, "_minuteur_prep", None), getattr(self, "_minuteur_ombres", None)):
            if m is not None:
                m.stop()
        self._ombres_file = []
        self.arreter_connexion()
        self.acces.arreter()
        rendre_presse_papiers()
        super().closeEvent(ev)


def rendre_presse_papiers():
    """G6 (J6) : un QMimeData posé par l'appli et encore dans le presse-papiers fait planter Python à sa sortie
    (erreur de segmentation, PySide 6 : jalons/J17_testeur/scripts/s11b.py) si la sortie ne passe pas par
    aboutToQuit. À la fermeture : le secret copié est effacé s'il y est encore (règle du coffre), puis, si le
    presse-papiers est à NOUS, son texte est reposé en texte simple (ce que Louis a copié reste, sans QMimeData).
    Le presse-papiers d'une autre appli n'est jamais touché."""
    from .page_systeme import presse_papiers
    app = QApplication.instance()
    if app is None:
        return
    presse_papiers().effacer()
    cb = app.clipboard()
    if not (cb.ownsClipboard() or QApplication.platformName() == "offscreen"):
        return
    texte = cb.text()
    cb.clear()
    if texte:
        cb.setText(texte)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Monitoring")
    conf = reglages.lire()
    theme.appliquer(app, conf["theme"])
    from . import demarrage
    demarrage.retirer_herite(demarrage.registre_par_defaut(), reglages.brut(), reglages.ecrire)   # choix du 26/12
    f = Fenetre(conf)
    ecran = app.primaryScreen().availableGeometry() if app.primaryScreen() else None
    largeur, hauteur = 1366, 768
    if ecran is not None:
        largeur, hauteur = min(largeur, ecran.width()), min(hauteur, ecran.height())
    f.resize(largeur, hauteur)
    icone = Path(__file__).resolve().parent / "monitoring.png"       # J7 : icône de la fenêtre et de la barre des tâches
    if icone.is_file():
        app.setWindowIcon(QIcon(str(icone)))
    # J7 : démarrage avec Windows (clé Run « --cache ») : la 3.0 n'a pas d'icône près de l'horloge, elle démarre réduite.
    # Apparition sans grisaillement (bloc-notes 31/12) : app3/apparition.py, seul endroit qui montre la fenêtre.
    from . import apparition
    apparition.montrer(f, reduite="--cache" in sys.argv[1:])
    f.demarrer_connexion()
    code = app.exec()
    f.arreter_connexion()
    return code
