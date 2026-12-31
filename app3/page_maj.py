"""Réglages › Mise à jour et Réglages › Retour à la 2.0 (J7, 31/12/2026) : deux cartes posées par page_reglages.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin : voir la version installée (« 3.0 bêta ») et la dernière sur GitHub ; « Vérifier », « Mettre à jour » ;
  revenir à la 2.0 en un clic confirmé ; savoir quoi faire si la 3.0 ne s'ouvre plus.
  Règles toujours vraies (règles apprises en 3.0) :
    1. Rien ne bouge sous la souris : chaque texte variable a une hauteur fixe (TexteBorne, « … » et texte complet en
       infobulle) ; chaque bouton a une place et une largeur fixes, calculées pour son texte dans le thème courant ;
       un bouton inutile est grisé (raison en infobulle), jamais caché.
    2. Jamais deux actions différentes au même endroit : « Vérifier » et « Mettre à jour » côte à côte ;
       « Revenir à la 2.0… » arme seulement, « Confirmer le retour » est à SA place réservée, à droite, qui ne recouvre
       jamais le bouton cliqué ; un 2e clic sur « Revenir… » ne fait rien de plus. Aucun délai.
    3. Une seule source de vérité : mise_a_jour.MiseAJour ; ces cartes lisent son état (signal `change`) et appellent
       ses méthodes, elles n'en gardent aucune copie (sauf « armé », propre au geste de confirmation).
    4. Quitter la page désarme le retour (on ne retrouve jamais un « Confirmer » actif plus tard).
Python 3.9.
"""
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout

from . import mise_a_jour as M
from .page_batterie import TexteBorne
from .page_blocnotes import poser_actif
from .ui import cartes, theme


def _largeur(bouton, *textes):
    """Largeur fixe d'un bouton : son plus long texte possible dans le thème courant (+ marges du style : 14 px de
    chaque côté et le bord). La police est celle que Bouton._theme posera (pas bouton.font() : au changement de thème
    ou de taille, ce calcul peut passer AVANT celui du bouton et lirait l'ancienne police)."""
    vif = theme.est_vif()
    fm = QFontMetrics(theme.police("texte", theme.m("bouton_px"), 500 if vif else 550))
    return max(84, max(fm.horizontalAdvance(f"[ {t} ]" if vif else t) for t in textes) + 34)


def _poser(widget, texte_role):
    texte, role = texte_role
    if widget.text() != texte:
        widget.setText(texte)
    widget.definir_role(role)


def _actif(bouton, raison, genre, bulle_ok):
    poser_actif(bouton, raison is None, genre)
    bulle = raison or bulle_ok
    if bouton.toolTip() != bulle:
        bouton.setToolTip(bulle)


class CarteMaj(cartes.Carte):
    def __init__(self, maj, parent=None):
        super().__init__("Mise à jour", "GitHub", parent)
        self.maj = maj
        self.t_installee = TexteBorne(1, "texte", 13.5, 600)
        self.t_github = TexteBorne(1, "doux", 13, 600)
        self.t_etat = TexteBorne(2, "doux", 12.5)
        self.t_details = TexteBorne(2, "doux", 12.5)
        for w in (self.t_installee, self.t_github, self.t_etat, self.t_details):
            self.corps.addWidget(w)
        ligne = QHBoxLayout()
        ligne.setSpacing(10)
        self.b_verifier = cartes.Bouton("Vérifier")
        self.b_verifier.clicked.connect(self._verifier)
        self.b_installer = cartes.Bouton("Mettre à jour", "primaire")
        self.b_installer.clicked.connect(self._installer)
        ligne.addWidget(self.b_verifier)
        ligne.addWidget(self.b_installer)
        ligne.addStretch(1)
        self.corps.addLayout(ligne)
        theme.coller(self, self._largeurs)
        self._largeurs()
        maj.change.connect(self.maj_affichage)
        self.maj_affichage()

    def _largeurs(self, *_a):
        self.b_verifier.setFixedWidth(_largeur(self.b_verifier, "Vérifier"))
        self.b_installer.setFixedWidth(_largeur(self.b_installer, "Mettre à jour"))

    def _verifier(self):
        self.maj.verifier()

    def _installer(self):
        self.maj.installer()

    def maj_affichage(self):
        t = M.textes(self.maj)
        _poser(self.t_installee, t["installee"])
        _poser(self.t_github, t["github"])
        _poser(self.t_etat, t["etat"])
        _poser(self.t_details, t["details"])
        raison_v = "Lecture en cours." if self.maj.phase == M.LECTURE else (
            "Une mise à jour est en cours." if self.maj.phase in (M.TELECHARGEMENT, M.LANCE) else None)
        _actif(self.b_verifier, raison_v, "", "Relire maintenant la dernière version publiée sur GitHub.")
        _actif(self.b_installer, self.maj.raison_installer(), "primaire",
               "Télécharger, vérifier (SHA-256), installer puis relancer Monitoring.")


