"""Tests du client du relais (app/client.py) contre le faux relais, et de la mise en forme.

    cd ~/Projet/monitoring/working && venv/bin/python -m pytest tests_appli -q
Le faux relais tourne dans le processus, sur un port libre choisi par le système (pas de conflit avec 8497).
"""
import json
import socket
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

import faux_relais  # noqa: E402
from app import client, config, formats as F  # noqa: E402

JETON = faux_relais.JETON


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def relais():
    port = port_libre()
    serveur = faux_relais.demarrer(port, "ok")
    yield f"http://127.0.0.1:{port}", serveur
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture
def variante(relais):
    url, serveur = relais

    def choisir(nom):
        serveur.variante["nom"] = nom
    yield choisir
    serveur.variante["nom"] = "ok"


# ------------------------------------------------------------------------------------- lecture du contrat
def test_lecture_complete(relais):
    url, _ = relais
    etat, ms = client.lire_etat(url, JETON)
    assert ms >= 0
    assert etat["version"] == 2
    assert etat["resume"] == {"niveau": "ok", "texte": "Tout fonctionne"}
    assert [s["id"] for s in etat["sites"]][:1] == ["devis"]
    devis = etat["sites"][0]
    assert devis["local"] == {"code": 200, "ms": 12} and devis["https"]["code"] == 200
    assert devis["pastille"]["etat"] == "normal" and devis["pilotable"] is True
    assert set(devis) == {"id", "nom", "adresse", "local", "https", "pastille", "services", "pilotable", "avertissement",
                          "page_vide", "pilotage"}                   # v2 : page_vide, pilotage
    # contrat : 10 services utilisateur d'etat.sh + 8 système + batterie-releve.timer
    noms = [s["nom"] for s in etat["services"]]
    for n in ("devis", "devis-gardien", "site-familial", "orbit", "relais", "terminal", "tailscale-orbit",
              "tailscale-famille", "tailscale-cloud", "cloud-ensemble", "tailscaled", "smbd", "ssh", "nginx",
              "php8.4-fpm", "mariadb", "redis-server", "nextcloud-cron.timer", "batterie-releve.timer"):
        assert n in noms, n
    assert len(noms) == 19
    systeme = [s for s in etat["services"] if s["portee"] == "systeme"]
    assert len(systeme) == 8 and not any(s["relancable"] for s in systeme)
    assert etat["ssh"] == {"actif": "active", "port": 22, "ecoute": True, "sessions": 5}
    sy = etat["systeme"]
    assert sy["ram_mo"] == {"utilise": 2578, "total": 7299} and sy["charge"] == [0.56, 0.27, 0.16]
    # J2 : batterie tirée des relevés factices du faux relais (charge en cours à la fin de l'historique)
    assert sy["batterie"]["etat"] == "charge" and 50 <= sy["batterie"]["niveau"] <= 100 and sy["linger"] is True
    assert etat["tailscale"]["dns_ok"] is True and etat["tailscale"]["appareils"][0]["role"] == "serveur"
    assert etat["sauvegardes"][0]["taille_o"] == 2516582


def test_terminal_jamais_relancable(relais):
    url, _ = relais
    etat, _ = client.lire_etat(url, JETON)
    t = next(s for s in etat["services"] if s["nom"] == "terminal")
    assert t["relancable"] is False
    # même si une réponse (fautive) disait le contraire
    brut = faux_relais.etat_ok()
    for s in brut["services"]:
        s["relancable"] = True
    norm = client.normaliser(brut)
    assert next(s for s in norm["services"] if s["nom"] == "terminal")["relancable"] is False


def test_jeton_refuse(relais):
    url, _ = relais
    with pytest.raises(client.ErreurRelais) as e:
        client.lire_etat(url, "mauvais")
    assert e.value.genre == "jeton"
    assert "jeton" in e.value.message.lower()


def test_sans_jeton_401_brut(relais):
    """Le faux relais suit le contrat : 401 {"erreur": ...} sans Authorization."""
    url, _ = relais
    try:
        urllib.request.urlopen(url + "/v2/etat", timeout=3)
        pytest.fail("pas de 401")
    except urllib.error.HTTPError as e:
        assert e.code == 401
        assert "erreur" in json.loads(e.read().decode())


def test_route_inconnue_404(relais):
    url, _ = relais
    with pytest.raises(client.ErreurRelais) as e:
        client.lire_etat(url + "/nexiste", JETON)
    assert e.value.genre == "http"


def test_hors_ligne():
    with pytest.raises(client.ErreurRelais) as e:
        client.lire_etat(f"http://127.0.0.1:{port_libre()}", JETON, delai=2)
    assert e.value.genre == "hors_ligne"


