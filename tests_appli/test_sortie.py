"""J10 lot I (05/12/2026) : « le bouton mettre à jour ne marche pas car il ne ferme pas le monitoring.exe ».

La vraie appli (fenetre.main) tourne dans un sous-processus (enfant_sortie.py) contre le faux relais, avec un fil NON
daemon factice et une session ssh connectée au faux serveur ssh d'essai. On déclenche « Quitter » / « Mettre à jour »
et on mesure le temps jusqu'à la fin du processus : < 5 s exigé. Le témoin « ancien » montre la cause (ancienne
sortie : le processus reste vivant).
"""
import json
import os
import queue
import socket
import threading
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(ICI / "tests_appli")]

import faux_relais  # noqa: E402
import faux_ssh  # noqa: E402

ENFANT = ICI / "tests_appli" / "enfant_sortie.py"


@pytest.fixture(scope="module")
def serveurs():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    relais = faux_relais.demarrer(port, "ok")
    port_ssh, _cle, _etat, arreter = faux_ssh.demarrer()
    yield port, port_ssh
    arreter()
    relais.shutdown()
    relais.server_close()


def lancer(mode, serveurs, tmp_path, attente_max=40.0, limite_sortie=5.0):
    port, port_ssh = serveurs
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "config.json").write_text(json.dumps({"relais": f"http://127.0.0.1:{port}", "jeton": faux_relais.JETON}),
                                      encoding="utf-8")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.Popen([sys.executable, "-u", str(ENFANT), mode, str(port), str(port_ssh), str(conf)],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True, cwd=str(ICI))
    lignes, t_decl = [], None
    file = queue.Queue()

    def lire():
        for ligne in p.stdout:
            file.put((time.time(), ligne.rstrip("\n")))
    threading.Thread(target=lire, daemon=True).start()
    fin = time.time() + attente_max
    while time.time() < fin:
        try:
            t, ligne = file.get(timeout=0.05)
            lignes.append(ligne)
            if ligne.startswith("DECLENCHE ") and t_decl is None:
                t_decl = t
        except queue.Empty:
            pass
        if p.poll() is not None and file.empty():
            break
        if t_decl is not None and time.time() - t_decl > limite_sortie + 2:
            break
    code = p.poll()                        # p.poll() est relu toutes les 50 ms : durée à ±50 ms
    duree = (time.time() - t_decl) if t_decl is not None else None
    if code is None:                       # toujours vivant : on l'arrête (SIGKILL de CE processus, par son PID)
        p.kill()
        p.wait(5)
    return code, duree, lignes


@pytest.mark.parametrize("mode", ["quitter", "maj", "refus", "bloque", "croix"])
def test_sortie_en_moins_de_5_s(mode, serveurs, tmp_path):
    code, duree, lignes = lancer(mode, serveurs, tmp_path)
    texte = "\n".join(lignes[-30:])
    assert any(l.startswith("SSH_CONNECTE True") for l in lignes), texte      # faux ssh vraiment connecté
    assert duree is not None, texte
    assert code is not None, f"processus encore vivant {duree:.1f} s après {mode}\n{texte}"
    assert duree < 5.0, f"{mode} : sortie en {duree:.2f} s\n{texte}"
    if mode in ("refus", "bloque"):        # seule la sortie forcée (2 s après quitter()) peut finir ces deux cas
        assert duree >= 1.8, f"{mode} : fini en {duree:.2f} s, avant le filet de 2 s ?"
    print(f"{mode} : processus fini en {duree:.2f} s (code {code})")


def test_temoin_ancienne_sortie_reste_vivante(serveurs, tmp_path):
    """Avant J10 lot I (QApplication.quit() + sys.exit) : avec un fil non daemon, le processus ne se termine pas."""
    code, duree, lignes = lancer("ancien", serveurs, tmp_path, limite_sortie=5.0)
    assert duree is not None, "\n".join(lignes[-30:])
    assert code is None, f"l'ancienne sortie s'est terminée ({duree:.1f} s) : témoin à revoir"


# ---------------------------------------------------------------------------------------------- dans ce processus
def test_arret_propre_deconnecte_ssh_et_arrete_les_minuteurs(serveurs, tmp_path, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QWidget
    from app import sortie, terminal_ssh as ts
    from app.fenetre import creer_application
    app = creer_application(["tests"])
    monkeypatch.setattr(ts, "keyring", None)
    _port, port_ssh = serveurs
    s = ts.SessionSSH(hote="127.0.0.1", port=port_ssh, cles=[], kr=None, chemin_hotes_=tmp_path / "hotes")
    s.hote_inconnu.connect(lambda *_: s.confirmer_hote(True))
    s.besoin_mdp.connect(lambda *_: s.connecter(mdp=faux_ssh.MDP_ESSAI))
    s.connecter()
    fin = time.time() + 15
    while not s.connecte and time.time() < fin:
        QApplication.processEvents()
        time.sleep(0.02)
    assert s.connecte and s in ts.SESSIONS
    transport = s.transport
    w = QWidget()
    t = QTimer(w)
    t.start(1000)
    sortie.armer(False)                       # jamais os._exit dans pytest
    sortie.arret_propre(w)
    assert not s.connecte and s.transport is None and not transport.is_active()
    assert not t.isActive()
    w.deleteLater()
    app.processEvents()


def test_bouton_lance_miseajour_exe_sinon_installeur(tmp_path, monkeypatch):
    from app import mise_a_jour as m
    partage = tmp_path / "partage"
    partage.mkdir()
    lances = []

    def faux_popen(cmd, **k):
        lances.append((cmd, k))
    # MiseAJour.exe absent du partage (la 0.9 ne le connaît pas) : faux → repli sur 2_installer.cmd
    assert not m.lancer_maj_exe("0.9.2", partage_exe=str(partage / "MiseAJour.exe"), popen=faux_popen)
    (partage / "MiseAJour.exe").write_bytes(b"MZ faux exe")
    local = tmp_path / "local" / "maj"
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "x")
    monkeypatch.setenv("_MEIPASS2", "y")
    assert m.lancer_maj_exe("0.9.2", partage_exe=str(partage / "MiseAJour.exe"), local=str(local), popen=faux_popen)
    cmd, k = lances[-1]
    assert cmd[0] == str(local / "MiseAJour.exe") and (local / "MiseAJour.exe").read_bytes() == b"MZ faux exe"
    assert cmd[1:3] == ["--pid", str(os.getpid())] and "--source" in cmd and cmd[cmd.index("--nouvelle") + 1] == "0.9.2"
    assert cmd[cmd.index("--actuelle") + 1] == m.VERSION
    assert k["cwd"] == str(local)                          # jamais dans le dossier installé (qui va être déplacé)
    assert "_PYI_APPLICATION_HOME_DIR" not in k["env"] and "_MEIPASS2" not in k["env"]
    assert k["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
