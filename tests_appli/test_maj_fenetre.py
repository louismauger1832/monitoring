"""J10 lot I (05/12/2026) : fenêtre tkinter de MiseAJour.exe (working/maj/maj_monitoring.py).

tkinter absent (Python de ce serveur, venv de l'appli) → test sauté. Pas d'écran (ni DISPLAY, ni Xvfb) → seulement
l'import, les arguments et la préparation ; avec un écran : fenêtre construite, déroulé complet avec un faux système,
étapes cochées et barre à 100 %, puis cas d'erreur avec « Réessayer ».
Sur ce serveur (05/12/2026) : ni tkinter ni Xvfb ; lancé avec un Python 3.9.25 autonome (tkinter 8.6) sans écran.
"""
import os
import sys
import time
from pathlib import Path

import pytest

ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI / "maj"), str(ICI / "tests_appli")]

tk = pytest.importorskip("tkinter", reason="tkinter absent de ce Python")

import logique as L  # noqa: E402


@pytest.fixture(autouse=True)
def local_temporaire(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LOCALAPPDATA"))      # lot O : quitter.demande
import maj_monitoring as M  # noqa: E402


def test_arguments_et_preparation(tmp_path):
    src = tmp_path / "partage" / "Monitoring"
    src.mkdir(parents=True)
    (src / "version.txt").write_text("0.9.2 (J10)\n", encoding="utf-8")
    cible = tmp_path / "Programs" / "Monitoring"
    cible.mkdir(parents=True)
    (cible / "version.txt").write_text("0.9.1 (J10)\n", encoding="utf-8")
    a = M.arguments(["--pid", "77", "--source", str(src), "--cible", str(cible), "--anciennes",
                     str(tmp_path / "anc"), "--journal", str(tmp_path / "maj.log")])
    travail, actuelle, nouvelle = M.preparer(a)
    assert isinstance(travail, L.MiseAJour) and travail.pid == 77
    assert (actuelle, nouvelle) == ("0.9.1 (J10)", "0.9.2 (J10)")
    a = M.arguments(["--source", str(src), "--cible", str(cible), "--actuelle", "0.9 (J10)", "--nouvelle", "1.0"])
    assert M.preparer(a)[1:] == ("0.9 (J10)", "1.0")
    assert M.melange("#6f9bff", "#ff7fb0", 0) == "#6f9bff" and M.melange("#6f9bff", "#ff7fb0", 1) == "#ff7fb0"
    assert M.FenetreMaj._texte_versions("0.9.1", "0.9.2") == "0.9.1  →  0.9.2"


def _racine():
    try:
        return tk.Tk()
    except tk.TclError as e:
        pytest.skip(f"pas d'écran pour tkinter ({e})")


def _pomper(r, cond, max_s=10.0):
    fin = time.time() + max_s
    while time.time() < fin:
        r.update()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def test_fenetre_deroule_complet_et_erreur(tmp_path):
    from test_maj_logique import FauxSysteme, faire_installe, faire_source
    r = _racine()
    try:
        src = faire_source(tmp_path / "partage" / "Monitoring", gros=2 * 1024 * 1024)
        cible = tmp_path / "Programs" / "Monitoring"
        faire_installe(cible)
        fs = FauxSysteme(t_fermeture=1.0)
        t = L.MiseAJour(str(src), str(cible), str(tmp_path / "anc"), pid=1, systeme=fs)
        f = M.FenetreMaj(r, t, "0.9.1 (J10)", "0.9.2 (J10)", fermer_auto_ms=0)
        assert _pomper(r, lambda: f.fini)
        assert all(l[0].cget("text") == "✓" for l in f.lignes)
        assert int(f.barre["value"]) == 1000
        # erreur : partage injoignable → zone d'erreur + Réessayer visibles, puis réussite
        cible2 = tmp_path / "P2" / "Monitoring"
        faire_installe(cible2)
        t2 = L.MiseAJour(str(tmp_path / "rien"), str(cible2), str(tmp_path / "anc2"), systeme=FauxSysteme())
        r2 = tk.Toplevel(r)
        f2 = M.FenetreMaj(r2, t2, "0.9.1", "0.9.2", fermer_auto_ms=0)
        assert _pomper(r, lambda: f2.z_erreur.winfo_ismapped() and not f2.en_cours)
        assert f2.l_err_titre.cget("text").startswith("Partage du serveur injoignable")
        assert f2.b_reessayer.winfo_ismapped()
        t2.source = str(src)
        f2.reessayer()
        assert _pomper(r, lambda: f2.fini)
    finally:
        r.destroy()
