"""Connexion au relais v3 (Monitoring 3.0, J2 lot A, 24/12/2026). Sans Qt : testable seul.

Contrat serveur : ~/Projet/monitoring/working/jalons/J11_v3/depart.md et tension_servs/work/v3/monitoring_v3.py.
  GET /v3/flux        seule route lue par l'appli. HTTP/1.1 chunked, une ligne JSON par envoi, gzip EN FLUX (un seul
                      flux gzip pour toute la connexion, Z_SYNC_FLUSH après chaque ligne) : 1er envoi complet
                      (clé « _flux »), puis seulement les clés changées ; {"_battement": t} toutes les 10 s si rien ne
                      change ; {"_fin": "..."} avant une coupure voulue par le relais (client trop lent).

Règles toujours vraies (fondations du lot A) :
  1. Le réseau ne passe JAMAIS dans le fil de l'interface : tout ce module tourne dans un fil à part (Connexion).
  2. Aucune différence n'est sautée : les messages sont remis dans l'ordre, un par un, à `recevoir` ; à la moindre
     anomalie (ligne illisible, coupure, silence > 18 s), la connexion est abandonnée et la suivante repart d'un état
     COMPLET : le 1er envoi du flux (« _flux ») ; un flux qui ne commence pas par lui est rejeté. Pas de lecture de
     /v3/instantane en plus (même contenu, octets en double à chaque reprise). On n'applique jamais une différence
     sur un état incertain.
  3. Les essais de reconnexion s'espacent (1, 2, 4, 8, 15 s, plafond 15 s, ± 20 %) et ne s'arrêtent jamais ;
     « Réessayer » réveille tout de suite.
  4. Le jeton ne sort jamais de ce module : ni dans un message, ni dans une exception, ni dans un journal.
"""
import http.client
import json
import os
import random
import re
import socket
import threading
import zlib
from typing import Callable, Optional
from urllib.parse import urlsplit

DELAI_CONNEXION_S = 8.0       # établir la connexion / recevoir les en-têtes du flux
DELAI_SILENCE_S = 18.0        # aucun octet du flux pendant 18 s (battement : 10 s) -> connexion morte
DELAIS_REPRISE_S = (1, 2, 4, 8, 15)
LIGNE_MAX = 8 * 1024 * 1024   # une ligne de flux plus grande = anomalie (jamais vu : ~20 Ko)

ENTETE_APPAREIL = "X-Monitoring-Appareil"
ENTETE_VERSION = "X-Monitoring-Version"
ENTETE_UTILISATEUR = "X-Monitoring-Utilisateur"
_HORS_NOM = re.compile(r"[^a-z0-9._-]")
_HORS_VERSION = re.compile(r"[^A-Za-z0-9 ._()+-]")


class ErreurRelais(Exception):
    """genre ∈ hors_ligne | delai | jeton | http | format | occupe ; message lisible par Louis (jamais le jeton)."""

    def __init__(self, genre, message, code=None):
        super().__init__(message)
        self.genre = genre
        self.message = message
        self.code = code


# ------------------------------------------------------------------ signature (lot P de la 2.0, mêmes en-têtes)
def _filtrer_nom(texte, longueur=64):
    return _HORS_NOM.sub("-", str(texte or "").strip().lower()).strip("-")[:longueur]


def signature(version=None, environ=None):
    """En-têtes qui disent au relais quel PC et quelle version l'appellent (comme la 2.0)."""
    env = os.environ if environ is None else environ
    if version is None:
        from . import VERSION as version
    try:
        hote = socket.gethostname()
    except OSError:
        hote = ""
    sig = {ENTETE_APPAREIL: _filtrer_nom(env.get("COMPUTERNAME") or hote) or "inconnu",
           ENTETE_VERSION: _HORS_VERSION.sub("-", str(version))[:40].strip() or "inconnue"}
    utilisateur = _filtrer_nom(env.get("USERNAME") or "")
    if utilisateur:
        sig[ENTETE_UTILISATEUR] = utilisateur
    return sig


def entetes(jeton):
    e = signature()
    e.update({"Authorization": "Bearer " + (jeton or "").strip(), "Accept": "application/json",
              "Accept-Encoding": "gzip"})
    return e


