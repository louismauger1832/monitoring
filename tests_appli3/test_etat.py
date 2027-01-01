"""État central (etat.py) : une seule source de vérité, un seul point d'écriture, rafraîchissements regroupés."""
import copy
import random

from conftest import attendre

from app3.etat import Etat, appliquer


def sans_none(x):
    return {k: sans_none(v) for k, v in x.items() if v is not None} if isinstance(x, dict) else x


def test_appliquer_meme_regle_que_le_relais():
    import importlib.util
    from banc import CODE_RELAIS
    spec = importlib.util.spec_from_file_location("mv3", str(CODE_RELAIS / "monitoring_v3.py"))
    mv3 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mv3)
    r = random.Random(3)

    def alea(n=0):
        if n > 2 or r.random() < 0.3:
            return r.choice([None, 1, 2.5, "a", [1, 2], True, {"x": 1}])
        return {k: alea(n + 1) for k in r.sample("abcdef", r.randint(0, 4))}
    for _ in range(500):
        a, b = alea(), alea()
        if not isinstance(a, dict) or not isinstance(b, dict):
            continue
        d = mv3.diff(a, b)
        attendu = mv3.appliquer(copy.deepcopy(a), d)
        assert appliquer(copy.deepcopy(a), d) == attendu
        assert sans_none(attendu) == sans_none(b), "aux clés disparues (None) près, on retrouve `b`"


def test_complet_puis_diffs_dans_l_ordre(qapp):
    e = Etat()
    vus = []
    e.change.connect(lambda cles: vus.append(cles))
    e.recevoir("complet", {"v": 3, "cpu": {"pct": 10.0, "temp_c": 40}, "ram": {"utilise_mo": 1}})
    e.recevoir("diff", {"cpu": {"pct": 11.0}})
    e.recevoir("diff", {"cpu": {"pct": 12.5}, "ram": None})
    attendre(qapp, lambda: vus, 2)
    assert e.donnees == {"v": 3, "cpu": {"pct": 12.5, "temp_c": 40}, "ram": None}
    assert len(vus) == 1, "trois messages d'un coup = un seul rafraîchissement"
    assert vus[0] == frozenset({"*", "cpu", "ram"})
    assert e.valeur("cpu", "pct") == 12.5 and e.valeur("ram", "utilise_mo", defaut="—") == "—"
    assert e.nb_complets == 1 and e.nb_diffs == 2


def test_battement_ne_change_pas_les_donnees(qapp):
    e = Etat(horloge=lambda: 1000.0)
    vus = []
    e.change.connect(vus.append)
    e.recevoir("complet", {"cpu": {"pct": 1}})
    attendre(qapp, lambda: vus, 2)
    e.horloge = lambda: 1010.0
    e.recevoir("battement", {})
    attendre(qapp, lambda: False, 0.1)
    assert len(vus) == 1 and e.derniere_donnee == 1000.0 and e.dernier_signe == 1010.0


def test_complet_remplace_tout(qapp):
    e = Etat()
    e.recevoir("complet", {"a": 1, "b": {"c": 2}})
    e.recevoir("complet", {"b": {"d": 3}})
    assert e.donnees == {"b": {"d": 3}}


def test_valeur_jamais_d_exception():
    e = Etat()
    e.donnees = {"l": [1, 2], "x": None, "s": "t"}
    assert e.valeur("l", 1) == 2 and e.valeur("l", 9) is None and e.valeur("x", "y") is None
    assert e.valeur("s", "a") is None and e.valeur("absent", defaut=0) == 0
