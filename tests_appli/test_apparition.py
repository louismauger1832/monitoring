"""Apparition douce de la fenêtre (19/12/2026, note de Louis : « grisillement » au lancement)."""
import time

import pytest
from PySide6.QtWidgets import QApplication

from app.fenetre import ApparitionDouce, Fenetre, creer_application, preparer_apparition


@pytest.fixture(scope="module")
def app():
    return creer_application(["test"])


def _attendre(app, cond, maxi_s):
    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < maxi_s:
        app.processEvents()
        time.sleep(0.005)
    return time.monotonic() - t0


def test_apparait_apres_premier_dessin(app):
    f = Fenetre()
    f.resize(1000, 700)
    preparer_apparition(f)
    a = f._apparition
    f.show()
    d = _attendre(app, lambda: a.fait, 1.4)
    assert a.fait and d < 1.4, "déclenché par le premier dessin, pas par le secours"
    _attendre(app, lambda: a.anim is not None and a.anim.state() == a.anim.State.Stopped, 1.0)
    assert f.windowOpacity() == pytest.approx(1.0)
    # une seule fois : la fenêtre déjà montrée n'est pas remise à 0
    f.hide()
    preparer_apparition(f)
    assert f._apparition is a
    f.close()


def test_secours_sans_dessin(app):
    f = Fenetre()
    a = ApparitionDouce(f)
    f.removeEventFilter(a)                       # aucun Paint ne sera vu
    f.show()
    d = _attendre(app, lambda: a.fait, 2.5)
    assert a.fait and 1.4 <= d <= 2.2
    f.close()
