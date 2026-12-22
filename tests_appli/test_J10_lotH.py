"""J10 (lot H, retour de Louis sur la v0.9 : « on voit la lueur de la souris clignoter et il n'y a pas de fond d'écran
animé ») : lueur composée dans le même dessin que le fond (état affiché unique, posé au tic du fond), jamais éteinte
par intermittence ; dérive ample et visible (part de la fenêtre, respiration, teinte) ; mode image entière / tuiles
choisi par la mesure ; réglage « Intensité du mouvement » (Doux / Normal / Vif). Hors écran, contre le faux relais."""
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

from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtGui import QCursor, QImage, QPainter, QRegion  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import anim, config, theme  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
from app.widgets import Fond, Segments  # noqa: E402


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
    reglages.setdefault("forme_3d", False)          # J10 lot L : forme 3D testée à part (test_J10_lotL.py)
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


def rgb32(im):
    return im.convertToFormat(QImage.Format.Format_RGB32)


def lum(im, x, y, r=4):
    t = n = 0
    for yy in range(y - r, y + r + 1):
        for xx in range(x - r, x + r + 1):
            c = im.pixelColor(xx, yy)
            t += c.red() + c.green() + c.blue()
            n += 3
    return t / n


def sans_lueur(f, zone):
    sauve = f._lueur_aff
    f._lueur_aff = None
    try:
        return rgb32(f.grab(zone).toImage())
    finally:
        f._lueur_aff = sauve


def bouger(f, x, y):
    QCursor.setPos(f.mapToGlobal(QPoint(x, y)))
    QTest.mouseMove(f.windowHandle(), QPoint(x, y))


# ---------------------------------------------------------------------------------------------- 1. lueur
def test_lueur_30_images_jamais_eteinte_ni_decoupee(fen):
    """30 images successives (~25 i/s) pendant un mouvement au-dessus des cartes (leur reflet se redessine à 60 i/s)
    puis un changement de page au milieu : la luminosité sous le curseur ne retombe jamais au niveau « sans lueur »,
    et ce qui est affiché est exactement un rendu complet de l'état courant (aucun morceau de lueur ailleurs)."""
    f = fen
    pts = [(380 + i * 26, 240 + i * 11) for i in range(15)] + [(760 - i * 24, 405 - i * 7) for i in range(15)]
    for x, y in pts[:3]:
        bouger(f, x, y)
        tourner(.04)
    bouger(f, *pts[0])
    assert attendre(lambda: f._lueur_aff is not None and f._lueur_aff[2] > .97, 3)     # lueur allumée
    vus = []
    for n, (x, y) in enumerate(pts):
        if n == 15:
            f.nav.choisir("sites")
            assert f._transition_en_cours()
        bouger(f, x, y)
        tourner(.04)
        aff = rgb32(anim.image_affichee(f).toImage())
        assert f._lueur_aff is not None and f._lueur_aff[2] > .9, (n, f._lueur_aff)     # jamais coupée
        if f._transition_en_cours():
            # calque du changement de page : son fond (pris au début du passage) contient la lueur, figée
            pv = f.pile._profondeur
            o = f.pile.mapTo(f, QPoint(0, 0))
            lx, ly = round(f._lueur_aff[0]) - o.x(), round(f._lueur_aff[1]) - o.y()
            if pv.fond is not None and 5 < lx < pv.fond.width() - 5 and 5 < ly < pv.fond.height() - 5:
                fi = rgb32(pv.fond.toImage())
                cache = rgb32(f._cache.toImage())
                gain = lum(fi, lx, ly) - lum(cache, lx + o.x(), ly + o.y())
                assert gain > 5, (n, gain)
            vus.append(("transition", n))
            continue
        z = QRect(x - 40, y - 40, 81, 81)
        gain = lum(aff, x, y) - lum(sans_lueur(f, z), 40, 40)
        assert gain > 5, (n, gain)                      # niveau « sans lueur » : gain ~0
        vus.append(("ok", n))
    assert len(vus) == 30 and sum(1 for v in vus if v[0] == "ok") >= 24


