"""Terminal ssh intégré (J8, onglet Admin) : paramiko (client ssh en Python pur) + pyte (émulation VT100 / xterm).

- SessionSSH : connexion dans un fil (jamais dans le fil de l'interface), lecture du canal dans un fil, écriture par
  une file (un collage long ne bloque pas la fenêtre). Authentification : clé de Windows (~/.ssh/id_ed25519 puis
  id_rsa) si présente, sinon mot de passe (retenu dans keyring, service « Monitoring-ssh », seulement si Louis coche
  « retenir », et seulement après une connexion réussie). Clé d'hôte : premier contact → empreinte montrée et
  confirmation, puis gardée dans config.dossier()/ssh_hotes_connus ; clé changée → connexion refusée.
- Ecran : pyte.Screen + historique (défilement) + écran alternatif (vim, htop, less ; pyte 0.8 l'ignore).
- Terminal : widget peint (police à chasse fixe, couleurs du thème), affichage regroupé (au plus ~60 i/s, morceaux de
  32 Ko par image pour ne jamais geler), copier / coller, redimensionnement → taille du pty, curseur clignotant léger.
"""
import base64
import hashlib
import os
import queue
import socket
import threading
import time
import weakref
from collections import defaultdict, deque
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QMenu, QSizePolicy, QWidget

from . import config, theme

try:
    import paramiko
except Exception:   # noqa: BLE001  (paquet absent : la page le dit)
    paramiko = None
try:
    import pyte
    from pyte.screens import Margins, StaticDefaultDict
except Exception:   # noqa: BLE001
    pyte = None
try:
    import keyring
except Exception:   # noqa: BLE001
    keyring = None

HOTE = "100.64.0.10"
UTILISATEUR = "louis"
PORT = 22
SERVICE_KEYRING = "Monitoring-ssh"
FICHIER_HOTES = "ssh_hotes_connus"
DELAI_CONNEXION = 8
IMAGE_MS = 16                 # au plus ~60 images par seconde
OCTETS_PAR_IMAGE = 32 * 1024  # pyte est en Python pur : au-delà, la suite attend l'image suivante
SESSIONS = weakref.WeakSet()   # J10 lot I : sessions ouvertes, déconnectées par sortie.quitter()
HISTORIQUE = 3000             # lignes gardées pour le défilement


def cles_windows() -> List[Path]:
    ssh = Path.home() / ".ssh"
    return [ssh / "id_ed25519", ssh / "id_rsa"]


def empreinte(cle) -> str:
    """Empreinte au format d'OpenSSH (ssh-keygen -lf) : SHA256:base64 sans « = »."""
    return "SHA256:" + base64.b64encode(hashlib.sha256(cle.asbytes()).digest()).decode().rstrip("=")


def nom_hote(hote, port):
    return hote if int(port) == 22 else f"[{hote}]:{port}"


def chemin_hotes() -> Path:
    return config.dossier() / FICHIER_HOTES


def verifier_hote(hote, port, cle, chemin=None):
    """'connu' | 'inconnu' | 'change'."""
    chemin = Path(chemin) if chemin else chemin_hotes()
    hk = paramiko.HostKeys()
    if chemin.is_file():
        try:
            hk.load(str(chemin))
        except Exception:   # noqa: BLE001  fichier abîmé : traité comme vide
            hk = paramiko.HostKeys()
    connues = hk.lookup(nom_hote(hote, port))
    if not connues:
        return "inconnu"
    gardee = connues.get(cle.get_name())
    if gardee is None:
        return "inconnu" if not len(connues) else "change"
    return "connu" if gardee.asbytes() == cle.asbytes() else "change"


def types_connus(hote, port, chemin=None):
    chemin = Path(chemin) if chemin else chemin_hotes()
    hk = paramiko.HostKeys()
    try:
        if chemin.is_file():
            hk.load(str(chemin))
    except Exception:   # noqa: BLE001
        return []
    connues = hk.lookup(nom_hote(hote, port))
    return list(connues.keys()) if connues else []


def garder_hote(hote, port, cle, chemin=None):
    chemin = Path(chemin) if chemin else chemin_hotes()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    hk = paramiko.HostKeys()
    if chemin.is_file():
        try:
            hk.load(str(chemin))
        except Exception:   # noqa: BLE001
            hk = paramiko.HostKeys()
    hk.add(nom_hote(hote, port), cle.get_name(), cle)
    tmp = chemin.with_suffix(".tmp")
    hk.save(str(tmp))
    os.replace(tmp, chemin)


def cle_keyring(utilisateur, hote):
    return f"{utilisateur}@{hote}"


def lire_mdp(utilisateur, hote, kr=None):
    kr = kr if kr is not None else keyring
    if kr is None:
        return None
    try:
        return kr.get_password(SERVICE_KEYRING, cle_keyring(utilisateur, hote)) or None
    except Exception:   # noqa: BLE001
        return None


def garder_mdp(utilisateur, hote, mdp, kr=None) -> bool:
    kr = kr if kr is not None else keyring
    if kr is None:
        return False
    try:
        kr.set_password(SERVICE_KEYRING, cle_keyring(utilisateur, hote), mdp)
        return True
    except Exception:   # noqa: BLE001
        return False


