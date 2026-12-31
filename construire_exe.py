"""Monitoring : construit l'appli Windows (.exe) avec PyInstaller. À lancer SUR UN PC WINDOWS par
final\\executable\\1_construire.cmd (double-clic). Le Python du PC n'est pas modifié : tout se passe dans un
environnement à part, %LOCALAPPDATA%\\Monitoring\\construction (comme tension_servs\\construire_exe.py).

Étapes : environnement + PySide6, keyring, PyInstaller → copie des sources en local (le partage réseau est lent) →
PyInstaller en mode dossier (démarrage rapide, pas de décompression à chaque lancement) → résultat copié dans
final\\executable\\Monitoring (pour l'autre PC) → installation sur CE PC (2_installer.cmd fait le reste).
J7 (31/12/2026) : construit Monitoring 3.0 depuis app3/ (point d'entrée app3.fenetre.main, icône app3/monitoring.ico,
polices app3/ui/polices, version de app3/__init__.py) ; la 2.0 (app/) n'est plus construite. Dépendances de app3 :
PySide6-Essentials (QtCore, QtGui, QtWidgets, QtSvg), keyring, paramiko + pyte (terminal) ; plus de pypdfium2 (pas
d'aperçu PDF en 3.0). Dans le dossier Monitoring : aussi une copie de MiseAJour.exe et « Revenir a la 2.0.cmd »
(secours : retour à la 2.0 sans ouvrir la 3.0), posés AVANT version.txt. Options PyInstaller assemblées par
options_monitoring() / options_maj() (testées sous Linux : tests_appli3/test_empaquetage.py).
"""
import os
import shutil
import subprocess
import sys
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))                       # ...\monitoring\working
FINAL = os.path.join(os.path.dirname(ICI), "final", "executable")
LOCAL = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Monitoring", "construction")
VENV = os.path.join(LOCAL, "venv")
PY = os.path.join(VENV, "Scripts", "python.exe")
SOURCES = os.path.join(LOCAL, "sources")
SORTIE_LOCALE = os.path.join(LOCAL, "dist")
APP = "app3"                            # J7 : dossier du code construit (la 3.0)
PAQUETS = ["PySide6-Essentials", "keyring", "pyinstaller",
           "paramiko", "pyte"]          # terminal ssh (tire cryptography, bcrypt, PyNaCl ; pyte tire wcwidth)
# J7 : plus de pypdfium2 (aperçu PDF du cloud de la 2.0, absent de la 3.0)
SECOURS = "Revenir a la 2.0.cmd"        # J7 : working/maj/, posé à côté de Monitoring.exe
# v0.7 lot 2 : options PyInstaller du terminal ssh (paramiko charge ses algorithmes à la demande ; PyNaCl et wcwidth
# ont des bibliothèques compilées : collect-all les embarque avec leurs .pyd)
OPTIONS_SSH = ["--collect-submodules", "paramiko", "--collect-submodules", "pyte", "--collect-all", "nacl",
               "--collect-all", "wcwidth", "--hidden-import", "bcrypt", "--hidden-import", "cryptography"]
VERIF_SSH = "import paramiko, pyte, nacl.signing, bcrypt, cryptography; print('paramiko', paramiko.__version__, '/ pyte ok')"
VERIF_TK = "import tkinter, tkinter.ttk; print('tkinter', tkinter.TkVersion)"
# J10 lot I : second exécutable, MiseAJour.exe (fenêtre tkinter de mise à jour, working/maj/), posé à côté de
# 2_installer.cmd. Son échec n'empêche PAS Monitoring.exe : il est signalé par la ligne ALERTE_MAJ (1_construire.cmd
# la cherche dans construction.log et l'affiche).
ALERTE_MAJ = "ATTENTION : MiseAJour.exe NON construit"
# Lot O (07/12/2026, « je veux juste cliquer sur mettre a jour dans l'app ») : MiseAJour.exe lance ce script lui-même
# et suit son avancement par des lignes « @@… » (aussi présentes, sans gêne, dans construction.log de 1_construire.cmd) :
#   @@ETAPE <code>          verrou | paquets | sources | pyinstaller | maj | copie | fin
#   @@COPIE <fait> <total>  octets copiés vers le partage
#   @@VERROU_PRIS <texte>   un autre PC construit déjà (code de fin CODE_VERROU)
#   @@LOCALE <dossier>      version complète construite ici (avec version.txt) : MiseAJour.exe l'installe sans
#                           la relire sur le partage lent
# Verrou partagé (maj/verrou.py) : pris ici, donc valable pour MiseAJour.exe ET pour 1_construire.cmd.
CODE_VERROU = 4
CODE_PAQUETS = 5
CODE_CODE_CHANGE = 6      # correction 3a : VERSION a changé pendant la copie des sources (Claude modifiait le code)
CODE_BLOQUEE = 7          # correction 3b : témoin working\construction.bloquee posé par Claude (travaux en cours)
VERROU = os.path.join(ICI, "construction.verrou")
BLOQUEE = os.path.join(ICI, "construction.bloquee")
sys.path.insert(0, os.path.join(ICI, "maj"))
import verrou as _verrou  # noqa: E402  (working/maj/verrou.py, Python 3.9 sans dépendance)
VERIF_OUTILS = "import PySide6, keyring, PyInstaller; print('PySide6', PySide6.__version__, '/ PyInstaller ok')"


