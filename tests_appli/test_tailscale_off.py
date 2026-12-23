"""Icône « tailscale_off » du bandeau « Relais injoignable » (23/12/2026) : logo Tailscale barré.

3×3 points : le « T » (rangée du milieu + centre du bas) plein, les 5 autres pâles (≈ 30 %), barre en diagonale
détachée par un liseré transparent.

    cd ~/Projet/monitoring/working && QT_QPA_PLATFORM=offscreen venv/bin/python -m pytest -q tests_appli/test_tailscale_off.py
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QByteArray  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app import icones  # noqa: E402

APP = QApplication.instance() or QApplication([])
TAILLE = 96          # pixmap 96 px, ratio 1 : 1 unité de la grille 24 = 4 px


def alpha(img, x, y):
    """Opacité (0-255) au point (x, y) de la grille 24×24."""
    return img.pixelColor(round(x * TAILLE / 24), round(y * TAILLE / 24)).alpha()


def image():
    return icones.pixmap("tailscale_off", QColor("#ff3355"), TAILLE, 1.0).toImage()


def test_trace_present_et_svg_valide():
    assert "tailscale_off" in icones.TRACES and "tailscale_off" in icones.BARRES
    for barre in (True, False):
        code = icones.svg("tailscale_off", "#ff3355", barre=barre)
        assert "COULEUR" not in code and code.count("<circle") == 9
        assert QSvgRenderer(QByteArray(code.encode())).isValid()
    assert "<path" in icones.svg("tailscale_off", "#ff3355")              # aperçu : barre comprise, sans liseré
    assert "<path" not in icones.svg("tailscale_off", "#ff3355", barre=False)


def test_t_plein_et_autres_pales():
    img = image()
    for x, y in ((5, 12), (19, 12), (12, 19)):                           # T (hors centre, traversé par la barre)
        assert alpha(img, x, y) > 230, (x, y)
    for x, y in ((12, 5), (19, 5), (5, 19)):                             # pâles, loin de la barre
        assert 50 < alpha(img, x, y) < 110, (x, y)
    assert alpha(img, 11, 13.8) > 230                                      # point central, hors liseré : plein


def test_barre_detachee_par_un_lisere():
    # barre 1,5 (demi-largeur 0,75), liseré jusqu'à 1,15 de l'axe de la barre (y = x)
    img = image()
    assert alpha(img, 8.5, 8.5) > 230                                     # sur la barre
    assert alpha(img, 12, 12) > 230                                       # centre : la barre passe dessus
    # dans le point central, à ~0,95 de l'axe de la barre (entre 0,75 et 1,15) : liseré transparent
    assert alpha(img, 12.67, 11.33) < 60 and alpha(img, 11.33, 12.67) < 60


def test_point_central_visible_a_17px():
    """Rendu réel du bandeau (Icone 36 → icône 17 px, ratio 2) : au moins 50 % des pixels du point central situés
    hors de la barre sont nets (alpha > 128) ; le « T » reste lisible (relecteur, 23/12/2026)."""
    taille, ratio = 17, 2.0
    img = icones.pixmap("tailscale_off", QColor("#ff3355"), taille, ratio).toImage()
    k = img.width() / 24.0
    dedans = nets = 0
    for py in range(img.height()):
        for px in range(img.width()):
            x, y = (px + .5) / k, (py + .5) / k
            if (x - 12) ** 2 + (y - 12) ** 2 > 2.6 ** 2:
                continue                                                  # hors du point central
            if abs(x - y) / 2 ** .5 <= 0.75:
                continue                                                  # sous la barre
            dedans += 1
            nets += img.pixelColor(px, py).alpha() > 128
    assert dedans > 0 and nets / dedans >= 0.5, (nets, dedans)


def test_autres_icones_inchangees():
    assert "COULEUR" not in icones.svg("wifi_off", "#ffffff")
    assert icones.svg("oeil", "#ffffff").count("<circle") == 1
