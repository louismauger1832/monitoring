"""LE client des requêtes ponctuelles au relais v3 (liste et fiche des processus, historique, événements, /v3/claude,
arrêt d'un processus), HORS du fil de l'interface. Toutes les pages passent par lui (un seul client réseau).

Le flux (client.Connexion) reste la seule source des chiffres vivants ; ce module sert aux lectures « à la demande »
(/v3/processus, /v3/historique, /v3/evenements, /v3/claude) et aux ordres (POST /v3/processus/<pid>/arreter).

Règles toujours vraies :
  1. Le fil de l'interface ne touche jamais le réseau : 2 fils d'arrière-plan lisent une file ; le résultat revient
     par un signal Qt en file (connexion « Queued »), donc le rappel tourne dans le fil de l'interface.
  2. Le jeton ne sort jamais d'ici : lu au moment de la requête (fonction `conf`), jamais dans un message d'erreur.
  3. Toute requête a une limite (10 s ; 15 s pour un arrêt : SIGTERM puis SIGKILL après 5 s côté relais).
  4. Économe en données : `Accept-Encoding: gzip` ; les pages ne demandent que ce qui manque (de = dernier point) ;
     au plus UNE demande en vol par clé (`cle=`) : une page qui sonde toutes les 2 s n'empile rien si le relais est
     lent ; une réponse ne dépasse jamais TAILLE_MAX.

    acces = Acces(lambda: (adresse, jeton))
    acces.lire("/v3/historique?serie=cpu&de=…", rappel)          rappel(code, donnees, erreur)  (fil de l'interface)
    acces.lire("/v3/processus", rappel, cle="liste")             None si une demande « liste » est déjà en vol
    acces.envoyer("/v3/processus/42/arreter", {"nom": …}, rappel)
    acces.supprimer("/v3/programmation/p-1234abcd", rappel, cle="prog_ordre")   (DELETE, J4 lot A1)
    code, d = en_dict(code, donnees, erreur)                     (code entier, dict avec « erreur » si besoin)
"""
import gzip
import json
import queue
import threading

from PySide6.QtCore import QObject, Qt, Signal

from . import client

DELAI_S = 10.0
DELAI_ORDRE_S = 15.0
FILS = 2
TAILLE_MAX = 16 * 1024 * 1024


def faire(relais, jeton, methode, chemin, corps=None, delai=DELAI_S):
    """(code, donnees, octets reçus) ; client.ErreurRelais si le relais est injoignable ou la réponse illisible.
    Sans Qt."""
    con = client.ouvrir(relais, delai)
    try:
        e = client.entetes(jeton)
        octets = None
        if corps is not None:
            octets = json.dumps(corps).encode("utf-8")
            e["Content-Type"] = "application/json"
        try:
            con.request(methode, chemin, body=octets, headers=e)
            rep = con.getresponse()
            brut = rep.read(TAILLE_MAX + 1)
        except Exception as ex:  # noqa: BLE001
            raise client._erreur_reseau(ex) from None
        n = len(brut)
        if rep.status in (401,):
            raise client.ErreurRelais("jeton", "Jeton refusé par le relais (Réglages › Connexion).", rep.status)
        if len(brut) > TAILLE_MAX:
            raise client.ErreurRelais("format", "Réponse du relais démesurée.")
        if "gzip" in (rep.getheader("Content-Encoding") or "").lower():
            try:
                brut = gzip.decompress(brut)
            except (OSError, EOFError):
                raise client.ErreurRelais("format", "Réponse compressée illisible.") from None
        try:
            donnees = json.loads(brut.decode("utf-8")) if brut else {}
        except ValueError:
            raise client.ErreurRelais("format", f"Réponse du relais illisible (code {rep.status}).") from None
        return rep.status, donnees, n
    finally:
        con.close()


