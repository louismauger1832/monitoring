"""Tests de l'appli 3.0 (J2 lot A). Qt hors écran ; réglages dans un dossier jetable (jamais le vrai config.json)."""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_conf_")
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"     # J4 A2 : coffre des Fenetre en mémoire, jamais le keyring réel
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))     # working/ : paquet app3
sys.path.insert(0, str(ICI))            # banc.py

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def exiger_code_serveur(*chemins):
    """Sur GitHub Actions (MONITORING_CI=1), le code privé du relais n'existe pas : un test qui en a besoin est SAUTÉ
    (il tourne sur le serveur). Partout ailleurs, rien ne change : un banc incomplet reste une erreur visible."""
    if os.environ.get("MONITORING_CI") == "1" and not all(Path(c).exists() for c in chemins):
        pytest.skip("code du relais absent sur GitHub : test du serveur seulement")


MARQUES_SERVEUR = ("tension_servs", "/essais/", "tests_serveur", "venv/bin/python", "banc_v3", "monitoring_v4_",
                   "monitoring_v3", "jalons/")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """GitHub Actions seulement : un échec qui vient d'un fichier ou module PRIVÉ du serveur absent (relais, bancs,
    venv du serveur) devient « sauté, serveur seulement ». Jamais sur le serveur : là, tout échec reste un échec."""
    rapport = (yield).get_result()
    if os.environ.get("MONITORING_CI") != "1" or not rapport.failed or call.excinfo is None:
        return
    e = call.excinfo.value
    if isinstance(e, (ModuleNotFoundError, FileNotFoundError)) and any(m in str(e) for m in MARQUES_SERVEUR):
        rapport.outcome, rapport.longrepr = "skipped", (str(item.fspath), 0, "serveur seulement : " + str(e)[:200])


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="session", autouse=True)
def presse_papiers_rendu_en_fin_de_session():
    """G6 (J6) : un QMimeData laissé dans le presse-papiers par un test (copie d'un secret…) fait planter Python à sa
    sortie (erreur de segmentation) : on le rend en fin de série, comme Fenetre.closeEvent."""
    yield
    if QApplication.instance() is not None:
        from app3.fenetre import rendre_presse_papiers
        rendre_presse_papiers()


@pytest.fixture(scope="module")
def banc(tmp_path_factory):
    from banc import Banc
    b = Banc(tmp_path_factory.mktemp("banc3"))
    try:
        b.lancer_vivant()
        b.lancer_relais()
        yield b
    finally:
        b.arreter()


def attendre(qapp, condition, delai_s=10.0):
    """Fait tourner la boucle Qt jusqu'à condition() vraie ou délai dépassé (attente bornée). Rend condition()."""
    import time
    fin = time.monotonic() + delai_s
    while time.monotonic() < fin:
        qapp.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    qapp.processEvents()
    return bool(condition())
