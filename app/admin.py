"""Page Admin (J8) : terminal ssh intégré vers le serveur + coffre local des jetons.

Demande de Louis (03/12/2026) : « je veux un onglet admin avec un terminal sur le serv ssh et un endroit où j'ai tous
les tokens de chaque site si nécessaire ».

- Terminal : terminal_ssh.Terminal (paramiko + pyte) vers louis@100.64.0.10 ; Connecter / Déconnecter, « Ouvrir
  dans Windows Terminal » (wt ssh …, sinon cmd /k ssh …), empreinte du serveur au premier contact, mot de passe
  demandé seulement sans clé ssh utilisable (retenu par Windows si « Retenir » est coché).
- Coffre : coffre.Coffre (valeurs SEULEMENT dans keyring « Monitoring-coffre », libellés dans config.json) ; valeurs
  masquées, œil = affichée 10 s, copier = presse-papiers vidé après 30 s s'il contient encore la valeur, ajouter /
  renommer / supprimer (avec confirmation). Rien ne vient du serveur ni du relais.
"""
import os
import shutil
import subprocess

from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (QGraphicsOpacityEffect, QHBoxLayout, QLineEdit, QSizePolicy, QVBoxLayout,
                               QWidget)

from . import coffre as cf, config, terminal_ssh as ts, theme
from .pages import Icone, Page, Separateur, ligne
from .widgets import Bouton, BoutonRond, Interrupteur, Segments, Verre, definir_ton, etiquette, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
AFFICHAGE_MS = 10_000            # valeur affichée 10 s
PRESSE_PAPIERS_MS = 30_000       # presse-papiers vidé après 30 s


def commande_windows_terminal(cible, wt=None):
    """Commande qui ouvre ssh dans Windows Terminal (wt), sinon dans une console cmd."""
    wt = wt if wt is not None else shutil.which("wt")
    if wt:
        return [wt, "ssh", cible]
    return ["cmd", "/k", "ssh", cible]


def ouvrir_windows_terminal(cible):
    """(ok, message). Sous Windows seulement : nouvelle fenêtre, indépendante de l'appli."""
    if os.name != "nt":
        return False, "Seulement sous Windows."
    cmd = commande_windows_terminal(cible)
    try:
        subprocess.Popen(cmd, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0), close_fds=True)
    except OSError as e:
        return False, f"Ouverture impossible ({e.strerror or e})."
    return True, ("Windows Terminal ouvert." if os.path.basename(cmd[0]).lower().startswith("wt")
                  else "Console ouverte (Windows Terminal absent).")


def focus_dans(w):
    """Le focus (même fenêtre inactive) est-il dans w ? Avant de cacher w : sinon Qt passe le focus au widget suivant
    « comme par Tab » et l'anneau bleu (AnneauFocus) s'allume ailleurs."""
    fw = w.window().focusWidget()
    return fw is not None and (fw is w or w.isAncestorOf(fw))


def mime_secret(valeur):
    """Texte à copier, marqué « hors historique » pour Windows (Win+V et synchronisation du presse-papiers)."""
    m = QMimeData()
    m.setText(valeur)
    zero = b"\x00\x00\x00\x00"
    m.setData('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"', zero)
    m.setData('application/x-qt-windows-mime;value="CanIncludeInClipboardHistory"', zero)
    m.setData('application/x-qt-windows-mime;value="CanUploadToCloudClipboard"', zero)
    return m


class _Copie(QObject):
    """1.7 : un secret à la fois dans le presse-papiers, vidé après un délai OU quand l'appli quitte (« Quitter »,
    « Mettre à jour ») ; une nouvelle copie relance le délai. Ce que Louis a copié entre-temps n'est jamais effacé."""

    def __init__(self):
        super().__init__(QCoreApplication.instance())
        self.valeur = self.apres = None
        self.t = QTimer(self)
        self.t.setSingleShot(True)
        self.t.timeout.connect(self.effacer)
        QCoreApplication.instance().aboutToQuit.connect(self.effacer)

    def copier(self, valeur, ms, apres=None):
        QGuiApplication.clipboard().setMimeData(mime_secret(valeur))
        self.valeur, self.apres = valeur, apres
        self.t.start(ms)

    def effacer(self):
        self.t.stop()
        v, apres, self.valeur, self.apres = self.valeur, self.apres, None, None
        presse = QGuiApplication.clipboard()
        vide = v is not None and presse.text() == v
        if vide:
            presse.clear()
        if v is not None and apres is not None:
            apres(vide)


