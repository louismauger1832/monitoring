"""J10 lot M (Louis : « la lueur est trop grosse il y a un peu de trop de latence la lueur est a 30hz je veux du 50
minimum, et pour le dodecaedre je le veux moins visible (gere l'opacité) et je veux qu'il pivote et bouge a droite a
gauche plus souvent. [Il] reste au meme endroit je veux que sa trajectoire u0 soit une courbe (parabole ou ligne
droite) et qu'en meme temps ca varie avec la souris ») : lueur 125 px, ressort plus vif, tic ≤ 20 ms ; dodécaèdre
opacité × 0,5, rotation qui change de sens, trajet forme3d.Trajet (droites / paraboles alternées) + décalage souris.
Hors écran, contre le faux relais."""
import json
import math
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QCursor, QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import config, forme3d, theme  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
from app.widgets import Fond, _Ressort1D  # noqa: E402


def attendre(cond, max_s=6.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.002)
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
    serveur = faux_relais.demarrer(port, "ok")
    yield port
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture
def fen(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    QCursor.setPos(QPoint(-500, -500))
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{relais}", jeton=faux_relais.JETON))
    f.resize(1280, 800)
    f.show()
    f.activateWindow()
    assert attendre(f.a_jour, 10)
    attendre(lambda: False, .8)
    yield f
    f.minuteur.stop()
    f.close()
    QCursor.setPos(QPoint(-500, -500))
    theme.choisir("sombre", theme.PALETTE_DEFAUT)


# ---------------------------------------------------------------------------------------------- lueur
def test_lueur_plus_petite_et_cadence_50hz(app):
    assert Fond.RAYON_LUEUR <= .62 * 210                       # −40 % au moins (lot H : 210 px)
    assert Fond.PERIODE_VIVE_MS <= 20 and Fond.PERIODE_VIVE_HAUTE_MS <= 20       # ≥ 50 i/s, même à 150 %
    w = Fond()
    w.resize(800, 600)
    assert w._periode(True) <= 20


def test_lueur_ressort_plus_vif(app):
    """Saut de 300 px du curseur : la lueur est à moins de 5 % (15 px) en moins de 120 ms (lot H : ~250 ms), sans
    dépasser de plus de 2 %."""
    def temps(raideur, amort):
        r = _Ressort1D(0.0, raideur, amort)
        r.cible = 300.0
        t, depasse = 0.0, 0.0
        while t < 1.0:
            r.pas(.005)
            t += .005
            depasse = max(depasse, r.valeur - 300.0)
            if abs(r.valeur - 300) < 15 and abs(r.vitesse) < 600:
                return t, depasse
        return t, depasse
    t_nouveau, dep = temps(*Fond.RESSORT_LUEUR)
    t_ancien, _ = temps(330.0, 30.0)
    assert t_nouveau < .12 and t_nouveau < .6 * t_ancien, (t_nouveau, t_ancien)
    assert dep < 6.0


def test_lueur_suit_la_souris_a_50hz(fen):
    """Curseur qui tourne 1,5 s, forme active : la lueur est reposée à au moins 48 i/s (offscreen, PC à 2 cœurs ; le
    banc ~/essais/monitoring_J10_lotM mesure sur 10 s) et le minuteur bat à ≤ 20 ms."""
    f = fen
    win = f.windowHandle()
    pos = QPoint(640, 400)
    QCursor.setPos(f.mapToGlobal(pos))
    QTest.mouseMove(win, pos)
    attendre(lambda: f._lueur_aff is not None, 2)
    st = f.stats_fond
    n0, t0 = st["lueurs"], time.perf_counter()
    i = 0
    intervalles = set()
    while time.perf_counter() - t0 < 1.5:
        a = i * .05
        i += 1
        p = QPoint(int(640 + 400 * math.cos(a)), int(400 + 250 * math.sin(a)))
        QCursor.setPos(f.mapToGlobal(p))
        QTest.mouseMove(win, p)
        intervalles.add(f._t_fond.interval())
        attendre(lambda: False, .012)
    hz = (st["lueurs"] - n0) / (time.perf_counter() - t0)
    assert hz >= 48, hz
    assert min(intervalles) <= 20


# ---------------------------------------------------------------------------------------------- dodécaèdre
def test_opacite_moitie(app):
    d1 = forme3d.Dodecaedre()
    t = theme.courant()
    ancien = forme3d.OPACITE
    try:
        forme3d.OPACITE = 1.0
        a = d1.image((.4, .7, .1), 200, t)
        forme3d.OPACITE = .5
        b = forme3d.Dodecaedre().image((.4, .7, .1), 200, t)
    finally:
        forme3d.OPACITE = ancien

    def somme_alpha(im):
        im = im.convertToFormat(QImage.Format.Format_ARGB32)
        return sum(im.pixelColor(x, y).alpha() for y in range(0, 200, 2) for x in range(0, 200, 2))
    r = somme_alpha(b) / somme_alpha(a)
    assert .4 < r < .6, r
    assert forme3d.OPACITE == .5


def test_rotation_plus_vive_qui_change_de_sens():
    for axe in (0, 1):
        v = [forme3d.vitesse_angulaire(k / 20.0, axe) for k in range(0, 20 * 60)]
        changements = sum(1 for a, b in zip(v, v[1:]) if a * b < 0)
        assert changements >= 8, (axe, changements)                       # ≥ 8 changements de sens par minute
        assert max(abs(x) for x in v) > 3 * 2 * math.pi / 48.0            # pointes > 3 × la vitesse du lot L
    assert forme3d.angles(0.0) == (0.0, 0.0, 0.0)                         # aucun saut au départ


def test_trajet_droites_et_paraboles_alternees():
    tr = forme3d.Trajet()
    vus = {}
    t = 0.0
    while t < 120:
        i, debut, fin, droit = tr.segment(t)
        vus[i] = (debut, fin, droit)
        t += .25
    assert len(vus) >= 15                                                 # nouvelle cible toutes les 4-7 s
    for i, (debut, fin, droit) in vus.items():
        assert forme3d.Trajet.DUREE[0] - 1e-9 <= fin - debut <= forme3d.Trajet.DUREE[1] + 1e-9
        assert droit == (i % 2 == 0)                                      # alternance droite / parabole
        (x0, y0), (x1, y1) = tr._point(i), tr._point(i + 1)
        assert (x0 - .5) * (x1 - .5) <= 0 or abs(x1 - x0) >= .22          # gauche ↔ droite
        xm, ym = tr.position((debut + fin) / 2)
        # écart du milieu à la corde : nul pour une droite, net pour une parabole
        long_ = math.hypot(x1 - x0, y1 - y0)
        ecart = abs((x1 - x0) * (y0 - ym) - (x0 - xm) * (y1 - y0)) / long_
        if droit:
            assert ecart < 1e-6
        else:
            assert ecart > .05 * long_, (i, ecart, long_)
    # continu (aucun saut) et dans le carré unité, reproductible
    pts = [tr.position(k / 100.0) for k in range(0, 6000)]
    assert all(0 <= x <= 1 and 0 <= y <= 1 for x, y in pts)
    assert max(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])) < .01
    assert forme3d.Trajet().position(37.3) == tr.position(37.3)
    assert tr.position(0.0) == forme3d.Trajet.DEPART


