"""J22 lot A, point 3 (Louis, 01/01/2027) : « heures sur batterie par jour » montait à 30 h, et il veut des courbes
continues (« analogiques, réelles ») au lieu de barres.

Cause (vérifiée sur la vraie base le 01/01/2027, docstring de page_batterie.py) : le calcul restait ≤ 24 h ; c'est
l'axe, libre, qui montait à 30 h (20,1 h -> graduation ronde 30). Le relais n'y est pour rien.
Règles contrôlées (règles 6 et 7) :
  - un jour ne compte jamais plus que sa durée (24 h ; 23 / 25 h aux changements d'heure), même avec des points en
    double (deux demandes qui se chevauchent) ;
  - un jour sans relevé est un trou (None), un jour relevé sans décharge vaut 0 h ;
  - l'axe « par jour » est fixe de 0 à 24 h (jamais 30) ; aucune série en barres ; deux courbes (niveau réel sur
    30 jours, heures par jour) qui avancent ensemble.
Échoue sur l'ancien code (axe à 30 h, forme « barres », pas de jours à 0 ni de trous).
"""
import time
from datetime import datetime, timedelta

import pytest

import faux_j22a as F
from conftest import attendre
from app3 import page_batterie as pb
from app3.etat import Etat
from app3.ui import theme


def minuit(annee, mois, jour):
    return datetime(annee, mois, jour).timestamp()


def test_jour_plein_sur_batterie_24_h_jamais_plus_meme_en_double():
    j0 = minuit(2026, 12, 20)
    m = j0 + 3 * 86400 + 3600
    tranches = [j0 + 300 * k for k in range(288 * 2)]                  # 2 jours entiers sur batterie
    doubles = tranches + tranches[100:200]                             # chevauchement de deux demandes
    r = pb.heures_par_jour(set(doubles), set(doubles), j0, m)
    assert r[0][1] == 24.0 and r[1][1] == 24.0
    assert r[2][1] is None, "jour sans relevé : un trou, pas 0"
    assert all(h is None or h <= 24.0 for _t, h in r)


def test_jour_releve_sans_decharge_vaut_zero():
    j0 = minuit(2026, 12, 20)
    mesures = {j0 + 300 * k for k in range(288)}
    r = pb.heures_par_jour(set(), mesures, j0, j0 + 86400 + 60)
    assert r[0][1] == 0.0 and r[1][1] is None


def test_changement_d_heure_jour_de_25_h():
    """Fuseau du PC (Europe/Paris sur le serveur et les PC de Louis) : le 25/10/2026 dure 25 h."""
    j0 = minuit(2026, 10, 25)
    j1 = minuit(2026, 10, 26)
    if j1 - j0 != 25 * 3600:
        pytest.skip("fuseau sans changement d'heure ce jour-là")
    tranches = {j0 + 300 * k for k in range(int((j1 - j0) / 300))}
    r = pb.heures_par_jour(tranches, tranches, j0, j1 + 3600)
    assert r[0][1] == 25.0, "un jour de 25 h peut compter 25 h, jamais plus"


def test_stats_mois_par_jour_borne_et_continu():
    m = F.T0
    pas = 300
    de = m - 30 * 86400
    bat = list(zip(F.serie("batterie", de, m, pas)["t"], F.serie("batterie", de, m, pas)["v"]))
    conso = list(zip(F.serie("conso", de, m, pas)["t"], F.serie("conso", de, m, pas)["v"]))
    s = pb.stats_mois(bat + bat[:500], conso + conso[:500], [], [], m)
    jours = s["par_jour"]
    assert 30 <= len(jours) <= 31
    assert all(h is None or 0 <= h <= 24 for _t, h in jours)
    assert all(t <= m for t, _h in jours), "aucun point dans l'avenir"