def oublier_mdp(utilisateur, hote, kr=None):
    kr = kr if kr is not None else keyring
    if kr is None:
        return
    try:
        kr.delete_password(SERVICE_KEYRING, cle_keyring(utilisateur, hote))
    except Exception:   # noqa: BLE001
        pass


def charger_cle(chemin):
    """Clé privée sans phrase de passe, ou None (absente, protégée, illisible)."""
    if paramiko is None or not Path(chemin).is_file():
        return None
    try:
        if hasattr(paramiko.PKey, "from_path"):
            return paramiko.PKey.from_path(str(chemin))
        classe = paramiko.Ed25519Key if "ed25519" in Path(chemin).name else paramiko.RSAKey
        return classe.from_private_key_file(str(chemin))
    except Exception:   # noqa: BLE001  (PasswordRequiredException, format inconnu…)
        return None


# ---------------------------------------------------------------------------------------------- session
DELAI_VALIDATION = 180                    # s : validation Tailscale SSH « check » dans le navigateur


def lien_validation(texte):
    """Premier lien https://login.tailscale.com/… d'une bannière Tailscale SSH (aucun autre site n'est ouvert)."""
    import re
    m = re.search(r"https://login\.tailscale\.com/[A-Za-z0-9/_\-?=&.%]+", texte or "")
    return m.group(0) if m else None


