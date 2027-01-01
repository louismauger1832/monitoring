"""J22 lot B, n° 8 (01/01/2027) : bloc-notes : onglets Projets · Finalisés · Corbeille (à part), mêmes sous-onglets
par projet (jamais « À ranger » : C6), retour de l'agent collé à la note (« pas finie » visible).

Faux relais des notes (faux_relais/faux_notes_v3.py, thread de ce processus, 127.0.0.1:8515-8519, jeton de TEST) ;
l'agent est imité par Magasin.retour_agent (ce que fait l'outil note.py du lot S). Aucune vraie note lue ni écrite.
Les tests de page échouent sur l'ancien code (archive/j22_lotB_20270101) : ni onglets, ni retour."""
import socket
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from conftest import attendre

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent / "faux_relais"))
import faux_notes_v3 as F  # noqa: E402

from app3 import page_blocnotes as B  # noqa: E402
from app3 import requetes  # noqa: E402
from app3.etat import Etat  # noqa: E402
from app3.ui import theme  # noqa: E402

JETON = "jeton-de-TEST-j22-b"
SESSION = "5f0c1e2a-1111-4c3b-9a01-000000000001"


def port_libre():
    for p in range(8515, 8520):
        s = socket.socket()
        try:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
        finally:
            s.close()
    pytest.skip("aucun port libre entre 8515 et 8519")


@pytest.fixture
def relais(tmp_path):
    txt = tmp_path / "notes_monitoring_copie.txt"
    txt.write_text("", encoding="utf-8")
    port = port_libre()
    s = F.demarrer(port, tmp_path / "relais", str(txt), JETON)
    F.Etat.mode = "normal"
    s.url = f"http://127.0.0.1:{port}"
    try:
        yield s
    finally:
        s.shutdown()
        s.server_close()
        F.Etat.mode = "normal"


def page_sur(qapp, tmp_path, relais, th="pale", largeur=1300):
    theme.appliquer(qapp, th)
    acces = requetes.Acces(lambda: (relais.url, JETON))
    p = B.PageBlocNotes(Etat(), {"relais": relais.url, "jeton": JETON}, acces=acces,
                        carnet=B.Carnet(tmp_path / f"page_{th}_{largeur}.json"))
    p.resize(largeur, 700)
    p.show()
    assert attendre(qapp, lambda: p.carnet.rev is not None, 10)
    return p


def fermer(qapp, p):
    p.hide()
    p.acces.arreter()
    p.deleteLater()
    qapp.processEvents()
    theme.appliquer(qapp, "pale")


@pytest.fixture
def page(qapp, tmp_path, relais):
    p = page_sur(qapp, tmp_path, relais)
    yield p
    fermer(qapp, p)


def creer(p, relais, qapp, texte, projet, fait=False):
    nid = p.carnet.creer(texte, projet)
    if fait:
        p.carnet.modifier(nid, fait=True)
    p.vider_file()
    assert attendre(qapp, lambda: nid in relais.magasin.notes and not p.carnet.attente, 10)
    return nid


