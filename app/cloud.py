"""Page Cloud (J3) : fichiers du Nextcloud de Louis, à glisser-déposer vers Windows (et l'inverse).

- Connexion : mot de passe d'APPLICATION Nextcloud (Paramètres → Sécurité), testé puis gardé par keyring
  (Gestionnaire d'identification de Windows), jamais dans config.json.
- Parcourir (fil d'Ariane, double-clic sur un dossier), Télécharger (vers Téléchargements\\Monitoring, puis ouvre le
  dossier), Envoyer (fichiers choisis ou déposés depuis l'Explorateur dans la liste), Nouveau dossier, glisser un
  fichier de la liste vers l'Explorateur / le bureau (téléchargé d'abord dans un dossier temporaire), barre de
  progression par transfert. Chaque requête réseau tourne dans un fil à part : la fenêtre ne gèle jamais.
- J8 (lot 4) : aperçu des images (png, jpg, webp, gif, bmp) et des PDF (apercu.py) : double-clic ou « Aperçu ».
"""
import os
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QMimeData, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QDrag, QFont
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QInputDialog, QLineEdit, QListWidget,
                               QListWidgetItem, QSizePolicy, QVBoxLayout, QWidget)

from . import apercu, cloud_client as cc, config, icones, theme
from .pages import Icone, Page, ligne
from .widgets import Barre, Bouton, BoutonRond, Verre, definir_ton, etiquette, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
ROLE_ELEMENT = Qt.ItemDataRole.UserRole + 1
DRAG_SYNCHRONE_MAX = 300 * 1024 * 1024      # glisser vers l'Explorateur : au-delà, utiliser « Télécharger »


def taille_lisible(n):
    if n is None:
        return ""
    for u in ("o", "Ko", "Mo", "Go"):
        if n < 1024 or u == "Go":
            return f"{n:.0f} {u}" if u == "o" else f"{n:.1f} {u}".replace(".", ",")
        n /= 1024


def dossier_telechargements():
    d = Path.home() / "Downloads" / "Monitoring"
    d.mkdir(parents=True, exist_ok=True)
    return d


