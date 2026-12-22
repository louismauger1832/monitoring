"""v0.9 (J10 lot D, 04/12/2026) : client /v2/latence et /v2/certificats, mini-courbe 24 h / 7 j et ligne du certificat
dans les cartes de la page Sites, lecture de /v2/latence seulement page affichée, alerte certificat (zone_notif) et
case Paramètres › Alertes, contre le faux relais."""
import os
import socket
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_latence  # noqa: E402
import faux_relais  # noqa: E402
from app import client, config, latence  # noqa: E402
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
    srv = faux_relais.demarrer(port, "ok", duree=0.9)
    yield f"http://127.0.0.1:{port}"
    faux_latence.changer_mode("ok")
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or creer_application(["test"])


# ---------------------------------------------------------------------------------------------- client
def test_client_latence_et_bornes(relais):
    d = latence.lire_latence(relais, faux_relais.JETON, 24)
    assert d["h"] == 24 and set(d["sites"]) == {"devis", "site", "orbit", "cloud"}
    s = d["sites"]["orbit"]
    assert 300 <= len(s["points"]) <= 361 and s["sans_reponse_https"] > 0
    assert all(isinstance(p[0], float) for p in s["points"]) and s["https"]["moyenne_ms"] > 0
    assert latence.lire_latence(relais, faux_relais.JETON, 168)["h"] == 168
    with pytest.raises(client.ErreurRelais) as e:
        latence.lire_latence(relais, faux_relais.JETON, 169)
    assert e.value.code == 400
    with pytest.raises(client.ErreurRelais) as e:
        latence.lire_latence(relais, "mauvais-jeton")
    assert e.value.genre == "jeton"


def test_client_certificats(relais):
    d = latence.lire_certificats(relais, faux_relais.JETON)
    assert d["resume"]["niveau"] == "ok" and d["sites"]["devis"]["valide"] is True
    assert d["sites"]["devis"]["domaine"] == "atelier.tailnet-exemple.ts.net"


def test_normalisation_champs_nuls(monkeypatch):
    brut = {"heure": None, "h": "x", "sites": [{"id": "a", "points": [{"t": None}, {"t": "2026-12-04T10:00:00",
                                                                                   "local": "lent", "https": 12}],
                                                "https": None}, {"nom": "sans id"}, "texte"]}
    monkeypatch.setattr(client, "_requete", lambda *a, **k: (brut, 1))
    d = latence.lire_latence("r", "j", 24)
    assert list(d["sites"]) == ["a"] and d["h"] == 24 and d["heure"] is None
    assert d["sites"]["a"]["points"][0][1:] == (None, 12)
    assert d["sites"]["a"]["https"] == {"derniere_ms": None, "moyenne_ms": None, "max_ms": None, "p95_ms": None}
    monkeypatch.setattr(client, "_requete", lambda *a, **k: ({"sites": [{"id": "b", "niveau": "??", "valide": "oui"}],
                                                              "resume": None}, 1))
    c = latence.lire_certificats("r", "j")
    assert c["sites"]["b"]["niveau"] == "inconnu" and c["sites"]["b"]["valide"] is None
    assert c["resume"] == {"niveau": "inconnu", "texte": ""}


def test_textes():
    assert latence.ms_texte(None) == "—" and latence.ms_texte(212.4) == "212 ms" and latence.ms_texte(1250) == "1,2 s"
    assert latence.date_longue("2027-02-11T22:33:35") == "11 févr. 2027"
    c = {"valide": True, "expire_le": "2027-02-11T22:33:35", "jours_restants": 69.3, "niveau": "ok", "erreur": None}
    assert latence.texte_certificat(c) == ("Certificat valable jusqu'au 11 févr. 2027 (69 j)", "ok")
    assert latence.texte_certificat(dict(c, jours_restants=9.6, niveau="attention"))[1] == "attention"
    assert "expire aujourd'hui" in latence.texte_certificat(dict(c, jours_restants=0.4, niveau="panne"))[0]
    t, ton = latence.texte_certificat({"valide": False, "expire_le": None, "jours_restants": None, "niveau": "panne",
                                       "erreur": "Certificat refusé : Hostname mismatch"})
    assert t == "Certificat refusé : Hostname mismatch" and ton == "panne"
    assert latence.texte_certificat({"valide": None, "expire_le": None, "jours_restants": None, "niveau": "inconnu",
                                     "erreur": "Pas de réponse TLS"})[1] == "inconnu"
    assert latence.texte_certificat(None)[1] is None
    assert [latence.plafond_ms(v) for v in (0, 120, 260, 900, 4000, 99999)] == [100, 200, 500, 1000, 5000, 20000]
    s = {"points": [(1, 2, 3)], "https": {"moyenne_ms": 210, "max_ms": 1200}, "local": {"moyenne_ms": 15},
         "sans_reponse_https": 2}
    assert latence.resume_latence(s) == "HTTPS moy. 210 ms · max 1,2 s · local 15 ms · 2 sans réponse"


