"""Mise à jour automatique (add-on 4 choisi par Louis le 03/12/2026).

1_construire.cmd écrit final\\executable\\Monitoring\\version.txt (la version de app/__init__.py). L'appli installée
(.exe) lit ce fichier sur le partage du serveur au démarrage puis toutes les 6 h ; si la version y est plus récente,
un bouton « Mettre à jour » apparaît dans l'en-tête (et une bulle près de l'horloge). Le bouton lance
2_installer.cmd /attendre (qui attend la fermeture de Monitoring.exe) puis ferme l'appli : l'installeur range
l'ancienne version, copie la nouvelle et relance Monitoring.
J10 lot I (05/12/2026, retour de Louis) : le bouton lance d'abord MiseAJour.exe (fenêtre tkinter avec progression,
working/maj/maj_monitoring.py), copié du partage dans %LOCALAPPDATA%\\Monitoring\\maj (le fichier du partage reste
libre pour la prochaine construction), avec le PID de Monitoring ; repli : 2_installer.cmd /attendre si l'exe manque.
L'appli se ferme ensuite par sortie.quitter() (sortie garantie).
Rien ne se passe en .pyw ni hors de Windows (essais : voir `version_plus_recente`, `commande_maj`).
Lot O (07/12/2026, Louis : « je veux juste cliquer sur mettre a jour dans l'app ») : l'appli lit AUSSI la version du
CODE sur le partage (VERSION de working\\app\\__init__.py : toujours d'accord avec le code, rien à tenir à jour à la
main). Code plus récent que l'appli ET que la version construite → bouton « Mettre à jour (x.y.z · à construire) » ;
clic : MiseAJour.exe --construire (construction locale puis installation, une seule fenêtre). Monitoring RESTE OUVERT
pendant la construction ; MiseAJour lui demande de quitter (fichier %LOCALAPPDATA%\\Monitoring\\maj\\quitter.demande
lu toutes les 2 s → sortie propre) juste avant l'installation, puis l'arrête de force s'il le faut. Si MiseAJour se
termine sans installer (échec de construction, fenêtre fermée), le bouton revient. Relecture : démarrage puis toutes
les 30 min (au lieu de 6 h).
1.6 (22/12/2026, demande de Louis) : l'appli lit AUSSI update.xml sur GitHub (maj_github.py). Version publiée au moins
aussi récente que celle du partage → elle est préférée (déjà construite : téléchargée, vérifiée, installée par le
MiseAJour.exe du zip). Le partage est celui du serveur réglé sur ce PC (adresses.py), plus une adresse figée.
"""
import os
import re
import shutil
import time
import subprocess
import sys
import threading

from PySide6.QtCore import QObject, QTimer, Signal

from . import VERSION, adresses, maj_github

PARTAGE = r"\\100.64.0.10\Projet\monitoring\final\executable"
FICHIER = os.path.join(PARTAGE, "Monitoring", "version.txt")
CODE = r"\\100.64.0.10\Projet\monitoring\working\app\__init__.py"     # lot O : version du code
DEMANDE = "quitter.demande"                     # lot O : même nom que maj/logique.py
DEMANDE_VALIDE_S = 120                          # une demande plus vieille est ignorée (jamais de sortie au relancement)
INTERVALLE_MS = 30 * 60 * 1000
INSTALLEUR = os.path.join(PARTAGE, "2_installer.cmd")
MAJ_EXE = os.path.join(PARTAGE, "MiseAJour.exe")