_copie = None


def copier_secret(valeur, ms, apres=None):
    global _copie
    if _copie is None:
        _copie = _Copie()
    _copie.copier(valeur, ms, apres)


# ---------------------------------------------------------------------------------------------- coffre
class RondSobre(BoutonRond):
    """BoutonRond qui s'efface quand il est désactivé (rien à afficher / copier) : BoutonRond ne change pas d'aspect."""

    def changeEvent(self, e):
        if e.type() == QEvent.Type.EnabledChange:
            if self.isEnabled():
                self.setGraphicsEffect(None)
            else:
                eff = QGraphicsOpacityEffect(self)
                eff.setOpacity(.35)
                self.setGraphicsEffect(eff)
        super().changeEvent(e)


class LigneJeton(QWidget):
    """Une entrée du coffre : libellé, valeur masquée, œil, copier, coller une valeur, renommer, supprimer."""
    change = Signal()                 # liste à reconstruire (renommée, supprimée)
    message = Signal(str, str)        # (texte, ton)

    def __init__(self, coffre, ident, parent=None):
        super().__init__(parent)
        self.coffre, self.ident = coffre, ident
        self.affichee = False
        self._t_masque = QTimer(self)
        self._t_masque.setSingleShot(True)
        self._t_masque.timeout.connect(self.masquer)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 6)
        v.setSpacing(8)

        # -- ligne normale
        self.ic = Icone("cle", 36)
        self.l_lib = texte(coffre.libelle(ident) or "", 14, DB)
        self.l_val = texte("", 13, role="discret")
        self.l_val.setFont(theme.police_mono(13))
        bloc = QVBoxLayout()
        bloc.setSpacing(1)
        bloc.addWidget(self.l_lib)
        bloc.addWidget(self.l_val)
        self.b_oeil = RondSobre("oeil", 34, "Afficher la valeur 10 s")
        self.b_oeil.clicked.connect(self.basculer_affichage)
        self.b_copier = RondSobre("copier", 34, "Copier (presse-papiers vidé après 30 s)")
        self.b_copier.clicked.connect(self.copier)
        self.b_valeur = Bouton("Coller une valeur", "normal", "plus", petit=True)
        self.b_valeur.setFixedWidth(self.b_valeur.sizeHint().width())   # « Remplacer » : les boutons ne bougent pas
        self.b_valeur.clicked.connect(lambda: self._mode("valeur"))
        self.b_renommer = BoutonRond("crayon", 34, "Renommer")
        self.b_renommer.clicked.connect(lambda: self._mode("renommer"))
        self.b_suppr = BoutonRond("poubelle", 34, "Supprimer (demande confirmation)")
        self.b_suppr.clicked.connect(lambda: self._mode("supprimer"))
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(self.ic)
        h.addLayout(bloc, 1)
        for w in (self.b_oeil, self.b_copier, self.b_valeur, self.b_renommer, self.b_suppr):
            h.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addLayout(h)

        # -- édition (coller une valeur / renommer / confirmer la suppression)
        self.edition = QWidget()
        he = QHBoxLayout(self.edition)
        he.setContentsMargins(46, 0, 0, 0)
        he.setSpacing(8)
        self.l_question = texte("", 13, retour=True)
        self.champ = QLineEdit()
        self.champ.setFont(theme.police(13.5))
        self.champ.returnPressed.connect(self.valider)
        self.b_ok = Bouton("Garder", "principal", petit=True)
        self.b_ok.clicked.connect(self.valider)
        self.b_annuler = Bouton("Annuler", "fantome", petit=True)
        self.b_annuler.clicked.connect(lambda: self._mode(None))
        he.addWidget(self.l_question, 1)
        he.addWidget(self.champ, 2)
        he.addWidget(self.b_ok)
        he.addWidget(self.b_annuler)
        v.addWidget(self.edition)
        self.mode = None
        self._mode(None)

    # ---------------------------------------------------------------- affichage
    def rafraichir(self):
        self.l_lib.setText(self.coffre.libelle(self.ident) or "")
        a = self.coffre.a_valeur(self.ident)
        self.b_oeil.setEnabled(a)
        self.b_copier.setEnabled(a)
        self.b_valeur.setText("Remplacer" if a else "Coller une valeur")
        self.ic.set(ton="ok" if a else "eteint")
        if self.affichee and a:
            self.l_val.setText(self.coffre.lire_valeur(self.ident) or "")
            definir_ton(self.l_val, "info")
        elif a:
            self.l_val.setText(cf.masque("x"))
            definir_ton(self.l_val, None)
        else:
            self.l_val.setText("vide · colle la valeur depuis l'outil du site")
            definir_ton(self.l_val, "eteint")
        self.b_oeil.icone = "oeil_barre" if self.affichee else "oeil"
        self.b_oeil.setToolTip("Masquer" if self.affichee else "Afficher la valeur 10 s")
        self.b_oeil.update()

    def _mode(self, mode):
        self.mode = mode
        if mode is None and focus_dans(self.edition):
            # sinon Qt passe le focus au widget suivant « comme par Tab » (anneau bleu sur la barre latérale)
            self.b_valeur.setFocus(Qt.FocusReason.OtherFocusReason)
        self.edition.setVisible(mode is not None)
        if mode is None:
            self.champ.clear()
            self.rafraichir()
            return
        lib = self.coffre.libelle(self.ident) or ""
        self.champ.setVisible(mode != "supprimer")
        if mode == "valeur":
            self.l_question.setText("Valeur :")
            self.champ.setEchoMode(QLineEdit.EchoMode.Password)
            self.champ.clear()
            self.champ.setPlaceholderText("Colle la valeur ici (Ctrl+V) : gardée par Windows")
            self.b_ok.setText("Garder")
            self.b_ok.genre = "principal"
        elif mode == "renommer":
            self.l_question.setText("Nouveau nom :")
            self.champ.setEchoMode(QLineEdit.EchoMode.Normal)
            self.champ.setText(lib)
            self.champ.setPlaceholderText("Libellé")
            self.b_ok.setText("Renommer")
            self.b_ok.genre = "principal"
        else:
            self.l_question.setText(f"Supprimer « {lib} » et sa valeur gardée par Windows ?")
            self.b_ok.setText("Supprimer")
            self.b_ok.genre = "danger"
        self.b_ok.updateGeometry()
        self.b_ok.update()
        if mode != "supprimer":
            self.champ.setFocus()

    def valider(self):
        try:
            if self.mode == "valeur":
                durable = self.coffre.definir_valeur(self.ident, self.champ.text())
                self.champ.clear()
                self.message.emit("Valeur gardée par Windows (Gestionnaire d'identification)." if durable else
                                  "Gestionnaire d'identification indisponible : valeur gardée pour cette session "
                                  "seulement.", "ok" if durable else "attention")
            elif self.mode == "renommer":
                self.coffre.renommer(self.ident, self.champ.text())
                self.message.emit("Renommé.", "ok")
            elif self.mode == "supprimer":
                lib = self.coffre.libelle(self.ident)
                self.coffre.supprimer(self.ident)
                self.message.emit(f"« {lib} » supprimé.", "ok")
                self.change.emit()
                return
        except cf.ErreurCoffre as e:
            self.message.emit(str(e), "panne")
            return
        self._mode(None)

    def basculer_affichage(self):
        if self.affichee:
            self.masquer()
            return
        self.affichee = True
        self._t_masque.start(AFFICHAGE_MS)
        self.rafraichir()

    def masquer(self):
        self._t_masque.stop()
        self.affichee = False
        self.rafraichir()

    def copier(self):
        valeur = self.coffre.lire_valeur(self.ident)
        if not valeur:
            return
        copier_secret(valeur, PRESSE_PAPIERS_MS)
        self.message.emit(f"« {self.coffre.libelle(self.ident)} » copié : presse-papiers vidé dans "
                          f"{PRESSE_PAPIERS_MS // 1000} s.", "info")

    def hideEvent(self, e):
        if self.affichee:                       # page quittée : la valeur ne reste pas affichée
            self.masquer()
        if self.mode == "valeur":               # ni une valeur à moitié collée dans le champ
            self._mode(None)
        super().hideEvent(e)


