"""v0.8 (J9 lot A, 04/12/2026) : page Système (sécurité ssh, mises à jour Debian, santé du disque), lecture des 3
routes, alertes, cases de Paramètres, contre le faux relais (modes ok / alerte / non_installe)."""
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
import faux_systeme_v08 as FS  # noqa: E402
from app import client, config, systeme  # noqa: E402
from app.fenetre import PAGES, Fenetre, creer_application  # noqa: E402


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
    FS.changer_mode("ok")
    srv.shutdown()
    srv.server_close()


def test_lecture_trois_routes(relais):
    for mode in FS.MODES:
        FS.changer_mode(mode)
        for quoi in systeme.ROUTES:
            d = systeme.lire(relais, faux_relais.JETON, quoi)
            assert d["resume"]["niveau"] in systeme.NIVEAUX, (mode, quoi)
    FS.changer_mode("ok")
    s = systeme.lire(relais, faux_relais.JETON, "securite")
    assert s["installe"] and len(s["par_heure"]) == 24 and s["ssh"]["actif"] is True
    with pytest.raises(client.ErreurRelais) as e:
        systeme.lire(relais, "mauvais", "disque")
    assert e.value.genre == "jeton"


def test_normaliser_champs_abimes():
    s = systeme.normaliser("securite", {"resume": {"niveau": "??"}, "par_heure": ["x", {"heure": 3}], "ssh": None})
    assert s["resume"]["niveau"] == "inconnu" and s["installe"] is None and s["ssh"] == {"actif": None, "ecoute": []}
    assert s["par_heure"] == [{"heure": None, "reussies": 0, "refusees": 0}]   # "x" écarté
    m = systeme.normaliser("majsys", None)
    assert m["nb"] == 0 and m["paquets"] == [] and m["redemarrage"]["requis"] is None
    d = systeme.normaliser("disque", {"disques": [{"etat_global": "bof", "usure_pct": "80"}, 5]})
    assert d["disques"][0]["etat_global"] == "inconnu" and d["disques"][0]["usure_pct"] is None


def _norm(quoi):
    return systeme.normaliser(quoi, FS.repondre(f"/v2/{quoi}"))


def test_alertes_une_fois_et_rearmement():
    a = systeme.AlertesSysteme({})
    FS.changer_mode("ok")
    assert all(a.comparer(q, _norm(q)) == [] for q in systeme.ROUTES)
    FS.changer_mode("alerte")
    s = a.comparer("securite", _norm("securite"))
    assert len(s) == 1 and s[0][0] == "Série de refus SSH" and s[0][2] == "panne" and "14" in s[0][1]
    m = a.comparer("majsys", _norm("majsys"))
    assert len(m) == 1 and "9 j" in m[0][1] and "sudo apt upgrade" in m[0][1]
    d = a.comparer("disque", _norm("disque"))
    assert [x[0] for x in d] == ["Disque nvme0 : 2 erreur(s) média", "Disque nvme0 usé à 84 %"]
    # même état : rien de plus
    assert all(a.comparer(q, _norm(q)) == [] for q in systeme.ROUTES)
    # retour à la normale puis nouvelle série : l'alerte revient
    FS.changer_mode("ok")
    assert all(a.comparer(q, _norm(q)) == [] for q in systeme.ROUTES)
    FS.changer_mode("alerte")
    assert len(a.comparer("securite", _norm("securite"))) == 1
    FS.changer_mode("ok")


def test_alertes_non_installe_et_cases():
    FS.changer_mode("non_installe")
    a = systeme.AlertesSysteme({})
    assert all(a.comparer(q, _norm(q)) == [] for q in systeme.ROUTES)
    FS.changer_mode("alerte")
    reglages = {"alerte_ssh": False, "alerte_majsys": False, "alerte_disque_sante": False}
    b = systeme.AlertesSysteme(reglages)
    assert all(b.comparer(q, _norm(q)) == [] for q in systeme.ROUTES)
    reglages["alerte_ssh"] = True                 # suivi continu : pas de rafale en recochant
    assert b.comparer("securite", _norm("securite")) == []
    FS.changer_mode("ok")


