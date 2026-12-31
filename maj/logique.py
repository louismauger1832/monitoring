"""Logique de MiseAJour.exe (J10 lot I, 05/12/2026), sans interface : testable hors Windows.

Retour de Louis : « le bouton mettre à jour ne marche pas car il ne ferme pas le monitoring.exe en arrière-plan. De
plus, je voudrais un affichage tkinter pour la màj et sa progression. »

Étapes (même résultat que 2_installer.cmd) :
  1) attente de la fermeture de Monitoring (PID, puis Monitoring.exe par nom) ; après DELAI_FORCE s : taskkill /F ;
  2) rangement de l'ancienne version : %LOCALAPPDATA%\\Programs\\Monitoring → %LOCALAPPDATA%\\Monitoring\\anciennes\\
     Monitoring_<date> (jamais de suppression) ;
  3) copie depuis le partage, avec progression réelle (fichiers, octets, nom du fichier) ; en cas d'échec : la copie
     partielle est rangée (Monitoring_echec_<date>) et l'ancienne version remise en place ;
  4) raccourcis Bureau et menu Démarrer (win32com si présent, sinon PowerShell) ;
  5) relance de Monitoring.
Tout ce qui touche le système passe par `Systeme` (remplacé par un faux dans les tests). Les événements partent par
`rapporter(evt)` (tuples, voir EVENEMENTS) : l'interface les met dans une file et les lit par after().
Python 3.9 : pas de « X | None ».

Lot O (07/12/2026) : Louis : « à noter que le taskkill monitoring doit se faire seul » : il ne ferme JAMAIS Monitoring
lui-même. Fermeture : demande propre (fichier quitter.demande lu par l'appli, qui sort par sortie.quitter) et attente
du PID ; après DELAI_FORCE s : taskkill /F /PID <pid> puis /F /IM Monitoring.exe s'il en reste (plusieurs tours) ;
enfin Monitoring.exe doit être LIBÉRÉ (ouvrable en écriture) avant le rangement, sinon nouvel arrêt forcé et réessais.
Pas de « /T » : MiseAJour.exe est un enfant de Monitoring (lancé par lui) et un navigateur ouvert depuis l'appli peut
l'être aussi ; /T les tuerait. /IM Monitoring.exe ne vise que ce nom exact (jamais MiseAJour.exe).
La construction (lot O) est dans construction.py ; ici : l'installation seule.
"""
import errno
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from typing import Callable, List, Optional, Tuple

PARTAGE = r"\\100.64.0.10\Projet\monitoring\final\executable"
NOM_EXE = "Monitoring.exe"
DELAI_FORCE = 8.0             # s laissées à la sortie propre avant l'arrêt forcé (sortie.quitter : 2 s au plus)
DELAI_APRES_FORCE = 6.0       # s laissées à Windows pour finir le processus tué (par tour)
TOURS_FORCE = 3               # tours d'arrêt forcé avant d'abandonner (Réessayer en refait)
DELAI_FICHIER = 15.0          # s d'attente de la libération du fichier Monitoring.exe
DEMANDE = "quitter.demande"   # lot O : fichier de demande de sortie propre, lu par l'appli toutes les 2 s
MORCEAU = 1024 * 1024         # copie par morceaux de 1 Mo (progression réelle sur les gros fichiers)
REGISTRE = "installations.log"  # lot P : final\\executable\\installations.log sur le partage (quel PC, quelle version)

ETAPES = ["Fermeture de Monitoring",
          "Rangement de l'ancienne version",
          "Copie de la nouvelle version",
          "Raccourcis Bureau et menu Démarrer",
          "Relance de Monitoring"]
POIDS = [0.08, 0.04, 0.80, 0.04, 0.04]          # part de chaque étape dans la barre de progression
EVENEMENTS = """
("etape", i, etat, detail)       etat : en_cours | fait | attention | erreur
("progres", fraction, detail)    fraction de la barre totale (0..1), detail : texte sous la barre
("erreur", titre, detail)        message à afficher avec « Réessayer » / « Fermer »
("fin", message)                 mise à jour réussie
"""


# ---------------------------------------------------------------------------------------------- registre (lot P)
def nom_machine(environ=None, hote=None):
    """Nom du PC en minuscules, seuls [a-z0-9._-], 64 car. max (même règle que app/client.signature_appareil)."""
    env = os.environ if environ is None else environ
    if hote is None:
        try:
            hote = socket.gethostname()
        except OSError:
            hote = ""
    t = re.sub(r"[^a-z0-9._-]", "-", str(env.get("COMPUTERNAME") or hote or "").strip().lower()).strip("-")[:64]
    return t or "inconnu"


