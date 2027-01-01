"""J7 (31/12/2026) : empaquetage et mise à jour de la 3.0, sans Windows ni Internet (faux dépôt GitHub local).

Prouve : (a) une 2.0 (code app/ réel) installe le paquet 3.0 ; (b) une 3.0 installe une 3.1 ; (c) retour 3.0 → 2.0
(bouton et MiseAJour.exe --revenir 2) ; (d) paquet incomplet ou SHA faux refusé, rien d'installé. Plus : construction
(options PyInstaller assemblées, modules importés par app3 couverts, Python 3.9), quitter.demande, et Réglages ›
Mise à jour : rien ne bouge sous la souris (repère de la PAGE, 904 et 1310 px, pâle et vif), double-clic sans effet
double, « Confirmer » jamais sous « Revenir… ».
"""
import ast
import hashlib
import http.server
import importlib.util
import os
import re
import sys
import threading
import time
import types
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

ICI = Path(__file__).resolve().parent
TRAVAIL = ICI.parent
sys.path.insert(0, str(TRAVAIL / "maj"))

try:                                     # tkinter absent de ce serveur : faux module le temps de l'import (la fenêtre de
    import tkinter  # noqa: F401         # MiseAJour.exe n'est pas construite ici, seulement sa logique)
except ImportError:
    _tk = types.ModuleType("tkinter")
    _tk.ttk = types.ModuleType("tkinter.ttk")
    sys.modules["tkinter"], sys.modules["tkinter.ttk"] = _tk, _tk.ttk

import construire_exe as C  # noqa: E402
import logique as L  # noqa: E402
import maj_monitoring as MM  # noqa: E402
from app import maj_github as G2  # noqa: E402            code de la 2.0, tel qu'installé chez Louis
from app import mise_a_jour as M2  # noqa: E402
from app3 import ETIQUETTE, VERSION, maj_github as G3, mise_a_jour as M3, nom_version, numero, retour  # noqa: E402

# Version du code (installée) et la suivante (+0.1, 2.9 -> 3.0) : les essais de mise à jour suivent VERSION (3.0 bêta puis
# 3.1 finale), au lieu d'un numéro écrit en dur qui casserait à chaque montée.
ACTUELLE = numero()
_ma, _mi = (int(x) for x in ACTUELLE.split("."))
SUIVANTE = f"{_ma + 1}.0" if _mi == 9 else f"{_ma}.{_mi + 1}"

PREPARER = TRAVAIL / "jalons" / "J20_empaquetage" / "github_propose" / ".github" / "scripts" / "preparer.py"
if not PREPARER.exists() and os.environ.get("MONITORING_CI") == "1":    # GitHub : le script publié du dépôt
    PREPARER = TRAVAIL / ".github" / "scripts" / "preparer.py"
_spec = importlib.util.spec_from_file_location("preparer_propose", PREPARER)
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


# ================================================================== outils
def ecrire(p, contenu):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(contenu if isinstance(contenu, bytes) else contenu.encode("utf-8"))
    return p


def paquet_construit(racine, version, avec_secours=True):
    """Ce que construire_exe.py laisse (Monitoring\\ complet, version.txt en dernier) + MiseAJour.exe à côté, comme
    l'étape « Préparer les fichiers » du workflow."""
    sources = racine / "sources"
    ecrire(sources / "maj" / C.SECOURS, (TRAVAIL / "maj" / C.SECOURS).read_bytes())
    dist = racine / "paquet" / "Monitoring"
    ecrire(dist / "Monitoring.exe", "MZ appli " + version)
    ecrire(dist / "_internal" / "app3" / "ui" / "polices" / "PlusJakartaSans.ttf", b"\0ttf")
    ecrire(dist / "_internal" / "x.dll", "x" * 5000)
    maj = ecrire(racine / "dist_maj" / "MiseAJour.exe", "MZ maj " + version)
    if avec_secours:
        C.completer_dossier(str(dist), str(maj), str(sources))
    ecrire(dist / "version.txt", version + "\n")
    ecrire(racine / "paquet" / "MiseAJour.exe", maj.read_bytes())
    return racine / "paquet"


def publier_paquet(paquet, sortie, version, depot_url):
    """preparer.py proposé (github_propose) : zip + .sha256 + update.xml, exactement ce que GitHub publierait."""
    versions = sortie.parent / "versions"
    ecrire(versions / f"{version}.md", "## Nouveautés\n- Essai J7\n- Deuxième point\n")
    sortie.mkdir(parents=True, exist_ok=True)
    P.principal(str(paquet), str(sortie), version, str(versions), "proprio/depot")
    xml = (sortie / "update.xml").read_bytes().replace(b"https://github.com/proprio/depot", depot_url.encode())
    return (sortie / f"Monitoring-{version}.zip").read_bytes(), xml


@pytest.fixture
def depot(monkeypatch):
    """Faux GitHub local servant /u.xml et /releases/download/vX.Y/Monitoring-X.Y.zip, vu par la 2.0 ET la 3.0."""
    fichiers = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            c = fichiers.get(self.path)
            self.send_response(200 if c is not None else 404)
            self.send_header("Content-Length", str(len(c or b"")))
            self.end_headers()
            self.wfile.write(c or b"")

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{s.server_address[1]}"
    for G in (G2, G3):
        monkeypatch.setattr(G, "DEPOT", base)
        monkeypatch.setattr(G.lire, "__defaults__", (base + "/u.xml", 5, base))

    def poser(version, zip_, xml):
        fichiers[f"/releases/download/v{version}/Monitoring-{version}.zip"] = zip_
        fichiers["/u.xml"] = xml
    yield types.SimpleNamespace(base=base, fichiers=fichiers, poser=poser)
    s.shutdown()
    s.server_close()


