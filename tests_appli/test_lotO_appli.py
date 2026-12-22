"""Lot O (07/12/2026) : côté appli (app/mise_a_jour.py, bouton de fenetre.py) de la mise à jour en un clic.

La version du CODE (VERSION de working\\app\\__init__.py sur le partage) est lue en plus de version.txt ; bouton
« Mettre à jour (x · à construire) » ; MiseAJour.exe --construire ; l'appli reste ouverte pendant la construction et
quitte quand MiseAJour.exe écrit quitter.demande ; bouton rendu si MiseAJour.exe se termine sans installer.
Faux partage dans un dossier temporaire, faux relais, hors écran.
"""
import os
import socket
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import VERSION, config  # noqa: E402
from app import mise_a_jour as M  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402


def attendre(cond, max_s=5.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture(scope="module")
def app():
    return creer_application(["tests"])


@pytest.fixture(autouse=True)
def local_temporaire(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LOCALAPPDATA"))


def plus_un(v=VERSION):
    n = list(M.numeros(v))
    n[-1] += 1
    return ".".join(map(str, n)) + " (J10)"


def partage(tmp_path, construite, code):
    f = tmp_path / "final" / "Monitoring" / "version.txt"
    f.parent.mkdir(parents=True)
    if construite:
        f.write_text(construite + "\n", encoding="utf-8")
    c = tmp_path / "working" / "app" / "__init__.py"
    c.parent.mkdir(parents=True)
    if code:
        c.write_text(f'"""Monitoring."""\nVERSION = "{code}"\n', encoding="utf-8")
    return str(f), str(c)


def test_etat_des_versions():
    nouvelle = plus_un()
    assert M.etat_versions(VERSION, nouvelle) == (nouvelle, True)          # code plus récent, pas construit
    assert M.etat_versions(nouvelle, nouvelle) == (nouvelle, False)        # déjà construit (l'autre PC)
    assert M.etat_versions(nouvelle, None) == (nouvelle, False)            # code illisible : comme avant
    assert M.etat_versions(None, nouvelle) == (nouvelle, True)
    assert M.etat_versions(VERSION, VERSION) == (None, False)
    assert M.etat_versions("0.1", "0.1") == (None, False)
    assert M.lire_version_code('x = 1\nVERSION = "1.2.3 (J9)"\n') == "1.2.3 (J9)"
    assert M.lire_version_code(None) is None
    assert M.lire_version_code((ICI / "app" / "__init__.py").read_text(encoding="utf-8")) == VERSION
    assert M.CODE.endswith(r"monitoring\working\app\__init__.py")


def test_bouton_a_construire_puis_construite(app, tmp_path):
    nouvelle = plus_un()
    f, c = partage(tmp_path, VERSION, nouvelle)
    m = M.MiseAJour(fichier=f, code=c, active=False)
    vus = []
    m.disponible.connect(vus.append)
    m.verifier()
    assert attendre(lambda: vus) and vus == [nouvelle] and m.a_construire
    m.verifier()                                                              # rien de neuf : pas de 2e signal
    attendre(lambda: len(vus) > 1, 0.5)
    assert len(vus) == 1
    Path(f).write_text(nouvelle + "\n", encoding="utf-8")                     # l'autre PC a construit
    m.verifier()
    assert attendre(lambda: len(vus) == 2) and not m.a_construire
    m.permis = False                                                          # Paramètres : décoché
    Path(c).write_text(f'VERSION = "{plus_un(nouvelle)}"\n', encoding="utf-8")
    m.verifier()
    attendre(lambda: len(vus) > 2, 0.5)
    assert len(vus) == 2


def test_temoin_construction_bloquee(app, tmp_path):
    """Correction 3b : working/construction.bloquee posé par Claude → pas de « à construire »."""
    nouvelle = plus_un()
    f, c = partage(tmp_path, VERSION, nouvelle)
    m = M.MiseAJour(fichier=f, code=c, active=False)
    assert m.lire_etat() == (nouvelle, True)
    (tmp_path / "working" / "construction.bloquee").write_text("")
    assert M.temoin_bloquee(c) == str(tmp_path / "working" / "construction.bloquee")
    assert m.lire_etat() == (None, False)
    Path(f).write_text(nouvelle + "\n", encoding="utf-8")                     # déjà construite : proposée quand même
    assert m.lire_etat() == (nouvelle, False)
    assert M.temoin_bloquee().endswith(r"monitoring\working\construction.bloquee")


def test_partage_absent_rien(app, tmp_path):
    m = M.MiseAJour(fichier=str(tmp_path / "rien" / "version.txt"), code=str(tmp_path / "rien.py"), active=False)
    assert m.lire_etat() == (None, False)


def test_commande_et_lancement_a_construire(tmp_path):
    cmd = M.commande_maj("MiseAJour.exe", "0.9.8", pid=5, construire=True)
    assert cmd[-1] == "--construire" and cmd[cmd.index("--pid") + 1] == "5"
    assert "--construire" not in M.commande_maj("MiseAJour.exe", "0.9.8", pid=5)   # ancien appel inchangé
    exe = tmp_path / "MiseAJour.exe"
    exe.write_bytes(b"MZ")
    lances, gardes = [], []

    class P:
        def poll(self):
            return None

    def popen(c, **k):
        lances.append(c)
        return P()
    assert M.lancer_maj_exe("0.9.8", partage_exe=str(exe), local=str(tmp_path / "l"), popen=popen, construire=True,
                            garder=gardes.append)
    assert lances[-1][-1] == "--construire" and len(gardes) == 1
    # MiseAJour.exe absent et version à construire : pas de repli 2_installer.cmd (rien de construit), raison claire
    assert not M.lancer_maj_exe("0.9.8", partage_exe=str(tmp_path / "absent.exe"))


def test_installer_sans_miseajour_a_construire(app, monkeypatch):
    m = M.MiseAJour(active=False)
    m.version, m.a_construire = "0.9.8", True
    monkeypatch.setattr(M, "lancer_maj_exe", lambda *a, **k: False)
    assert not m.installer() and "1_construire.cmd" in m.raison


def test_demande_de_sortie(tmp_path):
    d = tmp_path / "quitter.demande"
    assert not M.demande_pour_moi(str(d))
    d.write_text("tous\r\n")
    assert M.demande_pour_moi(str(d))
    d.write_text(str(os.getpid()))
    assert M.demande_pour_moi(str(d))
    d.write_text("123456789")
    assert not M.demande_pour_moi(str(d))                                    # un autre Monitoring
    d.write_text("tous")
    vieux = time.time() - M.DEMANDE_VALIDE_S - 5
    os.utime(d, (vieux, vieux))
    assert not M.demande_pour_moi(str(d))                                    # restée d'avant : ignorée au relancement
    assert M.chemin_demande().endswith(os.path.join("Monitoring", "maj", "quitter.demande"))


def test_surveiller_sortie_et_fin_de_miseajour(app, tmp_path):
    d = tmp_path / "quitter.demande"
    m = M.MiseAJour(active=False, demande=str(d))
    sorties, fins = [], []
    m.quitter_demande.connect(lambda: sorties.append(1))
    m.termine.connect(lambda: fins.append(1))

    class P:
        code = None

        def poll(self):
            return self.code
    p = P()
    m.processus = p
    m.surveiller()
    assert not sorties and not fins
    p.code = 0                                                               # MiseAJour.exe fini (échec, fermé)
    m.surveiller()
    assert fins == [1] and m.processus is None
    # MiseAJour.exe d'avant la 0.9.7 (argparse refuse --construire, code 2) : raison claire
    m.a_construire = True
    p2 = P()
    p2.code = 2
    m.processus = p2
    m.surveiller()
    assert fins == [1, 1] and "trop ancien" in m.raison and "1_construire.cmd" in m.raison
    # correction 4 : en --windowed, l'ancien MiseAJour plante (AttributeError → code 1) : raison visible aussi
    m.raison = ""
    p3 = P()
    p3.code = 1
    m.processus = p3
    m.surveiller()
    assert fins == [1, 1, 1] and "code 1" in m.raison and "maj.log" in m.raison
    # fin normale (fenêtre fermée après un échec de construction) : pas de raison, bouton simplement rendu
    m.raison = ""
    p4 = P()
    p4.code = 0
    m.processus = p4
    m.surveiller()
    assert fins == [1, 1, 1, 1] and m.raison == ""
    d.write_text(str(os.getpid()))
    m.surveiller()
    assert sorties == [1]


@pytest.fixture(scope="module")
def relais():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    serveur = faux_relais.demarrer(port, "ok", duree=0.9)
    yield port
    serveur.shutdown()
    serveur.server_close()


def test_fenetre_bouton_un_clic(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{relais}", jeton=faux_relais.JETON))
    try:
        quitte = []
        monkeypatch.setattr(f.zone_notif, "quitter", lambda: quitte.append(1))
        nouvelle = plus_un()
        f.maj_auto.version, f.maj_auto.a_construire = nouvelle, True
        f._version_disponible(nouvelle)
        assert f.b_maj.isVisibleTo(f) and "à construire" in f.b_maj.text()
        assert "construction sur ce PC" in f.b_maj.toolTip()
        # clic : MiseAJour.exe --construire lancé, l'appli RESTE ouverte
        lances = []

        def faux_installer():
            lances.append(f.maj_auto.a_construire)
            f.maj_auto.processus = type("P", (), {"poll": lambda self: None})()
            return True
        monkeypatch.setattr(f.maj_auto, "installer", faux_installer)
        f._mettre_a_jour()
        assert attendre(lambda: f.b_maj.text() == "Construction en cours…")
        assert lances == [True] and not quitte
        # correction 10 : pas désactivé (contraste), neutre, et un 2e clic ne relance rien
        assert f.b_maj.isEnabled() and f.b_maj.genre == "normal" and f._maj_en_cours
        f._mettre_a_jour()
        QApplication.processEvents()
        assert lances == [True]
        f._version_disponible(nouvelle)                                       # relecture pendant la construction
        assert f.b_maj.text() == "Construction en cours…"
        # MiseAJour.exe demande la sortie (installation) → sortie propre
        f.maj_auto.quitter_demande.emit()
        assert quitte == [1]
        # autre cas : MiseAJour.exe fini sans installer → bouton rendu
        f.maj_auto.processus = None
        f._maj_terminee()
        assert f.b_maj.isEnabled() and f.b_maj.text().startswith("Mettre à jour (")
        assert f.b_maj.genre == "principal" and not f._maj_en_cours
        # version déjà construite : comme avant, l'appli quitte tout de suite après le lancement
        f.maj_auto.a_construire = False
        f._maj_lancee(True)
        assert quitte == [1, 1]
        # échec de lancement avec raison
        f.maj_auto.a_construire, f.maj_auto.raison = True, "MiseAJour.exe absent du partage"
        f._maj_lancee(False)
        assert f.b_maj.text() == "Mise à jour impossible" and "absent" in f.b_maj.toolTip()
    finally:
        f.sondeur.arreter() if hasattr(f.sondeur, "arreter") else None
        f.deleteLater()
        QApplication.processEvents()