def noter_registre(chemin, texte, quand=None):
    """Ajoute « <texte> le JJ/MM/AAAA HH:MM » à la fin de installations.log (partage). Ne lève JAMAIS : un partage
    injoignable ou en lecture seule ne doit pas faire échouer une installation ou une construction. Vrai si écrit."""
    if not chemin:
        return False
    try:
        date = time.strftime("%d/%m/%Y %H:%M", time.localtime(quand))
        ligne = re.sub(r"[\r\n]+", " ", f"{texte} le {date}").strip()
        with open(chemin, "a", encoding="utf-8", newline="") as f:
            f.write(ligne + "\r\n")
        return True
    except Exception:   # noqa: BLE001  (OSError, UnicodeError… : jamais bloquant)
        return False


def registre_du_partage(source):
    """installations.log à côté du dossier source (…\\final\\executable\\Monitoring → …\\final\\executable) ;
    None si la source n'est pas sur le partage (copie locale) : rien n'est alors écrit par MiseAJour seul."""
    if not source:
        return None
    parent = os.path.dirname(os.path.normpath(source))
    if os.path.normcase(os.path.normpath(parent)) == os.path.normcase(os.path.normpath(PARTAGE)) or \
            os.path.isfile(os.path.join(parent, "2_installer.cmd")):
        return os.path.join(parent, REGISTRE)
    return None


# ---------------------------------------------------------------------------------------------- erreurs
class ErreurMaj(Exception):
    """Erreur expliquée à Louis. genre : partage | verrou | disque | processus | source | autre."""

    def __init__(self, genre, titre, detail=""):
        super().__init__(titre)
        self.genre, self.titre, self.detail = genre, titre, detail


_VERROU = {5, 32, 33}                     # winerror : accès refusé, fichier utilisé par un autre processus, verrou
_DISQUE = {39, 112}                       # winerror : disque plein
_RESEAU = {53, 54, 59, 64, 67, 1231, 1232, 1265, 1311}   # chemin réseau introuvable, nom réseau disparu…


def classer(exc, cote="cible", chemin=""):
    """OSError → ErreurMaj claire. cote : « source » (le partage) ou « cible » (le disque du PC)."""
    if isinstance(exc, ErreurMaj):
        return exc
    we = getattr(exc, "winerror", None)
    en = getattr(exc, "errno", None)
    nom = os.path.basename(chemin or getattr(exc, "filename", "") or "") or "un fichier"
    if we in _DISQUE or en == errno.ENOSPC:
        return ErreurMaj("disque", "Disque plein",
                         "Il n'y a plus assez de place sur le disque du PC. Libère de la place (Corbeille, "
                         "%LOCALAPPDATA%\\Monitoring\\anciennes) puis clique sur Réessayer.")
    if cote == "source" and (we in _RESEAU or en in (errno.ENOENT, errno.EHOSTUNREACH, errno.ETIMEDOUT,
                                                     errno.ECONNRESET, errno.ENETUNREACH, errno.EIO)):
        return ErreurMaj("partage", "Partage du serveur injoignable",
                         f"{PARTAGE} ne répond pas (Tailscale coupé, serveur éteint, réseau du lycée ?). "
                         "Vérifie la connexion puis clique sur Réessayer.")
    if we in _VERROU or en in (errno.EACCES, errno.EPERM, errno.EBUSY, errno.ETXTBSY):
        return ErreurMaj("verrou", "Fichier verrouillé",
                         f"{nom} est utilisé par un autre programme (Monitoring encore ouvert, Explorateur dans le "
                         "dossier, antivirus). Ferme-le puis clique sur Réessayer.")
    if cote == "source":
        return ErreurMaj("partage", "Lecture impossible sur le partage", f"{nom} : {exc}")
    return ErreurMaj("autre", "Erreur pendant la mise à jour", f"{nom} : {exc}")