@pytest.mark.parametrize("heure", [18, 6, 0])
def test_C3_toujours_sur_batterie_chaque_jour_24_h_sauf_aujourd_hui(heure):   # ancien code : 1er point à 6 h
    m = datetime(2026, 12, 31, heure, 0, 0).timestamp() + (0 if heure else 1)
    pas = 300
    debut = m - pb.STATS_DUREE_S
    ts = [debut + pas * k for k in range(int(pb.STATS_DUREE_S // pas) + 1) if debut + pas * k <= m]
    bat = [(t, 50.0) for t in ts]
    conso = [(t, 6.0) for t in ts]                                      # sur batterie tout le temps
    s = pb.stats_mois(bat, conso, [], [], m, pas=pas)
    jours = s["par_jour"]
    assert datetime.fromtimestamp(jours[0][0]).date() > datetime.fromtimestamp(debut).date() or \
        datetime.fromtimestamp(debut).hour == 0, "le premier point est un jour complet"
    for t, h in jours[:-1]:
        d = datetime.fromtimestamp(t).replace(hour=0, minute=0)
        duree = ((d + timedelta(days=1)).replace(hour=0, minute=0).timestamp() - d.timestamp()) / 3600
        assert h == pytest.approx(duree, abs=pas / 3600 + 1e-9), (datetime.fromtimestamp(t), h)
    assert s["jour_en_cours"] == jours[-1][0], "aujourd'hui marqué en cours"
    assert datetime.fromtimestamp(jours[-1][0]).date() == datetime.fromtimestamp(m).date()
    assert jours[-1][1] <= (m - datetime.fromtimestamp(m).replace(hour=0, minute=0, second=0).timestamp()) / 3600 + 0.1


@pytest.fixture(params=["pale", "vif"])
def stats(qapp, request):
    theme.appliquer(qapp, request.param)

    class Acces:
        def __init__(self):
            self.lus = []

        def lire(self, chemin, rappel, cle=None):
            self.lus.append(chemin)
            from urllib.parse import parse_qs, urlsplit
            q = {k: v[0] for k, v in parse_qs(urlsplit(chemin).query).items()}
            if chemin.startswith("/v3/evenements"):
                rappel(200, {"evenements": []}, None)
            else:
                d = F.serie(q["serie"], float(q["de"]), float(q["a"]), int(q["pas"]))
                if q["serie"] == "conso" and getattr(self, "vingt_h", False):
                    # un jour à 20,1 h sur batterie : l'ancien axe montait à 30 h
                    d = vingt_heures(float(q["de"]), float(q["a"]))
                rappel(200, d, None)
            return len(self.lus)

        def en_vol(self, cle):
            return False

    e = Etat()
    e.recevoir("complet", F.etat_flux())
    a = Acces()
    w = pb.Statistiques(e, a)
    w.resize(1300, 700)
    w.acces_faux = a
    yield w
    w.hide()
    w.deleteLater()
    theme.appliquer(qapp, "pale")


def vingt_heures(de, a):
    j = datetime.fromtimestamp(F.T0).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=2)
    t0 = j.timestamp()
    ts = [int(t0 + 300 * k) for k in range(int(20.1 * 12)) if de <= t0 + 300 * k < a]
    return {"serie": "conso", "t": ts, "v": [3.0] * len(ts), "pas": 300}


def test_axe_fixe_0_24_h_jamais_30(qapp, stats):
    stats.acces_faux.vingt_h = True
    stats.show()
    assert attendre(qapp, lambda: stats.resultat is not None, 5)
    jours = dict(stats.resultat["par_jour"])
    assert max(h for h in jours.values() if h is not None) == pytest.approx(20.08, abs=0.01)
    lo, hi = stats.g_jours.ylim()
    assert (lo, hi) == (0, 24), f"axe {lo}-{hi} h"
    assert all(v <= 24 for v in stats.g_jours._mise_en_page()["majeurs"])


def test_C3_point_du_jour_marque_en_cours_dans_l_infobulle(qapp, stats):
    stats.show()
    assert attendre(qapp, lambda: stats.resultat is not None, 5)
    serie = stats.g_jours.series[0]
    assert serie.etats and serie.etats[-1] == pb.JOUR_EN_COURS and not any(serie.etats[:-1])


def test_courbes_continues_jamais_de_barres_et_liees(qapp, stats):
    stats.show()
    assert attendre(qapp, lambda: stats.resultat is not None, 5)
    for g in (stats.g_niveau, stats.g_jours):
        assert g.series, "courbe dessinée"
        for s in g.series:
            assert s.forme_courante() != "barres"
    assert stats.g_niveau.ylim() == (0, 100)
    assert len(stats.g_niveau.series[0].ts) > 1000, "niveau réel (points de 5 min), pas un résumé"
    # zoom sur l'une : l'autre suit (mêmes bornes du temps)
    a, b = stats.g_niveau.xlim
    stats.g_niveau.suivre(a + 86400, b - 86400)
    stats.g_niveau.vue_changee.emit(a + 86400, b - 86400)
    assert stats.g_jours.xlim == (a + 86400, b - 86400)
    stats.grab()
