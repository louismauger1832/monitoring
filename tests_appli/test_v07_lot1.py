"""v0.7 lot 1 (03/12/2026) : client (historique, sauvegardes, vitesse), page Historique, carte Sauvegardes de la page
Serveur, carte Test de vitesse de la page Tailscale, contre le faux relais."""
import json
import os
import socket
import sys
import time
from datetime import date
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import client, config, historique, vitesse  # noqa: E402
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


def test_client_historique(relais):
    d = client.lire_historique(relais, faux_relais.JETON, 7)
    assert d["jours"] == 7 and d["nb"] == len(d["evenements"]) > 5
    assert set(d["compte"]) == {"louis", "claude", "gardien", "programme", "relais"} and sum(d["compte"].values()) == d["nb"]  # J10 E
    assert {e["qui"] for e in d["evenements"]} == {"louis", "claude", "gardien"}
    assert d["nb"] > client.lire_historique(relais, faux_relais.JETON, 1)["nb"]
    with pytest.raises(client.ErreurRelais) as e:
        client.lire_historique(relais, "mauvais", 7)
    assert e.value.genre == "jeton"


def test_client_normalise_les_champs_abimes(monkeypatch):
    brut = {"jours": 7, "evenements": [{"quand": "2026-12-03T10:00:00", "qui": "pirate", "resultat": "??"},
                                       {"qui": "louis"}, "pas un objet"]}
    monkeypatch.setattr(client, "_requete", lambda *a, **k: (brut, 1.0))
    d = client.lire_historique("http://x", "j", 7)
    assert len(d["evenements"]) == 1
    e = d["evenements"][0]
    assert e["qui"] == "gardien" and e["resultat"] == "info" and e["quoi"] == "Action" and e["detail"] == ""
    monkeypatch.setattr(client, "_requete", lambda *a, **k: ({"elements": [{"id": "a", "etat": "bizarre"}, {}]}, 1.0))
    s = client.lire_sauvegardes("http://x", "j")
    assert [x["etat"] for x in s["elements"]] == ["inconnue"] and s["resume"]["niveau"] == "ok"
    assert s["disque_externe"] == {"present": None, "detail": ""}


def test_client_sauvegardes_et_vitesse(relais):
    s = client.lire_sauvegardes(relais, faux_relais.JETON)
    assert [e["id"] for e in s["elements"]] == ["devis", "site", "orbit", "cloud"]
    assert s["elements"][3]["etat"] == "desactivee" and s["disque_externe"]["present"] is False
    r = client.mesurer_vitesse(relais, faux_relais.JETON, essais=3, ko_essai=64, ko_max=1024, pause=0)
    assert len(r["pings"]) == 3 and r["ping_ms"]["min"] <= r["ping_ms"]["moy"] <= r["ping_ms"]["max"]
    assert r["ko"] == 1024 and r["debit_mbit_s"] > 0
    with pytest.raises(client.ErreurRelais) as e:
        client.mesurer_vitesse(relais, "mauvais", essais=1)
    assert e.value.genre == "jeton"


def test_historique_local_de_vitesse(tmp_path):
    c = tmp_path / "v.json"
    assert vitesse.lire_historique(c) == []
    for i in range(35):
        vitesse.ajouter_historique({"heure": f"2026-12-03T10:{i:02d}:00", "debit_mbit_s": i}, c)
    h = vitesse.lire_historique(c)
    assert len(h) == 30 and h[-1]["debit_mbit_s"] == 34
    c.write_text("{cassé", encoding="utf-8")
    assert vitesse.lire_historique(c) == []


def test_grouper_par_jour():
    ev = [{"quand": "2026-12-03T10:00:00", "qui": "louis"}, {"quand": "2026-12-03T09:00:00", "qui": "gardien"},
          {"quand": "2026-12-02T23:00:00", "qui": "louis"}, {"quand": "2026-11-30T08:00:00", "qui": "claude"}]
    g = historique.grouper(ev, aujourd_hui=date(2026, 12, 3))
    assert [t for t, _ in g] == ["Aujourd'hui", "Hier", "lun. 30/11"] and len(g[0][1]) == 2
    g = historique.grouper(ev, "louis", aujourd_hui=date(2026, 12, 3))
    assert [(t, len(l)) for t, l in g] == [("Aujourd'hui", 1), ("Hier", 1)]


def test_fenetre_pages_v07(relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    creer_application(["t"])
    f = Fenetre(dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON))
    f.resize(1280, 800)
    f.show()
    assert attendre(lambda: f.a_jour())
    # historique
    f.aller("historique")
    p = f.pages["historique"]
    assert attendre(lambda: p.donnees is not None and p._lignes)
    n_tout = sum(isinstance(w, historique.LigneEvenement) for w in p._lignes)
    assert n_tout == p.donnees["nb"] and p.compteurs["louis"].valeur.text() == str(p.donnees["compte"]["louis"])
    p.seg_qui.choisir(2)                                         # Claude seulement
    assert attendre(lambda: p.filtre == "claude")
    lignes = [w for w in p._lignes if isinstance(w, historique.LigneEvenement)]
    assert 0 < len(lignes) < n_tout and all(w.qui._texte == "Claude" for w in lignes)
    # les anciennes lignes ne restent pas affichées en attendant leur suppression (lignes superposées)
    visibles = [w for w in p.c_liste.findChildren(historique.LigneEvenement) if w.isVisible()]
    assert len(visibles) == len(lignes)
    p.seg.choisir(0)                                             # 1 jour
    assert attendre(lambda: p.donnees["jours"] == 1)
    if os.environ.get("CAPTURES_V07"):
        attendre(lambda: False, 1.2)
        f.grab().save(os.path.join(os.environ["CAPTURES_V07"], "historique.png"))
    # sauvegardes : la carte détaillée remplace l'ancienne dès la réponse de la route
    f.suivi_sauvegardes.lire()
    ps = f.pages["serveur"]
    assert attendre(lambda: ps.c_sauv2.donnees is not None)
    assert len(ps.c_sauv2.lignes) == 4 and not ps.c_sauv.isVisibleTo(ps) and ps.c_sauv2.isVisibleTo(ps)
    assert ps.c_sauv2.lignes["cloud"].etat._texte == "Désactivée"
    assert ps.c_sauv2.lignes["site"].quand.text().startswith("il y a")
    # vitesse : le bouton lance le test dans un fil, le résultat s'affiche et est gardé sur le PC
    f.aller("tailscale")
    cv = f.pages["tailscale"].vitesse
    cv.bouton.click()
    assert cv.en_cours
    assert attendre(lambda: not cv.en_cours, 20)
    assert cv.c_debit.valeur.text().endswith("Mbit/s") and cv.c_ping.valeur.text().endswith("ms")
    assert json.loads((tmp_path / "vitesse.json").read_text(encoding="utf-8"))[-1]["debit_mbit_s"] > 0
    f.minuteur.stop()
    f.close()
