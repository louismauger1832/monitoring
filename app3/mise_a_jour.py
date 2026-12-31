"""Mise à jour de Monitoring 3.0 depuis GitHub, et retour à la 2.0 (J7, 31/12/2026).

Reprend la partie GitHub de app/mise_a_jour.py (2.0), en copie (la 3.0 n'importe jamais app/) : update.xml de la
dernière release → zip téléchargé, taille et SHA-256 vérifiés, décompressé (maj_github) → le MiseAJour.exe du zip
installe (ferme l'appli, range l'ancienne dans anciennes\\, copie, relance). Pas de partage, pas de construction.

Fondations (règle « Réfléchir aux fondations », ~/Projet/CLAUDE.md) :
  Besoin : Louis ouvre Réglages › Mise à jour, voit la version installée et la dernière publiée, clique « Vérifier »
  ou « Mettre à jour » ; l'appli se ferme, s'installe et se relance seule. Si la bêta le gêne, « Revenir à la 2.0 ».
  Ce qui ne doit jamais arriver : une installation à moitié faite, deux installations lancées par un double-clic,
  l'interface figée par le réseau, la 2.0 détruite.
  Règles toujours vraies :
    1. Un seul état (`MiseAJour.phase` et les champs lus) ; un seul endroit l'écrit : les méthodes `_sur_*`, dans le
       fil de l'interface (les fils de travail ne font qu'émettre un signal).
    2. Le réseau et le disque ne sont touchés que dans un fil ; l'interface ne fait que lire l'état.
    3. Une action longue (téléchargement, lancement de MiseAJour.exe) n'est lancée que depuis la phase « repos » ou
       « echec » : un 2e clic arrive en phase occupée et ne fait rien.
    4. Installer = MiseAJour.exe du zip, retour = MiseAJour.exe --revenir 2 : l'installation n'est écrite qu'une fois
       (maj/logique.py), complète ou pas du tout (version.txt en dernier, SHA-256, complet()).
Relecture : 8 s après le démarrage puis toutes les 30 min, seulement dans le .exe Windows (essais : `active`).
quitter.demande (MiseAJour.exe d'une version suivante) : lu toutes les 2 s, l'appli sort proprement.
Python 3.9.
"""
import os
import shutil
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

from . import ETIQUETTE, VERSION, maj_github, nom_version, numero, retour

DEMANDE = "quitter.demande"                     # même nom que maj/logique.py
DEMANDE_VALIDE_S = 120                          # une demande plus vieille est ignorée
INTERVALLE_MS = 30 * 60 * 1000
PREMIERE_MS = 8000
MAJEUR_RETOUR = 2                               # « Revenir à la 2.0 »

REPOS, LECTURE, TELECHARGEMENT, LANCE, ECHEC = "repos", "lecture", "telechargement", "lance", "echec"


def numeros(v):
    return retour.numeros(v)


def version_plus_recente(distante, locale=VERSION):
    a, b = numeros(distante), numeros(locale)
    return bool(a) and bool(b) and a > b


def dossier_local():
    return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Monitoring")


def dossier_github():
    return os.path.join(dossier_local(), "maj", "github")


def chemin_demande():
    return os.path.join(dossier_local(), "maj", DEMANDE)


def demande_pour_moi(chemin, pid=None, maintenant=None):
    """quitter.demande vise-t-il CE processus (son PID ou « tous ») et date-t-il de moins de 2 min ?"""
    try:
        age = (time.time() if maintenant is None else maintenant) - os.path.getmtime(chemin)
        with open(chemin, encoding="utf-8") as f:
            cible = f.read().strip()
    except (OSError, ValueError):
        return False
    if age > DEMANDE_VALIDE_S:
        return False
    return cible in ("tous", str(os.getpid() if pid is None else pid))


def env_enfant():
    """Environnement d'un programme lancé depuis le .exe, sans les variables du chargeur PyInstaller."""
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


def commande_installer(exe, nouvelle, source, pid=None):
    """Même ligne que la 2.0 (mode installation seule de MiseAJour.exe)."""
    return [exe, "--pid", str(os.getpid() if pid is None else pid), "--source", source,
            "--actuelle", numero(), "--nouvelle", nouvelle]


def commande_revenir(exe, pid=None, majeur=MAJEUR_RETOUR):
    return [exe, "--pid", str(os.getpid() if pid is None else pid), "--revenir", str(majeur),
            "--actuelle", numero()]


