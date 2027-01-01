"""Terminal 3.0 (J5 lot T) : une session vivante PLUS DE 10 MIN SANS FRAPPE, en temps réel (lancé seul : ~11 min).

    TERMINAL_LONG=1 QT_QPA_PLATFORM=offscreen venv/bin/python -m pytest -q tests_appli3/test_terminal_long.py

Réglages RÉELS de l'appli (keepalive toutes les 20 s, ssh.KEEPALIVE_S) ; le faux serveur d'essai (127.0.0.1:8510-8514,
compte et clé d'essai) coupe comme une box toute connexion qui ne reçoit rien pendant 60 s. La page est cachée pendant
l'attente (Louis est sur une autre page). Au bout de 10 min 30 : même session, ouverte, qui répond ; une seule
connexion ; aucune coupure d'inactivité.
"""
import os
import time

import pytest

from conftest import attendre
from faux_ssh3 import FauxSSH
from test_terminal import FauxKeyring, banc_ssh, gestion, page  # noqa: F401  (fixture)
from app3.terminal import ssh

DUREE_S = 630

pytestmark = pytest.mark.skipif(os.environ.get("TERMINAL_LONG") != "1", reason="test de 10 min : TERMINAL_LONG=1")


def test_session_vivante_plus_de_10_min_sans_frappe(qapp, banc_ssh):
    lancer, cible = banc_ssh
    f = lancer(coupure_s=60, tmux=True)
    g = gestion()
    hote, p = page(qapp, g, cible(f))
    try:
        p.connecter()
        s = p.session
        assert s.keepalive_s == ssh.KEEPALIVE_S == 20
        assert attendre(qapp, lambda: s.etat == "connecte", 10), s.message
        hote.hide()                                   # Louis va sur une autre page
        t0 = time.monotonic()
        etats = set()
        while time.monotonic() - t0 < DUREE_S:
            attendre(qapp, lambda: False, 5)
            etats.add(s.etat)
        duree = time.monotonic() - t0
        hote.show()
        assert duree >= 600
        assert etats == {"connecte"}, etats
        assert f.etat["connexions"] == 1 and f.etat["coupees_inactivite"] == 0
        assert len(f.etat["keepalives"]) >= int(duree / 20) - 2, len(f.etat["keepalives"])
        s.envoyer(b"taille\r")
        assert attendre(qapp, lambda: "taille " in s.texte_ecran(), 5), "la session répond après 10 min 30"
        print(f"\nsession vivante {duree:.0f} s sans frappe ; {len(f.etat['keepalives'])} keepalive ; "
              f"{f.etat['connexions']} connexion ; coupures d'inactivité : {f.etat['coupees_inactivite']}")
    finally:
        g.tout_fermer()
        hote.close()
