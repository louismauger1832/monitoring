"""v0.9 (J10 lot E, 04/12/2026) : actions rapides et tâches programmées (segment « Actions » de la page Admin),
contre le faux relais (faux_relais/faux_actions_v09.py : vrai module de validation, rien n'est exécuté)."""
import json
import os
import socket
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import actions_rapides as AR, apercu, client, config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402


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


def _essai(relais, chemin):
    urllib.request.urlopen(urllib.request.Request(relais + chemin, data=b"", method="POST"), timeout=5).read()


# ---------------------------------------------------------------------------------------------- client
def test_client_rapide(relais):
    r = AR.envoyer_rapide(relais, faux_relais.JETON, "sites_vert")
    assert r["id_action"].startswith("a-") and r["cible"] == "pastilles"
    with pytest.raises(client.ErreurRelais) as e:
        AR.envoyer_rapide(relais, faux_relais.JETON, "terminal")         # refusé dans l'appli, avant le relais
    assert e.value.genre == "requete"
    with pytest.raises(client.ErreurRelais) as e:
        AR.envoyer_rapide(relais, "mauvais-jeton", "mesurer")
    assert e.value.genre == "jeton"


def test_client_programmation(relais):
    _essai(relais, "/_programmation/exemples")
    d = AR.lire_programmation(relais, faux_relais.JETON)
    assert len(d["taches"]) == 4 and d["max"] == 20
    demain = (date.today() + timedelta(days=1)).isoformat()
    d = AR.modifier_programmation(relais, faux_relais.JETON, {"op": "ajouter", "cible": "site", "sens": "off",
                                                               "heure": "22:00", "repetition": "une_fois",
                                                               "date": demain})
    assert len(d["taches"]) == 5 and d["id"]
    with pytest.raises(client.ErreurRelais) as e:
        AR.modifier_programmation(relais, faux_relais.JETON, {"op": "ajouter", "cible": "terminal", "sens": "off",
                                                               "heure": "22:00", "repetition": "chaque_jour"})
    assert e.value.code == 400 and "cible" in e.value.message
    d = AR.modifier_programmation(relais, faux_relais.JETON, {"op": "supprimer", "id": d["id"]})
    assert len(d["taches"]) == 4
    _essai(relais, "/_programmation/exemples")


def test_normaliser_champs_abimes():
    d = AR.normaliser_programmation({"taches": [{"id": "p-1", "cible": "terminal", "sens": "on", "repetition":
                                                 "chaque_jour"}, "x", None,
                                                {"id": "p-2", "cible": "orbit", "sens": "off", "repetition": "une_fois",
                                                 "heure": None, "derniere": {"resultat": "bizarre", "ok": "oui"}}],
                                     "max": "beaucoup"})
    assert [t["id"] for t in d["taches"]] == ["p-2"] and d["max"] == 20
    assert d["taches"][0]["derniere"]["resultat"] == "en_cours" and d["taches"][0]["derniere"]["ok"] is None
    assert AR.normaliser_programmation(None)["taches"] == []


@pytest.mark.parametrize("t, attendu", [("7:05", "07:05"), ("07h05", "07:05"), ("0705", "07:05"), ("23:59", "23:59"),
                                         ("7h", "07:00"), ("24:00", None), ("abc", None), ("", None), ("12:60", None)])
def test_lire_heure(t, attendu):
    assert AR.lire_heure(t) == attendu


def test_lire_date_et_textes():
    auj = date(2026, 12, 4)
    assert AR.lire_date("05/12/2026", auj) == "2026-12-05"
    assert AR.lire_date("5/12", auj) == "2026-12-05"
    assert AR.lire_date("3/12", auj) == "2027-12-03"            # déjà passé cette année : l'an prochain
    assert AR.lire_date("31/02/2026", auj) is None and AR.lire_date("x", auj) is None
    m = datetime(2026, 12, 4, 12, 0)
    t = {"cible": "orbit", "sens": "off", "heure": "23:30", "repetition": "chaque_jour", "date": None, "actif": True,
         "prochaine": "2026-12-04T23:30:00", "derniere": {"resultat": "ok", "prevue": "2026-12-03T23:30:00"}}
    assert AR.titre_tache(t) == "Éteindre Orbit"
    assert AR.detail_tache(t, m) == "Chaque jour à 23:30 · prochaine : aujourd'hui 23:30 · dernière : réussie hier 23:30"
    t.update(repetition="une_fois", date="2026-12-06", actif=False)
    assert AR.detail_tache(t, m).startswith("Une fois, le 06/12/2026 à 23:30 · faite")


# ---------------------------------------------------------------------------------------------- page Admin
@pytest.fixture
def fenetre(relais, app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    _essai(relais, "/_programmation/exemples")
    f = Fenetre(dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON, theme="sombre"))
    f.resize(1280, 860)
    f.show()
    assert attendre(f.a_jour, 10)
    f.aller("admin")
    p = f.pages["admin"]
    p.segments.choisir(3)
    yield f, p
    f.close()


