"""J10 (lot L, choix de Louis « pattern D mais uniquement dodécaèdre ») : dodécaèdre « cristal » dessiné DANS le fond
(app/forme3d.py + widgets.Fond), posé au tic du fond comme la lueur ; rotation lente continue, dérive, respiration,
suivi de la souris par ressort ; pauses identiques au fond ; case « Forme 3D (dodécaèdre) » dans Paramètres ; décochée
= fond exactement comme avant (comparé pixel à pixel au code archivé avant le lot L). Hors écran, contre le faux relais."""
import importlib.util
import json
import math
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

from PySide6.QtCore import QPoint, QRect, QTimer  # noqa: E402
from PySide6.QtGui import QCursor, QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import faux_relais  # noqa: E402
from app import anim, config, forme3d, theme  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
from app.widgets import Fond  # noqa: E402

ARCHIVE = ICI / "archive" / "avant_J10_20261206" / "lotL" / "widgets.py"


def attendre(cond, max_s=6.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.003)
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


def _fenetre(relais, taille=(1280, 800), **reglages):
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{relais}", jeton=faux_relais.JETON, **reglages))
    f.resize(*taille)
    f.show()
    f.activateWindow()
    assert attendre(f.a_jour, 10)
    tourner(0.8)
    return f


@pytest.fixture
def fen(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    QCursor.setPos(QPoint(-500, -500))
    f = _fenetre(relais)
    yield f
    f.minuteur.stop()
    f.close()
    QCursor.setPos(QPoint(-500, -500))
    theme.choisir("sombre", theme.PALETTE_DEFAUT)


def rgb32(im):
    return im.convertToFormat(QImage.Format.Format_RGB32)


def bouger(f, x, y):
    QCursor.setPos(f.mapToGlobal(QPoint(x, y)))
    QTest.mouseMove(f.windowHandle(), QPoint(x, y))


def activer(f):
    f.activateWindow()
    tourner(.1)
    if not f.isActiveWindow():
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            QApplication.setActiveWindow(f)


def centre_forme(f):
    """Centre (px logiques) de la forme posée."""
    _, _, xi, yi, fx, fy, N, _, _ = f._forme_etat
    r = f.devicePixelRatioF()
    return ((xi + fx + N / 2) / r, (yi + fy + N / 2) / r)


def pixels_visibles(img):
    im = img.convertToFormat(QImage.Format.Format_ARGB32)
    return sum(1 for y in range(0, im.height(), 3) for x in range(0, im.width(), 3) if im.pixelColor(x, y).alpha() > 8)


# ---------------------------------------------------------------------------------------------- 1. géométrie, dessin
def test_dodecaedre_seul_geometrie():
    assert len(forme3d.SOMMETS) == 20 and len(forme3d.FACES) == 12 and len(forme3d.ARETES) == 30
    assert all(len(f) == 5 for f, _ in forme3d.FACES)
    assert all(len(v) == 2 for v in forme3d._FACES_ARETE.values())       # chaque arête borde 2 faces
    for f, c in forme3d.FACES:                                            # normale vers l'extérieur
        m = [sum(forme3d.SOMMETS[i][k] for i in f) / 5 for k in range(3)]
        assert sum(m[k] * c[k] for k in range(3)) > .5


def test_toutes_palettes_sans_erreur(app):
    d = forme3d.Dodecaedre()
    vus = set()
    for cle in theme.ORDRE_PALETTES:
        for mode in ("sombre", "clair"):
            t = theme.theme_de(cle, mode)
            img = d.image((.4, .7, .1), 160, t, 1.0, (.25, .5))
            assert img.width() == 160 and pixels_visibles(img) > 400, (cle, mode)
            c = img.convertToFormat(QImage.Format.Format_ARGB32).pixelColor(80, 80)
            vus.add((c.red(), c.green(), c.blue()))
    assert len(vus) >= 6                                  # couleurs lues dans chaque palette (pas une seule teinte)


# ---------------------------------------------------------------------------------------------- 2. case du réglage
def _charger_fond_archive():
    """widgets.py d'avant le lot L (archive), chargé comme module du paquet app (imports relatifs)."""
    spec = importlib.util.spec_from_file_location("app._widgets_avant_lotL", str(ARCHIVE))
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "app"
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("anime", [False, True])
def test_case_decochee_fond_exactement_comme_avant(app, anime):
    """Forme décochée : le fond est pixel pour pixel celui du code d'avant le lot L (fond fixe ou animé figé à un
    instant) ; cochée : il diffère (la forme est là)."""
    avant = _charger_fond_archive()
    images = {}
    for nom, cls, forme in (("avant", avant.Fond, None), ("sans", Fond, False), ("avec", Fond, True)):
        w = cls()
        w.resize(1100, 640)
        w.conf = {"fond_anime": anime, "fond_souris": anime}
        if forme is not None:
            w.conf["forme_3d"] = forme
        if anime:
            w.poser_fond(7.0, 12.0, -5.0)
        images[nom] = rgb32(w.grab().toImage())
    assert images["sans"] == images["avant"]
    assert images["avec"] != images["avant"]


def test_case_dans_parametres_cochee_par_defaut(fen, tmp_path):
    f = fen
    assert config.DEFAUTS["forme_3d"] is True
    pg = f.pages["parametres"]
    assert pg.lignes["forme_3d"].titre.text() == "Forme 3D (dodécaèdre)"
    assert pg.lignes["forme_3d"].bascule.isChecked()
    assert attendre(lambda: f._forme_aff is not None, 2)
    pg.lignes["forme_3d"].bascule.click()
    assert f.conf["forme_3d"] is False and f._forme_aff is None
    disque = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert disque["forme_3d"] is False and config.lire()["forme_3d"] is False
    tourner(.4)
    assert f._forme_aff is None
    pg.lignes["forme_3d"].bascule.click()
    assert attendre(lambda: f._forme_aff is not None, 2)


def test_tout_decoche_plus_aucun_tic(fen):
    f = fen
    for cle in ("fond_anime", "fond_souris", "forme_3d"):
        f.conf[cle] = False
    f.regler_fond()
    assert attendre(lambda: not f._t_fond.isActive(), 2)
    assert f._forme_aff is None


# ---------------------------------------------------------------------------------------------- 3. mouvement
def test_dessinee_a_droite_taille_et_rotation_qui_avance(fen):
    f = fen
    assert attendre(lambda: f._forme_aff is not None, 2)
    cx, cy = centre_forme(f)
    # lot M : la forme part de la droite (forme3d.Trajet.DEPART) puis se déplace : à droite du milieu au début
    assert .55 * f.width() < cx < .90 * f.width() and .30 * f.height() < cy < .70 * f.height()
    N = f._forme_etat[6] / f.devicePixelRatioF()
    assert .35 * f.height() <= N <= .40 * f.height()
    a0, t0, tp0 = f._forme_etat[0], f._tau_forme, f._tau_pose
    img0 = f._forme_aff[0].copy()
    tourner(1.2)
    assert f._tau_forme - t0 > .6                        # le temps de la forme avance (fenêtre active)
    assert f._forme_etat[0] != a0 and f._forme_aff[0] != img0
    # lot M : rotation forme3d.angles (plus vive, change de sens), indépendante de anim.VITESSE
    attendu = forme3d.angles(f._tau_pose)[1] - forme3d.angles(tp0)[1]
    assert abs((f._forme_etat[0][1] - a0[1]) - attendu) < .02
    assert f._forme_aff is not None and pixels_visibles(f._forme_aff[0]) > 1000


def test_derive_et_respiration_bornees(app):
    """Lot M : la place de base suit forme3d.Trajet (détail dans test_J10_lotM) ; respiration inchangée."""
    w = Fond()
    w.resize(1600, 900)
    w.conf = {"fond_intensite": "normal"}
    xs, ys, resp = [], [], []
    for i in range(0, 900):
        w.poser_temps_forme(i / 10.0)
        e = w._etat_forme()
        xs.append(e[2])
        ys.append(e[3])
        resp.append(e[1])
    assert max(xs) - min(xs) >= .40 * 1600                    # gauche ↔ droite sur une bonne partie de la largeur
    assert min(xs) >= 0 and max(xs) + w._etat_forme()[6] <= 1600 and min(ys) >= 0 and max(ys) + w._etat_forme()[6] <= 900
    assert .95 < min(resp) < 1.0 < max(resp) < 1.05           # légère respiration
    w.poser_temps_forme(0.0)
    e0 = w._etat_forme()
    cote = round(900 * Fond.FORME_TAILLE)
    bx, by = w._base_forme(0.0, 1600.0, 900.0, cote)
    assert abs(e0[2] - (bx - e0[6] / 2)) <= 1 and bx > .7 * 1600   # départ à droite (place du lot L à ~1 % près)


def test_suit_la_souris_par_ressort(fen):
    f = fen
    assert attendre(lambda: f._forme_aff is not None, 2)
    w, h = f.width(), f.height()
    bouger(f, 40, 40)                                     # haut gauche
    assert attendre(lambda: f._fux.valeur < -.8 and f._fuy.valeur < -.6, 4)
    bouger(f, w - 10, h - 10)                             # bas droite
    vus = []
    assert attendre(lambda: (vus.append(f._fux.valeur) or f._fux.valeur > .1), 4)
    assert len(set(round(v, 3) for v in vus)) > 3         # rejoint progressivement (ressort), pas d'un saut
    # glisse de ~28 px vers le curseur, et s'incline (angles décalés)
    tau = f._tau_forme
    f._fux.poser(1.0)
    f._fuy.poser(0.0)
    e1 = f._etat_forme()
    f._fux.poser(-1.0)
    e2 = f._etat_forme()
    assert 2 * Fond.FORME_GLISSE - 4 <= (e1[2] + e1[4]) - (e2[2] + e2[4]) <= 2 * Fond.FORME_GLISSE + 4   # lot M : 2 × 60 px
    assert abs((e1[0][1] - e2[0][1]) - 2 * Fond.FORME_INCLINE[1]) < .01
    assert f._tau_forme == tau
    QCursor.setPos(QPoint(-500, -500))
    f._souris_sortie()
    assert attendre(lambda: abs(f._fux.valeur) < .05, 4)  # curseur sorti : revient au centre


def test_suivi_coupe_par_le_fond_suit_la_souris(fen):
    f = fen
    f.conf["fond_souris"] = False
    f.regler_fond()
    bouger(f, 30, 30)
    tourner(1.0)
    assert f._fux.valeur == 0.0 and f._fuy.valeur == 0.0
    t = f._tau_forme
    tourner(.4)
    assert f._tau_forme > t                              # elle tourne toujours


def test_intensite_du_mouvement(app):
    w = Fond()
    w.resize(1600, 900)
    amp = {}
    for nom in ("doux", "normal", "vif"):
        w.conf = {"fond_intensite": nom}
        w._fux.poser(1.0)
        a = w._etat_forme()[2]
        w._fux.poser(-1.0)
        b = w._etat_forme()[2]
        amp[nom] = a - b
    assert amp["doux"] < amp["normal"] < amp["vif"]


def test_ressort_au_rythme_de_vitesse(fen, monkeypatch):
    """Le suivi avance au rythme commun anim.VITESSE (lot J) : avec VITESSE = 2, 0,1 s vaut 0,2 s à VITESSE = 1."""
    f = fen
    f._t_fond.stop()
    vals = {}
    # lot M (réserve du relecteur) : pas courts, sous le plafond FORME_SAUT_SOURIS par image (sinon les deux sont
    # retenus à la même valeur et le test ne mesure plus VITESSE)
    for v, dt in ((1.0, .03), (2.0, .015)):
        monkeypatch.setattr(anim, "VITESSE", v)
        f._fux.poser(0.0)
        f._fuy.poser(0.0)
        f._souris = (f.width() - 2.0, f.height() * .5)
        f._sortie = False
        f._avancer_forme(dt, True)
        vals[v] = f._fux.valeur
    assert vals[1.0] > .005 and abs(vals[1.0] - vals[2.0]) < .002, vals
    assert vals[1.0] * Fond.FORME_GLISSE < Fond.FORME_SAUT_SOURIS          # bien sous le plafond
    f._t_fond.start(f._periode())


# ---------------------------------------------------------------------------------------------- 4. pauses, cadence
def test_pause_pendant_le_changement_de_page(fen):
    f = fen
    assert attendre(lambda: f._forme_aff is not None, 2)
    for cle in ("sites", "services", "ensemble"):
        f.nav.choisir(cle)
        assert f._transition_en_cours()
        etat, tau = f._forme_etat, f._tau_forme
        while f._transition_en_cours():
            assert f._forme_etat == etat and f._tau_forme == tau and f._forme_aff is not None   # figée, jamais ôtée
            tourner(.01)
    t = f._tau_forme
    assert attendre(lambda: f._tau_forme > t + .2, 2)    # repart après le passage


def test_pause_fondu_de_theme(fen, monkeypatch):
    f = fen
    tourner(.3)
    monkeypatch.setattr(f, "_voile_en_cours", lambda: True)
    etat, tau = f._forme_etat, f._tau_forme
    tourner(.6)
    assert f._forme_etat == etat and f._tau_forme == tau


def test_pause_fenetre_inactive_cachee_reduite(fen):
    f = fen
    autre = QWidget()
    autre.resize(200, 200)
    autre.show()
    autre.activateWindow()
    assert attendre(lambda: not f.isActiveWindow(), 3)
    assert attendre(lambda: not f._t_fond.isActive(), 2)
    tau, etat = f._tau_forme, f._forme_etat
    tourner(.6)
    assert f._tau_forme == tau and f._forme_etat == etat and f._forme_aff is not None    # figée, toujours là
    activer(f)
    assert attendre(lambda: f._t_fond.isActive(), 3)
    tourner(.5)
    assert 0 < f._tau_forme - tau < .9                   # reprise sans saut
    autre.close()
    f.showMinimized()
    assert attendre(lambda: not f._t_fond.isActive(), 3)
    tau = f._tau_forme
    tourner(.4)
    assert f._tau_forme == tau
    f.showNormal()
    activer(f)
    assert attendre(lambda: f._t_fond.isActive(), 3)


def test_cadence_25_15_10_et_budget(fen, monkeypatch):
    f = fen
    monkeypatch.setattr(f, "_cout_forme_rendu", .5)
    monkeypatch.setattr(f, "_cout_forme_dessin", .5)
    assert f._intervalle_forme() == Fond.PERIODE_FORME_MS == 20                # lot M : 50 i/s
    assert f._periode() == max(Fond.PERIODE_TIC_MIN_MS, 20 // 2)                # tic 2 × plus rapide (travaux alternés)
    monkeypatch.setattr(f, "devicePixelRatioF", lambda: 1.5)
    assert f._intervalle_forme() == Fond.PERIODE_FORME_HAUTE_MS                # 15 i/s au-delà de 125 %
    monkeypatch.setattr(f, "devicePixelRatioF", lambda: 1.25)
    assert f._intervalle_forme() == 20
    f._facteur = 2                                                              # appli lente
    assert f._intervalle_forme() == Fond.PERIODE_FORME_HAUTE_MS
    f._facteur = 4
    assert f._intervalle_forme() == Fond.PERIODE_FORME_MAX_MS
    f._facteur = 1
    monkeypatch.setattr(f, "_cout_forme_dessin", 20.0)                          # PC lent : budget par seconde
    assert f._intervalle_forme() == min(Fond.PERIODE_FORME_MAX_MS, int(1000 * 20.5 / Fond.BUDGET_FORME_MS_S))
    monkeypatch.setattr(f, "_cout_forme_dessin", 200.0)
    assert f._intervalle_forme() == Fond.PERIODE_FORME_MAX_MS                  # jamais moins de 10 i/s


# ---------------------------------------------------------------------------------------------- 5. aucun clignotement
def test_30_images_sans_clignotement_ni_morceau_decale(fen):
    """30 images (~25 i/s) pendant que la forme tourne et suit le curseur, avec une zone autour de la forme redessinée
    à 60 i/s (comme le reflet d'une carte) et un changement de page au milieu : à chaque image, ce qui est affiché
    est identique (zones lisses) à un rendu complet de l'état affiché ; la forme est présente à chaque image."""
    from app.widgets import Verre
    f = fen
    for v in f.findChildren(Verre):
        v.avec_survol = False
        v.setMouseTracking(False)
    assert attendre(lambda: f._forme_aff is not None, 2)
    zf = QRect(f._zone_forme)
    redessin = QTimer()
    redessin.setInterval(16)
    k = [0]

    def partiel():                                       # morceaux de la zone de la forme redessinés en décalé
        k[0] += 1
        x = zf.x() + (k[0] * 37) % max(1, zf.width() - 120)
        f.update(QRect(x, zf.y() + (k[0] * 23) % max(1, zf.height() - 120), 160, 160))
    redessin.timeout.connect(partiel)
    redessin.start()
    etats = set()
    try:
        def ec(a, b):
            return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue()))
        ok = 0
        for n in range(30):
            if n == 15:
                f.nav.choisir("sites")
            bouger(f, 300 + n * 25, 200 + n * 12)
            tourner(.04)
            assert f._forme_aff is not None                  # jamais ôtée
            if f._transition_en_cours():
                continue
            etats.add(f._forme_etat)
            aff = rgb32(anim.image_affichee(f).toImage())
            zc = f._zone_forme.adjusted(-30, -30, 30, 30).intersected(f.rect())
            plein = rgb32(f.grab(zc).toImage())
            diff = total = 0
            for yy in range(3, zc.height() - 3, 3):
                for xx in range(3, zc.width() - 3, 3):
                    b = plein.pixelColor(xx, yy)
                    if any(ec(b, plein.pixelColor(xx + dx, yy + dy)) > 4 for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2))):
                        continue                         # arêtes, textes, pastilles : ignorés
                    total += 1
                    diff += ec(aff.pixelColor(zc.x() + xx, zc.y() + yy), b) > 3
            assert total > 1500 and diff / total < .003, (n, diff, total)
            ok += 1
        assert ok >= 22
    finally:
        redessin.stop()
    assert len(etats) >= 8                               # la forme a réellement bougé pendant l'essai


