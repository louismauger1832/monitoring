"""Tests J2 (contrat v2) : faux relais (codes, ordres simulés, journaux, batterie, conso), client, états des sites
(5 couleurs + icône Tailscale), suivi des ordres, et fenêtre (actions, journaux, batterie, hors ligne, réserves J1).

    cd ~/Projet/monitoring/working && QT_QPA_PLATFORM=offscreen venv/bin/python -m pytest tests_appli -q
Faux relais dans le processus, port libre, ordres simulés raccourcis à 0,6 s (3 s par défaut hors tests).
"""
import copy
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

import faux_relais  # noqa: E402
from app import client  # noqa: E402

JETON = faux_relais.JETON
DUREE = 0.6


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def relais():
    port = port_libre()
    serveur = faux_relais.demarrer(port, "ok", duree=DUREE)
    yield f"http://127.0.0.1:{port}", serveur
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture(autouse=True)
def propre(relais):
    _, s = relais
    s.monde.reinitialiser()
    s.monde.mode = "normal"
    s.monde.variante = "ok"
    yield
    s.monde.reinitialiser()
    s.monde.mode = "normal"
    s.monde.variante = "ok"


def brut(url, chemin, corps=None, jeton=JETON, donnees=None):
    """(code, json) sans passer par le client."""
    entetes = {"Authorization": f"Bearer {jeton}"} if jeton else {}
    d = donnees if donnees is not None else (json.dumps(corps).encode() if corps is not None else None)
    req = urllib.request.Request(url + chemin, data=d, headers=entetes, method="POST" if d is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def attendre_que(cond, max_s=6.0, pas=0.05):
    fin = time.time() + max_s
    while time.time() < fin:
        if cond():
            return True
        time.sleep(pas)
    return cond()


# ============================================================================================ faux relais / contrat
def test_toutes_les_routes_exigent_le_jeton(relais):
    url, _ = relais
    for chemin in ("/v2/etat", "/v2/journal/orbit", "/v2/batterie?h=24", "/v2/conso?h=24"):
        code, rep = brut(url, chemin, jeton=None)
        assert code == 401 and "erreur" in rep, chemin
    code, rep = brut(url, "/v2/action", {"cible": "orbit", "sens": "relancer"}, jeton="faux")
    assert code == 401


@pytest.mark.parametrize("corps,code", [
    ({"cible": "orbit", "sens": "relancer"}, 202),
    ({"cible": "inconnue", "sens": "on"}, 400),
    ({"cible": "orbit", "sens": "exploser"}, 400),
    ({"cible": "terminal", "sens": "relancer"}, 403),
    ({"cible": "relais", "sens": "relancer"}, 403),
    ({"cible": "nginx", "sens": "relancer"}, 403),
    ({"cible": "tailscale-cloud", "sens": "off"}, 403),        # Q3 : « Relancer » seul
    ({"cible": "site-familial", "sens": "relancer"}, 403),     # se pilote par son site
    ({"cible": "tailscale-cloud", "sens": "relancer"}, 202),
    ({"cible": "cloud", "sens": "off"}, 202),
])
def test_codes_action(relais, corps, code):
    url, _ = relais
    c, rep = brut(url, "/v2/action", corps)
    assert c == code, rep
    if code == 202:
        assert rep["ok"] is True and rep["id_action"] and rep["cible"] == corps["cible"] and rep["duree_max_s"] > 0
    else:
        assert isinstance(rep.get("erreur"), str) and rep["erreur"]


def test_400_corps_illisible_ou_trop_long(relais):
    url, _ = relais
    assert brut(url, "/v2/action", donnees=b"{pas du json")[0] == 400
    assert brut(url, "/v2/action", donnees=json.dumps({"cible": "orbit", "sens": "on", "x": "a" * 1200}).encode())[0] == 400


def test_409_deux_actions_de_suite(relais):
    url, _ = relais
    assert brut(url, "/v2/action", {"cible": "orbit", "sens": "relancer"})[0] == 202
    c, rep = brut(url, "/v2/action", {"cible": "orbit", "sens": "off"})
    assert c == 409 and "cours" in rep["erreur"] and rep["id_action"].startswith("a-")    # E2


def test_ordre_attente_pris_fini(relais):
    """Ordre simulé : en attente, puis pris par le gardien (pastille gardien), puis fini dans dernieres_actions."""
    url, s = relais
    rep = client.envoyer_action(url, JETON, "orbit", "relancer")
    e, _ = client.lire_etat(url, JETON)
    a = e["actions_en_cours"]["orbit"]
    assert a["id_action"] == rep["id_action"] and a["sens"] == "relancer" and a["source"] == "v2" and a["debut"]
    assert a["etape"] == "attente"                           # E1 : "en_attente" côté relais, normalisé
    o = next(x for x in e["sites"] if x["id"] == "orbit")
    assert o["pastille"]["etat"] == "normal"                 # pas encore pris
    time.sleep(DUREE / 3 + 0.1)
    e, _ = client.lire_etat(url, JETON)
    o = next(x for x in e["sites"] if x["id"] == "orbit")
    assert o["pastille"]["etat"] == "gardien" and client.etat_site(o) == "gardien"
    time.sleep(DUREE)
    e, _ = client.lire_etat(url, JETON)
    assert "orbit" not in e["actions_en_cours"]
    f = e["dernieres_actions"][0]
    assert f["id_action"] == rep["id_action"] and f["ok"] is True and f["fin"] and f["duree_s"] is not None
    o = next(x for x in e["sites"] if x["id"] == "orbit")
    assert o["pastille"]["etat"] == "normal" and client.etat_site(o, e["tailscale"]["appareils"]) == "ok"


def test_off_puis_on_pastille_eteint(relais):
    url, _ = relais
    client.envoyer_action(url, JETON, "site", "off")
    time.sleep(DUREE + 0.2)
    e, _ = client.lire_etat(url, JETON)
    s = next(x for x in e["sites"] if x["id"] == "site")
    assert s["pastille"]["etat"] == "eteint" and s["local"]["code"] is None
    assert client.etat_site(s, e["tailscale"]["appareils"], False, e["dernieres_actions"]) == "eteint"
    client.envoyer_action(url, JETON, "site", "on")
    time.sleep(DUREE + 0.2)
    e, _ = client.lire_etat(url, JETON)
    s = next(x for x in e["sites"] if x["id"] == "site")
    assert s["pastille"]["etat"] == "normal" and s["local"]["code"] == 200


def test_modif_de_claude_remise_apres_l_ordre(relais):
    url, s = relais
    s.monde.variante = "attention"                      # site familial : pastille modif (Claude)
    client.envoyer_action(url, JETON, "site", "relancer")
    time.sleep(DUREE / 3 + 0.1)
    e, _ = client.lire_etat(url, JETON)
    assert next(x for x in e["sites"] if x["id"] == "site")["pastille"]["etat"] == "modif"   # jamais touchée
    time.sleep(DUREE)
    e, _ = client.lire_etat(url, JETON)
    p = next(x for x in e["sites"] if x["id"] == "site")["pastille"]
    assert p["etat"] == "modif" and p["message"] == "Nouvelle rubrique photos"


def test_cloud_off_acces_coupe(relais):
    url, _ = relais
    client.envoyer_action(url, JETON, "cloud", "off")
    time.sleep(DUREE + 0.2)
    e, _ = client.lire_etat(url, JETON)
    c = next(x for x in e["sites"] if x["id"] == "cloud")
    assert c["pilotage"] == "acces" and c["pastille"] is None
    assert c["local"]["code"] == 200 and c["https"]["code"] is None        # Nextcloud tourne, accès coupé
    assert client.etat_site(c, e["tailscale"]["appareils"], False, e["dernieres_actions"]) == "eteint"


def test_echec_et_sans_gardien(relais):
    url, s = relais
    s.monde.mode = "echec"
    r = client.envoyer_action(url, JETON, "orbit", "relancer")
    time.sleep(DUREE + 0.2)
    e, _ = client.lire_etat(url, JETON)
    f = e["dernieres_actions"][0]
    assert f["id_action"] == r["id_action"] and f["ok"] is False and f["message"]
    s.monde.mode = "sans_gardien"
    r = client.envoyer_action(url, JETON, "devis", "relancer")
    time.sleep(DUREE)
    e, _ = client.lire_etat(url, JETON)
    assert next(x for x in e["sites"] if x["id"] == "devis")["pastille"]["etat"] == "normal"   # personne ne prend
    assert attendre_que(lambda: client.lire_etat(url, JETON)[0]["dernieres_actions"][0]["id_action"] == r["id_action"],
                        8)
    f = client.lire_etat(url, JETON)[0]["dernieres_actions"][0]
    assert f["ok"] is False and "aucun gardien" in f["message"].lower()


def test_client_genres_d_erreur(relais):
    url, _ = relais
    for cible, sens, genre in (("terminal", "relancer", "refus"), ("x", "on", "requete")):
        with pytest.raises(client.ErreurRelais) as e:
            client.envoyer_action(url, JETON, cible, sens)
        assert e.value.genre == genre and e.value.message
    client.envoyer_action(url, JETON, "orbit", "relancer")
    with pytest.raises(client.ErreurRelais) as e:
        client.envoyer_action(url, JETON, "orbit", "relancer")
    assert e.value.genre == "occupe" and e.value.code == 409
    with pytest.raises(client.ErreurRelais) as e:
        client.envoyer_action(url, "mauvais", "devis", "relancer")
    assert e.value.genre == "jeton"


# ============================================================================================ journaux
def test_journal(relais):
    url, _ = relais
    j = client.lire_journal(url, JETON, "orbit", 200)
    assert j["service"] == "orbit" and j["source"] == "fichier" and j["fichier"] == "orbit.log"
    assert len(j["lignes"]) == 200 and j["heure"] and j["tronque"] is False
    j = client.lire_journal(url, JETON, "relais", 50, "systemd")
    assert j["source"] == "systemd" and j["fichier"] is None and len(j["lignes"]) == 50
    assert j["masquees"] == sum(1 for x in j["lignes"] if "«masqué»" in x)        # E9 : lignes masquées
    for chemin, code in (("/v2/journal/orbit?n=0", 400), ("/v2/journal/orbit?n=1001", 400),
                         ("/v2/journal/terminal", 404), ("/v2/journal/jeton.log", 404)):
        assert brut(url, chemin)[0] == code, chemin
    with pytest.raises(client.ErreurRelais) as e:
        client.lire_journal(url, JETON, "terminal")
    assert e.value.genre == "introuvable"
    assert set(client.JOURNAUX) == set(faux_relais.JOURNAUX)        # même liste blanche que le contrat § 5.3


def test_journaux_sans_secret_en_clair(relais):
    url, _ = relais
    for svc in client.JOURNAUX:
        for l in client.lire_journal(url, JETON, svc, 1000)["lignes"]:
            assert "Bearer " not in l.replace("Bearer «masqué»", "") and "@" not in l


# ============================================================================================ batterie / conso
def test_batterie_contrat(relais):
    url, _ = relais
    for h in (6, 12, 24, 72, 168):
        b = client.lire_batterie(url, JETON, h)
        assert b["h"] == h and b["seuil_bas"] == 3 and b["capacite_estimee_wh"]
        assert b["maintenant"]["etat"] in ("charge", "decharge", "pleine", "branchee")
        assert 0 < len(b["points"]) <= 2000
        assert all(p["etat"] in ("charge", "decharge", "pleine", "branchee") for p in b["points"])
        lettres = [r["lettre"] for r in b["reperes"]]
        assert lettres == [chr(65 + i) for i in range(len(lettres))]
        assert {r["code"] for r in b["reperes"]} <= {"creux", "pic", "decharge", "bas", "trou", "retour"}
        assert all(ph["genre"] in ("charge", "decharge", "pleine", "branchee", "eteint") for ph in b["phases"])
        for a, c in zip(b["phases"], b["phases"][1:]):
            assert a["fin"] == c["debut"]                          # phases bout à bout
        assert b["phases"][-1]["fin"] == b["maintenant"]["releve"]
        assert b["extremes"]["max"]["pct"] >= b["extremes"]["min"]["pct"]
    b = client.lire_batterie(url, JETON, 168)
    assert b["trous"] and any(r["code"] == "trou" for r in b["reperes"]) and any(r["code"] == "bas" for r in b["reperes"])
    p = client.lire_batterie(url, JETON, 24)["prevision"]
    assert p["base"] == "segment" and p["r"] > 0 and p["t_plein"] and p["t_vide"] is None
    for h in (0, 169):
        assert brut(url, f"/v2/batterie?h={h}")[0] == 400


def test_conso_contrat(relais):
    url, _ = relais
    c = client.lire_conso(url, JETON, 24)
    assert c["h"] == 24 and c["points"]
    assert all(p["w"] is None for p in c["points"] if p["etat"] == "pleine")
    assert c["decharge"]["n"] > 0 and c["decharge"]["min"] <= c["decharge"]["moyenne"] <= c["decharge"]["max"]
    assert c["energie_sortie_wh"] > 0 and c["sans_mesure"] == sum(1 for p in c["points"] if p["etat"] == "pleine")
    assert brut(url, "/v2/conso?h=500")[0] == 400


def test_preparer_batterie(relais):
    from app import batterie as bat
    url, _ = relais
    b = client.lire_batterie(url, JETON, 24)
    d = bat.preparer(b, client.lire_conso(url, JETON, 24))
    assert len(d["pts"]) == len(d["lisse"]) and all(0 <= v <= 100 for v in d["lisse"])
    assert d["phases"][0]["nom"] == "Début de la période" and d["phases"][-1]["jusqu"] is None
    assert all(ph["t0"] <= ph["t1"] for ph in d["phases"])
    ch = bat.chemin_lisse([(0, 10), (10, 20), (20, 20), (30, 5)])
    r = ch.boundingRect()
    assert r.top() >= 5 - 1e-6 and r.bottom() <= 20 + 1e-6          # cubique monotone : pas de dépassement
    assert bat.graduations(0, 3600 * 24) and bat.duree_h(3900) == "1 h 05" and bat.signe(-6.66) == "−6,7"


# ============================================================================================ états des sites
SITE = {"id": "orbit", "nom": "Orbit", "adresse": "https://orbit.tailnet-exemple.ts.net",
        "local": {"code": 200, "ms": 5}, "https": {"code": 200, "ms": 5}, "pastille": None, "page_vide": False}
APPAREILS = [{"nom": "orbit", "en_ligne": True}]


@pytest.mark.parametrize("modif,attendu", [
    ({}, "ok"),
    ({"pastille": {"etat": "normal"}}, "ok"),
    ({"pastille": {"etat": "modif"}}, "travaux"),
    ({"pastille": {"etat": "relance"}, "local": {"code": None, "ms": None}}, "travaux"),
    ({"pastille": {"etat": "gardien"}, "local": {"code": None, "ms": None}}, "gardien"),
    ({"pastille": {"etat": "eteint"}, "local": {"code": None, "ms": None}}, "eteint"),
    ({"local": {"code": None, "ms": None}}, "panne"),
    ({"local": {"code": 502, "ms": 5}}, "panne"),
    ({"page_vide": True}, "vide"),
    ({"https": {"code": None, "ms": None}}, "reseau"),
    # correcteur J2 B1 : gardien en --pastilles v1 (relance / modif écrites avec "par": "gardien")
    ({"pastille": {"etat": "relance", "par": "gardien"}}, "gardien"),
    ({"pastille": {"etat": "modif", "par": "gardien"}, "local": {"code": None, "ms": None}}, "eteint"),
    ({"pastille": {"etat": "modif", "par": None}}, "travaux"),
])
def test_etat_site_cinq_couleurs(modif, attendu):
    s = dict(copy.deepcopy(SITE), **modif)
    assert client.etat_site(s, APPAREILS) == attendu


def test_etat_site_reseau():
    assert client.etat_site(SITE, [{"nom": "orbit", "en_ligne": False}]) == "reseau"     # appareil Tailscale coupé
    assert client.etat_site(SITE, APPAREILS, hors_ligne=True) == "reseau"                 # relais injoignable
    assert client.appareil_du_site(SITE, APPAREILS)["nom"] == "orbit"


def test_e3_relancable_seulement_q3():
    e = client.normaliser(faux_relais.etat_ok())
    assert {s["nom"] for s in e["services"] if s["relancable"]} == set(client.SERVICES_RELANCER)


def test_sens_permis():
    e = client.normaliser(faux_relais.etat_ok())
    assert client.sens_permis("orbit", e) == ("on", "off", "relancer")
    assert client.sens_permis("terminal", e) == () and client.sens_permis("relais", e) == ()
    assert client.sens_permis_service("tailscale-cloud", e) == ("relancer",)
    assert client.sens_permis_service("devis", e) == () and client.sens_permis_service("nginx", e) == ()


# C6 étendu : gardien / eteint face à resume() du serveur, seulement quand le serveur connaît ces états
TENSION = Path.home() / "Projet" / "tension_servs"


def test_c6_gardien_eteint_avec_le_serveur():
    if not (TENSION / "monitoring_etat.py").exists():
        pytest.skip("monitoring_etat.py absent")
    sys.path.insert(0, str(TENSION))
    import inspect
    import monitoring_etat as me
    if "gardien" not in inspect.getsource(me.resume):
        pytest.skip("resume() du serveur ne connaît pas encore gardien / eteint (travail de A au J2)")
    for p in ("gardien", "eteint"):
        site = dict(copy.deepcopy(SITE), local={"code": None, "ms": None}, https={"code": None, "ms": None},
                    pastille={"etat": p, "message": "", "depuis": None})
        serveur = me.resume([site], [], {"appareils": [], "dns_ok": True}, {"ecoute": True}, {})["niveau"]
        assert client.NIVEAU_ETAT_SITE[client.etat_site(site)] == serveur, p


def test_b1_pastilles_v1_du_gardien_croise_avec_le_serveur(tmp_path, monkeypatch):
    """Correcteur J2 B1, 3 cas croisés : statut.json → monitoring_etat.pastilles() (A1, "par") → client.etat_site."""
    if not (TENSION / "monitoring_etat.py").exists():
        pytest.skip("monitoring_etat.py absent")
    sys.path.insert(0, str(TENSION))
    import monitoring_etat as me
    f = tmp_path / "statut.json"
    f.write_text(json.dumps({
        "orbit": {"etat": "relance", "message": "Monitoring : relance", "depuis": "2026-12-02T10:00:00",
                  "par": "gardien"},
        "devis": {"etat": "modif", "message": "Éteint par Louis (Monitoring)", "depuis": "2026-12-02T10:00:00",
                  "par": "gardien"},
        "famille": {"etat": "modif", "message": "travaux", "depuis": "2026-12-02T10:00:00"}}))
    monkeypatch.setattr(me, "FICHIER_STATUT", str(f))
    pst = me.pastilles()
    attendu = {"orbit": ("gardien", 200), "devis": ("eteint", None), "famille": ("travaux", 200)}
    for cle, (etat, code) in attendu.items():
        site = dict(copy.deepcopy(SITE), id=cle, local={"code": code, "ms": 5}, pastille=pst[cle])
        assert client.etat_site(site, APPAREILS) == etat, (cle, pst[cle])
        serveur = me.resume([site], [], {"appareils": [], "dns_ok": True}, {"ecoute": True}, {})["niveau"]
        assert client.NIVEAU_ETAT_SITE[client.etat_site(site, APPAREILS)] == serveur, cle


# ============================================================================================ suivi des ordres
def test_gestion_actions_suivi(relais):
    from PySide6.QtWidgets import QApplication
    from app.actions import Connexion, GestionActions
    from app.fenetre import creer_application
    creer_application(["t"])
    url, _ = relais
    g = GestionActions(Connexion(url, JETON))
    s = g.envoyer("orbit", "relancer", "Orbit")
    assert s.etape == "envoi" and g.en_cours()
    fin = time.time() + 4
    vus = set()
    while time.time() < fin and not (s.etape == "fini"):
        QApplication.processEvents()
        if s.id_action:
            e, _ = client.lire_etat(url, JETON)
            g.maj_etat(e)
        vus.add(s.etape)
        time.sleep(0.05)
    assert {"attente", "pris", "fini"} <= vus and s.ok is True and not g.en_cours()
    s2 = g.envoyer("terminal", "relancer", "terminal")
    assert attendre_que(lambda: (QApplication.processEvents(), s2.etape == "erreur")[1], 3)
    assert s2.message.startswith("Refusé")


def test_b4_suivi_abandonne_apres_duree_max_plus_150(relais):
    """Correcteur J2 B4 : sans résultat après duree_max_s + 150 s → « résultat inconnu », boutons libérés."""
    from PySide6.QtWidgets import QApplication
    from app.actions import ABANDON_MARGE_S, Connexion, GestionActions
    from app.fenetre import creer_application
    creer_application(["t"])
    url, _ = relais
    g = GestionActions(Connexion(url, JETON))
    s = g.envoyer("tailscale-famille", "relancer", "tailscale-famille")
    assert attendre_que(lambda: (QApplication.processEvents(), s.etape == "attente")[1], 3)
    assert s.duree_max == 60 and g.en_cours()
    g.abandonner_trop_longs(s.depart + 60 + ABANDON_MARGE_S - 1)
    assert s.actif                                                     # pas encore
    g.abandonner_trop_longs(s.depart + 60 + ABANDON_MARGE_S + 1)
    assert s.etape == "erreur" and not s.actif and not g.en_cours()
    assert s.message.startswith("Résultat inconnu")
    from app.actions import texte_suivi
    assert texte_suivi(s).startswith("Résultat inconnu")


def test_gestion_adopte_un_ordre_d_ailleurs(relais):
    from app.actions import Connexion, GestionActions
    url, _ = relais
    g = GestionActions(Connexion(url, JETON))
    client.envoyer_action(url, JETON, "tailscale-orbit", "relancer")        # lancé par un autre PC
    e, _ = client.lire_etat(url, JETON)
    g.maj_etat(e)
    s = g.suivi("tailscale-orbit")
    assert s is not None and s.externe and s.actif


def test_b7_virgule_parentheses_et_journaux_des_gardiens():
    """Correcteur J2 B7 : « 1,5 s », pas de « ) (» après un message entre parenthèses, journaux des gardiens."""
    from app.actions import Suivi, texte_suivi
    assert client._secondes(1.5) == "1,5" and client._secondes(8) == "8"
    s = Suivi("orbit", "off", "Orbit")
    s.etape, s.ok, s.message, s.duree_s = "fini", True, "Éteint (jusqu'au prochain démarrage du PC)", 0
    assert texte_suivi(s) == "Fini : Éteint (jusqu'au prochain démarrage du PC) · 0 s"
    assert {"orbit-gardien", "famille-gardien", "cloud-gardien", "devis-ordres"} <= set(client.JOURNAUX)
    tension = Path.home() / "Projet" / "tension_servs"
    if (tension / "monitoring_journal.py").exists():
        sys.path.insert(0, str(tension))
        import monitoring_journal as mj
        assert set(client.JOURNAUX) == {k for k in mj.JOURNAUX if k != "batterie-releve"}
