"""Session SSH du terminal 3.0 : connexion paramiko + écran pyte, vivante hors de toute page (règles dans __init__).

Repris de working/app/terminal_ssh.py (2.0), MÊMES secrets et MÊMES fichiers que la 2.0 (rien n'est dupliqué) :
  - clé d'hôte : <dossier des réglages>/ssh_hotes_connus (premier contact : empreinte montrée et confirmée ; clé
    changée : connexion refusée) ;
  - authentification : « none » d'abord (Tailscale SSH, avec lien de validation en mode « check »), puis clé de
    Windows (~/.ssh/id_ed25519, id_rsa), puis mot de passe retenu par keyring (service « Monitoring-ssh »), sinon
    demandé (retenu seulement si Louis coche « Retenir », et seulement après une connexion réussie).
Nouveau en 3.0 :
  - l'écran (pyte) et la digestion des octets sont DANS la session (une page cachée n'arrête rien) ;
  - aucun délai d'inactivité ; keepalive « keepalive@openssh.com » toutes les KEEPALIVE_S s (avec réponse attendue :
    un serveur muet depuis MUET_S s est SIGNALÉ, la session n'est pas fermée) + keepalive TCP ;
  - après une coupure : état « perdu », message daté écrit dans l'écran, reconnexion seulement par Louis.

    s = Session(Cible(hote, port, utilisateur), titre="Terminal 1")
    s.connecter() ; s.confirmer_hote(oui) ; s.donner_mdp(mdp, retenir) ; s.envoyer(b"ls\\r") ; s.redimensionner(c, l)
    s.deconnecter() ; s.etat (ETATS) ; s.message ; s.invite ; s.ecran ; s.commande_en_cours()
    signaux : change (état, message, invite, titre), ecran_change, validation(lien)
Python 3.9 (PC de Louis) : pas de syntaxe 3.10+.
"""
import base64
import hashlib
import os
import queue
import re
import socket
import threading
import time
from pathlib import Path
from typing import List, NamedTuple, Optional
from urllib.parse import urlparse

from PySide6.QtCore import QObject, QTimer, Signal

from .ecran import Ecran, Flux

try:
    import paramiko
except Exception:   # noqa: BLE001  (paquet absent : la page le dit)
    paramiko = None
try:
    import keyring
except Exception:   # noqa: BLE001
    keyring = None

HOTE_DEFAUT = "100.64.0.10"
UTILISATEUR = "louis"
SERVICE_KEYRING = "Monitoring-ssh"         # le même que la 2.0 : un mot de passe retenu sert aux deux
FICHIER_HOTES = "ssh_hotes_connus"         # le même fichier que la 2.0 (même dossier de réglages)
DELAI_CONNEXION = 8
DELAI_VALIDATION = 180                     # s : validation Tailscale SSH « check » dans le navigateur
KEEPALIVE_S = 20                           # un paquet toutes les 20 s : les box / NAT ne coupent pas une ligne muette
MUET_S = 60                                # keepalive sans réponse depuis 60 s : signalé (la session reste ouverte)
IMAGE_MS = 8                               # une digestion 8 ms après la précédente pendant un flot (essayé : 1 ms
                                           # affame les fils réseau, le Ctrl+C part plus tard)
BUDGET_S = 0.014                           # … de 14 ms au plus (pyte est en Python pur) : la boucle Qt garde la main
MORCEAU = 128                              # octets donnés à pyte d'un coup (le budget est vérifié entre deux)
# pyte digère ~30 Ko/s de `yes` et ~150 Ko/s de texte coloré sur ce serveur : garder plus d'octets en route ne sert
# à rien et retarde l'effet d'un Ctrl+C. Contre-pression : au-delà de TAMPON_HAUT, le fil de lecture ne lit plus le
# canal ; la fenêtre SSH (FENETRE_SSH) se remplit et le SERVEUR attend (comme devant un vrai terminal lent).
TAMPON_HAUT = 8 * 1024
TAMPON_BAS = 4 * 1024
FENETRE_SSH = 32 * 1024                    # 32 Ko par aller-retour : ~640 Ko/s à 50 ms de latence, plus que pyte
PAQUET_SSH = 16 * 1024
ETATS = ("neuf", "connexion", "attente", "connecte", "muet", "perdu", "erreur", "ferme")
OUVERTS = ("connecte", "muet")
_INVITE_SHELL = re.compile(r"[$#%] ?$")


class Cible(NamedTuple):
    hote: str
    port: int = 22
    utilisateur: str = UTILISATEUR
    cles: Optional[tuple] = None           # None = clés de Windows (~/.ssh/id_ed25519, id_rsa)
    chemin_hotes: Optional[str] = None     # None = <dossier des réglages>/ssh_hotes_connus
    kr: object = None                      # None = keyring du système (tests : faux keyring en mémoire)

    def texte(self):
        return f"{self.utilisateur}@{self.hote}" + (f":{self.port}" if int(self.port) != 22 else "")


def cible_par_defaut(conf=None):
    """Le serveur réglé sur ce PC : l'hôte de l'adresse du relais (comme la 2.0), port 22, compte louis."""
    hote = None
    try:
        hote = urlparse((conf or {}).get("relais") or "").hostname
    except ValueError:
        hote = None
    return Cible(hote or HOTE_DEFAUT)