class SessionSSH(QObject):
    """Une connexion ssh. Les signaux partent des fils et arrivent dans le fil de l'interface."""
    etat = Signal(str, str)               # (genre, message) : connexion | connecte | ferme | erreur
    hote_inconnu = Signal(str, str)       # (type de clé, empreinte) : demander confirmation, puis confirmer_hote()
    besoin_mdp = Signal(str)              # message (vide la première fois) : demander le mot de passe
    validation = Signal(str)              # 07/12 : lien https://login.tailscale.com/… à ouvrir (Tailscale SSH « check »)
    donnees = Signal()                    # des octets attendent dans la file de lecture

    def __init__(self, hote=None, port=PORT, utilisateur=UTILISATEUR, cles=None, chemin_hotes_=None, kr=None,
                 parent=None):
        super().__init__(parent)
        if hote is None:                      # 1.6 : le serveur réglé sur ce PC (adresse du relais)
            from .adresses import hote as hote_regle
            hote = hote_regle()
        self.hote, self.port, self.utilisateur = hote, int(port), utilisateur
        self.cles = cles                      # None = cles_windows()
        self.chemin_hotes = chemin_hotes_
        self.kr = kr
        self.transport = None
        self.canal = None
        self.taille = (80, 24)
        self._tampon = bytearray()
        self._verrou = threading.Lock()
        self._envoi = queue.Queue()
        self._cle_en_attente = None
        self._gen = 0                         # numéro de connexion : les fils d'une ancienne connexion se taisent
        self.connecte = False
        self.occupe = False
        self.mode_auth = ""                   # « clé id_ed25519 » | « mot de passe » (affiché)
        SESSIONS.add(self)

    # ---------------------------------------------------------------- connexion
    def _guetter_banniere(self, gen, t, fini):
        """Pendant l'authentification « none » : bannière de Tailscale SSH avec un lien de validation -> signal."""
        vu = None
        while not fini.wait(0.3):
            try:
                b = t.get_banner()
            except Exception:   # noqa: BLE001
                return
            if not b or b == vu:
                continue
            vu = b
            texte = b.decode("utf-8", "replace") if isinstance(b, bytes) else str(b)
            lien = lien_validation(texte)
            if lien and gen == self._gen:
                self._lien_vu = lien
                self.etat.emit("attente", "Tailscale demande une validation : ouvre le lien dans le navigateur "
                                          "(ouvert automatiquement), la connexion continue ensuite toute seule.")
                self.validation.emit(lien)

    def connecter(self, mdp=None, retenir=False):
        if self.occupe or self.connecte:
            return
        if paramiko is None:
            self.etat.emit("erreur", "Le paquet paramiko manque : reconstruis l'appli (1_construire.cmd).")
            return
        self.occupe = True
        self._gen += 1
        gen = self._gen
        self.etat.emit("connexion", f"Connexion à {self.utilisateur}@{self.hote}…")
        threading.Thread(target=self._connecter, args=(gen, mdp, retenir), daemon=True).start()

    def confirmer_hote(self, oui):
        """Réponse de Louis à l'empreinte du premier contact : la clé est gardée, puis on se reconnecte."""
        cle, self._cle_en_attente = self._cle_en_attente, None
        if not oui or cle is None:
            self.etat.emit("ferme", "Connexion annulée : clé du serveur non acceptée.")
            return
        try:
            garder_hote(self.hote, self.port, cle, self.chemin_hotes)
        except OSError as e:
            self.etat.emit("erreur", f"Clé du serveur non gardée ({e.strerror or e}).")
            return
        self.connecter()

    def _fin_echec(self, gen, t, genre, message):
        try:
            if t is not None:
                t.close()
        except Exception:   # noqa: BLE001
            pass
        if gen == self._gen:
            self.occupe = False
            self.etat.emit(genre, message)

    def _connecter(self, gen, mdp, retenir):
        cible = f"{self.hote}:{self.port}"
        t = None
        try:
            sock = socket.create_connection((self.hote, self.port), timeout=DELAI_CONNEXION)
        except socket.timeout:
            return self._fin_echec(gen, None, "erreur", f"Pas de réponse de {cible} en {DELAI_CONNEXION} s : serveur "
                                   "éteint, ou Tailscale déconnecté sur ce PC.")
        except ConnectionRefusedError:
            return self._fin_echec(gen, None, "erreur", f"Connexion refusée par {cible} : le service ssh du serveur "
                                   "est arrêté ? (page Serveur et ssh)")
        except OSError as e:
            return self._fin_echec(gen, None, "erreur", f"Serveur injoignable ({cible}) : {e.strerror or e}. "
                                   "Tailscale est-il connecté sur ce PC ?")
        try:
            t = paramiko.Transport(sock)
            t.banner_timeout = DELAI_CONNEXION
            connus = types_connus(self.hote, self.port, self.chemin_hotes)
            if connus:                    # demander d'abord le type de clé déjà gardé (pas de fausse alerte)
                so = t.get_security_options()
                so.key_types = tuple(k for k in so.key_types if k in connus) + \
                    tuple(k for k in so.key_types if k not in connus)
            t.start_client(timeout=DELAI_CONNEXION)
            cle = t.get_remote_server_key()
            verdict = verifier_hote(self.hote, self.port, cle, self.chemin_hotes)
            if verdict == "change":
                return self._fin_echec(gen, t, "erreur", "ATTENTION : la clé du serveur a changé depuis la dernière "
                                       "connexion. Connexion refusée (quelqu'un pourrait se faire passer pour le "
                                       f"serveur). Si le serveur a été réinstallé : supprime sa ligne dans "
                                       f"{self.chemin_hotes or chemin_hotes()}.")
            if verdict == "inconnu":
                self._cle_en_attente = cle
                self._fin_echec(gen, t, "attente", "Premier contact : vérifie l'empreinte du serveur.")
                if gen == self._gen:
                    self.hote_inconnu.emit(cle.get_name(), empreinte(cle))
                return
            # -- authentification
            note = ""
            # 07/12/2026 : depuis les PC de Louis, le port 22 du serveur est servi par Tailscale SSH (RunSSH), qui
            # identifie par le compte Tailscale et refuse tout mot de passe (« Mot de passe refusé » même avec le bon) :
            # on essaie d'abord l'authentification « none », acceptée par Tailscale SSH et refusée par OpenSSH.
            # En mode « check » (règle de Louis), Tailscale SSH envoie d'abord une bannière avec un lien de validation
            # puis attend (jusqu'à quelques minutes) qu'il soit ouvert dans le navigateur : on montre / ouvre ce lien
            # et on attend au plus DELAI_VALIDATION au lieu des 30 s par défaut (sinon : expiration, journal du serveur
            # « failed to fetch next SSH action … context deadline exceeded »).
            t.auth_timeout = DELAI_VALIDATION
            fini = threading.Event()
            threading.Thread(target=self._guetter_banniere, args=(gen, t, fini), daemon=True).start()
            self._lien_vu = None
            try:
                t.auth_none(self.utilisateur)
            except paramiko.AuthenticationException:
                pass
            finally:
                fini.set()
                t.auth_timeout = DELAI_CONNEXION
            if not t.is_authenticated() and self._lien_vu:
                return self._fin_echec(gen, t, "erreur", "Validation Tailscale pas faite à temps (ou refusée) : clique "
                                       "Connecter puis ouvre le lien proposé.")
            if t.is_authenticated():
                self.mode_auth = "Tailscale SSH, sans mot de passe"
            elif mdp is None:
                for chemin in (self.cles if self.cles is not None else cles_windows()):
                    k = charger_cle(chemin)
                    if k is None:
                        if Path(chemin).is_file():
                            note = f" (clé {Path(chemin).name} protégée par une phrase ou illisible : ignorée)"
                        continue
                    try:
                        t.auth_publickey(self.utilisateur, k)
                    except paramiko.AuthenticationException:
                        continue
                    if t.is_authenticated():
                        self.mode_auth = f"clé {Path(chemin).name}"
                        break
                if not t.is_authenticated():
                    retenu = lire_mdp(self.utilisateur, self.hote, self.kr)
                    if retenu:
                        try:
                            t.auth_password(self.utilisateur, retenu)
                            self.mode_auth = "mot de passe retenu"
                        except paramiko.BadAuthenticationType:
                            return self._fin_echec(gen, t, "erreur", "Le serveur refuse les mots de passe : il faut "
                                                   "une clé ssh (~/.ssh/id_ed25519) sur ce PC.")
                        except paramiko.AuthenticationException:
                            oublier_mdp(self.utilisateur, self.hote, self.kr)
                            self._fin_echec(gen, t, "attente", "Mot de passe retenu refusé : il a été oublié.")
                            if gen == self._gen:
                                self.besoin_mdp.emit("Le mot de passe retenu a été refusé (oublié) : tape-le.")
                            return
                if not t.is_authenticated():
                    self._fin_echec(gen, t, "attente", "Mot de passe nécessaire.")
                    if gen == self._gen:
                        self.besoin_mdp.emit("Pas de clé ssh utilisable sur ce PC" + note + " : mot de passe de "
                                             f"{self.utilisateur} sur le serveur.")
                    return
            else:
                try:
                    t.auth_password(self.utilisateur, mdp)
                except paramiko.BadAuthenticationType:
                    return self._fin_echec(gen, t, "erreur", "Le serveur refuse les mots de passe : il faut une clé "
                                           "ssh (~/.ssh/id_ed25519) sur ce PC.")
                except paramiko.AuthenticationException:
                    self._fin_echec(gen, t, "attente", "Mot de passe refusé.")
                    if gen == self._gen:
                        self.besoin_mdp.emit("Mot de passe refusé : réessaie.")
                    return
                self.mode_auth = "mot de passe"
                if retenir and garder_mdp(self.utilisateur, self.hote, mdp, self.kr):
                    self.mode_auth = "mot de passe (retenu par Windows)"
            # -- terminal
            canal = t.open_session(timeout=DELAI_CONNEXION)
            cols, lignes = self.taille
            canal.get_pty(term="xterm-256color", width=cols, height=lignes)
            canal.invoke_shell()
        except paramiko.SSHException as e:
            return self._fin_echec(gen, t, "erreur", f"Échange ssh impossible avec {cible} : {e}")
        except (socket.timeout, EOFError):
            return self._fin_echec(gen, t, "erreur", f"{cible} ne répond plus pendant la connexion.")
        except OSError as e:
            return self._fin_echec(gen, t, "erreur", f"Connexion coupée : {e.strerror or e}")
        if gen != self._gen:              # Déconnecter pendant la connexion
            t.close()
            return
        self.transport, self.canal = t, canal
        t.set_keepalive(30)
        self.connecte = True
        self.occupe = False
        self._envoi = queue.Queue()
        threading.Thread(target=self._lire, args=(gen, canal), daemon=True).start()
        threading.Thread(target=self._ecrire, args=(gen, canal, self._envoi), daemon=True).start()
        self.etat.emit("connecte", f"Connecté à {self.utilisateur}@{self.hote} ({self.mode_auth})")

    # ---------------------------------------------------------------- lecture / écriture
    def _lire(self, gen, canal):
        raison = "Session terminée par le serveur."
        try:
            while True:
                bloc = canal.recv(32768)
                if not bloc:
                    break
                with self._verrou:
                    vide = not self._tampon
                    self._tampon += bloc
                if vide:
                    self.donnees.emit()       # un seul signal par lot : l'affichage vide tout le tampon
        except Exception as e:   # noqa: BLE001
            raison = f"Connexion perdue ({type(e).__name__})."
        if gen == self._gen:
            self.connecte = False
            self._envoi.put(None)
            self.etat.emit("ferme", raison)

    def _ecrire(self, gen, canal, file):
        while True:
            d = file.get()
            if d is None or gen != self._gen:
                return
            try:
                canal.sendall(d)
            except Exception:   # noqa: BLE001  (la lecture signalera la fermeture)
                return

    def prendre(self, maximum=OCTETS_PAR_IMAGE) -> bytes:
        with self._verrou:
            d = bytes(self._tampon[:maximum])
            del self._tampon[:maximum]
            return d

    def reste(self) -> bool:
        with self._verrou:
            return bool(self._tampon)

    def envoyer(self, donnees: bytes):
        if self.connecte and donnees:
            self._envoi.put(bytes(donnees))

    def redimensionner(self, cols, lignes):
        self.taille = (cols, lignes)
        if self.connecte and self.canal is not None:
            try:
                self.canal.resize_pty(width=cols, height=lignes)
            except Exception:   # noqa: BLE001
                pass

    def deconnecter(self):
        self._gen += 1
        self.occupe = False
        etait = self.connecte
        self.connecte = False
        self._envoi.put(None)
        for o in (self.canal, self.transport):
            try:
                if o is not None:
                    o.close()
            except Exception:   # noqa: BLE001
                pass
        self.canal = self.transport = None
        with self._verrou:
            self._tampon.clear()
        self.etat.emit("ferme", "Déconnecté." if etait else "Connexion annulée.")


