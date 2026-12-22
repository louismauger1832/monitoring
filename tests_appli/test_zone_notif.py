"""J7 (03/12/2026) : alertes Windows et icône près de l'horloge (logique pure, sans écran)."""
import copy
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "faux_relais")]

import faux_relais  # noqa: E402
from app.zone_notif import Alertes  # noqa: E402


def _etat(variante="ok"):
    return copy.deepcopy(faux_relais.etat_variante(variante))


def test_alertes_sites_et_batterie():
    a = Alertes()
    e = _etat("ok")
    assert a.comparer(e) == []                      # premier état : rien à dire
    # un site qui tombe (variante « panne » du faux relais) : alerte « en panne », puis « de nouveau en ligne »
    panne = _etat("panne")
    tombes = [t for t, _, n in a.comparer(panne) if n == "panne"]
    assert tombes and all("en panne" in t for t in tombes)
    assert [t for t, _, n in a.comparer(panne) if n == "panne"] == []          # pas deux fois
    assert any("de nouveau en ligne" in t for t, _, _ in a.comparer(e))
    # batterie qui passe sous 15 % en décharge : une seule alerte
    e3 = copy.deepcopy(e)
    e3["systeme"]["batterie"] = {"niveau": 12, "etat": "decharge"}
    alertes = a.comparer(e3)
    assert any("Batterie" in t for t, _, _ in alertes)
    assert not any("Batterie" in t for t, _, _ in a.comparer(e3))   # pas deux fois
    e4 = copy.deepcopy(e)
    e4["systeme"]["batterie"] = {"niveau": 40, "etat": "charge"}
    a.comparer(e4)
    assert any("Batterie" in t for t, _, _ in a.comparer(e3))       # de nouveau après remontée


def test_alerte_relais_injoignable_une_fois():
    a = Alertes()
    assert a.echec(100.0) == []
    assert a.echec(120.0) == []
    assert [t for t, _, _ in a.echec(131.0)] == ["Relais injoignable"]
    assert a.echec(200.0) == []
    e = _etat("ok")
    assert [t for t, _, _ in a.comparer(e)] == ["Relais de nouveau joignable"]


def test_comparaison_des_versions():
    from app.mise_a_jour import version_plus_recente as plus
    assert plus("0.7 (J8)", "0.6 (J7)")
    assert plus("0.10", "0.9")
    assert not plus("0.6 (J7)", "0.6 (J7)")
    assert not plus("0.5", "0.6 (J7)")
    assert not plus("", "0.6")
    assert not plus("version abîmée", "0.6")
