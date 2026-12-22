"""v0.9.2 (J10 lot K, 05/12/2026) : onglet « Monitoring » = agents Claude en toile (app/agents.py, GET /v2/agents).
Contre le faux relais (faux_relais/faux_agents.py : 14 agents factices, 2 sessions). Aucune donnée réelle."""
import os
import socket
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_agents  # noqa: E402
import faux_relais  # noqa: E402
from app import agents as AG, anim, config, theme  # noqa: E402
from app.fenetre import PAGES, Fenetre, creer_application  # noqa: E402


def attendre(c, s=8):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c():
            return True
        time.sleep(0.01)
    return c()


@pytest.fixture(scope="module")
def relais():
    so = socket.socket()
    so.bind(("127.0.0.1", 0))
    port = so.getsockname()[1]
    so.close()
    srv = faux_relais.demarrer(port, "ok")
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or creer_application(["test"])


class Cnx:
    def __init__(self, relais):
        self.relais, self.jeton = relais, faux_relais.JETON


@pytest.fixture
def page(app):
    theme.choisir("sombre")
    p = AG.PageAgents(None, dict(config.DEFAUTS))
    p.resize(1180, 760)
    p.show()
    attendre(lambda: False, 0.1)
    p.poser(AG.normaliser(faux_agents.reponse()))
    p.seg.choisir(2)                      # 48 h : tous les agents factices
    p.toile.stabiliser()
    yield p
    p.close()
    p.deleteLater()


# ---------------------------------------------------------------------------------------------- données
def test_normaliser_tolere_le_desordre():
    d = AG.normaliser({"agents": [None, {"id": ""}, {"id": "a1", "etat": "bizarre", "actions": [3, {"outil": 1}],
                                                     "messages": "x", "duree_s": "long"}],
                       "liens": [{"de": "a", "vers": "b", "genre": "autre"}], "sessions": [{"id": 3}]})
    assert len(d["agents"]) == 1 and d["agents"][0]["etat"] == "attente" and d["agents"][0]["duree_s"] is None
    assert d["liens"] == [] and d["sessions"] == [] and d["disponible"] is False
    assert AG.normaliser("pas un dict")["agents"] == []


def test_filtrer():
    d = AG.normaliser(faux_agents.reponse())
    tous = AG.filtrer(d, "48")
    assert len(tous) == 14
    cours = AG.filtrer(d, "cours")
    assert {a["etat"] for a in cours} == {"en_cours", "attente"} and len(cours) == 5
    assert 5 <= len(AG.filtrer(d, "24")) < 14         # les agents de 25 h et plus sont hors des 24 h
    assert AG.duree_texte(45) == "45 s" and AG.duree_texte(600) == "10 min" and AG.duree_texte(3900) == "1 h 05"
    assert AG.nom_lot("J10 lot K") == "lot K" and AG.nom_lot("J10") == "J10"


# ---------------------------------------------------------------------------------------------- graphe
def test_graphe_construit(page):
    t = page.toile
    genres = [n.genre for n in t.noeuds.values()]
    assert genres.count("session") == 2 and genres.count("agent") == 14 and genres.count("lot") >= 4
    principale = t.noeuds[faux_agents.S1]
    assert (principale.x, principale.y) == (0.0, 0.0)          # « Claude » au centre
    # en cours plus près du centre que les finis
    def dist(n):
        c = t.noeuds[n.centre]
        return ((n.x - c.x) ** 2 + (n.y - c.y) ** 2) ** .5
    s1 = [n for n in t.noeuds.values() if n.genre == "agent" and n.centre == faux_agents.S1]
    en_cours = [dist(n) for n in s1 if n.d["etat"] == "en_cours"]
    finis = [dist(n) for n in s1 if n.d["etat"] == "fini"]
    assert max(en_cours) < min(finis)
    sous = t.noeuds["a7c0e911"]                                 # lancé par un agent : tourne autour de lui
    assert sous.centre == "a044ac34"
    genres_liens = {g for _, _, g in t.liens}
    assert genres_liens == {"lancement", "message", "lot"}
    assert ("a044ac34", "a7c0e911", "message") in t.liens


def test_etiquettes_sans_chevauchement_et_dans_le_cadre(page):
    """Correcteur J10 : étiquettes qui ne se chevauchent pas, restent dans le cadre ; les moins importantes sont
    masquées, jamais celles des sessions ni du nœud choisi. Aussi petite fenêtre et zoom arrière / avant."""
    t = page.toile
    for taille, zoom in (((1180, 760), None), ((700, 420), None), ((1180, 760), 2.2), ((1180, 760), .6)):
        page.resize(*taille)
        if zoom:
            t.echelle = zoom
            t.vue_auto = False
        t.grab()                                               # dessin réel (paintEvent)
        rects = [r for _, r in t.etiquettes]
        assert rects, taille
        cadre = t.rect()
        for i, a in enumerate(rects):
            assert a.left() >= 0 and a.top() >= 0 and a.right() <= cadre.width() and a.bottom() <= cadre.height(), a
            for b in rects[i + 1:]:
                assert not a.intersects(b), (taille, zoom, a, b)
    page.resize(1180, 760)
    t.recentrer()
    t.grab()
    ids = {i for i, _ in t.etiquettes}
    assert faux_agents.S1 in ids                               # session « Claude » toujours étiquetée
    t.selection = "a044ac34"
    t.grab()
    assert "a044ac34" in {i for i, _ in t.etiquettes}