# ---------------------------------------------------------------------------------------------- journal
class Journal:
    """maj.log dans %LOCALAPPDATA%\\Monitoring (ajout, jamais d'effacement ; erreurs d'écriture ignorées)."""

    def __init__(self, chemin=None):
        self.chemin = chemin

    def ecrire(self, texte):
        if not self.chemin:
            return
        try:
            os.makedirs(os.path.dirname(self.chemin), exist_ok=True)
            with open(self.chemin, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + texte + "\n")
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------- système
def _sans_console():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def env_enfant():
    """Sans les variables du chargeur PyInstaller (MiseAJour.exe est lui-même un .exe PyInstaller)."""
    env = {k: v for k, v in os.environ.items() if not (k.startswith("_PYI_") or k.startswith("_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


SCRIPT_RACCOURCIS = (
    "$w=New-Object -ComObject WScript.Shell; $c=$env:MAJ_CIBLE; $e=Join-Path $c 'Monitoring.exe';"
    "foreach($d in @([Environment]::GetFolderPath('Desktop'),"
    " (Join-Path $env:APPDATA 'Microsoft\\Windows\\Start Menu\\Programs'))){"
    " $s=$w.CreateShortcut((Join-Path $d 'Monitoring.lnk')); $s.TargetPath=$e; $s.WorkingDirectory=$c;"
    " $s.IconLocation=$e+',0'; $s.Description='Monitoring du serveur'; $s.Save()}")


class Systeme:
    """Accès au système (Windows). Les tests le remplacent par un faux."""

    def pid_vivant(self, pid):
        if not pid:
            return False
        if os.name == "nt":
            import ctypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, int(pid))         # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            try:
                code = ctypes.c_ulong()
                return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
            finally:
                k.CloseHandle(h)
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False

    def nom_present(self, nom=NOM_EXE):
        if os.name != "nt":
            return False
        try:
            r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {nom}", "/NH", "/FO", "CSV"], capture_output=True,
                               text=True, timeout=10, creationflags=_sans_console())
        except (OSError, subprocess.SubprocessError):
            return False
        return nom.lower() in (r.stdout or "").lower()

    def taskkill(self, args):
        """taskkill <args> ; renvoie (code, texte)."""
        try:
            r = subprocess.run(["taskkill", *args], capture_output=True, text=True, timeout=15,
                               creationflags=_sans_console())
            return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
        except (OSError, subprocess.SubprocessError) as e:
            return -1, str(e)

    def raccourcis(self, cible):
        """Monitoring.lnk sur le Bureau et dans le menu Démarrer ; renvoie (ok, message)."""
        if os.name != "nt":
            return False, "raccourcis : seulement sous Windows"
        try:
            import win32com.client                              # noqa: F401  (pywin32, rarement présent)
            return self._raccourcis_win32com(cible)
        except Exception:   # noqa: BLE001  (pythoncom absent, COM refusé…) → PowerShell
            pass
        env = env_enfant()
        env["MAJ_CIBLE"] = cible
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                SCRIPT_RACCOURCIS], capture_output=True, text=True, timeout=60, env=env,
                               creationflags=_sans_console())
        except (OSError, subprocess.SubprocessError) as e:
            return False, f"PowerShell impossible ({e})"
        if r.returncode != 0:
            return False, (r.stderr or r.stdout or "erreur PowerShell").strip()[:300]
        return True, "Bureau et menu Démarrer (PowerShell)"

    @staticmethod
    def _raccourcis_win32com(cible):
        import win32com.client
        sh = win32com.client.Dispatch("WScript.Shell")
        exe = os.path.join(cible, NOM_EXE)
        bureau = sh.SpecialFolders("Desktop")
        menu = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")
        for d in (bureau, menu):
            s = sh.CreateShortCut(os.path.join(d, "Monitoring.lnk"))
            s.TargetPath, s.WorkingDirectory = exe, cible
            s.IconLocation, s.Description = exe + ",0", "Monitoring du serveur"
            s.Save()
        return True, "Bureau et menu Démarrer (win32com)"

    def lancer(self, exe, cwd):
        drapeaux = 0
        for nom in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP"):
            drapeaux |= getattr(subprocess, nom, 0)
        if os.name == "nt" and getattr(sys, "frozen", False):
            try:
                import ctypes
                ctypes.windll.kernel32.SetDllDirectoryW(None)    # pas le dossier du chargeur PyInstaller
            except Exception:   # noqa: BLE001
                pass
        subprocess.Popen([exe], cwd=cwd, env=env_enfant(), creationflags=drapeaux, close_fds=True)

    # -- lot O : sortie propre demandée à l'appli, fichier libéré
    def demander_fermeture(self, pid):
        """Écrit %LOCALAPPDATA%\\Monitoring\\maj\\quitter.demande (PID visé, ou « tous ») ; l'appli 0.9.7+ le lit
        et quitte proprement. Une appli plus ancienne l'ignore (arrêt forcé ensuite)."""
        p = chemin_demande()
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(str(pid) if pid else "tous")
        except OSError:
            pass

    def retirer_demande(self):
        try:
            os.remove(chemin_demande())
        except OSError:
            pass

    def fichier_libre(self, chemin):
        """Monitoring.exe peut-il être remplacé ? (Windows refuse d'ouvrir en écriture un .exe en cours d'exécution.)"""
        if not os.path.exists(chemin):
            return True
        try:
            with open(chemin, "r+b"):
                return True
        except OSError:
            return False

    def ouvrir(self, chemin):
        """Ouvre un fichier (journal) avec le programme par défaut ; vrai si fait."""
        try:
            if os.name == "nt":
                os.startfile(chemin)                       # noqa: S606
                return True
        except OSError:
            return False
        return False

    def place_libre(self, dossier):
        try:
            return shutil.disk_usage(dossier).free
        except OSError:
            return None

    def dormir(self, s):
        time.sleep(s)

    def maintenant(self):
        return time.monotonic()