def test_aucune_couture_de_lueur_sous_les_redessins_partiels(fen):
    """Le déclencheur du clignotement v0.9 reproduit sans autre animation : cartes sans survol, mais une zone de 380 px
    autour du curseur redessinée à 60 i/s (comme le reflet d'une carte), pendant 30 images de mouvement. À chaque image,
    l'affiché est identique (zones lisses) à un rendu complet de l'état courant : aucun morceau de lueur décalé."""
    from PySide6.QtCore import QTimer
    from app.widgets import Verre
    f = fen
    for v in f.findChildren(Verre):
        v.avec_survol = False
        v.setMouseTracking(False)
    cartes = [v for v in f.pages["ensemble"].findChildren(Verre) if v.isVisible()]
    assert cartes
    reflet = QTimer()
    reflet.setInterval(16)

    def redessin_partiel():
        o = f.mapFromGlobal(QCursor.pos())
        for v in cartes:
            p = v.mapFrom(f, o)
            v.update(QRect(p.x() - 190, p.y() - 190, 380, 380))
    reflet.timeout.connect(redessin_partiel)
    reflet.start()
    try:
        pts = [(380 + i * 26, 240 + i * 11) for i in range(30)]
        bouger(f, *pts[0])
        assert attendre(lambda: f._lueur_aff is not None and f._lueur_aff[2] > .97, 3)

        def ec(a, b):
            return max(abs(a.red() - b.red()), abs(a.green() - b.green()), abs(a.blue() - b.blue()))
        for n, (x, y) in enumerate(pts):
            bouger(f, x, y)
            tourner(.04)
            aff = rgb32(anim.image_affichee(f).toImage())
            zc = QRect(x - 220, y - 220, 440, 440).intersected(f.rect())
            plein = rgb32(f.grab(zc).toImage())
            diff = total = 0
            for yy in range(3, zc.height() - 3, 4):
                for xx in range(3, zc.width() - 3, 4):
                    b = plein.pixelColor(xx, yy)
                    voisins = ((-3, 0), (3, 0), (0, -3), (0, 3))
                    if any(ec(b, plein.pixelColor(xx + dx, yy + dy)) > 4 for dx, dy in voisins):
                        continue                         # bords, textes, icônes (pastilles qui respirent) : ignorés
                    total += 1
                    diff += ec(aff.pixelColor(zc.x() + xx, zc.y() + yy), b) > 3
            assert total > 1000 and diff / total < .003, (n, diff, total)
    finally:
        reflet.stop()


def test_lueur_posee_seulement_au_tic_du_fond(fen):
    """Le dessin ne lit que l'état affiché : un redessin partiel (reflet d'une carte, tuile) ne déplace pas la lueur ;
    aucun ressort de la lueur n'est abonné à l'Horloge à 60 i/s."""
    f = fen
    for x in range(300, 700, 25):
        bouger(f, x, 420)
        tourner(.016)
    assert attendre(lambda: f._lueur_aff is not None and not f._lueur_a_bouger(), 3)
    pose = f._lueur_aff
    f._lx.valeur += 80                                   # état simulé changé SANS tic : rien ne doit bouger
    f._t_fond.stop()
    dessinees = []
    orig = f._dessiner_lueur

    def espion(p, t, zone):
        dessinees.append((f._lueur_aff, QRect(zone)))
        return orig(p, t, zone)
    f._dessiner_lueur = espion
    try:
        f.repaint(QRect(500, 300, 300, 240))             # dessins partiels quelconques (reflet, tuile…)
        f.repaint(QRect(660, 380, 40, 40))
    finally:
        f._dessiner_lueur = orig
    assert len(dessinees) == 2 and all(d[0] == pose for d in dessinees)     # toujours la lueur POSÉE
    assert not any(getattr(fn, "__self__", None) is f for fn in anim.Horloge.get()._abonnes)
    f._lx.valeur -= 80
    f._t_fond.start(f._periode(True))


