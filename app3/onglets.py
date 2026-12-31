"""Les 10 onglets de l'appli 3.0, dans l'ordre (plan_3_0.md § B). Liste passée telle quelle à la barre du lot B.

Onglet(cle, titre, icone, raccourci) : `icone` = nom d'icône du lot B (ui/icones.py) ; `raccourci` = "1".."9", ou "0"
pour le 10e onglet (comme la barre du lot B).
"""
from typing import NamedTuple


class Onglet(NamedTuple):
    cle: str
    titre: str
    icone: str
    raccourci: str


ONGLETS = [
    Onglet("vue", "Vue d'ensemble", "ensemble", "1"),
    Onglet("processus", "Processus", "processus", "2"),
    Onglet("batterie", "Batterie", "batterie", "3"),
    Onglet("sites", "Sites", "sites", "4"),
    Onglet("tailscale", "Tailscale", "tailscale", "5"),
    Onglet("terminal", "Terminal", "terminal", "6"),
    Onglet("claude", "Claude", "claude", "7"),
    Onglet("notes", "Bloc-notes", "notes", "8"),
    Onglet("systeme", "Système", "systeme", "9"),
    Onglet("reglages", "Réglages", "reglages", "0"),
]

CLES = [o.cle for o in ONGLETS]
