"""Mesure du CPU au repos de l'appli 3.0 avec 3 onglets de terminal ouverts (J5 lot T), indicative (serveur, 4 cœurs).

Vraie fenêtre hors écran, relais d'essai du banc (jeton de TEST, faux relevé toutes les 0,7 s) sur 127.0.0.1:8514 ;
faux serveur ssh d'essai dans un AUTRE processus (son CPU n'est pas compté), compte et clé d'essai, port 8510-8513.
Trois cas de 60 s chacun, temps CPU du processus de l'appli (tous ses fils) / temps écoulé :
  A  onglet Terminal affiché, aucune session ouverte (référence)
  B  onglet Terminal affiché, 3 sessions ouvertes, rien ne se passe (curseur clignotant compris)
  C  3 sessions ouvertes, Louis sur la Vue d'ensemble (terminal caché)
Sortie : tests_appli3/mesure_J5T.json.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/mesure_J5T.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_mesT_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtWidgets import QApplication  # noqa: E402

from banc import Banc  # noqa: E402
from faux_ssh3 import COMPTE, cle_essai  # noqa: E402
import app3.page_terminal as pt  # noqa: E402
from app3.terminal import sessions as mod_sessions, ssh  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402

DUREE = 60


def tourner(app, s, cond=None):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        if cond is not None and cond():
            return True
        time.sleep(0.01)
    return cond() if cond is not None else None


def mesurer(app, s):
    """Laisse tourner une boucle Qt bornée (QEventLoop : app.quit() fermerait les sessions par aboutToQuit) et rend
    le CPU en % d'un cœur."""
    from PySide6.QtCore import QEventLoop, QTimer
    boucle = QEventLoop()
    c0, t0 = time.process_time(), time.monotonic()
    QTimer.singleShot(int(s * 1000), boucle.quit)
    boucle.exec()
    return round(100 * (time.process_time() - c0) / (time.monotonic() - t0), 2)


def main():
    app = QApplication.instance() or QApplication([])
    theme_ui.appliquer(app, "pale")
    tmp = Path(os.environ["MONITORING_DOSSIER"])
    cle, pem = cle_essai()
    fichier = tmp / "id_essai"
    fichier.write_text(pem)
    os.chmod(fichier, 0o600)
    banc = Banc(tmp / "banc", port=8514, duree_vivant=600)
    faux = subprocess.Popen(["timeout", "600s", sys.executable, "-B", str(ICI / "faux_ssh3.py"), str(fichier), "590"],
                            stdout=subprocess.PIPE, text=True)
    res = {}
    try:
        port = int(faux.stdout.readline().strip())
        banc.lancer_vivant()
        banc.lancer_relais()
        hotes = tmp / "hotes"
        # clé d'hôte du faux serveur : lue au premier contact (empreinte acceptée ici, c'est un serveur d'essai)
        c = ssh.Cible("127.0.0.1", port, COMPTE, (str(fichier),), str(hotes), object())
        pt.cible_par_defaut = lambda conf: c
        mod_sessions._GESTIONNAIRE[:] = []
        fen = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": "pale"})
        fen.resize(1366, 768)
        fen.show()
        fen.demarrer_connexion()
        tourner(app, 20, fen.a_jour)
        fen.aller("terminal", anime=False)
        p = fen.pages["terminal"]
        tourner(app, 3)
        res["A_terminal_affiche_sans_session"] = mesurer(app, DUREE)
        s1 = p.gestion.liste[0]
        s1.connecter()
        tourner(app, 10, lambda: s1.invite is not None)
        s1.confirmer_hote(True)
        tourner(app, 10, lambda: s1.etat == "connecte")
        p.nouvel_onglet()
        p.nouvel_onglet()
        tourner(app, 15, lambda: all(s.etat == "connecte" for s in p.gestion.liste))
        assert [s.etat for s in p.gestion.liste] == ["connecte"] * 3, [s.message for s in p.gestion.liste]
        fen.activateWindow()
        p.vue.setFocus()
        tourner(app, 3)
        res["B_terminal_affiche_3_sessions"] = mesurer(app, DUREE)
        fen.aller("vue", anime=False)
        tourner(app, 3)
        res["C_vue_ensemble_3_sessions_cachees"] = mesurer(app, DUREE)
        res["sessions_toujours_ouvertes"] = [s.etat for s in p.gestion.liste]
        assert res["sessions_toujours_ouvertes"] == ["connecte"] * 3
        res["keepalive_s"] = ssh.KEEPALIVE_S
        res["duree_s"] = DUREE
        res["cpu"] = "pourcentage d'UN cœur, processus de l'appli seul (le faux serveur ssh est un autre processus)"
        p.gestion.tout_fermer()
        fen.arreter_connexion()
        fen.close()
    finally:
        banc.arreter()
        faux.terminate()
        try:
            faux.wait(5)
        except subprocess.TimeoutExpired:
            faux.kill()
    (ICI / "mesure_J5T.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
