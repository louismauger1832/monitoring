"""Lot O (07/12/2026) : mise à jour en un clic (construction + installation), sans Windows ni écran.

Louis : « je veux juste cliquer sur mettre a jour dans l'app » puis « le taskkill monitoring doit se faire seul ».
Faux partage dans un dossier temporaire (racine/working/app/__init__.py, racine/final/executable/Monitoring), FAUX
construire_exe.py (vrai sous-processus Python qui écrit les mêmes lignes « @@… » et les mêmes fichiers), faux
système (PID, taskkill, fichier verrouillé), verrou partagé entre « deux PC ». Jamais PyInstaller ici.
"""
import errno
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI / "maj"), str(ICI / "tests_appli"), str(ICI)]

import construction as C  # noqa: E402
import logique as L  # noqa: E402
import verrou as V  # noqa: E402
from test_maj_logique import FauxSysteme, faire_installe, faire_source  # noqa: E402


@pytest.fixture(autouse=True)
def local_temporaire(tmp_path, monkeypatch):
    """%LOCALAPPDATA% dans le dossier temporaire (quitter.demande, journaux) : rien n'est écrit dans ~."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LOCALAPPDATA"))


# ---------------------------------------------------------------------------------------------- faux partage
FAUX_CONSTRUIRE = textwrap.dedent('''
    """Faux construire_exe.py : mêmes lignes @@ et mêmes fichiers que le vrai, sans PyInstaller."""
    import os, re, sys, time
    ICI = os.path.dirname(os.path.abspath(__file__))
    FINAL = os.path.join(os.path.dirname(ICI), "final", "executable")
    mode = open(os.path.join(ICI, "mode.txt")).read().strip() if os.path.exists(os.path.join(ICI, "mode.txt")) else "ok"
    open(os.path.join(ICI, "lancements.txt"), "a").write(os.getcwd() + "|" + os.environ.get("TCL_LIBRARY", "-") + "\\n")
    print("@@ETAPE verrou", flush=True)
    if mode == "verrou":
        print("@@VERROU_PRIS pc-portable depuis 10:00 (il y a 2 min)", flush=True)
        sys.exit(4)
    if mode == "bloquee":
        print("ÉCHEC : construction bloquée : le code du serveur est en cours de modification par Claude", flush=True)
        sys.exit(7)
    print("Verrou de construction pris (fauxpc)", flush=True)
    print("@@ETAPE paquets"); print("Collecting PySide6-Essentials", flush=True)
    if mode == "internet":
        print("ÉCHEC : installation des paquets impossible (pas d'Internet ?). Rien n'a été changé.", flush=True)
        sys.exit(5)
    print("@@ETAPE sources"); print("@@ETAPE pyinstaller")
    for i in range(5):
        print(f"INFO: PyInstaller ligne {i}", flush=True)
    if mode == "compile":
        print("ÉCHEC : parties compilées absentes de _internal : nacl.", flush=True)
        sys.exit(1)
    print("@@ETAPE maj"); print("MiseAJour.exe construit", flush=True)
    print("@@ETAPE copie", flush=True)
    version = re.search(r'VERSION = "([^"]+)"', open(os.path.join(ICI, "app", "__init__.py"), encoding="utf-8").read()).group(1)
    locale = os.path.join(os.environ["FAUX_LOCAL"], "dist", "Monitoring")
    cible = os.path.join(FINAL, "Monitoring")
    for d in (locale, cible):
        os.makedirs(os.path.join(d, "_internal"), exist_ok=True)
        open(os.path.join(d, "Monitoring.exe"), "wb").write(b"MZ nouveau " + version.encode())
        open(os.path.join(d, "_internal", "Qt6Core.dll"), "wb").write(b"q" * 300000)
    total = 300000
    for fait in (0, 100000, 200000, 300000):
        print(f"@@COPIE {fait} {total}", flush=True)
    open(os.path.join(cible, "version.txt"), "w", encoding="utf-8").write(version + "\\n")
    open(os.path.join(locale, "version.txt"), "w", encoding="utf-8").write(version + "\\n")
    print(f"@@LOCALE {locale}"); print("@@ETAPE fin"); print("Fini", flush=True)
''')


def faux_partage(tmp_path, code="0.9.8 (J10)", construite="0.9.7 (J10)"):
    racine = tmp_path / "partage" / "monitoring"
    (racine / "working" / "app").mkdir(parents=True)
    (racine / "working" / "app" / "__init__.py").write_text(f'"""doc"""\nVERSION = "{code}"\n', encoding="utf-8")
    (racine / "working" / "construire_exe.py").write_text(FAUX_CONSTRUIRE, encoding="utf-8")
    if construite:
        faire_source(racine / "final" / "executable" / "Monitoring", version=construite, gros=1000)
    else:
        (racine / "final" / "executable").mkdir(parents=True)
    return racine


def monde(tmp_path, code="0.9.8 (J10)", construite="0.9.7 (J10)", installee="0.9.7 (J10)", **k):
    racine = faux_partage(tmp_path, code, construite)
    cible = tmp_path / "Programs" / "Monitoring"
    if installee:
        faire_installe(cible, installee)
    local = tmp_path / "LOCALAPPDATA" / "Monitoring" / "construction"
    os.environ["FAUX_LOCAL"] = str(local)
    evts = []
    fs = k.pop("systeme", None) or FauxSysteme(t_fermeture=1.0)
    e = C.Enchainement(str(racine), str(cible), str(tmp_path / "anciennes"), pid=4242, systeme=fs,
                       journal=L.Journal(str(tmp_path / "maj.log")), rapporter=evts.append,
                       dossier_construction=str(local), journal_local=str(tmp_path / "construction_local.log"),
                       python=k.pop("python", [sys.executable]), pc="pc-fixe", **k)
    return e, fs, evts, racine, cible


def etats(evts, i):
    return [e[2] for e in evts if e[0] == "etape" and e[1] == i]


# ---------------------------------------------------------------------------------------------- fonctions pures
def test_versions_et_decision():
    assert C.numeros("0.9.10 (J11)") == (0, 9, 10) and C.numeros("x") == ()
    assert C.plus_recente("0.9.10", "0.9.9") and not C.plus_recente("0.9.9", "0.9.9")
    assert C.decider("0.9.7", "0.9.7", "0.9.8") == "construire"
    assert C.decider("0.9.7", "0.9.8", "0.9.8") == "installer"          # l'autre PC a déjà construit
    assert C.decider("0.9.6", "0.9.8", "0.9.8 (J10)") == "installer"
    assert C.decider("0.9.8", "0.9.8", "0.9.8") == "rien"
    assert C.decider("0.9.8", "0.9.7", "0.9.8") == "rien"               # ce PC est déjà à jour
    assert C.decider("0.9.7", "0.9.8", None) == "installer"             # code illisible : version construite
    assert C.decider(None, None, "0.9.8") == "construire"


def test_lire_version_code(tmp_path):
    p = tmp_path / "__init__.py"
    p.write_text('"""Monitoring : VERSION = "faux" dans la doc"""\nVERSION = "0.9.8 (J10)"\n', encoding="utf-8")
    assert C.lire_version_code(str(p)) == "0.9.8 (J10)"
    assert C.lire_version_code(str(tmp_path / "absent.py")) is None
    vrai = C.lire_version_code(str(ICI / "app" / "__init__.py"))
    from app import VERSION
    assert vrai == VERSION                                              # cohérent avec le vrai code, sans fichier en plus


def test_environnement_de_construction_sans_pyinstaller_ni_tcl():
    env = {"PATH": r"C:\Windows;C:\T\_MEI123;C:\Python39", "TCL_LIBRARY": r"C:\T\_MEI123\tcl", "TK_LIBRARY": "x",
           "_PYI_APPLICATION_HOME_DIR": "y", "_MEIPASS2": "z", "PYTHONPATH": "p", "AUTRE": r"C:\T\_MEI123\a",
           "USERNAME": "louis"}
    e = C.env_construction(env, meipass=r"C:\T\_MEI123")
    for k in ("TCL_LIBRARY", "TK_LIBRARY", "_PYI_APPLICATION_HOME_DIR", "_MEIPASS2", "PYTHONPATH", "AUTRE"):
        assert k not in e
    assert "_MEI123" not in e["PATH"]
    assert e["USERNAME"] == "louis" and e["PYTHONIOENCODING"] == "utf-8" and e["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


def test_trouver_python():
    vus = []

    def essayer(cmd):
        vus.append(cmd)
        if cmd[0] == "py":
            raise OSError("introuvable")
        if cmd[0] == "python":
            return 9009, "Python est introuvable ; exécutez sans arguments pour installer depuis le Microsoft Store"
        return 0, "Python 3.9.13"
    c = C.candidats_python(r"C:\L\construction")
    assert c[0] == ["py", "-3"] and c[-1][0].endswith("python.exe")
    assert C.trouver_python(c, essayer) == c[-1]                        # repli : Python du venv de construction
    assert C.trouver_python([["python"]], essayer) is None
    assert vus[0] == ["py", "-3", "--version"]


def test_derniere_erreur():
    assert C.derniere_erreur(["a", "ÉCHEC : x", "b"]) == "ÉCHEC : x"
    assert C.derniere_erreur(["@@ETAPE copie", "Traceback", "OSError: y"]) == "Traceback / OSError: y"


# ---------------------------------------------------------------------------------------------- verrou
def test_verrou_un_seul_pc(tmp_path):
    ch = str(tmp_path / V.NOM)
    t = [1000.0]
    assert V.prendre(ch, "pc-fixe", 11, horloge=lambda: t[0]) == (True, None)
    pris, info = V.prendre(ch, "pc-portable", 22, horloge=lambda: t[0] + 60)
    assert not pris and info["pc"] == "pc-fixe"
    assert "pc-fixe depuis" in V.texte(info, 1000.0 + 360) and "il y a 6 min" in V.texte(info, 1000.0 + 360)
    assert not V.rendre(ch, "pc-portable", 22) and os.path.exists(ch)    # jamais le verrou d'un autre
    assert V.rafraichir(ch, "pc-fixe", 11, horloge=lambda: 2000.0)
    assert V.lire(ch)["heure"] == 2000.0 and V.lire(ch)["debut"] == 1000.0
    assert not V.rafraichir(ch, "pc-portable", 22)
    assert V.rendre(ch, "pc-fixe", 11) and not os.path.exists(ch)
    assert V.prendre(ch, "pc-portable", 22)[0]


def test_verrou_perime(tmp_path):
    ch = str(tmp_path / V.NOM)
    vivant = lambda pid: True                                           # noqa: E731
    assert V.prendre(ch, "pc-fixe", 11, horloge=lambda: 1000.0, vivant=vivant)[0]
    # autre PC, 29 min après : encore valable ; 31 min sans signe de vie : périmé et repris
    assert not V.prendre(ch, "pc-portable", 22, horloge=lambda: 1000.0 + 29 * 60, vivant=vivant)[0]
    assert V.prendre(ch, "pc-portable", 22, horloge=lambda: 1000.0 + 31 * 60, vivant=vivant)[0]
    assert V.lire(ch)["pc"] == "pc-portable"
    # rafraîchi : valable au-delà de 30 min après le début, mais pas au-delà de 2 h
    info = {"pc": "x", "pid": 1, "debut": 0.0, "heure": 3000.0}
    assert not V.est_perime(info, 3000.0 + 60, "pc-fixe", vivant)
    assert V.est_perime(dict(info, heure=7000.0), 7300.0, "pc-fixe", vivant)
    # même PC, PID mort (fenêtre de 1_construire.cmd fermée) : repris tout de suite
    info = {"pc": "pc-fixe", "pid": 99999999, "debut": 1000.0, "heure": 1000.0}
    assert V.est_perime(info, 1010.0, "pc-fixe", lambda pid: False)
    assert not V.est_perime(info, 1010.0, "pc-portable", lambda pid: False)   # autre PC : PID non jugé
    # illisible : jugé par l'âge du fichier
    assert not V.est_perime({}, 0, "a", vivant, age_fichier=10)
    assert V.est_perime({}, 0, "a", vivant, age_fichier=V.PERIME_S + 1)
    assert V.pid_vivant(os.getpid()) and not V.pid_vivant(None)


def test_verrou_deux_pc_en_meme_temps(tmp_path):
    """20 « PC » prennent le verrou au même instant : un seul l'obtient (O_EXCL)."""
    ch = str(tmp_path / V.NOM)
    resultats = []
    depart = threading.Event()

    def pc(n):
        depart.wait()
        resultats.append(V.prendre(ch, f"pc{n}", n)[0])
    fils = [threading.Thread(target=pc, args=(n,)) for n in range(20)]
    for f in fils:
        f.start()
    depart.set()
    for f in fils:
        f.join()
    assert resultats.count(True) == 1