class FauxSysteme(L.Systeme):
    """Monitoring se ferme dès la demande ; rien n'est lancé pour de vrai."""

    def __init__(self):
        self.t = 0.0
        self.appels = []
        self.lances = []
        self.demandes = []

    def pid_vivant(self, pid):
        return False

    def nom_present(self, nom=L.NOM_EXE):
        return False

    def taskkill(self, args):
        self.appels.append(list(args))
        return 0, "OK"

    def raccourcis(self, cible):
        return True, "Bureau et menu Démarrer"

    def lancer(self, exe, cwd):
        self.lances.append((exe, cwd))

    def demander_fermeture(self, pid):
        self.demandes.append(pid)

    def retirer_demande(self):
        pass

    def fichier_libre(self, chemin):
        return True

    def place_libre(self, dossier):
        return None

    def dormir(self, s):
        self.t += s

    def maintenant(self):
        return self.t


def executer_maj_exe(argv, systeme):
    """Ce que fait MiseAJour.exe avec cette ligne de commande (sans fenêtre) ; rend (travail, ok, événements)."""
    a = MM.arguments(argv)
    travail, _actuelle, _nouvelle = MM.preparer(a)
    evts = []
    travail._rapporter = evts.append
    if isinstance(travail, L.MiseAJour):
        travail.sys = systeme
    ok = travail.executer()
    return travail, ok, evts


def installe(dossier, version, exe=b"MZ"):
    ecrire(Path(dossier) / "Monitoring.exe", exe)
    ecrire(Path(dossier) / "_internal" / "y.dll", "y" * 100)
    ecrire(Path(dossier) / "version.txt", version + "\n")
    return Path(dossier)


def attendre(qapp, cond, s=10.0):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return cond()


class FauxPopen:
    def __init__(self):
        self.lignes = []

    def __call__(self, cmd, **k):
        self.lignes.append((list(cmd), k))
        return object()


# ================================================================== construction (sans Windows)
FICHIERS_39 = sorted([p for p in (TRAVAIL / "app3").rglob("*.py") if "tests" not in p.parts and "tmp" not in p.name]
                     + list((TRAVAIL / "maj").glob("*.py")) + [TRAVAIL / "construire_exe.py", PREPARER])


@pytest.mark.parametrize("chemin", FICHIERS_39, ids=lambda p: str(p.relative_to(TRAVAIL)))
def test_python_3_9(chemin):
    arbre = ast.parse(chemin.read_text(encoding="utf-8"), feature_version=(3, 9))
    for n in ast.walk(arbre):
        assert not isinstance(n, ast.Match), f"{chemin}:{n.lineno} match (3.10+)"
        ann = getattr(n, "annotation", None) if isinstance(n, (ast.AnnAssign, ast.arg)) else None
        assert not isinstance(ann, ast.BinOp), f"{chemin}:{n.lineno} annotation « | » (3.10+)"
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert not isinstance(n.returns, ast.BinOp), f"{chemin}:{n.lineno} retour « | » (3.10+)"


def test_nom_affiche_beta_numero_sans_suffixe():
    assert re.fullmatch(r"\d+\.\d", numero()) and nom_version() == (ACTUELLE + " " + ETIQUETTE).strip()
    assert numero("3.1") == "3.1" and M3.version_plus_recente(SUIVANTE) and not M3.version_plus_recente(ACTUELLE)
    assert C.lire_version(str(TRAVAIL)) == VERSION                 # construire_exe lit app3, plus app
    from app3 import fenetre as F
    assert "nom_version()" in Path(F.__file__).read_text(encoding="utf-8")


def test_options_pyinstaller_de_monitoring(tmp_path):
    o = C.options_monitoring("S", "L")
    s = " ".join(o)
    assert o[-1] == os.path.join("S", "lancer_monitoring.py") and "--onedir" in o and "--windowed" in o
    assert ["--icon", os.path.join("S", "app3", "monitoring.ico")] == o[o.index("--icon"):o.index("--icon") + 2]
    donnees = [o[i + 1] for i, x in enumerate(o) if x == "--add-data"]
    assert os.path.join("S", "app3", "ui", "polices") + os.pathsep + "app3/ui/polices" in donnees
    assert os.path.join("S", "app3", "monitoring.png") + os.pathsep + "app3" in donnees
    assert "keyring.backends.Windows" in o and "--collect-submodules app3" in s
    for m in ("paramiko", "pyte", "nacl", "wcwidth", "bcrypt", "cryptography"):
        assert m in o, m
    assert "pypdfium2" not in s and "app" + os.sep + "monitoring" not in s
    m = C.options_maj("S", "L")
    assert m[-1] == os.path.join("S", "maj", "maj_monitoring.py") and "--onefile" in m
    assert "app3.retour" in m and m.count("--paths") == 2              # --revenir trouve app3/retour.py


def _imports_de(fichier):
    arbre = ast.parse(fichier.read_text(encoding="utf-8"))
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            for a in n.names:
                yield a.name
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
            yield n.module


def test_modules_importes_par_app3_couverts():
    """Chaque paquet externe importé par app3 (hors tests et démonstration) est installé par PAQUETS et embarqué ;
    les modules Qt sont ceux de PySide6-Essentials."""
    externes, qt = set(), set()
    for f in (TRAVAIL / "app3").rglob("*.py"):
        if "tests" in f.parts or f.name == "demo.py":
            continue
        for mod in _imports_de(f):
            tete = mod.split(".")[0]
            if tete == "PySide6":
                qt.add(mod.split(".")[1] if "." in mod else "")
            elif tete not in sys.stdlib_module_names and tete != "app3":
                externes.add(tete)
    assert externes == {"keyring", "paramiko", "pyte"}, externes
    paquets = {p.lower() for p in C.PAQUETS}
    assert {"keyring", "paramiko", "pyte", "pyside6-essentials", "pyinstaller"} <= paquets
    assert qt <= {"QtCore", "QtGui", "QtWidgets", "QtSvg", "QtNetwork"}, qt        # tous dans Essentials
    assert "pypdfium2" not in paquets                                               # plus utilisé par la 3.0