# ---------------------------------------------------------------------------------------------- alertes
def _certs(**niveaux):
    sites = {}
    for sid, (niveau, j) in niveaux.items():
        sites[sid] = {"id": sid, "nom": sid.upper(), "niveau": niveau, "jours_restants": j,
                      "valide": None if niveau == "inconnu" else (j is not None), "erreur": None if j else "Certificat expiré"}
    return {"sites": sites}


def test_alerte_certificat_une_fois_par_changement():
    a = Alertes({})
    assert a.certificats(_certs(devis=("ok", 60), site=("ok", 70))) == []
    r = a.certificats(_certs(devis=("attention", 12), site=("ok", 70)))
    assert len(r) == 1 and r[0][0] == "Certificat HTTPS bientôt expiré : DEVIS" and r[0][2] == "attention"
    assert "12 j" in r[0][1]
    assert a.certificats(_certs(devis=("attention", 11), site=("ok", 70))) == []     # pas de rafale
    r = a.certificats(_certs(devis=("panne", 2), site=("ok", 70)))
    assert r[0][2] == "panne" and "2 j" in r[0][1]
    assert a.certificats(_certs(devis=("inconnu", None), site=("ok", 70))) == []     # site éteint : rien
    r = a.certificats(_certs(devis=("ok", 89), site=("ok", 70)))
    assert r == [("Certificat HTTPS renouvelé : DEVIS", "Valable encore 89 j.", "ok")]
    r = a.certificats(_certs(site=("panne", None)))
    assert r[0][1].startswith("Certificat expiré")


def test_alerte_certificat_des_le_premier_passage_et_case():
    a = Alertes({})
    assert len(a.certificats(_certs(cloud=("panne", 1)))) == 1                   # déjà mauvais au démarrage : dit
    reglages = {"alerte_certificat": False}
    b = Alertes(reglages)
    assert b.certificats(_certs(cloud=("attention", 9))) == []
    reglages["alerte_certificat"] = True
    assert b.certificats(_certs(cloud=("attention", 8))) == []                   # suivi continué : pas de rafale
    assert config.DEFAUTS["alerte_certificat"] is True


# ---------------------------------------------------------------------------------------------- page Sites
def test_page_sites_courbes_certificats_et_periode(relais, app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    faux_latence.changer_mode("alerte")
    appels = []
    vrai = latence.lire_latence
    monkeypatch.setattr(latence, "lire_latence", lambda r, j, h=24, **k: appels.append(h) or vrai(r, j, h))
    monkeypatch.setattr(latence, "PREMIERS_CERTIFICATS_MS", 50)
    f = Fenetre(dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON))
    f.resize(1280, 900)
    f.show()
    try:
        assert attendre(f.a_jour, 10)
        p = f.pages["sites"]
        assert attendre(lambda: p.certificats is not None, 8)          # lu même page cachée (alerte)
        assert appels == []                                              # latence : pas tant que la page est cachée
        f.aller("sites")
        assert attendre(lambda: p.latence is not None, 8) and appels == [24]
        c = p.cartes_sites["cloud"]
        assert c.latence.courbe.serie and c.latence.resume.text().startswith("HTTPS moy.")
        assert c.latence.cert.text().startswith("Certificat valable jusqu'au") and c.latence.cert.property("ton") == "panne"
        assert p.cartes_sites["site"].latence.cert.property("ton") == "attention"
        assert p.cartes_sites["devis"].latence.cert.property("ton") is None
        assert p.cartes_sites["orbit"].latence.cert.text().startswith("Certificat refusé")
        # alerte certificat passée à la zone de notification (3 certificats en alerte d'un coup)
        assert set(f.zone_notif.alertes.certs) == {"devis", "site", "orbit", "cloud"}
        # 7 j : une carte change la période de toutes
        p.cartes_sites["devis"].latence.segments.choisir(1)
        assert attendre(lambda: p.latence is not None and p.latence["h"] == 168, 8) and appels[-1] == 168
        assert all(x.latence.segments.choix == 1 for x in p.cartes_sites.values())
        # page quittée : plus de lecture
        f.aller("ensemble")
        attendre(lambda: False, .3)
        assert not p.suivi_latence._tl.isActive()
    finally:
        faux_latence.changer_mode("ok")
        f.zone_notif.quitter_vraiment = True
        f.close()


def test_parametres_case_certificat(relais, app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    from app import parametres
    assert "alerte_certificat" in parametres.CASES and "alerte_certificat" in parametres.SOUS_ALERTES
    f = Fenetre(dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON))
    try:
        pp = f.pages["parametres"]
        assert "alerte_certificat" in pp.lignes
    finally:
        f.zone_notif.quitter_vraiment = True
        f.close()