class ListeFichiers(QListWidget):
    """Liste du dossier courant : accepte les fichiers déposés depuis l'Explorateur, et se laisse glisser vers lui."""
    deposes = Signal(list)          # chemins locaux
    glisser_sortie = Signal(list)   # éléments à télécharger avant le glisser

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setIconSize(QSize(22, 22))
        self.setUniformItemSizes(True)
        self.setFrameShape(QListWidget.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(260)
        self.fournisseur = None       # fonction(liste d'éléments) -> liste de chemins locaux (téléchargés)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and e.source() is not self:
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls() and e.source() is not self:
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        if e.source() is self:
            e.ignore()
            return
        chemins = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        chemins = [c for c in chemins if os.path.isfile(c)]
        if chemins:
            self.deposes.emit(chemins)
            e.acceptProposedAction()

    def startDrag(self, actions):
        elements = [it.data(ROLE_ELEMENT) for it in self.selectedItems()]
        elements = [x for x in elements if x is not None and not x.dossier]
        if not elements or self.fournisseur is None:
            return
        chemins = self.fournisseur(elements)
        if not chemins:
            return
        m = QMimeData()
        m.setUrls([QUrl.fromLocalFile(c) for c in chemins])
        d = QDrag(self)
        d.setMimeData(m)
        d.exec(Qt.DropAction.CopyAction)


class Transfert(QWidget):
    """Une ligne de transfert : icône, nom, sens, barre de progression, état final."""

    def __init__(self, nom, sens, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 2)
        v.setSpacing(5)
        self.nom = texte(nom, 13, DB)
        self.etat = texte("en attente…", 12, role="discret", chiffres=True)
        v.addLayout(ligne(Icone("bas" if sens == "bas" else "haut", 18, nue=True), self.nom, None, self.etat, espace=8))
        self.barre = Barre(6, seuils=(2, 2))
        v.addWidget(self.barre)

    def progres(self, fait, total):
        if total:
            self.barre.set(fait / total)
            self.etat.setText(f"{taille_lisible(fait)} / {taille_lisible(total)}")
        else:
            self.etat.setText(taille_lisible(fait))

    def fini(self, ok, message):
        if ok:
            self.barre.set(1.0)
        self.barre.couleur_fixe = theme.courant()["vert" if ok else "rouge"]
        self.barre.update()
        self.etat.setText(message)
        definir_ton(self.etat, "ok" if ok else "panne")


class PageCloud(Page):
    titre = "Cloud"
    sous_titre = "Fichiers du Nextcloud : parcourir, télécharger, envoyer, glisser-déposer avec l'Explorateur"
    _liste = Signal(object, str, str)                 # (éléments | None, chemin, erreur)
    _connexion = Signal(bool, str, bool)              # (ok, message, gardé durablement)
    _progres = Signal(object, int, int)               # (Transfert, fait, total)
    _fin = Signal(object, bool, str, str)             # (Transfert, ok, message, chemin local)

    def __init__(self, conf=None, parent=None):
        super().__init__(parent)
        self.conf = conf if conf is not None else config.lire()
        self.client = None
        self.chemin = ""
        self._elements = []             # J8 : éléments du dossier affiché (aperçu : précédent / suivant)
        self._occupe = False
        apercu.vider_cache()            # J8 : restes d'une session précédente
        self._liste.connect(self._afficher_liste)
        self._connexion.connect(self._connexion_finie)
        self._progres.connect(lambda t, f, n: t.progres(f, n))
        self._fin.connect(self._transfert_fini)

        # -- en-tête
        self.c_tete = Verre(padding=(22, 16, 22, 16), survol=False)
        v = QVBoxLayout(self.c_tete)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.l_titre = texte("", 17, B)
        self.l_etat = texte("", 12.5, role="discret")
        self.b_navig = BoutonRond("lien", 36, "Ouvrir le cloud dans le navigateur")
        self.b_navig.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.adresse())))
        self.b_mdp = BoutonRond("cle", 36, "Changer le mot de passe d'application")
        self.b_mdp.clicked.connect(self._changer_mdp)
        bloc = QVBoxLayout()
        bloc.setSpacing(2)
        bloc.addWidget(self.l_titre)
        bloc.addWidget(self.l_etat)
        h = QHBoxLayout()
        h.setSpacing(12)
        h.addWidget(Icone("cloud", 44))
        h.addLayout(bloc, 1)
        h.addWidget(self.b_navig)
        h.addWidget(self.b_mdp)
        v.addLayout(h)
        self.colonne.addWidget(self.c_tete)

        # -- connexion (sans mot de passe)
        self.c_cnx = Verre(padding=(26, 20, 26, 20), survol=False)
        vc = QVBoxLayout(self.c_cnx)
        vc.setContentsMargins(0, 0, 0, 0)
        vc.setSpacing(10)
        vc.addWidget(etiquette("Connexion au cloud"))
        vc.addWidget(texte("Crée un mot de passe d'application dans le cloud : en haut à droite, ton avatar → "
                           "Paramètres personnels → Sécurité → « Créer un nouveau mot de passe d'application » "
                           "(nom : Monitoring). Colle-le ici : il est gardé par Windows, jamais dans un fichier.",
                           13.5, role="discret", retour=True))
        self.e_util = QLineEdit(self.conf.get("utilisateur_cloud", "louis"))
        self.e_util.setPlaceholderText("Utilisateur du cloud")
        self.e_util.setFont(theme.police(13.5))
        self.e_mdp = QLineEdit()
        self.e_mdp.setEchoMode(QLineEdit.EchoMode.Password)
        self.e_mdp.setPlaceholderText("Mot de passe d'application")
        self.e_mdp.setFont(theme.police(13.5))
        self.e_mdp.returnPressed.connect(self._se_connecter)
        self.b_cnx = Bouton("Se connecter", "principal")
        self.b_cnx.clicked.connect(self._se_connecter)
        self.l_cnx = texte("", 13, retour=True)
        hc = QHBoxLayout()
        hc.setSpacing(10)
        hc.addWidget(self.e_util, 1)
        hc.addWidget(self.e_mdp, 2)
        hc.addWidget(self.b_cnx)
        vc.addLayout(hc)
        vc.addWidget(self.l_cnx)
        self.colonne.addWidget(self.c_cnx)
        for w in (self.c_tete, self.c_cnx):
            w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

        # -- explorateur
        self.c_fichiers = Verre(padding=(20, 14, 16, 14), survol=False)
        self.c_fichiers.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        vf = QVBoxLayout(self.c_fichiers)
        vf.setContentsMargins(0, 0, 0, 0)
        vf.setSpacing(10)
        self.b_haut = BoutonRond("retour", 34, "Dossier parent")
        self.b_haut.clicked.connect(self._parent)
        self.l_chemin = texte("", 14, DB)
        self.b_lire = BoutonRond("rafraichir", 34, "Relire le dossier")
        self.b_lire.clicked.connect(self.charger)
        vf.addLayout(ligne(self.b_haut, Icone("dossier", 18, nue=True), self.l_chemin, None, self.b_lire, espace=8))
        self.b_envoyer = Bouton("Envoyer", "principal", "haut", petit=True)
        self.b_envoyer.setToolTip("Envoyer des fichiers de ce PC dans ce dossier du cloud")
        self.b_envoyer.clicked.connect(self._choisir_envoi)
        self.b_dossier = Bouton("Nouveau dossier", "normal", "dossier_plus", petit=True)
        self.b_dossier.clicked.connect(self._nouveau_dossier)
        self.b_telecharger = Bouton("Télécharger", "normal", "bas", petit=True)
        self.b_telecharger.clicked.connect(self._telecharger_selection)
        self.b_apercu = Bouton("Aperçu", "normal", "oeil", petit=True)      # J8 : images et PDF
        self.b_apercu.setToolTip("Voir l'image ou le PDF sans le télécharger (double-clic aussi)")
        self.b_apercu.clicked.connect(self._apercu_selection)
        self.b_ouvrir_dl = BoutonRond("dossier", 34, "Ouvrir le dossier des téléchargements (Téléchargements\\Monitoring)")
        self.b_ouvrir_dl.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(dossier_telechargements()))))
        vf.addLayout(ligne(self.b_envoyer, self.b_dossier, self.b_telecharger, self.b_apercu, None, self.b_ouvrir_dl,
                           espace=8))
        self.liste = ListeFichiers()
        self.liste.fournisseur = self._telecharger_pour_glisser
        self.liste.deposes.connect(self.envoyer)
        self.liste.itemDoubleClicked.connect(self._double_clic)
        self.liste.itemSelectionChanged.connect(self._selection)
        vf.addWidget(self.liste, 1)
        self.l_aide = texte("Glisse des fichiers de l'Explorateur dans la liste pour les envoyer ; glisse un fichier "
                            "de la liste vers le bureau pour le récupérer.", 12, role="tres_discret", retour=True)
        vf.addWidget(self.l_aide)
        self.colonne.addWidget(self.c_fichiers, 1)

        # -- transferts
        self.c_trans = Verre(padding=(22, 14, 22, 14), survol=False)
        self.v_trans = QVBoxLayout(self.c_trans)
        self.v_trans.setContentsMargins(0, 0, 0, 0)
        self.v_trans.setSpacing(8)
        self.v_trans.addWidget(etiquette("Transferts"))
        self.c_trans.hide()
        self.colonne.addWidget(self.c_trans)
        self.colonne.addStretch(0)
        self._preparer()

    # ------------------------------------------------------------------ état
    def adresse(self):
        return (self.conf.get("cloud") or config.DEFAUTS["cloud"]).rstrip("/")

    def utilisateur(self):
        return (self.conf.get("utilisateur_cloud") or "louis").strip()

    def _preparer(self):
        self.l_titre.setText(f"Nextcloud · {self.utilisateur()}")
        mdp = cc.lire_mot_de_passe(self.utilisateur())
        if mdp:
            self.client = cc.Cloud(self.adresse(), self.utilisateur(), mdp)
            self._mode(True)
            self.charger()
        else:
            self.client = None
            self._mode(False)
            self.l_etat.setText(f"{self.adresse()} · pas encore connecté")

    def _mode(self, connecte):
        self.c_cnx.setVisible(not connecte)
        self.c_fichiers.setVisible(connecte)
        self.b_mdp.setVisible(connecte)
        self._selection()

    def maj(self, etat):          # l'état du relais n'est pas utile ici
        self.etat = etat

    def cartes(self):
        return [w for w in (self.c_tete, self.c_cnx, self.c_fichiers, self.c_trans) if w.isVisible()]

    # ------------------------------------------------------------------ connexion
    def _se_connecter(self):
        util, mdp = self.e_util.text().strip(), self.e_mdp.text().strip()
        if not util or not mdp:
            self.l_cnx.setText("Utilisateur et mot de passe d'application nécessaires.")
            definir_ton(self.l_cnx, "panne")
            return
        self.b_cnx.setEnabled(False)
        self.l_cnx.setText("Test de la connexion…")
        definir_ton(self.l_cnx, "info")
        adresse = self.adresse()

        def travail():
            try:
                cc.Cloud(adresse, util, mdp).tester()
            except cc.ErreurCloud as e:
                self._connexion.emit(False, str(e), False)
                return
            except Exception as e:   # noqa: BLE001
                self._connexion.emit(False, f"Erreur inattendue : {type(e).__name__}", False)
                return
            durable = cc.garder_mot_de_passe(util, mdp)
            self._connexion.emit(True, util, durable)
        threading.Thread(target=travail, daemon=True).start()

    def _connexion_finie(self, ok, message, durable):
        self.b_cnx.setEnabled(True)
        if not ok:
            self.l_cnx.setText(message)
            definir_ton(self.l_cnx, "panne")
            return
        self.e_mdp.clear()
        self.conf["utilisateur_cloud"] = message
        try:
            config.ecrire(self.conf)
        except OSError:
            pass
        self._preparer()
        if not durable:
            self.l_etat.setText(self.l_etat.text() + " · mot de passe gardé pour cette session seulement")

    def _changer_mdp(self):
        cc.oublier_mot_de_passe(self.utilisateur())
        self.l_cnx.setText("Mot de passe oublié : colle le nouveau mot de passe d'application.")
        definir_ton(self.l_cnx, "info")
        self._preparer()

    # ------------------------------------------------------------------ dossier
    def charger(self):
        if self.client is None or self._occupe:
            return
        self._occupe = True
        self.l_etat.setText(f"{self.adresse()} · lecture de /{self.chemin}…")
        chemin, client = self.chemin, self.client

        def travail():
            try:
                self._liste.emit(client.lister(chemin), chemin, "")
            except cc.ErreurCloud as e:
                self._liste.emit(None, chemin, str(e) + ("|401" if e.code == 401 else ""))
            except Exception as e:   # noqa: BLE001
                self._liste.emit(None, chemin, f"Erreur inattendue : {type(e).__name__}")
        threading.Thread(target=travail, daemon=True).start()

    def _afficher_liste(self, elements, chemin, erreur):
        self._occupe = False
        if erreur:
            if erreur.endswith("|401"):
                cc.oublier_mot_de_passe(self.utilisateur())
                self._preparer()
                self.l_cnx.setText(erreur[:-4] + " : colle un nouveau mot de passe d'application.")
                definir_ton(self.l_cnx, "panne")
                return
            self.l_etat.setText(f"{self.adresse()} · {erreur}")
            definir_ton(self.l_etat, "panne")
            return
        definir_ton(self.l_etat, None)
        self.chemin = chemin
        self.l_chemin.setText("Mes fichiers" + ("  ›  " + "  ›  ".join(chemin.strip("/").split("/")) if chemin.strip("/") else ""))
        self.b_haut.setEnabled(bool(chemin.strip("/")))
        t = theme.courant()
        self.liste.clear()
        self._elements = list(elements)
        for e in elements:
            date = e.modifie.strftime("%d/%m/%Y %H:%M") if e.modifie else ""
            detail = "dossier" if e.dossier else taille_lisible(e.taille)
            it = QListWidgetItem(f"{e.nom}\n{detail}{'  ·  ' + date if date else ''}")
            from PySide6.QtGui import QIcon
            it.setIcon(QIcon(icones.pixmap("dossier" if e.dossier else "fichier", t["bleu"] if e.dossier else t["discret"], 22)))
            it.setData(ROLE_ELEMENT, e)
            it.setFont(theme.police(13))
            it.setSizeHint(QSize(0, 48))
            self.liste.addItem(it)
        nb_d = sum(e.dossier for e in elements)
        self.l_etat.setText(f"{self.adresse()} · {nb_d} dossier(s), {len(elements) - nb_d} fichier(s)")
        if not elements:
            self.l_etat.setText(f"{self.adresse()} · dossier vide : glisse des fichiers ici pour les envoyer")
        self._selection()

    def _double_clic(self, it):
        e = it.data(ROLE_ELEMENT)
        if e is None:
            return
        if e.dossier:
            self.chemin = e.chemin
            self.charger()
        elif apercu.genre(e):
            apercu.ouvrir(self, e)                    # J8 : image ou PDF : aperçu dans l'appli
        else:
            self._telecharger([e], ouvrir=True)

    def _parent(self):
        parts = self.chemin.strip("/").split("/")
        self.chemin = "/".join(parts[:-1]) + ("/" if len(parts) > 1 else "")
        self.charger()

    def _selection(self):
        fichiers = [it.data(ROLE_ELEMENT) for it in self.liste.selectedItems()]
        self.b_telecharger.setEnabled(any(e is not None and not e.dossier for e in fichiers))
        self.b_apercu.setEnabled(any(apercu.genre(e) for e in fichiers))

    def _apercu_selection(self):
        fichiers = [it.data(ROLE_ELEMENT) for it in self.liste.selectedItems()]
        e = next((x for x in fichiers if apercu.genre(x)), None)
        if e is not None:
            apercu.ouvrir(self, e)

    def _nouveau_dossier(self):
        nom, ok = QInputDialog.getText(self, "Nouveau dossier", "Nom du dossier :")
        nom = (nom or "").strip().strip("/")
        if not ok or not nom:
            return
        if "/" in nom or "\\" in nom:
            self.l_etat.setText("Nom de dossier sans / ni \\")
            return
        client, cible = self.client, self.chemin + nom

        def travail():
            try:
                client.creer_dossier(cible)
                self._liste.emit(client.lister(self.chemin), self.chemin, "")
            except cc.ErreurCloud as e:
                self._liste.emit(None, self.chemin, str(e))
        threading.Thread(target=travail, daemon=True).start()

    # ------------------------------------------------------------------ transferts
    def _nouveau_transfert(self, nom, sens):
        t = Transfert(nom, sens)
        self.v_trans.insertWidget(1, t)
        while self.v_trans.count() > 9:             # 8 derniers transferts
            w = self.v_trans.takeAt(self.v_trans.count() - 1).widget()
            if w:
                w.deleteLater()
        self.c_trans.show()
        return t

    def _telecharger_selection(self):
        elements = [it.data(ROLE_ELEMENT) for it in self.liste.selectedItems()]
        self._telecharger([e for e in elements if e is not None and not e.dossier], ouvrir=False)

    def _telecharger(self, elements, ouvrir=False):
        dossier = dossier_telechargements()
        for e in elements:
            t = self._nouveau_transfert(e.nom, "bas")
            dest = str(dossier / e.nom)
            client = self.client

            def travail(e=e, t=t, dest=dest):
                try:
                    client.telecharger(e.chemin, dest, progression=lambda f, n: self._progres.emit(t, f, n))
                    self._fin.emit(t, True, "téléchargé", dest if ouvrir else str(dossier))
                except cc.ErreurCloud as x:
                    self._fin.emit(t, False, str(x), "")
                except OSError as x:
                    self._fin.emit(t, False, f"écriture impossible : {x.strerror}", "")
            threading.Thread(target=travail, daemon=True).start()

    def _telecharger_pour_glisser(self, elements):
        """Glisser vers l'Explorateur : télécharge d'abord dans un dossier temporaire (petits fichiers)."""
        trop = [e for e in elements if (e.taille or 0) > DRAG_SYNCHRONE_MAX]
        if trop:
            self.l_etat.setText("Trop gros pour le glisser : utilise « Télécharger ».")
            return []
        dossier = Path(tempfile.mkdtemp(prefix="monitoring_"))
        chemins = []
        for e in elements:
            t = self._nouveau_transfert(e.nom, "bas")
            dest = str(dossier / e.nom)
            try:
                self.client.telecharger(e.chemin, dest, progression=lambda f, n, t=t: t.progres(f, n))
                t.fini(True, "prêt à déposer")
                chemins.append(dest)
            except cc.ErreurCloud as x:
                t.fini(False, str(x))
        return chemins

    def _choisir_envoi(self):
        chemins, _ = QFileDialog.getOpenFileNames(self, "Fichiers à envoyer dans le cloud")
        if chemins:
            self.envoyer(chemins)

    def envoyer(self, chemins):
        if self.client is None:
            return
        for c in chemins:
            nom = os.path.basename(c)
            t = self._nouveau_transfert(nom, "haut")
            client, cible = self.client, self.chemin + nom

            def travail(c=c, t=t, cible=cible):
                try:
                    client.envoyer(c, cible, progression=lambda f, n: self._progres.emit(t, f, n))
                    self._fin.emit(t, True, "envoyé", "")
                except cc.ErreurCloud as x:
                    self._fin.emit(t, False, str(x), "")
                except OSError as x:
                    self._fin.emit(t, False, f"lecture impossible : {x.strerror}", "")
            threading.Thread(target=travail, daemon=True).start()

    def _transfert_fini(self, t, ok, message, ouvrir):
        t.fini(ok, message)
        if ok and message == "envoyé":
            self.charger()
        if ok and ouvrir:
            QDesktopServices.openUrl(QUrl.fromLocalFile(ouvrir))