def test_relais_muet_delai(relais, variante):
    url, _ = relais
    variante("muet")
    t0 = time.monotonic()
    with pytest.raises(client.ErreurRelais) as e:
        client.lire_etat(url, JETON, delai=1.0)
    assert e.value.genre == "delai"
    assert time.monotonic() - t0 < 3


def test_adresse_sans_http(relais):
    url, _ = relais
    etat, _ = client.lire_etat(url.replace("http://", "") + "/", JETON)
    assert etat["version"] == 2


# ------------------------------------------------------------------------------------- champs null / inattendus
def test_champs_null(relais, variante):
    url, _ = relais
    variante("nulls")
    etat, _ = client.lire_etat(url, JETON)
    assert etat["duree_mesure_ms"] is None
    s = etat["sites"][0]
    assert s["https"] == {"code": None, "ms": None} and s["pastille"] is None and s["adresse"] is None
    assert client.etat_site(s) == "panne"          # contrat : pas de réponse locale = panne
    assert etat["ssh"] == {"actif": None, "port": None, "ecoute": None, "sessions": None}
    sy = etat["systeme"]
    assert sy["charge"] == [None, None, None] and sy["batterie"] is None
    assert sy["ram_mo"] == {"utilise": None, "total": None}
    assert etat["tailscale"]["appareils"][0]["publie"] == []
    assert etat["sauvegardes"][0]["taille_o"] is None


def test_normaliser_tolerant():
    brut = {"version": 1, "sites": [None, {"id": "x"}, {"pas_id": 1}], "services": "nimporte",
            "tailscale": {"appareils": [{"nom": "a", "en_ligne": "oui"}]}, "systeme": {"charge": [1, "a"]},
            "resume": {"niveau": "bizarre"}, "champ_futur": 42}
    e = client.normaliser(brut)
    assert [s["id"] for s in e["sites"]] == ["x"]
    assert e["sites"][0]["local"] == {"code": None, "ms": None}
    assert e["services"] == []
    assert e["tailscale"]["appareils"][0]["en_ligne"] is None
    assert e["systeme"]["charge"] == [None, None, None]
    assert e["resume"]["niveau"] is None


def test_normaliser_refuse_non_v2():
    for brut in ([], "x", {"etat": "v1"}):
        with pytest.raises(client.ErreurRelais) as e:
            client.normaliser(brut)
        assert e.value.genre == "format"


def test_variantes_panne_attention(relais, variante):
    url, _ = relais
    variante("panne")
    etat, _ = client.lire_etat(url, JETON)
    assert etat["resume"]["niveau"] == "panne"
    orbit = next(s for s in etat["sites"] if s["id"] == "orbit")
    assert client.etat_site(orbit) == "panne"
    assert client.etat_service(next(s for s in etat["services"] if s["nom"] == "orbit")) == "panne"
    variante("attention")
    etat, _ = client.lire_etat(url, JETON)
    fam = next(s for s in etat["sites"] if s["id"] == "site")
    assert client.etat_site(fam) == "travaux"
    assert client.etat_service(next(s for s in etat["services"] if s["nom"] == "cloud-ensemble")) == "arret"


# ------------------------------------------------------------------------------------- formats et réglages
def test_formats():
    assert F.duree(612000) == "7 j 2 h"
    assert F.duree(3700) == "1 h 01"
    assert F.duree(42) == "42 s"
    assert F.duree(None) == "—"
    assert F.taille(2516582) == "2,4 Mo"
    assert F.nombre(0.56, 2) == "0,56"
    ref = datetime(2026, 12, 1, 12, 0, 0)
    assert F.il_y_a((ref - timedelta(hours=2)).isoformat(), ref) == "il y a 2 h"
    assert F.il_y_a(None) == "—"
    assert F.heure("2026-12-01T11:31:44") == "11:31:44"
    assert F.heure("pas une date") == "—"
    assert F.pourcent(2578, 7299) == pytest.approx(0.353, abs=1e-3)
    assert F.pourcent(None, 10) is None and F.pourcent(1, 0) is None


def test_config(tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path / "Monitoring"))
    c = config.lire()
    assert c["relais"] == "http://100.64.0.10:8095" and c["theme"] == "sombre"
    assert not config.est_configure(c)
    c.update(jeton="abc", theme="clair")
    config.ecrire(c)
    relu = json.loads((tmp_path / "Monitoring" / "config.json").read_text(encoding="utf-8"))
    # J8 : DEFAUTS s'agrandit (page Paramètres) : les clés d'origine sont toujours là, rien d'autre que DEFAUTS
    # 1.6 : dans la copie publiée, les adresses d'exemple (cloud, tableau) ne sont jamais écrites
    exemples = {k for k in config.CLES_EXEMPLE if config.est_exemple(config.DEFAUTS[k])}
    assert {"relais", "jeton", "utilisateur_cloud", "theme"} <= set(relu) == set(config.DEFAUTS) - exemples
    assert config.lire()["theme"] == "clair" and config.est_configure(config.lire())
    (tmp_path / "Monitoring" / "config.json").write_text("{cassé", encoding="utf-8")
    assert config.lire()["theme"] == "sombre"     # fichier illisible : valeurs par défaut, pas de plantage