# ---------------------------------------------------------------------------------------------- construire_exe.py
def test_construire_exe_pip_sans_internet(monkeypatch, capsys):
    import construire_exe as CE
    assert CE.suite_pip(0, True, False) == ("ok", "")
    assert CE.suite_pip(1, False, True)[0] == "continuer"
    s, m = CE.suite_pip(1, True, False)
    assert s == "echec" and "pas d'Internet" in m
    assert CE.suite_pip(1, False, False)[0] == "echec"               # venv incomplet : pas de construction bancale
    monkeypatch.setattr(CE, "_console", lambda t: None)

    class R:
        def __init__(self, c):
            self.returncode = c
    appels = []

    def run_sans_internet(cmd, check=False):
        appels.append(cmd)
        code = 1 if "pip" in cmd else 0
        if check and code:
            raise subprocess.CalledProcessError(code, cmd)
        return R(code)
    # environnement déjà là (fichier python existant) : on continue avec les paquets installés
    py = Path(sys.executable)
    CE.paquets(str(py), run=run_sans_internet)
    assert "pas d'Internet" in capsys.readouterr().out
    assert any("-c" in c and CE.VERIF_OUTILS in c for c in appels)
    # premier essai sur ce PC (pas d'environnement) : arrêt clair, code 5
    with pytest.raises(SystemExit) as ex:
        CE.paquets("/nexiste/pas/python.exe", run=run_sans_internet)
    assert ex.value.code == CE.CODE_PAQUETS
    assert "ÉCHEC : installation des paquets impossible" in capsys.readouterr().out


