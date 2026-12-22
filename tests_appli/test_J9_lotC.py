"""v0.8 (J9 lot C, 04/12/2026) : présence des appareils dans l'onglet Tailscale, rapport de la semaine (page posée sur
la fenêtre, PDF, rapport automatique du lundi, réglage), contre le faux relais (port libre au hasard)."""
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
import faux_relais  # noqa: E402
from app import client, config, presence, rapport  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402

REF = datetime(2026, 12, 4, 14, 0, 0)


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


@pytest.fixture(scope="module", autouse=True)
def appli():
    return creer_application(["test"])        # QTextDocument / QPdfWriter : il faut l'application Qt


@pytest.fixture
def dossiers(tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path / "conf"))
    monkeypatch.setenv("MONITORING_RAPPORTS", str(tmp_path / "rapports"))
    return tmp_path


def _iso(dt):
    return dt.isoformat(timespec="seconds")


# ---------------------------------------------------------------------------------------------- présence (pur)
def test_textes_presence():
    p = {"suivi": True, "depuis": _iso(REF - timedelta(hours=2, minutes=10)), "approx": False, "vu_en_ligne": None,
         "passages_7j": 3, "suivi_depuis": _iso(REF - timedelta(days=20))}
    e, d, aide = presence.textes({"en_ligne": True, "vu": None, "presence": p}, REF)
    assert e == "En ligne depuis 2 h 10" and "3 connexions" in d and "suivie" in aide
    e, d, _ = presence.textes({"en_ligne": True, "vu": None, "presence": dict(p, approx=True)}, REF)
    assert e == "En ligne" and d.startswith("depuis au moins 2 h 10")
    hors = dict(p, suivi=False, vu_en_ligne=_iso(REF - timedelta(hours=5)), passages_7j=1)
    e, d, aide = presence.textes({"en_ligne": False, "vu": None, "presence": hors}, REF)
    assert e == "Hors ligne · vu il y a 5 h" and d == "1 connexion sur 7 j"
    # relais d'avant v0.8 : textes d'avant
    assert presence.textes({"en_ligne": True, "vu": None, "presence": None}, REF) == ("En ligne", "", "")
    assert presence.textes({"en_ligne": None, "presence": p}, REF)[0] == "État inconnu"
    # désaccord (depuis null) : pas de durée fausse
    e, d, _ = presence.textes({"en_ligne": True, "vu": None, "presence": dict(p, depuis=None, passages_7j=0)}, REF)
    assert (e, d) == ("En ligne", "")


def test_client_presence(relais):
    etat, _ = client.lire_etat(relais, faux_relais.JETON)
    pc = next(a for a in etat["tailscale"]["appareils"] if a["nom"] == "pc-fixe")
    assert pc["presence"]["suivi"] is True and pc["presence"]["passages_7j"] == 9 and pc["presence"]["depuis"]
    faux_relais.PRESENCE = False
    try:
        etat, _ = client.lire_etat(relais, faux_relais.JETON)
        assert all(a["presence"] is None for a in etat["tailscale"]["appareils"])
    finally:
        faux_relais.PRESENCE = True
    assert client._presence({"suivi": "oui", "passages_7j": "x"}) == {
        "suivi": None, "depuis": None, "approx": False, "vu_en_ligne": None, "passages_7j": 0, "suivi_depuis": None}


# ---------------------------------------------------------------------------------------------- rapport (pur + PDF)
def test_rapport_sans_routes_du_lot_A(relais, dossiers):
    d = rapport.collecter(relais, faux_relais.JETON)
    assert d["erreurs"] == {}
    # routes du lot A : lues si le relais les connaît ; sinon (404) None -> « — »
    assert rapport._optionnel(relais, faux_relais.JETON, "/v2/inexistante") is None
    avec = rapport.resumer(d)
    if d["majsys"] is not None:
        assert avec["majsys"]["texte"]
    if d["disque"] is not None:
        assert avec["disque"]["sante"]
    d = dict(d, disque=None, majsys=None)
    r = rapport.resumer(d)
    assert r["majsys"] is None and r["disque"]["sante"] is None
    assert r["arrets"] == 2 and r["minutes"] == 4 and r["dispo_min"] == pytest.approx(99.96)
    assert r["actions"]["relances_auto"] == 1 and r["actions"]["echecs"] == 2
    assert r["batterie"]["min"] is not None and r["batterie"]["heures_batterie"] > 0
    assert r["verdict"][0] == "attention"
    h = rapport.composer_html(r, rapport.couleurs(None, pdf=True))
    assert "Mises à jour Debian" in h and "rgba" not in h
    assert "Rapport de la semaine</p>" in h and "Rapport de la semaine</p>" not in rapport.composer_html(
        r, rapport.couleurs(None, pdf=True), titre=False)
    pdf = rapport.exporter_pdf(r, dossiers / "rapports" / rapport.nom_pdf(r["fin"]))
    assert pdf.read_bytes()[:5] == b"%PDF-" and not list(pdf.parent.glob("*.tmp"))
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(pdf))
    assert len(doc) == 1                                        # une page avec les données du faux relais
    txt = doc[0].get_textpage().get_text_range()
    assert "Disponibilité des sites" in txt and "Relances et actions" in txt
    doc.close()