def test_disposition_gelee_au_repos(page):
    t = page.toile
    assert t.gelee
    n = t.pas_total
    attendre(lambda: False, 0.4)
    assert t.pas_total == n                                     # aucun calcul au repos
    t.reveiller()
    assert not t.gelee
    assert attendre(lambda: t.gelee, 6)                         # se fige tout seul une fois stable
    assert anim.Horloge.get()._abonnes.count(t._tic) == 0


def test_clic_ouvre_le_panneau(page):
    t = page.toile
    n = t.noeuds["af27961a"]
    pos = t.ecran(n.x, n.y).toPoint()
    QTest.mouseClick(t, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    assert page.panneau.isVisible() and page.panneau.ident == "af27961a"
    assert page.panneau.titre.text() == "Onglet Monitoring : toile des agents"
    textes = [w.text() for w in page.panneau.findChildren(AG.LabelElide)]
    assert any("Lancer les tests" in x or "Modifie" in x or "Lit" in x for x in textes)
    assert any("Onglet renommé" in x for x in textes)          # message reçu
    assert t.selection == "af27961a"
    # clic sur la session : carte de la session
    c = t.noeuds[faux_agents.S1]
    QTest.mouseClick(t, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, t.ecran(c.x, c.y).toPoint())
    assert page.panneau.titre.text().startswith("Claude")
    page.panneau.b_fermer.click()
    assert not page.panneau.isVisible()


def test_filtre_en_cours(page):
    page.seg.choisir(0)
    agents = [n for n in page.toile.noeuds.values() if n.genre == "agent"]
    assert {n.d["etat"] for n in agents} == {"en_cours", "attente"}
    page.seg.choisir(2)
    assert sum(n.genre == "agent" for n in page.toile.noeuds.values()) == 14


def test_survol_glisser_zoom(page):
    t = page.toile
    n = t.noeuds["a3698b13"]
    p = t.ecran(n.x, n.y).toPoint()
    QTest.mouseMove(t, p)
    attendre(lambda: False, 0.3)
    assert t.survol == "a3698b13" and t._fort > 0.5
    QTest.mousePress(t, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
    QTest.mouseMove(t, p + QPoint(60, 30))
    QTest.mouseMove(t, p + QPoint(80, 40))
    QTest.mouseRelease(t, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p + QPoint(80, 40))
    assert n.fixe and abs(t.ecran(n.x, n.y).x() - (p.x() + 80)) < 2   # posé où on l'a lâché
    assert not page.panneau.isVisible()                               # un glissé n'est pas un clic
    avant = t.echelle
    t.wheelEvent(_Molette(QPointF(300, 300), 240))
    assert t.echelle > avant and not t.vue_auto            # zoom à la main : plus de cadrage automatique
    t.recentrer()
    assert t.vue_auto and t.echelle <= 1.1
    xs = [t.ecran(x.x, x.y).x() for x in t.noeuds.values()]
    assert min(xs) >= 0 and max(xs) <= t.width()             # tout le graphe dans la toile


class _Molette:
    def __init__(self, pos, delta):
        self._p, self._d = pos, delta

    def position(self):
        return self._p

    def angleDelta(self):
        return QPoint(0, self._d)

    def accept(self):
        pass


def test_message_si_journaux_introuvables(app):
    p = AG.PageAgents(None, {})
    p.resize(900, 600)
    p.show()
    p.poser(AG.normaliser({"disponible": False, "message": "journaux d'agents introuvables"}))
    assert not p.toile.noeuds and p.toile.message == "journaux d'agents introuvables"
    assert "introuvables" in p.info.text()
    p.close()


# ---------------------------------------------------------------------------------------------- lecture réseau
def test_pas_de_lecture_onglet_cache(relais, app, monkeypatch):
    p = AG.PageAgents(Cnx(relais), {})
    monkeypatch.setattr(AG, "LECTURE_MS", 100)
    p.minuteur.setInterval(150)
    p.resize(1000, 700)
    attendre(lambda: False, 0.6)
    assert p.lectures == 0 and not p.minuteur.isActive()       # jamais montrée : rien lu
    p.show()
    assert attendre(lambda: p.donnees is not None, 8)
    assert p.lectures >= 1 and p.minuteur.isActive()
    assert len(p.donnees["agents"]) == 14
    assert attendre(lambda: p.lectures >= 2, 3)                # relue tant qu'elle est visible
    p.hide()
    assert not p.minuteur.isActive()
    n = p.lectures
    attendre(lambda: False, 0.6)
    assert p.lectures == n                                     # cachée : plus aucune lecture
    p.close()


def test_onglet_monitoring_dans_la_fenetre(relais, app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    assert ("monitoring", "Agents Claude", "toile") in PAGES          # 1.6 : renommé
    f = Fenetre(dict(config.DEFAUTS, relais=relais, jeton=faux_relais.JETON, theme="sombre"))
    f.resize(1280, 860)
    f.show()
    assert attendre(f.a_jour, 10)
    p = f.pages["monitoring"]
    assert isinstance(p, AG.PageAgents) and "monitoring" in f.nav.elements
    assert p.lectures == 0                                    # onglet pas encore ouvert
    f.aller("monitoring")
    assert attendre(lambda: p.donnees is not None, 8)
    assert f.titre.text() == "Monitoring" and "agents Claude" in f.sous_titre.text()
    f.aller("ensemble")
    assert attendre(lambda: not p.minuteur.isActive(), 3)
    f.close()