@pytest.mark.parametrize("taille", [(1280, 800), (1920, 1080), (900, 620)])
def test_forme_reste_dans_la_fenetre_et_parcourt_la_largeur(app, taille):
    w = Fond()
    w.resize(*taille)
    w.conf = {"fond_intensite": "vif"}
    W, H = taille
    r = w.devicePixelRatioF()
    xs = []
    for k in range(0, 1200):
        w.poser_temps_forme(k / 10.0)
        for ux, uy in ((1.0, 1.0), (-1.0, -1.0)):                         # décalage souris maximal
            w._fux.poser(ux)
            w._fuy.poser(uy)
            e = w._etat_forme()
            N = e[6]
            assert e[2] >= 0 and e[3] >= 0 and e[2] + N + e[4] <= W * r and e[3] + N + e[5] <= H * r, (k, e[:6])
        w._fux.poser(0.0)
        w._fuy.poser(0.0)
        xs.append(w._etat_forme()[2] / r + N / 2 / r)
    if W >= 1280:
        assert max(xs) - min(xs) >= .40 * W                               # bonne partie de la largeur


def test_decalage_souris_ajoute_au_trajet(app):
    w = Fond()
    w.resize(1600, 900)
    w.conf = {"fond_intensite": "normal"}
    for tau in (3.0, 11.0, 19.5):
        w.poser_temps_forme(tau)
        w._fux.poser(1.0)
        a = w._etat_forme()
        w._fux.poser(-1.0)
        b = w._etat_forme()
        assert abs(((a[2] + a[4]) - (b[2] + b[4])) - 2 * Fond.FORME_GLISSE) <= 2
    w._fux.poser(0.0)
    w.poser_temps_forme(2.0)
    x2 = w._etat_forme()[2]
    w.poser_temps_forme(5.0)
    assert abs(w._etat_forme()[2] - x2) > 100                             # la place bouge sans la souris