def lancer_maj_exe(exe_source, commande, local=None, popen=None):
    """Copie MiseAJour.exe en local (%LOCALAPPDATA%\\Monitoring\\maj) puis le lance détaché ; vrai si lancé.
    `commande(exe)` donne la ligne. Copie impossible (ancienne copie ouverte…) : lancé depuis sa place."""
    if not exe_source or not os.path.isfile(exe_source):
        return False
    local = local or os.path.join(dossier_local(), "maj")
    exe = exe_source
    try:
        os.makedirs(local, exist_ok=True)
        copie = os.path.join(local, "MiseAJour.exe")
        if os.path.normcase(os.path.abspath(copie)) != os.path.normcase(os.path.abspath(exe_source)):
            shutil.copy2(exe_source, copie)
        exe = copie
    except OSError:
        local = None
    drapeaux = 0
    for nom in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP"):
        drapeaux |= getattr(subprocess, nom, 0)
    _dll_par_defaut()
    try:
        (popen or subprocess.Popen)(commande(exe), cwd=local or os.path.dirname(exe), env=env_enfant(),
                                    creationflags=drapeaux, close_fds=True)
        return True
    except OSError:
        return False


def exe_retour(installee=None):
    """MiseAJour.exe utilisable pour le retour : celui posé à côté de Monitoring.exe (même version que l'appli),
    sinon la copie locale laissée par la dernière mise à jour."""
    for p in (os.path.join(installee or retour.installee_par_defaut(), "MiseAJour.exe"),
              os.path.join(dossier_local(), "maj", "MiseAJour.exe")):
        if os.path.isfile(p):
            return p
    return None