@pytest.fixture(scope="module")
def fenetre(relais, tmp_path_factory):
    os.environ["MONITORING_DOSSIER"] = str(tmp_path_factory.mktemp("conf"))
    creer_application(["t"])
    f = Fenetre(dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON))
    f.resize(1280, 800)
    f.show()
    assert attendre(f.a_jour, 10)
    yield f
    f.zone_notif.quitter_vraiment = True
    f.close()


def test_page_dans_la_fenetre(fenetre):
    f = fenetre
    assert ("systeme", "Sécurité", "bouclier") in PAGES and "systeme" in f.pages
    assert [c for c, _, _ in PAGES].index("systeme") == [c for c, _, _ in PAGES].index("serveur") + 1
    assert hasattr(f.zone_notif.alertes, "systeme")
    for cle in ("alerte_ssh", "alerte_majsys", "alerte_disque_sante"):
        assert cle in f.pages["parametres"].lignes and config.DEFAUTS[cle] is True


def test_page_modes(fenetre):
    f = fenetre
    p = f.pages["systeme"]
    f.aller("systeme")
    for mode, attendu in (("ok", "Tout va bien"), ("alerte", "Problème"), ("non_installe", "Non installé")):
        FS.changer_mode(mode)
        assert attendre(lambda: not p.suivi.en_cours, 10)
        p.actualiser()
        assert attendre(lambda: not p.suivi.en_cours and p.b_actualiser.isEnabled(), 10)
        assert p.c_disque.puce._texte == attendu, mode
        if mode == "non_installe":
            for c in (p.c_securite, p.c_majsys):           # 1.6 : le détail est dans le panneau de la tuile
                c.volet.basculer(True, animer=False)
            assert p.c_securite.absent.isVisible() and not p.c_securite.contenu_carte.isVisible()
            assert "installer_monitoring_root.sh" in p.info.text()
            assert p.c_majsys.contenu_carte.isVisible()            # apt ne demande pas root
        if mode == "alerte":
            assert p.c_securite.c_1h.valeur.text() == "14" and "Redémarrage demandé" in p.c_majsys.redemarrage._texte
    FS.changer_mode("ok")


def test_carte_securite_sources(fenetre):
    """J9 suite (Tailscale SSH) : source et appareil des dernières connexions ; compteurs par source dans le pied."""
    f = fenetre
    p = f.pages["systeme"]
    f.aller("systeme")
    FS.changer_mode("ok")
    assert attendre(lambda: not p.suivi.en_cours, 10)
    p.actualiser()
    assert attendre(lambda: not p.suivi.en_cours and p.b_actualiser.isEnabled(), 10)
    lignes = p.c_securite.l_reussies.lignes
    assert lignes[0].val._texte == "Tailscale SSH" and "pc-portable (100.64.0.21)" in lignes[0].sous.text()
    assert lignes[1].val._texte == "Tailscale SSH" and "telephone (100.64.0.23) · 21 min" in lignes[1].sous.text()
    assert lignes[2].val._texte == "SSH classique · clé" and "192.168.x.x" in lignes[2].sous.text()
    assert "Tailscale SSH : 20 ok" in p.c_securite.pied.text() and "SSH classique : 3 ok" in p.c_securite.pied.text()
    assert "pc-portable · Tailscale" in p.c_securite.l_adresses.lignes[0].sous.text()
    # relevé v1 (sans source) : comme avant ; appareil qui ressemble à un compte : écarté
    s = systeme.normaliser("securite", {"dernieres_reussies": [{"quand": "2026-12-04T10:00:00", "utilisateur": "louis",
                                                                "ip": "100.1.2.3", "genre": "tailscale",
                                                                "methode": "clé", "appareil": "x@y.z"}]})
    x = s["dernieres_reussies"][0]
    assert x["source"] is None and x["appareil"] is None and s["par_source"] is None
    assert systeme._ligne_reussie(x)[2] == "clé"


def test_page_relais_injoignable():
    creer_application(["t"])

    class C:
        relais, jeton = "http://127.0.0.1:9", "x"
    p = systeme.PageSysteme(C())
    p.suivi.lire()
    assert attendre(lambda: p.c_disque.puce._texte == "Injoignable", 20)
    assert "Lecture impossible" in p.c_securite.resume.text()
