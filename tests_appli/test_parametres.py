"""J8 lot 3 : page Paramètres (sections, cases, synchro avec le menu de l'icône), palettes (mêmes clés, noms uniques,
contrastes ≥ 4,5 mesurés), options (résumé du matin, raccourci Ctrl+Alt+M, mode compact), hors écran contre le faux
relais."""
import copy
import json
import os
import socket
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import client, config, theme  # noqa: E402
from app.fenetre import PAGES, Fenetre, creer_application  # noqa: E402


def attendre(cond, max_s=6.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture(scope="module")
def app():
    return creer_application(["tests"])


@pytest.fixture(scope="module")
def relais():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    serveur = faux_relais.demarrer(port, "ok", duree=0.9)
    yield port
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture
def fen(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{relais}", jeton=faux_relais.JETON))
    f.resize(1280, 800)
    f.show()
    assert attendre(f.a_jour)
    yield f
    f.minuteur.stop()
    opt = f.pages["parametres"].options
    if opt.compact is not None:
        opt.compact.close()
    f.zone_notif.quitter_vraiment = True
    f.close()
    theme.choisir("sombre", theme.PALETTE_DEFAUT)


def _conf_disque():
    return json.loads(config.chemin().read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------------------------- config
def test_defauts_options_decochees_le_reste_coche():
    d = config.DEFAUTS
    assert d["resume_matin"] is False and d["raccourci"] is False and d["compact"] is False
    for cle in ("garder_ouvert", "alertes", "alerte_disque", "alerte_temperature", "alerte_ram", "alerte_sauvegarde",
                "maj_auto"):
        assert d[cle] is True, cle
    assert d["palette"] == "nuit" and d["palette"] in theme.PALETTES


def test_config_garde_les_cases(tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    config.ecrire({"relais": "http://x", "jeton": "j", "compact": True, "alertes": False, "maj_auto": "oui",
                   "palette": "sauge", "cle_inconnue": True})
    c = config.lire()
    assert c["compact"] is True and c["alertes"] is False
    assert c["maj_auto"] is True                      # mauvais type : le défaut reste
    assert c["palette"] == "sauge" and c["cle_inconnue"] is True


# ---------------------------------------------------------------------------------------------- palettes
def test_palettes_memes_cles_noms_uniques():
    assert theme.ORDRE_PALETTES == ["nuit", "brume", "lavande", "sauge", "ardoise"]   # choix de Louis 04/12
    noms = set()
    for cle in theme.ORDRE_PALETTES:
        for mode, base in (("sombre", theme.SOMBRE), ("clair", theme.CLAIR)):
            t = theme.theme_de(cle, mode)
            assert set(t) == set(base), (cle, mode)
            assert t["nom"] == mode and t["nom"] != ("clair" if mode == "sombre" else "sombre")
            noms.add(str(t["nom"]))
            for k in ("vert", "orange", "vert_texte", "orange_texte", "rouge", "gris", "violet_etat", "reseau"):
                assert t[k] == base[k], (cle, mode, k)   # les couleurs d'état gardent leur sens
    assert len(noms) == 2 * len(theme.PALETTES)


def test_nom_theme_cle_de_cache_unique():
    a, b = theme.theme_de("nuit", "sombre")["nom"], theme.theme_de("lavande", "sombre")["nom"]
    assert a == "sombre" and b == "sombre" and "sombre" == b
    assert a != b and (800, 600, a, 1.0) != (800, 600, b, 1.0)
    assert {"sombre": 1, "clair": 2}[b] == 1
    assert len({(1, a), (1, b), (1, theme.theme_de("lavande", "clair")["nom"])}) == 3


def _lin(c):
    c = c / 255
    return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4


def _lum(rgb):
    r, g, b = (_lin(x) for x in rgb)
    return .2126 * r + .7152 * g + .0722 * b


def _sur(q, fond):
    a = q.alphaF()
    return tuple(q.getRgb()[i] * a + fond[i] * (1 - a) for i in range(3))


def _ratio(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + .05) / (min(la, lb) + .05)


@pytest.mark.parametrize("cle", theme.ORDRE_PALETTES)
@pytest.mark.parametrize("mode", ["sombre", "clair"])
def test_contrastes(cle, mode):
    """WCAG ≥ 4,5 : textes sur les cartes de verre (posées sur le fond), titres sur le fond nu, texte blanc des
    boutons sur l'accent (le thème d'origine « Nuit » a 4,43 : gardé tel quel)."""
    t = theme.theme_de(cle, mode)
    fond = t["fond"].getRgb()[:3]
    verre = _sur(t["verre_haut"], fond)
    for k in ("texte", "discret", "tres_discret", "bleu", "vert_texte", "orange_texte", "rouge", "gris",
              "violet_etat", "reseau"):
        assert _ratio(_sur(t[k], verre), verre) >= 4.5, (cle, mode, k, "verre")
    for k in ("texte", "discret", "tres_discret", "bleu"):
        assert _ratio(_sur(t[k], fond), fond) >= 4.5, (cle, mode, k, "fond")
    if cle != "nuit":
        assert _ratio((255, 255, 255), t["bleu_vif"].getRgb()[:3]) >= 4.5
        assert _ratio((255, 255, 255), t["violet"].getRgb()[:3]) >= 4.5
        assert _ratio((255, 255, 255), t["degrade"].getRgb()[:3]) >= 4.1


# ---------------------------------------------------------------------------------------------- page
def test_page_parametres_sections_et_cases(fen):
    f = fen
    assert PAGES[-1][0] == "parametres" and "parametres" in f.nav.elements
    f.aller("parametres")
    assert attendre(lambda: f.pile.currentWidget() is f.pages["parametres"])
    pg = f.pages["parametres"]
    assert f.titre.text() == "Paramètres"
    from app.widgets import QLabel
    textes = " | ".join(l.text() for l in pg.findChildren(QLabel))
    for section in ("GÉNÉRAL · DÉMARRAGE", "ALERTES", "APPARENCE & THÈME", "MISE À JOUR", "FONCTIONS EN OPTION",
                    "ADMIN · SÉCURITÉ", "À PROPOS"):
        assert section in textes, section
    for cle in ("resume_matin", "raccourci", "compact"):
        assert not pg.lignes[cle].bascule.isChecked(), cle
    for cle in ("garder_ouvert", "alertes", "alerte_disque", "alerte_temperature", "alerte_ram", "alerte_sauvegarde",
                "maj_auto"):
        assert pg.lignes[cle].bascule.isChecked(), cle
    if os.name != "nt":                                   # Linux : raccourci et démarrage grisés
        assert not pg.lignes["raccourci"].bascule.isEnabled()
        assert "Windows seulement" in pg.lignes["raccourci"].detail.text()
        assert not pg.lignes["demarrage"].bascule.isEnabled()
    assert str(config.chemin()) in pg.dossier.text()
    # pas de débordement horizontal à 1000 × 700
    f.resize(1000, 700)
    attendre(lambda: False, 0.4)
    assert pg.contenu.width() <= pg.viewport().width() + 1


def test_synchro_page_et_menu_dans_les_deux_sens(fen):
    f = fen
    pg, zn = f.pages["parametres"], f.zone_notif
    # page -> config.json + menu
    pg.lignes["alertes"].bascule.click()
    assert f.conf["alertes"] is False and _conf_disque()["alertes"] is False
    assert not zn.cases["alertes"].isChecked()
    assert not pg.lignes["alerte_ram"].bascule.isEnabled()          # sous-alertes grisées
    # menu -> page + config.json
    zn.cases["alertes"].trigger()
    assert f.conf["alertes"] is True and pg.lignes["alertes"].bascule.isChecked()
    assert pg.lignes["alerte_ram"].bascule.isEnabled()
    zn.cases["resume_matin"].trigger()
    assert pg.lignes["resume_matin"].bascule.isChecked() and _conf_disque()["resume_matin"] is True
    pg.lignes["garder_ouvert"].bascule.click()
    assert not zn.cases["garder_ouvert"].isChecked() and not zn.garder_a_la_fermeture()
    pg.lignes["alerte_sauvegarde"].bascule.click()
    assert _conf_disque()["alerte_sauvegarde"] is False                # lue par zone_notif.Alertes (lot 1)
    # clic sur la ligne entière (pas seulement l'interrupteur)
    lg = pg.lignes["alerte_disque"]
    QTest.mouseClick(lg, Qt.MouseButton.LeftButton, pos=QPoint(40, lg.height() // 2))
    assert f.conf["alerte_disque"] is False


def test_palette_choisie_puis_soleil_lune(fen, app):
    f = fen
    pg = f.pages["parametres"]
    feuille = app.styleSheet()
    nom_avant = theme.courant()["nom"]
    pg.vignettes["lavande"].click()
    assert theme.palette_courante() == "lavande"
    assert theme.courant() is theme.theme_de("lavande", "sombre")
    assert theme.courant()["nom"] != nom_avant                         # caches de Verre / Fond invalidés
    assert _conf_disque()["palette"] == "lavande"
    assert pg.vignettes["lavande"].isChecked() and not pg.vignettes["nuit"].isChecked()
    assert app.styleSheet() is feuille or app.styleSheet() == feuille   # jamais de feuille de style par thème
    # le bouton soleil / lune garde son rôle : clair de la même palette, et la case « Thème sombre » suit
    f.nav.b_theme.click()
    assert theme.courant() is theme.theme_de("lavande", "clair") and f.conf["theme"] == "clair"
    assert not pg.lignes["sombre"].bascule.isChecked()
    pg.lignes["sombre"].bascule.click()
    assert theme.courant() is theme.theme_de("lavande", "sombre")
    # au redémarrage, la palette est reprise
    f2 = Fenetre(config.lire())
    try:
        assert theme.courant() is theme.theme_de("lavande", "sombre")
    finally:
        f2.minuteur.stop()
        f2.zone_notif.quitter_vraiment = True
        f2.close()


def test_vignettes_dessinees_sans_erreur(fen):
    pg = fen.pages["parametres"]
    for vg in pg.vignettes.values():
        img = vg.grab()
        assert not img.isNull() and img.width() >= vg.LARGEUR


# ---------------------------------------------------------------------------------------------- options
def test_mode_compact(fen):
    from app.parametres import regler
    f = fen
    opt = f.pages["parametres"].options
    regler(f, "compact", True)
    c = opt.compact
    assert c is not None and c.isVisible()
    flags = c.windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint and flags & Qt.WindowType.WindowStaysOnTopHint
    assert f.zone_notif.cases["compact"].isChecked() and f.pages["parametres"].lignes["compact"].bascule.isChecked()
    f.sonder()
    assert attendre(lambda: c.relais_txt.text() == "En direct")
    assert [nom.text() for _, nom in c.sites] == ["Devis", "Famille", "Orbit", "Cloud"]
    assert all(pa.ton == "ok" for pa, _ in c.sites)
    assert c.batterie.text().endswith("%")
    # déplacer à la souris : position retenue dans config.json
    depart = c.pos()
    QTest.mousePress(c, Qt.MouseButton.LeftButton, pos=QPoint(30, 20))
    QTest.mouseMove(c, QPoint(90, 60))
    QTest.mouseRelease(c, Qt.MouseButton.LeftButton, pos=QPoint(90, 60))
    assert c.pos() != depart
    assert _conf_disque()["compact_pos"] == f"{c.x()},{c.y()}"
    # double-clic : fenêtre principale
    f.hide()
    QTest.mouseDClick(c, Qt.MouseButton.LeftButton, pos=QPoint(30, 20))
    assert attendre(f.isVisible)
    # relais muet : relais « Hors ligne »
    c.echec("reseau", "x")
    assert c.relais_txt.text() == "Hors ligne" and all(pa.ton == "reseau" for pa, _ in c.sites)
    # menu de l'icône : décoché -> fenêtre compacte cachée
    f.zone_notif.cases["compact"].trigger()
    assert not c.isVisible() and f.conf["compact"] is False


def _etat_normalise():
    return client.normaliser(copy.deepcopy(faux_relais.etat_variante("ok")))


def _incidents():
    return {"jours": 1, "heure": "", "sites": [
        {"id": "devis", "nom": "Serveur de devis", "disponibilite": 99.72, "incidents": [
            {"debut": "2026-12-01T22:05", "fin": "2026-12-01T22:09", "duree_min": 4.0, "action": "relancé (1 fois)",
             "cause": "panne"},
            {"debut": "2026-11-29T13:44", "fin": "2026-11-29T15:54", "duree_min": 130.0, "action": "remis en marche",
             "cause": "arret_volontaire"}]},
        {"id": "orbit", "nom": "Orbit", "disponibilite": 100.0, "incidents": []},
        {"id": "cloud", "nom": "Cloud", "disponibilite": None, "incidents": []}]}


def test_resume_matin_texte():
    from app.resume import composer
    e = _etat_normalise()
    e["systeme"]["batterie"] = {"niveau": 87, "etat": "charge"}
    titre, txt = composer(e, _incidents(), datetime(2026, 12, 2, 7, 30))
    assert titre == "Résumé du matin"
    assert "Nuit : 1 arrêt relancé" in txt and "Serveur de devis à 22:05 (4 min)" in txt
    assert "13:44" not in txt                                       # pas de cette nuit
    assert "Disponibilité 24 h : 99,72 % au plus bas (Serveur de devis)" in txt
    assert "Batterie : 87 %, en charge." in txt
    _, calme = composer(e, _incidents(), datetime(2026, 12, 3, 7, 0))
    assert "Nuit calme" in calme
    _, sans = composer(e, None, datetime(2026, 12, 3, 7, 0))        # relais sans /v2/incidents
    assert "Sites en ligne" in sans and "Batterie" in sans


def test_resume_matin_une_fois_par_jour(fen):
    from app.parametres import regler
    f = fen
    r = f.pages["parametres"].options.resume
    heure = [datetime(2026, 12, 4, 4, 30)]
    r.horloge = lambda: heure[0]
    e = f.etat
    assert r.verifier(e) is False                       # option décochée par défaut
    regler(f, "resume_matin", True)
    assert r.verifier(e) is False                       # avant 5 h
    heure[0] = datetime(2026, 12, 4, 8, 0)
    r.dernier = None
    assert r.verifier(e) is True
    assert attendre(lambda: r.dernier is not None)
    assert r.dernier[0] == "Résumé du matin" and "Batterie" in r.dernier[1]
    assert _conf_disque()["resume_dernier"] == "2026-12-04"
    assert r.verifier(e) is False                       # une seule fois par jour
    heure[0] = datetime(2026, 12, 5, 6, 0)
    assert r.verifier(e) is True


def test_raccourci_hors_windows_et_bascule(fen):
    from app import raccourci
    f = fen
    rc = f.pages["parametres"].options.raccourci
    if os.name != "nt":
        assert not raccourci.disponible() and rc.activer() is False and not rc.actif
    assert rc.nativeEventFilter(b"xcb_generic_event_t", 0) == (False, 0)
    f.hide()
    assert raccourci.basculer_fenetre(f) == "montree" and f.isVisible()
    assert rc.declencher() is True and rc.declencher() is False      # anti-rebond : un appui = une bascule


def test_verification_maj_suit_la_case(fen):
    from app.parametres import regler
    f = fen
    assert f.maj_auto.permis is True
    regler(f, "maj_auto", False)
    assert f.maj_auto.permis is False and _conf_disque()["maj_auto"] is False
    assert f.zone_notif.cases.get("maj_auto") is None or not f.zone_notif.cases["maj_auto"].isChecked()
    assert not f.pages["parametres"].lignes["maj_auto"].bascule.isChecked()
