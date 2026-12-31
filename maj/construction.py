"""Construction + installation en un clic (lot O, 07/12/2026), sans interface : testable hors Windows.

Demande de Louis : « pour les prochaines maj je veux les faire direct depuis monitoring. Je veux plus a avoir a cliquer
sur 1 cmd et 2 cmd la je veux juste cliquer sur mettre a jour dans l'app ».

MiseAJour.exe --construire enchaîne (une seule fenêtre, étapes et pourcentage) :
  0) Vérification : version installée, version CONSTRUITE (partage final\\executable\\Monitoring\\version.txt) et
     version du CODE (partage working\\app\\__init__.py, VERSION : rien d'autre à tenir à jour). Déjà construite par
     l'autre PC → construction sautée. Un autre PC construit (verrou working\\construction.verrou) → attente de sa fin.
  1-4) Construction LOCALE : exactement construire_exe.py (le même que 1_construire.cmd, lu sur le partage, donc
     toujours à jour), lancé avec le Python du PC ; avancement lu dans ses lignes « @@ETAPE / @@COPIE / @@LOCALE » ;
     tout est écrit dans construction.log sur le partage (comme 1_construire.cmd) et dans une copie locale.
  5-9) Installation (logique.MiseAJour) depuis la construction locale (pas de relecture du partage lent) ou, si
     sautée, depuis le partage. Monitoring reste ouvert pendant la construction ; il n'est fermé (tout seul) qu'à
     l'étape 5.
Échec de construction : rien n'est touché (Monitoring tourne toujours, ancienne version installée), message clair,
« Voir le journal », « Réessayer ».
Tout ce qui touche le système passe par des fonctions injectables (Python, processus, horloge) : tests avec un faux
partage et un faux construire_exe.py. Python 3.9.
"""
import os
import queue
import re
import subprocess
import sys
import threading
import time
from typing import Callable, List, Optional

import logique
import verrou

RACINE_PARTAGE = r"\\100.64.0.10\Projet\monitoring"
ETAPES_CONSTRUCTION = ["Vérification des versions",
                       "Préparation (Python et paquets)",
                       "Construction de Monitoring.exe",
                       "Construction de MiseAJour.exe",
                       "Copie vers le partage (pour l'autre PC)"]
ETAPES = ETAPES_CONSTRUCTION + logique.ETAPES
N_C = len(ETAPES_CONSTRUCTION)
# part de la barre : construction 80 % (copie vers le partage lente, PyInstaller), installation 20 %
POIDS_CONSTRUCTION = [0.02, 0.10, 0.30, 0.08, 0.30]
DUREE_TYPE = {1: 90.0, 2: 240.0, 3: 60.0}      # s typiques (estimation de la barre pendant les étapes sans mesure)
JALONS = {"verrou": 1, "paquets": 1, "sources": 2, "pyinstaller": 2, "maj": 3, "copie": 4, "fin": 4}
ATTENTE_VERROU_S = 10.0
CODE_VERROU = 4                                  # = construire_exe.CODE_VERROU
BLOQUEE = "construction.bloquee"                 # = construire_exe.BLOQUEE (témoin de Claude, correction 3b)