def test_copie_des_sources_et_dossier_complet(tmp_path):
    sources = tmp_path / "sources"
    C.copier_sources(str(TRAVAIL), str(sources))
    assert (sources / "app3" / "fenetre.py").is_file() and (sources / "app3" / "retour.py").is_file()
    assert (sources / "app3" / "ui" / "polices" / "JetBrainsMono.ttf").is_file()
    assert (sources / "app3" / "monitoring.ico").is_file() and (sources / "app3" / "monitoring.png").is_file()
    assert not (sources / "app3" / "ui" / "tests").exists() and not (sources / "app3" / "ui" / "demo.py").exists()
    assert not list(sources.rglob("__pycache__")) and not (sources / "app").exists()
    assert (sources / "maj" / C.SECOURS).read_bytes().count(b"\r\n") >= 10           # CRLF pour cmd.exe
    assert "from app3.fenetre import main" in (sources / "lancer_monitoring.py").read_text(encoding="utf-8")
    assert C.lire_version(str(sources)) == VERSION
    dist = tmp_path / "Monitoring"
    ecrire(dist / "Monitoring.exe", "MZ")
    assert set(C.manquants(str(dist))) >= {"nacl", "app3/ui/polices/JetBrainsMono.ttf", "app3/monitoring.png"}
    for d in ("nacl", "bcrypt", "cryptography"):
        (dist / "_internal" / d).mkdir(parents=True)
    for rel in ("app3/ui/polices/PlusJakartaSans.ttf", "app3/ui/polices/JetBrainsMono.ttf", "app3/monitoring.png"):
        ecrire(dist / "_internal" / rel, b"x")
    assert C.manquants(str(dist)) == []
    C.completer_dossier(str(dist), str(ecrire(tmp_path / "MiseAJour.exe", "MZ maj")), str(sources))
    assert (dist / "MiseAJour.exe").read_bytes() == b"MZ maj" and (dist / C.SECOURS).is_file()


def test_secours_cmd_lance_le_retour_hors_du_dossier():
    t = (TRAVAIL / "maj" / C.SECOURS).read_text(encoding="ascii")
    assert "--revenir 2" in t and '%~dp0MiseAJour.exe' in t and 'cd /d "%MAJ%"' in t
    assert t.index("copy /y") < t.index("start ") and os.access(TRAVAIL / "maj" / C.SECOURS, os.X_OK)
    assert retour.FICHIER_SECOURS == C.SECOURS


def test_preparer_refuse_un_paquet_que_la_2_0_refuserait(tmp_path):
    bon = paquet_construit(tmp_path / "a", "3.0")
    assert P.verifier_paquet(str(bon), "3.0") == []
    assert any("x.y" in d for d in P.verifier_paquet(str(bon), "3.0-dev"))
    sans = paquet_construit(tmp_path / "b", "3.0", avec_secours=False)
    assert {"absent : Monitoring/MiseAJour.exe", f"absent : Monitoring/{C.SECOURS}"} <= set(P.verifier_paquet(str(sans), "3.0"))
    ecrire(bon / "LISEZ-MOI.txt", "x")
    assert any("LISEZ-MOI" in d for d in P.verifier_paquet(str(bon), "3.0"))
    with pytest.raises(SystemExit):
        P.principal(str(bon), str(tmp_path / "pub"), "3.0", str(ecrire(tmp_path / "v" / "3.0.md", "## Nouveautés\n- a\n").parent),
                    "p/d")


# ================================================================== (a) une 2.0 installe le paquet 3.0
def test_a_la_2_0_installe_la_3_0_et_garde_la_2_0(depot, tmp_path):
    zip_, xml = publier_paquet(paquet_construit(tmp_path / "gh", "3.0"), tmp_path / "pub", "3.0", depot.base)
    depot.poser("3.0", zip_, xml)
    # --- côté 2.0 (code réel de app/) : lecture, proposition, téléchargement vérifié, complet()
    info = G2.lire()
    assert info["version"] == "3.0" and M2.version_plus_recente(info["version"], "2.0")
    base = G2.telecharger(info, str(tmp_path / "local" / "maj" / "github"))
    assert G2.complet(base, "3.0")
    cmd = M2.commande_maj(os.path.join(base, "MiseAJour.exe"), "3.0", pid=4242, source=os.path.join(base, "Monitoring"))
    assert "--construire" not in cmd
    # --- MiseAJour.exe du zip (code de maj/) avec la ligne de la 2.0
    cible = installe(tmp_path / "Programs" / "Monitoring", "2.0", b"MZ 2.0")
    anciennes = tmp_path / "local" / "anciennes"
    fs = FauxSysteme()
    travail, ok, evts = executer_maj_exe(cmd[1:] + ["--cible", str(cible), "--anciennes", str(anciennes),
                                                    "--journal", str(tmp_path / "maj.log")], fs)
    assert ok, evts
    assert (cible / "version.txt").read_text().strip() == "3.0" and (cible / "Monitoring.exe").read_bytes() == b"MZ appli 3.0"
    assert (cible / C.SECOURS).is_file() and (cible / "MiseAJour.exe").is_file()
    assert fs.demandes == [4242] and fs.lances == [(str(cible / "Monitoring.exe"), str(cible))]
    gardee = retour.trouver(str(anciennes), 2)                           # R2 : la 2.0 est gardée, entière
    assert gardee["version"] == "2.0" and Path(gardee["chemin"], "Monitoring.exe").read_bytes() == b"MZ 2.0"