class MiseAJour(QObject):
    """État de la mise à jour (lu par Réglages) ; signaux : `change` (relire l'état), `quitter` (MiseAJour.exe est
    lancé ou demande la sortie : l'appli doit se fermer)."""
    change = Signal()
    quitter = Signal()
    _lu = Signal(object, str, float)            # (update.xml ou None, erreur, heure) : fil → interface
    _fini = Signal(bool, str)                    # (MiseAJour.exe lancé ?, raison) : fil → interface
    _progres = Signal(float)

    def __init__(self, parent=None, active=None, url=None, dossier=None, anciennes=None, installee=None,
                 demande=None, popen=None, demarrer=True):
        super().__init__(parent)
        self.active = (os.name == "nt" and getattr(sys, "frozen", False)) if active is None else bool(active)
        self.url = url or maj_github.URL_XML
        self.dossier = dossier or dossier_github()
        self.anciennes = anciennes or retour.anciennes_par_defaut()
        self.installee = installee or retour.installee_par_defaut()
        self.demande = demande or chemin_demande()
        self.popen = popen
        # ---- l'état (règle 1)
        self.phase = REPOS
        self.info = None                         # dernier update.xml lu (même s'il n'est pas plus récent)
        self.erreur = ""                         # dernière lecture ratée (la dernière bonne lecture reste)
        self.lu_a = None                         # heure de la dernière lecture réussie
        self.essai_a = None                      # heure de la dernière tentative
        self.progres = 0.0
        self.raison = ""                         # pourquoi la dernière action a échoué
        self.action = None                       # "installer" | "revenir" pendant TELECHARGEMENT / LANCE
        self.ancienne = retour.trouver(self.anciennes, MAJEUR_RETOUR)
        self._lu.connect(self._sur_lu)
        self._fini.connect(self._sur_fini)
        self._progres.connect(self._sur_progres)
        self._t = QTimer(self)
        self._t.setInterval(INTERVALLE_MS)
        self._t.timeout.connect(self.verifier)
        self._t_demande = QTimer(self)
        self._t_demande.setInterval(2000)
        self._t_demande.timeout.connect(self.surveiller)
        if self.active and demarrer:
            QTimer.singleShot(PREMIERE_MS, self.verifier)
            self._t.start()
            self._t_demande.start()
            threading.Thread(target=maj_github.menage, daemon=True, name="maj-menage",
                             args=(self.dossier, version_plus_recente)).start()

    # ---- lecture seule (pour Réglages)
    def nom_installe(self):
        return nom_version()

    def disponible(self):
        """La version lue sur GitHub si elle est plus récente que l'appli, sinon None."""
        i = self.info
        return i if i is not None and version_plus_recente(i["version"]) else None

    def occupe(self):
        return self.phase in (LECTURE, TELECHARGEMENT, LANCE)

    def raison_installer(self):
        """None si « Mettre à jour » peut servir, sinon pourquoi (infobulle du bouton grisé)."""
        if self.phase == LANCE:
            return "Mise à jour lancée : Monitoring va se fermer."
        if self.phase == TELECHARGEMENT:
            return "Téléchargement en cours."
        if not self.active:
            return "Possible seulement dans l'appli installée (Monitoring.exe sous Windows)."
        if self.disponible() is None:
            return "Aucune version plus récente lue sur GitHub." if self.lu_a else "GitHub pas encore lu : « Vérifier »."
        return None

    def raison_revenir(self):
        if self.phase in (TELECHARGEMENT, LANCE):
            return "Une mise à jour est en cours."
        if not self.active:
            return "Possible seulement dans l'appli installée (Monitoring.exe sous Windows)."
        if self.ancienne is None:
            return "Aucune 2.0 gardée sur ce PC."
        if exe_retour(self.installee) is None:
            return "MiseAJour.exe introuvable sur ce PC : retour impossible d'ici."
        return None

    # ---- actions (fil de l'interface)
    def verifier(self):
        """« Vérifier » ou minuteur : update.xml lu dans un fil. Ignoré si une action est déjà en cours."""
        if self.occupe():
            return False
        self.phase = LECTURE
        self.essai_a = time.time()
        self.ancienne = retour.trouver(self.anciennes, MAJEUR_RETOUR)
        self.change.emit()

        def lire():
            try:
                info, err = maj_github.lire(self.url), ""
            except maj_github.ErreurGithub as e:
                info, err = None, str(e)
            except Exception as e:   # noqa: BLE001     jamais bloqué sur « Lecture de GitHub… »
                info, err = None, f"Lecture de GitHub impossible ({type(e).__name__})"
            self._lu.emit(info, err, time.time())
        threading.Thread(target=lire, daemon=True, name="maj-github").start()
        return True

    def installer(self):
        """« Mettre à jour » : téléchargement vérifié puis MiseAJour.exe du zip. Vrai si lancé maintenant."""
        if self.occupe() or self.raison_installer() is not None:
            return False
        info = self.disponible()
        self.phase, self.action, self.progres, self.raison = TELECHARGEMENT, "installer", 0.0, ""
        self.change.emit()

        def faire():
            try:
                base = maj_github.telecharger(info, self.dossier, self._progres.emit)
            except maj_github.ErreurGithub as e:
                self._fini.emit(False, str(e))
                return
            except Exception as e:   # noqa: BLE001
                self._fini.emit(False, f"Erreur imprévue ({type(e).__name__})")
                return
            ok = lancer_maj_exe(os.path.join(base, "MiseAJour.exe"),
                                lambda exe: commande_installer(exe, info["version"], os.path.join(base, "Monitoring")),
                                popen=self.popen)
            self._fini.emit(ok, "" if ok else "MiseAJour.exe impossible à lancer (antivirus ?)")
        threading.Thread(target=faire, daemon=True, name="maj-installer").start()
        return True

    def revenir(self):
        """« Confirmer le retour » : MiseAJour.exe --revenir 2 (il ferme la 3.0, la range, réinstalle la 2.0)."""
        self.ancienne = retour.trouver(self.anciennes, MAJEUR_RETOUR)
        if self.occupe() or self.raison_revenir() is not None:
            self.change.emit()
            return False
        self.phase, self.action, self.raison = TELECHARGEMENT, "revenir", ""
        self.change.emit()
        exe = exe_retour(self.installee)

        def faire():
            ok = lancer_maj_exe(exe, commande_revenir, popen=self.popen)
            self._fini.emit(ok, "" if ok else "MiseAJour.exe impossible à lancer (antivirus ?)")
        threading.Thread(target=faire, daemon=True, name="maj-revenir").start()
        return True

    def surveiller(self):
        """Toutes les 2 s : MiseAJour.exe (d'une version suivante ou du retour) demande la sortie."""
        if demande_pour_moi(self.demande):
            self._t_demande.stop()
            self.quitter.emit()

    def arreter(self):
        self._t.stop()
        self._t_demande.stop()

    # ---- seuls endroits qui changent l'état (règle 1)
    def _sur_lu(self, info, err, quand):
        if info is not None:
            self.info, self.erreur, self.lu_a = info, "", quand
        else:
            self.erreur = err or "GitHub injoignable"
        if self.phase == LECTURE:
            self.phase = REPOS
        self.change.emit()

    def _sur_progres(self, x):
        if self.phase == TELECHARGEMENT and int(x * 100) != int(self.progres * 100):
            self.progres = x
            self.change.emit()

    def _sur_fini(self, ok, raison):
        if ok:
            self.phase = LANCE
            self.change.emit()
            self.quitter.emit()
            return
        self.phase, self.raison = ECHEC, raison
        self.change.emit()