def test_lueur_figee_pendant_le_changement_de_page_puis_suit(fen):
    """Plus de coupure nette pendant ProfondeurVerre (v0.9 : lueur éteinte puis rallumée à chaque changement de page =
    clignotement) : elle reste posée, puis rejoint le curseur après le passage."""
    f = fen
    for x in range(300, 640, 20):
        bouger(f, x, 400)
        tourner(.016)
    assert attendre(lambda: f._lueur_aff is not None and not f._lueur_a_bouger(), 3)
    pose = f._lueur_aff
    f.nav.choisir("services")
    assert f._transition_en_cours()
    bouger(f, 900, 500)
    while f._transition_en_cours():
        assert f._lueur_aff == pose and f._li.cible == 1.0
        tourner(.01)
    assert attendre(lambda: abs(f._lueur_aff[0] - 900) < 2 and abs(f._lueur_aff[1] - 500) < 2, 3)


def test_lueur_s_eteint_en_fondu_hors_fenetre_puis_rien_ne_tourne(fen):
    f = fen
    f.conf["fond_anime"] = False
    f.conf["fond_souris"] = False
    f.regler_fond()
    for x in range(300, 700, 25):
        bouger(f, x, 420)
        tourner(.016)
    assert attendre(lambda: f._lueur_aff is not None, 2)
    intensites = []
    QCursor.setPos(QPoint(-500, -500))
    f._souris_sortie()
    assert attendre(lambda: (intensites.append(f._lueur_aff[2] if f._lueur_aff else 0.0) or f._lueur_aff is None), 3)
    assert len(set(intensites)) > 3                      # fondu sur plusieurs images, pas une coupure nette
    assert attendre(lambda: not f._t_fond.isActive(), 2)    # fond fixe, lueur éteinte : plus aucun tic


# ---------------------------------------------------------------------------------------------- 2. dérive visible
def test_derive_ample_cycles_15_30_s_respiration_et_teinte(app):
    w = Fond()
    w.resize(1920, 1080)
    w.conf = {"fond_intensite": "normal"}
    base = [(1920 * cx, 1080 * cy, rx, ry) for (cx, cy, rx, ry, _) in Fond.TACHES]
    assert w._params(0.0, 0.0, 0.0) == base              # tau = 0 : exactement le fond d'avant (aucun saut)
    t = theme.courant()
    assert [c.rgba() for c in w._couleurs(t, 0.0)] == [t[c].rgba() for (_, _, _, _, c) in Fond.TACHES]
    for (ax, ay, tx, ty, _, resp, tr, _) in Fond.DERIVE:
        assert 15 <= tx <= 30 and 15 <= ty <= 30 and 15 <= tr <= 30          # cycles de 15 à 30 s
        assert .08 <= resp <= .12                                             # respiration ± 8-12 %
    ext = [[1e9, -1e9, 1e9, -1e9, 1e9, -1e9] for _ in base]
    pas = 0.0
    for i in range(int(120 * 12.5)):
        a, b = w._params(i / 12.5), w._params((i + 1) / 12.5)
        for k, ((x, y, rx, _), (x1, y1, _, _)) in enumerate(zip(a, b)):
            e = ext[k]
            e[0], e[1], e[2], e[3] = min(e[0], x), max(e[1], x), min(e[2], y), max(e[3], y)
            e[4], e[5] = min(e[4], rx), max(e[5], rx)
            pas = max(pas, math.hypot(x1 - x, y1 - y))
    for k, e in enumerate(ext):
        assert .15 * 1920 <= e[1] - e[0] <= .30 * 1920, (k, e[1] - e[0])      # aller-retour 15-30 % de la largeur
        assert .15 * 1080 <= e[3] - e[2] <= .32 * 1080, (k, e[3] - e[2])
        assert .14 <= (e[5] - e[4]) / base[k][2] <= .26                       # taille ± 7-13 %
    assert pas < 8.0                                      # à 12,5 i/s, jamais plus de 8 px d'une image à l'autre
    # teinte : chaque tache glisse vers la couleur voisine de la palette (opacité gardée)
    c0, c1 = w._couleurs(t, 0.0), w._couleurs(t, 22.0)
    for a, b in zip(c0, c1):
        assert a.rgb() != b.rgb() and abs(a.alphaF() - b.alphaF()) < .01
    # intensités : Doux < Normal < Vif
    amp = {}
    for nom in ("doux", "normal", "vif"):
        w.conf = {"fond_intensite": nom}
        amp[nom] = max(abs(p[0] - b[0]) for tau in range(0, 60) for p, b in zip(w._params(float(tau)), base))
    assert amp["doux"] < amp["normal"] < amp["vif"]
    w.conf = {"fond_intensite": "n'importe quoi"}
    assert w._intensite() == 1.0