def test_rapport_avec_routes_du_lot_A():
    d = {"heure": _iso(REF), "etat": {"systeme": {"disque_go": {"utilise": 200, "total": 226}}},
         "disque": {"installe": True, "resume": {"niveau": "attention", "texte": "Usure à surveiller"},
                    "disques": [{"modele": "KBG40ZNT256G", "usure_pct": 64, "temperature_c": 41, "erreurs_media": 0}]},
         "majsys": {"nb": 48, "nb_securite": 3, "redemarrage": {"requis": True, "paquets": []},
                    "resume": {"niveau": "attention", "texte": "48 mises à jour, dont 3 de sécurité"}}}
    r = rapport.resumer(d)
    assert r["verdict"][0] == "inconnu" and r["sites"] is None and r["actions"] is None
    assert r["disque"]["sante"] == "Usure à surveiller" and "usure 64 %" in r["disque"]["details"][0]
    assert r["majsys"] == {"texte": "48 mises à jour, dont 3 de sécurité", "niveau": "attention"}
    sans_resume = rapport._majsys({"nb": 2, "nb_securite": 1, "redemarrage": {"requis": True}})
    assert sans_resume["texte"] == "2 mises à jour en attente, dont 1 de sécurité, redémarrage demandé"
    # J9 C6 : la route dit « ok » tant que la sécurité attend < 7 j ; le rapport, lui, passe à l'orange dès 1
    recente = rapport._majsys({"nb": 5, "nb_securite": 1, "resume": {"niveau": "ok", "texte": "5 mise(s) à jour"}})
    assert recente["niveau"] == "attention"
    assert rapport._majsys({"nb": 5, "nb_securite": 0, "resume": {"niveau": "ok", "texte": "x"}})["niveau"] == "ok"
    hr = rapport.composer_html(dict(r, majsys=recente), rapport.couleurs(None, pdf=True))
    assert rapport.couleurs(None, pdf=True)["attention"] in hr.split("Mises à jour Debian", 1)[1][:400]
    h = rapport.composer_html(r, rapport.couleurs(None, pdf=True))
    assert "200 / 226 Go" in h and "KBG40ZNT256G" in h
    disque_absent = rapport._disque({}, {"installe": False, "resume": {"niveau": "inconnu", "texte": ""}})
    assert disque_absent["sante"] == "Relevé root non installé"


def test_quand_faire_le_rapport():
    class F:
        conf = {"rapport_semaine": True, "rapport_dernier": ""}
    lundi = datetime(2026, 12, 7, 7, 30)
    rs = rapport.RapportSemaine.__new__(rapport.RapportSemaine)
    rs.conf = F.conf
    rs.horloge = lambda: lundi
    assert not rs.a_faire(lundi)                                   # lundi avant 8 h
    assert rs.a_faire(lundi.replace(hour=8))
    assert rs.a_faire(datetime(2026, 12, 9, 10))                   # mercredi : Monitoring fermé lundi
    F.conf["rapport_dernier"] = rapport.semaine(lundi)
    assert not rs.a_faire(datetime(2026, 12, 9, 10))               # déjà fait cette semaine
    assert rs.a_faire(datetime(2026, 12, 14, 9))                   # semaine suivante
    F.conf["rapport_semaine"] = False
    assert not rs.a_faire(datetime(2026, 12, 14, 9))
    assert rapport.semaine(lundi) == "2026-S50"


# ---------------------------------------------------------------------------------------------- dans la fenêtre
def test_fenetre_presence_rapport_et_reglage(relais, dossiers):
    creer_application(["test"])
    conf = dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON, rapport_dernier="")
    assert config.DEFAUTS["rapport_semaine"] is True
    f = Fenetre(conf)
    try:
        f.resize(1280, 800)
        f.show()
        assert attendre(f.a_jour, 10)
        # onglet Tailscale : en ligne depuis / vu il y a
        pt = f.pages["tailscale"]
        c = pt.cartes_app["pc-fixe"]
        assert c.etat.text().startswith("En ligne depuis 2 h") and not c.presence.isHidden()
        assert c.presence.text().endswith("9 connexions sur 7 j")
        assert pt.cartes_app["pc-portable"].etat.text() == "Hors ligne · vu il y a 2 h"
        # rapport automatique : fait à la première mesure de la semaine (option cochée par défaut)
        rs = f.pages["parametres"].options.rapport
        assert attendre(lambda: rs.dernier is not None, 15)
        r, pdf = rs.dernier
        assert pdf is not None and pdf.exists() and pdf.parent == dossiers / "rapports"
        assert f.conf["rapport_dernier"] == rapport.semaine(datetime.now())
        assert config.lire()["rapport_dernier"] == f.conf["rapport_dernier"]
        assert rs.verifier(f.etat) is False                         # une seule fois par semaine
        # bouton de la page Incidents : rapport posé sur la fenêtre
        f.aller("incidents")
        f.pages["incidents"].b_rapport.click()
        vue = f._rapport
        assert attendre(lambda: vue.resume is not None, 10) and vue.isVisible()
        assert "Disponibilité des sites" in vue.vue.toPlainText()
        assert vue.exporter() is not None and vue.pdf.exists()
        vue.fermer()
        assert not vue.isVisible()
        # réglage dans Paramètres, coché ; décoché = enregistré
        lg = f.pages["parametres"].lignes["rapport_semaine"]
        assert lg.bascule.isChecked()
        from app.parametres import regler
        regler(f, "rapport_semaine", False)
        assert config.lire()["rapport_semaine"] is False and not lg.bascule.isChecked()
    finally:
        f.minuteur.stop()
        f.zone_notif.quitter_vraiment = True
        f.close()
