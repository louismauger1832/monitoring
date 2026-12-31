"""Gestionnaire des sessions du terminal : LA liste des onglets et l'onglet choisi, hors de toute page.

    g = sessions()                 le gestionnaire de l'appli (créé au premier appel, fermé à la sortie de l'appli)
    g.nouvelle(cible) -> Session   ajoute un onglet (à la fin) et le choisit, sur une session tmux NEUVE au nom unique
                                   « monitoring-<PC>-<date><aléa> » (jamais réutilisé : un nouvel onglet ne peut pas
                                   tomber en silence dans une session où claude tourne, ni dans celle d'un autre PC)
    g.nouvelle(cible, titre, nom_tmux)   onglet qui RETROUVE la session tmux `nom_tmux` (geste explicite : liste des
                                   sessions du serveur)
    g.fermer(session)              déconnecte et retire ; il reste toujours au moins un onglet (un neuf si besoin)
    g.choisir(session) ; g.courante ; g.liste ; g.renommer(session, nom)
    signaux : liste_change (ajout, retrait, renommage), courante_change
Seul endroit qui modifie la liste et l'onglet choisi (règle 1 de __init__) : la page et la barre d'onglets lisent.
"""
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from .ssh import Session, nom_pc, nom_unique


class Sessions(QObject):
    liste_change = Signal()
    courante_change = Signal()

    def __init__(self, parent=None, pc=None):
        super().__init__(parent)
        self.pc = pc or nom_pc()
        self.liste = []
        self.courante = None
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.tout_fermer)

    def nouvelle(self, cible, titre="", nom_tmux=None):
        pris = {x.numero for x in self.liste}
        n = 1
        while n in pris:
            n += 1
        s = Session(cible, parent=self)
        s.numero = n                       # numéro affiché seulement (sans lien avec la session tmux)
        s.pc = self.pc
        s.nom_tmux = nom_tmux or nom_unique(self.pc)
        s.titre = titre
        s.change.connect(self.liste_change)            # pastille et nom de l'onglet suivent la session
        self.liste.append(s)
        self.liste_change.emit()
        self.choisir(s)
        return s

    def choisir(self, s):
        if s in self.liste and s is not self.courante:
            self.courante = s
            self.courante_change.emit()

    def voisin(self, pas):
        """Onglet suivant (pas = 1) ou précédent (-1), en boucle."""
        if not self.liste or self.courante not in self.liste:
            return None
        return self.liste[(self.liste.index(self.courante) + pas) % len(self.liste)]

    def renommer(self, s, nom):
        nom = " ".join((nom or "").split())[:40]
        if s in self.liste and nom != s.titre:
            s.titre = nom
            s.nommer_sur_serveur()            # option tmux @nom : le nom se retrouve dans la liste des sessions
            self.liste_change.emit()

    def fermer(self, s, cible_neuve=None):
        """Déconnecte la session et retire son onglet. Le voisin de droite (sinon de gauche) devient l'onglet choisi.
        Dernier onglet fermé : un onglet neuf (pas connecté) le remplace, vers `cible_neuve` (sinon la même cible)."""
        if s not in self.liste:
            return
        i = self.liste.index(s)
        s.deconnecter()
        try:
            s.change.disconnect(self.liste_change)
        except (RuntimeError, TypeError):
            pass
        self.liste.remove(s)
        s.detruire_quand_libre()               # détruite seulement quand tous ses fils sont finis
        if not self.liste:
            self.nouvelle(cible_neuve or s.cible)
            return
        self.liste_change.emit()
        if self.courante is s:
            self.courante = None
            self.choisir(self.liste[min(i, len(self.liste) - 1)])

    def tout_fermer(self, attente_s=2.0):
        """Sortie de l'appli : déconnecte tout, puis attend la fin des fils (attente_s au plus en tout)."""
        import time
        for s in list(self.liste):
            if s.ouverte or s.occupee:
                s.deconnecter()
        fin = time.monotonic() + attente_s
        for s in list(self.liste):
            s.attendre_fils(fin)


_GESTIONNAIRE = []


def sessions():
    """Le gestionnaire unique de l'appli (les sessions survivent à la page qui les montre)."""
    if not _GESTIONNAIRE:
        _GESTIONNAIRE.append(Sessions())
    return _GESTIONNAIRE[0]