# ================================================================== (b) une 3.0 installe une 3.1
def test_b_la_3_0_installe_la_3_1(depot, tmp_path, qapp):
    zip_, xml = publier_paquet(paquet_construit(tmp_path / "gh", SUIVANTE), tmp_path / "pub", SUIVANTE, depot.base)
    depot.poser(SUIVANTE, zip_, xml)
    pop = FauxPopen()
    m = M3.MiseAJour(active=True, url=depot.base + "/u.xml", dossier=str(tmp_path / "local" / "maj" / "github"),
                     anciennes=str(tmp_path / "anciennes"), installee=str(tmp_path / "Programs" / "Monitoring"),
                     popen=pop, demarrer=False)
    quitte = []
    m.quitter.connect(lambda: quitte.append(1))
    assert m.raison_installer() is not None and m.verifier()
    assert not m.verifier()                                             # déjà en lecture : un seul fil
    assert attendre(qapp, lambda: m.phase == M3.REPOS)
    assert m.disponible()["version"] == SUIVANTE and m.raison_installer() is None
    t = M3.textes(m)
    assert t["github"][0].startswith("Sur GitHub : " + SUIVANTE) and "Essai J7" in t["details"][0]
    assert m.installer() and not m.installer()                          # double clic : un seul téléchargement
    assert attendre(qapp, lambda: m.phase == M3.LANCE)
    assert len(pop.lignes) == 1 and quitte == [1]
    ligne, k = pop.lignes[0]
    assert ligne[0].endswith("MiseAJour.exe") and ligne[ligne.index("--nouvelle") + 1] == SUIVANTE
    assert ligne[ligne.index("--actuelle") + 1] == ACTUELLE and "PYINSTALLER_RESET_ENVIRONMENT" in k["env"]
    cible = installe(tmp_path / "Programs" / "Monitoring", ACTUELLE, b"MZ 3.0")
    _t, ok, evts = executer_maj_exe(ligne[1:] + ["--cible", str(cible), "--anciennes", str(tmp_path / "anciennes"),
                                                 "--journal", str(tmp_path / "maj.log")], FauxSysteme())
    assert ok, evts
    assert (cible / "version.txt").read_text().strip() == SUIVANTE
    assert retour.trouver(str(tmp_path / "anciennes"), 3)["version"] == ACTUELLE


# ================================================================== (c) retour 3.0 → 2.0
def monde_retour(tmp_path, avec_2_0=True):
    anciennes = tmp_path / "local" / "anciennes"
    if avec_2_0:
        installe(anciennes / "Monitoring_20261231_101500", "2.0", b"MZ 2.0")
        installe(anciennes / "Monitoring_20261220_080000", "1.9", b"MZ 1.9")
    installe(anciennes / "Monitoring_20261231_120000", "3.0", b"MZ 3.0 ancienne")      # une 3.0 rangée : écartée
    (anciennes / "Monitoring_echec_20261231_130000").mkdir(parents=True)                   # copie partielle : écartée
    ecrire(anciennes / "Monitoring_echec_20261231_130000" / "Monitoring.exe", "MZ")
    cible = installe(tmp_path / "Programs" / "Monitoring", "3.0", b"MZ 3.0")
    ecrire(cible / "MiseAJour.exe", "MZ maj 3.0")
    return anciennes, cible


def test_c_retour_trouve_la_bonne_2_0(tmp_path):
    anciennes, cible = monde_retour(tmp_path)
    g = retour.trouver(str(anciennes), 2)
    assert g["version"] == "2.0" and g["chemin"].endswith("Monitoring_20261231_101500")
    assert time.strftime("%d/%m/%Y %H:%M", time.localtime(g["quand"])) == "31/12/2026 10:15"
    assert retour.trouver(str(tmp_path / "rien"), 2) is None and not retour.deja_en(2, str(cible))


def test_c_bouton_revenir_puis_maj_exe_reinstalle_la_2_0(tmp_path, qapp):
    anciennes, cible = monde_retour(tmp_path)
    pop = FauxPopen()
    m = M3.MiseAJour(active=True, url="http://127.0.0.1:9/u.xml", dossier=str(tmp_path / "g"), anciennes=str(anciennes),
                     installee=str(cible), popen=pop, demarrer=False)
    assert m.raison_revenir() is None and "La 2.0 est gardée" in M3.textes(m)["retour"][0]
    assert m.revenir() and not m.revenir()                              # 2e clic pendant le lancement : rien
    assert attendre(qapp, lambda: m.phase == M3.LANCE) and len(pop.lignes) == 1
    ligne = pop.lignes[0][0]
    assert ligne[ligne.index("--revenir") + 1] == "2" and ligne[ligne.index("--pid") + 1] == str(os.getpid())
    fs = FauxSysteme()
    travail, ok, evts = executer_maj_exe(ligne[1:] + ["--cible", str(cible), "--anciennes", str(anciennes),
                                                      "--journal", str(tmp_path / "maj.log")], fs)
    assert ok, evts
    assert (cible / "version.txt").read_text().strip() == "2.0" and (cible / "Monitoring.exe").read_bytes() == b"MZ 2.0"
    assert (anciennes / "Monitoring_20261231_101500" / "Monitoring.exe").read_bytes() == b"MZ 2.0"   # source intacte
    assert retour.trouver(str(anciennes), 3)["version"] == "3.0"        # la 3.0 retirée est rangée, pas détruite
    rangee = Path(travail.rangee or [p for p in anciennes.iterdir() if (p / "MiseAJour.exe").is_file()][0])
    assert (rangee / "Monitoring.exe").read_bytes() == b"MZ 3.0"
    assert fs.demandes == [os.getpid()]