class CarteCoffre(Verre):
    def __init__(self, coffre, parent=None):
        super().__init__(parent, padding=(24, 18, 22, 16), survol=False)
        self.coffre = coffre
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.addWidget(etiquette("Coffre des jetons"))
        v.addWidget(texte("Tu colles toi-même chaque valeur (depuis l'outil du site ou ta note) : elle est gardée par "
                          "le Gestionnaire d'identification de Windows de CE PC, jamais dans un fichier, jamais "
                          "envoyée au serveur. Rien n'est lu sur le serveur.", 13, role="discret", retour=True))
        self.v_lignes = QVBoxLayout()
        self.v_lignes.setSpacing(0)
        v.addLayout(self.v_lignes)
        v.addWidget(Separateur())
        self.e_nouveau = QLineEdit()
        self.e_nouveau.setPlaceholderText("Nouvelle entrée (ex. Jeton Orbit, clé d'API…)")
        self.e_nouveau.setFont(theme.police(13.5))
        self.e_nouveau.returnPressed.connect(self.ajouter)
        self.b_ajouter = Bouton("Ajouter", "normal", "plus", petit=True)
        self.b_ajouter.clicked.connect(self.ajouter)
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(self.e_nouveau, 1)
        h.addWidget(self.b_ajouter)
        v.addLayout(h)
        self.l_msg = texte("", 12.5, retour=True)
        v.addWidget(self.l_msg)
        self.lignes = {}
        self._construit = False             # lignes faites à la première ouverture : aucun appel au Gestionnaire
        if not coffre.durable:              # d'identification au démarrage de l'appli
            self.dire("Gestionnaire d'identification indisponible sur ce système : les valeurs ne seront gardées "
                      "que pendant cette session.", "attention")

    def showEvent(self, e):
        if not self._construit:
            self.reconstruire()
        super().showEvent(e)

    def reconstruire(self):
        self._construit = True
        if any(focus_dans(l) for l in self.lignes.values()):
            self.e_nouveau.setFocus(Qt.FocusReason.OtherFocusReason)
        while self.v_lignes.count():
            w = self.v_lignes.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.lignes = {}
        for e in self.coffre.entrees():
            lj = LigneJeton(self.coffre, e["id"])
            lj.change.connect(lambda: QTimer.singleShot(0, self.reconstruire))
            lj.message.connect(self.dire)
            self.lignes[e["id"]] = lj
            self.v_lignes.addWidget(lj)

    def ajouter(self):
        try:
            ident = self.coffre.ajouter(self.e_nouveau.text())
        except cf.ErreurCoffre as e:
            self.dire(str(e), "panne")
            return
        self.e_nouveau.clear()
        self.reconstruire()
        self.lignes[ident]._mode("valeur")
        self.dire("Entrée ajoutée : colle sa valeur.", "info")

    def dire(self, message, ton=None):
        self.l_msg.setText(message)
        definir_ton(self.l_msg, ton)


