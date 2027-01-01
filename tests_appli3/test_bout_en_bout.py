"""Bout en bout contre le relais d'essai v3 (copie ~/essais/mv3b, jeton de TEST, faux relevé banc_v3.py) :
chiffres du flux dans la Vue d'ensemble, aucune donnée perdue (état de l'appli = /v3/instantane une fois le relevé
figé), coupure franche du relais puis relance (bandeau, reprise par un état complet), interface jamais figée."""
import gzip
import json
import socket
import threading
import time
import urllib.request

import pytest
from PySide6.QtCore import QElapsedTimer, QTimer

from conftest import attendre

from app3.fenetre import Fenetre


def instantane(banc):
    req = urllib.request.Request(banc.url + "/v3/instantane", headers={"Authorization": "Bearer " + banc.jeton,
                                                                       "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=5) as r:
        brut = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            brut = gzip.decompress(brut)
    return json.loads(brut)


class Sonde:
    """Retard maximal d'un minuteur de 50 ms : mesure si la boucle de l'interface a été bloquée."""

    def __init__(self):
        self.chrono = QElapsedTimer()
        self.retard_max = 0
        self.t = QTimer()
        self.t.setInterval(50)
        self.t.timeout.connect(self._tic)
        self.chrono.start()
        self.t.start()

    def _tic(self):
        self.retard_max = max(self.retard_max, self.chrono.restart() - 50)

    def arreter(self):
        self.t.stop()


def a_cote(qapp, geste, delai_s=40):
    """Fait le geste du banc (arrêter / relancer le relais) dans un fil à part, en laissant tourner la boucle Qt :
    la sonde ne mesure ainsi que l'appli, pas le test."""
    fil = threading.Thread(target=geste)
    fil.start()
    attendre(qapp, lambda: not fil.is_alive(), delai_s)
    assert not fil.is_alive()


def figer_et_comparer(qapp, banc, f):
    """Relevé arrêté : le relais ne change plus rien ; l'état de l'appli doit être EXACTEMENT son instantané."""
    banc.p_vivant.terminate()
    banc.p_vivant.wait(10)
    attendre(qapp, lambda: False, 2.5)
    ref = instantane(banc)
    attendre(qapp, lambda: False, 0.3)
    mien = dict(f.etat.donnees)
    assert set(mien) == {k for k in ref if not k.startswith("_")}
    differences = [k for k in mien if mien[k] != ref[k]]
    assert differences == [], f"clés différentes de l'instantané : {differences}"
    banc.lancer_vivant()


@pytest.fixture
def fenetre(qapp, banc):
    f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": "pale"})
    f.resize(1366, 768)
    f.show()
    f.demarrer_connexion()
    yield f
    f.arreter_connexion()
    f.close()


def test_chaine_complete_et_aucune_donnee_perdue(qapp, banc, fenetre):
    f = fenetre
    assert attendre(qapp, f.a_jour, 20)
    n0 = f.etat.nb_diffs
    attendre(qapp, lambda: f.etat.nb_diffs >= n0 + 5, 10)
    assert f.etat.nb_diffs >= n0 + 5, "différences reçues environ toutes les 0,7 s"
    cpu = f.etat.valeur("cpu", "pct")
    attendre(qapp, lambda: False, 0.1)
    assert f.pages["vue"].cartes["cpu"].texte().endswith("%")
    assert f.etat.valeur("v") == 3 and isinstance(cpu, (int, float))
    figer_et_comparer(qapp, banc, f)


def xs_onglets(barre, recalcul):
    if recalcul:
        barre._geo = None
    return [r.x() for r in barre._geometrie()["items"]]


def ecart_onglets(barre, ref):
    return max(max(abs(a - b) for a, b in zip(ref, xs_onglets(barre, r))) for r in (False, True))


def test_coupure_puis_reprise(qapp, banc, fenetre):
    """Coupure franche du relais d'essai puis relance, dans la vraie Fenetre. Test croisé connexion / barre
    (point 9) : « Serveur en ligne » -> « Hors ligne » -> « Serveur en ligne » sans qu'aucun onglet ne bouge."""
    f = fenetre
    assert attendre(qapp, f.a_jour, 20)
    attendre(qapp, lambda: False, 1.5)
    complets = f.etat.nb_complets
    avant = f.pages["vue"].cartes["cpu"].texte()
    assert f.barre.etat_texte == "Serveur en ligne"
    ref = xs_onglets(f.barre, True)
    sonde = Sonde()
    try:
        a_cote(qapp, banc.arreter_relais)                       # coupure franche
        t_coupure = time.monotonic()
        assert attendre(qapp, lambda: f.etat.connexion == "hors_ligne", 30)
        assert f.bandeau.isVisible()
        assert f.bandeau.texte.text().startswith("Hors ligne · dernières données à ")
        assert f.pages["vue"].cartes["cpu"].texte() == avant, "les dernières valeurs restent affichées"
        assert f.pages["vue"].cartes["cpu"].widget.chiffre.ton == "eteint", "chiffres grisés hors ligne"
        assert f.barre.etat_texte in ("Hors ligne", "Connexion…")
        assert ecart_onglets(f.barre, ref) <= 0.5, "les onglets ne bougent pas quand la connexion tombe"
        attendre(qapp, lambda: False, max(0.0, 6 - (time.monotonic() - t_coupure)))   # quelques essais ratés
        essais = f.etat.info.get("essais", 0)
        assert essais >= 2, "les essais continuent pendant la coupure"
        a_cote(qapp, banc.lancer_relais)                        # relance (même port)
        t_relance = time.monotonic()
        assert attendre(qapp, f.a_jour, 30), "reprise automatique"
        delai_reprise = time.monotonic() - t_relance
        assert not f.bandeau.isVisible()
        assert f.etat.nb_complets >= complets + 1, "reprise par un nouvel état complet (1er envoi du flux)"
        assert delai_reprise < 15, f"reprise en {delai_reprise:.1f} s (délai plafonné)"
        assert f.barre.etat_texte == "Serveur en ligne" and f.pages["vue"].cartes["cpu"].widget.chiffre.ton is None
        assert ecart_onglets(f.barre, ref) <= 0.5, "les onglets ne bougent pas au retour en ligne"
    finally:
        sonde.arreter()
    assert sonde.retard_max < 250, f"interface bloquée {sonde.retard_max} ms pendant la coupure"
    figer_et_comparer(qapp, banc, f)


def test_relais_fige_ne_gele_pas_l_interface(qapp):
    """Un « relais » qui accepte la connexion mais ne répond jamais (réseau du lycée qui pend) : la lecture attend
    8 s dans le fil réseau ; l'interface reste fluide et l'arrêt reste rapide."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(5)                                     # jamais accept() : la poignée de main TCP passe, rien ne répond
    f = Fenetre({"relais": f"http://127.0.0.1:{s.getsockname()[1]}", "jeton": "jeton-de-test", "theme": "pale"})
    f.show()
    sonde = Sonde()
    try:
        f.demarrer_connexion()
        attendre(qapp, lambda: False, 3)
        assert f.etat.connexion == "connexion" and f.bandeau.isVisible()
        assert f.bandeau.texte.text() == "Connexion au relais…"
        assert sonde.retard_max < 250, f"interface bloquée {sonde.retard_max} ms"
    finally:
        sonde.arreter()
        t = time.monotonic()
        f.arreter_connexion()
        f.close()
        s.close()
    assert time.monotonic() - t < 4, "fermer l'appli n'attend pas le relais figé plus de 3 s"