# ---------------------------------------------------------------------------------------------- écran
if pyte is not None:
    class Ecran(pyte.Screen):
        """pyte.Screen + historique des lignes sorties par le haut + écran alternatif (?47 / ?1047 / ?1049)."""

        def __init__(self, cols, lignes, historique=HISTORIQUE):
            super().__init__(cols, lignes)
            self.historique = deque(maxlen=historique)
            self.alterne = None             # (buffer, curseur) de l'écran principal pendant l'écran alternatif
            self.repondre = None            # fonction(str) : réponses du terminal (position du curseur, attributs)
            self.titre = ""

        def index(self):
            haut, bas = self.margins or Margins(0, self.lines - 1)
            if self.alterne is None and haut == 0 and self.cursor.y == bas:
                ligne = self.buffer[haut]
                self.historique.append([ligne[x] for x in range(self.columns)])
            super().index()

        def _alterner(self, oui):
            from copy import copy
            if oui and self.alterne is None:
                self.alterne = (self.buffer, copy(self.cursor))
                self.buffer = defaultdict(lambda: StaticDefaultDict(self.default_char))
                self.dirty.update(range(self.lines))
            elif not oui and self.alterne is not None:
                self.buffer, curseur = self.alterne
                self.alterne = None
                self.cursor.x, self.cursor.y = min(curseur.x, self.columns - 1), min(curseur.y, self.lines - 1)
                self.dirty.update(range(self.lines))

        def set_mode(self, *modes, **kwargs):
            if kwargs.get("private") and any(m in (47, 1047, 1049) for m in modes):
                self._alterner(True)
                modes = tuple(m for m in modes if m not in (47, 1047, 1049))
                if not modes:
                    return
            super().set_mode(*modes, **kwargs)

        def reset_mode(self, *modes, **kwargs):
            if kwargs.get("private") and any(m in (47, 1047, 1049) for m in modes):
                self._alterner(False)
                modes = tuple(m for m in modes if m not in (47, 1047, 1049))
                if not modes:
                    return
            super().reset_mode(*modes, **kwargs)

        def write_process_input(self, data):
            if self.repondre is not None:
                self.repondre(data)

        def set_title(self, param):
            self.titre = param

        def mode_prive(self, n):
            return (n << 5) in self.mode