def test_c_secours_cmd_sans_pid(tmp_path):
    anciennes, cible = monde_retour(tmp_path)
    fs = FauxSysteme()
    _t, ok, evts = executer_maj_exe(["--revenir", "2", "--cible", str(cible), "--anciennes", str(anciennes),
                                     "--journal", str(tmp_path / "maj.log")], fs)
    assert ok, evts
    assert fs.demandes == [None]
    assert (cible / "version.txt").read_text().strip() == "2.0"


@pytest.mark.parametrize("cas", ["aucune", "deja"])
def test_c_retour_impossible_rien_n_est_ferme(tmp_path, cas):
    anciennes, cible = monde_retour(tmp_path, avec_2_0=(cas != "aucune"))
    if cas == "deja":
        installe(cible, "2.0", b"MZ 2.0 installee")
    avant = sorted(p.name for p in anciennes.iterdir())
    fs = FauxSysteme()
    travail, ok, evts = executer_maj_exe(["--pid", "77", "--revenir", "2", "--cible", str(cible), "--anciennes",
                                          str(anciennes), "--journal", str(tmp_path / "maj.log")], fs)
    assert not ok and isinstance(travail, L.Refus) and evts[-1][0] == "erreur"
    assert fs.demandes == [] and fs.appels == [] and fs.lances == []      # Monitoring jamais fermé
    assert sorted(p.name for p in anciennes.iterdir()) == avant and (cible / "Monitoring.exe").is_file()
    if cas == "aucune":
        m = M3.MiseAJour(active=True, anciennes=str(anciennes), installee=str(cible), demarrer=False)
        assert m.raison_revenir() == "Aucune 2.0 gardée sur ce PC." and not m.revenir()


# ================================================================== (d) paquet incomplet ou SHA faux refusé
@pytest.mark.parametrize("cas", ["sha", "version_dev", "sans_maj_exe", "intrus"])
def test_d_paquet_refuse_par_la_2_0_et_la_3_0(depot, tmp_path, qapp, cas):
    paquet = paquet_construit(tmp_path / "gh", SUIVANTE)
    sortie = tmp_path / "pub"
    if cas == "version_dev":
        ecrire(paquet / "Monitoring" / "version.txt", SUIVANTE + "-dev\n")
    elif cas == "sans_maj_exe":
        (paquet / "MiseAJour.exe").unlink()
    elif cas == "intrus":
        ecrire(paquet / "autre.exe", "x")
    assert P.verifier_paquet(str(paquet), SUIVANTE) != [] or cas == "sha"
    sortie.mkdir(parents=True)
    P.compresser(str(paquet), str(sortie / "z.zip"))                   # zip publié malgré tout (contrôle contourné)
    zip_ = (sortie / "z.zip").read_bytes()
    url = f"{depot.base}/releases/download/v{SUIVANTE}/Monitoring-{SUIVANTE}.zip"
    sha = "0" * 64 if cas == "sha" else hashlib.sha256(zip_).hexdigest()
    xml = (f"<monitoring><version>{SUIVANTE}</version><date>2026-12-31</date><fichier url='{url}' taille='{len(zip_)}' "
           f"sha256='{sha}'/><nouveautes><point>x</point></nouveautes></monitoring>").encode()
    depot.poser(SUIVANTE, zip_, xml)
    for G in (G2, G3):
        dossier = tmp_path / ("g2" if G is G2 else "g3")
        with pytest.raises(G.ErreurGithub):
            G.telecharger(G.lire(), str(dossier))
        assert not G.complet(str(dossier / SUIVANTE), SUIVANTE)
    pop = FauxPopen()
    m = M3.MiseAJour(active=True, url=depot.base + "/u.xml", dossier=str(tmp_path / "g4"), popen=pop, demarrer=False)
    m.verifier()
    assert attendre(qapp, lambda: m.phase == M3.REPOS) and m.installer()
    assert attendre(qapp, lambda: m.phase == M3.ECHEC)
    assert pop.lignes == [] and M3.textes(m)["etat"][0].startswith("Rien n'a été installé")
    assert m.raison_installer() is None                                 # « Mettre à jour » réessaie


def test_github_injoignable_garde_la_derniere_lecture(depot, tmp_path, qapp):
    m = M3.MiseAJour(active=True, url=depot.base + "/u.xml", dossier=str(tmp_path / "g"), demarrer=False)
    m.verifier()
    assert attendre(qapp, lambda: m.phase == M3.REPOS)
    assert m.info is None and "Aucune version" in M3.textes(m)["etat"][0]
    m.url = "http://127.0.0.1:9/u.xml"
    m.verifier()
    assert attendre(qapp, lambda: m.phase == M3.REPOS) and m.erreur


# ================================================================== quitter.demande (installation 3.0 → 3.1)
def test_quitter_demande(tmp_path, qapp):
    d = tmp_path / "quitter.demande"
    m = M3.MiseAJour(active=False, demande=str(d), demarrer=False)
    vu = []
    m.quitter.connect(lambda: vu.append(1))
    m.surveiller()
    ecrire(d, "999999")
    m.surveiller()
    assert vu == []
    ecrire(d, str(os.getpid()))
    m.surveiller()
    ecrire(d, "tous")
    m.surveiller()
    assert vu == [1, 1]
    os.utime(d, (time.time() - 600, time.time() - 600))
    m.surveiller()
    assert vu == [1, 1]                                                 # vieille demande : ignorée


