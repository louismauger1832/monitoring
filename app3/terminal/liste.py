"""« Sessions ouvertes sur le serveur… » : liste des sessions tmux « monitoring-* », pour en RETROUVER une (geste
explicite) ou en arrêter une (confirmation, Non par défaut).

    DialogueSessions(page)       la page fournit sessions_serveur(rappel), rattacher(info), arreter_session_serveur(info,
                                 rappel) ; le dialogue n'a aucun accès réseau lui-même (tout passe par la page, dans un fil)
Pour chaque session : nom donné par Louis (option tmux @nom), PC d'origine (@pc), date de création, client attaché ou
non, commande en cours (#{pane_current_command}) ; « ce PC » quand elle vient d'ici.
"""
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout

from ..ui import cartes


def texte_ligne(info, pc_ici):
    nom = info.get("titre") or "(sans nom)"
    pc = "ce PC" if info.get("pc") == pc_ici else f"PC {info.get('pc') or 'inconnu'}"
    quand = time.strftime("%d/%m %H:%M", time.localtime(info.get("cree") or 0))
    attache = f"{info['attaches']} client attaché" if info.get("attaches") == 1 else (
        f"{info['attaches']} clients attachés" if info.get("attaches") else "libre")
    return f"{nom} · {info.get('commande') or '?'} · {pc} · créée le {quand} · {attache}"


class DialogueSessions(QDialog):
    def __init__(self, page, parent=None):
        super().__init__(parent or page)
        self.page = page
        self.infos = []
        self.setWindowTitle("Sessions ouvertes sur le serveur")
        self.resize(760, 380)
        v = QVBoxLayout(self)
        self.l_etat = cartes.Texte("Lecture de la liste…", "doux", 13)
        self.l_etat.setWordWrap(True)
        v.addWidget(self.l_etat)
        self.liste = QListWidget()
        self.liste.itemDoubleClicked.connect(lambda _i: self.rattacher())
        self.liste.currentRowChanged.connect(lambda _r: self._boutons())
        v.addWidget(self.liste, 1)
        h = QHBoxLayout()
        self.b_rattacher = cartes.Bouton("Rattacher dans un onglet", "primaire")
        self.b_rattacher.clicked.connect(self.rattacher)
        self.b_arreter = cartes.Bouton("Arrêter la session…", "danger")
        self.b_arreter.clicked.connect(self.arreter)
        self.b_actualiser = cartes.Bouton("Actualiser")
        self.b_actualiser.clicked.connect(self.actualiser)
        b_fermer = cartes.Bouton("Fermer")
        b_fermer.clicked.connect(self.reject)
        for b in (self.b_rattacher, self.b_arreter, self.b_actualiser):
            h.addWidget(b)
        h.addStretch(1)
        h.addWidget(b_fermer)
        v.addLayout(h)
        self._boutons()
        self.actualiser()

    def choisie(self):
        r = self.liste.currentRow()
        return self.infos[r] if 0 <= r < len(self.infos) else None

    def _boutons(self):
        ok = self.choisie() is not None
        self.b_rattacher.setEnabled(ok)
        self.b_arreter.setEnabled(ok)

    def actualiser(self):
        self.l_etat.setText("Lecture de la liste…")
        self.page.sessions_serveur(self._recue)

    def _recue(self, infos, message=""):
        self.liste.clear()
        self.infos = list(infos or [])
        if infos is None:
            self.l_etat.setText(message or "Liste illisible (tmux ne répond pas).")
        elif not infos:
            self.l_etat.setText("Aucune session « monitoring » sur le serveur.")
        else:
            self.l_etat.setText(f"{len(infos)} sur le serveur. Double-clic ou « Rattacher » : la reprendre dans un "
                                "onglet.")
        for info in self.infos:
            it = QListWidgetItem(texte_ligne(info, self.page.gestion.pc))
            it.setData(Qt.ItemDataRole.UserRole, info["nom"])
            self.liste.addItem(it)
        if self.infos:
            self.liste.setCurrentRow(0)
        self._boutons()

    def rattacher(self):
        info = self.choisie()
        if info is not None and self.page.rattacher(info):
            self.accept()

    def arreter(self):
        info = self.choisie()
        if info is not None:
            self.page.arreter_session_serveur(info, lambda _ok: self.actualiser())