# ------------------------------------------------------------------ transport
def decouper_adresse(relais):
    """(https ?, hôte, port) d'une adresse de relais (« 100.x.y.z:8095 », « http://… »). ErreurRelais si illisible."""
    base = (relais or "").strip()
    if not base:
        raise ErreurRelais("hors_ligne", "Aucune adresse de relais réglée (Réglages › Connexion).")
    if not base.startswith(("http://", "https://")):
        base = "http://" + base
    try:
        u = urlsplit(base)
        port = u.port
    except ValueError:
        raise ErreurRelais("hors_ligne", "Adresse du relais illisible (Réglages › Connexion).") from None
    if not u.hostname:
        raise ErreurRelais("hors_ligne", "Adresse du relais illisible (Réglages › Connexion).")
    https = u.scheme == "https"
    return https, u.hostname, port or (443 if https else 80)


def ouvrir(relais, delai):
    https, hote, port = decouper_adresse(relais)
    cls = http.client.HTTPSConnection if https else http.client.HTTPConnection
    return cls(hote, port, timeout=delai)


def _erreur_reseau(ex):
    if isinstance(ex, ErreurRelais):
        return ex
    if isinstance(ex, socket.timeout):
        return ErreurRelais("delai", "Le relais ne répond plus (délai dépassé).")
    if isinstance(ex, ConnectionRefusedError):
        return ErreurRelais("hors_ligne", "Relais injoignable (connexion refusée).")
    if isinstance(ex, (socket.gaierror, OSError, http.client.HTTPException)):
        return ErreurRelais("hors_ligne", "Relais injoignable (réseau coupé ou serveur éteint).")
    return ErreurRelais("format", f"Réponse du relais illisible ({type(ex).__name__}).")


def _verifier_statut(rep):
    if rep.status == 200:
        return
    if rep.status in (401, 403):
        raise ErreurRelais("jeton", "Jeton refusé par le relais (Réglages › Connexion).", rep.status)
    if rep.status == 503:
        raise ErreurRelais("occupe", "Relais occupé (trop de clients sur le flux).", rep.status)
    if rep.status == 404:
        raise ErreurRelais("http", "Ce relais ne connaît pas les routes v3 (relais trop ancien).", rep.status)
    raise ErreurRelais("http", f"Le relais a répondu {rep.status}.", rep.status)


class DecodeurFlux:
    """Octets du corps de /v3/flux (déjà sans le découpage chunked) -> messages JSON complets, dans l'ordre.
    Un seul flux gzip pour toute la connexion : le décompresseur garde son état d'un morceau à l'autre ; une ligne
    coupée entre deux morceaux est gardée jusqu'à son « \\n »."""

    def __init__(self, compresse):
        self.z = zlib.decompressobj(31) if compresse else None
        self.reste = b""

    def pousser(self, octets):
        try:
            data = self.z.decompress(octets) if self.z is not None else octets
        except zlib.error:
            raise ErreurRelais("format", "Flux compressé illisible.") from None
        self.reste += data
        if len(self.reste) > LIGNE_MAX:
            raise ErreurRelais("format", "Ligne du flux démesurée.")
        *lignes, self.reste = self.reste.split(b"\n")
        messages = []
        for ligne in lignes:
            if not ligne.strip():
                continue
            try:
                m = json.loads(ligne.decode("utf-8"))
            except ValueError:
                raise ErreurRelais("format", "Ligne du flux illisible.") from None
            if not isinstance(m, dict):
                raise ErreurRelais("format", "Ligne du flux illisible (pas un objet).")
            messages.append(m)
        return messages


def classer(message):
    """(genre, données) d'un message du flux : complet | diff | battement | fin. Clés « _… » retirées des données."""
    if "_fin" in message:
        return "fin", {"raison": str(message.get("_fin"))[:200]}
    if "_flux" in message:
        return "complet", {k: v for k, v in message.items() if not k.startswith("_")}
    if "_battement" in message and len(message) == 1:
        return "battement", {}
    return "diff", {k: v for k, v in message.items() if not k.startswith("_")}