# ---------------------------------------------------------------------------------------------- fonctions pures
def horodatage():
    return time.strftime("%Y%m%d_%H%M%S")


def nom_libre(dossier, base):
    """dossier/base, ou base_2, base_3… si déjà pris (on ne remplace jamais une ancienne version)."""
    p = os.path.join(dossier, base)
    n = 2
    while os.path.exists(p):
        p = os.path.join(dossier, f"{base}_{n}")
        n += 1
    return p


def lire_version(dossier):
    try:
        with open(os.path.join(dossier, "version.txt"), encoding="utf-8") as f:
            return f.read().strip()[:40] or None
    except OSError:
        return None


def verifier_source_complete(source):
    """Correcteur J10 : un dossier source joignable doit contenir Monitoring.exe ET version.txt (écrit en DERNIER
    par construire_exe.py) ; sinon la construction est en cours ou a été interrompue (copie partielle). Un partage
    injoignable n'est pas jugé ici (plan_copie donne alors la vraie erreur réseau)."""
    if not os.path.isdir(source):
        return
    if not os.path.isfile(os.path.join(source, NOM_EXE)):
        raise ErreurMaj("source", "Version incomplète sur le partage",
                        f"{NOM_EXE} manque dans {source} (construction en cours ou échouée ?). Relance "
                        "1_construire.cmd, puis Réessayer.")
    if not os.path.isfile(os.path.join(source, "version.txt")):
        raise ErreurMaj("source", "Version incomplète sur le partage",
                        f"version.txt manque dans {source} : construction en cours ou interrompue : relance "
                        "1_construire.cmd, puis Réessayer.")


def plan_copie(source):
    """[(chemin relatif, taille)], total en octets. Erreurs claires si le partage, Monitoring.exe ou version.txt
    manquent (version.txt : écrit en dernier par construire_exe.py, son absence = copie partielle)."""
    if not os.path.isdir(source):
        try:
            os.listdir(source)              # pour avoir la vraie erreur (réseau, droits)
        except OSError as e:
            raise classer(e, "source", source)
        raise ErreurMaj("partage", "Partage du serveur injoignable", f"{source} est introuvable.")
    fichiers = []                           # type: List[Tuple[str, int]]
    try:
        for racine, dossiers, noms in os.walk(source, onerror=_relancer):
            dossiers.sort()
            for n in sorted(noms):
                p = os.path.join(racine, n)
                fichiers.append((os.path.relpath(p, source), os.path.getsize(p)))
    except OSError as e:
        raise classer(e, "source", source)
    if not any(r.lower() == NOM_EXE.lower() for r, _ in fichiers):
        raise ErreurMaj("source", "Version incomplète sur le partage",
                        f"{NOM_EXE} manque dans {source} (construction en cours ou échouée ?). Relance "
                        "1_construire.cmd, puis Réessayer.")
    if not any(r.lower() == "version.txt" for r, _ in fichiers):
        raise ErreurMaj("source", "Version incomplète sur le partage",
                        f"version.txt manque dans {source} : construction en cours ou interrompue : relance "
                        "1_construire.cmd, puis Réessayer.")
    return ordre_de_copie(fichiers), sum(t for _, t in fichiers)


def ordre_de_copie(fichiers):
    """Correction 1 du relecteur (lot O) : os.walk donne version.txt AVANT _internal ; une copie coupée (PC éteint,
    processus tué) laissait une installation partielle avec version.txt, prise ensuite pour complète. Désormais
    Monitoring.exe est copié juste avant la fin et version.txt en TOUT dernier : installation sans version.txt =
    incomplète (MiseAJour la refait)."""
    def rang(item):
        r = item[0].lower()
        return 2 if r == "version.txt" else (1 if r == NOM_EXE.lower() else 0)
    return sorted(fichiers, key=rang)            # tri stable : l'ordre d'os.walk est gardé pour le reste