# ================================================================== Réglages › Mise à jour : rien ne bouge
def _maj_etats(tmp_path):
    """Un même objet MiseAJour passé par tous les états visibles (textes courts, longs, erreurs)."""
    anciennes, cible = monde_retour(tmp_path)
    m = M3.MiseAJour(active=True, url="http://127.0.0.1:9/u.xml", dossier=str(tmp_path / "g"),
                     anciennes=str(anciennes), installee=str(cible), popen=FauxPopen(), demarrer=False)
    info = {"version": SUIVANTE, "date": "2026-12-31", "url": "u", "taille": 1, "sha256": "0" * 64,
            "nouveautes": ["Point " + "très long " * 40, "deux", "trois"]}

    def etats():
        yield "pas lue"
        m.phase, m.erreur, m.essai_a = M3.REPOS, "GitHub injoignable (pas d'Internet ?) " * 6, time.time()
        yield "erreur"
        m.info, m.lu_a, m.erreur = info, time.time(), ""
        yield "disponible"
        m.phase, m.action, m.progres = M3.TELECHARGEMENT, "installer", 0.42
        yield "telechargement"
        m.phase, m.raison = M3.ECHEC, "Fichier téléchargé incomplet ou modifié : rien n'est installé, réessaie " * 4
        yield "echec"
        m.phase = M3.LANCE
        yield "lance"
        m.phase, m.info = M3.REPOS, dict(info, version=ACTUELLE, nouveautes=[])
        yield "a jour"
    return m, etats


def _positions(page):
    ws = [page.carte_maj.b_verifier, page.carte_maj.b_installer, page.carte_retour.b_revenir,
          page.carte_retour.b_confirmer, page.carte_maj.t_etat, page.carte_maj.t_details, page.carte_retour.t_retour,
          page.carte_retour.t_message, page.carte_retour.t_secours, page.b_demarrage, page.t_demarrage]
    return [(w.mapTo(page, QPoint(0, 0)).x(), w.mapTo(page, QPoint(0, 0)).y(), w.width(), w.height()) for w in ws]


@pytest.mark.parametrize("nom_theme", ["pale", "vif"])
@pytest.mark.parametrize("largeur", [904, 1310])
def test_rien_ne_bouge_sous_la_souris(tmp_path, qapp, nom_theme, largeur):
    from app3.page_reglages import PageReglages
    from app3.ui import theme
    theme.appliquer(qapp, nom_theme)
    m, etats = _maj_etats(tmp_path)
    page = PageReglages({"relais": "http://127.0.0.1:9", "jeton": "", "theme": nom_theme}, None, maj=m)
    page.resize(largeur, 640)
    page.show()
    page.filtrer({"vue": "maj"})
    attendre(qapp, lambda: page.isVisible(), 2)
    vus = {}
    for nom in etats():
        m.change.emit()
        qapp.processEvents()
        vus[nom] = _positions(page)
    ref = vus["pas lue"]
    for nom, pos in vus.items():
        assert pos == ref, (nom, pos, ref)
    # « Confirmer le retour » ne recouvre jamais « Revenir à la 2.0… » (ni en x, ni en y)
    r, c = ref[2], ref[3]
    assert r[0] + r[2] <= c[0] or c[0] + c[2] <= r[0]
    # le bouton « Mettre à jour » ne change jamais de texte (place et largeur fixes, raison en infobulle)
    assert page.carte_maj.b_installer.texte == "Mettre à jour"
    page.close()
    theme.appliquer(qapp, "pale")