def lire_version(chemin):
    """VERSION de <chemin>/app3/__init__.py ; None si illisible."""
    import re
    try:
        with open(os.path.join(chemin, APP, "__init__.py"), encoding="utf-8") as f:
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
        return m.group(1) if m else None
    except OSError:
        return None


def verifier_non_bloquee(temoin=BLOQUEE):
    """Correction 3b : Claude pose working\\construction.bloquee pendant qu'il modifie le code (retiré quand VERSION
    est montée et le lot validé) : on ne construit pas un code à moitié modifié."""
    if os.path.exists(temoin):
        _dire("ÉCHEC : construction bloquée : le code du serveur est en cours de modification par Claude "
              f"(témoin {temoin}). Rien n'a été changé ; réessaie quand Claude a dit que la version est prête.")
        sys.exit(CODE_BLOQUEE)


def verifier_meme_version(debut, copie):
    """Correction 3a : la VERSION lue au début (partage) doit être celle des sources copiées (ce qui est construit)."""
    if not debut or debut != copie:
        _dire(f"ÉCHEC : le code a changé pendant la construction (VERSION {debut} au début, {copie} dans la copie "
              "des sources) : Claude modifiait sans doute le code. Rien n'a été posé sur le partage ; réessaie "
              "dans quelques minutes.")
        sys.exit(CODE_CODE_CHANGE)
    return copie


def jalon(code):
    """Ligne lue par MiseAJour.exe (lot O)."""
    print(f"@@ETAPE {code}", flush=True)


def suite_pip(code_pip, venv_neuf, paquets_ok):
    """Lot O : décision après « pip install --upgrade » (testable). Renvoie (suite, message) ; suite :
    « ok » | « continuer » (pas d'Internet, mais l'environnement déjà construit suffit) | « echec »."""
    if code_pip == 0:
        return "ok", ""
    if not venv_neuf and paquets_ok:
        return "continuer", ("ATTENTION : mise à jour des paquets impossible (pas d'Internet ?) : construction avec "
                             "les paquets déjà installés sur ce PC.")
    return "echec", ("ÉCHEC : installation des paquets impossible (pas d'Internet ?). La première construction sur "
                     "un PC télécharge PySide6, PyInstaller… (~150 Mo) : vérifie la connexion Internet puis "
                     "réessaie. Rien n'a été changé.")


def paquets(py=None, run=subprocess.run):
    """Environnement de construction + paquets (lot O : sans Internet, on garde un environnement complet)."""
    py = py or PY
    venv_neuf = not os.path.isfile(py)
    if venv_neuf:
        etape("Environnement à part (une seule fois, ~1 min)")
        run([sys.executable, "-m", "venv", VENV], check=True)
    etape("Paquets : " + ", ".join(PAQUETS) + " (la première fois : quelques minutes)")
    r = run([py, "-m", "pip", "install", "--disable-pip-version-check", "-q", "--upgrade", *PAQUETS])
    ok = True
    if r.returncode != 0:
        ok = all(run([py, "-c", v]).returncode == 0 for v in (VERIF_OUTILS, VERIF_SSH))
    suite, message = suite_pip(r.returncode, venv_neuf, ok)
    if suite == "echec":
        _dire(message)
        sys.exit(CODE_PAQUETS)
    if message:
        _dire(message)
    run([py, "-c", VERIF_SSH], check=True)        # v0.7 lot 2 : le terminal ssh s'importe bien