def test_forme_se_deplace_dans_la_vraie_fenetre(fen):
    f = fen
    assert attendre(lambda: f._forme_aff is not None, 2)
    x0 = f._forme_etat[2]
    assert attendre(lambda: abs(f._forme_etat[2] - x0) > 40, 6)          # elle quitte sa place (trajet)
    assert f._intervalle_forme() >= Fond.PERIODE_FORME_MS                 # budget gardé


def test_historique_du_trajet_borne():
    tr = forme3d.Trajet()
    p = tr.position(3000.0)                                               # ~550 segments
    assert len(tr._debuts) <= 2 * forme3d.Trajet.HISTORIQUE + 3 and len(tr._points) <= 2 * forme3d.Trajet.HISTORIQUE + 4
    assert p == forme3d.Trajet().position(3000.0)                         # même place qu'un trajet neuf (reproductible)
    assert tr.segment(3000.0) == forme3d.Trajet().segment(3000.0)


def test_trajet_plafonne_par_image(app):
    """Sur un PC lent (5 i/s), la place de base ne saute jamais de plus de FORME_SAUT_MAX px d'une image à l'autre."""
    w = Fond()
    w.resize(1920, 1080)
    cote = w._cote_forme()[1]
    avant = w._base_forme(w._tau_trajet, 1920.0, 1080.0, cote)
    sauts = []
    for _ in range(300):
        w._avancer_trajet(.2)
        p = w._base_forme(w._tau_trajet, 1920.0, 1080.0, cote)
        sauts.append(math.hypot(p[0] - avant[0], p[1] - avant[1]))
        avant = p
    assert max(sauts) <= Fond.FORME_SAUT_MAX + .01 and w._tau_trajet > 20


@pytest.mark.parametrize("echelle", ["1", "1.5"])
def test_deplacement_fluide_vraie_fenetre(echelle):
    """Corrections du relecteur : vraie fenêtre Full HD (sans écran), 8 s souris hors fenêtre PUIS 8 s souris qui
    tourne (tests_appli/mesure_deplacement_forme.py) : place — saut moyen ≤ 6 px logiques (souris immobile), maximal
    ≤ 10 px ; sommets (rotation + inclinaison) — saut moyen ≤ 8 px, maximal ≤ 12 px ; ≥ 8 changements de sens par
    minute en temps réel ; ≥ 12 segments en 120 s ; lueur ≥ 40 i/s à 100 %, ≥ 35 i/s à 150 % (anti-régression : PC
    serveur à 2 cœurs, fil principal saturé à 150 %)."""
    env = dict(os.environ, QT_SCALE_FACTOR=echelle, QT_QPA_PLATFORM="offscreen", PYTHONDONTWRITEBYTECODE="1")
    sortie = subprocess.run([sys.executable, str(ICI / "tests_appli" / "mesure_deplacement_forme.py"), "1920", "1080", "8"],
                            env=env, capture_output=True, text=True, timeout=180)
    ligne = [x for x in sortie.stdout.splitlines() if x.startswith("{")]
    assert ligne, sortie.stdout + sortie.stderr
    m = json.loads(ligne[-1])
    s_ = m["souris"]
    assert m["images"] >= 40 and s_["images"] >= 40, m
    assert m["saut_moyen"] <= 6.0 and m["saut_max"] <= 10.0 and s_["saut_max"] <= 10.0, m
    for ph in (m, s_):
        assert ph["sommet_moyen"] <= 8.0 and ph["sommet_max"] <= 12.0, m
        assert ph["changements_sens_min"] >= 8, m
    assert m["segments_120s"] >= 12, m
    # lueur : ≥ 48 i/s mesuré à part (test_lueur_suit_la_souris_a_50hz) ; ici, forme active et 16 s de mesure
    # chargées, seuils anti-régression : 40 à 100 %, 35 à 150 % (avant le lot M : 6-23 et 8-17 i/s)
    assert s_["lueur_hz"] >= (40 if echelle == "1" else 35), m


