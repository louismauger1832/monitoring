"""Page Bloc-notes (demande de Louis, 18/12/2026) : « j'écris quelque chose dedans, j'appuie sur le bouton envoyer et ça
se met à la suite dans un fichier txt que tu lis » (Claude).

- Zone de texte multiligne, compteur « N / 8000 », bouton « Envoyer » (Ctrl+Entrée aussi).
- Envoi POST /v2/note (client.envoyer_note) dans un fil d'exécution : la fenêtre ne fige jamais.
- 200 : la zone se vide, « Envoyé à HH:MM ». Erreur : le texte reste, message clair.
- Brouillon gardé dans les réglages de l'appli (config.json, clé « brouillon_note ») : rien n'est perdu à la fermeture.
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import threading
from datetime import datetime

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPlainTextEdit, QSizePolicy, QVBoxLayout

from . import client, config, theme
from .pages import Icone, Page, ligne
from .widgets import Bouton, Verre, definir_ton, etiquette, texte

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
CLE_BROUILLON = "brouillon_note"
DELAI_BROUILLON_MS = 800          # brouillon écrit 0,8 s après la dernière frappe (pas à chaque touche)

STYLE_ZONE = """
QPlainTextEdit#zone_note {
    background: palette(base); border: 1px solid palette(midlight); border-radius: 18px;
    padding: 10px 12px; color: palette(text); selection-background-color: palette(highlight);
}
QPlainTextEdit#zone_note:focus { border: 1.5px solid palette(link); }
"""


def message_erreur(e):
    """Message lisible par Louis pour une ErreurRelais (le texte reste dans la zone)."""
    g = getattr(e, "genre", "")
    if g in ("hors_ligne", "delai"):
        return "Pas de connexion au relais : la note est gardée ici, renvoie-la plus tard."
    if g == "jeton":
        return "Jeton refusé par le relais : vérifie « Relais et jeton » (en bas à gauche)."
    if g == "trop_long":
        return f"Trop long : {client.NOTE_MAX} caractères au plus. Raccourcis la note ou coupe-la en deux."
    if g == "trop_de_notes":
        return "Trop de notes d'un coup : attends une minute, puis renvoie."
    if g == "ecriture":
        return "Le serveur n'a pas pu écrire la note : renvoie-la un peu plus tard."
    if g == "introuvable":
        return "Le relais ne connaît pas encore le bloc-notes (relais pas à jour)."
    if g == "vide":
        return "La note est vide."
    return getattr(e, "message", "") or "Envoi impossible."


class _CtrlEntree(QObject):
    """Ctrl+Entrée (les deux touches Entrée) dans la zone : envoyer ; Entrée seule : nouvelle ligne."""

    def __init__(self, quand, parent=None):
        super().__init__(parent)
        self.quand = quand

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.KeyPress and ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.quand()
            return True
        return False


class PageBlocNotes(Page):
    titre = "Bloc-notes"
    sous_titre = "Une note pour Claude : elle s'ajoute à la suite de son fichier texte"
    _fini = Signal(object, object)          # (réponse ou None, erreur ou None) : du fil d'envoi vers l'interface

    def __init__(self, cnx, conf, parent=None):
        super().__init__(parent)
        self.cnx = cnx
        self.conf = conf if conf is not None else config.lire()   # jamais un dict vide : écrire() remplacerait config.json
        self.envoi_en_cours = False
        self.dernier_envoi = None            # réponse du dernier 200 (tests)
        self.carte = Verre(padding=(22, 18, 22, 18), survol=False)
        self.carte.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        v = QVBoxLayout(self.carte)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        v.addLayout(ligne(Icone("crayon", 18, nue=True), etiquette("Nouvelle note"), None,
                          texte("Ctrl+Entrée pour envoyer", 12, role="tres_discret"), espace=8))
        self.zone = QPlainTextEdit()
        self.zone.setObjectName("zone_note")
        self.zone.setStyleSheet(STYLE_ZONE)
        self.zone.setFont(theme.police(14.5))
        self.zone.setPlaceholderText("Écris ici ce que Claude doit savoir ou faire…")
        self.zone.setTabChangesFocus(True)
        self.zone.setMinimumHeight(180)
        self.zone.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._filtre = _CtrlEntree(self.envoyer, self)
        self.zone.installEventFilter(self._filtre)
        v.addWidget(self.zone, 1)
        bas = QHBoxLayout()
        bas.setContentsMargins(0, 0, 0, 0)
        bas.setSpacing(12)
        self.message = texte("", 13.5, DB, role="discret", retour=True)
        self._msg_longueur = False             # message « Trop long » posé par le compteur (effacé seul)
        self.message.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bas.addWidget(self.message, 1)
        self.compteur = texte(f"0 / {client.NOTE_MAX}", 13, role="discret", chiffres=True)
        self.compteur.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bas.addWidget(self.compteur, 0, Qt.AlignmentFlag.AlignVCenter)
        self.b_envoyer = Bouton("Envoyer", "principal", "fleche")
        self.b_envoyer.setToolTip("Ajoute la note au fichier que Claude lit (Ctrl+Entrée)")
        self.b_envoyer.clicked.connect(self.envoyer)
        bas.addWidget(self.b_envoyer, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addLayout(bas)
        self.aide = texte("La note part sur le serveur par le relais (Tailscale). Tant qu'elle n'est pas envoyée, "
                          "elle reste ici, même si tu fermes Monitoring.", 12, role="tres_discret", retour=True)
        v.addWidget(self.aide)
        self.colonne.addWidget(self.carte, 1)

        self._t_brouillon = QTimer(self)
        self._t_brouillon.setSingleShot(True)
        self._t_brouillon.setInterval(DELAI_BROUILLON_MS)
        self._t_brouillon.timeout.connect(self.garder_brouillon)
        self._fini.connect(self._resultat)
        brouillon = self.conf.get(CLE_BROUILLON, "")
        if isinstance(brouillon, str) and brouillon:
            self.zone.setPlainText(brouillon)
        self._brouillon_ecrit = self.zone.toPlainText()
        self.zone.textChanged.connect(self._texte_change)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.garder_brouillon)      # sortie par l'icône près de l'horloge
        self._maj_controles()

    def cartes(self):
        return [self.carte]

    # ------------------------------------------------------------------ saisie
    def _texte_change(self):
        if self.message.property("ton") == "ok":            # « Envoyé à … » effacé dès qu'on écrit une autre note
            self._poser_message("", None)
        self._maj_controles()
        self._t_brouillon.start()

    def _maj_controles(self):
        t = self.zone.toPlainText()
        n = len(t)
        self.compteur.setText(f"{n} / {client.NOTE_MAX}")
        trop = n > client.NOTE_MAX
        definir_ton(self.compteur, "panne" if trop else ("attention" if n > client.NOTE_MAX * 0.9 else None))
        self.b_envoyer.setEnabled(bool(t.strip()) and not trop and not self.envoi_en_cours)
        if trop and not self.envoi_en_cours:
            self._poser_message(f"Trop long : {client.NOTE_MAX} caractères au plus.", "panne")
            self._msg_longueur = True
        elif self._msg_longueur:
            self._poser_message("", None)

    def _poser_message(self, t, ton):
        self._msg_longueur = False
        self.message.setText(t)
        definir_ton(self.message, ton)            # ton None : couleur du rôle « discret »

    def garder_brouillon(self):
        """Brouillon dans config.json (paramètres de l'appli) ; écrit seulement s'il a changé."""
        self._t_brouillon.stop()
        t = self.zone.toPlainText()
        if t == self._brouillon_ecrit:
            return
        self.conf[CLE_BROUILLON] = t
        try:
            config.ecrire(self.conf)
            self._brouillon_ecrit = t
        except OSError:
            pass                    # disque plein / dossier en lecture seule : on réessaiera à la frappe suivante

    def hideEvent(self, e):
        super().hideEvent(e)
        if self._t_brouillon.isActive():
            self.garder_brouillon()

    # ------------------------------------------------------------------ envoi
    def envoyer(self):
        t = self.zone.toPlainText()
        if self.envoi_en_cours or not t.strip() or len(t) > client.NOTE_MAX:
            return
        relais = getattr(self.cnx, "relais", "") or ""
        jeton = getattr(self.cnx, "jeton", "") or ""
        if not relais.strip() or not jeton.strip():
            self._poser_message("Relais pas encore réglé : indique l'adresse et le jeton (« Relais et jeton »).",
                                "panne")
            return
        self.envoi_en_cours = True
        self.zone.setReadOnly(True)          # le texte envoyé est celui qu'on videra au 200
        self.b_envoyer.setText("Envoi…")
        self._poser_message("Envoi en cours…", None)
        self._maj_controles()

        def travail():
            try:
                rep = client.envoyer_note(relais, jeton, t)
                self._fini.emit(rep, None)
            except client.ErreurRelais as e:
                self._fini.emit(None, e)
            except Exception as e:  # noqa: BLE001  le bouton ne doit jamais rester sur « Envoi… »
                self._fini.emit(None, client.ErreurRelais("autre", f"Envoi impossible ({type(e).__name__})."))

        threading.Thread(target=travail, daemon=True).start()

    def _resultat(self, rep, err):
        self.envoi_en_cours = False
        self.zone.setReadOnly(False)
        self.b_envoyer.setText("Envoyer")
        if err is None:
            self.dernier_envoi = rep
            self.zone.blockSignals(True)
            self.zone.clear()
            self.zone.blockSignals(False)
            self._t_brouillon.stop()
            self._brouillon_ecrit = None              # force l'écriture du brouillon vide
            self.garder_brouillon()
            self._poser_message(f"Envoyé à {datetime.now():%H:%M}", "ok")
        else:
            self._poser_message(message_erreur(err), "panne")
        self._maj_controles()