# ------------------------------------------------------------------ fonctions pures
def test_une_note_est_dans_un_seul_onglet():
    vue = {"a": {"id": "a", "projet": "Orbit", "fait": False, "cree": "1"},
           "b": {"id": "b", "projet": "Orbit", "fait": True, "cree": "2"},
           "c": {"id": "c", "projet": B.A_RANGER, "fait": True, "cree": "3"},
           "d": {"id": "d", "projet": "cartable", "supprimee": True, "fait": True, "cree": "4"}}
    assert [B.onglet_de(n) for n in vue.values()] == [B.PROJETS, B.FINALISES, B.FINALISES, B.ONGLET_CORBEILLE]
    assert [n["id"] for n in B.notes_de(vue, B.PROJETS)] == ["a"]
    assert [n["id"] for n in B.notes_de(vue, B.FINALISES)] == ["c", "b"], "faite restée « À ranger » : dans Toutes"
    assert [n["id"] for n in B.notes_de(vue, B.FINALISES, "Orbit")] == ["b"]
    assert [n["id"] for n in B.notes_de(vue, B.ONGLET_CORBEILLE, "Orbit")] == ["d"], "corbeille générale"
    sp = B.sous_onglets(vue, B.PROJETS, ["monitoring", "agentic_workflow"])
    sf = B.sous_onglets(vue, B.FINALISES, ["monitoring", "agentic_workflow"])
    assert [k for k, _n, _c in sp] == [B.TOUTES, "agentic_workflow", "cartable", "monitoring", "Orbit"], \
        "C6 : Projets sans « À ranger » non plus (ces notes sont dans Toutes)"
    assert [k for k, _n, _c in sf] == [B.TOUTES, "agentic_workflow", "cartable", "monitoring", "Orbit"], \
        "mêmes sous-onglets, sans « À ranger »"
    assert dict((k, c) for k, _n, c in sf) == {B.TOUTES: 2, "agentic_workflow": 0, "cartable": 0, "monitoring": 0,
                                               "Orbit": 1}
    assert B.sous_onglets(vue, B.ONGLET_CORBEILLE) == []


def test_C6_note_pas_rangee_visible_dans_toutes():
    vue = {"a": {"id": "a", "projet": B.A_RANGER, "fait": False, "cree": "1"},
           "b": {"id": "b", "projet": None, "fait": False, "cree": "2"},
           "c": {"id": "c", "projet": "Orbit", "fait": False, "cree": "3"}}
    assert B.A_RANGER not in [k for k, _n, _c in B.sous_onglets(vue, B.PROJETS)]
    assert [n["id"] for n in B.notes_de(vue, B.PROJETS)] == ["c", "b", "a"]
    assert dict((k, c) for k, _n, c in B.sous_onglets(vue, B.PROJETS))[B.TOUTES] == 3


def test_retours_robustes_et_echappes():
    assert B.retours_de({}) == [] and B.retours_de({"retour": None}) == [] and B.retours_de({"retour": "x"}) == []
    n = {"fait": False, "retour": [{"texte": "a", "fait": True}, 3, {"pas": "de texte"},
                                   {"texte": "<script>alert(1)</script>\nsuite", "fait": False, "session": "abcdef123456",
                                    "date": "2027-01-01T18:22:00"}]}
    r = B.retours_de(n)
    assert len(r) == 2 and B.pas_finie(n) and not B.pas_finie(dict(n, fait=True))
    h = B.retours_html(r)
    assert "<script>" not in h and "&lt;script&gt;" in h and "PAS FINIE" in h and "session abcdef12" in h
    assert h.index("PAS FINIE") < h.index("faite"), "le plus récent en haut"
    assert B.fait_par_txt({"fait": True, "fait_par": "5f0c1e2a"}) == "faite par Claude (session 5f0c1e2a)"
    assert B.fait_par_txt({"fait": True, "fait_par": {"session": "5f0c1e2a-1111", "date": "2027-01-01T08:00:00"}}) \
        .startswith("faite par Claude (session 5f0c1e2a) ")
    assert B.fait_par_txt({"fait": False, "fait_par": "x"}) == "" and B.fait_par_txt({"fait": True}) == ""
    # format du lot S : {"qui": "agent" | "appli", "session", "date"} ; retour « fait » null = info seule
    assert B.fait_par_txt({"fait": True, "fait_par": {"qui": "agent", "session": "abcd1234", "date": None}}) \
        == "faite par Claude (session abcd1234)"
    assert B.fait_par_txt({"fait": True, "fait_par": {"qui": "appli", "session": None, "date": None}}) \
        == "cochée dans l'appli"
    h = B.retours_html([{"texte": "", "fait": None, "date": None, "session": None}])
    assert "info" in h and "(sans texte)" in h
    assert not B.pas_finie({"fait": False, "retour": [{"texte": "note", "fait": None}]})


