"""v0.8 (J9 lot B, 04/12/2026) : client des routes /v2/processus et /v2/reseau, cartes « Gourmands du moment » et
« Réseau du serveur » de la page Serveur, lecture seulement quand la page est affichée, contre le faux relais."""
import os
import socket
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import client, config, ressources  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
from app.pages import PageServeur  # noqa: E402


def attendre(c, s=8):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c():
            return True
        time.sleep(0.01)
    return c()


@pytest.fixture(scope="module")
def relais():
    so = socket.socket()
    so.bind(("127.0.0.1", 0))
    port = so.getsockname()[1]
    so.close()
    srv = faux_relais.demarrer(port, "ok", duree=0.9)
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or creer_application(["test"])


def test_client_processus(relais):
    d = ressources.lire_processus(relais, faux_relais.JETON)
    assert 1 <= len(d["cpu"]) <= 5 and len(d["ram"]) == 5
    assert d["ram"] == sorted(d["ram"], key=lambda l: -l["ram_mo"])
    assert set(d["cpu"][0]) == {"nom", "service", "utilisateur", "nb", "cpu_pct", "ram_mo", "ram_pct"}
    with pytest.raises(client.ErreurRelais) as e:
        ressources.lire_processus(relais, "mauvais-jeton")
    assert e.value.genre == "jeton"


def test_client_reseau_et_bornes(relais):
    d = ressources.lire_reseau(relais, faux_relais.JETON, 24)
    assert d["h"] == 24 and len(d["points"]) == 360 and len(d["jours"]) == 30
    assert d["actuel"]["rx_os"] > 0 and d["jour"]["rx_o"] > 0
    with pytest.raises(client.ErreurRelais) as e:
        ressources.lire_reseau(relais, faux_relais.JETON, 25)
    assert e.value.code == 400


def test_normalisation_champs_nuls(monkeypatch):
    brut = {"heure": None, "cpu": [{"nom": "x", "cpu_pct": "beaucoup", "nb": None}, {"service": "sans-nom"}, "texte"],
            "ram": None, "actuel": None, "points": [{"t": None}, {"t": "2026-12-04T10:00:00", "rx_os": None}],
            "interfaces": [{"nom": "wlp1s0"}], "jours": [{}], "jour": None}
    monkeypatch.setattr(client, "_requete", lambda *a, **k: (brut, 1))
    p = ressources.lire_processus("r", "j")
    assert p["cpu"] == [{"nom": "x", "service": None, "utilisateur": None, "nb": 1, "cpu_pct": None, "ram_mo": None,
                         "ram_pct": None}] and p["ram"] == []
    r = ressources.lire_reseau("r", "j", 6)
    assert r["actuel"] == {"rx_os": None, "tx_os": None, "sur_s": None} and len(r["points"]) == 1
    assert r["interfaces"][0]["type"] == "autre" and r["jours"] == [] and r["jour"] == {"rx_o": None, "tx_o": None}


def test_formats():
    assert ressources.debit(None) == "—" and ressources.debit(512) == "512 o/s"
    assert ressources.debit(8300) == "8,1 ko/s" and ressources.debit(3 * 1024 ** 2) == "3 Mo/s"
    for v, attendu in ((0, "10 ko/s"), (30000, "40 ko/s"), (900000, "1 Mo/s"), (9e6, "10 Mo/s")):
        assert ressources.debit(ressources.plafond_rond(v)) == attendu
    assert ressources.nom_service(None).startswith("hors service") and ressources.nom_service("orbit") == "Orbit"


def test_cartes_avec_valeurs_nulles(app):
    p = PageServeur()
    p.resize(1100, 900)
    p.show()
    attendre(lambda: False, 0.3)
    assert not p.suivi_ressources.en_cours            # aucune connexion : rien n'est demandé
    p.c_gourmands.set({"heure": None, "cpu_total_pct": None, "coeurs_logiques": None, "nb_processus": None,
                       "ram_total_mo": None, "ram_utilisee_mo": None, "cpu": [], "ram": [
                           {"nom": "x", "service": None, "utilisateur": None, "nb": 1, "cpu_pct": None, "ram_mo": None,
                            "ram_pct": None}]})
    p.c_gourmands.volet.basculer(True, animer=False)  # 1.6 : tuile fermée au départ
    assert p.c_gourmands.c_cpu.vide.isVisibleTo(p) and p.c_gourmands.c_ram.lignes[0].val.text() == "—"
    vide = {"heure": None, "h": 6, "pas_s": None, "depuis": None, "actuel": {"rx_os": None, "tx_os": None, "sur_s": None},
            "interfaces": [], "points": [], "jour": {"rx_o": None, "tx_o": None},
            "sept_jours": {"rx_o": None, "tx_o": None}, "trente_jours": {"rx_o": None, "tx_o": None}, "jours": []}
    p.c_reseau.set(vide)
    assert p.c_reseau.b_rx.valeur.text() == "—" and p.c_reseau.b_jour.valeur.text() == "—"
    p.c_reseau.courbe.grab()                         # dessin sans point : message, pas d'exception
    p.c_reseau.erreur("Relais injoignable")
    assert "valeurs précédentes" in p.c_reseau.pied.text()
    p.close()


def test_fenetre_lit_seulement_page_affichee(relais, app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    f = Fenetre(dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON, theme="sombre"))
    f.resize(1280, 800)
    f.show()
    assert attendre(f.a_jour, 10)
    p = f.pages["serveur"]
    assert not p.suivi_ressources.actif() and p.c_gourmands.donnees is None   # page cachée : rien n'est lu
    f.aller("serveur")
    assert attendre(lambda: p.c_gourmands.donnees is not None and p.c_reseau.donnees is not None, 10)
    assert p.suivi_ressources.actif()
    assert p.c_gourmands.c_cpu.lignes[0].nom.text() and p.c_reseau.courbe.d["pts"]
    p.c_reseau.segments.choisir(2)                    # 24 h
    assert attendre(lambda: p.c_reseau.donnees["h"] == 24, 6)
    f.aller("ensemble")
    assert attendre(lambda: not p.suivi_ressources.actif(), 3)
    f.close()
