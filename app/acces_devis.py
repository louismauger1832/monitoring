"""Accès au site de devis (1.7, demande de Louis du 23/12/2026) : tuile de la page Machine avec l'adresse https du site
et son jeton, à recopier dans l'appli de bureau des devis (« Adresse du site de devis », « Jeton d'accès »).

Le jeton est un secret : lu sur le partage du serveur (déjà réservé aux PC de Louis) seulement au clic sur l'œil ou sur
copier, jamais gardé sur le PC, jamais écrit dans un journal, un message ou une infobulle ; affiché 10 s, presse-papiers
vidé après 30 s et hors historique de Windows (mêmes règles que le coffre de la page Admin).
"""
import threading

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import adresses, theme
from .widgets import LabelElide, Verre, definir_role, definir_ton, texte

DB = QFont.Weight.DemiBold
MASQUE = "•" * 16
TAILLE_MAX = 512
AIDE = "À coller dans l'appli de bureau des devis, rubrique « Accès au serveur »."


def lire_jeton(chemin):
    """Jeton du fichier, ou None (partage injoignable, fichier vide ou anormal). Jamais d'exception ni de détail."""
    try:
        with open(chemin, encoding="utf-8-sig") as f:
            brut = f.read(TAILLE_MAX + 1)
    except (OSError, ValueError):
        return None
    j = brut.strip()
    return j if 8 <= len(j) <= TAILLE_MAX and j.isprintable() and " " not in j else None


class LigneAcces(QWidget):
    """« icône · libellé / valeur ........ boutons »"""

    def __init__(self, icone, libelle, parent=None):
        super().__init__(parent)
        from .pages import Icone
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 6, 0, 6)
        h.setSpacing(10)
        h.addWidget(Icone(icone, 36))
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(texte(libelle, 14, DB))
        self.val = LabelElide("—")
        self.val.setFont(theme.police_mono(13))
        definir_role(self.val, "discret")
        self.val.setMinimumWidth(360)         # place d'un jeton entier : le panneau ne bouge pas quand il s'affiche
        v.addWidget(self.val)
        h.addLayout(v, 1)
        self.h = h

    def bouton(self, icone, aide):
        from .admin import RondSobre
        b = RondSobre(icone, 34, aide)
        b.setAccessibleName(aide)
        self.h.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        return b


class CarteAccesDevis(Verre):
    _lu = Signal(object, str, int)            # (jeton ou None, « afficher » | « copier », numéro de demande)

    def __init__(self, parent=None):
        super().__init__(parent, padding=(24, 18, 24, 14), survol=False)
        from .admin import AFFICHAGE_MS, PRESSE_PAPIERS_MS
        from .depliant import rendre_repliable
        self.affichage_ms, self.presse_ms = AFFICHAGE_MS, PRESSE_PAPIERS_MS
        self.adresse = None
        self.fichier = None                   # essais : chemin imposé ; sinon le partage du serveur réglé sur ce PC
        self._demande = 0
        self.affiche = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.l_adresse = LigneAcces("lien", "Adresse du site de devis")
        self.b_adresse = self.l_adresse.bouton("copier", "Copier l'adresse")
        self.l_jeton = LigneAcces("cle", "Jeton d'accès")
        self.b_oeil = self.l_jeton.bouton("oeil", "Afficher le jeton 10 s")
        self.b_jeton = self.l_jeton.bouton("copier", "Copier le jeton (presse-papiers vidé après 30 s)")
        self._montrer(MASQUE)
        self.info = texte(AIDE, 12.5, role="discret", retour=True)
        for w in (self.l_adresse, self.l_jeton, self.info):
            v.addWidget(w)
        rendre_repliable(self, "Accès devis", "cle").serre = True        # boutons à côté des valeurs, pas de vide
        self.volet.entete.set_resume("adresse du site  ·  jeton d'accès", None, "https")
        self.b_adresse.clicked.connect(self.copier_adresse)
        self.b_oeil.clicked.connect(self.basculer_jeton)
        self.b_jeton.clicked.connect(lambda: self._demander("copier"))
        self._lu.connect(self._recu)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(self.masquer)

    def set(self, sites):
        """`sites` : ceux de /v2/etat ; l'adresse vient de là (aucune adresse dans le code)."""
        a = next((s.get("adresse") for s in sites if s["id"] == "devis"), None)
        self.adresse = a or None
        self.l_adresse.val.setText(a or "inconnue")
        self.b_adresse.setEnabled(bool(a))

    # -- adresse
    def copier_adresse(self):
        if self.adresse:
            QGuiApplication.clipboard().setText(self.adresse)
            self._dire("Adresse copiée.", "ok")

    # -- jeton
    def _demander(self, but):
        self._demande += 1
        n, chemin = self._demande, self.fichier or adresses.jeton_devis()
        self._dire("Lecture sur le serveur…")
        self._occupe(True)
        threading.Thread(target=lambda: self._lu.emit(lire_jeton(chemin), but, n), daemon=True,
                         name="jeton-devis").start()

    def _recu(self, jeton, but, n):
        if n != self._demande:                # panneau refermé ou autre clic depuis : réponse oubliée
            return
        self._occupe(False)
        if jeton is None:
            self._dire("Jeton illisible : le partage du serveur ne répond pas (Tailscale connecté ?).", "panne")
        elif but == "afficher":
            self.affiche = True
            self._montrer(jeton)
            self.b_oeil.icone = "oeil_barre"
            self.b_oeil.update()
            self._t.start(self.affichage_ms)
            self._dire(f"Jeton affiché {self.affichage_ms // 1000} s.")
        else:
            from .admin import copier_secret
            copier_secret(jeton, self.presse_ms, self._vide)
            self._dire(f"Jeton copié : presse-papiers vidé dans {self.presse_ms // 1000} s.", "ok")

    def _montrer(self, t):
        self.l_jeton.val.setText(t)
        self.l_jeton.val.setToolTip("")       # LabelElide met son texte en infobulle : jamais pour un secret

    def basculer_jeton(self):
        if self.affiche:
            self.masquer()
        else:
            self._demander("afficher")

    def masquer(self):
        self._t.stop()
        if self.affiche:
            self.affiche = False
            self._montrer(MASQUE)
            self.b_oeil.icone = "oeil"
            self.b_oeil.update()
            if self.info.text().startswith("Jeton affiché"):
                self._dire(AIDE)

    def _occupe(self, oui):
        for b in (self.b_oeil, self.b_jeton):
            b.setEnabled(not oui)

    def _vide(self, fait):
        try:
            if self.info.text().startswith("Jeton copié"):
                self._dire("Presse-papiers vidé." if fait else AIDE)
        except RuntimeError:                  # page détruite entre-temps
            pass

    def _dire(self, t, ton=None):
        self.info.setText(t)
        definir_ton(self.info, ton)

    def hideEvent(self, e):
        if hasattr(self, "_t"):               # panneau refermé ou page quittée : rien ne reste affiché ni attendu
            self._demande += 1
            self._occupe(False)
            self.masquer()
            self._dire(AIDE)
        super().hideEvent(e)