# ------------------------------------------------------------------------------------- corrections du verdict v1 (J1)
def test_c5_valeurs_alignees_sur_le_serveur_reel(relais):
    """C5 : ids de sites, rôles Tailscale, état de batterie, sauvegardes : mêmes valeurs que le relais réel (A)."""
    url, _ = relais
    for variante in ("ok", "attention", "panne", "nulls"):
        brut = faux_relais.etat_variante(variante)
        ids = [s["id"] for s in brut["sites"]]
        assert ids == ["devis", "site", "orbit", "cloud"]
        assert {a["role"] for a in brut["tailscale"]["appareils"]} <= {"serveur", "appareil"}
        b = brut["systeme"]["batterie"]
        assert b is None or b["etat"] in ("charge", "decharge", "pleine", "branchee")
        assert all(x["site"] in ids for x in brut["sauvegardes"])
        r = next(s for s in brut["services"] if s["nom"] == "relais")
        assert r["relancable"] is False                       # comme A (C1)
    from app import pages
    assert set(pages.ROLES) == {"serveur", "appareil"} and pages.ROLES["appareil"] == "appareil"
    assert set(pages.SENS_BATTERIE) == {"charge", "decharge", "pleine", "branchee"}
    assert pages.SENS_BATTERIE["pleine"] == "pleine" and "branch" in pages.SENS_BATTERIE["branchee"]


def test_c10_fils_lu_et_coeurs_de():
    from app import pages
    e = client.normaliser(faux_relais.etat_ok())
    assert e["systeme"]["coeurs"] == 2 and e["systeme"]["fils"] == 4
    assert pages.coeurs_de({"coeurs": 2, "fils": 4}) == 2
    assert pages.coeurs_de({"coeurs": None, "fils": 4}) == 4
    assert pages.coeurs_de({"coeurs": None, "fils": None}) == 1


def test_c12_nulls_resume_en_panne(relais, variante):
    url, _ = relais
    variante("nulls")
    etat, _ = client.lire_etat(url, JETON)
    assert etat["resume"]["niveau"] == "panne"
    assert all(client.etat_site(s) == "panne" for s in etat["sites"])


# C6 : test croisé avec le classement du serveur réel (monitoring_etat.resume(), ~/Projet/tension_servs)
TENSION = Path.home() / "Projet" / "tension_servs"


@pytest.fixture(scope="module")
def monitoring_etat():
    if not (TENSION / "monitoring_etat.py").exists():
        pytest.skip("tension_servs/monitoring_etat.py absent")
    sys.path.insert(0, str(TENSION))
    import monitoring_etat as me
    return me


CAS_C6 = [((200, 200), None), ((200, 200), "page_vide"), ((None, 200), None), ((404, 200), None), ((503, 200), None), ((200, None), None),
          ((200, 503), None), ((None, 200), "modif"), ((None, 200), "relance"), ((200, 200), "modif"),
          ((200, None), "modif"), ((503, 503), None), ((200, 404), None), ((None, None), "relance")]


@pytest.mark.parametrize("codes,pastille", CAS_C6)
def test_c6_meme_classement_que_resume_du_serveur(monitoring_etat, codes, pastille):
    """Pour un site seul : etat_site (appli) et resume() (serveur) donnent le même niveau panne/attention/ok."""
    local, https = codes
    vide = pastille == "page_vide"            # réserve 3 de J1 : page_vide remonte dans etat_site
    pastille = None if vide else pastille
    site = {"id": "x", "nom": "X", "local": {"code": local, "ms": 5}, "https": {"code": https, "ms": 5},
            "pastille": {"etat": pastille, "message": "", "depuis": None} if pastille else None, "page_vide": vide}
    serveur = monitoring_etat.resume([site], [], {"appareils": [], "dns_ok": True}, {"ecoute": True}, {})["niveau"]
    appli = client.NIVEAU_ETAT_SITE[client.etat_site(site)]
    assert appli == serveur, (codes, pastille, client.etat_site(site), serveur)


def test_c6_https_injoignable_libelle():
    from app import pages
    site = {"local": {"code": 200, "ms": 5}, "https": {"code": None, "ms": None}, "pastille": None}
    # J2 : « HTTPS injoignable » devient l'état « reseau » (icône Tailscale, appareil sans réseau)
    assert client.etat_site(site) == "reseau"
    assert pages.TEXTE_ETAT_SITE["reseau"] == "Sans réseau (Tailscale)"
    assert "lent" not in pages.TEXTE_ETAT_SITE