else:   # pragma: no cover
    Ecran = None


# ---------------------------------------------------------------------------------------------- couleurs
NOMS = ["black", "red", "green", "brown", "blue", "magenta", "cyan", "white"]
# couleurs ANSI accordées au thème : celles d'Ensemble en sombre, un cran plus foncées en clair
ANSI_SOMBRE = ["#1b2140", "#ff6b81", "#5ee3a1", "#ffbf69", "#6f9bff", "#c792ff", "#5ad1e6", "#dee6ff",
               "#5c6690", "#ff8fa0", "#86f0bb", "#ffd596", "#9bbaff", "#d9b3ff", "#8ae6f5", "#ffffff"]
ANSI_CLAIR = ["#141a33", "#c8203f", "#0e7a4b", "#985a00", "#2f5bea", "#7a3fe0", "#0f7d93", "#5b6385",
              "#4b5373", "#d1334f", "#13915a", "#b86e00", "#3d6bff", "#8c46ff", "#1597b0", "#141a33"]


def couleur(nom, defaut, t):
    if nom == "default" or not nom:
        return defaut
    table = ANSI_SOMBRE if t["nom"] == "sombre" else ANSI_CLAIR
    if nom.startswith("bright") and nom[6:] in NOMS:
        return QColor(table[8 + NOMS.index(nom[6:])])
    if nom in NOMS:
        return QColor(table[NOMS.index(nom)])
    if len(nom) == 6:
        q = QColor("#" + nom)
        if q.isValid():
            return q
    return defaut


# ---------------------------------------------------------------------------------------------- clavier
def touche_vers_octets(touche, mods, texte_, appli_curseur=False) -> bytes:
    """Traduit une touche Qt en octets xterm (flèches, F1-F12, Ctrl+lettre, Alt+touche…)."""
    K = Qt.Key
    ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
    alt = bool(mods & Qt.KeyboardModifier.AltModifier)
    maj = bool(mods & Qt.KeyboardModifier.ShiftModifier)
    n_mod = 1 + (1 if maj else 0) + (2 if alt else 0) + (4 if ctrl else 0)
    fleches = {K.Key_Up: "A", K.Key_Down: "B", K.Key_Right: "C", K.Key_Left: "D", K.Key_Home: "H", K.Key_End: "F"}
    if touche in fleches:
        f = fleches[touche]
        if n_mod > 1:
            return f"\x1b[1;{n_mod}{f}".encode()
        return (f"\x1bO{f}" if appli_curseur else f"\x1b[{f}").encode()
    tilde = {K.Key_Insert: 2, K.Key_Delete: 3, K.Key_PageUp: 5, K.Key_PageDown: 6, K.Key_F5: 15, K.Key_F6: 17,
             K.Key_F7: 18, K.Key_F8: 19, K.Key_F9: 20, K.Key_F10: 21, K.Key_F11: 23, K.Key_F12: 24}
    if touche in tilde:
        return (f"\x1b[{tilde[touche]};{n_mod}~" if n_mod > 1 else f"\x1b[{tilde[touche]}~").encode()
    pf = {K.Key_F1: "P", K.Key_F2: "Q", K.Key_F3: "R", K.Key_F4: "S"}
    if touche in pf:
        return (f"\x1b[1;{n_mod}{pf[touche]}" if n_mod > 1 else f"\x1bO{pf[touche]}").encode()
    if touche in (K.Key_Return, K.Key_Enter):
        return b"\x1b\r" if alt else b"\r"
    if touche == K.Key_Backspace:
        return b"\x08" if ctrl else (b"\x1b\x7f" if alt else b"\x7f")
    if touche == K.Key_Tab:
        return b"\t"
    if touche == K.Key_Backtab:
        return b"\x1b[Z"
    if touche == K.Key_Escape:
        return b"\x1b"
    if ctrl and not alt:
        if K.Key_A <= touche <= K.Key_Z:
            return bytes([touche - K.Key_A + 1])
        speciaux = {K.Key_Space: 0, K.Key_At: 0, K.Key_BracketLeft: 27, K.Key_Backslash: 28,
                    K.Key_BracketRight: 29, K.Key_AsciiCircum: 30, K.Key_Underscore: 31, K.Key_Minus: 31}
        if touche in speciaux:
            return bytes([speciaux[touche]])
    if texte_:
        d = texte_.encode("utf-8")
        return (b"\x1b" + d) if alt and not ctrl else d
    return b""


