"""3.1 : apparition sans grisaillement (bloc-notes du 31/12/2026) et démarrage avec Windows retiré une fois
(choix de Louis du 26/12/2026). Échouent avec la 3.0 bêta (pas d'app3/apparition.py, pas de retirer_herite)."""
import ast
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QWidget

from app3 import apparition, demarrage

APP3 = Path(__file__).resolve().parent.parent / "app3"


def _attendre(qapp, cond, maxi_s):
    t0 = time.monotonic()
    while not cond() and time.monotonic() - t0 < maxi_s:
        qapp.processEvents()
        time.sleep(0.005)
    return time.monotonic() - t0


# ---------------------------------------------------------------------------------------------------- apparition
def test_invisible_avant_le_premier_dessin_puis_fondu(qapp):
    f = QWidget()
    f.resize(800, 500)
    apparition.montrer(f)
    a = f._apparition
    assert f.windowOpacity() == pytest.approx(0.0) and not a.fait     # montrée, mais pas encore vue
    d = _attendre(qapp, lambda: a.fait, 1.4)
    assert a.fait and d < 1.4, "déclenché par le premier dessin, pas par le secours"
    _attendre(qapp, lambda: a.anim is not None and a.anim.state() == a.anim.State.Stopped, 1.0)
    assert f.windowOpacity() == pytest.approx(1.0)
    f.close()


def test_secours_si_aucun_dessin(qapp):
    f = QWidget()
    apparition.montrer(f)
    a = f._apparition
    f.removeEventFilter(a)                       # aucun Paint ne sera vu
    d = _attendre(qapp, lambda: a.fait, 2.5)
    assert a.fait and 1.4 <= d <= 2.2
    f.close()


def test_reduite_sans_secours(qapp):
    """Lancement avec Windows (--cache) : réduite, opacité 0 jusqu'au premier dessin, pas de secours qui la
    rendrait visible (grise) avant que Louis la rouvre."""
    f = QWidget()
    apparition.montrer(f, reduite=True)
    a = f._apparition
    f.removeEventFilter(a)
    _attendre(qapp, lambda: a.fait, 1.8)
    assert not a.fait and f.isMinimized()
    f.close()


def test_main_ne_montre_la_fenetre_que_par_apparition():
    """Un seul endroit montre la fenêtre principale : main() n'appelle ni show() ni showMinimized() lui-même."""
    arbre = ast.parse((APP3 / "fenetre.py").read_text(encoding="utf-8"))
    main = next(n for n in arbre.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    appels = [n.func.attr for n in ast.walk(main) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
    assert "montrer" in appels
    assert "show" not in appels and "showMinimized" not in appels


def test_reduite_puis_rouverte_ne_reste_pas_invisible(qapp):
    """Lancée réduite, sans aucun dessin : quand Louis la rouvre, le secours s'arme et elle devient visible en 2,2 s
    au plus. (offscreen ignore la réduction : l'événement WindowStateChange que Windows envoie est rejoué.)"""
    from PySide6.QtCore import QEvent
    f = QWidget()
    apparition.montrer(f, reduite=True)
    a = f._apparition
    assert not a.secours_arme
    f.showNormal()
    a.eventFilter(f, QEvent(QEvent.Type.WindowStateChange))   # vu par le filtre, comme sous Windows
    f.removeEventFilter(a)                                     # ensuite aucun Paint ne sera vu
    assert a.secours_arme
    d = _attendre(qapp, lambda: a.fait, 2.5)
    assert a.fait and d <= 2.2
    f.close()


# ---------------------------------------------------------------------------------------------------- démarrage
class FauxRegistre:
    def __init__(self, valeur=None):
        self.valeur = valeur

    def lire(self):
        return self.valeur

    def ecrire(self, valeur):
        self.valeur = valeur


def test_demarrage_herite_retire_une_seule_fois():
    reg = FauxRegistre('"C:\\x\\Monitoring.exe" --cache')            # posé par la 2.0
    conf = {}
    assert demarrage.retirer_herite(reg, conf, conf.update) is False
    assert reg.valeur is None and conf[demarrage.CLE_CHOIX] is True
    demarrage.regler(reg, True, exe="C:\\x\\Monitoring.exe")          # Louis coche la case de Réglages
    assert demarrage.retirer_herite(reg, conf, conf.update) is True   # son choix est respecté ensuite
    assert reg.valeur


def test_demarrage_registre_indisponible_rien_marque():
    conf = {}
    assert demarrage.retirer_herite(None, conf, conf.update) is None
    assert conf == {}


def test_demarrage_refus_du_registre_rien_marque():
    class Refus(FauxRegistre):
        def ecrire(self, valeur):
            raise OSError("refusé")
    reg = Refus("x")
    conf = {}
    assert demarrage.retirer_herite(reg, conf, conf.update) is None
    assert demarrage.CLE_CHOIX not in conf                            # réessayé au prochain lancement


def test_demarrage_config_non_ecrivable_ne_bloque_pas_le_lancement():
    def ecrire(**_k):
        raise OSError("lecture seule")
    reg = FauxRegistre("x")
    assert demarrage.retirer_herite(reg, {}, ecrire) is False