def prendre_verrou(chemin=VERROU):
    """Lot O : un seul PC construit à la fois. Pris → fil qui le rafraîchit chaque minute ; sinon sortie code 4."""
    pris, info = _verrou.prendre(chemin)
    if not pris:
        qui = _verrou.texte(info)
        print(f"@@VERROU_PRIS {qui}", flush=True)
        _dire(f"Construction déjà en cours sur {qui}. Attends qu'elle finisse : la nouvelle version s'installera "
              f"ensuite (bouton « Mettre à jour » ou 2_installer.cmd). Verrou : {chemin} (périmé après "
              f"{_verrou.PERIME_S // 60} min sans signe de vie).")
        sys.exit(CODE_VERROU)
    print(f"Verrou de construction pris ({_verrou.nom_pc()})", flush=True)

    def battre():
        perdu = False
        while True:
            time.sleep(_verrou.RAFRAICHIR_S)
            if not _verrou.rafraichir(chemin) and not perdu:     # correction 6 : jamais en silence
                perdu = True
                print("ATTENTION : verrou de construction perdu (repris par un autre PC, ou partage injoignable) : "
                      "une autre construction peut démarrer en même temps.", flush=True)
    threading.Thread(target=battre, daemon=True, name="verrou").start()


def options_monitoring(sources, local):
    """J7 : arguments PyInstaller de Monitoring.exe (3.0). Testés sous Linux (tests_appli3/test_empaquetage.py) :
    chaque paquet importé par app3 est couvert, les polices et l'icône vont là où app3 les cherche
    (Path(__file__).parent : _internal/app3/ui/polices, _internal/app3/monitoring.png)."""
    app = os.path.join(sources, APP)
    sep = os.pathsep
    return ["--noconfirm", "--clean", "--windowed", "--onedir",
            "--name", "Monitoring", "--icon", os.path.join(app, "monitoring.ico"),
            "--paths", sources,
            "--collect-submodules", APP,                   # pages importées par la fenêtre, et retour / mise à jour
            "--collect-submodules", "keyring", "--hidden-import", "keyring.backends.Windows",
            *OPTIONS_SSH,
            "--add-data", os.path.join(app, "monitoring.png") + sep + APP,
            "--add-data", os.path.join(app, "ui", "polices") + sep + APP + "/ui/polices",
            "--distpath", os.path.join(local, "dist"), "--workpath", os.path.join(local, "pyinstaller"),
            "--specpath", os.path.join(local, "pyinstaller"),
            os.path.join(sources, "lancer_monitoring.py")]


def options_maj(sources, local):
    """Arguments PyInstaller de MiseAJour.exe (tkinter, --onefile) ; J7 : + app3/retour.py (--revenir)."""
    src = os.path.join(sources, "maj")
    ico = os.path.join(sources, APP, "monitoring.ico")
    return ["--noconfirm", "--clean", "--windowed", "--onefile",
            "--name", "MiseAJour", "--icon", ico,
            "--paths", src, "--paths", sources, "--hidden-import", APP + ".retour",
            "--exclude-module", "PySide6",              # app3/__init__ et retour sont sans Qt : jamais embarqué
            "--add-data", ico + os.pathsep + ".",
            "--distpath", os.path.join(local, "dist_maj"), "--workpath", os.path.join(local, "pyinstaller_maj"),
            "--specpath", os.path.join(local, "pyinstaller_maj"),
            os.path.join(src, "maj_monitoring.py")]


IGNORE_SOURCES = ("__pycache__", "*.pyc", "tests", "tmp*", "demo.py")