class CarteRetour(cartes.Carte):
    def __init__(self, maj, parent=None):
        super().__init__("Retour à la 2.0", "secours", parent)
        self.maj = maj
        self.arme = False
        self.t_retour = TexteBorne(3, "doux", 12.5)
        self.corps.addWidget(self.t_retour)
        ligne = QHBoxLayout()
        ligne.setSpacing(10)
        self.b_revenir = cartes.Bouton("Revenir à la 2.0…")
        self.b_revenir.clicked.connect(self._armer)
        self.b_confirmer = cartes.Bouton("Confirmer le retour", "danger")
        self.b_confirmer.clicked.connect(self._confirmer)
        ligne.addWidget(self.b_revenir)
        ligne.addWidget(self.b_confirmer)
        ligne.addStretch(1)
        self.corps.addLayout(ligne)
        self.t_message = TexteBorne(1, "doux", 12.5)
        self.corps.addWidget(self.t_message)
        self.t_secours = TexteBorne(2, "discret", 12)
        self.corps.addWidget(self.t_secours)
        theme.coller(self, self._largeurs)
        self._largeurs()
        maj.change.connect(self.maj_affichage)
        self.maj_affichage()

    def _largeurs(self, *_a):
        self.b_revenir.setFixedWidth(_largeur(self.b_revenir, "Revenir à la 2.0…"))
        self.b_confirmer.setFixedWidth(_largeur(self.b_confirmer, "Confirmer le retour"))

    def _armer(self):
        if self.maj.raison_revenir() is None:
            self.arme = True
        self.maj_affichage()

    def _confirmer(self):
        if not self.arme:
            return
        self.arme = False
        self.maj.revenir()
        self.maj_affichage()

    def desarmer(self):
        if self.arme:
            self.arme = False
            self.maj_affichage()

    def maj_affichage(self):
        t = M.textes(self.maj)
        _poser(self.t_retour, t["retour"])
        _poser(self.t_secours, t["secours"])
        raison = self.maj.raison_revenir()
        if raison is not None:
            self.arme = False
        _actif(self.b_revenir, raison, "", "Préparer le retour à la 2.0 (à confirmer ensuite).")
        _actif(self.b_confirmer, raison if raison else (None if self.arme else "D'abord « Revenir à la 2.0… »."),
               "danger", "Fermer Monitoring et réinstaller la 2.0 maintenant.")
        if self.maj.phase == M.LANCE and self.maj.action == "revenir":
            msg = ("Retour lancé : Monitoring se ferme, la 2.0 se relance.", "ok_txt")
        elif self.maj.phase == M.ECHEC and self.maj.action == "revenir":
            msg = (f"Retour impossible : {self.maj.raison}", "danger_txt")
        elif self.arme:
            msg = ("À confirmer ; quitter la page annule.", "att_txt")
        else:
            msg = ("", "doux")
        _poser(self.t_message, msg)