def en_dict(code, donnees, erreur):
    """Réponse d'Acces -> (code entier, dict) : 0 = relais injoignable ou réponse illisible ; le dict porte
    « erreur » (phrase du relais pour 403 / 404 / 409, sinon la nôtre)."""
    if erreur is not None:
        return (code if isinstance(code, int) else 0), {"erreur": erreur}
    if not isinstance(donnees, dict):
        return 0, {"erreur": f"Réponse du relais illisible ({code})."}
    return int(code), donnees


class Acces(QObject):
    _fini = Signal(int, object)        # (numéro, (code, donnees, erreur))

    def __init__(self, conf, parent=None, faire_=faire):
        super().__init__(parent)
        self.conf = conf               # () -> (adresse, jeton)
        self._faire = faire_
        self._file = queue.Queue()
        self._rappels = {}
        self._cles = {}                # numéro -> clé « une demande en vol par clé »
        self._en_vol = set()           # clés en vol (fil de l'interface seulement)
        self._n = 0
        self.octets = 0                # octets reçus (mesure des données par heure)
        self._fils = []
        self._arret = threading.Event()
        self.nb_requetes = 0
        self._fini.connect(self._livrer, Qt.ConnectionType.QueuedConnection)

    def _demarrer(self):
        while len(self._fils) < FILS:
            t = threading.Thread(target=self._boucle, name=f"relais-v3-req{len(self._fils)}", daemon=True)
            self._fils.append(t)
            t.start()

    def lire(self, chemin, rappel, cle=None):
        return self._poser("GET", chemin, None, rappel, DELAI_S, cle)

    def envoyer(self, chemin, corps, rappel, delai=DELAI_ORDRE_S, cle=None):
        return self._poser("POST", chemin, corps, rappel, delai, cle)

    def supprimer(self, chemin, rappel, delai=DELAI_ORDRE_S, cle=None):
        """DELETE (suppression d'une tâche programmée) : même règle « une demande en vol par clé »."""
        return self._poser("DELETE", chemin, None, rappel, delai, cle)

    def en_vol(self, cle):
        return cle in self._en_vol

    def _poser(self, methode, chemin, corps, rappel, delai, cle=None):
        """Numéro de la demande ; None si une demande de la même clé est déjà en vol (rien n'est envoyé)."""
        if cle is not None:
            if cle in self._en_vol:
                return None
            self._en_vol.add(cle)
        self._n += 1
        self._rappels[self._n] = rappel
        if cle is not None:
            self._cles[self._n] = cle
        self.nb_requetes += 1
        self._demarrer()
        relais, jeton = self.conf()
        self._file.put((self._n, relais, jeton, methode, chemin, corps, delai))
        return self._n

    def _boucle(self):
        while not self._arret.is_set():
            tache = self._file.get()        # bloquant : aucun réveil au repos ; arreter() pose None
            if tache is None:
                return
            n, relais, jeton, methode, chemin, corps, delai = tache
            try:
                r = self._faire(relais, jeton, methode, chemin, corps, delai)
                code, d = r[0], r[1]
                self.octets += r[2] if len(r) > 2 else 0
                res = (code, d, None)
            except client.ErreurRelais as ex:
                res = (ex.code, None, ex.message)
            except Exception as ex:  # noqa: BLE001  jamais d'exception hors du fil
                res = (None, None, f"Requête impossible ({type(ex).__name__}).")
            if self._arret.is_set():
                return
            self._fini.emit(n, res)
            # le fil attend ensuite la requête suivante (parfois des heures) : il ne garde ni la dernière réponse
            # (r, d, res) ni la tâche (qui porte le jeton et le corps) ; preuve du lot A2, scratchpad/a2/preuve_acces.py
            tache = r = d = res = corps = jeton = relais = None

    def _livrer(self, n, res):
        self._en_vol.discard(self._cles.pop(n, None))
        rappel = self._rappels.pop(n, None)
        if rappel is not None:
            try:
                rappel(*res)
            except RuntimeError:       # page détruite pendant la demande (objet Qt supprimé)
                pass

    def arreter(self):
        self._arret.set()
        for _ in self._fils:
            self._file.put(None)
        self._rappels.clear()
        self._cles.clear()
        self._en_vol.clear()