def _double_clic(qapp, page, widget):
    """Sonde de double-clic réelle : press, release, 120 ms, press, dblclick, release au widget sous la souris."""
    centre = widget.mapTo(page, widget.rect().center())

    def envoyer(genre):
        cible = page.childAt(centre) or page
        local = QPointF(cible.mapFrom(page, centre))
        glob = QPointF(page.mapToGlobal(centre))
        ev = QMouseEvent(genre, local, glob, Qt.MouseButton.LeftButton,
                         Qt.MouseButton.NoButton if genre == QEvent.Type.MouseButtonRelease else Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(cible, ev)
        qapp.processEvents()
    envoyer(QEvent.Type.MouseButtonPress)
    envoyer(QEvent.Type.MouseButtonRelease)
    time.sleep(0.12)
    qapp.processEvents()
    envoyer(QEvent.Type.MouseButtonPress)
    envoyer(QEvent.Type.MouseButtonDblClick)
    envoyer(QEvent.Type.MouseButtonRelease)


def test_double_clic_mettre_a_jour_un_seul_lancement(depot, tmp_path, qapp):
    from app3.page_reglages import PageReglages
    zip_, xml = publier_paquet(paquet_construit(tmp_path / "gh", SUIVANTE), tmp_path / "pub", SUIVANTE, depot.base)
    depot.poser(SUIVANTE, zip_, xml)
    pop = FauxPopen()
    m = M3.MiseAJour(active=True, url=depot.base + "/u.xml", dossier=str(tmp_path / "g"),
                     anciennes=str(tmp_path / "a"), installee=str(tmp_path / "p"), popen=pop, demarrer=False)
    page = PageReglages({"relais": "http://127.0.0.1:9", "jeton": "", "theme": "pale"}, None, maj=m)
    page.resize(1100, 640)
    page.show()
    page.filtrer({"vue": "maj"})
    qapp.processEvents()
    _double_clic(qapp, page, page.carte_maj.b_verifier)
    assert attendre(qapp, lambda: m.phase == M3.REPOS and m.disponible() is not None)
    assert page.carte_maj.b_installer.isEnabled()
    _double_clic(qapp, page, page.carte_maj.b_installer)
    assert attendre(qapp, lambda: m.phase == M3.LANCE)
    qapp.processEvents()
    assert len(pop.lignes) == 1
    assert not page.carte_maj.b_installer.isEnabled() and not page.carte_maj.b_verifier.isEnabled()
    page.close()


def test_double_clic_revenir_ne_lance_rien_et_quitter_la_page_desarme(tmp_path, qapp):
    from app3.page_reglages import PageReglages
    anciennes, cible = monde_retour(tmp_path)
    pop = FauxPopen()
    m = M3.MiseAJour(active=True, url="http://127.0.0.1:9/u.xml", dossier=str(tmp_path / "g"),
                     anciennes=str(anciennes), installee=str(cible), popen=pop, demarrer=False)
    page = PageReglages({"relais": "http://127.0.0.1:9", "jeton": "", "theme": "pale"}, None, maj=m)
    page.resize(904, 640)
    page.show()
    page.filtrer({"vue": "maj"})
    qapp.processEvents()
    cr = page.carte_retour
    assert not cr.b_confirmer.isEnabled()
    _double_clic(qapp, page, cr.b_revenir)
    qapp.processEvents()
    assert cr.arme and cr.b_confirmer.isEnabled() and pop.lignes == [] and m.phase == M3.REPOS
    page.hide()                                                          # quitter la page désarme
    page.show()
    qapp.processEvents()
    assert not cr.arme and not cr.b_confirmer.isEnabled()
    _double_clic(qapp, page, cr.b_revenir)
    _double_clic(qapp, page, cr.b_confirmer)
    assert attendre(qapp, lambda: m.phase == M3.LANCE)
    qapp.processEvents()
    assert len(pop.lignes) == 1 and "--revenir" in pop.lignes[0][0]
    page.close()


def test_fenetre_titre_et_quitter_pour_maj(qapp, monkeypatch):
    from app3 import fenetre as F
    sorties = []
    monkeypatch.setattr(QApplication, "quit", lambda *a: sorties.append(1))
    f = F.Fenetre({"relais": "http://127.0.0.1:9", "jeton": "", "theme": "pale"})
    assert f.windowTitle() == "Monitoring " + nom_version() and f.pages["reglages"].maj is f.maj
    assert nom_version() in f.pages["reglages"].t_version.text()
    assert not f.maj.active                                              # hors .exe Windows : jamais de GitHub seul
    f.show()
    qapp.processEvents()
    f.maj.quitter.emit()
    assert attendre(qapp, lambda: not f.isVisible() and sorties == [1], 3)
    f.deleteLater()
    qapp.processEvents()


# ================================================================== v2 (verdict du relecteur, 31/12/2026)
def test_preparer_refuse_lien_et_contenu_trop_gros_sans_rien_ecrire(tmp_path):
    versions = ecrire(tmp_path / "v" / "3.0.md", "## Nouveautés\n- a\n").parent
    # lien symbolique dans le paquet
    p1 = paquet_construit(tmp_path / "a", "3.0")
    os.symlink(str(p1 / "Monitoring" / "Monitoring.exe"), str(p1 / "Monitoring" / "lien.exe"))
    (p1 / "Monitoring" / "_internal" / "dlien").symlink_to(p1 / "Monitoring" / "_internal")
    assert sum("lien symbolique" in d for d in P.verifier_paquet(str(p1), "3.0")) == 2
    # contenu décompressé > CONTENU_MAX (fichier creux : aucun octet réel sur le disque)
    p2 = paquet_construit(tmp_path / "b", "3.0")
    with open(p2 / "Monitoring" / "_internal" / "creux.bin", "wb") as f:
        f.truncate(P.CONTENU_MAX + 1)
    assert any("Mo : plus que" in d for d in P.verifier_paquet(str(p2), "3.0"))
    for p in (p1, p2):
        sortie = tmp_path / ("pub_" + p.parent.name)
        sortie.mkdir()
        with pytest.raises(SystemExit):
            P.principal(str(p), str(sortie), "3.0", str(versions), "p/d")
        assert list(sortie.iterdir()) == []                              # ni zip, ni .sha256, ni update.xml


def test_preparer_refuse_un_zip_trop_gros_sans_rien_ecrire(tmp_path, monkeypatch):
    """Zip > TAILLE_MAX : limite abaissée pour l'essai (un vrai zip de 400 Mo incompressible serait trop long ici)."""
    versions = ecrire(tmp_path / "v" / "3.0.md", "## Nouveautés\n- a\n").parent
    p = paquet_construit(tmp_path / "a", "3.0")
    ecrire(p / "Monitoring" / "_internal" / "alea.bin", os.urandom(200_000))
    monkeypatch.setattr(P, "TAILLE_MAX", 100_000)
    sortie = tmp_path / "pub"
    sortie.mkdir()
    with pytest.raises(SystemExit, match="zip de"):
        P.principal(str(p), str(sortie), "3.0", str(versions), "p/d")
    assert list(sortie.iterdir()) == []
    assert P.TAILLE_MAX == 100_000 and G2.TAILLE_MAX == 400 * 1024 * 1024 == G3.TAILLE_MAX
    assert P.CONTENU_MAX == G2.CONTENU_MAX == G3.CONTENU_MAX


@pytest.mark.skipif(os.environ.get("MONITORING_CI") == "1", reason="copie GitHub : les noms cherchés sont eux-mêmes masqués")
def test_aucun_identifiant_d_appli_en_dur_et_copie_masquee_recoit_ses_donnees(tmp_path):
    """La copie publiée (masquer.py, table non lue ici) montre les 3 applis du faux relais, noms du relais."""
    import shutil
    import subprocess
    for f in (TRAVAIL / "app3").rglob("*.py"):
        assert "atelier" not in f.read_text(encoding="utf-8").lower(), f
    copie = tmp_path / "copie"
    shutil.copytree(TRAVAIL / "app3", copie / "app3", ignore=shutil.ignore_patterns("__pycache__", "tmp*", "tests"))
    masquer = TRAVAIL.parent / "publication" / "masquer.py"
    r = subprocess.run(["timeout", "60", sys.executable, "-B", str(masquer), str(copie)], capture_output=True, text=True)
    assert r.returncode == 0 and "MASQUAGE OK" in r.stdout, r.stdout[-400:]
    script = (
        "import sys, json; sys.path.insert(0, sys.argv[1]); sys.path.insert(1, sys.argv[2])\n"
        "from PySide6.QtWidgets import QApplication; a = QApplication([])\n"
        "from app3 import page_systeme as PS\n"
        "import test_tailscale_systeme as TS\n"
        "class Acces:\n    def lire(self, *a, **k): return None\n"
        "v = PS.VueApplis(Acces(), lambda: 0)\n"
        "v.recu(200, TS.rep_applis())\n"
        "print(json.dumps([(c.aid, c.titre, c.chiffre.valeur) for c in v.emplacements]))\n")
    r = subprocess.run(["timeout", "60", sys.executable, "-B", "-c", script, str(copie), str(ICI)],
                       capture_output=True, text=True, env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))
    assert r.returncode == 0, r.stderr[-800:]
    import json
    vus = json.loads(r.stdout.strip().splitlines()[-1])
    attendus = [(a["id"], a["nom"], a["github"]["version"]) for a in __import__("test_tailscale_systeme").rep_applis()["applis"]]
    assert [tuple(x) for x in vus] == attendus