# ------------------------------------------------------------------ page contre le faux relais
def test_agent_coche_la_note_et_laisse_un_retour(qapp, page, relais):
    nid = creer(page, relais, qapp, "prompt : ranger les captures", "monitoring")
    page.choisir_projet("monitoring")
    page.choisir_note(nid)
    assert nid in page.liste.cles and page.retour.toPlainText() == "" and page.t_retour_etat.text() == ""
    relais.magasin.retour_agent(nid, "Fait. Subtilité : les captures vif sont dans app3_J22B.", SESSION, fait=True)
    page.lire()
    assert attendre(qapp, lambda: page.carnet.vue()[nid].get("fait"), 10)
    assert nid not in page.liste.cles, "faite : quitte Projets"
    assert "Subtilité" in page.retour.toPlainText() and "faite" in page.retour.toPlainText()
    assert "faite par Claude (session 5f0c1e2a)" in page.info_note.text()
    assert page.b_fait.texte == "Fait ✓" and page.choisie == nid, "la note ouverte reste ouverte"
    page.choisir_onglet(B.FINALISES)
    assert page.filtre == "monitoring" and page.liste.cles == [nid]
    assert "retour de Claude" in page.liste.lignes[nid].detail.text()


def test_agent_dit_pas_finie(qapp, page, relais):
    nid = creer(page, relais, qapp, "refaire la page des journaux", "cloud")
    relais.magasin.retour_agent(nid, "Pas fini : il manque la vue clair.", SESSION, fait=False)
    page.lire()
    assert attendre(qapp, lambda: B.retours_de(page.carnet.vue()[nid]), 10)
    assert not page.carnet.vue()[nid]["fait"] and nid in page.liste.cles, "pas finie : reste dans Projets"
    l = page.liste.lignes[nid]
    assert "pas finie" in l.detail.text() and l.detail.role == "att_txt"
    page.choisir_note(nid)
    assert page.t_retour_etat.text() == "pas finie" and "PAS FINIE" in page.retour.toPlainText()


def test_C4_changer_d_onglet_ne_refait_aucune_ligne(qapp, page, relais):   # ancien code : lignes détruites, refaites
    ids = [creer(page, relais, qapp, f"note {i}", "Orbit", fait=(i % 2 == 0)) for i in range(6)]
    page.rafraichir()
    assert attendre(qapp, lambda: page.liste.poses == len(page.liste.cles) == 3, 10)
    avant = {k: id(w) for k, w in page.liste.lignes.items()}
    liste_projets = page.liste
    refaites = liste_projets.nb_refaites
    page.choisir_onglet(B.FINALISES)
    assert attendre(qapp, lambda: page.liste.poses == len(page.liste.cles) == 3, 10)
    assert page.liste is not liste_projets and not liste_projets.isVisible()
    page.choisir_onglet(B.ONGLET_CORBEILLE)
    page.choisir_onglet(B.PROJETS)
    assert page.liste is liste_projets and liste_projets.isVisible()
    assert {k: id(w) for k, w in page.liste.lignes.items()} == avant, "mêmes lignes, jamais refaites"
    assert liste_projets.nb_refaites == refaites
    assert sorted(page.liste.cles) == sorted(i for n, i in enumerate(ids) if n % 2)