def cles_windows() -> List[Path]:
    ssh = Path.home() / ".ssh"
    return [ssh / "id_ed25519", ssh / "id_rsa"]


def chemin_hotes_defaut() -> Path:
    from .. import reglages
    return reglages.dossier() / FICHIER_HOTES


def empreinte(cle) -> str:
    """Empreinte au format d'OpenSSH (ssh-keygen -lf) : SHA256:base64 sans « = »."""
    return "SHA256:" + base64.b64encode(hashlib.sha256(cle.asbytes()).digest()).decode().rstrip("=")


def nom_hote(hote, port):
    return hote if int(port) == 22 else f"[{hote}]:{port}"


def _hotes(chemin):
    hk = paramiko.HostKeys()
    if chemin.is_file():
        try:
            hk.load(str(chemin))
        except Exception:   # noqa: BLE001  fichier abîmé : traité comme vide
            hk = paramiko.HostKeys()
    return hk


def verifier_hote(hote, port, cle, chemin):
    """'connu' | 'inconnu' | 'change'."""
    connues = _hotes(Path(chemin)).lookup(nom_hote(hote, port))
    if not connues:
        return "inconnu"
    gardee = connues.get(cle.get_name())
    if gardee is None:
        return "inconnu" if not len(connues) else "change"
    return "connu" if gardee.asbytes() == cle.asbytes() else "change"


def types_connus(hote, port, chemin):
    connues = _hotes(Path(chemin)).lookup(nom_hote(hote, port))
    return list(connues.keys()) if connues else []


def garder_hote(hote, port, cle, chemin):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    hk = _hotes(chemin)
    hk.add(nom_hote(hote, port), cle.get_name(), cle)
    tmp = chemin.with_suffix(".tmp3")
    hk.save(str(tmp))
    os.replace(tmp, chemin)


class KeyringMemoire(object):
    """Faux keyring en mémoire, choisi par MONITORING_COFFRE_ESSAI=memoire (tests, mesures, captures) : le
    Gestionnaire d'identification réel n'est jamais touché pendant un essai."""

    def __init__(self):
        self.d = {}

    def get_password(self, service, nom):
        return self.d.get((service, nom))

    def set_password(self, service, nom, valeur):
        self.d[(service, nom)] = valeur

    def delete_password(self, service, nom):
        self.d.pop((service, nom), None)


_KR_ESSAI = KeyringMemoire()


def _kr(kr):
    if kr is not None:
        return kr
    if os.environ.get("MONITORING_COFFRE_ESSAI") == "memoire":
        return _KR_ESSAI
    return keyring


def lire_mdp(utilisateur, hote, kr=None):
    kr = _kr(kr)
    if kr is None:
        return None
    try:
        return kr.get_password(SERVICE_KEYRING, f"{utilisateur}@{hote}") or None
    except Exception:   # noqa: BLE001
        return None


def garder_mdp(utilisateur, hote, mdp, kr=None) -> bool:
    kr = _kr(kr)
    if kr is None:
        return False
    try:
        kr.set_password(SERVICE_KEYRING, f"{utilisateur}@{hote}", mdp)
        return True
    except Exception:   # noqa: BLE001
        return False


def oublier_mdp(utilisateur, hote, kr=None):
    kr = _kr(kr)
    if kr is None:
        return
    try:
        kr.delete_password(SERVICE_KEYRING, f"{utilisateur}@{hote}")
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


if paramiko is not None:
    class Transport(paramiko.Transport):
        """Transport dont le fil se réveille 1 fois par seconde au lieu de 10 quand rien n'arrive (paramiko : 0,1 s).
        Coût au repos mesuré : ≈ 0,45 % d'un cœur par session à 0,1 s ; une fermeture est vue en 1 s au plus."""
        _active_check_timeout = 1.0
else:   # pragma: no cover
    Transport = None


DELAI_TMUX = 5                             # s : réponse d'une commande tmux lancée à part (canal « exec »)
PREFIXE_TMUX = "monitoring-"
PREFIXE_SERVEUR = "monitoring-serveur-"    # sessions lancées par le serveur (reprise, « Lancer en Remote Control »)
# séparateur des champs de « tmux list-sessions -F » (une tabulation, rendue par tmux telle quelle)
FORMAT_LISTE = "\t".join(["#{session_name}", "#{session_created}", "#{session_attached}", "#{@nom}", "#{@pc}",
                          "#{pane_current_command}"])


def nom_pc():
    """Nom de ce PC (Windows : COMPUTERNAME), réduit à lettres, chiffres et « - »."""
    brut = os.environ.get("COMPUTERNAME") or socket.gethostname() or "pc"
    return re.sub(r"[^a-z0-9-]", "-", brut.lower())[:20].strip("-") or "pc"


def nom_unique(pc):
    """Nom tmux d'une session NEUVE : « monitoring-<pc>-<date courte><aléa> », jamais réutilisé."""
    import secrets
    return f"{PREFIXE_TMUX}{pc}-{time.strftime('%m%d%H%M%S')}{secrets.token_hex(2)}"


def _propre(nom):
    return re.sub(r"[^A-Za-z0-9_-]", "-", nom)[:60] or "monitoring"