def test_applis_emplacements_stables(qapp):
    from app3 import page_systeme as PS
    import test_tailscale_systeme as TS

    class Acces:
        def lire(self, *a, **k):
            return None
    v = PS.VueApplis(Acces(), lambda: 0)
    assert [c.aid for c in v.emplacements] == [None, None, None]
    rep = TS.rep_applis()
    v.recu(200, rep)
    ordre = [c.aid for c in v.emplacements]
    rep["applis"].reverse()                                             # le relais change d'ordre : rien ne bouge
    v.recu(200, rep)
    assert [c.aid for c in v.emplacements] == ordre
    sans = [a for a in rep["applis"] if a["id"] != ordre[1]]
    v.recu(200, dict(rep, applis=sans))                                 # disparue : carte gardée, marquée absente
    assert [c.aid for c in v.emplacements] == ordre and v.cartes[ordre[1]].chiffre.valeur == "?"
    v.recu(200, dict(rep, applis=sans + [dict(sans[0], id="nouvelle", nom="Nouvelle")]))
    assert [c.aid for c in v.emplacements] == [ordre[0], "nouvelle", ordre[2]]   # la nouvelle prend SA place
    assert v.emplacements[1].titre == "Nouvelle" and ordre[1] not in v.cartes
    geante = dict(rep, applis=[dict(rep["applis"][0], id=f"a{i}", nom=f"A{i}") for i in range(500)])
    v.recu(200, geante)                                                 # réponse géante : jamais de carte en plus
    assert len(v.emplacements) == PS.N_APPLIS and "497 autres applis" in v.statut[0]


class FauxRegistre:
    def __init__(self, valeur=None, refuse=False):
        self.valeur, self.refuse, self.ecrits = valeur, refuse, []

    def lire(self):
        return self.valeur

    def ecrire(self, v):
        if self.refuse:
            raise PermissionError("refusé")
        self.ecrits.append(v)
        self.valeur = v


def test_demarrage_avec_windows_meme_cle_que_la_2_0(qapp):
    from app import zone_notif as Z
    from app3 import demarrage as D
    from app3.page_reglages import PageReglages
    assert (D.CLE_RUN, D.NOM_RUN) == (Z.CLE_RUN, Z.NOM_RUN)
    assert D.commande(r"C:\P\Monitoring.exe") == '"C:\\P\\Monitoring.exe" --cache'
    reg = FauxRegistre('"C:\\P\\Monitoring.exe" --cache')                 # posé par la 2.0
    page = PageReglages({"relais": "http://127.0.0.1:9", "jeton": "", "theme": "pale"}, None, registre=reg)
    page.resize(904, 640)
    page.show()
    qapp.processEvents()
    b = page.b_demarrage
    pos = (b.mapTo(page, QPoint(0, 0)), b.size(), page.t_demarrage.height())
    assert b.isEnabled() and b.isChecked() and "même réglage que la 2.0" in page.t_demarrage.text()
    b.click()
    assert reg.valeur is None and not b.isChecked() and "ne démarre pas" in page.t_demarrage.text()
    b.click()
    assert reg.valeur and reg.valeur.endswith(" --cache") and b.isChecked()
    reg.refuse = True
    b.click()
    assert b.isChecked() and "refusé" in page.t_demarrage.text()          # état RELU : toujours actif
    assert (b.mapTo(page, QPoint(0, 0)), b.size(), page.t_demarrage.height()) == pos
    page.close()
    p2 = PageReglages({"relais": "http://127.0.0.1:9", "jeton": "", "theme": "pale"}, None)
    assert p2.registre is None and not p2.b_demarrage.isEnabled()      # hors .exe Windows : jamais le vrai registre
    p2.close()


def test_echec_tient_sans_coupure_en_vif_960(tmp_path, qapp):
    from app3.page_reglages import PageReglages
    from app3.ui import theme
    from app3 import fenetre as F
    theme.appliquer(qapp, "vif")
    try:
        f = F.Fenetre({"relais": "http://127.0.0.1:9", "jeton": "", "theme": "vif"})
        f.resize(960, 600)
        f.show()
        f.aller("reglages")
        attendre(qapp, lambda: False, 0.5)
        m, p = f.maj, f.pages["reglages"]
        m.info = {"version": SUIVANTE, "date": "", "url": "u", "taille": 1, "sha256": "0" * 64, "nouveautes": []}
        m.active, m.phase, m.action, m.lu_a = True, M3.ECHEC, "installer", time.time()
        for raison in ("Fichier téléchargé incomplet ou modifié : rien n'est installé, réessaie",
                       "MiseAJour.exe impossible à lancer (antivirus ?)", "Le zip publié n'est pas complet"):
            m.raison = raison
            m.change.emit()
            qapp.processEvents()
            t = p.carte_maj.t_etat
            assert t.text().count("installé") == 1 and not t.coupe, (t.text(), t.lignes())
        f.close()
    finally:
        theme.appliquer(qapp, "pale")