def test_construire_exe_verrou_et_progression_copie(tmp_path, monkeypatch, capsys):
    import construire_exe as CE
    monkeypatch.setattr(CE, "_console", lambda t: None)
    ch = str(tmp_path / V.NOM)
    assert V.prendre(ch, "pc-portable", 22, vivant=lambda p: True)[0]   # l'autre PC construit
    with pytest.raises(SystemExit) as ex:
        CE.prendre_verrou(ch)
    assert ex.value.code == CE.CODE_VERROU == C.CODE_VERROU
    assert "@@VERROU_PRIS pc-portable depuis" in capsys.readouterr().out
    V.rendre(ch, "pc-portable", 22)
    CE.prendre_verrou(ch)
    assert V.lire(ch)["pid"] == os.getpid()
    assert V.rendre(ch)
    # copie vers le partage : lignes @@COPIE croissantes jusqu'au total
    src = faire_source(tmp_path / "dist" / "Monitoring", gros=200000)
    monkeypatch.setattr(CE, "FINAL", str(tmp_path / "final"))
    CE.copier_vers_partage(str(src), str(tmp_path / "final" / "Monitoring"), pas_s=0)
    copies = [l.split() for l in capsys.readouterr().out.splitlines() if l.startswith("@@COPIE")]
    faits = [int(c[1]) for c in copies]
    assert faits == sorted(faits) and faits[0] == 0 and faits[-1] == int(copies[-1][2])


