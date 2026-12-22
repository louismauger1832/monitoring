"""v0.9 (J10 lot F, 04/12/2026) : supervision des gardiens par le relais, côté appli (app/supervision.py) : bloc
« Supervision des gardiens » dans Admin › Actions, alertes Windows (zone_notif.Alertes.supervision), case
« Relances automatiques des gardiens » (Paramètres › Alertes), Historique (qui = relais). Contre le faux relais
(faux_relais/faux_supervision.py : POST /_supervision/normal|relance|suspendu|ancien). Aucune donnée réelle."""
import os
import socket
import sys
import time
import urllib.request
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import client, config, historique, parametres, supervision as SV  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
from app.zone_notif import Alertes  # noqa: E402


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
    srv = faux_relais.demarrer(port, "ok")
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or creer_application(["test"])


def mode(relais, m):
    urllib.request.urlopen(urllib.request.Request(relais + f"/_supervision/{m}", data=b"", method="POST"),
                           timeout=5).read()


# ---------------------------------------------------------------------------------------------- client et alertes
def test_normaliser_tolere_le_desordre():
    d = SV.normaliser({"gardiens": [None, {"unite": ""}, {"unite": "orbit-gardien", "etat": "bizarre",
                                                           "relances": [{"ok": "oui"}], "battement": 3}]})
    assert d["mode"] == "arretee" and len(d["gardiens"]) == 1
    g = d["gardiens"][0]
    assert g["etat"] == "inconnu" and g["relances"][0]["ok"] is None and g["battement"]["disponible"] is False
    assert SV.normaliser(None)["gardiens"] == []


def test_client_lit_la_route(relais):
    mode(relais, "relance")
    d = SV.lire_supervision(relais, faux_relais.JETON)
    assert d["active"] and [g["unite"] for g in d["gardiens"]] == list(SV.UNITES)
    assert d["gardiens"][1]["relances"][0]["raison"] == "orbit-gardien figé depuis 12 min"
    mode(relais, "ancien")
    with pytest.raises(client.ErreurRelais) as e:
        SV.lire_supervision(relais, faux_relais.JETON)
    assert e.value.genre == "introuvable"
    mode(relais, "normal")


def _g(u, relances=(), suspendu=False):
    return {"unite": u, "relances": list(relances), "suspendu": suspendu, "alerte": "à voir" if suspendu else None}


def test_alertes_relance_suspension_retour():
    a = SV.AlertesSupervision()
    r1 = {"id_action": "a-1", "quand": "", "raison": "orbit-gardien figé depuis 12 min", "ok": True, "message": ""}
    assert a.comparer({"gardiens": [_g("orbit-gardien", [r1])]}) == []          # ouverture : passé non annoncé
    r2 = {"id_action": "a-2", "quand": "", "raison": "devis-gardien arrêté (failed)", "ok": None, "message": ""}
    assert a.comparer({"gardiens": [_g("devis-gardien", [r2])]}) == []          # en cours : attendre le résultat
    r2 = dict(r2, ok=True)
    out = a.comparer({"gardiens": [_g("devis-gardien", [r2])]})
    assert len(out) == 1 and out[0][2] == "gardien" and "devis-gardien arrêté (failed)" in out[0][1]
    assert a.comparer({"gardiens": [_g("devis-gardien", [r2])]}) == []          # une seule fois
    out = a.comparer({"gardiens": [_g("famille-gardien", suspendu=True)]})
    assert out == [("Gardien à voir : famille-gardien", "à voir", "panne")]
    assert a.comparer({"gardiens": [_g("famille-gardien", suspendu=True)]}) == []
    out = a.comparer({"gardiens": [_g("famille-gardien")]})
    assert out[0][2] == "ok"


def test_suspension_annoncee_des_l_ouverture():
    a = SV.AlertesSupervision()
    assert a.comparer({"gardiens": [_g("cloud-gardien", suspendu=True)]})[0][2] == "panne"


def test_case_alerte_supervision():
    assert config.DEFAUTS["alerte_supervision"] is True
    assert "alerte_supervision" in parametres.CASES and "alerte_supervision" in parametres.SOUS_ALERTES
    r = {"id_action": "a-9", "quand": "", "raison": "x", "ok": True, "message": ""}
    on, off = Alertes({}), Alertes({"alerte_supervision": False})
    for al in (on, off):
        al.supervision({"gardiens": []})
    assert on.supervision({"gardiens": [_g("orbit-gardien", [r])]})
    assert off.supervision({"gardiens": [_g("orbit-gardien", [r])]}) == []     # décochée : rien


def test_historique_qui_relais():
    assert "relais" in client.QUI and historique.QUI["relais"][0] == "Relais"


# ---------------------------------------------------------------------------------------------- fenêtre
@pytest.fixture
def fenetre(relais, app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    mode(relais, "relance")
    f = Fenetre(dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON, theme="sombre"))
    f.resize(1280, 860)
    f.show()
    assert attendre(f.a_jour, 10)
    f.aller("admin")
    p = f.pages["admin"]
    p.segments.choisir(3)
    yield f, p
    f.close()
    mode(relais, "normal")


def test_bloc_dans_actions(fenetre, relais):
    f, p = fenetre
    b = p.c_rapides.supervision
    assert b.isVisible()
    assert attendre(lambda: b.donnees is not None, 10)
    assert "relance(s) auto sur 24 h" in b.l_etat.text()
    lo = b.lignes["orbit-gardien"]
    assert lo.puce.texte == "Normal" if hasattr(lo.puce, "texte") else True
    assert "Dernière relance auto" in lo.l_detail._plein
    ld = b.lignes["devis-gardien"]
    assert "site éteint par Louis" in ld.l_detail._plein and ld.pastille.ton == "arret"
    assert "pas de battement" in b.lignes["devis-ordres"].l_detail._plein
    p.segments.choisir(0)
    assert not b.isVisible()                                    # bloc caché : lecture lente (2 min)
    assert b.suivi._t.interval() == SV.LECTURE_FOND_MS


def test_bloc_suspendu_et_alerte(fenetre, relais):
    f, p = fenetre
    b = p.c_rapides.supervision
    assert attendre(lambda: b.donnees is not None, 10)
    vues = []
    f.zone_notif._montrer_alertes = lambda l: vues.extend(l)
    mode(relais, "suspendu")
    b.suivi.lire()
    assert attendre(lambda: b.lignes["famille-gardien"].pastille.ton == "panne", 8)
    assert attendre(lambda: any(n == "panne" and "famille-gardien" in t for t, _, n in vues), 5), vues


def test_relais_ancien(fenetre, relais):
    f, p = fenetre
    b = p.c_rapides.supervision
    mode(relais, "ancien")
    b.suivi.lire()
    assert attendre(lambda: b.l_etat.text() == "relais pas encore à jour", 8)
    assert b.suivi._t.interval() == SV.LECTURE_ANCIEN_MS and "prochaine relance" in b.l_msg.text()