# ---------------------------------------------------------------------------------------------- terminal
class CarteTerminal(Verre):
    def __init__(self, session, parent=None):
        super().__init__(parent, padding=(22, 16, 22, 16), survol=False)   # pas de reflet pendant la frappe
        self.session = session
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        cible = f"{session.utilisateur}@{session.hote}"
        self.ic = Icone("terminal", 42)
        self.l_titre = texte(cible, 17, B)
        self.l_titre.setToolTip(f"Terminal ssh vers {cible}")
        self.l_etat = texte("Pas connecté", 12.5, role="discret")
        bloc = QVBoxLayout()
        bloc.setSpacing(2)
        bloc.addWidget(self.l_titre)
        bloc.addWidget(self.l_etat)
        self.b_cnx = Bouton("Connecter", "principal", "play", petit=True)
        self.b_cnx.clicked.connect(lambda: self.session.connecter())
        self.b_decnx = Bouton("Déconnecter", "normal", "power", petit=True)
        self.b_decnx.clicked.connect(self.session.deconnecter)
        self.b_wt = Bouton("Ouvrir dans Windows Terminal", "fantome", "fleche", petit=True)
        self.b_wt.setToolTip(f"Ouvrir ssh {cible} dans Windows Terminal (sinon dans une console)")
        self.b_wt.clicked.connect(self._windows_terminal)
        h = QHBoxLayout()
        h.setSpacing(12)
        h.addWidget(self.ic)
        h.addLayout(bloc, 1)
        for w in (self.b_cnx, self.b_decnx):
            h.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addLayout(h)

        # -- premier contact : empreinte à confirmer
        self.p_hote = QWidget()
        vh = QVBoxLayout(self.p_hote)
        vh.setContentsMargins(0, 0, 0, 0)
        vh.setSpacing(6)
        self.l_hote = texte("", 13, retour=True)
        self.l_empreinte = texte("", 13)
        self.l_empreinte.setFont(theme.police_mono(13))
        self.l_empreinte.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.b_confiance = Bouton("Faire confiance et continuer", "principal", "check", petit=True)
        self.b_confiance.clicked.connect(lambda: self._repondre_hote(True))
        self.b_refus = Bouton("Annuler", "fantome", petit=True)
        self.b_refus.clicked.connect(lambda: self._repondre_hote(False))
        vh.addWidget(self.l_hote)
        vh.addWidget(self.l_empreinte)
        vh.addLayout(ligne(self.b_confiance, self.b_refus, None, espace=8))
        v.addWidget(self.p_hote)

        # -- mot de passe (sans clé ssh utilisable)
        self.p_mdp = QWidget()
        vm = QVBoxLayout(self.p_mdp)
        vm.setContentsMargins(0, 0, 0, 0)
        vm.setSpacing(8)
        self.l_mdp = texte("", 13, retour=True)
        self.e_mdp = QLineEdit()
        self.e_mdp.setEchoMode(QLineEdit.EchoMode.Password)
        self.e_mdp.setPlaceholderText(f"Mot de passe de {session.utilisateur} sur le serveur")
        self.e_mdp.setFont(theme.police(13.5))
        self.e_mdp.returnPressed.connect(self._donner_mdp)
        self.i_retenir = Interrupteur("Retenir (Windows)")
        self.i_retenir.setToolTip("Gardé par le Gestionnaire d'identification de Windows (service Monitoring-ssh)")
        self.b_mdp = Bouton("Se connecter", "principal", petit=True)
        self.b_mdp.clicked.connect(self._donner_mdp)
        self.b_mdp_annuler = Bouton("Annuler", "fantome", petit=True)
        self.b_mdp_annuler.clicked.connect(lambda: self._montrer(None))
        hm = QHBoxLayout()
        hm.setSpacing(10)
        hm.addWidget(self.e_mdp, 1)
        hm.addWidget(self.i_retenir)
        hm.addWidget(self.b_mdp)
        hm.addWidget(self.b_mdp_annuler)
        vm.addWidget(self.l_mdp)
        vm.addLayout(hm)
        v.addWidget(self.p_mdp)

        self.terminal = ts.Terminal(session)
        v.addWidget(self.terminal, 1)
        self.l_aide = texte("Clic droit : copier / coller · Ctrl+Maj+C copie, Ctrl+V colle · molette ou Maj+Page haut :"
                            " historique · double-clic : sélectionne un mot", 12, role="tres_discret", retour=True)
        hb = QHBoxLayout()
        hb.setSpacing(12)
        hb.addWidget(self.l_aide, 1)
        hb.addWidget(self.b_wt, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addLayout(hb)

        session.etat.connect(self._etat)
        if hasattr(session, "validation"):
            session.validation.connect(self._validation)          # 07/12 : Tailscale SSH en mode « check »
        session.hote_inconnu.connect(self._hote_inconnu)
        session.besoin_mdp.connect(self._besoin_mdp)
        self._montrer(None)
        self._boutons()

    def _montrer(self, panneau):
        if (panneau != "hote" and focus_dans(self.p_hote)) or (panneau != "mdp" and focus_dans(self.p_mdp)):
            self.terminal.setFocus(Qt.FocusReason.OtherFocusReason)
        self.p_hote.setVisible(panneau == "hote")
        self.p_mdp.setVisible(panneau == "mdp")
        if panneau != "mdp":
            self.e_mdp.clear()

    def _boutons(self):
        s = self.session
        if self.b_cnx.hasFocus() and (s.connecte or s.occupe):
            # le bouton va être grisé : sans cela Qt passe le focus au suivant « comme par Tab » (anneau bleu)
            self.terminal.setFocus(Qt.FocusReason.OtherFocusReason)
        self.b_cnx.setEnabled(not s.connecte and not s.occupe)
        if self.b_decnx.hasFocus() and not (s.connecte or s.occupe):
            self.b_cnx.setFocus(Qt.FocusReason.OtherFocusReason)
        self.b_decnx.setEnabled(s.connecte or s.occupe)

    def _etat(self, genre, message):
        self.l_etat.setText(message)
        definir_ton(self.l_etat, {"connecte": "ok", "erreur": "panne", "connexion": "info",
                                  "attente": "attention"}.get(genre))
        self.ic.set(ton={"connecte": "ok", "erreur": "panne"}.get(genre))
        if genre in ("connecte", "connexion", "erreur"):
            self._montrer(None)
        if genre == "connecte":
            self.terminal.setFocus()
            if self.terminal.hasFocus():
                self.terminal._t_clignote.start()
        self._boutons()
        self.terminal.update()

    def _validation(self, lien):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        self.l_etat.setTextFormat(Qt.TextFormat.RichText)
        self.l_etat.setOpenExternalLinks(True)
        self.l_etat.setText(f'Tailscale demande une validation : <a href="{lien}">ouvrir le lien</a> (ouvert dans le '
                            "navigateur) ; la connexion continue toute seule ensuite.")
        QDesktopServices.openUrl(QUrl(lien))

    def _hote_inconnu(self, type_cle, emp):
        self.l_hote.setText(f"Premier contact avec {self.session.hote} : vérifie que l'empreinte de sa clé "
                            f"({type_cle}) est bien celle du serveur (sur le serveur : ssh-keygen -lf "
                            f"/etc/ssh/ssh_host_{type_cle.replace('ssh-', '')}_key.pub). Elle sera ensuite gardée.")
        self.l_empreinte.setText(emp)
        definir_ton(self.l_hote, "attention")
        self._montrer("hote")
        self._boutons()

    def _repondre_hote(self, oui):
        self._montrer(None)
        self.session.confirmer_hote(oui)

    def _besoin_mdp(self, message):
        self.l_mdp.setText(message or "Mot de passe nécessaire.")
        definir_ton(self.l_mdp, "panne" if "refusé" in message else None)
        self._montrer("mdp")
        self.e_mdp.setFocus()
        self._boutons()

    def _donner_mdp(self):
        mdp = self.e_mdp.text()
        if not mdp:
            return
        retenir = self.i_retenir.isChecked()
        self._montrer(None)
        self.session.connecter(mdp=mdp, retenir=retenir)

    def _windows_terminal(self):
        ok, msg = ouvrir_windows_terminal(f"{self.session.utilisateur}@{self.session.hote}")
        self.l_etat.setText(msg)
        definir_ton(self.l_etat, "ok" if ok else "attention")


# J10 lot K (05/12/2026, Louis : « ce sera l'unique endroit pour y aller ») : le lien vers le tableau de bord des agents
# (ancienne carte CarteTableau du segment « Agents ») est dans l'onglet Monitoring (agents.py), plus ici.


# ---------------------------------------------------------------------------------------------- page
class PageAdmin(Page):
    titre = "Admin"
    sous_titre = "Terminal ssh vers le serveur, coffre des jetons, actions rapides"

    def __init__(self, conf=None, parent=None, session=None, kr_coffre=None):
        super().__init__(parent)
        self.conf = conf if conf is not None else config.lire()
        self.session = session if session is not None else ts.SessionSSH()
        self.coffre = cf.Coffre(self.conf, kr=kr_coffre)

        self.segments = Segments(["Terminal", "Coffre des jetons", "Actions"], largeur=142)   # J10 lot E ; lot K : sans « Agents »
        self.segments.choisi.connect(self.choisir)
        from .widgets import LabelElide
        self.l_ssh = LabelElide("")
        self.l_ssh.setFont(theme.police(12.5))
        self.l_ssh.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.l_ssh.setMinimumWidth(40)
        self.l_ssh.setProperty("role", "discret")
        theme.colorer(self.l_ssh)
        h = ligne(8, self.segments, 8, self.l_ssh, 8, espace=10, marges=(0, 0, 0, 4))
        h.setStretch(h.indexOf(self.l_ssh), 1)
        self.colonne.addLayout(h)
        self.c_terminal = CarteTerminal(self.session)
        self.c_coffre = CarteCoffre(self.coffre)
        self.c_coffre.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.colonne.addWidget(self.c_terminal, 1)
        self.colonne.addWidget(self.c_coffre)
        from .actions_rapides import CarteActionsRapides, CarteProgrammation   # v0.9 (J10 lot E) : segment « Actions »
        self.c_rapides = CarteActionsRapides(self)
        self.c_prog = CarteProgrammation(self)
        for c in (self.c_rapides, self.c_prog):
            c.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            self.colonne.addWidget(c)
        self.espace_bas = QWidget()
        self.espace_bas.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.colonne.addWidget(self.espace_bas, 1)
        self.choisir(0)

    def choisir(self, i):
        i = min(i, 2)                    # J10 lot K : « Actions » est le 3e segment (ancien 4e : choisir(3) reste valable)
        for c, n in ((self.c_terminal, 0), (self.c_coffre, 1), (self.c_rapides, 2), (self.c_prog, 2)):
            if n != i and focus_dans(c):
                self.setFocus(Qt.FocusReason.OtherFocusReason)
        self.c_terminal.setVisible(i == 0)
        self.c_coffre.setVisible(i == 1)
        self.c_rapides.setVisible(i == 2)
        self.c_prog.setVisible(i == 2)
        self.espace_bas.setVisible(i != 0)
        if i == 0:
            self.c_terminal.terminal.setFocus()

    def cartes(self):
        return [w for w in (self.c_terminal, self.c_coffre, self.c_rapides, self.c_prog) if w.isVisible()]

    def maj(self, etat):
        self.etat = etat
        self.c_rapides.maj(etat)          # J10 lot E : résultat des actions rapides envoyées
        ssh = (etat or {}).get("ssh") or {}
        actif = ssh.get("actif")
        if actif:
            self.l_ssh.setText(f"Service ssh du serveur : {actif}" +
                               (f" · {ssh['sessions']} session(s)" if isinstance(ssh.get("sessions"), int) else ""))
            definir_ton(self.l_ssh, "ok" if actif == "active" else "panne")
