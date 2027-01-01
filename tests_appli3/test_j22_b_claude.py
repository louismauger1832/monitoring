"""J22 lot B, n° 7 (01/01/2027) : onglet Claude : TOUTES les discussions, repliées par défaut, un clic n'importe où
sur la ligne déplie / replie (clavier aussi), un double-clic = un seul basculement, état gardé aux relevés ; noms des
processus lisibles (« nom_lisible » du relais, sinon repli de l'appli).

Faux transport (aucun réseau). Les tests de geste échouent sur l'ancien code (archive/j22_lotB_20270101) : un appui
au milieu de la ligne ne faisait que la choisir, et une discussion ouverte était dépliée d'office."""
import json
import time

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from conftest import attendre
from app3 import page_claude as PC
from app3 import requetes
from app3.etat import Etat
from app3.ui import theme

PROCESSUS_BRUTS = [
    {"pid": 100, "ppid": 1, "nom": "2.1.355-8943e0b", "principal": True, "cpu": 2.0, "ram_mo": 300.0, "duree_s": 900},
    {"pid": 101, "ppid": 100, "nom": "npm exec @playw", "cpu": 0.0, "ram_mo": 60.0, "duree_s": 800},
    {"pid": 102, "ppid": 101, "nom": "sh", "cpu": 0.0, "ram_mo": 2.0, "duree_s": 800},
    {"pid": 103, "ppid": 102, "nom": "node-MainThread", "cpu": 0.5, "ram_mo": 90.0, "duree_s": 800},
    {"pid": 104, "ppid": 100, "nom": "npm exec @wonde", "cpu": 0.0, "ram_mo": 55.0, "duree_s": 800},
    {"pid": 105, "ppid": 100, "nom": "python3", "cpu": 9.0, "ram_mo": 40.0, "duree_s": 30},
]


def tok(total):
    return {"entree": 1, "sortie": 2, "cache_lecture": max(0, total - 3), "cache_creation": 0, "total": total,
            "exact": True, "messages": 3}


def disc(i, vivante=False, processus=(), agents=(), jours=0):
    d = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 86400 * jours - 60 * i))
    return {"id": f"d{i:07d}", "session": f"5f0c1e2a-{i:04d}-4c3b-9a01-000000000000"[:36], "titre": f"Discussion {i}",
            "vivante": vivante, "etat": "au_travail" if vivante else "fermee", "debut": d, "derniere_activite": d,
            "tokens": tok(1000 + i), "agents": list(agents), "processus": [dict(p) for p in processus],
            "cpu": 1.0 if vivante else 0, "ram_mo": 10.0 if vivante else 0}


def reprise(il_y_a_s=600, echecs=True):
    t = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - il_y_a_s))
    return {"date": t, "relancees": [{"id": "d0000000", "titre": "claude serveur"}, {"id": "d0000001", "titre": "B"}],
            "echecs": [{"id": "d0000002", "titre": "Discussion 2", "raison": "session introuvable"}] if echecs else [],
            "deja_la": [{"id": "d0000003", "titre": "C"}]}


def reponse(n_fermees=3, avec_lisible=False, en_plus=(), reprise_=None):
    procs = [dict(p) for p in PROCESSUS_BRUTS]
    if avec_lisible:
        for p in procs:
            p["nom_lisible"] = "LISIBLE-" + p["nom"]
    agents = [{"id": "ag1", "parent": "d0000000", "description": "travailleur B", "etat": "en_cours", "tokens": tok(50)}]
    discs = [disc(0, vivante=True, processus=procs, agents=agents)]
    discs += [disc(i, jours=10 + i) for i in range(1, n_fermees + 1)]       # vieilles de 10 jours et plus
    for d in discs[1:]:                                   # lot S : les anciennes, hors fenêtre, sans tokens
        d["hors_fenetre"], d["tokens"] = True, None
    discs += list(en_plus)
    return {"disponible": True, "message": "", "heure": "2027-01-01T18:00:00",
            "totaux": {"jour": dict(tok(10), depuis="2027-01-01T00:00:00"),
                       "semaine": dict(tok(20), depuis="2026-12-29T09:00:00")},
            "projets": [{"nom": "monitoring", "vivantes": 1, "tokens": tok(99), "discussions": discs},
                        {"nom": "Orbit", "vivantes": 0, "tokens": tok(5), "discussions": [disc(900, jours=40)]}],
            "autres_processus": [{"pid": 7, "ppid": 1, "nom": "npm exec @playw", "cpu": 0, "ram_mo": 1, "duree_s": 5}],
            "lecture": {"partiel": False}, "reprise": reprise_}


class Faux:
    def __init__(self, rep):
        self.rep = rep
        self.n = 0

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        self.n += 1
        return 200, json.loads(json.dumps(self.rep)), 100


