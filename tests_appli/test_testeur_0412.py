"""J9 correcteur : points du rapport du testeur d'intégration du 04/12/2026
(~/essais/testeur_monitoring/20261204_1315/RAPPORT.md), numéros de la consigne de l'engineer (1-13)."""
import os
import socket
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget  # noqa: E402

import faux_relais  # noqa: E402
from app import config, theme, widgets  # noqa: E402
from app.apercu import Apercu  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
from app.widgets import Segments, Verre  # noqa: E402


def attendre(cond, max_s=6.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def tourner(s):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        time.sleep(0.005)


@pytest.fixture(scope="module")
def app():
    return creer_application(["tests"])


@pytest.fixture(scope="module")
def relais():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    serveur = faux_relais.demarrer(port, "ok")
    yield port
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture
def fen(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{relais}", jeton=faux_relais.JETON))
    f.resize(1280, 800)
    f.show()
    f.activateWindow()
    assert attendre(f.a_jour, 10)
    tourner(0.6)
    yield f
    f.minuteur.stop()
    f.close()


# 1 ---------------------------------------------------------------------------------------- couleur au dépassement
def test_1_melange_borne_au_depassement_du_ressort(app):
    a, b = QColor(255, 255, 255, 120), QColor(30, 60, 200, 255)
    for t in (1.013, 1.2, -0.1):
        c = widgets.melange(a, b, t)
        assert c.isValid(), t
    assert widgets.melange(a, b, 1.05) == widgets.melange(a, b, 1.0)


# 2 · 3 ------------------------------------------------------------------------------------ aperçu du cloud
def test_2_3_apercu_ferme_au_changement_de_page_et_suit_la_fenetre(fen):
    ap = fen._apercu = Apercu(fen)
    fen.aller("cloud")
    tourner(0.5)
    ap.setGeometry(fen.rect())
    ap.show()
    fen.resize(1500, 900)
    assert attendre(lambda: ap.geometry() == fen.rect(), 2), (ap.geometry(), fen.rect())
    fen.aller("parametres")                          # comme « Paramètres… » du menu de l'icône
    assert not ap.isVisible()


# 4 ---------------------------------------------------------------------------------------- historique
def test_4_historique_lignes_inchangees_gardees(fen):
    fen.aller("historique")
    ph = fen.pages["historique"]
    assert attendre(lambda: ph.donnees is not None and ph._lignes, 6)
    avant = list(ph._lignes)
    ph._signature = None
    ph._remplir(ph.donnees)
    assert ph._lignes == avant                      # mêmes objets : rien de recréé
    d2 = dict(ph.donnees, evenements=[dict(ph.donnees["evenements"][0], quoi="événement d'essai")]
              + ph.donnees["evenements"])
    ph._remplir(d2)
    gardes = [w for w in ph._lignes if any(w is x for x in avant)]
    assert len(gardes) >= len(avant) - 2            # seuls l'en-tête du jour / un séparateur peuvent bouger


# 5 · 6 ------------------------------------------------------------------------------------ thème et palettes
def test_5_6_changer_de_palette_vide_les_caches_et_etale_les_pages(fen):
    cartes = [v for v in fen.findChildren(Verre) if v.isVisible()]
    tourner(0.3)
    assert any(v._caches for v in cartes)
    noms = list(theme.PALETTES)
    for nom in noms[1:3] + noms[:1]:
        fen.conf["palette"] = nom
        fen._appliquer_theme(animer=True)
        tourner(0.15)
    total = sum(len(v._caches) for v in fen.findChildren(Verre))
    assert all(len(v._caches) <= 6 for v in fen.findChildren(Verre)), total     # une seule palette en cache
    cachees = [p for p in fen.pages.values() if p is not fen.pile.currentWidget()]
    assert attendre(fen.a_jour, 6)                  # les pages cachées sont rattrapées une par une
    assert cachees


# 7 ---------------------------------------------------------------------------------------- lueur du fond
def test_7_lueur_figee_pendant_la_transition(fen):
    # J10 lot H (Louis : « on voit la lueur de la souris clignoter ») : la coupure nette du testeur n° 7 faisait
    # clignoter la lueur à chaque changement de page ; elle est désormais FIGÉE pendant le passage (aucun dessin
    # sous le calque, aucun tic de lueur), puis rejoint le curseur
    fen._souris_bouge(QPointF(500, 400))
    assert attendre(lambda: fen._lueur_aff is not None and not fen._lueur_a_bouger(), 3)
    pose = fen._lueur_aff
    fen.nav.choisir("services")
    assert fen.pile._profondeur.en_cours
    fen._souris_bouge(QPointF(*[c / 2 for c in (fen.width(), fen.height())]))
    tourner(.1)
    assert fen._lueur_aff == pose and fen._li.cible == 1.0
    assert widgets.Fond.PERIODE_VIVE_HAUTE_MS > widgets.Fond.PERIODE_VIVE_MS     # ×1,5 et plus : cadence plus lente


# 8 ---------------------------------------------------------------------------------------- clavier
def test_8_segments_au_clavier(app):
    s = Segments(["1 j", "7 j", "30 j"], 0)
    vus = []
    s.choisi.connect(vus.append)
    assert s.focusPolicy() == Qt.FocusPolicy.StrongFocus and s.anneau_focus
    QTest.keyClick(s, Qt.Key.Key_Right)
    QTest.keyClick(s, Qt.Key.Key_Right)
    QTest.keyClick(s, Qt.Key.Key_Right)             # borné au dernier
    QTest.keyClick(s, Qt.Key.Key_Left)
    assert vus == [1, 2, 1] and s.choix == 1


def test_8_terminal_sortie_ctrl_tab_et_echap(app):
    from app.terminal_ssh import SessionSSH, Terminal
    w = QWidget()
    v = QVBoxLayout(w)
    t = Terminal(SessionSSH(hote="127.0.0.1", port=1, cles=[], kr=False))   # jamais connectée
    b = QPushButton("après")
    v.addWidget(t)
    v.addWidget(b)
    w.show()
    w.activateWindow()
    tourner(0.2)
    assert "Ctrl+Tab" in t.toolTip()
    t.setFocus()
    assert attendre(t.hasFocus, 2)
    QTest.keyClick(t, Qt.Key.Key_Tab)               # Tab reste au shell
    assert t.hasFocus()
    QTest.keyClick(t, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
    assert attendre(b.hasFocus, 2)
    t.setFocus()
    assert attendre(t.hasFocus, 2)
    QTest.keyClick(t, Qt.Key.Key_Escape)            # aucune session ouverte : Échap sort aussi
    assert attendre(lambda: not t.hasFocus(), 2)
    w.close()


# 9 ---------------------------------------------------------------------------------------- fenêtre rangée
def test_9_fenetre_cachee_pas_de_maj_des_pages(fen):
    fen.aller("services")
    tourner(0.5)
    fen.hide()
    vus = []
    page = fen.pages["services"]
    orig = page.maj
    page.maj = lambda e: (vus.append(1), orig(e))
    etat = dict(fen.etat)
    fen._recu(etat, 12)
    tourner(0.5)
    assert not vus and fen.pages["ensemble"]._etat_vu is etat
    fen.show()
    assert attendre(lambda: vus, 2)                 # rattrapée à la réouverture
    assert attendre(fen.a_jour, 6)
    del page.maj


# 11 --------------------------------------------------------------------------------------- contrastes
def _lum(c):
    def lin(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return .2126 * lin(c.redF()) + .7152 * lin(c.greenF()) + .0722 * lin(c.blueF())


def test_11_rouge_et_gris_texte_fonces_en_clair(app):
    assert theme.COULEUR_TON["panne"] == "rouge_texte" and theme.COULEUR_TON["eteint"] == "gris_texte"
    for nom, (_, sombre, clair) in theme.PALETTES.items():
        for k in ("rouge_texte", "gris_texte"):
            a, b = sorted((_lum(clair[k]), _lum(clair["fond"])), reverse=True)
            assert (a + .05) / (b + .05) >= 5.5, (nom, k)
        assert sombre["discret"].alphaF() >= .73 and sombre["tres_discret"].alphaF() >= .67, nom


# 12 --------------------------------------------------------------------------------------- débordements
@pytest.mark.parametrize("taille", [(960, 640), (1000, 700)])
def test_12_batterie_et_journaux_sans_debordement(fen, taille):
    fen.resize(*taille)
    for cle in ("batterie", "journaux"):
        fen.aller(cle)
        tourner(0.8)
        page = fen.pages[cle]
        deb = page.widget().minimumSizeHint().width() - page.viewport().width()
        assert deb <= 0, (cle, taille, deb)


# 13 --------------------------------------------------------------------------------------- journaux qui avancent
def test_13_journal_qui_avance_sans_tout_recolorer(fen):
    fen.aller("journaux")
    pj = fen.pages["journaux"]
    assert attendre(lambda: pj.donnees is not None, 6)
    tout = [f"2026-12-04T10:{i // 60 % 60:02d}:{i % 60:02d} orbit[1]: GET /api/etat 200 {i} ms" for i in range(260)]
    appels = []
    orig = pj.coloration.highlightBlock
    pj.coloration.highlightBlock = lambda t: (appels.append(1), orig(t))
    for k in range(5):
        pj.donnees = dict(pj.donnees, lignes=tout[k * 3:k * 3 + 200])
        pj._filtrer()
        QApplication.processEvents()
        assert pj.zone.toPlainText() == "\n".join(tout[k * 3:k * 3 + 200]), k
    assert 0 < len(appels) < 200 + 4 * 20, len(appels)   # 1er affichage complet, puis seulement les lignes ajoutées
    assert pj.zone.document().maximumBlockCount() == 0
    del pj.coloration.highlightBlock