def commande_tmux(nom, pc, titre="", neuve=True):
    """Rattache la session tmux `nom` ou la crée (-A). Neuve : pose @pc (PC d'origine, gardé ensuite) ; @nom (nom de
    l'onglet) si Louis l'a nommé."""
    import shlex
    if nom.startswith(PREFIXE_SERVEUR):
        # Session lancée PAR LE SERVEUR (discussion Claude) : seulement s'y rattacher, jamais la créer. Si elle s'est
        # arrêtée entre-temps, « new-session -A » aurait créé un shell vide à son nom, pris ensuite pour la discussion.
        return f"tmux attach-session -t ={_propre(nom)}"
    c = f"tmux new-session -A -s {_propre(nom)}"
    if neuve:
        c += f" \\; set-option -q @pc {shlex.quote(pc)}"
    if titre:
        c += f" \\; set-option -q @nom {shlex.quote(titre)}"
    return c


def executer(t, commande, delai=DELAI_TMUX):
    """(code, sortie) d'une commande lancée sur un canal « exec » à part ; réponse attendue `delai` s au plus
    (sinon (None, "")). Appelée hors du fil de l'interface."""
    try:
        c = t.open_session(timeout=DELAI_CONNEXION)
        c.exec_command(commande)
        # La réponse est complète à la FIN DU FLUX (EOF), pas au code de fin : certains serveurs (Tailscale SSH)
        # envoient le code de fin avant la sortie. S'arrêter au code de fin perdait la liste (« Aucune session »).
        fin = time.monotonic() + delai
        sortie = b""
        c.settimeout(0.05)
        while time.monotonic() < fin:
            try:
                bloc = c.recv(65536)
            except socket.timeout:
                continue
            if not bloc:                  # fin du flux : tout est reçu
                break
            sortie += bloc
        while not c.exit_status_ready() and time.monotonic() < fin:   # le code de fin peut suivre la fin du flux
            time.sleep(0.01)
        code = c.recv_exit_status() if c.exit_status_ready() else None
        c.close()
        return code, sortie.decode("utf-8", "replace")
    except Exception:   # noqa: BLE001  (exec refusé, connexion tombée)
        return None, ""


def tmux_present(t):
    return executer(t, "command -v tmux >/dev/null 2>&1")[0] == 0


def tmux_existe(t, nom):
    return executer(t, "tmux has-session -t " + _propre(nom))[0] == 0


def arreter_tmux(t, nom):
    """Arrête la session tmux `nom` (seulement sur demande confirmée de Louis). Vrai si la commande a réussi."""
    return executer(t, "tmux kill-session -t " + _propre(nom))[0] == 0


def nommer_tmux(t, nom, titre):
    import shlex
    return executer(t, f"tmux set-option -t {_propre(nom)} -q @nom {shlex.quote(titre)}")[0] == 0


def lister_tmux(t):
    """Sessions « monitoring-* » du serveur : [{nom, cree (s epoch), attaches, titre, pc, commande}], ou None si
    tmux ne répond pas. (Aucune session : liste vide.)"""
    import shlex
    code, sortie = executer(t, "tmux list-sessions -F " + shlex.quote(FORMAT_LISTE))
    if code is None:
        return None
    res = []
    for ligne in sortie.splitlines():
        champs = ligne.split("\t")
        if len(champs) < 6 or not champs[0].startswith(PREFIXE_TMUX):
            continue
        try:
            cree, attaches = int(champs[1]), int(champs[2])
        except ValueError:
            continue
        res.append({"nom": champs[0], "cree": cree, "attaches": attaches, "titre": champs[3], "pc": champs[4],
                    "commande": champs[5]})
    return sorted(res, key=lambda d: -d["cree"])


def lien_validation(texte):
    """Premier lien https://login.tailscale.com/… d'une bannière Tailscale SSH (aucun autre site n'est ouvert)."""
    m = re.search(r"https://login\.tailscale\.com/[A-Za-z0-9/_\-?=&.%]+", texte or "")
    return m.group(0) if m else None


def heure(t=None):
    return time.strftime("%H:%M", time.localtime(t if t is not None else time.time()))


