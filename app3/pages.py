"""Page vide branchée (pages pas encore construites) et sous-titres de toutes les pages (Réglages : page_reglages.py).

Le titre et le sous-titre de chaque page sont dans l'en-tête du cadre (ui.cadre.Entete) : les pages n'en dessinent pas.
Une seule apparence : les composants de ui/cartes.py (Grille, Carte, Texte, Bouton), comme la Vue d'ensemble.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .ui import cartes

JALON = {}     # pages encore vides
SOUS_TITRES = {"vue": "serveur · mesures en direct", "processus": "liste triable, fiche, root, historique",
               "batterie": "niveau, autonomie, ce qui consomme, statistiques",
               "sites": "état, actions, programmation, logs, incidents",
               "claude": "discussions, agents et tokens",
               "terminal": "sessions ssh vers le serveur, en onglets, sans délai d'inactivité",
               "notes": "par projet, « fait », envoi à une discussion Claude",     # J5 lot B
               "reglages": "thème, connexion, alertes, coffre",
               "tailscale": "qui est là, appareils, adresses", "systeme": "état du serveur, latence, applis, coffre"}


def sous_titre(cle):
    return SOUS_TITRES.get(cle) or f"contenu prévu au jalon {JALON.get(cle, '—')}"


class PageVide(QWidget):
    def __init__(self, onglet, parent=None):
        super().__init__(parent)
        self.cle = onglet.cle
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        g = cartes.Grille(self)
        c = cartes.Carte(onglet.titre, f"jalon {JALON.get(onglet.cle, '—')}")
        c.corps.addWidget(cartes.GrandeIcone(onglet.icone), 1)
        c.corps.addWidget(cartes.Texte(f"Contenu prévu au jalon {JALON.get(onglet.cle, '—')}.", "doux", 13, 500), 0,
                          Qt.AlignmentFlag.AlignHCenter)
        g.ajouter(c, 0, 0)
        lay.addWidget(g)