@pytest.fixture(params=["pale", "vif"])
def page(qapp, request):
    theme.appliquer(qapp, request.param)
    faux = Faux(reponse())
    p = PC.PageClaude(Etat(), {}, acces=requetes.Acces(lambda: ("x", "y"), faire_=faux), ouvrir_lien=lambda u: None)
    p.faux = faux
    p.resize(1300, 700)
    p.show()
    assert attendre(qapp, lambda: p.rep is not None, 5)
    qapp.processEvents()
    yield p
    p.hide()
    p.acces.arreter()
    p.deleteLater()
    qapp.processEvents()
    theme.appliquer(qapp, "pale")


def noms(p):
    return [l["cellules"]["nom"] for l in p.tableau.lignes]


def index_de(p, nom):
    return noms(p).index(nom)


def point_ligne(p, nom, colonne=0.55):
    """Point au MILIEU de la ligne (dans la colonne État / CPU), loin du chevron : le geste de Louis."""
    i = index_de(p, nom)
    t = p.tableau
    return QPointF(t.width() * colonne, t.y_de(i) + t.h_ligne / 2)


def envoyer(widget, genre, pos, t_ms):
    ev = QMouseEvent(genre, QPointF(pos), widget.mapToGlobal(QPointF(pos)), Qt.MouseButton.LeftButton,
                     Qt.MouseButton.LeftButton if genre != QEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier)
    ev.setTimestamp(int(t_ms))
    QApplication.sendEvent(widget, ev)


def clic(qapp, p, nom, t_ms):
    pos = point_ligne(p, nom)
    w = p.tableau.childAt(pos.toPoint()) or p.tableau          # le widget sous la souris (pas de fils : le tableau)
    envoyer(w, QEvent.Type.MouseButtonPress, pos, t_ms)
    envoyer(w, QEvent.Type.MouseButtonRelease, pos, t_ms + 40)
    qapp.processEvents()


# ------------------------------------------------------------------ noms lisibles (fonctions pures)
def test_noms_lisibles_repli_de_l_appli():
    liste = PC.nommer_processus([dict(p) for p in PROCESSUS_BRUTS])
    vus = {p["nom"]: p["_nom"] for p in liste}
    assert vus == {"2.1.355-8943e0b": "Claude Code 2.1.355", "npm exec @playw": "Navigateur d'essai (Playwright)",
                   "sh": "Commande shell", "node-MainThread": "Playwright (moteur Node.js)",
                   "npm exec @wonde": "Desktop Commander (MCP)", "python3": "Python"}   # noms du relais (sugg. e)
    assert PC.nom_lisible("claude") == "Claude Code" and PC.nom_lisible("tmux: server") == "tmux (serveur)"
    assert PC.nom_lisible("pytest") == "Tests (pytest)" and PC.nom_lisible("node") == "Node.js"
    assert PC.nom_lisible("truc_inconnu") == "truc_inconnu" and PC.nom_lisible("") == "?"
    assert PC.nom_lisible(None) == "?"


def test_nom_lisible_du_relais_prioritaire():
    liste = PC.nommer_processus([dict(p, nom_lisible="Nom du relais") for p in PROCESSUS_BRUTS])
    assert {p["_nom"] for p in liste} == {"Nom du relais"}


# ------------------------------------------------------------------ page
def test_toutes_les_discussions_repliees_par_defaut(qapp, page):
    """Vivante ou vieille de 40 jours : toutes listées, aucune dépliée d'office ; projets dépliés ; « Autres
    processus » replié aussi (il se déplie d'un clic)."""
    assert noms(page) == ["monitoring", "Discussion 0", "Discussion 1", "Discussion 2", "Discussion 3", "Orbit",
                          "Discussion 900", "Autres processus Claude"]
    assert page.carte_arbre.etiquette == "toutes, repliées"
    assert "5 discussions · 1 ouverte" in page.statut.text()
    ls = {l["cellules"]["nom"]: l for l in page.tableau.lignes}
    assert ls["Discussion 1"]["cellules"]["tokens"] == "—", "ancienne (hors fenêtre) : jamais « lecture en cours »"


def test_clic_au_milieu_de_la_ligne_deplie_puis_replie(qapp, page):
    y_avant = page.tableau.y_de(index_de(page, "Discussion 0"))
    clic(qapp, page, "Discussion 0", 1000)
    assert "travailleur B" in noms(page), "un clic n'importe où sur la ligne déplie"
    assert "Claude Code 2.1.355 · PID 100" in noms(page)
    assert page.tableau.y_de(index_de(page, "Discussion 0")) == y_avant, "la ligne cliquée ne bouge pas"
    assert page.selection == ("d", "d0000000"), "la ligne est aussi choisie (détail à droite)"
    clic(qapp, page, "Discussion 0", 5000)
    assert "travailleur B" not in noms(page), "2e clic (lent) : replie"


def test_double_clic_un_seul_basculement(qapp, page):
    """Sonde du double-clic de Qt 6 : press, release, 120 ms, press, dblclick, release, au widget sous la souris."""
    pos = point_ligne(page, "Discussion 0")
    w = page.tableau.childAt(pos.toPoint()) or page.tableau
    t0 = 20000
    envoyer(w, QEvent.Type.MouseButtonPress, pos, t0)
    envoyer(w, QEvent.Type.MouseButtonRelease, pos, t0 + 40)
    attendre(qapp, lambda: False, .12)
    envoyer(w, QEvent.Type.MouseButtonPress, pos, t0 + 160)
    envoyer(w, QEvent.Type.MouseButtonDblClick, pos, t0 + 160)
    envoyer(w, QEvent.Type.MouseButtonRelease, pos, t0 + 200)
    qapp.processEvents()
    assert "travailleur B" in noms(page), "double-clic = la ligne s'ouvre (et reste ouverte)"