# ---------------------------------------------------------------------------------------------- textes (purs)
def _heure(t):
    return time.strftime("%H:%M", time.localtime(t)) if t else "—"


def _jour(t):
    return time.strftime("%d/%m/%Y", time.localtime(t)) if t else "—"


def _date_xml(d):
    """« 2026-12-31 » -> « 31/12/2026 »."""
    try:
        a, m, j = d.split("-")
        return f"{int(j):02d}/{int(m):02d}/{int(a)}"
    except (ValueError, AttributeError):
        return ""


def raison_courte(r):
    """Raison d'un échec sans ce que l'état dit déjà (« rien n'est installé, réessaie » de maj_github, copie de la
    2.0) : la ligne d'état tient en deux lignes même en vif à 960 × 600."""
    r = (r or "échec inconnu").strip()
    for fin in (" : rien n'est installé, réessaie", ", rien n'est installé, réessaie", " : rien n'est installé",
                ", réessaie", " : réessaie"):
        if r.endswith(fin):
            r = r[:-len(fin)]
    return r.rstrip(" .")


def textes(m):
    """Textes de Réglages › Mise à jour, d'après l'état (purs, testables) : dict de (texte, rôle)."""
    i, dispo = m.info, m.disponible()
    t = {"installee": (f"Installée : {m.nom_installe()}", "texte")}
    if i is None:
        t["github"] = ("Sur GitHub : pas encore lue", "doux")
    else:
        quand = _date_xml(i.get("date", ""))
        t["github"] = (f"Sur GitHub : {i['version']}" + (f" · publiée le {quand}" if quand else "") +
                       ("" if dispo else " · à jour"), "texte" if dispo else "doux")
    if m.phase == LECTURE:
        etat = ("Lecture de GitHub…", "doux")
    elif m.phase == TELECHARGEMENT and m.action == "installer":
        etat = (f"Téléchargement {round(100 * m.progres)} % puis vérification (SHA-256)…", "att_txt")
    elif m.phase == TELECHARGEMENT:
        etat = ("Lancement du retour à la 2.0…", "att_txt")
    elif m.phase == LANCE:
        etat = ("Installation lancée : Monitoring se ferme et se relance tout seul.", "ok_txt")
    elif m.phase == ECHEC:
        etat = (f"Rien n'a été installé : {raison_courte(m.raison)}.", "danger_txt")
    elif m.erreur and not m.lu_a:
        etat = (f"{m.erreur} · essai à {_heure(m.essai_a)}", "att_txt")
    elif dispo:
        etat = (f"Version {dispo['version']} disponible : « Mettre à jour » l'installe et relance Monitoring.",
                "ok_txt")
    elif i is not None:
        etat = ("Monitoring est à jour.", "ok_txt")
    else:
        etat = ("GitHub pas encore lu : « Vérifier » le lit maintenant.", "doux")
    t["etat"] = etat
    if dispo and dispo.get("nouveautes"):
        t["details"] = ("Nouveautés : " + " · ".join(dispo["nouveautes"]), "doux")
    else:
        auto = ("Relue au démarrage puis toutes les 30 min" if m.active else
                "Relecture automatique seulement dans l'appli installée (Monitoring.exe)")
        lu = f" · dernière lecture à {_heure(m.lu_a)}" if m.lu_a else ""
        rate = f" · dernier essai raté à {_heure(m.essai_a)} ({m.erreur})" if m.erreur and m.lu_a else ""
        t["details"] = (auto + lu + rate + ".", "doux")
    a = m.ancienne
    if a is None:
        t["retour"] = ("Aucune 2.0 gardée sur ce PC : le retour n'est pas possible d'ici.", "doux")
    else:
        t["retour"] = (f"La {a['version']} est gardée sur ce PC (remplacée le {_jour(a['quand'])} à "
                       f"{_heure(a['quand'])}). Le retour ferme Monitoring, range la {numero()} (gardée elle aussi), "
                       f"réinstalle la {a['version']} et la relance.", "doux")
    t["secours"] = (f"Si la {numero()} ne s'ouvre plus : double-clic sur « {retour.FICHIER_SECOURS} » dans "
                    f"{m.installee}.", "doux")
    return t


__all__ = ["MiseAJour", "textes", "ETIQUETTE"]