def _relancer(e):
    raise e


def taille_lisible(o):
    o = float(o)
    for u in ("o", "Ko", "Mo", "Go"):
        if o < 1024 or u == "Go":
            return (f"{o:.0f} {u}" if u == "o" else f"{o:.1f} {u}").replace(".", ",")
        o /= 1024
    return str(o)


def copier_fichiers(source, cible, plan, progres=None, morceau=MORCEAU, pas_s=0.1, horloge=time.monotonic):
    """Copie `plan` de source vers cible, par morceaux. progres(fichiers_faits, n, octets_faits, total, nom) au plus
    toutes les `pas_s` s (et à la fin). Lève ErreurMaj (disque plein, verrou, partage)."""
    total = sum(t for _, t in plan)
    faits_o, dernier = 0, -1e9
    for i, (rel, _taille) in enumerate(plan):
        src, dst = os.path.join(source, rel), os.path.join(cible, rel)
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
        except OSError as e:
            raise classer(e, "cible", dst)
        try:
            fs = open(src, "rb")
        except OSError as e:
            raise classer(e, "source", src)
        with fs:
            try:
                fd = open(dst, "wb")
            except OSError as e:
                raise classer(e, "cible", dst)
            with fd:
                while True:
                    try:
                        bloc = fs.read(morceau)
                    except OSError as e:
                        raise classer(e, "source", src)
                    if not bloc:
                        break
                    try:
                        fd.write(bloc)
                    except OSError as e:
                        raise classer(e, "cible", dst)
                    faits_o += len(bloc)
                    t = horloge()
                    if progres is not None and t - dernier >= pas_s:
                        dernier = t
                        progres(i, len(plan), faits_o, total, rel)
        try:
            shutil.copystat(src, dst)
        except OSError:
            pass                            # dates non recopiées : sans importance
    if progres is not None:
        progres(len(plan), len(plan), faits_o, total, "")
    return faits_o