def numeros(v):
    """« 0.6 (J7) » -> (0, 6) ; rien de lisible -> ()."""
    m = re.match(r"\s*(\d+(?:\.\d+)*)", v or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def version_plus_recente(distante, locale=VERSION):
    a, b = numeros(distante), numeros(locale)
    return bool(a) and bool(b) and a > b


def lire_version_code(texte):
    """VERSION = "…" dans le texte de app/__init__.py ; None sinon."""
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', texte or "", re.M)
    return m.group(1).strip()[:40] if m else None


def etat_versions(construite, code, locale=VERSION):
    """Lot O : (version proposée, à construire ?) ou (None, False). Le code fait foi s'il est plus récent que la
    version construite ; sinon la version construite si elle est plus récente que l'appli."""
    if code and version_plus_recente(code, locale) and (not construite or version_plus_recente(code, construite)):
        return code, True
    if construite and version_plus_recente(construite, locale):
        return construite, False
    return None, False


def temoin_bloquee(code=CODE):
    """Correction 3b : working\\construction.bloquee (à côté de app\\) : posé par Claude pendant qu'il modifie le
    code ; tant qu'il existe, l'appli ne propose pas « à construire » et construire_exe.py refuse de construire."""
    import ntpath
    chemins = ntpath if "\\" in code else os.path       # chemin UNC du partage (aussi lisible dans les tests)
    return chemins.join(chemins.dirname(chemins.dirname(code)), "construction.bloquee")


def chemin_demande():
    return os.path.join(dossier_local(), "maj", DEMANDE)


def demande_pour_moi(chemin, pid=None, maintenant=None):
    """Lot O : quitter.demande vise-t-il CE processus (son PID ou « tous ») et date-t-il de moins de 2 min ?"""
    try:
        age = (time.time() if maintenant is None else maintenant) - os.path.getmtime(chemin)
        with open(chemin, encoding="utf-8") as f:
            cible = f.read().strip()
    except (OSError, ValueError):
        return False
    if age > DEMANDE_VALIDE_S:
        return False
    return cible in ("tous", str(os.getpid() if pid is None else pid))


class MiseAJour(QObject):
    disponible = Signal(str)
    lance = Signal(bool)          # J10 lot I : résultat de installer_en_fond() (vrai : MiseAJour.exe lancé)
    quitter_demande = Signal()    # lot O : MiseAJour.exe demande la sortie (installation)
    termine = Signal()            # lot O : MiseAJour.exe fini sans fermer l'appli (échec, fenêtre fermée)
    github_lu = Signal(object, str)   # 1.6 : (contenu d'update.xml ou None, message d'erreur)
    progres = Signal(float)           # 1.6 : téléchargement depuis GitHub (0 à 1)

    def __init__(self, parent=None, fichier=None, active=None, code=None, demande=None, conf=None, url_github=None):
        super().__init__(parent)
        self.partage = os.path.join(adresses.racine_partage(conf), "final", "executable")
        self.fichier = fichier or os.path.join(self.partage, "Monitoring", "version.txt")
        self.code = code or os.path.join(adresses.racine_partage(conf), "working", "app", "__init__.py")
        self.url_github = url_github or maj_github.URL_XML
        self.github = None                              # 1.6 : update.xml lu, s'il annonce plus récent que l'appli
        self.depuis_github = False                      # 1.6 : la version proposée vient de GitHub
        self.occupe = False                             # 1.6 : installation lancée : la source ne change plus
        self._fixe = bool(fichier or code)              # chemins donnés (essais) : pas recalculés
        self.demande = demande or chemin_demande()
        self.version = None
        self.a_construire = False                       # lot O : version du code pas encore construite
        self.raison = ""                                # lot O : pourquoi installer() a échoué
        self.processus = None                           # lot O : MiseAJour.exe lancé (construction en cours)
        self.active = (os.name == "nt" and getattr(sys, "frozen", False)) if active is None else active
        self._t = QTimer(self)
        self._t.timeout.connect(self.verifier)
        self._t_demande = QTimer(self)                  # lot O : demande de sortie + fin de MiseAJour.exe
        self._t_demande.timeout.connect(self.surveiller)
        if self.active:
            QTimer.singleShot(8000, self.verifier)      # pas pendant le démarrage
            self._t.start(INTERVALLE_MS)
            threading.Thread(target=maj_github.menage, daemon=True, name="maj-menage",      # versions déjà installées
                             args=(dossier_github(), version_plus_recente)).start()
            self._t_demande.start(2000)

    def _lire(self, chemin):
        try:
            with open(chemin, encoding="utf-8") as f:
                return f.read()
        except (OSError, ValueError):
            return None                                 # partage absent (lycée hors Tailscale…) : on réessaiera

    def lire_etat(self):
        """(version proposée, à construire ?) d'après le partage (bloquant : appelé dans un fil)."""
        construite = (self._lire(self.fichier) or "").strip()[:40] or None
        code = lire_version_code(self._lire(self.code)) if self.code else None
        if code and os.path.exists(temoin_bloquee(self.code)):
            code = None                                 # correction 3b : Claude modifie le code, rien « à construire »
        return etat_versions(construite, code)

    def verifier(self):
        if not getattr(self, "permis", True):           # J8 : Paramètres → « Vérifier automatiquement » décoché
            return

        def lire():
            self._suivre_adresses()
            if self.active:                             # essais et .pyw : jamais d'appel à GitHub tout seul
                self.lire_github()
            self.choisir_source()
        threading.Thread(target=lire, daemon=True).start()

    def _suivre_adresses(self):
        if not self._fixe:                              # relais réglé après le démarrage (premier lancement)
            racine = adresses.racine_partage()
            self.partage = os.path.join(racine, "final", "executable")
            self.fichier = os.path.join(self.partage, "Monitoring", "version.txt")
            self.code = os.path.join(racine, "working", "app", "__init__.py")

    def verifier_github(self):
        """Paramètres › Mise à jour › « Vérifier sur GitHub » (marche aussi si la vérification auto est décochée)."""
        def lire():
            self.lire_github()
            if self.active:
                self._suivre_adresses()
                self.choisir_source()
        threading.Thread(target=lire, daemon=True, name="maj-github").start()

    def lire_github(self):
        """update.xml (bloquant : appelé dans un fil) ; une panne de réseau garde ce qu'on savait."""
        try:
            info = maj_github.lire(self.url_github)
        except maj_github.ErreurGithub as e:
            self.github_lu.emit(None, str(e))
            return
        except Exception as e:   # noqa: BLE001        # jamais de bouton bloqué sur « Lecture de GitHub… »
            self.github_lu.emit(None, f"Lecture de GitHub impossible ({type(e).__name__})")
            return
        self.github = info if version_plus_recente(info["version"]) else None
        self.github_lu.emit(info, "")

    def choisir_source(self):
        """Partage ou GitHub : la plus récente ; à égalité GitHub (rien à construire, pas de copie lente)."""
        v, construire = self.lire_etat()
        g = self.github
        depuis = bool(g) and not (v and version_plus_recente(v, g["version"]))
        if depuis:
            v, construire = g["version"], False
        if v and self.processus is None and not self.occupe and (v, construire, depuis) != (self.version, self.a_construire, self.depuis_github):
            self.version, self.a_construire, self.depuis_github = v, construire, depuis
            self.disponible.emit(v)

    def installer_github(self):
        """Télécharge et vérifie, puis lance le MiseAJour.exe du zip sur le dossier décompressé."""
        try:
            base = maj_github.telecharger(self.github, dossier_github(), self._progres)
        except maj_github.ErreurGithub as e:
            self.raison = str(e)
            return False
        if lancer_maj_exe(self.version, partage_exe=os.path.join(base, "MiseAJour.exe"), garder=self._garder,
                          source=os.path.join(base, "Monitoring")):
            return True
        self.raison = "MiseAJour.exe impossible à lancer (antivirus ?)"
        return False

    def _progres(self, x):
        pas = int(x * 100)
        if pas != getattr(self, "_pas", None):          # un signal par pour cent, pas par bloc reçu
            self._pas = pas
            self.progres.emit(x)

    def surveiller(self):
        """Lot O (toutes les 2 s) : demande de sortie de MiseAJour.exe / 2_installer.cmd ; fin de MiseAJour.exe."""
        if demande_pour_moi(self.demande):
            self._t_demande.stop()
            self.quitter_demande.emit()
            return
        p = self.processus
        code = p.poll() if p is not None else None
        if code is not None:
            self.processus = None
            if code != 0 and self.a_construire:         # correction 4 : tout code ≠ 0 sans demande de sortie
                # (MiseAJour.exe d'avant la 0.9.7 : argparse refuse --construire et sort en erreur ; ou plantage)
                self.raison = (f"MiseAJour.exe du partage trop ancien ou en échec (code {code}) : lance une fois "
                               f"1_construire.cmd depuis {self.partage} ; "
                               "détail dans %LOCALAPPDATA%\\Monitoring\\maj.log.")
            self.termine.emit()

    def installer_en_fond(self, github=False):
        """installer() dans un fil (copie depuis le partage = réseau) ; résultat par le signal `lance`, toujours émis.
        `github` : la version lue sur GitHub, même si le partage n'a pas (encore) répondu (lycée, hors Tailscale)."""
        self.occupe = True
        if github and self.github:
            self.version, self.a_construire, self.depuis_github = self.github["version"], False, True

        def faire():
            ok = False
            try:
                ok = bool(self.installer())
            except Exception as e:   # noqa: BLE001
                self.raison = f"Erreur imprévue ({type(e).__name__})"
            if not ok or self.a_construire:         # construction : le bouton peut revenir (surveiller)
                self.occupe = False
            self.lance.emit(ok)
        threading.Thread(target=faire, daemon=True, name="maj-lancement").start()

    def _garder(self, p):
        self.processus = p

    def installer(self):
        """Lance MiseAJour.exe (repli : 2_installer.cmd /attendre) ; vrai si lancé. Installation seule : l'appli doit
        quitter ensuite ; à construire (lot O) : l'appli reste ouverte, MiseAJour.exe la fermera."""
        self.raison = ""
        if self.depuis_github and self.github:
            if self.installer_github():
                return True
            if self.lire_etat() != (self.version, False):   # même version déjà construite sur le partage : repli
                return False
        if lancer_maj_exe(self.version, partage_exe=os.path.join(self.partage, "MiseAJour.exe"),
                          construire=self.a_construire, garder=self._garder,
                          source=os.path.join(self.partage, "Monitoring")):
            return True
        if self.a_construire:
            self.raison = ("MiseAJour.exe absent du partage ou impossible à lancer : lance 1_construire.cmd une fois "
                           f"depuis {self.partage}.")
            return False
        installeur = os.path.join(self.partage, "2_installer.cmd")
        if not os.path.isfile(installeur):
            self.raison = "Partage injoignable"
            return False
        try:
            subprocess.Popen(["cmd", "/c", "start", "Monitoring - mise a jour", installeur, "/attendre"],
                             cwd=self.partage, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                             env=env_enfant())
            return True
        except OSError:
            return False


def dossier_local():
    return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Monitoring")


def dossier_github():
    return os.path.join(dossier_local(), "maj", "github")


def env_enfant():
    """Environnement d'un programme lancé depuis le .exe : sans les variables du chargeur PyInstaller (un autre .exe
    PyInstaller, comme MiseAJour.exe, se croirait sinon déjà décompressé) ; PYINSTALLER_RESET_ENVIRONMENT=1."""
    env = {k: v for k, v in os.environ.items() if not (k.startswith("_PYI_") or k.startswith("_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _dll_par_defaut():
    """Le chargeur PyInstaller (Windows) fait SetDllDirectory(_internal), hérité par les enfants : on l'annule."""
    if os.name == "nt" and getattr(sys, "frozen", False):
        try:
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        except Exception:   # noqa: BLE001
            pass


def commande_maj(exe, version_nouvelle=None, pid=None, source=None, construire=False):
    """Ligne de commande de MiseAJour.exe (testable hors Windows). construire (lot O) : --construire."""
    cmd = [exe, "--pid", str(os.getpid() if pid is None else pid),
           "--source", source or os.path.join(PARTAGE, "Monitoring"), "--actuelle", VERSION]
    if version_nouvelle:
        cmd += ["--nouvelle", version_nouvelle]
    if construire:
        cmd.append("--construire")
        if source:                          # 1.6 : partage du serveur réglé sur ce PC (…\final\executable\Monitoring)
            import ntpath
            chemins = ntpath if "\\" in source else os.path
            for _ in range(3):
                source = chemins.dirname(source)
            cmd += ["--racine", source]
    return cmd


def lancer_maj_exe(version_nouvelle=None, partage_exe=MAJ_EXE, local=None, popen=None, construire=False,
                   garder=None, source=None):
    """Copie MiseAJour.exe du partage en local puis le lance (détaché) ; vrai si lancé. Copie impossible → lancé
    depuis le partage ; exe absent du partage (0.9 sans MiseAJour.exe) → faux (repli 2_installer.cmd)."""
    if not os.path.isfile(partage_exe):
        return False
    local = local or os.path.join(dossier_local(), "maj")
    exe = partage_exe
    try:
        os.makedirs(local, exist_ok=True)
        copie = os.path.join(local, "MiseAJour.exe")
        shutil.copy2(partage_exe, copie)
        exe = copie
    except OSError:
        local = None                      # (ancienne copie encore ouverte…) : depuis le partage
    drapeaux = 0
    for nom in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP"):
        drapeaux |= getattr(subprocess, nom, 0)
    _dll_par_defaut()
    try:
        p = (popen or subprocess.Popen)(commande_maj(exe, version_nouvelle, source=source, construire=construire),
                                        cwd=local or os.path.dirname(exe), env=env_enfant(), creationflags=drapeaux,
                                        close_fds=True)
        if garder is not None and p is not None:
            garder(p)
        return True
    except OSError:
        return False