def test_onglets_double_clic_sans_effet_et_rien_ne_se_perd(qapp, page, relais):
    ids = {"a": creer(page, relais, qapp, "à faire", "Orbit"),
           "f": creer(page, relais, qapp, "faite", "Orbit", fait=True),
           "r": creer(page, relais, qapp, "faite à ranger", B.A_RANGER, fait=True)}
    ids["c"] = creer(page, relais, qapp, "à la corbeille", "cartable")
    page.carnet.modifier(ids["c"], supprimee=True)
    page.vider_file()
    assert attendre(qapp, lambda: relais.magasin.notes[ids["c"]]["supprimee"] and not page.carnet.attente, 10)
    page.rafraichir()
    vus = {}
    for onglet in (B.PROJETS, B.FINALISES, B.ONGLET_CORBEILLE):
        page.choisir_onglet(onglet)
        if onglet != B.ONGLET_CORBEILLE:
            page.choisir_projet(B.TOUTES)
        if onglet == B.FINALISES:
            assert B.A_RANGER not in page.boutons and "Orbit" in page.boutons, "Finalisés : pas de « À ranger »"
        elif onglet == B.PROJETS:
            assert B.A_RANGER not in page.boutons, "C6 : Projets sans « À ranger »"
        for k in page.liste.cles:
            vus.setdefault(k, []).append(onglet)
    assert all(len(v) == 1 for v in vus.values()) and set(ids.values()) <= set(vus), vus
    # double-clic (sonde Qt 6) sur l'onglet Corbeille : il reste choisi
    b = page.b_onglet_corbeille
    b.show()
    pos = QPointF(b.width() / 2, b.height() / 2)
    for genre, t in ((QEvent.Type.MouseButtonPress, 0), (QEvent.Type.MouseButtonRelease, 40),
                     (QEvent.Type.MouseButtonPress, 160), (QEvent.Type.MouseButtonDblClick, 160),
                     (QEvent.Type.MouseButtonRelease, 200)):
        if t == 160 and genre == QEvent.Type.MouseButtonPress:
            attendre(qapp, lambda: False, .12)
        ev = QMouseEvent(genre, pos, b.mapToGlobal(pos), Qt.MouseButton.LeftButton,
                         Qt.MouseButton.NoButton if genre == QEvent.Type.MouseButtonRelease else Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier)
        ev.setTimestamp(50000 + t)
        QApplication.sendEvent(b, ev)
        qapp.processEvents()
    assert page.onglet == B.ONGLET_CORBEILLE and b.isChecked()
    assert not any(x.isChecked() for x in page.onglets.boutons.values())
    assert page.t_corbeille.isVisible() and not page.zone_projets.isVisible()
    assert page.c_projets.titre == "Corbeille"


def test_ajouter_depuis_finalises_montre_la_note_dans_projets(qapp, page, relais):
    page.choisir_onglet(B.FINALISES)
    page.zone.setPlainText("nouvelle idée")
    nid = page.ajouter()
    assert page.onglet == B.PROJETS and nid in page.liste.cles and page.choisie == nid


@pytest.mark.parametrize("th", ["pale", "vif"])
@pytest.mark.parametrize("largeur", [904, 1310])
def test_retour_long_rien_ne_bouge(qapp, tmp_path, relais, th, largeur):
    """Un retour géant (30 retours, 5000 caractères) arrive pendant que la note est ouverte : les boutons de la note
    restent à leur place (repère de la PAGE), la zone du retour garde sa hauteur."""
    p = page_sur(qapp, tmp_path, relais, th, largeur)
    try:
        nid = creer(p, relais, qapp, "note avec retour", "Orbit")
        p.choisir_note(nid)
        qapp.processEvents()
        boutons = (p.b_fait, p.b_envoyer, p.b_copier, p.b_corbeille, p.projet_note, p.disc)

        def geo():
            return [(b.mapTo(p, QPoint(0, 0)), b.size()) for b in boutons] + [p.retour.height()]
        avant = geo()
        for i in range(30):
            relais.magasin.retour_agent(nid, f"retour {i} " + "très long texte " * 300, SESSION, fait=False)
        p.lire()
        assert attendre(qapp, lambda: len(B.retours_de(p.carnet.vue()[nid])) == 30, 10)
        for _ in range(5):
            qapp.processEvents()
        assert geo() == avant
        assert p.retour.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse, \
            "un retour d'agent n'est pas un secret : il se copie"
    finally:
        fermer(qapp, p)


def test_ancien_relais_sans_champs_rien_ne_casse(qapp, page, relais):
    nid = creer(page, relais, qapp, "note d'avant J22", "monitoring")
    page.choisir_note(nid)
    v = page.carnet.vue()[nid]
    assert "retour" not in v and "fait_par" not in v
    assert page.retour.toPlainText() == "" and "faite par" not in page.info_note.text()
    page.cocher(nid, True)
    assert attendre(qapp, lambda: relais.magasin.notes[nid]["fait"] and not page.carnet.attente, 10)
    assert "faite par" not in page.info_note.text(), "cochée par Louis : pas « faite par Claude »"