# ------------------------------------------------------------------------------------------------ session
class Session(QObject):
    """Une session SSH + son écran. Vit dans le fil de l'interface ; les fils réseau ne lui parlent que par _du_fil."""
    change = Signal()                     # état, message, invite ou titre changé
    ecran_change = Signal()               # l'écran a changé (la vue repeint les lignes touchées)
    validation = Signal(str)              # lien https://login.tailscale.com/… à ouvrir (Tailscale SSH « check »)
    _du_fil = Signal(int, str, str, object)   # (génération, genre, message, objet) : fils réseau -> interface
    _donnees = Signal()                   # des octets attendent dans le tampon de lecture
    _fil_fini = Signal()                  # dernier geste de chaque fil : la session peut alors être détruite

    def __init__(self, cible, titre="", parent=None):
        super().__init__(parent)
        self.cible = cible
        self.titre = titre                # nom choisi par Louis (renommer) ; vide = titre du shell ou par défaut
        self.etat = "neuf"
        self.message = "Pas connecté."
        self.depuis = time.time()         # heure du dernier changement d'état
        self.invite = None                # None | ("hote", type, empreinte) | ("mdp", message)
        self.mode_auth = ""
        self.pc = nom_pc()                # PC d'origine (posé par le gestionnaire)
        self.nom_tmux = nom_unique(self.pc)   # nom tmux de CET onglet (neuf, ou celui d'une session retrouvée)
        self._connue = False              # déjà rattachée une fois : une reconnexion doit la RETROUVER
        self.annonce = None               # « ── session … retrouvée ── » : ligne d'état, jusqu'à la 1re frappe
        self.tmux = None                  # None : pas encore su ; True : session tmux ; False : tmux absent
        self.keepalive_s, self.muet_s = KEEPALIVE_S, MUET_S
        self.keepalives = 0               # réponses reçues (tests, diagnostic)
        self.taille = (80, 24)
        self.ecran = Ecran(80, 24) if Ecran is not None else None
        self.flux = Flux(self.ecran) if Ecran is not None else None
        if self.ecran is not None:
            self.ecran.repondre = lambda s: self.envoyer(s.encode("utf-8"))
            self.ecran.sur_titre = lambda _t: self.change.emit()
        self.transport = self.canal = None
        self._tampon = bytearray()
        self._verrou = threading.Condition()  # protège _tampon ; réveille le fil de lecture quand il se vide
        self._envoi = queue.Queue()
        self._arret = threading.Event()
        self._cle_en_attente = None
        self._lien_vu = None
        self._gen = 0                     # numéro de connexion : les messages d'une ancienne connexion sont ignorés
        self._t_image = QTimer(self)
        self._t_image.setSingleShot(True)
        self._t_image.timeout.connect(self._digerer)
        self._derniere_image = 0.0
        self._du_fil.connect(self._appliquer)
        # Fils de la session (connexion, lecture, écriture, veille, sondes, commandes tmux) : la session n'est
        # détruite (detruire_quand_libre) qu'une fois TOUS ses fils finis ; un fil ne touche donc jamais un objet Qt
        # détruit. Le compte baisse dans le fil de l'interface, à la réception du dernier signal du fil.
        self._fils = 0
        self._fils_verrou = threading.Lock()
        self._fils_liste = []
        self._a_detruire = False
        self._t_en_cours = None           # transport en cours d'ouverture (fermé par Déconnecter : le fil finit vite)
        self._fil_fini.connect(self._sur_fil_fini)
        self._donnees.connect(self._arrivee)

    # ---------------------------------------------------------------- fils et destruction
    def _lancer(self, cible, *args):
        """Lance `cible(*args)` dans un fil de la session (compté)."""
        with self._fils_verrou:
            self._fils += 1
            self._fils_liste = [t for t in self._fils_liste if t.is_alive()]
            t = threading.Thread(target=self._executer, args=(cible, args), daemon=True)
            self._fils_liste.append(t)
        t.start()
        return t

    def _executer(self, cible, args):
        try:
            cible(*args)
        finally:
            self._fil_fini.emit()             # dernier geste du fil : plus rien ne touche la session ensuite

    def _sur_fil_fini(self):
        with self._fils_verrou:
            self._fils -= 1
            libre = self._fils == 0
        if libre and self._a_detruire:
            self.deleteLater()

    def fils_actifs(self):
        with self._fils_verrou:
            return sum(1 for t in self._fils_liste if t.is_alive())

    def detruire_quand_libre(self):
        """Onglet fermé : la session sera détruite dès que son dernier fil aura fini (tout de suite s'il n'y en a
        plus). Appeler après deconnecter() : ses fils finissent alors vite."""
        self._a_detruire = True
        with self._fils_verrou:
            libre = self._fils == 0
        if libre:
            self.deleteLater()

    def attendre_fils(self, fin):
        """Sortie de l'appli : attend la fin des fils jusqu'à l'instant `fin` (time.monotonic)."""
        with self._fils_verrou:
            fils = list(self._fils_liste)
        for t in fils:
            t.join(max(0.0, fin - time.monotonic()))

    # ---------------------------------------------------------------- lecture de l'état
    @property
    def ouverte(self):
        return self.etat in OUVERTS

    @property
    def occupee(self):
        return self.etat in ("connexion", "attente")

    def nom(self):
        """Nom de l'onglet : choisi par Louis, sinon titre posé par le shell (claude le pose), sinon le défaut."""
        return self.titre or (self.ecran.titre.strip() if self.ecran is not None else "") or "Terminal"

    def commande_en_cours(self):
        """Vrai si fermer couperait autre chose qu'un shell qui attend : session ouverte et, au curseur, pas une invite
        de shell (« …$ », « …# », « …% »), ou écran plein (vim, htop…). Prudent : dans le doute, vrai (claude, python,
        sudo… n'ont pas cette invite)."""
        if not self.ouverte:
            return False
        if self.ecran is None or self.ecran.alterne is not None:
            return True
        c = self.ecran.cursor
        avant = "".join(ch.data for ch in self.ecran.ligne(c.y)[:c.x]).rstrip()
        return not (avant and _INVITE_SHELL.search(avant))

    # ---------------------------------------------------------------- SEUL endroit qui écrit l'état
    def _poser(self, etat, message, invite=None):
        self.etat, self.message, self.invite = etat, message, invite
        self.depuis = time.time()
        self.change.emit()

    def _appliquer(self, gen, genre, message, objet):
        """Messages des fils réseau (et des méthodes de la session) : seul endroit qui change l'état."""
        if gen != self._gen:                         # connexion abandonnée : ses fils se taisent…
            if genre == "connecte":                  # … et un transport arrivé trop tard est fermé (0 connexion)
                for o in objet[:2]:
                    try:
                        o.close()
                    except Exception:   # noqa: BLE001
                        pass
            return
        if genre == "connecte":
            t, canal, existait = objet
            self.transport, self.canal = t, canal
            self._arret = threading.Event()
            self._envoi = queue.Queue()
            self._lancer(self._lire, gen, canal, self._arret)
            self._lancer(self._ecrire, gen, canal, self._envoi)
            self._lancer(self._veiller, gen, t, self._arret)
            if self.ecran is not None:
                # tmux dessine sur l'écran alternatif ; ici on le garde sur l'écran principal : les lignes qui sortent
                # par le haut vont dans l'historique de la vue (molette), comme sans tmux
                self.ecran.alterne_permis = not self.tmux
            # tmux redessine tout l'écran au rattachement : l'annonce n'est pas écrite DANS l'écran (elle serait
            # effacée) ; la ligne d'état de la page la montre jusqu'à la première frappe
            if self.tmux and existait:
                self.annonce = f"── session « {self.nom()} » retrouvée ──"
            elif self.tmux and self._connue:
                self.annonce = f"── session « {self.nom()} » introuvable sur le serveur (arrêtée) : session neuve ──"
            else:
                self.annonce = None
            self._connue = bool(self.tmux)
            self._poser("connecte", f"Connecté à {self.cible.texte()} ({self.mode_auth}) depuis {heure()} · " +
                        (("session retrouvée" if existait else "session neuve") + f" (tmux « {self.nom_tmux} »)."
                         if self.tmux else
                         "tmux absent : shell normal, perdu à la coupure (sur le serveur : sudo apt install tmux)."))
        elif genre == "muet":
            if self.etat == "connecte":
                self._poser("muet", f"Le serveur ne répond plus depuis {heure(time.time() - self.muet_s)} (réseau ?). "
                                    "La session reste ouverte : elle reprend seule si le réseau revient.")
        elif genre == "revenu":
            self.keepalives += 1
            if self.etat == "muet":
                self._poser("connecte", f"Connecté à {self.cible.texte()} ({self.mode_auth}) · réseau revenu à "
                                        f"{heure()}.")
        elif genre == "fin":                         # fin du canal : shell terminé, ou connexion coupée
            perdu = objet == "perdu"
            self.vider()                             # les derniers octets reçus s'affichent avant la note
            self._fermer_reseau()
            self._noter(("Connexion perdue à " if perdu else "Session terminée à ") + heure() + " : " + message)
            suite = (f" Reconnecter retrouve la session tmux « {self.nom_tmux} »." if self.tmux else
                     " Reconnecter ouvre un NOUVEAU shell (pas de tmux).")
            self._poser("perdu" if perdu else "ferme",
                        (f"Connexion perdue à {heure()} : {message}{suite}"
                         if perdu else f"Session terminée à {heure()} : {message}"))
        elif genre == "tmux_arrete":
            self.deconnecter()
            self._noter(f"Session tmux « {self.nom_tmux} » arrêtée à {heure()}" if not message else
                        f"La session tmux « {self.nom_tmux} » n'a pas pu être arrêtée")
        elif genre == "hote":
            self._cle_en_attente = objet
            self._poser("attente", "Premier contact : vérifie l'empreinte du serveur.",
                        ("hote", objet.get_name(), empreinte(objet)))
        elif genre == "mdp":
            self._poser("attente", "Mot de passe nécessaire.", ("mdp", message))
        elif genre == "lien":
            self._poser("connexion", "Tailscale demande une validation : ouvre le lien (ouvert dans le navigateur), "
                                     "la connexion continue ensuite toute seule.")
            self.validation.emit(message)
        elif genre in ("erreur", "connexion", "ferme"):
            self._poser(genre, message)

    # ---------------------------------------------------------------- actions (fil de l'interface)
    def connecter(self, mdp=None, retenir=False):
        """Ouvre (ou rouvre) la session. Sans effet si elle est ouverte ou en cours de connexion."""
        if self.ouverte or self.etat == "connexion":
            return
        if paramiko is None:
            self._appliquer(self._gen, "erreur", "Le paquet paramiko manque : reconstruis l'appli.", None)
            return
        self._fermer_reseau()
        self._gen += 1
        gen = self._gen
        if self.etat in ("perdu", "ferme") and self.ecran is not None:
            self._noter(f"Reconnexion à {heure()}")
        self._appliquer(gen, "connexion", f"Connexion à {self.cible.texte()}…", None)
        self._lancer(self._connecter, gen, mdp, retenir)

    def confirmer_hote(self, oui):
        """Réponse de Louis à l'empreinte du premier contact : la clé est gardée, puis on se reconnecte."""
        cle, self._cle_en_attente = self._cle_en_attente, None
        if not oui or cle is None:
            self._appliquer(self._gen, "ferme", "Connexion annulée : clé du serveur non acceptée.", None)
            return
        try:
            garder_hote(self.cible.hote, self.cible.port, cle, self._chemin_hotes())
        except OSError as e:
            self._appliquer(self._gen, "erreur", f"Clé du serveur non gardée ({e.strerror or e}).", None)
            return
        self.connecter()

    def donner_mdp(self, mdp, retenir=False):
        if mdp:
            self.connecter(mdp=mdp, retenir=retenir)

    def annuler_invite(self):
        self._cle_en_attente = None
        self._appliquer(self._gen, "ferme", "Connexion annulée.", None)

    def deconnecter(self):
        """Fermeture voulue par Louis (Déconnecter, Fermer l'onglet, sortie de l'appli)."""
        etait = self.ouverte
        self._gen += 1                                # les fils de la connexion se taisent
        self._fermer_reseau()
        if etait:
            self._noter(f"Déconnecté à {heure()}")
        self._poser("ferme", f"Déconnecté à {heure()}." if etait else "Pas connecté.")

    def arreter_et_deconnecter(self):
        """Arrête la session tmux de l'onglet (claude compris) puis se déconnecte. Seulement après confirmation.
        La commande part dans un fil (le fil de l'interface ne touche pas le réseau) ; la fin arrive par _du_fil."""
        t, gen = self.transport, self._gen
        if t is None or not self.tmux or not self.ouverte:
            self.deconnecter()
            return

        def fil():
            ok = arreter_tmux(t, self.nom_tmux)
            self._dire(gen, "tmux_arrete", "" if ok else "échec")
        self._lancer(fil)

    def nommer_sur_serveur(self):
        """Pose @nom (nom de l'onglet) sur la session tmux, dans un fil ; sans effet hors connexion (posé au
        prochain rattachement par commande_tmux)."""
        t = self.transport
        if t is not None and self.tmux and self.ouverte and self.titre:
            self._lancer(nommer_tmux, t, self.nom_tmux, self.titre)

    def envoyer(self, donnees):
        if self.ouverte and donnees:
            self._envoi.put(bytes(donnees))

    def redimensionner(self, cols, lignes):
        """Taille de l'écran ET du pty (la vue regroupe les appels pendant qu'on tire la fenêtre)."""
        cols, lignes = max(2, int(cols)), max(2, int(lignes))
        if (cols, lignes) == self.taille:
            return
        self.taille = (cols, lignes)
        if self.ecran is not None:
            self.ecran.resize(lignes, cols)
            self.ecran.dirty.update(range(lignes))
        if self.ouverte and self.canal is not None:
            try:
                self.canal.resize_pty(width=cols, height=lignes)
            except Exception:   # noqa: BLE001  (la lecture signalera une coupure)
                pass

    # ---------------------------------------------------------------- écran
    def _noter(self, texte):
        """Ligne de l'appli dans l'écran (gris), ex. « ── Connexion perdue à 14:02 : … ── »."""
        if self.flux is None:
            return
        self.vider()
        self.flux.feed(f"\x1b[0m\r\n\x1b[90m── {texte} ──\x1b[0m\r\n".encode("utf-8"))
        self.ecran_change.emit()

    def _arrivee(self):
        if self._t_image.isActive():
            return
        attente = IMAGE_MS / 1000.0 - (time.monotonic() - self._derniere_image)
        self._t_image.start(max(0, int(attente * 1000)))

    def _digerer(self):
        """Donne à pyte ce qui attend, par morceaux, pendant BUDGET_S au plus ; la suite à l'image suivante."""
        debut = time.perf_counter()
        while self.flux is not None and time.perf_counter() - debut < BUDGET_S:
            d = self.prendre(MORCEAU)
            if not d:
                break
            self.flux.feed(d)
        self._derniere_image = time.monotonic()
        self.ecran_change.emit()
        if self.reste():
            self._t_image.start(IMAGE_MS)

    def vider(self):
        """Digère tout ce qui attend, tout de suite (avant une note, tests)."""
        while self.reste() and self.flux is not None:
            self.flux.feed(self.prendre())
        self.ecran_change.emit()

    def prendre(self, maximum=MORCEAU):
        with self._verrou:
            d = bytes(self._tampon[:maximum])
            del self._tampon[:maximum]
            if len(self._tampon) <= TAMPON_BAS:
                self._verrou.notify_all()            # le fil de lecture peut relire le canal
            return d

    def taille_tampon(self):
        with self._verrou:
            return len(self._tampon)

    def reste(self):
        with self._verrou:
            return bool(self._tampon)

    def texte_ecran(self):
        if self.ecran is None:
            return ""
        return "\n".join("".join(c.data for c in self.ecran.ligne(y)).rstrip() for y in range(self.ecran.lines))

    # ---------------------------------------------------------------- réseau (fils)
    def _chemin_hotes(self):
        return Path(self.cible.chemin_hotes) if self.cible.chemin_hotes else chemin_hotes_defaut()

    @staticmethod
    def _couper(t):
        """Ferme un transport et sa socket TOUT DE SUITE (shutdown : le serveur voit le départ sans attendre que le fil
        du transport se réveille)."""
        if t is None:
            return
        try:
            t.sock.shutdown(socket.SHUT_RDWR)
        except Exception:   # noqa: BLE001  (déjà fermée)
            pass
        try:
            t.close()
        except Exception:   # noqa: BLE001
            pass

    def _fermer_reseau(self):
        t_en_cours, self._t_en_cours = self._t_en_cours, None
        if t_en_cours is not None and t_en_cours is not self.transport:   # connexion en cours : le fil finit vite
            self._couper(t_en_cours)
        self._arret.set()
        with self._verrou:
            self._verrou.notify_all()                # le fil de lecture en contre-pression s'arrête tout de suite
        self._envoi.put(None)
        try:
            if self.canal is not None:
                self.canal.close()
        except Exception:   # noqa: BLE001
            pass
        self._couper(self.transport)
        self.canal = self.transport = None

    def _dire(self, gen, genre, message="", objet=None):
        self._du_fil.emit(gen, genre, message, objet)   # la session vit tant qu'un de ses fils tourne

    def _echec(self, gen, t, genre, message, objet=None):
        try:
            if t is not None:
                t.close()
        except Exception:   # noqa: BLE001
            pass
        self._dire(gen, genre, message, objet)

    def _guetter_banniere(self, gen, t, fini):
        """Pendant l'authentification « none » : bannière Tailscale SSH avec un lien de validation -> signal."""
        vu = None
        while not fini.wait(0.3):
            try:
                b = t.get_banner()
            except Exception:   # noqa: BLE001
                return
            if not b or b == vu:
                continue
            vu = b
            lien = lien_validation(b.decode("utf-8", "replace") if isinstance(b, bytes) else str(b))
            if lien:
                self._lien_vu = lien
                self._dire(gen, "lien", lien)

    def _connecter(self, gen, mdp, retenir):
        c = self.cible
        lieu = f"{c.hote}:{c.port}"
        t = None
        try:
            sock = socket.create_connection((c.hote, int(c.port)), timeout=DELAI_CONNEXION)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except socket.timeout:
            return self._echec(gen, None, "erreur", f"Pas de réponse de {lieu} en {DELAI_CONNEXION} s : serveur "
                               "éteint, ou Tailscale déconnecté sur ce PC.")
        except ConnectionRefusedError:
            return self._echec(gen, None, "erreur", f"Connexion refusée par {lieu} : le service ssh du serveur est "
                               "arrêté ? (onglet Système)")
        except OSError as e:
            return self._echec(gen, None, "erreur", f"Serveur injoignable ({lieu}) : {e.strerror or e}. Tailscale "
                               "est-il connecté sur ce PC ?")
        hotes = self._chemin_hotes()
        try:
            t = Transport(sock, default_window_size=FENETRE_SSH, default_max_packet_size=PAQUET_SSH)
            self._t_en_cours = t
            t.banner_timeout = DELAI_CONNEXION
            connus = types_connus(c.hote, c.port, hotes)
            if connus:                    # demander d'abord le type de clé déjà gardé (pas de fausse alerte)
                so = t.get_security_options()
                so.key_types = tuple(k for k in so.key_types if k in connus) + \
                    tuple(k for k in so.key_types if k not in connus)
            t.start_client(timeout=DELAI_CONNEXION)
            cle = t.get_remote_server_key()
            verdict = verifier_hote(c.hote, c.port, cle, hotes)
            if verdict == "change":
                return self._echec(gen, t, "erreur", "ATTENTION : la clé du serveur a changé depuis la dernière "
                                   "connexion. Connexion refusée (quelqu'un pourrait se faire passer pour le serveur). "
                                   f"Si le serveur a été réinstallé : supprime sa ligne dans {hotes}.")
            if verdict == "inconnu":
                return self._echec(gen, t, "hote", "", cle)
            # -- authentification : « none » (Tailscale SSH), clés de Windows, mot de passe retenu, mot de passe tapé
            note = ""
            t.auth_timeout = DELAI_VALIDATION
            fini = threading.Event()
            self._lien_vu = None
            self._lancer(self._guetter_banniere, gen, t, fini)
            try:
                t.auth_none(c.utilisateur)
            except paramiko.AuthenticationException:
                pass
            finally:
                fini.set()
                t.auth_timeout = DELAI_CONNEXION
            if not t.is_authenticated() and self._lien_vu:
                return self._echec(gen, t, "erreur", "Validation Tailscale pas faite à temps (ou refusée) : "
                                   "Reconnecter, puis ouvre le lien proposé.")
            if t.is_authenticated():
                self.mode_auth = "Tailscale SSH"
            elif mdp is None:
                for chemin in (c.cles if c.cles is not None else cles_windows()):
                    k = charger_cle(chemin)
                    if k is None:
                        if Path(chemin).is_file():
                            note = f" (clé {Path(chemin).name} protégée par une phrase ou illisible : ignorée)"
                        continue
                    try:
                        t.auth_publickey(c.utilisateur, k)
                    except paramiko.AuthenticationException:
                        continue
                    if t.is_authenticated():
                        self.mode_auth = f"clé {Path(chemin).name}"
                        break
                if not t.is_authenticated():
                    retenu = lire_mdp(c.utilisateur, c.hote, c.kr)
                    if retenu:
                        try:
                            t.auth_password(c.utilisateur, retenu)
                            self.mode_auth = "mot de passe retenu"
                        except paramiko.BadAuthenticationType:
                            return self._echec(gen, t, "erreur", "Le serveur refuse les mots de passe : il faut une "
                                               "clé ssh (~/.ssh/id_ed25519) sur ce PC.")
                        except paramiko.AuthenticationException:
                            oublier_mdp(c.utilisateur, c.hote, c.kr)
                            return self._echec(gen, t, "mdp", "Le mot de passe retenu a été refusé (oublié) : tape-le.")
                if not t.is_authenticated():
                    return self._echec(gen, t, "mdp", "Pas de clé ssh utilisable sur ce PC" + note +
                                       f" : mot de passe de {c.utilisateur} sur le serveur.")
            else:
                try:
                    t.auth_password(c.utilisateur, mdp)
                except paramiko.BadAuthenticationType:
                    return self._echec(gen, t, "erreur", "Le serveur refuse les mots de passe : il faut une clé ssh "
                                       "(~/.ssh/id_ed25519) sur ce PC.")
                except paramiko.AuthenticationException:
                    return self._echec(gen, t, "mdp", "Mot de passe refusé : réessaie.")
                self.mode_auth = "mot de passe"
                if retenir and garder_mdp(c.utilisateur, c.hote, mdp, c.kr):
                    self.mode_auth = "mot de passe retenu par Windows"
            # -- terminal : la session tmux de l'onglet si tmux existe sur le serveur (la session survit aux coupures
            # et à la fermeture de l'onglet), sinon le shell normal
            self.tmux = tmux_present(t)
            existait = self.tmux and tmux_existe(t, self.nom_tmux)
            canal = t.open_session(timeout=DELAI_CONNEXION)
            cols, lignes = self.taille
            canal.get_pty(term="xterm-256color", width=cols, height=lignes)
            if self.tmux:
                canal.exec_command(commande_tmux(self.nom_tmux, self.pc, self.titre, neuve=not existait))
            else:
                canal.invoke_shell()
        except paramiko.SSHException as e:
            return self._echec(gen, t, "erreur", f"Échange ssh impossible avec {lieu} : {e}")
        except (socket.timeout, EOFError):
            return self._echec(gen, t, "erreur", f"{lieu} ne répond plus pendant la connexion.")
        except OSError as e:
            return self._echec(gen, t, "erreur", f"Connexion coupée : {e.strerror or e}")
        if gen != self._gen:              # Déconnecter pendant la connexion
            t.close()
            return
        self._dire(gen, "connecte", "", (t, canal, existait))

    def _lire(self, gen, canal, arret):
        """Lit le canal jusqu'à sa fin. Bloque sans rien consommer quand rien n'arrive (pas de délai).
        Contre-pression : tant que le tampon dépasse TAMPON_HAUT, le fil ne lit plus (attente réveillée par prendre(),
        revérifiée toutes les 0,5 s, finie avec la connexion) : la fenêtre SSH se remplit et le serveur attend."""
        raison, perdu = "la connexion a été fermée (réseau coupé ou serveur).", True
        try:
            while True:
                with self._verrou:
                    while len(self._tampon) > TAMPON_HAUT and gen == self._gen and not arret.is_set():
                        self._verrou.wait(0.5)
                if gen != self._gen or arret.is_set():
                    return
                with self._verrou:
                    place = max(1024, TAMPON_HAUT - len(self._tampon))
                bloc = canal.recv(place)
                if not bloc:
                    break
                with self._verrou:
                    vide = not self._tampon
                    self._tampon += bloc
                if vide:                             # un seul signal par lot : la digestion vide tout le tampon
                    self._donnees.emit()
            if canal.exit_status_ready() and canal.recv_exit_status() != -1:     # -1 : fermé sans code (coupure)
                raison, perdu = f"le shell s'est terminé (code {canal.recv_exit_status()}).", False
        except Exception as e:   # noqa: BLE001
            raison = f"réseau coupé ({type(e).__name__})."
        self._dire(gen, "fin", raison, "perdu" if perdu else "termine")

    def _ecrire(self, gen, canal, file):
        while True:
            d = file.get()
            if d is None or gen != self._gen:
                return
            try:
                canal.sendall(d)
            except Exception:   # noqa: BLE001  (la lecture signalera la fermeture)
                return

    def _veiller(self, gen, t, arret):
        """Keepalive : une demande « keepalive@openssh.com » (réponse attendue) toutes les keepalive_s secondes.
        Sans réponse depuis muet_s : « muet » signalé une fois ; réponse revenue : « revenu ». Ne ferme jamais rien."""
        en_vol = {"depuis": None, "signale": False}

        def sonder():
            try:
                t.global_request("keepalive@openssh.com", wait=True)   # rend quand le serveur répond (ou fin)
            except Exception:   # noqa: BLE001
                return
            en_vol["depuis"] = None
            if t.is_active() and gen == self._gen:
                en_vol["signale"] = False
                self._dire(gen, "revenu")

        while not arret.wait(self.keepalive_s):
            if gen != self._gen or not t.is_active():
                return
            if en_vol["depuis"] is None:
                en_vol["depuis"] = time.monotonic()
                self._lancer(sonder)
            elif time.monotonic() - en_vol["depuis"] >= self.muet_s and not en_vol["signale"]:
                en_vol["signale"] = True
                self._dire(gen, "muet")
