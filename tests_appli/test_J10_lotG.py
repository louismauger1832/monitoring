"""J10 (lot G, adapté au lot H : dérive ample, écart des tuiles mesuré en pixels, image entière si le PC
suit) : fond animé (widgets.Fond) : dérive des taches (Lissajous), parallaxe vers le curseur (QCursor),
mise à jour par tuiles, pauses (fenêtre inactive / cachée / réduite, ProfondeurVerre), cadence réduite si l'appli
est lente, réglages « Fond animé » / « Le fond suit la souris » (Paramètres › Apparence & thème). Hors écran, contre
le faux relais."""
import os
import socket
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtGui import QCursor, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import faux_relais  # noqa: E402
from app import config, theme, widgets  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
from app.widgets import Fond  # noqa: E402


def attendre(cond, max_s=6.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return cond()


def tourner(s):
    attendre(lambda: False, s)


@pytest.fixture(scope="module")
def app():
    return creer_application(["tests"])


@pytest.fixture(scope="module")
def relais():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    serveur = faux_relais.demarrer(port, "ok")
    yield port
    serveur.shutdown()
    serveur.server_close()


def _fenetre(relais, **reglages):
    reglages.setdefault("forme_3d", False)          # J10 lot L : forme 3D testée à part (test_J10_lotL.py)
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{relais}", jeton=faux_relais.JETON, **reglages))
    f.resize(1280, 800)
    f.show()
    f.activateWindow()
    assert attendre(f.a_jour, 10)
    tourner(0.8)
    return f


@pytest.fixture
def fen(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    QCursor.setPos(QPoint(-500, -500))             # curseur hors de la fenêtre : parallaxe au repos
    f = _fenetre(relais)
    yield f
    f.minuteur.stop()
    f.close()


def activer(f):
    """Hors écran, une fenêtre cachée puis remontrée ne redevient pas active toute seule (sous Windows, si)."""
    f.activateWindow()
    tourner(.1)
    if not f.isActiveWindow():
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            QApplication.setActiveWindow(f)


def image_cache(f):
    return f._cache.toImage().convertToFormat(QImage.Format.Format_RGB32)


# ---------------------------------------------------------------------------------------------- motif
def test_trajectoires_partent_de_la_place_d_origine(app):
    """J10 lot H : la dérive est désormais ample (voir test_J10_lotH) ; ce qui reste du lot G : aucun saut au départ,
    trajectoires continues. La borne d'écart « sans pixel » du lot G est remplacée par une mesure de pixels en 1/6
    (test_J10_lotH::test_ecart_mesure_des_tuiles_couvre_les_vrais_pixels)."""
    w = Fond()
    w.resize(1920, 1080)
    base = [(1920 * cx, 1080 * cy, rx, ry) for (cx, cy, rx, ry, _) in Fond.TACHES]
    assert w._params(0.0, 0.0, 0.0) == base               # tau = 0 : exactement le fond d'avant (aucun saut)
    pas = 0.0
    for i in range(int(60 * 12.5)):
        a, b = w._params(i / 12.5), w._params((i + 1) / 12.5)
        for (x0, y0, rx0, _), (x1, y1, rx1, _) in zip(a, b):
            pas = max(pas, abs(x1 - x0), abs(y1 - y0), abs(rx1 - rx0))
    assert pas < 8.0


# ---------------------------------------------------------------------------------------------- dérive active
def test_derive_active_par_tuiles(fen):
    f = fen
    assert f._t_fond.isActive() and f._cache_mode is True
    tau0 = f._tau
    zones = []
    orig = f.repaint

    def espion(*a):
        if a:
            zones.append(a[0])
        return orig(*a)
    f.repaint = espion
    tourner(2.0)
    f.repaint = orig
    assert f._tau - tau0 > .5                              # la dérive avance (ralentie au plus au quart sur PC lent)
    assert f.stats_fond["tuiles"] > 0
    # J10 lot H : soit l'image entière (PC rapide, mesuré), soit au plus TUILES_MAX tuiles de TUILE px par image
    for z in zones:
        if hasattr(z, "boundingRect") and z.boundingRect() != f.rect():
            aire = sum(r.width() * r.height() for r in z)
            assert aire <= Fond.TUILES_MAX * Fond.TUILE * Fond.TUILE + 2 * 426 * 426
    assert f._cout_plein is not None                       # le coût d'une image entière a été mesuré
    # tic du fond (dessin compris, temps réel : le PC serveur à 2 cœurs est partagé) au-delà de 33 ms : rare ; la
    # mesure qui compte est celle du banc (~/essais/monitoring_J10_lotH, gels de l'appli entière)
    assert f.stats_fond["sup_33ms"] <= max(2, f.stats_fond["tics"] // 4), f.stats_fond


def test_derive_coupee_fond_fixe_comme_avant(fen):
    f = fen
    f.conf["fond_anime"] = False
    f.conf["fond_souris"] = False
    f.regler_fond()
    assert not f._t_fond.isActive()
    f.repaint()
    assert f._cache_mode is False
    # même image qu'un fond dessiné par le code d'avant le J10 (taches fixes en pleine définition)
    ref = QPixmap(f._cache.size())
    ref.setDevicePixelRatio(f._cache.devicePixelRatio())
    p = QPainter(ref)
    f._dessiner_fond(p, theme.courant())
    p.end()
    assert image_cache(f) == ref.toImage().convertToFormat(QImage.Format.Format_RGB32)
    tau = f._tau
    tourner(0.6)
    assert f._tau == tau == 0.0
    # rallumé : reprend depuis la place d'origine
    f.conf["fond_anime"] = True
    f.regler_fond()
    assert f._t_fond.isActive()
    assert attendre(lambda: f._tau > 0.3, 3)


# ---------------------------------------------------------------------------------------------- pauses
def test_pause_fenetre_inactive_puis_reprise_sans_saut(fen):
    f = fen
    autre = QWidget()
    autre.resize(200, 200)
    autre.show()
    autre.activateWindow()
    assert attendre(lambda: not f.isActiveWindow(), 3)
    assert attendre(lambda: not f._t_fond.isActive(), 2)
    tau = f._tau
    tuiles = f.stats_fond["tuiles"]
    tourner(0.8)
    assert f._tau == tau and f.stats_fond["tuiles"] == tuiles    # pause totale
    activer(f)
    assert attendre(lambda: f.isActiveWindow(), 3)
    assert attendre(lambda: f._t_fond.isActive(), 2)
    tourner(0.5)
    assert 0 < f._tau - tau < 1.0                          # reprise là où elle était (pas de saut de 0,8 s)
    autre.close()


def test_pause_fenetre_cachee_ou_reduite(fen):
    f = fen
    f.hide()
    assert not f._t_fond.isActive()
    f.show()
    activer(f)
    assert attendre(lambda: f._t_fond.isActive(), 3)
    f.showMinimized()
    assert attendre(lambda: not f._t_fond.isActive(), 3)
    tau = f._tau
    tourner(.5)
    assert f._tau == tau
    f.showNormal()
    activer(f)
    assert attendre(lambda: f._t_fond.isActive(), 3)


def test_aucune_animation_du_fond_pendant_profondeur_verre(fen):
    f = fen
    vus = []
    orig = f._tic_fond

    def suivi():
        avant = (f._tau, f.stats_fond["tuiles"])
        orig()
        if f._transition_en_cours():
            vus.append((avant, (f._tau, f.stats_fond["tuiles"])))
    f._t_fond.timeout.disconnect()
    f._t_fond.timeout.connect(suivi)
    f._t_fond.setInterval(10)
    try:
        for cle in ("sites", "services", "ensemble"):
            f.nav.choisir(cle)
            assert f._transition_en_cours()
            assert attendre(lambda: not f._transition_en_cours(), 3)
    finally:
        f._t_fond.timeout.disconnect()
        f._t_fond.timeout.connect(f._tic_fond)
    assert vus, "aucun tic pendant les transitions : essai sans valeur"
    assert all(a == b for a, b in vus)                      # ni temps de dérive, ni tuile pendant le passage


# ---------------------------------------------------------------------------------------------- curseur
def test_parallaxe_suit_le_curseur_par_ressort(fen):
    f = fen
    QCursor.setPos(f.mapToGlobal(QPoint(f.width() - 5, f.height() // 2)))     # bord droit, milieu
    assert attendre(lambda: f._px > .8 * Fond.PARALLAXE and abs(f._py) < 2, 4)
    assert f._t_fond.interval() <= Fond.PERIODE_VIVE_MS or f._facteur > 1
    QCursor.setPos(QPoint(-500, -500))                      # curseur sorti : les taches reviennent
    assert attendre(lambda: abs(f._px) < .5, 4)
    assert attendre(lambda: f._t_fond.interval() >= Fond.PERIODE_LENTE_MS, 2)


def test_parallaxe_coupee_par_le_reglage(fen):
    f = fen
    f.conf["fond_souris"] = False
    f.regler_fond()
    QCursor.setPos(f.mapToGlobal(QPoint(f.width() - 5, 5)))
    tourner(1.0)
    assert f._px == 0.0 and f._py == 0.0
    assert f._t_fond.isActive()                             # la dérive continue
    QCursor.setPos(QPoint(-500, -500))


# ---------------------------------------------------------------------------------------------- lenteur
def test_appli_lente_cadence_reduite_puis_retablie(fen):
    f = fen
    for _ in range(4):
        f._adapter_cadence(True, False)
    assert f._facteur == 2 and f._t_fond.interval() == 2 * Fond.PERIODE_LENTE_MS
    for _ in range(8):
        f._adapter_cadence(True, False)
    assert f._facteur == 4 and f._t_fond.interval() == min(Fond.PERIODE_MAX_MS, 4 * Fond.PERIODE_LENTE_MS)
    for _ in range(170):
        f._adapter_cadence(False, False)
    assert f._facteur == 2


# ---------------------------------------------------------------------------------------------- réglages
def test_reglages_dans_parametres_coches_par_defaut(fen, tmp_path):
    f = fen
    assert config.DEFAUTS["fond_anime"] is True and config.DEFAUTS["fond_souris"] is True
    pg = f.pages["parametres"]
    for cle in ("fond_anime", "fond_souris"):
        assert pg.lignes[cle].bascule.isChecked(), cle
    pg.lignes["fond_anime"].bascule.click()
    pg.lignes["fond_souris"].bascule.click()
    assert attendre(lambda: not f._t_fond.isActive(), 2)
    import json
    disque = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert disque["fond_anime"] is False and disque["fond_souris"] is False
    assert config.lire()["fond_anime"] is False
    f.repaint()
    assert f._cache_mode is False                           # fond fixe
    pg.lignes["fond_anime"].bascule.click()
    assert attendre(lambda: f._t_fond.isActive(), 2)
    f.repaint()
    assert f._cache_mode is True


def test_fenetre_ouverte_avec_fond_coupe(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    f = _fenetre(relais, fond_anime=False, fond_souris=False)
    try:
        assert not f._t_fond.isActive() and f._cache_mode is False
        f.basculer_theme()                                  # changement de thème : toujours fixe
        f.repaint()
        assert f._cache_mode is False and not f._t_fond.isActive()
    finally:
        f.minuteur.stop()
        f.close()
        theme.choisir("sombre", theme.PALETTE_DEFAUT)


def test_theme_change_fond_refait_et_tuiles_a_jour(fen):
    f = fen
    cle = f._cache_cle
    f.pages["parametres"].choisir_palette("sauge")
    f.repaint()
    assert f._cache_cle != cle and f._cache_mode is True
    assert max(f._ecarts_tuiles()) == 0.0                   # toutes les tuiles repartent ensemble (fond refait)
    f.pages["parametres"].choisir_palette("nuit")
