"""Verrou de construction partagé entre les PC (lot O, 07/12/2026).

Demande de Louis : « je veux juste cliquer sur mettre a jour dans l'app ». Les deux PC (pc-fixe, pc-portable) peuvent
cliquer en même temps : un seul doit construire. Le verrou est un petit fichier JSON sur le partage
(working\\construction.verrou) : {"pc", "pid", "debut", "heure"}. Il est PRIS par construire_exe.py lui-même (donc
aussi par 1_construire.cmd, le secours), rafraîchi toutes les minutes pendant la construction (« heure ») et RENDU à
la fin (succès ou échec).

Périmé (repris par le suivant) si :
  - « heure » (dernier signe de vie) a plus de PERIME_S (30 min) : PC éteint, fenêtre tuée, réseau coupé ;
  - « debut » a plus de MAX_S (2 h) : construction bloquée qui rafraîchit encore ;
  - même PC et son PID n'existe plus : construction de CE PC interrompue (reprise immédiate) ;
  - fichier illisible (écriture coupée) et vieux de plus de PERIME_S.
Python 3.9, sans dépendance (embarqué dans MiseAJour.exe et importé par construire_exe.py).
"""
import json
import os
import socket
import time
from typing import Callable, Optional, Tuple

NOM = "construction.verrou"
PERIME_S = 30 * 60
MAX_S = 2 * 3600
RAFRAICHIR_S = 60


def nom_pc():
    return (os.environ.get("COMPUTERNAME") or socket.gethostname() or "?").lower()


def pid_vivant(pid):
    """Le processus `pid` existe-t-il sur CE PC ?"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def lire(chemin):
    """dict du verrou ; {} si le fichier existe mais est illisible ; None s'il n'existe pas."""
    try:
        with open(chemin, encoding="utf-8") as f:
            info = json.load(f)
        return info if isinstance(info, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {} if os.path.exists(chemin) else None


def est_perime(info, maintenant, pc_ici=None, vivant=pid_vivant, age_fichier=None):
    """Vrai si le verrou `info` (lu par lire()) peut être repris. age_fichier : âge du fichier en s (illisible)."""
    if info is None:
        return True
    if not info:                                           # illisible : on ne juge que par l'âge du fichier
        return age_fichier is None or age_fichier > PERIME_S
    try:
        heure = float(info.get("heure", info.get("debut", 0)))
        debut = float(info.get("debut", heure))
    except (TypeError, ValueError):
        return True
    if maintenant - heure > PERIME_S or maintenant - debut > MAX_S:
        return True
    pc_ici = (pc_ici or nom_pc()).lower()
    if str(info.get("pc", "")).lower() == pc_ici and not vivant(info.get("pid")):
        return True
    return False


def _age(chemin, maintenant):
    try:
        return maintenant - os.path.getmtime(chemin)
    except OSError:
        return None


def _ecrire_neuf(chemin, info):
    """Création exclusive (O_EXCL : sur un partage SMB, CREATE_NEW) ; FileExistsError si déjà pris."""
    fd = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(info, f)


def prendre(chemin, pc=None, pid=None, horloge=time.time, vivant=pid_vivant):
    # type: (str, Optional[str], Optional[int], Callable[[], float], Callable) -> Tuple[bool, Optional[dict]]
    """(True, None) si pris ; (False, info du détenteur) sinon. Un verrou périmé est mis de côté puis repris (si
    deux PC le reprennent en même temps, O_EXCL n'en laisse passer qu'un)."""
    pc = (pc or nom_pc()).lower()
    pid = os.getpid() if pid is None else pid
    for _essai in range(3):
        t = horloge()
        info = {"pc": pc, "pid": pid, "debut": t, "heure": t,
                "lisible": time.strftime("%d/%m/%Y %H:%M", time.localtime(t))}
        try:
            _ecrire_neuf(chemin, info)
            return True, None
        except FileExistsError:
            pass
        actuel = lire(chemin)
        if actuel is None:
            continue                                       # rendu entre-temps : on réessaie
        if not est_perime(actuel, t, pc, vivant, _age(chemin, t)):
            return False, actuel
        # périmé : écarté sous un nom propre à CE PC, puis relu (correction 6 : entre la lecture et le renommage,
        # un autre PC a pu reprendre le verrou ; on aurait alors écarté SON verrou tout neuf)
        ecarte = f"{chemin}.perime.{pc}.{pid}"
        try:
            os.replace(chemin, ecarte)
        except FileNotFoundError:
            continue
        except OSError:
            return False, actuel
        vu = lire(ecarte)
        if vu != actuel:                                   # ce n'était plus le verrou jugé périmé : on le remet
            if _remettre(ecarte, chemin):
                return False, vu or {}
            return False, lire(chemin) or vu or {}
    return False, lire(chemin) or {}


def _remettre(ecarte, chemin):
    """Remet un verrou écarté par erreur, SANS écraser un verrou créé entre-temps (Windows : rename refuse une cible
    existante ; ailleurs : lien dur exclusif). Vrai si remis."""
    try:
        if os.name == "nt":
            os.rename(ecarte, chemin)
        else:
            os.link(ecarte, chemin)
            os.remove(ecarte)
        return True
    except OSError:
        return False


def a_moi(info, pc, pid):
    return bool(info) and str(info.get("pc", "")).lower() == pc.lower() and str(info.get("pid")) == str(pid)


def rafraichir(chemin, pc=None, pid=None, horloge=time.time):
    """Met « heure » à jour si le verrou est toujours le nôtre ; vrai si fait."""
    pc = (pc or nom_pc()).lower()
    pid = os.getpid() if pid is None else pid
    info = lire(chemin)
    if not a_moi(info, pc, pid):
        return False
    info["heure"] = horloge()
    tmp = chemin + "." + pc + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(info, f)
        os.replace(tmp, chemin)
        return True
    except OSError:
        return False


def rendre(chemin, pc=None, pid=None):
    """Retire le verrou s'il est le nôtre (jamais celui d'un autre PC) ; vrai si retiré."""
    pc = (pc or nom_pc()).lower()
    pid = os.getpid() if pid is None else pid
    if not a_moi(lire(chemin), pc, pid):
        return False
    try:
        os.remove(chemin)
        return True
    except OSError:
        return False


def texte(info, maintenant=None):
    """« pc-fixe depuis 14:05 (il y a 6 min) » pour les messages."""
    if not info:
        return "un autre PC (verrou illisible)"
    try:
        debut = float(info.get("debut", 0))
    except (TypeError, ValueError):
        return str(info.get("pc", "un autre PC"))
    maintenant = time.time() if maintenant is None else maintenant
    minutes = max(0, int((maintenant - debut) // 60))
    return f"{info.get('pc', 'un autre PC')} depuis {time.strftime('%H:%M', time.localtime(debut))} " \
           f"(il y a {minutes} min)"