def deplacer(src, dst):
    """Déplacement d'un dossier (même disque : renommage instantané ; sinon copie puis effacement de la source,
    sémantique d'un « move »)."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        os.rename(src, dst)
    except OSError as e:
        if getattr(e, "winerror", None) == 17 or e.errno == errno.EXDEV:     # autre disque
            shutil.move(src, dst)
        else:
            raise


# ---------------------------------------------------------------------------------------------- déroulé
class MiseAJour:
    """Déroulé des 5 étapes. Réessayer = rappeler executer() : on repart de l'étape en échec (`prochaine`)."""

    def __init__(self, source, cible, anciennes, pid=None, systeme=None, journal=None,
                 rapporter=None, delai_force=DELAI_FORCE, delai_apres_force=DELAI_APRES_FORCE, pas_attente=0.25,
                 registre=None, machine=None):
        self.source, self.cible, self.anciennes = source, cible, anciennes
        self.registre = registre                            # lot P : installations.log du partage (None : rien)
        self.machine = machine or nom_machine()
        self.pid = int(pid) if pid else None
        self.sys = systeme or Systeme()
        self.journal = journal or Journal(None)
        self._rapporter = rapporter                         # type: Optional[Callable]
        self.delai_force, self.delai_apres_force, self.pas_attente = delai_force, delai_apres_force, pas_attente
        self.prochaine = 0
        self.rangee = None                                  # type: Optional[str]
        self.forcee = False
        self.fermeture_demandee = False                     # lot O, correction 2

    # -- événements
    def rapporter(self, *evt):
        if self._rapporter is not None:
            self._rapporter(evt)

    def _progres(self, i, part, detail=""):
        self.rapporter("progres", sum(POIDS[:i]) + POIDS[i] * max(0.0, min(1.0, part)), detail)

    # -- étapes
    def _forcer(self):
        """Un tour d'arrêt forcé : le PID donné, puis tout Monitoring.exe restant (jamais MiseAJour.exe, pas de /T)."""
        self.forcee = True
        if self.pid and self.sys.pid_vivant(self.pid):
            code, txt = self.sys.taskkill(["/PID", str(self.pid), "/F"])
            self.journal.ecrire(f"taskkill /PID {self.pid} /F -> {code} {txt}")
        if self.sys.nom_present(NOM_EXE):
            code, txt = self.sys.taskkill(["/IM", NOM_EXE, "/F"])
            self.journal.ecrire(f"taskkill /IM {NOM_EXE} /F -> {code} {txt}")

    def _retirer_demande(self):
        retirer = getattr(self.sys, "retirer_demande", None)
        if retirer is not None:
            retirer()

    def etape_fermeture(self):
        """Lot O : tout seul, jamais à Louis. Demande propre → attente du PID → arrêt forcé (TOURS_FORCE tours) →
        Monitoring.exe libéré (sinon nouvel arrêt forcé). quitter.demande est TOUJOURS retirée à la fin (succès ou
        échec), pour qu'un Monitoring relancé ne la lise pas (correction 5)."""
        self.fermeture_demandee = True      # correction 2 : relancer_ancienne() s'appuie sur ceci, pas sur prochaine
        try:
            self._fermer()
        finally:
            self._retirer_demande()

    def _fermer(self):
        i = 0
        depart = self.sys.maintenant()
        fin_force = None
        tours = 0
        demander = getattr(self.sys, "demander_fermeture", None)
        if demander is not None:
            demander(self.pid)
            self.journal.ecrire(f"sortie propre demandée (pid {self.pid or 'tous'})")
        total = self.delai_force + TOURS_FORCE * self.delai_apres_force

        def vivant():
            return self.sys.pid_vivant(self.pid) if self.pid else False

        while True:
            v, nom = vivant(), False
            if not v:
                nom = self.sys.nom_present(NOM_EXE)
            if not v and not nom:
                break
            ecoule = self.sys.maintenant() - depart
            if fin_force is None and ecoule >= self.delai_force or \
                    fin_force is not None and self.sys.maintenant() >= fin_force and tours < TOURS_FORCE:
                tours += 1
                self.rapporter("etape", i, "en_cours",
                               f"Monitoring ne s'est pas fermé en {self.delai_force:.0f} s : arrêt forcé…"
                               if tours == 1 else f"Arrêt forcé, essai {tours}/{TOURS_FORCE}…")
                self._forcer()
                fin_force = self.sys.maintenant() + self.delai_apres_force
            elif fin_force is not None and self.sys.maintenant() >= fin_force:
                raise ErreurMaj("processus", "Monitoring ne se ferme pas",
                                f"Même {TOURS_FORCE} arrêts forcés (taskkill /F) n'ont pas suffi (droits ? antivirus ?). "
                                "Clique sur Réessayer : l'arrêt forcé sera refait.")
            elif fin_force is None:
                self.rapporter("etape", i, "en_cours", f"Fermeture de Monitoring… ({int(ecoule)} s)")
            self._progres(i, min(1.0, ecoule / total))
            self.sys.dormir(self.pas_attente)
        self._attendre_fichier_libre(i)
        self.rapporter("etape", i, "fait", "Monitoring arrêté de force" if self.forcee else "Monitoring est fermé")

    def _attendre_fichier_libre(self, i):
        """Lot O : Windows garde parfois Monitoring.exe verrouillé un instant après la fin du processus (ou un autre
        Monitoring.exe tourne ailleurs) : on attend qu'il soit libre, avec un arrêt forcé à mi-chemin."""
        libre = getattr(self.sys, "fichier_libre", None)
        exe = os.path.join(self.cible, NOM_EXE)
        if libre is None or libre(exe):
            return
        depart = self.sys.maintenant()
        relance = False
        while not libre(exe):
            ecoule = self.sys.maintenant() - depart
            if ecoule >= DELAI_FICHIER:
                raise ErreurMaj("verrou", "Monitoring.exe encore verrouillé",
                                f"{exe} est encore utilisé après {DELAI_FICHIER:.0f} s (antivirus, Explorateur ?). "
                                "Clique sur Réessayer : l'arrêt forcé sera refait.")
            if not relance and ecoule >= DELAI_FICHIER / 2:
                relance = True                  # un Monitoring.exe invisible au premier tour ? par le nom, sans condition
                self.forcee = True
                code, txt = self.sys.taskkill(["/IM", NOM_EXE, "/F"])
                self.journal.ecrire(f"fichier verrouillé : taskkill /IM {NOM_EXE} /F -> {code} {txt}")
            self.rapporter("etape", i, "en_cours", f"Attente de la libération de Monitoring.exe… ({int(ecoule)} s)")
            self.sys.dormir(self.pas_attente)

    def etape_rangement(self):
        i = 1
        verifier_source_complete(self.source)   # correcteur J10 : rien n'est rangé si la source est partielle
        if not os.path.isdir(self.cible):
            self.rapporter("etape", i, "fait", "Pas d'ancienne version installée")
            return
        essais = 8                          # Windows (antivirus, indexation) garde parfois le dossier 1-2 s
        while True:
            dst = nom_libre(self.anciennes, "Monitoring_" + horodatage())
            try:
                deplacer(self.cible, dst)
                break
            except OSError as e:
                err = classer(e, "cible", self.cible)
                essais -= 1
                if err.genre != "verrou" or essais <= 0:
                    raise err
                self.rapporter("etape", i, "en_cours", "Dossier encore utilisé, nouvel essai…")
                if essais == 4:                 # lot O : à mi-chemin, un Monitoring.exe resté ? arrêt forcé
                    self._forcer()
                self.sys.dormir(1.0)
        self.rangee = dst
        self.journal.ecrire(f"ancienne version rangée : {dst}")
        self.rapporter("etape", i, "fait", f"Rangée dans {dst}")

    def etape_copie(self):
        i = 2
        self.rapporter("etape", i, "en_cours", "Préparation de la copie…")
        plan, total = plan_copie(self.source)
        libre = self.sys.place_libre(os.path.dirname(self.cible.rstrip("\\/")) or self.cible)
        if libre is not None and libre < total * 1.05 + 20 * 1024 * 1024:
            raise ErreurMaj("disque", "Disque plein",
                            f"Il faut {taille_lisible(total)} et il reste {taille_lisible(libre)} sur le disque du PC. "
                            "Libère de la place puis clique sur Réessayer.")
        self.journal.ecrire(f"copie : {len(plan)} fichiers, {total} octets depuis {self.source}")

        def progres(nf, n, o, tot, nom):
            detail = (f"{nf}/{n} fichiers · {taille_lisible(o)} / {taille_lisible(tot)}" + (f" · {nom}" if nom else ""))
            self._progres(i, (o / tot) if tot else 1.0, detail)
        copier_fichiers(self.source, self.cible, plan, progres)
        if not os.path.isfile(os.path.join(self.cible, NOM_EXE)):
            raise ErreurMaj("autre", "Copie incomplète", f"{NOM_EXE} manque après la copie.")
        self.rapporter("etape", i, "fait", f"{len(plan)} fichiers copiés ({taille_lisible(total)})")

    def remettre_ancienne(self):
        """Échec de la copie : copie partielle rangée (jamais effacée), ancienne version remise en place."""
        if os.path.isdir(self.cible):
            dst = nom_libre(self.anciennes, "Monitoring_echec_" + horodatage())
            try:
                deplacer(self.cible, dst)
                self.journal.ecrire(f"copie partielle rangée : {dst}")
            except OSError as e:
                self.journal.ecrire(f"copie partielle NON rangée ({e}) : ancienne version laissée dans {self.rangee}")
                return False
        if self.rangee and os.path.isdir(self.rangee):
            try:
                deplacer(self.rangee, self.cible)
            except OSError as e:
                self.journal.ecrire(f"ancienne version NON remise ({e}) : elle est dans {self.rangee}")
                return False
            self.journal.ecrire(f"ancienne version remise en place depuis {self.rangee}")
            self.rangee = None
        return True

    def etape_raccourcis(self):
        i = 3
        ok, msg = self.sys.raccourcis(self.cible)
        self.journal.ecrire(f"raccourcis : {'ok' if ok else 'ÉCHEC'} {msg}")
        self.rapporter("etape", i, "fait" if ok else "attention", msg if ok else f"Raccourcis non créés : {msg}")

    def etape_relance(self):
        i = 4
        exe = os.path.join(self.cible, NOM_EXE)
        self._retirer_demande()             # correction 5
        try:
            self.sys.lancer(exe, self.cible)
        except OSError as e:
            raise ErreurMaj("autre", "Monitoring ne se relance pas",
                            f"{exe} : {e}. La mise à jour est installée : lance Monitoring depuis le Bureau.")
        self.journal.ecrire(f"relancé : {exe}")
        self.rapporter("etape", i, "fait", "Monitoring est relancé")

    def relancer_ancienne(self):
        """Lot O : échec APRÈS la demande de fermeture (Louis clique sur Fermer) : l'ancienne version (remise en
        place) est relancée pour que Monitoring ne reste pas fermé. Vrai si relancée.
        Correction 2 : fondé sur `fermeture_demandee` (posé au début de l'étape 1), car un échec PENDANT la fermeture
        (Monitoring.exe arrêté mais encore verrouillé) laisse prochaine à 0 alors que Monitoring est déjà fermé."""
        if not self.fermeture_demandee or self.prochaine >= 4:
            return False                    # jamais fermé, ou déjà installé (la relance seule a échoué)
        exe = os.path.join(self.cible, NOM_EXE)
        if not os.path.isfile(exe) or self.sys.nom_present(NOM_EXE) or \
                (self.pid and self.sys.pid_vivant(self.pid)):
            return False                    # Monitoring tourne encore : rien à relancer
        self._retirer_demande()             # correction 5 : jamais de demande en place au relancement
        try:
            self.sys.lancer(exe, self.cible)
        except OSError as e:
            self.journal.ecrire(f"ancienne version non relancée : {e}")
            return False
        self.journal.ecrire(f"ancienne version relancée : {exe}")
        return True

    # -- déroulé complet
    def executer(self):
        """Exécute les étapes à partir de `prochaine` ; vrai si tout est fait. Ne lève pas : erreur → événement."""
        etapes = [self.etape_fermeture, self.etape_rangement, self.etape_copie, self.etape_raccourcis,
                  self.etape_relance]
        self.journal.ecrire(f"--- mise à jour : {self.source} -> {self.cible} (pid {self.pid}, "
                            f"depuis l'étape {self.prochaine + 1})")
        while self.prochaine < len(etapes):
            i = self.prochaine
            self.rapporter("etape", i, "en_cours", "")
            self._progres(i, 0.0, ETAPES[i] + "…")
            try:
                etapes[i]()
            except Exception as e:   # noqa: BLE001
                err = classer(e, "cible") if isinstance(e, OSError) else (
                    e if isinstance(e, ErreurMaj) else ErreurMaj("autre", "Erreur inattendue", repr(e)))
                self.journal.ecrire(f"ÉCHEC étape {i + 1} ({ETAPES[i]}) : {err.titre} — {err.detail}")
                detail = err.detail
                if i == 2:                                   # copie ratée : on remet l'ancienne version
                    if self.remettre_ancienne():
                        detail += " L'ancienne version a été remise en place."
                        self.prochaine = 1
                    else:
                        detail += f" L'ancienne version est gardée dans {self.rangee}."
                self.rapporter("etape", i, "erreur", err.titre)
                self.rapporter("erreur", err.titre, detail)
                return False
            self.prochaine = i + 1
        self.rapporter("progres", 1.0, "Terminé")
        self.journal.ecrire("mise à jour terminée")
        if self.registre:                                   # lot P : jamais bloquant
            v = lire_version(self.cible) or lire_version(self.source) or "?"
            ok = noter_registre(self.registre, f"installé {v} sur {self.machine}")
            self.journal.ecrire(f"registre {self.registre} : {'noté' if ok else 'NON écrit (sans gravité)'}")
        self.rapporter("fin", "Monitoring est à jour et relancé.")
        return True


