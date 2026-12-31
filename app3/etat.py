"""État central de l'appli 3.0 (J2 lot A) : UNE seule source de vérité, alimentée par le flux du relais.

- `Etat.donnees` : le dernier état v3 du relais (forme de /v3/instantane), sans les clés réservées « _… ».
- Un seul endroit le modifie : `Etat.recevoir(genre, donnees)`, appelé dans le fil de l'interface (signal Qt en file
  depuis le fil réseau). Les pages ne font que LIRE (`valeur("cpu", "pct")`) et écouter `change`.
- `change(cles)` est émis au plus une fois par tour de boucle Qt, avec l'ensemble des clés de premier niveau
  changées (« * » : tout a été remplacé par un état complet). Plusieurs messages arrivés d'un coup (interface
  occupée un instant) sont tous appliqués, dans l'ordre, puis l'affichage est rafraîchi une seule fois.
- L'état de la connexion (connexion | en_ligne | hors_ligne) et l'heure locale des dernières données sont ici aussi.
"""
import time

from PySide6.QtCore import QObject, QTimer, Signal, Slot


def appliquer(etat, d):
    """Fusion d'une différence du relais (même règle que monitoring_v3.appliquer) : dict -> fusion récursive,
    autre valeur -> remplacée, None -> la clé vaut None. `etat` est modifié sur place et rendu."""
    for k, v in d.items():
        if isinstance(v, dict) and isinstance(etat.get(k), dict):
            appliquer(etat[k], v)
        else:
            etat[k] = v
    return etat


class Etat(QObject):
    change = Signal(object)            # frozenset des clés de 1er niveau changées ; contient "*" si tout a changé
    connexion_change = Signal()

    def __init__(self, parent=None, horloge=time.time):
        super().__init__(parent)
        self.horloge = horloge
        self.donnees = {}
        self.connexion = "attente"     # attente | connexion | en_ligne | hors_ligne
        self.info = {}                 # détail de la connexion (genre, message, prochain_essai_s) — jamais le jeton
        self.derniere_donnee = None    # heure locale (epoch) du dernier état ou de la dernière différence reçus
        self.dernier_signe = None      # heure locale du dernier message, battement compris
        self.nb_complets = 0
        self.nb_diffs = 0
        self._en_attente = set()
        self._minuteur = QTimer(self)
        self._minuteur.setSingleShot(True)
        self._minuteur.setInterval(0)
        self._minuteur.timeout.connect(self._emettre)

    # ---- seul point d'écriture des données
    @Slot(str, object)
    def recevoir(self, genre, donnees):
        maintenant = self.horloge()
        if genre == "complet":
            self.donnees = dict(donnees)
            self.nb_complets += 1
            self._en_attente.add("*")
        elif genre == "diff":
            appliquer(self.donnees, donnees)
            self.nb_diffs += 1
            self._en_attente.update(donnees.keys())
        else:   # battement, fin : signe de vie seulement
            self.dernier_signe = maintenant
            return
        self.derniere_donnee = self.dernier_signe = maintenant
        if self._en_attente and not self._minuteur.isActive():
            self._minuteur.start()

    @Slot(str, object)
    def connexion_changee(self, etat, info):
        self.connexion = etat
        self.info = dict(info or {})
        self.connexion_change.emit()

    def _emettre(self):
        cles, self._en_attente = frozenset(self._en_attente), set()
        if cles:
            self.change.emit(cles)

    # ---- lecture
    def valeur(self, *chemin, defaut=None):
        """Valeur au bout du chemin de clés, ou `defaut` si une étape manque (jamais d'exception)."""
        x = self.donnees
        for cle in chemin:
            if isinstance(x, dict):
                x = x.get(cle)
            elif isinstance(x, list) and isinstance(cle, int) and -len(x) <= cle < len(x):
                x = x[cle]
            else:
                return defaut
            if x is None:
                return defaut
        return x

    def frais(self):
        """True si le relais dit que l'état vivant du serveur est frais (< 5 s)."""
        return bool(self.valeur("relais", "frais", defaut=False))