def test_rotation_plafonnee_par_image(app):
    """Cadence très basse (0,25 s par image) : aucun sommet ne bouge de plus de FORME_SAUT_SOMMET px d'une image
    rendue à l'autre ; le temps de rotation avance quand même (ralenti), et à pleine vitesse sur un pas court."""
    w = Fond()
    w.resize(1920, 1080)
    w.conf = {"fond_intensite": "normal"}
    t = theme.courant()
    w._poser_forme(w._etat_forme(), t)
    sauts = []
    for _ in range(80):
        avant = w._forme_etat
        w._tau_forme += .25
        w._avancer_rotation(.25)
        e = w._etat_forme()
        sauts.append(w.saut_sommets(avant, e))
        w._poser_forme(e, t, True)
    assert max(sauts) <= Fond.FORME_SAUT_SOMMET + .05, max(sauts)
    assert w._tau_rot > 3.0                                               # ralentie (≈ 0,33 rad/s au plus à 4 i/s), pas arrêtée
    t0 = w._tau_rot
    w._avancer_rotation(.01)                                              # pas court (PC rapide) : vitesse entière
    assert abs(w._tau_rot - t0 - .01) < 1e-9


def test_decalage_souris_plafonne_par_image(fen):
    """Cadence basse (0,2 s entre deux images) et curseur qui saute d'un coin à l'autre : le décalage vers la souris
    avance d'au plus FORME_SAUT_SOURIS px par image (trajet + souris ≤ ~10 px)."""
    f = fen
    f._t_fond.stop()
    f._fux.poser(-1.0)
    f._fuy.poser(-1.0)
    f._souris = (f.width() - 2.0, f.height() - 2.0)
    f._sortie = False
    g = Fond.FORME_GLISSE * f._intensite()
    avant = (f._fux.valeur, f._fuy.valeur)
    for _ in range(5):
        f._avancer_forme(.2, True)
        assert abs(f._fux.valeur - avant[0]) * g <= Fond.FORME_SAUT_SOURIS + 1e-6
        assert abs(f._fuy.valeur - avant[1]) * g <= Fond.FORME_SAUT_SOURIS + 1e-6
        avant = (f._fux.valeur, f._fuy.valeur)
    assert f._fux.valeur > -1.0                                           # il avance quand même vers le curseur
    assert Fond.FORME_SAUT_MAX + Fond.FORME_SAUT_SOURIS <= 10.0
    f._t_fond.start(f._periode())


# ---------------------------------------------------------------------------------------------- lot N
def test_case_lueur_souris(fen, tmp_path):
    """Lot N : case « Lueur de la souris » (Paramètres › Graphismes, cochée par défaut, clé lueur_souris). Décochée :
    la lueur s'efface tout de suite, ne revient pas quand la souris bouge, et le minuteur n'est plus rapide (≥ 40 ms ;
    la parallaxe et la forme continuent). Recochée : la lueur revient."""
    f = fen
    assert config.DEFAUTS["lueur_souris"] is True
    pg = f.pages["parametres"]
    lg = pg.lignes["lueur_souris"]
    assert lg.titre.text() == "Lueur de la souris" and lg.bascule.isChecked()
    win = f.windowHandle()

    def tourner_souris(s):
        t0, i = time.perf_counter(), 0
        intervalles = set()
        while time.perf_counter() - t0 < s:
            a = i * .05
            i += 1
            p = QPoint(int(640 + 400 * math.cos(a)), int(400 + 250 * math.sin(a)))
            QCursor.setPos(f.mapToGlobal(p))
            QTest.mouseMove(win, p)
            if f._t_fond.isActive():
                intervalles.add(f._t_fond.interval())
            attendre(lambda: False, .015)
        return intervalles
    tourner_souris(.6)
    assert f._lueur_aff is not None
    lg.bascule.click()
    assert f.conf["lueur_souris"] is False and f._lueur_aff is None
    disque = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert disque["lueur_souris"] is False
    n0 = f.stats_fond["lueurs"]
    intervalles = tourner_souris(1.2)
    assert f._lueur_aff is None and f.stats_fond["lueurs"] == n0
    assert intervalles and min(intervalles) >= 18 and Fond.PERIODE_PARALLAXE_MS >= 40
    assert f._periode_fond(True) == Fond.PERIODE_PARALLAXE_MS
    assert f._forme_aff is not None                                       # la forme continue
    lg.bascule.click()
    assert f.conf["lueur_souris"] is True
    tourner_souris(.6)
    assert f._lueur_aff is not None


def test_rotation_vitesses_v2():
    """Lot N : vitesses de rotation nominales de la v2 du lot M (moyenne ~0,43 rad/s, pointes ~1,1)."""
    moy = sum(abs(forme3d.vitesse_angulaire(k / 20.0, 1)) for k in range(2400)) / 2400
    pointe = max(abs(forme3d.vitesse_angulaire(k / 20.0, a)) for a in (0, 1) for k in range(2400))
    assert .35 <= moy <= .55 and 1.0 <= pointe <= 1.3, (moy, pointe)