def test_derive_bien_visible_en_pixels(app):
    """Entre deux instants espacés d'un quart de cycle, le fond change nettement (lot G : ≤ 5 niveaux en moyenne)."""
    w = Fond()
    w.resize(960, 540)
    w.conf = {}
    w._grille()
    t = theme.courant()
    a = w._rendre_bas(t, (w._params(0.0, 0, 0), w._couleurs(t, 0.0))).copy()
    b = w._rendre_bas(t, (w._params(Fond.CYCLE / 4, 0, 0), w._couleurs(t, Fond.CYCLE / 4))).copy()
    tot = n = 0
    for y in range(0, a.height(), 2):
        for x in range(0, a.width(), 2):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            tot += max(abs(ca.red() - cb.red()), abs(ca.green() - cb.green()), abs(ca.blue() - cb.blue()))
            n += 1
    assert tot / n > 8, tot / n


def test_ecart_mesure_des_tuiles_couvre_les_vrais_pixels(app):
    """L'écart d'une tuile (différence en 1/6, moyennée par blocs de 60 px, × MARGE_BLOC) majore l'écart réel en
    pleine définition, à 2 niveaux près (invisible, sous SEUIL_NIVEAUX) : une tuile n'est jamais laissée plus loin
    que ce que dit la mesure."""
    w = Fond()
    w.resize(1280, 720)
    w.conf = {"fond_intensite": "vif"}
    w._grille()
    try:
        for cle, mode in (("nuit", "sombre"), ("nuit", "clair"), ("lavande", "sombre")):
            theme.choisir(mode, cle if cle in theme.PALETTES else theme.PALETTE_DEFAUT)
            t = theme.courant()
            for tau in (3.0, 11.0):
                ea = (w._params(tau, 0, 0), w._couleurs(t, tau))
                eb = (w._params(tau + .6, 0, 0), w._couleurs(t, tau + .6))
                w._bas = None
                w._bas_aff = w._rendre_bas(t, ea).copy()
                w._rendre_bas(t, eb)
                ecarts = w._ecarts_tuiles()
                ims = []
                for etat in (ea, eb):
                    im = QImage(1280, 720, QImage.Format.Format_RGB32)
                    p = QPainter(im)
                    w._dessiner_taches(p, t, w.rect(), *etat)
                    p.end()
                    ims.append(im)
                for i, r in enumerate(w._tuiles):
                    reel = 0
                    for y in range(r.top(), min(720, r.bottom() + 1), 6):
                        for x in range(r.left(), min(1280, r.right() + 1), 6):
                            ca, cb = ims[0].pixelColor(x, y), ims[1].pixelColor(x, y)
                            reel = max(reel, abs(ca.red() - cb.red()), abs(ca.green() - cb.green()),
                                       abs(ca.blue() - cb.blue()))
                    assert reel <= ecarts[i] + 2, (cle, mode, tau, i, reel, ecarts[i])
    finally:
        theme.choisir("sombre", theme.PALETTE_DEFAUT)


# ---------------------------------------------------------------------------------------------- 3. modes de rendu
def _espion_repaint(f):
    zones = []
    orig = f.repaint

    def espion(*a):
        zones.append(QRegion(a[0]) if a else QRegion(f.rect()))
        return orig(*a)
    f.repaint = espion
    return zones, orig