def test_construire_exe_jalons_connus():
    """Chaque @@ETAPE écrit par construire_exe.py est connu de MiseAJour.exe."""
    import re
    texte = (ICI / "construire_exe.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'jalon\("(\w+)"\)', texte))
    assert codes == {"verrou", "paquets", "sources", "pyinstaller", "maj", "copie", "fin"}
    assert codes <= set(C.JALONS)


# ---------------------------------------------------------------------------------------------- enchaînement
def test_un_clic_construction_puis_installation(tmp_path):
    e, fs, evts, racine, cible = monde(tmp_path)
    assert e.executer(), [x for x in evts if x[0] == "erreur"]
    # installé depuis la construction LOCALE (pas de relecture du partage lent), version du code
    assert (cible / "Monitoring.exe").read_bytes() == b"MZ nouveau 0.9.8 (J10)"
    assert L.lire_version(str(cible)) == "0.9.8 (J10)"
    assert e.source.endswith(os.path.join("construction", "dist", "Monitoring"))
    assert L.lire_version(str(racine / "final" / "executable" / "Monitoring")) == "0.9.8 (J10)"   # pour l'autre PC
    # les 10 étapes cochées dans l'ordre, barre croissante jusqu'à 100 %
    for i in range(len(C.ETAPES)):
        assert etats(evts, i)[-1] == "fait", (i, etats(evts, i))
    fr = [x[1] for x in evts if x[0] == "progres"]
    assert fr == sorted(fr) and fr[-1] == 1.0
    assert any("Copie vers le partage" in x[2] for x in evts if x[0] == "progres")
    assert evts[-1][0] == "fin"
    # journal : construction.log sur le partage (comme 1_construire.cmd) + copie locale
    log = (racine / "final" / "executable" / "construction.log").read_text(encoding="utf-8")
    assert "MiseAJour.exe" in log and "INFO: PyInstaller ligne 4" in log and log.strip().endswith("Code de fin : 0")
    assert (tmp_path / "construction_local.log").read_text(encoding="utf-8") == log
    # construire_exe.py lancé hors du partage (cwd local), sans TCL_LIBRARY de PyInstaller
    cwd, tcl = (racine / "working" / "lancements.txt").read_text().strip().split("|")
    assert cwd == e.dossier_construction and tcl == "-"
    # Monitoring fermé seulement à l'installation, relancé
    assert fs.lances == [(str(cible / "Monitoring.exe"), str(cible))]


def test_echec_de_construction_rien_n_est_touche(tmp_path):
    e, fs, evts, racine, cible = monde(tmp_path)
    (racine / "working" / "mode.txt").write_text("compile")
    assert not e.executer()
    err = [x for x in evts if x[0] == "erreur"][-1]
    assert err[1] == "La construction a échoué"
    assert "parties compilées absentes" in err[2] and "continue de tourner" in err[2]
    assert (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"               # ancienne version
    assert L.lire_version(str(racine / "final" / "executable" / "Monitoring")) == "0.9.7 (J10)"
    assert fs.appels == [] and fs.t == 0                                       # Monitoring jamais touché
    assert not os.path.exists(L.chemin_demande())                             # ni même prié de quitter
    assert etats(evts, 2)[-1] == "erreur" and e.prochaine == 1
    log = (racine / "final" / "executable" / "construction.log").read_text(encoding="utf-8")
    assert "Code de fin : 1" in log
    # « Voir le journal » ouvre construction.log
    ouverts = []
    fs.ouvrir = lambda c: ouverts.append(c) or True
    assert e.ouvrir_journal() and ouverts == [str(racine / "final" / "executable" / "construction.log")]
    # Réessayer après correction : construction refaite puis installation
    (racine / "working" / "mode.txt").write_text("ok")
    assert e.executer()
    assert L.lire_version(str(cible)) == "0.9.8 (J10)"


def test_pas_d_internet_message_clair(tmp_path):
    e, fs, evts, racine, cible = monde(tmp_path)
    (racine / "working" / "mode.txt").write_text("internet")
    assert not e.executer()
    err = [x for x in evts if x[0] == "erreur"][-1]
    assert "pas d'Internet" in err[2] and (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"


def test_deja_construite_par_l_autre_pc_installation_directe(tmp_path):
    def interdit(*a, **k):
        raise AssertionError("aucune construction ne doit être lancée")
    e, fs, evts, racine, cible = monde(tmp_path, construite="0.9.8 (J10)", lancer=interdit)
    assert e.executer()
    assert e.mode == "installer" and e.source == str(racine / "final" / "executable" / "Monitoring")
    for i in range(1, C.N_C):
        assert etats(evts, i) == ["fait"] and any("Sautée" in x[3] for x in evts if x[0] == "etape" and x[1] == i)
    fr = [x[1] for x in evts if x[0] == "progres"]
    assert fr == sorted(fr) and fr[-1] == 1.0
    assert not (racine / "final" / "executable" / "construction.log").exists()   # journal de l'autre PC intact


def test_l_autre_pc_construit_attente_puis_installation(tmp_path):
    """Verrou tenu par pc-portable : attente (sans toucher au journal), il finit → installation directe."""
    tours = []

    def dormir(s):
        tours.append(s)
        if len(tours) == 3:                         # l'autre PC finit : version.txt écrit, verrou rendu
            v = racine / "final" / "executable" / "Monitoring" / "version.txt"
            v.write_text("0.9.8 (J10)\n", encoding="utf-8")
            V.rendre(str(racine / "working" / V.NOM), "pc-portable", 22)

    def interdit(*a, **k):
        raise AssertionError("aucune construction ne doit être lancée")
    e, fs, evts, racine, cible = monde(tmp_path, dormir=dormir, lancer=interdit)
    assert V.prendre(str(racine / "working" / V.NOM), "pc-portable", 22)[0]
    (racine / "final" / "executable" / "construction.log").write_text("journal de pc-portable\n")
    assert e.executer()
    assert len(tours) == 3 and e.mode == "installer"
    assert any("Construction en cours sur pc-portable" in x[3] for x in evts if x[0] == "etape" and x[1] == 0)
    assert (racine / "final" / "executable" / "construction.log").read_text() == "journal de pc-portable\n"
    assert L.lire_version(str(cible)) == "0.9.8 (J10)"


def test_l_autre_pc_echoue_on_construit_ici(tmp_path):
    def dormir(s):
        V.rendre(str(racine / "working" / V.NOM), "pc-portable", 22)    # verrou rendu, version.txt inchangé
    e, fs, evts, racine, cible = monde(tmp_path, dormir=dormir)
    assert V.prendre(str(racine / "working" / V.NOM), "pc-portable", 22)[0]
    assert e.executer() and e.a_construit and L.lire_version(str(cible)) == "0.9.8 (J10)"


def test_verrou_pris_juste_avant_par_l_autre_pc(tmp_path):
    e, fs, evts, racine, cible = monde(tmp_path)
    (racine / "working" / "mode.txt").write_text("verrou")
    assert not e.executer()
    err = [x for x in evts if x[0] == "erreur"][-1]
    assert err[1] == "L'autre PC construit déjà" and "pc-portable" in err[2]
    assert e.prochaine == 0 and (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"


def test_python_introuvable(tmp_path):
    e, fs, evts, racine, cible = monde(tmp_path, python=None, essayer=lambda cmd: (9009, "introuvable"))
    assert not e.executer()
    err = [x for x in evts if x[0] == "erreur"][-1]
    assert err[1] == "Python introuvable sur ce PC" and "autre PC" in err[2]


def test_deja_a_jour(tmp_path):
    e, fs, evts, racine, cible = monde(tmp_path, code="0.9.8", construite="0.9.8", installee="0.9.8")
    assert e.executer() and e.mode == "rien" and evts[-1][0] == "fin" and fs.appels == []


def test_partage_injoignable(tmp_path):
    e, fs, evts, racine, cible = monde(tmp_path)
    e.racine = str(tmp_path / "rien")
    e.partage = str(tmp_path / "rien" / "final" / "executable")
    e.source_partage = os.path.join(e.partage, "Monitoring")
    e.travail_dir = str(tmp_path / "rien" / "working")
    assert not e.executer()
    assert [x for x in evts if x[0] == "erreur"][-1][1].startswith("Partage du serveur injoignable")


def test_echec_d_installation_relance_l_ancienne(tmp_path, monkeypatch):
    e, fs, evts, racine, cible = monde(tmp_path)
    vrai = L.copier_fichiers

    def casse(*a, **k):
        raise OSError(errno.ENOSPC, "plein")
    monkeypatch.setattr(L, "copier_fichiers", casse)
    assert not e.executer()
    assert (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"             # remise en place
    assert e.relancer_ancienne() and fs.lances[-1][0] == str(cible / "Monitoring.exe")
    monkeypatch.setattr(L, "copier_fichiers", vrai)
    assert e.executer() and L.lire_version(str(cible)) == "0.9.8 (J10)"


# ---------------------------------------------------------------------------------------------- fermeture autonome
class SystemeObeissant(FauxSysteme):
    """Monitoring 0.9.7+ : quitte dès que quitter.demande est écrit."""

    def demander_fermeture(self, pid):
        super().demander_fermeture(pid)
        self.t_fermeture = self.t + 0.5


def test_fermeture_par_demande_propre_sans_taskkill(tmp_path):
    fs = SystemeObeissant(t_fermeture=None)
    e, fs, evts, racine, cible = monde(tmp_path, systeme=fs)
    assert e.executer()
    assert not [a for a in fs.appels if a and a[0] in ("/PID", "/IM")] and not e.inst.forcee
    assert not os.path.exists(L.chemin_demande())                     # retirée : le Monitoring relancé ne la voit pas


def test_monitoring_tetu_arrete_seul_sans_tuer_miseajour(tmp_path):
    """Ni PID qui meurt seul, ni demande lue : arrêt forcé tout seul ; jamais /T ni MiseAJour.exe."""
    m, fs = L.MiseAJour.__new__(L.MiseAJour), None
    src = faire_source(tmp_path / "s", gros=10)
    cible = tmp_path / "c"
    faire_installe(cible)

    class Tetu(FauxSysteme):
        def taskkill(self, args):
            self.appels.append(list(args))
            if args[0] == "/IM":                     # seul l'arrêt par le nom finit le dernier Monitoring.exe
                self.tue = True
            return 0, "OK"
    fs = Tetu(t_fermeture=None, nom_vivant=True)
    evts = []
    m = L.MiseAJour(str(src), str(cible), str(tmp_path / "a"), pid=4242, systeme=fs, rapporter=evts.append)
    assert m.executer()
    tk = [a for a in fs.appels if a and a[0] in ("/PID", "/IM")]
    assert tk[0] == ["/PID", "4242", "/F"] and ["/IM", "Monitoring.exe", "/F"] in tk
    assert all("/T" not in a and "MiseAJour.exe" not in a for a in tk)
    assert fs.t >= L.DELAI_FORCE and m.forcee


def test_plusieurs_tours_d_arret_force(tmp_path):
    class DeuxiemeTour(FauxSysteme):
        def taskkill(self, args):
            self.appels.append(list(args))
            if sum(1 for a in self.appels if a[0] == "/PID") >= 2:
                self.tue = True
            return 0, "OK"
    fs = DeuxiemeTour(t_fermeture=None)
    src = faire_source(tmp_path / "s", gros=10)
    m = L.MiseAJour(str(src), str(tmp_path / "c"), str(tmp_path / "a"), pid=7, systeme=fs)
    assert m.executer()
    assert sum(1 for a in fs.appels if a[0] == "/PID") == 2


def test_fichier_exe_verrouille_puis_libere(tmp_path):
    class Verrouille(FauxSysteme):
        libre_a = 3.0

        def fichier_libre(self, chemin):
            self.appels.append(["libre?", os.path.basename(chemin)])
            return self.t >= self.libre_a
    fs = Verrouille(t_fermeture=0.0)
    src = faire_source(tmp_path / "s", gros=10)
    cible = tmp_path / "c"
    faire_installe(cible)
    evts = []
    m = L.MiseAJour(str(src), str(cible), str(tmp_path / "a"), pid=7, systeme=fs, rapporter=evts.append)
    assert m.executer()
    assert any("libération de Monitoring.exe" in x[3] for x in evts if x[0] == "etape" and x[1] == 0)
    # jamais libéré : erreur claire (Réessayer refait l'arrêt forcé), rien rangé
    fs2 = Verrouille(t_fermeture=0.0)
    fs2.libre_a = 1e9
    cible2 = tmp_path / "c2"
    faire_installe(cible2)
    evts2 = []
    m2 = L.MiseAJour(str(src), str(cible2), str(tmp_path / "a2"), pid=7, systeme=fs2, rapporter=evts2.append)
    assert not m2.executer()
    assert [x for x in evts2 if x[0] == "erreur"][-1][1] == "Monitoring.exe encore verrouillé"
    assert ["/IM", "Monitoring.exe", "/F"] in fs2.appels or ["/PID", "7", "/F"] in fs2.appels   # forcé à mi-chemin
    assert (cible2 / "Monitoring.exe").read_bytes() == b"MZ ancien" and m2.prochaine == 0


def test_vrai_processus_obeit_a_la_demande(tmp_path):
    """Faux Monitoring réel (sous-processus) qui lit quitter.demande comme l'appli : Systeme réel, aucun taskkill."""
    if os.name == "nt":
        pytest.skip("essai Linux")
    demande = L.chemin_demande()
    os.makedirs(os.path.dirname(demande), exist_ok=True)
    enfant = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f'''
        import os, time
        while True:
            try:
                if open({demande!r}).read().strip() in ("tous", str(os.getpid())):
                    break
            except OSError:
                pass
            time.sleep(0.05)
    ''')])
    try:
        src = faire_source(tmp_path / "s", gros=10)
        appels = []

        class Sys(L.Systeme):
            def pid_vivant(self, pid):
                enfant.poll()
                return enfant.returncode is None

            def taskkill(self, args):
                appels.append(args)
                return 1, "interdit"

            def lancer(self, exe, cwd):
                pass

            def raccourcis(self, cible):
                return True, "essai"
        m = L.MiseAJour(str(src), str(tmp_path / "c"), str(tmp_path / "a"), pid=enfant.pid, systeme=Sys(),
                        pas_attente=0.05)
        t0 = time.time()
        assert m.executer()
        assert time.time() - t0 < 5 and appels == [] and enfant.wait(2) == 0
        assert not os.path.exists(demande)
    finally:
        if enfant.poll() is None:
            enfant.kill()


def test_syntaxe_python_39():
    import ast
    for f in ("logique.py", "maj_monitoring.py", "construction.py", "verrou.py"):
        ast.parse((ICI / "maj" / f).read_text(encoding="utf-8"), feature_version=(3, 9))
    ast.parse((ICI / "construire_exe.py").read_text(encoding="utf-8"), feature_version=(3, 9))


def test_arguments_construire_et_anciens_appels(tmp_path, monkeypatch):
    """maj_monitoring : --construire → Enchainement ; sans → installation seule (appels des appli 0.9.2-0.9.6).
    tkinter absent de ce serveur : module remplacé par un faux le temps de l'import (fenêtre non construite ici)."""
    import types
    if "maj_monitoring" not in sys.modules:
        try:
            import tkinter  # noqa: F401
        except ImportError:
            faux = types.ModuleType("tkinter")
            faux.ttk = types.ModuleType("tkinter.ttk")
            monkeypatch.setitem(sys.modules, "tkinter", faux)
            monkeypatch.setitem(sys.modules, "tkinter.ttk", faux.ttk)
    import maj_monitoring as MM
    racine = faux_partage(tmp_path)
    cible = tmp_path / "Programs" / "Monitoring"
    faire_installe(cible, "0.9.7 (J10)")
    a = MM.arguments(["--pid", "77", "--source", str(racine / "final" / "executable" / "Monitoring"), "--actuelle",
                      "0.9.7 (J10)", "--cible", str(cible), "--construire", "--racine", str(racine),
                      "--journal", str(tmp_path / "maj.log")])
    travail, actuelle, nouvelle = MM.preparer(a)
    assert isinstance(travail, C.Enchainement) and travail.pid == 77 and travail.etapes == C.ETAPES
    assert (actuelle, nouvelle) == ("0.9.7 (J10)", "0.9.8 (J10)")
    a = MM.arguments(["--pid", "77", "--source", str(racine / "final" / "executable" / "Monitoring"), "--actuelle",
                      "0.9.6 (J10)", "--nouvelle", "0.9.7 (J10)", "--cible", str(cible)])
    travail, actuelle, nouvelle = MM.preparer(a)
    assert isinstance(travail, L.MiseAJour) and nouvelle == "0.9.7 (J10)"



# ---------------------------------------------------------------------------------------------- corrections du relecteur
def test_c1_version_txt_copie_en_dernier(tmp_path):
    src = faire_source(tmp_path / "s", gros=10)
    plan, _ = L.plan_copie(str(src))
    assert plan[-1][0] == "version.txt" and plan[-2][0] == "Monitoring.exe"
    assert os.path.join("_internal", "base_library.zip") in [r for r, _ in plan[:-2]]


def test_c1_copie_coupee_a_mi_chemin_n_est_pas_prise_pour_complete(tmp_path):
    """Copie tuée à 50 % (PC éteint) : pas de version.txt dans l'installation → MiseAJour la refait (pas « rien »)."""
    src = faire_source(tmp_path / "s", version="0.9.8 (J10)", gros=4 * 1024 * 1024)
    plan, total = L.plan_copie(str(src))
    cible = tmp_path / "Programs" / "Monitoring"

    class Coupure(Exception):
        pass

    def progres(nf, n, o, tot, nom):
        if o >= tot / 2:
            raise Coupure()
    with pytest.raises(Coupure):
        L.copier_fichiers(str(src), str(cible), plan, progres, morceau=256 * 1024, pas_s=0)
    assert cible.is_dir() and not (cible / "version.txt").exists() and L.lire_version(str(cible)) is None
    assert C.decider(L.lire_version(str(cible)), "0.9.8 (J10)", "0.9.8 (J10)") == "installer"
    assert C.decider(L.lire_version(str(cible)), "0.9.7 (J10)", "0.9.8 (J10)") == "construire"


class FermeMaisVerrouille(FauxSysteme):
    """Scénario du relecteur : Monitoring arrêté, mais Monitoring.exe jamais libéré."""

    def fichier_libre(self, chemin):
        return False


def test_c2_echec_pendant_la_fermeture_relance_l_ancienne(tmp_path):
    fs = FermeMaisVerrouille(t_fermeture=0.0)
    src = faire_source(tmp_path / "s", gros=10)
    cible = tmp_path / "c"
    faire_installe(cible)
    evts = []
    m = L.MiseAJour(str(src), str(cible), str(tmp_path / "a"), pid=1234, systeme=fs, rapporter=evts.append)
    assert not m.executer() and m.prochaine == 0
    assert [x for x in evts if x[0] == "erreur"][-1][1] == "Monitoring.exe encore verrouillé"
    assert m.relancer_ancienne() and fs.lances == [(str(cible / "Monitoring.exe"), str(cible))]
    # pas de relance si Monitoring n'a jamais été prié de fermer, ou s'il tourne encore
    m2 = L.MiseAJour(str(src), str(cible), str(tmp_path / "a"), pid=1234, systeme=FauxSysteme())
    assert not m2.relancer_ancienne()
    fs3 = FauxSysteme(t_fermeture=None, taskkill_efficace=False)
    m3 = L.MiseAJour(str(src), str(cible), str(tmp_path / "a"), pid=1234, systeme=fs3)
    assert not m3.executer() and not m3.relancer_ancienne() and fs3.lances == []


def test_c5_demande_retiree_meme_en_cas_d_echec(tmp_path):
    fs = FermeMaisVerrouille(t_fermeture=0.0)
    src = faire_source(tmp_path / "s", gros=10)
    cible = tmp_path / "c"
    faire_installe(cible)
    vus = []
    vrai = fs.demander_fermeture

    def demander(pid):
        vrai(pid)
        vus.append(os.path.exists(L.chemin_demande()))
    fs.demander_fermeture = demander
    m = L.MiseAJour(str(src), str(cible), str(tmp_path / "a"), pid=1234, systeme=fs)
    assert not m.executer()
    assert vus == [True] and not os.path.exists(L.chemin_demande())


def test_c3a_code_change_pendant_la_construction(capsys, monkeypatch):
    import construire_exe as CE
    monkeypatch.setattr(CE, "_console", lambda t: None)
    assert CE.verifier_meme_version("0.9.8 (J10)", "0.9.8 (J10)") == "0.9.8 (J10)"
    for debut, copie in (("0.9.8 (J10)", "0.9.9 (J10)"), (None, None)):
        with pytest.raises(SystemExit) as ex:
            CE.verifier_meme_version(debut, copie)
        assert ex.value.code == CE.CODE_CODE_CHANGE
    assert "le code a changé pendant la construction" in capsys.readouterr().out
    # J7 (31/12/2026) : construire_exe.py construit app3 ; construction.py lit la version au même endroit
    assert CE.lire_version(str(ICI)) == C.lire_version_code(C.fichier_version_code(str(ICI)))
    assert C.fichier_version_code(str(ICI)).endswith(os.path.join("app3", "__init__.py"))
    # principal() : témoin vérifié AVANT le verrou, comparaison après la copie des sources, version.txt = copie
    texte = (ICI / "construire_exe.py").read_text(encoding="utf-8")
    assert texte.index("verifier_non_bloquee()\n    jalon(\"verrou\")") < texte.index("prendre_verrou()\n    try:")
    assert "version = verifier_meme_version(version_debut, lire_version(SOURCES))" in texte
    assert 'with open(os.path.join(ICI, "app", "__init__.py")' not in texte


def test_c3b_temoin_construction_bloquee(tmp_path, capsys, monkeypatch):
    import construire_exe as CE
    monkeypatch.setattr(CE, "_console", lambda t: None)
    t = tmp_path / "construction.bloquee"
    CE.verifier_non_bloquee(str(t))                                     # pas de témoin : rien
    t.write_text("")
    with pytest.raises(SystemExit) as ex:
        CE.verifier_non_bloquee(str(t))
    assert ex.value.code == CE.CODE_BLOQUEE and "construction bloquée" in capsys.readouterr().out
    # à côté de construire_exe.py, quel que soit le nom du dossier (working ici, autre chose dans une copie du dépôt)
    assert os.path.abspath(CE.BLOQUEE) == os.path.join(os.path.dirname(os.path.abspath(CE.__file__)), C.BLOQUEE)
    # MiseAJour : code ignoré tant que le témoin est là → rien à faire (ou installation d'une version déjà construite)
    def interdit(*a, **k):
        raise AssertionError("aucune construction ne doit être lancée")
    e, fs, evts, racine, cible = monde(tmp_path / "m", lancer=interdit)
    (racine / "working" / C.BLOQUEE).write_text("")
    assert e.executer() and e.mode == "rien" and "préparation par Claude" in evts[-1][1] and fs.appels == []
    e2, fs2, evts2, racine2, cible2 = monde(tmp_path / "m2", construite="0.9.8 (J10)", lancer=interdit)
    (racine2 / "working" / C.BLOQUEE).write_text("")
    assert e2.executer() and e2.mode == "installer" and L.lire_version(str(cible2)) == "0.9.8 (J10)"
    # course : témoin posé après la vérification → construire_exe.py refuse, message clair, rien touché
    e3, fs3, evts3, racine3, cible3 = monde(tmp_path / "m3")
    (racine3 / "working" / "mode.txt").write_text("bloquee")
    assert not e3.executer()
    assert "construction bloquée" in [x for x in evts3 if x[0] == "erreur"][-1][2]
    assert (cible3 / "Monitoring.exe").read_bytes() == b"MZ ancien"


def test_c4_arguments_sans_stderr(monkeypatch):
    import types
    try:
        import tkinter  # noqa: F401
    except ImportError:
        faux = types.ModuleType("tkinter")
        faux.ttk = types.ModuleType("tkinter.ttk")
        monkeypatch.setitem(sys.modules, "tkinter", faux)
        monkeypatch.setitem(sys.modules, "tkinter.ttk", faux.ttk)
    import maj_monitoring as MM
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(sys, "stdout", None)
    with pytest.raises(SystemExit) as ex:                               # comme en --windowed : pas d'AttributeError
        MM.arguments(["--inconnu"])
    assert ex.value.code == 2 and sys.stderr is not None


def test_c6_course_sur_verrou_perime(tmp_path, monkeypatch):
    """B a lu le verrou périmé ; A le reprend juste avant que B l'écarte : B remet celui de A et renonce."""
    ch = str(tmp_path / V.NOM)
    with open(ch, "w") as f:
        json.dump({"pc": "vieux", "pid": 1, "debut": 0, "heure": 0}, f)
    vrai_age = V._age
    fait = []

    def age(chemin, maintenant):
        if not fait:                                    # A passe entre la lecture et l'écartement de B
            fait.append(1)
            os.replace(ch, ch + ".perime.a")
            V._ecrire_neuf(ch, {"pc": "a", "pid": 11, "debut": maintenant, "heure": maintenant})
        return vrai_age(chemin, maintenant)
    monkeypatch.setattr(V, "_age", age)
    pris, info = V.prendre(ch, "b", 22, vivant=lambda p: True)
    assert not pris and info["pc"] == "a"
    assert V.lire(ch)["pc"] == "a" and V.rafraichir(ch, "a", 11)       # A tient toujours SON verrou
    assert not os.path.exists(ch + ".perime.b.22")


def test_c6_verrou_perdu_signale(tmp_path, monkeypatch, capsys):
    import construire_exe as CE
    monkeypatch.setattr(CE, "_console", lambda t: None)
    monkeypatch.setattr(CE._verrou, "RAFRAICHIR_S", 0.02)
    ch = str(tmp_path / V.NOM)
    CE.prendre_verrou(ch)
    os.replace(ch, ch + ".vole")                                        # repris / partage coupé
    fin = time.time() + 3
    while time.time() < fin and "verrou de construction perdu" not in capsys.readouterr().out:
        time.sleep(0.05)
    assert fin > time.time()


def test_c7_journal_de_l_autre_pc_jamais_efface(tmp_path):
    e, fs, evts, racine, cible = monde(tmp_path)
    log = racine / "final" / "executable" / "construction.log"
    log.write_text("journal de pc-portable\n", encoding="utf-8")
    (racine / "working" / "mode.txt").write_text("verrou")             # verrou pris par l'autre PC : code 4
    assert not e.executer()
    assert log.read_text(encoding="utf-8") == "journal de pc-portable\n"
    assert "Code de fin : 4" in (tmp_path / "construction_local.log").read_text(encoding="utf-8")
    # verrou pris : journal du partage vidé puis réécrit, lignes d'avant le verrou comprises
    (racine / "working" / "mode.txt").write_text("ok")
    assert e.executer()
    t = log.read_text(encoding="utf-8")
    assert "pc-portable" not in t.split("\n")[0] and t.startswith("==== ") and "Commande :" in t
    assert "Verrou de construction pris" in t and t.strip().endswith("Code de fin : 0")


def test_c7_echec_avant_le_verrou_ajoute_au_journal(tmp_path):
    e, fs, evts, racine, cible = monde(tmp_path)
    log = racine / "final" / "executable" / "construction.log"
    log.write_text("ancien\n", encoding="utf-8")
    (racine / "working" / "construire_exe.py").write_text("import sys\nprint('Traceback : boum')\nsys.exit(1)\n")
    assert not e.executer()
    t = log.read_text(encoding="utf-8")
    assert t.startswith("ancien\n") and "boum" in t and "Code de fin : 1" in t


def test_c8_construction_deja_en_cours_sur_ce_pc_puis_fermer(tmp_path):
    def dormir(s):
        e.annule = True                                  # Louis ferme la fenêtre pendant l'attente
    e, fs, evts, racine, cible = monde(tmp_path, dormir=dormir)
    assert V.prendre(str(racine / "working" / V.NOM), "pc-fixe", os.getpid())[0]   # 1_construire.cmd ici
    assert not e.executer()
    assert any("tourne déjà sur ce PC" in x[3] for x in evts if x[0] == "etape" and x[1] == 0)
    assert [x for x in evts if x[0] == "erreur"][-1][1] == "Mise à jour annulée"
    assert not e.interruptible and fs.appels == [] and (cible / "Monitoring.exe").read_bytes() == b"MZ ancien"


def test_c9_python_qui_ne_repond_pas():
    def essayer(cmd):
        if cmd[0] == "py":
            raise subprocess.TimeoutExpired(cmd, 30)
        return 0, "Python 3.9.13"
    assert C.trouver_python([["py", "-3"], ["python"]], essayer) == ["python"]