# ---------------------------------------------------------------------------------------------- widget
class Terminal(QWidget):
    """Terminal peint. `session` : SessionSSH. Défilement à la molette (historique), Maj+Page haut / bas."""
    taille_change = Signal(int, int)        # (colonnes, lignes)

    PAD = 12

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)
        # testeur 04/12 n° 8 : Tab reste dans le shell (complétion) ; sortie au clavier indiquée ici
        self.setToolTip("Ctrl+Tab : sortir du terminal (Ctrl+Maj+Tab : revenir en arrière) ; "
                        "Échap aussi quand aucune session n'est ouverte")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(360, 220)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.police = theme.police_mono(13.5)
        fm = QFontMetricsF(self.police)
        self.cw = max(1.0, fm.horizontalAdvance("M"))
        self.ch = max(1.0, fm.lineSpacing())
        self.ascent = fm.ascent()
        self.cols, self.lignes = 80, 24
        self.ecran = Ecran(self.cols, self.lignes) if Ecran is not None else None
        self.flux = pyte.ByteStream(self.ecran) if Ecran is not None else None
        if self.ecran is not None:
            self.ecran.repondre = lambda s: self.session.envoyer(s.encode("utf-8"))
        self.decalage = 0                     # lignes d'historique remontées (0 = bas)
        self.selection = None                 # ((ligne, col), (ligne, col)) en coordonnées « totales »
        self._sel_debut = None
        self.curseur_visible = True
        self.images = 0                       # nombre d'images peintes (tests de regroupement)
        self._derniere_image = 0.0
        self._t_image = QTimer(self)
        self._t_image.setSingleShot(True)
        self._t_image.timeout.connect(self._digerer)
        self._t_clignote = QTimer(self)
        self._t_clignote.setInterval(560)
        self._t_clignote.timeout.connect(self._clignoter)
        self._t_taille = QTimer(self)
        self._t_taille.setSingleShot(True)
        self._t_taille.setInterval(120)       # pendant qu'on tire la fenêtre : une seule taille envoyée à la fin
        self._t_taille.timeout.connect(self._envoyer_taille)
        session.donnees.connect(self._arrivee)

    # ---------------------------------------------------------------- données
    def _arrivee(self):
        if self._t_image.isActive():
            return
        attente = IMAGE_MS / 1000.0 - (time.monotonic() - self._derniere_image)
        self._t_image.start(max(0, int(attente * 1000)))

    def _digerer(self):
        d = self.session.prendre()
        if d and self.flux is not None:
            self.flux.feed(d)
        self._derniere_image = time.monotonic()
        self.curseur_visible = True
        self.update()
        if self.session.reste():
            self._t_image.start(IMAGE_MS)

    def vider(self):
        """Tout traiter tout de suite (tests)."""
        while self.session.reste():
            self.flux.feed(self.session.prendre())
        self.update()

    def effacer(self):
        if self.ecran is not None:
            self.ecran.reset()
            self.ecran.historique.clear()
            self.ecran.alterne = None
        self.decalage = 0
        self.selection = None
        self.update()

    # ---------------------------------------------------------------- géométrie
    def _calculer_taille(self):
        cols = max(20, int((self.width() - 2 * self.PAD) // self.cw))
        lignes = max(5, int((self.height() - 2 * self.PAD) // self.ch))
        return cols, lignes

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cols, lignes = self._calculer_taille()
        if (cols, lignes) != (self.cols, self.lignes):
            self.cols, self.lignes = cols, lignes
            if self.ecran is not None:
                self.ecran.resize(lignes, cols)
            self.decalage = min(self.decalage, self._max_decalage())
            self._t_taille.start()

    def _envoyer_taille(self):
        self.session.redimensionner(self.cols, self.lignes)
        self.taille_change.emit(self.cols, self.lignes)

    def sizeHint(self):
        # hauteur souhaitée modeste : la page (QScrollArea, hauteur « pour la largeur ») ne défile pas pour rien ;
        # le terminal prend ensuite toute la place libre (Expanding)
        return QSize(int(80 * self.cw + 2 * self.PAD), 220)

    def _max_decalage(self):
        return len(self.ecran.historique) if self.ecran is not None else 0

    # ---------------------------------------------------------------- lignes affichées
    def _ligne_totale(self, n):
        """Ligne n de l'ensemble « historique + écran » : liste de pyte.Char (longueur = colonnes de l'écran)."""
        h = self.ecran.historique
        if n < len(h):
            return h[n]
        y = n - len(h)
        ligne = self.ecran.buffer[y]
        return [ligne[x] for x in range(self.ecran.columns)]

    def lignes_visibles(self):
        h = len(self.ecran.historique)
        debut = h - self.decalage
        return [(debut + i, self._ligne_totale(debut + i)) for i in range(self.ecran.lines)]

    def texte_ecran(self) -> str:
        """Texte visible (tests et « Tout copier »)."""
        if self.ecran is None:
            return ""
        return "\n".join("".join(c.data for c in l).rstrip() for _, l in self.lignes_visibles())

    # ---------------------------------------------------------------- dessin
    def paintEvent(self, e):
        self.images += 1
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fond = QColor(t["champ"])
        if t["nom"] == "sombre":
            fond = QColor(4, 7, 22, 205)
        p.setPen(QPen(t["puce_bord"], 1))
        p.setBrush(fond)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 16, 16)
        if self.ecran is None:
            p.setPen(t["discret"])
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Le paquet pyte manque : reconstruis l'appli.")
            p.end()
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setFont(self.police)
        texte_defaut, fond_defaut = t["texte"], None
        sel = self._selection_normalisee()
        zone = e.rect()
        for i, (n, ligne) in enumerate(self.lignes_visibles()):
            y = self.PAD + i * self.ch
            if y + self.ch < zone.top() or y > zone.bottom():
                continue
            x0 = 0
            while x0 < len(ligne):
                c0 = ligne[x0]
                cle = (c0.fg, c0.bg, c0.bold, c0.italics, c0.underscore, c0.strikethrough, c0.reverse,
                       self._dans_selection(sel, n, x0))
                x1 = x0 + 1
                if len(c0.data) == 1 and c0.data.isascii():     # morceau d'ASCII de même style, d'un seul trait
                    while x1 < len(ligne):
                        c = ligne[x1]
                        if len(c.data) != 1 or not c.data.isascii() or (c.fg, c.bg, c.bold, c.italics, c.underscore, c.strikethrough,
                                                    c.reverse, self._dans_selection(sel, n, x1)) != cle:
                            break
                        x1 += 1
                self._dessiner_morceau(p, t, ligne[x0:x1], x0, y, cle, texte_defaut, fond_defaut)
                x0 = x1
        # curseur (bloc léger qui clignote ; contour quand le terminal n'a pas le focus)
        cur = self.ecran.cursor
        if self.session.connecte and not cur.hidden and self.decalage == 0 and self.curseur_visible:
            r = QRectF(self.PAD + cur.x * self.cw, self.PAD + cur.y * self.ch, self.cw, self.ch)
            if self.hasFocus():
                q = QColor(t["bleu"])
                q.setAlphaF(.55)
                p.fillRect(r, q)
            else:
                p.setPen(QPen(t["bleu"], 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(r.adjusted(.5, .5, -.5, -.5))
        # repère de défilement
        if self.decalage > 0:
            total = len(self.ecran.historique) + self.ecran.lines
            h = self.height() - 2 * self.PAD
            haut = (len(self.ecran.historique) - self.decalage) / total * h
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            q = QColor(t["bleu"])
            q.setAlphaF(.55)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(q)
            p.drawRoundedRect(QRectF(self.width() - 7, self.PAD + haut, 4, max(18.0, self.ecran.lines / total * h)), 2, 2)
        p.end()

    def _dessiner_morceau(self, p, t, chars, x0, y, cle, texte_defaut, fond_defaut):
        fg_nom, bg_nom, gras, italique, souligne, barre, inverse, choisi = cle
        fg = couleur(fg_nom, texte_defaut, t)
        if gras and fg_nom in NOMS:                   # gras = couleur vive, comme les terminaux classiques
            fg = couleur("bright" + fg_nom, fg, t)
        bg = couleur(bg_nom, fond_defaut, t) if bg_nom != "default" else None
        if bg is not None and fg_nom in ("default", "white", "brightwhite", "black", "brightblack"):
            # texte neutre sur fond coloré : blanc ou encre selon la clarté du fond (lisible dans les deux thèmes)
            fg = QColor("#ffffff") if bg.lightness() < 150 else QColor("#141a33")
        if inverse:
            fg, bg = (bg if bg is not None else QColor(t["champ"]) if t["nom"] == "clair" else QColor("#050816")), fg
        if choisi:
            bg = QColor(t["bleu_vif"])
            bg.setAlphaF(.45)
        x = self.PAD + x0 * self.cw
        largeur = len(chars) * self.cw
        if bg is not None:
            p.fillRect(QRectF(x, y, largeur, self.ch), bg)
        txt = "".join(c.data for c in chars)
        if not txt.strip():
            return
        f = self.police
        if gras or italique or souligne or barre:
            from PySide6.QtGui import QFont
            f = QFont(self.police)
            f.setBold(gras)
            f.setItalic(italique)
            f.setUnderline(souligne)
            f.setStrikeOut(barre)
        p.setFont(f)
        p.setPen(fg)
        p.drawText(QPointF(x, y + self.ascent), txt)
        if f is not self.police:
            p.setFont(self.police)

    # ---------------------------------------------------------------- curseur
    def _clignoter(self):
        if not self.session.connecte:          # rien à faire clignoter : la minuterie s'arrête (CPU au repos)
            self._t_clignote.stop()
            self.curseur_visible = True
            return
        self.curseur_visible = not self.curseur_visible
        self._maj_curseur()

    def _maj_curseur(self):
        if self.ecran is None:
            return
        cur = self.ecran.cursor
        self.update(QRect(int(self.PAD + cur.x * self.cw) - 1, int(self.PAD + cur.y * self.ch) - 1,
                          int(self.cw) + 3, int(self.ch) + 3))

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.curseur_visible = True
        if self.session.connecte:
            self._t_clignote.start()
        self._maj_curseur()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self._t_clignote.stop()
        self.curseur_visible = True
        self._maj_curseur()

    def hideEvent(self, e):
        self._t_clignote.stop()
        super().hideEvent(e)

    # ---------------------------------------------------------------- clavier
    def focusNextPrevChild(self, suivant):
        return False                           # Tab va au shell (complétion), pas au widget suivant

    def keyPressEvent(self, e):
        K = Qt.Key
        mods = e.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        maj = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        touche = e.key()
        if ctrl and touche in (K.Key_Tab, K.Key_Backtab):      # testeur 04/12 n° 8 : sortie au clavier
            super().focusNextPrevChild(not maj and touche == K.Key_Tab)
            return
        if touche == K.Key_Escape and not self.session.connecte:
            super().focusNextPrevChild(True)
            return
        if ctrl and maj and touche == K.Key_C:
            self.copier()
            return
        if (ctrl and maj and touche == K.Key_V) or (ctrl and not maj and touche == K.Key_V) or \
                (maj and touche == K.Key_Insert):
            self.coller()
            return
        if ctrl and not maj and touche == K.Key_C and self.selection is not None:
            self.copier()                          # comme Windows Terminal : Ctrl+C copie s'il y a une sélection
            self.selection = None
            self.update()
            return
        if maj and touche in (K.Key_PageUp, K.Key_PageDown):
            self.defiler((self.lignes - 1) * (1 if touche == K.Key_PageUp else -1))
            return
        if not self.session.connecte:
            return
        d = touche_vers_octets(touche, mods, e.text(),
                               self.ecran is not None and self.ecran.mode_prive(1))
        if d:
            self.selection = None
            if self.decalage:
                self.decalage = 0
            self.session.envoyer(d)
            self.update()

    def inputMethodEvent(self, e):
        if e.commitString() and self.session.connecte:
            self.session.envoyer(e.commitString().encode("utf-8"))
        e.accept()

    # ---------------------------------------------------------------- défilement
    def defiler(self, n):
        avant = self.decalage
        self.decalage = max(0, min(self._max_decalage(), self.decalage + n))
        if self.decalage != avant:
            self.update()

    def wheelEvent(self, e):
        pas = e.angleDelta().y() / 120.0
        if self.ecran is not None and self.ecran.alterne is not None and self.session.connecte:
            # écran alternatif (less, man, htop…) : la molette envoie des flèches
            n = int(abs(pas) * 3)
            self.session.envoyer((b"\x1b[A" if pas > 0 else b"\x1b[B") * n)
        else:
            self.defiler(int(round(pas * 3)))
        e.accept()

    # ---------------------------------------------------------------- sélection, copier / coller
    def _case(self, pos):
        col = int(max(0, min(self.cols - 1, (pos.x() - self.PAD) // self.cw)))
        li = int(max(0, min(self.lignes - 1, (pos.y() - self.PAD) // self.ch)))
        return len(self.ecran.historique) - self.decalage + li, col

    def _selection_normalisee(self):
        if self.selection is None:
            return None
        a, b = self.selection
        return (a, b) if a <= b else (b, a)

    @staticmethod
    def _dans_selection(sel, n, x):
        if sel is None:
            return False
        (l0, c0), (l1, c1) = sel
        return (l0, c0) <= (n, x) <= (l1, c1)

    def mousePressEvent(self, e):
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if e.button() == Qt.MouseButton.LeftButton and self.ecran is not None:
            self._sel_debut = self._case(e.position())
            if self.selection is not None:
                self.selection = None
                self.update()
        elif e.button() == Qt.MouseButton.RightButton:
            self._menu(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._sel_debut is not None and e.buttons() & Qt.MouseButton.LeftButton:
            fin = self._case(e.position())
            if fin != self._sel_debut:
                self.selection = (self._sel_debut, fin)
                self.update()

    def mouseReleaseEvent(self, e):
        self._sel_debut = None

    def mouseDoubleClickEvent(self, e):
        """Double-clic : sélectionne le mot (adresse, chemin…)."""
        if self.ecran is None:
            return
        n, x = self._case(e.position())
        ligne = self._ligne_totale(n)
        sep = " \t\"'()[]{}<>|;,"
        if x >= len(ligne) or ligne[x].data in sep:
            return
        a = x
        while a > 0 and ligne[a - 1].data not in sep:
            a -= 1
        b = x
        while b < len(ligne) - 1 and ligne[b + 1].data not in sep:
            b += 1
        self.selection = ((n, a), (n, b))
        self.update()

    def texte_selection(self) -> str:
        sel = self._selection_normalisee()
        if sel is None or self.ecran is None:
            return ""
        (l0, c0), (l1, c1) = sel
        morceaux = []
        for n in range(l0, l1 + 1):
            ligne = self._ligne_totale(n)
            a = c0 if n == l0 else 0
            b = c1 if n == l1 else len(ligne) - 1
            morceaux.append("".join(c.data for c in ligne[a:b + 1]).rstrip())
        return "\n".join(morceaux)

    def copier(self):
        txt = self.texte_selection()
        if txt:
            QGuiApplication.clipboard().setText(txt)
        return txt

    def coller(self, txt=None):
        if txt is None:
            txt = QGuiApplication.clipboard().text()
        if not txt or not self.session.connecte:
            return
        txt = txt.replace("\r\n", "\r").replace("\n", "\r")
        d = txt.encode("utf-8")
        if self.ecran is not None and self.ecran.mode_prive(2004):      # collage « encadré » (bash, vim)
            d = b"\x1b[200~" + d + b"\x1b[201~"
        self.decalage = 0
        self.session.envoyer(d)

    def _menu(self, pos):
        m = QMenu(self)
        a_copier = m.addAction("Copier", self.copier)
        a_copier.setEnabled(self.selection is not None)
        a_coller = m.addAction("Coller", self.coller)
        a_coller.setEnabled(self.session.connecte and bool(QGuiApplication.clipboard().text()))
        m.addSeparator()
        m.addAction("Effacer l'écran", self.effacer)
        m.exec(pos)