def test_mode_image_entiere_quand_le_pc_suit(fen, monkeypatch):
    f = fen
    monkeypatch.setattr(Fond, "PLEIN_MAX_MS", 1000.0)
    f._cout_plein = None
    f.conf["fond_intensite"] = "vif"
    zones, orig = _espion_repaint(f)
    tourner(2.0)
    f.repaint = orig
    assert f.stats_fond.get("pleins", 0) >= 3
    pleines = [z for z in zones if z.boundingRect() == f.rect()]
    assert pleines                                       # tout le fond avance d'un coup : aucune couture
    assert f._vitesse_derive == 1.0


def test_mode_tuiles_budget_et_ralentissement(fen, monkeypatch):
    f = fen
    monkeypatch.setattr(Fond, "PLEIN_MAX_MS", 0.0)
    monkeypatch.setattr(Fond, "BUDGET_MS_S", 1.0)         # PC « très lent » : 1 tuile par image au plus
    f._cout_plein = 99.0
    f._sonde_plein = time.perf_counter()
    f.conf["fond_intensite"] = "vif"
    f.stats_fond["tuiles"] = 0
    zones, orig = _espion_repaint(f)
    tourner(3.0)
    f.repaint = orig
    T = Fond.TUILE
    tuiles = [z for z in zones if z.boundingRect() != f.rect()]
    assert tuiles and f.stats_fond["tuiles"] > 0
    for z in tuiles:                                     # une tuile par image (+ éventuellement la lueur)
        assert sum(r.width() * r.height() for r in z) <= T * T + 2 * 426 * 426
    assert f._vitesse_derive < 1.0                       # le dessin ne suit pas : la dérive ralentit


# ---------------------------------------------------------------------------------------------- 4. réglages
def test_reglage_intensite_dans_parametres(fen, tmp_path):
    f = fen
    assert config.DEFAUTS["fond_intensite"] == "normal"
    pg = f.pages["parametres"]
    s = pg.intensite
    assert isinstance(s, Segments) and s.options == ["Doux", "Normal", "Vif"] and s.choix == 1
    cle = f._cache_cle
    s.choisir(2)
    assert f.conf["fond_intensite"] == "vif" and f._intensite() == Fond.INTENSITES["vif"]
    disque = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert disque["fond_intensite"] == "vif"
    f.repaint()
    assert f._cache_cle is not None and (f._cache_cle != cle or f._cache_mode)
    s.choisir(0)
    assert config.lire()["fond_intensite"] == "doux"
    (tmp_path / "config.json").write_text(json.dumps({"fond_intensite": "fou"}), encoding="utf-8")
    assert config.lire()["fond_intensite"] == "normal"


def test_reglages_lus_au_demarrage_et_reprise_apres_pause(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    (tmp_path / "config.json").write_text(json.dumps({"fond_anime": False, "fond_souris": True,
                                                      "fond_intensite": "doux"}), encoding="utf-8")
    conf = config.lire()
    assert conf["fond_anime"] is False and conf["fond_intensite"] == "doux"
    f = Fenetre(dict(conf, relais=f"http://127.0.0.1:{relais}", jeton=faux_relais.JETON))
    f.resize(1280, 800)
    f.show()
    f.activateWindow()
    try:
        assert attendre(f.a_jour, 10)
        tourner(.8)
        assert f._cache_mode is True and f._tau == 0.0      # parallaxe seule : fond vivant, dérive à l'arrêt
        assert f._intensite() == Fond.INTENSITES["doux"]
        f.conf["fond_anime"] = True
        f.regler_fond()
        assert attendre(lambda: f._tau > .2, 3)
        f.nav.choisir("services")                           # pause (changement de page) qui repart toute seule
        assert attendre(lambda: not f._transition_en_cours(), 3)
        tau = f._tau
        assert attendre(lambda: f._tau > tau + .3, 3)
    finally:
        f.minuteur.stop()
        f.close()
