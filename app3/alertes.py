"""Alertes de Monitoring 3.0 selon la gravité (J5 lot B, 24/12/2026) : notification Windows réglable, clic -> appli.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin (Louis, besoin 14) : « grave = notification ; mineur = couleur dans l'appli » ; résumé sur la Vue.
  Ce qui ne doit jamais arriver : une alerte grave manquée parce que la Vue n'est pas affichée ; la même alerte
  notifiée en boucle ; une notification qu'on ne peut pas couper ; deux calculs d'alertes qui se contredisent.
  Règles toujours vraies :
    1. UN seul calcul des alertes : vue_ensemble.Alertes (J3, abonné à l'état central même page cachée) ; ce module
       ne calcule rien, il décide seulement de la FORME d'une alerte grave (notification ou non).
    2. Grave = notification Windows une fois par apparition (anti-rebond de 10 min : vue_ensemble.Alertes) ; mineur =
       couleur dans le bandeau de la Vue, jamais de notification.
    3. La notification se coupe dans Réglages (clé « v3_notif_graves » de config.json, vraie par défaut) ; même
       coupée, l'alerte reste dans le bandeau rouge de la Vue (rien n'est caché).
    4. Cliquer la notification ramène la fenêtre sur la Vue d'ensemble (là où l'alerte est expliquée et cliquable).
  Architecture : le Notifieur de la Vue est remplacé par NotifieurReglable (même interface notifier / calmer),
  passé par la fenêtre (VueEnsemble(..., notifieur=...)). Comparé à : un 2e objet Alertes ici (rejeté : deux
  calculs, deux notifications) ; déplacer Alertes hors de vue_ensemble.py (rejeté : hors du périmètre du lot B).
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import json

from PySide6.QtCore import QTimer

from . import reglages
from .ui.theme import pluriel
from .vue_ensemble import Notifieur

CLE_NOTIF = "v3_notif_graves"
TITRE_ESSAI = "Monitoring : essai de notification"
TEXTE_ESSAI = "Les alertes graves s'afficheront ainsi (clic : ouvrir Monitoring)."
GRAVITES = (("grave", "Grave", "danger", "notification Windows + bandeau rouge sur la Vue d'ensemble"),
            ("mineur", "Mineur", "attention", "couleur orange dans le bandeau de la Vue d'ensemble, sans notification"))


def notif_active():
    """Réglage « notification des alertes graves » (vrai si absent ou illisible : une alerte grave doit se voir)."""
    try:
        d = json.loads(reglages.chemin().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    v = d.get(CLE_NOTIF) if isinstance(d, dict) else None
    return v if isinstance(v, bool) else True


def regler_notif(oui):
    reglages.ecrire(**{CLE_NOTIF: bool(oui)})


def resume(liste):
    """« Tout va bien » ou « 1 grave · 2 mineures » pour Réglages (la liste vient de vue_ensemble.Alertes)."""
    graves = sum(1 for a in liste or [] if getattr(a, "gravite", None) == "grave")
    mineures = sum(1 for a in liste or [] if getattr(a, "gravite", None) == "mineur")
    if not graves and not mineures:
        return "Aucune alerte en ce moment.", "ok_txt"
    morceaux = []
    if graves:
        morceaux.append(pluriel(graves, "grave"))
    if mineures:
        morceaux.append(pluriel(mineures, "mineure"))
    return "En ce moment : " + " · ".join(morceaux), "danger_txt" if graves else "att_txt"


class NotifieurReglable(Notifieur):
    """Notifieur de la Vue (zone de notification Windows) qui obéit au réglage et ramène l'appli au clic."""

    def __init__(self, ouvrir=None, active=notif_active):
        super().__init__()
        self.ouvrir = ouvrir          # () -> None : montrer la fenêtre sur la Vue d'ensemble
        self.active = active
        self.coupees = []             # (titre, texte) graves NON notifiées car le réglage est coupé (tests)
        self._relie = False
        self.grave_en_cours = False   # une vraie alerte grave a montré l'icône (l'essai ne la cache pas)

    def notifier(self, titre, texte):
        if not self.active():
            self.coupees.append((titre, texte))
            return False
        self.grave_en_cours = True
        ok = super().notifier(titre, texte)
        if self.icone is not None and not self._relie:
            self.icone.messageClicked.connect(self._clic)
            self._relie = True
        return ok

    def essayer(self):
        """Bouton « Essayer » de Réglages : vraie notification (même chemin que pour une alerte grave)."""
        ok = Notifieur.notifier(self, TITRE_ESSAI, TEXTE_ESSAI)
        if self.icone is not None and not self._relie:
            self.icone.messageClicked.connect(self._clic)
            self._relie = True
        QTimer.singleShot(12000, self._fin_essai)     # l'icône de l'essai ne reste pas près de l'horloge
        return ok

    def _fin_essai(self):
        if not self.grave_en_cours:
            Notifieur.calmer(self)

    def calmer(self):
        self.grave_en_cours = False
        super().calmer()

    def _clic(self):
        if self.ouvrir is not None:
            self.ouvrir()


def pour_fenetre(fenetre):
    """Notifieur à passer à VueEnsemble : le clic montre la fenêtre et va sur la Vue d'ensemble."""
    def ouvrir():
        fenetre.showNormal()
        fenetre.raise_()
        fenetre.activateWindow()
        fenetre.aller("vue")
    return NotifieurReglable(ouvrir)