def copier_sources(ici, sources):
    """Copie de travail jetable (le partage est lent) : app3 sans tests ni démonstration, maj, point d'entrée."""
    if os.path.isdir(sources):
        shutil.rmtree(sources)          # copie de travail jetable, recréée à chaque construction
    shutil.copytree(os.path.join(ici, APP), os.path.join(sources, APP),
                    ignore=shutil.ignore_patterns(*IGNORE_SOURCES))
    if os.path.isdir(os.path.join(ici, "maj")):           # J10 lot I : sources de MiseAJour.exe
        shutil.copytree(os.path.join(ici, "maj"), os.path.join(sources, "maj"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    with open(os.path.join(sources, "lancer_monitoring.py"), "w", encoding="utf-8") as f:
        f.write("import sys\nfrom app3.fenetre import main\nsys.exit(main())\n")


def manquants(dossier):
    """J7 : ce qui doit être dans le dossier construit (parties compilées du terminal, polices, icône) ; liste vide
    = complet. paramiko et pyte sont dans le PYZ (pas de dossier) ; nacl, bcrypt, cryptography ont des .pyd."""
    interne = os.path.join(dossier, "_internal")
    m = [p for p in ("nacl", "bcrypt", "cryptography") if not os.path.isdir(os.path.join(interne, p))]
    for rel in ((APP, "ui", "polices", "PlusJakartaSans.ttf"), (APP, "ui", "polices", "JetBrainsMono.ttf"),
                (APP, "monitoring.png")):
        if not os.path.isfile(os.path.join(interne, *rel)):
            m.append("/".join(rel))
    return m


def completer_dossier(dossier, maj_exe, sources):
    """J7 : copie de MiseAJour.exe et « Revenir a la 2.0.cmd » dans le dossier Monitoring construit (AVANT
    version.txt) ; le .cmd copie cet exe hors du dossier de l'appli puis le lance avec --revenir 2."""
    if maj_exe and os.path.isfile(maj_exe):
        shutil.copy2(maj_exe, os.path.join(dossier, "MiseAJour.exe"))
    secours = os.path.join(sources, "maj", SECOURS)
    if os.path.isfile(secours):
        shutil.copy2(secours, os.path.join(dossier, SECOURS))


def construire_maj():
    """Construit MiseAJour.exe (--onefile --windowed, tkinter) ; renvoie son chemin, ou None (raison affichée)."""
    try:
        etape("MiseAJour.exe (fenêtre de mise à jour, tkinter, ~1 min)")
        r = subprocess.run([PY, "-c", VERIF_TK])
        if r.returncode != 0:
            print(ALERTE_MAJ + " : tkinter absent du Python de ce PC (installeur python.org : cocher "
                  "« tcl/tk and IDLE »). Le bouton « Mettre à jour » utilisera 2_installer.cmd.", flush=True)
            return None
        subprocess.run([PY, "-m", "PyInstaller", *options_maj(SOURCES, LOCAL)], check=True)
        exe = os.path.join(LOCAL, "dist_maj", "MiseAJour.exe")
        if not os.path.isfile(exe):
            print(ALERTE_MAJ + " : MiseAJour.exe absent après PyInstaller.", flush=True)
            return None
        print("MiseAJour.exe construit", flush=True)
        return exe
    except Exception as e:   # noqa: BLE001  (CalledProcessError, OSError…) : Monitoring.exe continue
        print(ALERTE_MAJ + f" : {e!r}. Monitoring.exe est construit quand même ; le bouton « Mettre à jour » "
              "utilisera 2_installer.cmd.", flush=True)
        return None


def poser_maj(exe):
    """Copie MiseAJour.exe dans final\\executable (l'ancien rangé dans _anciennes) ; vrai si posé."""
    cible = os.path.join(FINAL, "MiseAJour.exe")
    try:
        if os.path.isfile(cible):
            ancien = os.path.join(FINAL, "_anciennes", "MiseAJour_" + time.strftime("%Y%m%d_%H%M%S") + ".exe")
            os.makedirs(os.path.dirname(ancien), exist_ok=True)
            shutil.move(cible, ancien)
        shutil.copy2(exe, cible)
        print(f"MiseAJour.exe posé : {cible}", flush=True)
        return True
    except OSError as e:
        print(ALERTE_MAJ + f" (copie dans final\\executable impossible : {e}).", flush=True)
        return False


def etape(t):
    print(f"\n== {t}", flush=True)


def _console(texte):
    """Correcteur J10 : la sortie va dans construction.log ; ce texte s'affiche AUSSI dans la fenêtre de
    1_construire.cmd (CONOUT$), pour que Louis voie la copie avancer. Sans console : rien."""
    try:
        with open("CONOUT$", "w", encoding="utf-8", errors="replace") as c:
            c.write(texte + "\n")
    except OSError:
        pass


def _dire(texte):
    print(texte, flush=True)
    _console(texte)


def copier_vers_partage(src, cible, pas_s=10.0):
    """Correcteur J10 (06/12/2026) : les constructions de 09:05 et 09:11 se sont arrêtées pendant la copie directe
    vers final\\executable\\Monitoring (partage réseau lent, ~0,2 Mo/s, rien d'affiché : fenêtre fermée en cours de
    route, 182 fichiers sur 383, pas de version.txt). Désormais : copie dans <cible>_copie_en_cours (progression dans
    la fenêtre et le journal toutes les ~10 s), contrôle (nombre de fichiers et tailles), PUIS l'ancienne version est
    rangée dans _anciennes et le dossier renommé. L'ancienne version reste complète et installable jusqu'au bout.
    version.txt est écrit après (par principal(), en tout dernier). Lève OSError avec un message clair."""
    fichiers = []
    for racine, dossiers, noms in os.walk(src):
        dossiers.sort()
        for n in sorted(noms):
            p = os.path.join(racine, n)
            fichiers.append((os.path.relpath(p, src), os.path.getsize(p)))
    total = sum(t for _, t in fichiers)
    tmp = cible + "_copie_en_cours"
    anciennes = os.path.join(FINAL, "_anciennes")
    os.makedirs(anciennes, exist_ok=True)
    if os.path.isdir(tmp):              # reste d'une copie interrompue : rangé, jamais supprimé
        reste = os.path.join(anciennes, "Monitoring_interrompu_" + time.strftime("%Y%m%d_%H%M%S"))
        shutil.move(tmp, reste)
        _dire(f"Copie interrompue précédente rangée dans {reste}")
    _dire(f"Copie de {len(fichiers)} fichiers ({total / 1048576:.0f} Mo) vers le partage : quelques minutes si le "
          "réseau est lent. NE PAS FERMER CETTE FENÊTRE.")
    t0 = dernier = time.monotonic()
    fait = 0
    print(f"@@COPIE 0 {total}", flush=True)
    for i, (rel, taille) in enumerate(fichiers, 1):
        dst = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(src, rel), dst)
        fait += taille
        maintenant = time.monotonic()
        if maintenant - dernier >= pas_s or i == len(fichiers):
            dernier = maintenant
            print(f"@@COPIE {fait} {total}", flush=True)
            vitesse = fait / max(0.001, maintenant - t0)
            reste_s = (total - fait) / vitesse if vitesse > 0 else 0
            _dire(f"  copie : {i}/{len(fichiers)} fichiers, {fait / 1048576:.0f}/{total / 1048576:.0f} Mo "
                  f"({vitesse / 1048576:.1f} Mo/s" + (f", encore ~{reste_s / 60:.0f} min)" if i < len(fichiers) else ")"))
    manquants = [rel for rel, taille in fichiers
                 if not os.path.isfile(os.path.join(tmp, rel)) or os.path.getsize(os.path.join(tmp, rel)) != taille]
    if manquants:
        raise OSError(f"copie incomplète ({len(manquants)} fichiers absents ou tronqués, ex. {manquants[0]})")
    ancien = None
    if os.path.isdir(cible):
        ancien = os.path.join(anciennes, "Monitoring_" + time.strftime("%Y%m%d_%H%M%S"))
        shutil.move(cible, ancien)      # jamais de suppression : l'ancienne version est rangée
    try:
        os.rename(tmp, cible)
    except OSError:
        if ancien and os.path.isdir(ancien) and not os.path.isdir(cible):
            shutil.move(ancien, cible)  # renommage impossible : l'ancienne version revient
        raise
    _dire(f"Copie finie en {(time.monotonic() - t0) / 60:.1f} min")


def principal():
    if os.name != "nt":
        sys.exit("À lancer sous Windows (1_construire.cmd).")
    verifier_non_bloquee()
    jalon("verrou")
    prendre_verrou()
    try:
        construire()
    finally:
        _verrou.rendre(VERROU)


def construire():
    version_debut = lire_version(ICI)               # correction 3a : comparée à celle des sources copiées
    print(f"Version du code : {version_debut}", flush=True)
    os.makedirs(LOCAL, exist_ok=True)
    jalon("paquets")
    paquets()

    jalon("sources")
    etape("Copie des sources en local")
    copier_sources(ICI, SOURCES)
    verifier_non_bloquee()                          # témoin posé pendant la préparation ?
    version = verifier_meme_version(version_debut, lire_version(SOURCES))

    jalon("pyinstaller")
    etape("Construction (PyInstaller, 2 à 5 min)")
    subprocess.run([PY, "-m", "PyInstaller", *options_monitoring(SOURCES, LOCAL)], check=True)
    exe = os.path.join(SORTIE_LOCALE, "Monitoring", "Monitoring.exe")
    if not os.path.isfile(exe):
        sys.exit("ÉCHEC : Monitoring.exe absent après la construction.")
    manquent = manquants(os.path.join(SORTIE_LOCALE, "Monitoring"))
    if manquent:   # J8 correcteur : la construction s'ARRÊTE (sinon le terminal ou l'apparence casseraient chez Louis)
        sys.exit("ÉCHEC : parties absentes de _internal : " + ", ".join(manquent) + ".\n"
                 "Rien n'a été copié dans final\\executable. Relancer 1_construire.cmd ; si ça recommence, "
                 "envoyer construction.log à Claude.")
    print("Parties compilées embarquées (ssh, polices, icône) : toutes", flush=True)
    jalon("maj")
    maj = construire_maj() if os.path.isdir(os.path.join(SOURCES, "maj")) else None   # J10 lot I (échec toléré)
    if maj is None and not os.path.isdir(os.path.join(SOURCES, "maj")):
        print(ALERTE_MAJ + " : dossier working\\maj absent.", flush=True)

    completer_dossier(os.path.join(SORTIE_LOCALE, "Monitoring"), maj, SOURCES)     # J7 : avant version.txt
    jalon("copie")
    etape("Copie pour l'autre PC (final\\executable\\Monitoring)")
    cible = os.path.join(FINAL, "Monitoring")
    try:                                    # correcteur J10 : dossier temporaire puis renommage (voir la fonction)
        copier_vers_partage(os.path.join(SORTIE_LOCALE, "Monitoring"), cible)
    except OSError as e:
        _dire(f"ÉCHEC pendant la copie vers le partage : {e}\n"
              f"L'ancienne version de final\\executable\\Monitoring n'a pas été remplacée ; la copie partielle est "
              f"dans {cible}_copie_en_cours (rangée à la prochaine construction).\n"
              "Vérifier le réseau (lecteur Z: / partage), puis relancer 1_construire.cmd. Si ça recommence : "
              "« regarde construction.log ».")
        sys.exit(3)
    maj_ok = poser_maj(maj) if maj else False             # J10 lot I : avant version.txt (écrit en dernier)
    # J7 (mise à jour automatique) : version lue par les appli installées ; écrite en dernier (copie complète d'abord)
    # correction 3a : version de la COPIE construite (et non relue sur le partage, qui a pu changer depuis)
    with open(os.path.join(cible, "version.txt"), "w", encoding="utf-8") as f:
        f.write(version + "\n")
    # lot O : même version.txt dans la construction locale, que MiseAJour.exe installe directement (pas de relecture
    # du partage lent) ; écrit APRÈS celui du partage (la version du partage est complète d'abord)
    locale = os.path.join(SORTIE_LOCALE, "Monitoring")
    try:
        with open(os.path.join(locale, "version.txt"), "w", encoding="utf-8") as f:
            f.write(version + "\n")
        print(f"@@LOCALE {locale}", flush=True)
    except OSError as e:
        print(f"version.txt local non écrit ({e}) : l'installation relira le partage", flush=True)
    jalon("fin")
    print(f"Fini : {exe} (version {version})\n       copie : {cible}")
    print("MiseAJour.exe : " + ("posé dans final\\executable" if maj_ok else
                                "ABSENT (voir la ligne « ATTENTION » plus haut) : repli sur 2_installer.cmd"))


if __name__ == "__main__":
    # correcteur J10 : toute fin anormale laisse une ligne claire dans construction.log (et 1_construire.cmd écrit
    # « Code de fin ») ; seule la fermeture de la fenêtre elle-même ne peut rien écrire.
    try:
        principal()
    except KeyboardInterrupt:
        _dire("INTERROMPU (Ctrl+C) : construction arrêtée. Relancer 1_construire.cmd.")
        sys.exit(130)
    except subprocess.CalledProcessError as e:
        _dire(f"ÉCHEC : la commande {e.cmd[:3] if isinstance(e.cmd, list) else e.cmd} a rendu le code {e.returncode} "
              "(détail au-dessus dans construction.log).")
        sys.exit(e.returncode or 1)
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        _dire("ÉCHEC inattendu (détail au-dessus dans construction.log) : dis à Claude « regarde construction.log ».")
        sys.exit(1)