def test_clavier_entree_et_espace(qapp, page):
    from PySide6.QtTest import QTest
    page.tableau.choisir(("d", "d0000000"))
    page.tableau.setFocus()
    QTest.keyClick(page.tableau, Qt.Key.Key_Return)
    assert page.tableau.lignes[index_de(page, "Discussion 0")]["deplie"] is True and "travailleur B" in noms(page)
    QTest.keyClick(page.tableau, Qt.Key.Key_Space)
    assert page.tableau.lignes[index_de(page, "Discussion 0")]["deplie"] is False


def test_etat_deplie_garde_aux_releves_et_nouvelle_repliee(qapp, page):
    clic(qapp, page, "Discussion 0", 30000)
    page.faux.rep = reponse(en_plus=[disc(77, vivante=True, processus=[{"pid": 900, "ppid": 1, "nom": "claude"}])])
    page.t_demande = 0
    page.tic()
    assert attendre(qapp, lambda: "Discussion 77" in noms(page), 5)
    assert "travailleur B" in noms(page), "l'état déplié survit au relevé"
    assert "Claude Code · PID 900" not in noms(page), "une nouvelle discussion (même ouverte) arrive repliée"


def test_noms_lisibles_dans_l_arbre_et_nom_brut_en_bulle(qapp, page):
    clic(qapp, page, "Discussion 0", 40000)
    ls = {l["cellules"]["nom"]: l for l in page.tableau.lignes}
    for brut in ("npm exec", "node-MainThread", "2.1.355-8943e0b · PID", "sh · PID"):
        assert not any(n.startswith(brut) for n in ls), brut
    l = ls["Playwright (moteur Node.js) · PID 103"]
    assert "node-MainThread" in l["bulles"]["nom"]
    page.choisir(("x", "d0000000", 103))
    assert "nom système « node-MainThread »" in " ".join(t.text() for t in page.detail_lignes)


def test_nom_lisible_du_relais_affiche(qapp, page):
    page.faux.rep = reponse(avec_lisible=True)
    page.t_demande = 0
    page.tic()
    assert attendre(qapp, lambda: page.rep["projets"][0]["discussions"][0]["processus"][0].get("nom_lisible"), 5)
    clic(qapp, page, "Discussion 0", 50000)
    assert "LISIBLE-python3 · PID 105" in noms(page)


def test_beaucoup_de_discussions(qapp, page):
    page.faux.rep = reponse(n_fermees=400)
    page.t_demande = 0
    page.tic()
    assert attendre(qapp, lambda: "402 discussions" in page.statut.text(), 10), page.statut.text()
    assert len(page.tableau.lignes) == 2 + 402 + 1, "toutes listées, repliées (projets + discussions + autres)"


# ------------------------------------------------------------------ reprise au démarrage (ajout du coordinateur)
def test_reprise_pure():
    now = time.time()
    t, te, bulle = PC.textes_reprise(reprise(), now)
    assert t.startswith("Reprise au démarrage (") and t.endswith(": 2 discussions relancées · 1 déjà ouverte")
    assert te == "1 échec : Discussion 2 (session introuvable)" and "claude serveur" in bulle
    assert PC.textes_reprise(reprise(25 * 3600), now) == ("", "", ""), "plus de 24 h : rien"
    assert PC.textes_reprise(None, now) == ("", "", "") and PC.textes_reprise("x", now) == ("", "", "")
    assert PC.textes_reprise({"date": "illisible"}, now) == ("", "", "")
    t, te, _b = PC.textes_reprise({"date": now - 5, "relancees": [{"id": "a"}], "echecs": None}, now)
    assert t.endswith("1 discussion relancée") and te == ""


def test_reprise_affichee_en_haut_sans_rien_decaler(qapp, page):
    from PySide6.QtCore import QPoint
    assert page.t_reprise.text() == "" and page.t_reprise_echecs.text() == ""
    y0 = page.tableau.mapTo(page, QPoint(0, 0))
    page.faux.rep = reponse(reprise_=reprise())
    page.t_demande = 0
    page.tic()
    assert attendre(qapp, lambda: page.t_reprise.text() != "", 5)
    assert "2 discussions relancées" in page.t_reprise.text()
    assert "session introuvable" in page.t_reprise_echecs.text() and page.t_reprise_echecs.role == "danger_txt"
    assert page.tableau.mapTo(page, QPoint(0, 0)) == y0, "l'arbre ne bouge pas quand la reprise apparaît"
    page.faux.rep = reponse(reprise_=None)
    page.t_demande = 0
    page.tic()
    assert attendre(qapp, lambda: page.t_reprise.text() == "", 5)