def test_segment_actions(fenetre):
    f, p = fenetre
    assert p.c_rapides.isVisible() and p.c_prog.isVisible() and not p.c_terminal.isVisible()
    assert set(p.cartes()) == {p.c_rapides, p.c_prog}
    assert attendre(lambda: p.c_prog.donnees is not None and len(p.c_prog._lignes) == 7, 8)   # 4 tâches + 3 séparateurs
    assert p.c_prog.l_compte.text() == "4 / 20"
    p.segments.choisir(1)
    assert not p.c_rapides.isVisible() and p.c_coffre.isVisible()


def test_sites_vert_avec_confirmation(fenetre):
    f, p = fenetre
    p.c_rapides.lignes["sites_vert"].bouton.click()
    c = f._confirmation_simple
    assert c.isVisible() and "vert" in c.titre.text()
    c.b_annuler.click()                                   # annuler : rien n'est envoyé
    assert not c.isVisible() and not p.c_rapides.attendu
    p.c_rapides.lignes["sites_vert"].bouton.click()
    c.b_ok.click()
    assert attendre(lambda: "Tous les sites en vert : 1 pastille(s) remise(s)" in p.c_rapides.l_msg.text(), 10), \
        p.c_rapides.l_msg.text()


def test_relancer_gardiens(fenetre):
    f, p = fenetre
    p.c_rapides.lignes["relancer_gardiens"].bouton.click()
    assert "gardiens" in f._confirmation_simple.titre.text()
    f._confirmation_simple.b_ok.click()
    assert attendre(lambda: "5/5 gardiens" in p.c_rapides.l_msg.text(), 10), p.c_rapides.l_msg.text()


def test_mesurer_relit_tout(fenetre, monkeypatch):
    f, p = fenetre
    appels = []
    monkeypatch.setattr(f, "sonder", lambda: appels.append("etat"))
    monkeypatch.setattr(f.suivi_sauvegardes, "lire", lambda: appels.append("sauvegardes"))
    p.c_rapides.lignes["mesurer"].bouton.click()
    f._confirmation_simple.b_ok.click()
    assert attendre(lambda: "Mesure relancée" in p.c_rapides.l_msg.text(), 8), p.c_rapides.l_msg.text()
    assert "etat" in appels and "sauvegardes" in appels


def test_vider_cache_apercu_local(fenetre):
    f, p = fenetre
    d = apercu.dossier_cache()
    d.mkdir(parents=True, exist_ok=True)
    for i in range(3):
        (d / f"copie{i}.png").write_bytes(b"x" * 2000)
    autre = d.parent / "garder.txt"
    autre.write_text("à garder")
    p.c_rapides.lignes["cache"].bouton.click()
    assert "3 fichiers" in f._confirmation_simple.explication.text()
    f._confirmation_simple.b_ok.click()
    assert not list(d.iterdir()) and autre.exists()           # seulement le cache d'aperçu
    assert "3 fichiers" in p.c_rapides.l_msg.text()


def test_programmer_et_supprimer(fenetre):
    f, p = fenetre
    c = p.c_prog
    assert attendre(lambda: c.donnees is not None, 8)
    c.seg_site.choisir(1)                                     # Famille
    c.seg_sens.choisir(1)                                     # Éteindre
    c.seg_rep.choisir(0)                                      # Une fois
    assert c.e_date.isVisible()
    c.e_heure.setText("25:00")
    c.b_ajouter.click()
    assert "Heure" in c.l_msg.text() and getattr(f, "_confirmation_simple", None) is None   # rien d'ouvert
    c.e_heure.setText("22h15")
    c.e_date.setText((date.today() + timedelta(days=3)).strftime("%d/%m/%Y"))
    c.b_ajouter.click()
    conf = f._confirmation_simple
    assert conf.isVisible() and "Éteindre Site familial" in conf.titre.text() and conf.avert.isVisible()
    conf.b_ok.click()
    assert attendre(lambda: len(c.donnees["taches"]) == 5, 8)
    assert c.l_compte.text() == "5 / 20" and "enregistrée" in c.l_msg.text()
    t = next(x for x in c.donnees["taches"] if x["cible"] == "site")
    assert t["heure"] == "22:15" and t["sens"] == "off" and t["repetition"] == "une_fois"
    # pause puis suppression (avec confirmation)
    ligne = next(l for l in c._lignes if getattr(l, "t", {}).get("id") == t["id"])
    ligne.inter.click()
    assert attendre(lambda: not next(x for x in c.donnees["taches"] if x["id"] == t["id"])["actif"], 8)
    ligne = next(l for l in c._lignes if getattr(l, "t", {}).get("id") == t["id"])
    ligne.b_suppr.click()
    assert "Supprimer" in conf.titre.text()
    conf.b_ok.click()
    assert attendre(lambda: len(c.donnees["taches"]) == 4, 8)


def test_doublon_refuse_affiche(fenetre):
    f, p = fenetre
    c = p.c_prog
    assert attendre(lambda: c.donnees is not None, 8)
    c.seg_site.choisir(2)
    c.seg_sens.choisir(1)
    c.seg_rep.choisir(1)
    c.e_heure.setText("23:30")                                # = tâche d'exemple « Éteindre Orbit 23:30 »
    c.b_ajouter.click()
    f._confirmation_simple.b_ok.click()
    assert attendre(lambda: "existe déjà" in c.l_msg.text(), 8), c.l_msg.text()
    assert len(c.donnees["taches"]) == 4