def test_forme_posee_seulement_au_tic(fen):
    """Le dessin ne lit que l'état affiché : un redessin partiel ne change pas la forme ; aucun abonnement à l'Horloge."""
    f = fen
    assert attendre(lambda: f._forme_aff is not None, 2)
    f._t_fond.stop()
    pose = f._forme_aff
    f._tau_forme += 5.0                                  # état simulé changé SANS tic
    f.repaint(QRect(f._zone_forme.x() + 20, f._zone_forme.y() + 20, 120, 120))
    assert f._forme_aff is pose
    assert not any(getattr(fn, "__self__", None) is f for fn in anim.Horloge.get()._abonnes)
    f._tau_forme -= 5.0
    f._t_fond.start(f._periode())


def test_theme_change_forme_refaite(fen):
    f = fen
    assert attendre(lambda: f._forme_aff is not None, 2)
    for cle in theme.ORDRE_PALETTES:
        for mode in ("sombre", "clair"):
            theme.choisir(mode, cle)
            f.repaint()
            assert f._forme_etat[-1] == forme3d.cle_couleurs(theme.courant()), (cle, mode)
            assert pixels_visibles(f._forme_aff[0]) > 1000
    theme.choisir("sombre", theme.PALETTE_DEFAUT)
    f.repaint()


def test_aretes_discretes_en_theme_clair(app):
    """Correcteur J10 : en clair, la forme se voit à travers les cartes de verre : arêtes nettement moins opaques
    qu'en sombre (0,45 contre 1,0 ; avant 0,8)."""
    d = forme3d.Dodecaedre()
    clair = d._couleurs(theme.theme_de("lavande", "clair"))
    sombre = d._couleurs(theme.theme_de("nuit", "sombre"))
    # lot M : toute la forme × forme3d.OPACITE (0,5), en clair comme en sombre
    o = forme3d.OPACITE
    assert abs(clair[2]["arete"] - forme3d.ARETE_CLAIR * o) < 1e-9 and forme3d.ARETE_CLAIR <= .5
    assert abs(sombre[2]["arete"] - 1.0 * o) < 1e-9