# ------------------------------------------------------------------ fil de connexion
class Connexion:
    """Fil réseau : instantané, puis flux gardé ouvert ; reconnexion avec délai qui grandit.

    recevoir(genre, données) : appelé dans CE fil, dans l'ordre, pour chaque message (genre : complet | diff |
                               battement | fin). L'appelant le fait passer au fil de l'interface (signal Qt).
    signaler(etat, info)     : etat ∈ connexion | en_ligne | hors_ligne ; info = {genre, message, prochain_essai_s,
                               essais} (jamais le jeton).
    """

    def __init__(self, relais, jeton, recevoir: Callable, signaler: Callable,
                 delais=DELAIS_REPRISE_S, silence_s=DELAI_SILENCE_S, hasard=None):
        self.relais, self._jeton = relais, jeton
        self.recevoir, self.signaler = recevoir, signaler
        self.delais, self.silence_s = tuple(delais), silence_s
        self.hasard = hasard if hasard is not None else random.Random()
        self._arret = threading.Event()
        self._reveil = threading.Event()
        self._verrou = threading.Lock()
        self._sock = None     # socket du flux en cours (gardée : http.client la détache de la connexion)
        self._fil: Optional[threading.Thread] = None
        # compteurs (lus par les mesures et les tests ; écrits par le fil seulement)
        self.octets_recus = 0
        self.messages_recus = 0
        self.connexions_reussies = 0
        self.essais_rates = 0

    def __repr__(self):   # jamais le jeton, même dans une trace
        return f"<Connexion {self.relais!r}>"

    # ---- pilotage (depuis le fil de l'interface)
    def demarrer(self):
        if self._fil is None:
            self._fil = threading.Thread(target=self._boucle, name="relais-v3", daemon=True)
            self._fil.start()

    def reessayer(self):
        """Essai tout de suite (bouton « Réessayer ») ; sans effet si la connexion est vivante."""
        self._reveil.set()

    def arreter(self, attente_s=3.0):
        self._arret.set()
        self._reveil.set()
        self._fermer()
        if self._fil is not None:
            self._fil.join(timeout=attente_s)
        return self._fil is None or not self._fil.is_alive()

    def couper(self):
        """Coupe la connexion en cours (essais, changement de réglages) : la boucle repart d'un état complet."""
        self._fermer()

    def _fermer(self):
        with self._verrou:
            sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    # ---- boucle (fil réseau)
    def _boucle(self):
        rang = 0
        while not self._arret.is_set():
            self.signaler("connexion", {"essais": rang})
            arrivee_en_ligne = False
            try:
                arrivee_en_ligne = self._une_connexion()
                erreur = ErreurRelais("hors_ligne", "Le relais a fermé le flux.")
            except Exception as ex:  # noqa: BLE001  toute erreur -> hors ligne, jamais d'exception hors du fil
                erreur = _erreur_reseau(ex)
            if self._arret.is_set():
                return
            if arrivee_en_ligne:
                rang = 0          # coupure après une connexion vivante : on repart du plus petit délai
            else:
                self.essais_rates += 1
            delai = self.delais[min(rang, len(self.delais) - 1)]
            if erreur.genre == "jeton":
                delai = self.delais[-1]   # un jeton refusé ne se répare pas seul : on ne martèle pas le relais
            delai = round(delai * (0.8 + 0.4 * self.hasard.random()), 1)
            rang += 1
            self.signaler("hors_ligne", {"genre": erreur.genre, "message": erreur.message,
                                         "prochain_essai_s": delai, "essais": rang})
            self._reveil.clear()
            self._reveil.wait(delai)

    def _une_connexion(self):
        """Flux jusqu'à la coupure ; son 1er envoi est l'état complet. True si on a été en ligne (complet reçu)."""
        con = ouvrir(self.relais, DELAI_CONNEXION_S)
        en_ligne = False
        sock = rep = None
        try:
            con.connect()
            sock = con.sock
            with self._verrou:
                self._sock = sock
            if self._arret.is_set():
                return False
            con.request("GET", "/v3/flux", headers=entetes(self._jeton))
            rep = con.getresponse()
            _verifier_statut(rep)
            sock.settimeout(self.silence_s)
            decodeur = DecodeurFlux("gzip" in (rep.getheader("Content-Encoding") or "").lower())
            while not self._arret.is_set():
                try:
                    morceau = rep.read1(65536)
                except socket.timeout:
                    raise ErreurRelais("delai", f"Aucune nouvelle du relais depuis {int(self.silence_s)} s.") \
                        from None
                if not morceau:
                    return en_ligne
                self.octets_recus += len(morceau)
                for message in decodeur.pousser(morceau):
                    genre, donnees = classer(message)
                    self.messages_recus += 1
                    if genre == "complet" and not en_ligne:
                        en_ligne = True
                        self.connexions_reussies += 1
                        self.recevoir(genre, donnees)
                        self.signaler("en_ligne", {})
                        continue
                    if not en_ligne:
                        raise ErreurRelais("format", "Le flux n'a pas commencé par un état complet.")
                    self.recevoir(genre, donnees)
            return en_ligne
        finally:
            with self._verrou:
                self._sock = None
            if rep is not None:
                rep.close()
            con.close()
            if sock is not None:
                sock.close()