# ---------------------------------------------------------------------------------------------- fonctions pures
def numeros(v):
    """« 0.9.7 (J10) » -> (0, 9, 7) ; rien de lisible -> () (même règle que app/mise_a_jour.py)."""
    m = re.match(r"\s*(\d+(?:\.\d+)*)", v or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def plus_recente(a, b):
    """a strictement plus récente que b (b illisible → a lisible suffit)."""
    na, nb = numeros(a), numeros(b)
    return bool(na) and (not nb or na > nb)


def fichier_version_code(travail_dir):
    """J7 : construire_exe.py construit app3 (3.0) s'il existe, sinon app (2.x) : la version du code est lue là."""
    for nom in ("app3", "app"):
        p = os.path.join(travail_dir, nom, "__init__.py")
        if os.path.isfile(p):
            return p
    return os.path.join(travail_dir, "app", "__init__.py")


def lire_version_code(chemin_init):
    """VERSION de working\\app\\__init__.py ; None si illisible."""
    try:
        with open(chemin_init, encoding="utf-8") as f:
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
        return m.group(1).strip()[:40] if m else None
    except OSError:
        return None


def decider(installee, construite, code):
    """« construire » | « installer » | « rien ». Le code fait foi ; la version construite suffit si elle est au moins
    aussi récente que le code (l'autre PC a déjà construit)."""
    if code and plus_recente(code, construite) and plus_recente(code, installee):
        return "construire"
    if construite and plus_recente(construite, installee):
        return "installer"
    return "rien"


def env_construction(env=None, meipass=None):
    """Environnement du Python de construction lancé depuis MiseAJour.exe (PyInstaller --onefile) : sans les
    variables du chargeur ni TCL_LIBRARY / TK_LIBRARY (posées par le crochet tkinter de PyInstaller vers son dossier
    temporaire : le contrôle tkinter de construire_exe.py échouerait et MiseAJour.exe ne serait pas construit), ni
    aucune variable qui pointe dans ce dossier ; sortie en UTF-8, sans tampon."""
    env = dict(os.environ if env is None else env)
    meipass = meipass if meipass is not None else getattr(sys, "_MEIPASS", None)
    propre = {}
    for k, v in env.items():
        ku = k.upper()
        if ku.startswith("_PYI_") or ku.startswith("_MEIPASS") or ku in ("TCL_LIBRARY", "TK_LIBRARY",
                                                                         "PYTHONHOME", "PYTHONPATH"):
            continue
        if meipass and meipass.lower() in str(v).lower() and ku != "PATH":
            continue
        propre[k] = v
    if meipass and "PATH" in {k.upper() for k in propre}:
        for k in list(propre):
            if k.upper() == "PATH":
                sep = ";" if ";" in propre[k] else os.pathsep
                propre[k] = sep.join(p for p in propre[k].split(sep) if meipass.lower() not in p.lower())
    propre["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    propre["PYTHONIOENCODING"] = "utf-8"
    propre["PYTHONUNBUFFERED"] = "1"
    return propre


def candidats_python(dossier_construction):
    """Python du PC pour lancer construire_exe.py : comme 1_construire.cmd (py -3 puis python), puis le Python de
    l'environnement de construction déjà créé (suffit sans Internet)."""
    return [["py", "-3"], ["python"], [os.path.join(dossier_construction, "venv", "Scripts", "python.exe")]]


def trouver_python(candidats, essayer):
    """Premier candidat dont `essayer(cmd + ["--version"])` répond « Python 3… » ; None sinon.
    essayer(cmd) -> (code, texte)."""
    for c in candidats:
        try:
            code, texte = essayer(list(c) + ["--version"])
        except (OSError, subprocess.SubprocessError):      # correction 9 : TimeoutExpired → candidat suivant
            continue
        if code == 0 and re.match(r"\s*Python 3\.", texte or ""):
            return list(c)
    return None


def _essayer_vrai(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30, env=env_construction(),
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def derniere_erreur(lignes):
    """Message d'échec à montrer : dernière ligne « ÉCHEC… » (construire_exe.py), sinon les dernières lignes."""
    for l in reversed(lignes):
        if l.strip().startswith(("ÉCHEC", "ECHEC")):
            return l.strip()
    reste = [l.strip() for l in lignes if l.strip() and not l.startswith("@@")]
    return " / ".join(reste[-3:]) or "aucun message"


def duree_lisible(s):
    s = int(max(0, s))
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


# ---------------------------------------------------------------------------------------------- journal
class JournalConstruction:
    """construction.log sur le partage (comme 1_construire.cmd : Claude le lit d'ici) + copie locale. Fichiers gardés
    ouverts (des milliers de lignes PyInstaller : pas d'ouverture SMB par ligne) ; une cible en erreur est lâchée.
    Correction 7 : le journal du PARTAGE (premier chemin) n'est vidé qu'une fois le verrou pris (activer_partage ;
    lignes d'avant gardées en mémoire), pour ne jamais effacer celui de l'autre PC qui construit ; sans verrou pris,
    les lignes y sont AJOUTÉES à la fin (fermer(ajouter=True)), sauf « verrou déjà pris »."""

    def __init__(self, chemins):
        self.chemins = [c for c in chemins if c]
        self._f = []
        self._attente = []                                  # type: List[str]
        self.partage_actif = False

    def _ouvrir(self, c, mode):
        try:
            os.makedirs(os.path.dirname(c), exist_ok=True)
            f = open(c, mode, encoding="utf-8")
            self._f.append(f)
            return f
        except OSError:
            return None

    def demarrer(self, entete):
        self.fermer()
        self._attente = []
        self.partage_actif = False
        for c in self.chemins[1:]:
            self._ouvrir(c, "w")
        self.ligne(entete)

    def activer_partage(self, mode="w"):
        if self.partage_actif or not self.chemins:
            return
        self.partage_actif = True
        f = self._ouvrir(self.chemins[0], mode)
        if f is not None:
            try:
                f.write("".join(self._attente))
                f.flush()
            except (OSError, ValueError):
                self._f.remove(f)
        self._attente = []

    def ligne(self, texte):
        t = texte.rstrip("\r\n") + "\n"
        if not self.partage_actif:
            self._attente.append(t)
        for f in list(self._f):
            try:
                f.write(t)
                f.flush()
            except (OSError, ValueError):
                self._f.remove(f)

    def fermer(self, ajouter=False):
        if ajouter and not self.partage_actif and self._attente:
            self.activer_partage("a")
        for f in self._f:
            try:
                f.close()
            except OSError:
                pass
        self._f = []

    def existant(self):
        """Premier journal lisible (partage, sinon copie locale)."""
        for c in self.chemins:
            if os.path.isfile(c):
                return c
        return None


# ---------------------------------------------------------------------------------------------- processus
def lancer_vrai(cmd, cwd, env):
    """Popen de construire_exe.py (sans fenêtre : MiseAJour.exe affiche l'avancement)."""
    if os.name == "nt" and getattr(sys, "frozen", False):
        try:
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)       # pas le dossier du chargeur PyInstaller
        except Exception:   # noqa: BLE001
            pass
    return subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# ---------------------------------------------------------------------------------------------- enchaînement
class Enchainement:
    """« travail » de la fenêtre (même interface que logique.MiseAJour : etapes, prochaine, journal, executer(),
    _rapporter, ouvrir_journal(), relancer_ancienne())."""

    def __init__(self, racine, cible, anciennes, pid=None, systeme=None, journal=None, rapporter=None,
                 dossier_construction=None, journal_local=None, python=None, essayer=None, lancer=None,
                 horloge=time.monotonic, dormir=time.sleep, horloge_verrou=time.time, pc=None,
                 attente_verrou=ATTENTE_VERROU_S, **options_maj):
        self.racine = racine
        self.partage = os.path.join(racine, "final", "executable")
        self.source_partage = os.path.join(self.partage, "Monitoring")
        self.travail_dir = os.path.join(racine, "working")
        self.script = os.path.join(self.travail_dir, "construire_exe.py")
        self.chemin_verrou = os.path.join(self.travail_dir, verrou.NOM)
        self.registre = os.path.join(self.partage, logique.REGISTRE)  # lot P : installations.log (quel PC, version)
        self.cible, self.anciennes = cible, anciennes
        self.pid = int(pid) if pid else None
        self.sys = systeme or logique.Systeme()
        self.journal = journal or logique.Journal(None)
        self._rapporter = rapporter                         # type: Optional[Callable]
        ch = logique.chemins_par_defaut()
        self.dossier_construction = dossier_construction or ch["construction"]
        self.jc = JournalConstruction([os.path.join(self.partage, "construction.log"),
                                       journal_local or os.path.join(os.path.dirname(ch["journal"]),
                                                                     "construction.log")])
        self.python = python                                # liste (cmd) imposée, sinon trouver_python
        self.essayer = essayer or _essayer_vrai
        self.lancer = lancer or lancer_vrai
        self.horloge, self.dormir, self.horloge_verrou = horloge, dormir, horloge_verrou
        self.pc = (pc or verrou.nom_pc()).lower()
        self.attente_verrou = attente_verrou
        self.options_maj = options_maj
        self.etapes = list(ETAPES)
        self.prochaine = 0
        self.mode = None                                    # construire | installer | rien
        self.source = None                                  # dossier installé ensuite
        self.versions = {}
        self.a_construit = False
        self.inst = None                                    # type: Optional[logique.MiseAJour]
        self._barre = 0.0
        self.bloquee = False
        self.interruptible = False                          # correction 8
        self.annule = False
        self._k = 0                                         # étape de construction en cours (pour l'erreur)
        self._echelle(construire=True)

    # -- événements
    def rapporter(self, *evt):
        if evt and evt[0] == "progres":                     # barre jamais en arrière (estimations, arrondis)
            evt = ("progres", max(self._barre, min(1.0, evt[1])), evt[2])
            self._barre = evt[1]
        if self._rapporter is not None:
            self._rapporter(evt)

    def _echelle(self, construire):
        if construire:
            self._poids_c = list(POIDS_CONSTRUCTION)
        else:                                               # construction sautée : l'installation prend la barre
            self._poids_c = [POIDS_CONSTRUCTION[0], 0.0, 0.0, 0.0, 0.0]
        self._base_inst = sum(self._poids_c)
        self._part_inst = 1.0 - self._base_inst

    def _progres_c(self, i, part, detail=""):
        self.rapporter("progres", sum(self._poids_c[:i]) + self._poids_c[i] * max(0.0, min(1.0, part)), detail)

    def _evt_installation(self, evt):
        """Événements de logique.MiseAJour → indices décalés, barre ramenée dans la part de l'installation."""
        if evt[0] == "etape":
            self.rapporter("etape", evt[1] + N_C, evt[2], evt[3])
        elif evt[0] == "progres":
            self.rapporter("progres", self._base_inst + self._part_inst * evt[1], evt[2])
        else:
            self.rapporter(*evt)

    # -- étape 0 : versions et verrou
    def _lire_versions(self):
        v = {"installee": logique.lire_version(self.cible),
             "construite": logique.lire_version(self.source_partage),
             "code": lire_version_code(fichier_version_code(self.travail_dir))}
        # correction 3b : témoin posé par Claude pendant qu'il modifie le code → version du code ignorée
        self.bloquee = os.path.exists(os.path.join(self.travail_dir, BLOQUEE))
        self.versions = dict(v)
        if self.bloquee:
            v["code"] = None
        return v

    def etape_verification(self):
        self.interruptible = True               # correction 8 : « Fermer » permis pendant cette étape
        try:
            self._verification()
        finally:
            self.interruptible = False

    def _verifier_annule(self):
        if self.annule:
            raise logique.ErreurMaj("annule", "Mise à jour annulée", "Fenêtre fermée : rien n'a été changé.")

    def _verification(self):
        i = 0
        self.rapporter("etape", i, "en_cours", "Lecture des versions sur le partage…")
        while True:
            self._verifier_annule()
            v = self._lire_versions()
            if v["code"] is None and v["construite"] is None and not self.bloquee:
                try:
                    os.listdir(self.partage)
                except OSError as e:
                    raise logique.classer(e, "source", self.partage)
                raise logique.ErreurMaj("partage", "Versions illisibles sur le partage",
                                        f"Ni {self.source_partage}\\version.txt ni la version du code ne sont "
                                        "lisibles. Clique sur Réessayer.")
            self.mode = decider(v["installee"], v["construite"], v["code"])
            if self.mode != "construire":
                break
            info = verrou.lire(self.chemin_verrou)
            t = self.horloge_verrou()
            if info is None or verrou.est_perime(info, t, self.pc, verrou.pid_vivant,
                                                 verrou._age(self.chemin_verrou, t)):
                break
            if str(info.get("pc", "")).lower() == self.pc:     # correction 8 : CE PC, PID vivant (1_construire.cmd)
                self.rapporter("etape", i, "en_cours",
                               f"Une construction tourne déjà sur ce PC (1_construire.cmd ?) depuis "
                               f"{verrou.texte(info, t).split(' depuis ', 1)[-1]} : attente de sa fin, puis "
                               "installation directe…")
                self._progres_c(i, 0.5, "Construction déjà en cours ici ; tu peux fermer cette fenêtre.")
            else:
                self.rapporter("etape", i, "en_cours",
                               f"Construction en cours sur {verrou.texte(info, t)} : attente de sa fin, puis "
                               "installation directe…")
                self._progres_c(i, 0.5, "L'autre PC construit la nouvelle version ; rien à faire ici "
                                        "(tu peux fermer cette fenêtre).")
            self.dormir(self.attente_verrou)
        txt = {"construire": f"Version {v['code']} à construire (construite sur le partage : "
                             f"{v['construite'] or 'aucune'})",
               "installer": f"Version {v['construite']} déjà construite sur le partage : construction sautée",
               "rien": (f"Nouvelle version en préparation sur le serveur (Claude modifie le code) : réessaie quand "
                        f"il a dit qu'elle est prête. Installée : {v['installee'] or '?'}" if self.bloquee else
                        f"Monitoring est déjà à jour ({v['installee'] or '?'})")}[self.mode]
        self.journal.ecrire("vérification : " + txt + f" — installée {v['installee']}, construite "
                            f"{v['construite']}, code {v['code']}")
        if self.mode == "installer":
            self._echelle(construire=False)
            self.source = self.source_partage
            for k in range(1, N_C):
                self.rapporter("etape", k, "fait", "Sautée : déjà construite (par l'autre PC)")
        self.rapporter("etape", i, "fait", txt)

    # -- étapes 1 à 4 : construire_exe.py
    def etape_construction(self):
        py = self.python or trouver_python(candidats_python(self.dossier_construction), self.essayer)
        if py is None:
            raise logique.ErreurMaj("python", "Python introuvable sur ce PC",
                                    "La construction a besoin de Python 3 (python.org, cocher « Add python.exe to "
                                    "PATH » et « tcl/tk »). Sinon : construis depuis l'autre PC, puis clique sur "
                                    "« Mettre à jour » ici.")
        if not os.path.isfile(self.script):
            try:
                os.listdir(self.travail_dir)
            except OSError as e:
                raise logique.classer(e, "source", self.travail_dir)
            raise logique.ErreurMaj("source", "construire_exe.py introuvable", f"{self.script} manque.")
        os.makedirs(self.dossier_construction, exist_ok=True)
        cmd = list(py) + ["-u", self.script]
        self.jc.demarrer(f"==== {time.strftime('%d/%m/%Y %H:%M:%S')} sur {self.pc} (MiseAJour.exe, bouton "
                         f"« Mettre à jour ») ====")
        self.jc.ligne("Commande : " + " ".join(cmd))
        logique.noter_registre(self.registre, f"construction lancée sur {self.pc}")       # lot P : jamais bloquant
        self.journal.ecrire("construction : " + " ".join(cmd))
        lignes = []                                         # type: List[str]
        locale = None
        k = self._k = 1
        debut_k = self.horloge()
        self.rapporter("etape", k, "en_cours", "Démarrage de la construction…")
        try:
            proc = self.lancer(cmd, self.dossier_construction, env_construction())
        except OSError as e:
            self.jc.ligne(f"Lancement impossible : {e}")
            self.jc.fermer(ajouter=True)
            raise logique.ErreurMaj("python", "Construction impossible à lancer", f"{' '.join(cmd)} : {e}")
        file = queue.Queue()

        def lire():
            try:
                for brut in proc.stdout:
                    file.put(brut.decode("utf-8", "replace") if isinstance(brut, bytes) else brut)
            except (OSError, ValueError):
                pass
            file.put(None)
        threading.Thread(target=lire, daemon=True, name="construction-sortie").start()
        dernier = ""
        verrou_pris = None
        while True:
            try:
                l = file.get(timeout=1.0)
            except queue.Empty:
                l = ""
            if l is None:
                break
            l = l.rstrip("\r\n")
            if l:
                self.jc.ligne(l)
                lignes.append(l)
                if len(lignes) > 400:
                    del lignes[:200]
            if l.startswith("@@ETAPE "):
                nouveau = JALONS.get(l.split()[1], k)
                if nouveau != k:
                    self.rapporter("etape", k, "fait", "")
                    for j in range(k + 1, nouveau):
                        self.rapporter("etape", j, "fait", "")
                    k, debut_k = nouveau, self.horloge()
                    self._k = k
                    self.rapporter("etape", k, "en_cours", "")
                continue
            if l.startswith("@@COPIE "):
                try:
                    fait, total = (int(x) for x in l.split()[1:3])
                except ValueError:
                    continue
                self._progres_c(4, fait / total if total else 1.0,
                                f"Copie vers le partage : {logique.taille_lisible(fait)} / "
                                f"{logique.taille_lisible(total)} · {duree_lisible(self.horloge() - debut_k)}")
                continue
            if l.startswith("@@LOCALE "):
                locale = l[len("@@LOCALE "):].strip()
                continue
            if l.startswith("Verrou de construction pris"):
                self.jc.activer_partage()                   # correction 7 : seulement maintenant
            if l.startswith("@@VERROU_PRIS"):
                verrou_pris = l[len("@@VERROU_PRIS"):].strip()
                continue
            if l and not l.startswith("@@"):
                dernier = l.strip()[:120]
            if k != 4:
                ecoule = self.horloge() - debut_k
                part = min(0.95, ecoule / DUREE_TYPE.get(k, 120.0))
                self._progres_c(k, part, f"{ETAPES_CONSTRUCTION[k]} · {duree_lisible(ecoule)}"
                                + (f" · {dernier}" if dernier else ""))
        code = proc.wait()
        try:
            if proc.stdout is not None:
                proc.stdout.close()                         # relecteur 07/12 : tube refermé
        except OSError:
            pass
        self.jc.ligne(f"Code de fin : {code}")
        self.jc.fermer(ajouter=code != CODE_VERROU)
        self.journal.ecrire(f"construction : code de fin {code}")
        if code == CODE_VERROU:
            self.prochaine = 0                              # un autre PC a pris le verrou juste avant : attente
            raise logique.ErreurMaj("verrou", "L'autre PC construit déjà",
                                    f"Construction en cours sur {verrou_pris or 'un autre PC'}. Clique sur "
                                    "Réessayer : la fenêtre attendra sa fin puis installera directement.")
        if code != 0:
            raise logique.ErreurMaj("construction", "La construction a échoué",
                                    derniere_erreur(lignes) + "\nRien n'a été changé : l'ancienne version reste "
                                    "installée et Monitoring continue de tourner. « Voir le journal » pour le détail.")
        for j in range(k, N_C):
            self.rapporter("etape", j, "fait", "")
        self.a_construit = True
        v = self.versions.get("code")
        if locale and os.path.isfile(os.path.join(locale, logique.NOM_EXE)) and \
                logique.lire_version(locale) == logique.lire_version(self.source_partage):
            self.source = locale                            # même contenu, sans relire le partage lent
        else:
            self.source = self.source_partage
        self.versions["construite"] = logique.lire_version(self.source_partage) or v
        self.rapporter("etape", N_C - 1, "fait", f"Version {self.versions['construite']} construite et posée sur "
                                                 "le partage")

    # -- déroulé
    def executer(self):
        """Comme logique.MiseAJour.executer() : reprend à `prochaine` ; ne lève pas ; vrai si fini."""
        self.journal.ecrire(f"--- mise à jour en un clic (étape {self.prochaine + 1}, pid {self.pid})")
        while self.prochaine < N_C:
            i = self.prochaine
            self.rapporter("etape", i, "en_cours", "")
            try:
                if i == 0:
                    self.etape_verification()
                    if self.mode == "rien":
                        self.rapporter("progres", 1.0, "Rien à faire")
                        self.rapporter("fin", ("Nouvelle version en préparation par Claude : rien à installer pour "
                                               "l'instant." if self.bloquee else
                                               f"Monitoring est déjà à jour ({self.versions.get('installee') or '?'})."))
                        self.prochaine = len(self.etapes)
                        return True
                    self.prochaine = 1 if self.mode == "construire" else N_C
                else:
                    self.etape_construction()
                    self.prochaine = N_C
            except Exception as e:   # noqa: BLE001
                err = e if isinstance(e, logique.ErreurMaj) else (
                    logique.classer(e, "source") if isinstance(e, OSError) else
                    logique.ErreurMaj("autre", "Erreur inattendue", repr(e)))
                self.journal.ecrire(f"ÉCHEC {ETAPES[i]} : {err.titre} — {err.detail}")
                if err.genre != "verrou":
                    self.prochaine = 0 if i == 0 else 1
                if i > 0:
                    for j in range(i, max(i, self._k)):
                        self.rapporter("etape", j, "fait", "")
                self.rapporter("etape", self._k if i > 0 else i, "erreur", err.titre)
                self._barre = 0.0 if self.prochaine <= 1 else self._barre     # Réessayer : la barre repart
                self.rapporter("erreur", err.titre, err.detail)
                return False
        if self.inst is None:
            options = dict(self.options_maj)
            options.setdefault("registre", self.registre)
            options.setdefault("machine", self.pc)
            self.inst = logique.MiseAJour(self.source, self.cible, self.anciennes, pid=self.pid, systeme=self.sys,
                                          journal=self.journal, rapporter=self._evt_installation, **options)
        ok = self.inst.executer()
        self.prochaine = N_C + self.inst.prochaine
        return ok

    # -- après un échec
    def relancer_ancienne(self):
        """Échec pendant l'installation (Monitoring déjà fermé) : l'ancienne version est relancée."""
        return self.inst.relancer_ancienne() if self.inst is not None else False

    def ouvrir_journal(self):
        """« Voir le journal » : construction.log (partage, sinon copie locale) si la construction a été lancée,
        sinon maj.log."""
        c = None
        if self.prochaine >= 1 and self.prochaine <= N_C and self.mode == "construire":
            c = self.jc.existant()
        c = c or self.journal.chemin or self.jc.existant()
        return bool(c) and self.sys.ouvrir(c)
