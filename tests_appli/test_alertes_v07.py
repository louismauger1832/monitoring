"""v0.7 lot 1 (03/12/2026) : alertes disque / température / RAM et sauvegardes (logique pure, sans écran)."""
import copy
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "faux_relais")]

import faux_relais  # noqa: E402
from app.zone_notif import Alertes, mesures_ressources  # noqa: E402


def _etat(disque=None, ram=None, temp=None):
    e = copy.deepcopy(faux_relais.etat_variante("ok"))
    sy = e["systeme"]
    if disque is not None:
        sy["disque_go"] = {"utilise": disque, "total": 100}
    if ram is not None:
        sy["ram_mo"] = {"utilise": ram * 10, "total": 1000}
    if temp is not None:
        sy["temperature_c"] = temp
    return e


def _titres(liste, mot):
    return [t for t, _, _ in liste if mot in t]


def test_mesures():
    m = mesures_ressources(_etat(disque=42, ram=50, temp=48.0))
    assert round(m["disque"]) == 42 and round(m["ram"]) == 50 and m["temperature"] == 48.0
    e = _etat()
    e["systeme"]["temperature_c"] = None
    e["systeme"]["disque_go"] = {"utilise": None, "total": None}
    m = mesures_ressources(e)
    assert m["temperature"] is None and m["disque"] is None


def test_disque_une_alerte_puis_hysteresis():
    a = Alertes()
    assert _titres(a.comparer(_etat(disque=50)), "Disque") == []
    assert _titres(a.comparer(_etat(disque=91)), "Disque") == ["Disque du serveur plein à 91 %"]
    assert _titres(a.comparer(_etat(disque=95)), "Disque") == []          # pas deux fois
    assert _titres(a.comparer(_etat(disque=88)), "Disque") == []          # sous 90 mais pas sous 85 : pas réarmé
    assert _titres(a.comparer(_etat(disque=92)), "Disque") == []
    a.comparer(_etat(disque=80))                                           # réarmé
    assert _titres(a.comparer(_etat(disque=90)), "Disque") == ["Disque du serveur plein à 90 %"]


def test_ram_et_temperature_plusieurs_mesures_de_suite():
    a = Alertes()
    assert _titres(a.comparer(_etat(ram=95)), "Mémoire") == []
    assert _titres(a.comparer(_etat(ram=95)), "Mémoire") == []
    assert _titres(a.comparer(_etat(ram=60)), "Mémoire") == []            # la suite est cassée
    for _ in range(2):
        assert _titres(a.comparer(_etat(ram=93)), "Mémoire") == []
    assert _titres(a.comparer(_etat(ram=93)), "Mémoire") == ["Mémoire du serveur à 93 %"]
    assert _titres(a.comparer(_etat(ram=99)), "Mémoire") == []
    # température : pic d'une mesure = rien ; 3 de suite = une alerte (niveau panne)
    a.comparer(_etat(temp=85.0))
    a.comparer(_etat(temp=60.0))
    a.comparer(_etat(temp=82.0))
    a.comparer(_etat(temp=83.0))
    t = [x for x in a.comparer(_etat(temp=84.0)) if "°C" in x[0]]
    assert t and t[0][0] == "Serveur à 84 °C" and t[0][2] == "panne"
    assert [x for x in a.comparer(_etat(temp=75.0)) if "°C" in x[0]] == []   # 75 > 72 : pas réarmé
    for v in (70.0, 81.0, 81.0):
        assert [x for x in a.comparer(_etat(temp=v)) if "°C" in x[0]] == []
    assert [x for x in a.comparer(_etat(temp=81.0)) if "°C" in x[0]]


def test_mesure_manquante_ne_rearme_pas():
    a = Alertes()
    a.comparer(_etat(disque=95))
    e = _etat()
    e["systeme"]["disque_go"] = {"utilise": None, "total": None}
    a.comparer(e)
    assert _titres(a.comparer(_etat(disque=95)), "Disque") == []


def test_reglage_coupe_les_alertes_ressources():
    conf = {"alertes_ressources": False}
    a = Alertes(conf)
    assert _titres(a.comparer(_etat(disque=95)), "Disque") == []
    conf["alertes_ressources"] = True                                      # recoché : pas d'alerte en rafale
    assert _titres(a.comparer(_etat(disque=96)), "Disque") == []
    # cases par ressource de la page Paramètres (lot 3) : disque décoché, mémoire toujours dite
    conf2 = {"alerte_disque": False}
    b = Alertes(conf2)
    for _ in range(3):
        sortie = b.comparer(_etat(disque=95, ram=95))
    assert _titres(sortie, "Disque") == [] and _titres(sortie, "Mémoire") == ["Mémoire du serveur à 95 %"]
    c = Alertes({"alerte_ram": False, "alerte_temperature": False})
    for _ in range(3):
        sortie = c.comparer(_etat(disque=95, ram=95, temp=90.0))
    assert [t for t, _, _ in sortie if "Disque" in t or "Mémoire" in t or "°C" in t] == []   # disque dit au 1er tour
    assert Alertes({"alerte_sauvegarde": False}).sauvegardes({"elements": [{"id": "x", "etat": "absente"}]}) == []


def test_sauvegardes():
    a = Alertes()
    ok = faux_relais.sauvegardes_v07()
    assert a.sauvegardes(ok) == []                                         # premier passage, tout va bien
    faux_relais.SAUVEGARDE_FAMILLE_VIEILLE = True
    try:
        vieille = faux_relais.sauvegardes_v07()
    finally:
        faux_relais.SAUVEGARDE_FAMILLE_VIEILLE = False
    al = a.sauvegardes(vieille)
    assert [t for t, _, _ in al] == ["Sauvegarde trop vieille : Site familial"] and "62 h" in al[0][1]
    assert a.sauvegardes(vieille) == []                                    # pas deux fois
    assert [t for t, _, _ in a.sauvegardes(ok)] == ["Sauvegarde de nouveau à jour : Site familial"]
    # « desactivee » (Nextcloud, voulu) ne déclenche jamais d'alerte
    assert not any("Nextcloud" in t for t, _, _ in a.sauvegardes(ok))
    b = Alertes({"alertes_sauvegardes": False})
    assert b.sauvegardes(vieille) == []
    assert b.sauvegardes({"elements": [{"id": "x", "nom": "X", "etat": "absente"}]}) == []
    c = Alertes()
    assert [t for t, _, _ in c.sauvegardes({"elements": [{"id": "x", "nom": "X", "etat": "absente"}]})] == \
        ["Aucune sauvegarde : X"]
    assert c.sauvegardes(None) == [] and c.sauvegardes({}) == []