class Refus:
    """J7 : travail qui ne fait rien d'autre que dire pourquoi (retour impossible) ; même interface que MiseAJour pour
    la fenêtre (etapes, prochaine, journal, executer, relancer_ancienne). Rien n'est fermé ni déplacé."""

    def __init__(self, titre, detail, journal=None):
        self.titre, self.detail = titre, detail
        self.journal = journal or Journal(None)
        self.prochaine = 0
        self.interruptible = True
        self._rapporter = None
        self.fermeture_demandee = False

    def rapporter(self, *evt):
        if self._rapporter is not None:
            self._rapporter(evt)

    def executer(self):
        self.journal.ecrire(f"refus : {self.titre} — {self.detail}")
        self.rapporter("etape", 0, "erreur", self.titre)
        self.rapporter("erreur", self.titre, self.detail)
        return False

    def relancer_ancienne(self):
        return False


# ---------------------------------------------------------------------------------------------- chemins par défaut
def chemins_par_defaut():
    local = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    return {"cible": os.path.join(local, "Programs", "Monitoring"),
            "anciennes": os.path.join(local, "Monitoring", "anciennes"),
            "journal": os.path.join(local, "Monitoring", "maj.log"),
            "travail": os.path.join(local, "Monitoring", "maj"),
            "construction": os.path.join(local, "Monitoring", "construction")}


def chemin_demande():
    """Lot O : fichier de demande de sortie propre (même chemin dans app/mise_a_jour.py)."""
    return os.path.join(chemins_par_defaut()["travail"], DEMANDE)


def source_par_defaut(exe_dir=None):
    """Dossier Monitoring à côté de MiseAJour.exe (lancé depuis le partage), sinon celui du partage."""
    if exe_dir:
        p = os.path.join(exe_dir, "Monitoring")
        if os.path.isfile(os.path.join(p, NOM_EXE)):
            return p
    return os.path.join(PARTAGE, "Monitoring")
