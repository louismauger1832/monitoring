"""C5 (J6, 31/12/2026) : corrections du 2e passage du testeur (jalons/J19_testeur2/rapport_passage2.md).

Règles toujours vraies prouvées ici (chaque test échoue sur l'ancien code : jalons/J18_corrections/C5/ancien) :
  1. Batterie › Aperçu : aucun widget visible n'en chevauche un autre et aucun n'est écrasé sous sa hauteur
     minimale, de 960×600 à 1920×1080, pâle et vif, à 100 / 125 / 150 % ; la confirmation de Couper ne recouvre
     rien et se voit avec Couper (Aperçu non défilé) ; l'Aperçu défile au lieu d'écraser (🟠 1).
  2. Carte Charge : une alerte grave n'est jamais cachée derrière une mineure ; « (+K) » quand tout ne tient pas,
     liste complète en infobulle (🟠 2).
  3. Échap annule la confirmation de la carte Charge et celle du Coffre (🟡 1).
  4. Terminal : un double-clic sur Connecter = UNE tentative, même quand la 1re échoue tout de suite et que le
     bouton redevient « Reconnecter » sous la souris (🟡 3) ; un clic séparé ensuite réessaie.
  5. Note du terminal lisible : contraste ≥ 4,5:1 en pâle (🟡 5).

    cd ~/Projet/monitoring/working && QT_QPA_PLATFORM=offscreen timeout 15m venv/bin/python -m pytest \
        tests_appli3/test_corrections_C5.py -q -p no:cacheprovider
"""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QFontMetrics, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from conftest import attendre
from app3 import page_batterie as PB
from app3.ui import theme

ICI = Path(__file__).resolve().parent
TAILLES = ((960, 600), (1100, 650), (1280, 700), (1366, 768), (1920, 1080))

MINEURE = ("initial_state = off : après une coupure de courant la prise peut rester éteinte (régler "
           "initial_state=on dans l'interface de la prise).")
GRAVE1 = "Prise éteinte SANS rallumage automatique : le PC ne charge pas."
GRAVE2 = "Batterie à 4 % et prise éteinte."
ETAT = {"v": 3, "t": time.time(), "cpu": {"pct": 23.4, "par_fil": [20.1, 25.0], "charge": [0.5, 0.4, 0.3]},
        "ram": {"utilise_mo": 1869, "total_mo": 7299},
        "batterie": {"pct": 40, "etat": "decharge", "secteur": False, "energie_wh": 21.0, "pleine_wh": 53.3,
                     "puissance_w": 9.7, "autonomie_min": 130, "sante_pct": 95, "cycles": 67},
        "conso_w": {"cpu_rapl": 3.15, "batterie": 9.7}, "relais": {"frais": True}}


def charge(alertes=(MINEURE, GRAVE1, GRAVE2), detail=True):
    d = {"v": 1, "prise": {"joignable": True, "allumee": False, "w": 41.7, "minuterie": {"type": None},
                           "lu_il_y_a_s": 1.0, "source_lecture": "service"},
         "batterie": {"pct": 40}, "intention": {"mode": "auto", "rev": 3}, "mode_effectif": "auto",
         "seuils": {"bas": 5, "haut": 95}, "seuil_bas_min": 5,
         "prochaine_action": "rallumage à 5 % (dans environ 2 h 10 min au rythme actuel)",
         "service": {"actif": True}, "alertes": list(alertes)}
    if detail:
        d["alertes_detail"] = [{"texte": t, "gravite": "grave" if t in (GRAVE1, GRAVE2) else "mineur"}
                               for t in alertes]
    return d


def poser_charge(s, d):
    s.donnees, s.code, s.recu_m, s.recu_t = d, 200, time.monotonic(), time.time()
    s.change.emit()


def fenetre(qapp, nom_theme, taille, page="batterie"):
    from app3.fenetre import Fenetre
    theme.appliquer(qapp, nom_theme)
    f = Fenetre({"relais": "http://127.0.0.1:9", "jeton": "x" * 24, "theme": nom_theme})
    f.resize(*taille)
    f.show()
    f.etat.recevoir("complet", dict(ETAT, t=time.time()))
    f.etat.connexion_changee("en_ligne", {})
    f.aller(page, anime=False)
    attendre(qapp, lambda: False, 0.3)
    return f


def fermer(qapp, f):
    from PySide6.QtCore import QCoreApplication
    f.close()
    f.deleteLater()
    attendre(qapp, lambda: False, 0.1)
    # processEvents() ne traite pas les DeferredDelete : sans cela, chaque fenêtre restait en vie jusqu'à la fin du
    # fichier, et chaque changement de thème repolissait des dizaines de fenêtres mortes (v3 : 150 s au lieu d'1)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    attendre(qapp, lambda: False, 0.05)
    theme.appliquer(qapp, "pale")


# ================================================================== 1. Aperçu : rien ne se chevauche, rien n'est écrasé
def constats_apercu(p):
    """Constats (liste vide = règle tenue) sur la page Batterie affichée, confirmation de Couper ouverte.
    Rectangles dans le repère de la PAGE (mapTo)."""
    a = p.apercu
    c = a.carte_charge

    def r(w):
        return QRect(w.mapTo(p, QPoint(0, 0)), w.size())
    res = []
    cartes_ = {"niveau": a.niveau.widget, "autonomie": a.autonomie.widget, "conso": a.carte_conso,
               "courbes": a.carte_courbes, "charge": c}
    feuilles = dict(c.boutons, confirmer=c.b_confirmer, annuler=c.b_annuler, message=c.message, alertes=c.alertes,
                    prochaine=c.prochaine, mode=c.mode, minuterie=c.minuterie, lu=c.lu, puissance=c.puissance,
                    pilule=c.pilule)
    feuilles = {k: w for k, w in feuilles.items() if w.isVisible()}
    courbes = {"periodes": a.periodes, "legende": a.legende, "g_bat": a.g_bat, "legende_w": a.legende_w,
               "g_w": a.g_w}
    for groupe in (cartes_, feuilles, courbes):
        noms = list(groupe)
        for i, x in enumerate(noms):
            for y in noms[i + 1:]:
                inter = r(groupe[x]).intersected(r(groupe[y]))
                if inter.width() > 1 and inter.height() > 1:
                    res.append(f"chevauchement {x} × {y} ({inter.width()}×{inter.height()})")
    for nom, w in list(cartes_.items()) + list(feuilles.items()) + list(courbes.items()):
        mh = max(w.minimumSizeHint().height(), w.minimumHeight())
        if w.height() < mh:
            res.append(f"{nom} écrasé : {w.height()} < {mh} px")
    for nom, w in feuilles.items():
        if not r(c).contains(r(w)):
            res.append(f"{nom} sort de la carte Charge")
    for nom, w in courbes.items():
        if not r(a.carte_courbes).contains(r(w)):
            res.append(f"{nom} sort de la carte des courbes")
    for nom in ("g_bat", "g_w"):
        mini = theme.m("graph_hist_min" if nom == "g_bat" else "graph_min")
        if courbes[nom].height() < mini:
            res.append(f"{nom} sous sa hauteur du thème ({courbes[nom].height()} < {mini})")
    # la confirmation se voit avec Couper, dans la zone visible de la page (Aperçu non défilé)
    vue = QRect(QPoint(0, 0), p.size())
    defile = getattr(a, "defile", None)
    if defile is not None:
        vp = defile.viewport()
        vue = QRect(vp.mapTo(p, QPoint(0, 0)), vp.size())
    for nom in ("couper", "confirmer", "annuler"):
        if nom in feuilles and not vue.contains(r(feuilles[nom])):
            res.append(f"{nom} hors de la zone visible ({r(feuilles[nom])} hors de {vue})")
    # v2 : texte des 5 boutons entier (bords de la feuille de style déduits) et police du thème à toute taille
    attendue = theme.police("texte", theme.m("bouton_px"), 550 if not theme.est_vif() else 500)
    for nom in ("charger", "couper", "auto", "confirmer", "annuler"):
        b = dict(c.boutons, confirmer=c.b_confirmer, annuler=c.b_annuler)[nom]
        bords = 2 * (12 if b.property("genre") == "danger" else 14) + 2
        place = b.contentsRect().width() - bords
        besoin = QFontMetrics(b.font()).horizontalAdvance(b.text())
        if besoin > place:
            res.append(f"texte de {nom} coupé : {besoin} px pour {place} px ({b.font().pixelSize()} px)")
        if b.font() != attendue:
            res.append(f"police de {nom} : {b.font().pixelSize()} px / {b.font().pointSizeF()} pt, attendu "
                       f"{attendue.pixelSize()} px")
    return res


@pytest.mark.parametrize("nom_theme", ["pale", "vif"])
@pytest.mark.parametrize("taille", TAILLES, ids=[f"{l}x{h}" for l, h in TAILLES])
def test_apercu_aucun_chevauchement_confirmation_ouverte(qapp, nom_theme, taille):
    f = fenetre(qapp, nom_theme, taille)
    try:
        p = f.pages["batterie"]
        c = p.apercu.carte_charge
        poser_charge(p.suivi_charge, charge())
        c.boutons["couper"].click()
        attendre(qapp, lambda: False, 0.3)
        assert c.confirmation and c.b_confirmer.isVisible()
        assert constats_apercu(p) == []
    finally:
        fermer(qapp, f)


@pytest.mark.parametrize("echelle,tailles", [("1.25", "1093x614,960x600"), ("1.5", "960x600,1280x720")])
def test_apercu_aucun_chevauchement_a_125_et_150_pourcent(echelle, tailles):
    """QT_SCALE_FACTOR ne se change pas dans un processus déjà lancé : sonde dans un processus à part."""
    env = dict(os.environ, QT_SCALE_FACTOR=echelle, QT_QPA_PLATFORM="offscreen")
    r = subprocess.run([sys.executable, "-B", str(ICI / "sonde_C5_echelle.py"), tailles], env=env,
                       capture_output=True, text=True, timeout=240)
    assert r.returncode == 0, r.stderr[-3000:]
    res = json.loads(r.stdout.strip().splitlines()[-1])
    assert res and all(v == [] for v in res.values()), res


def test_apercu_defile_au_lieu_d_ecraser(qapp):
    """960×600 : la grille garde sa hauteur minimale (la zone défile) ; 1920×1080 : pas de défilement."""
    for taille, defile in (((960, 600), True), ((1920, 1080), False)):
        f = fenetre(qapp, "pale", taille)
        try:
            a = f.pages["batterie"].apercu
            assert a.grille.height() >= a.grille.minimumSizeHint().height()
            assert (a.defile.verticalScrollBar().maximum() > 0) == defile, taille
        finally:
            fermer(qapp, f)


@pytest.mark.parametrize("nom_theme", ["pale", "vif"])
def test_police_des_boutons_juste_apres_une_fenetre_d_une_autre_taille(qapp, nom_theme):
    """Variante du verdict v1 : la police dépendait de l'ordre des fenêtres (mode compact déjà posé par la fenêtre
    d'avant -> aucun signal -> police de l'appli restée). Deux fenêtres de suite, même mode compact."""
    for taille in ((1100, 650), (1280, 700), (1366, 768)):
        f = fenetre(qapp, nom_theme, taille)
        try:
            p = f.pages["batterie"]
            poser_charge(p.suivi_charge, charge())
            p.apercu.carte_charge.boutons["couper"].click()
            attendre(qapp, lambda: False, 0.2)
            assert [x for x in constats_apercu(p) if "police" in x or "coupé" in x] == [], taille
        finally:
            fermer(qapp, f)


# ================================================================== v3 : police de TOUS les cartes.Bouton
def constats_boutons(f, page, vue):
    """Chaque cartes.Bouton visible de la page : police du thème, texte entier (bords de la feuille de style
    déduits) ou volontairement élidé (finit par « … »)."""
    from app3.ui.cartes import Bouton
    from app3.page_reglages import CaseACocher
    from app3.page_sites import BoutonJour
    attendue = theme.police("texte", theme.m("bouton_px"), 550 if not theme.est_vif() else 500)
    res = []
    # v4 : les deux autres boutons du thème qui posent la police des boutons (case à cocher, jour)
    for b in page.findChildren(CaseACocher) + page.findChildren(BoutonJour):
        if not b.isVisible():
            continue
        nom = f"{vue} {type(b).__name__} « {b.text()} »"
        if b.font() != attendue:
            res.append(f"{nom} : police {b.font().pixelSize()} px / {round(b.font().pointSizeF(), 2)} pt "
                       f"(attendu {attendue.pixelSize()} px)")
        bords = (18 + 10 + 4) if isinstance(b, CaseACocher) else 30
        besoin = QFontMetrics(b.font()).horizontalAdvance(b.text())
        if besoin > b.width() - bords:
            res.append(f"{nom} : texte coupé, {besoin} px pour {b.width() - bords} px")
    for b in page.findChildren(Bouton):
        if not b.isVisible():
            continue
        nom = f"{vue} « {b.text()} »"
        if b.font() != attendue:
            res.append(f"{nom} : police {b.font().pixelSize()} px / {round(b.font().pointSizeF(), 2)} pt "
                       f"(attendu {attendue.pixelSize()} px)")
        if b.text().endswith("…"):
            continue
        from app3.ui import cartes as _c
        bords = _c.bords_bouton(b) if hasattr(_c, "bords_bouton") else \
            2 * (12 if b.property("genre") == "danger" else 14) + 2
        icone = (b.iconSize().width() + 4) if not b.icon().isNull() else 0
        besoin = QFontMetrics(b.font()).horizontalAdvance(b.text()) + icone
        place = b.contentsRect().width() - bords
        if besoin > place:
            res.append(f"{nom} : texte coupé, {besoin} px pour {place} px")
    # un bouton élargi ne doit ni en recouvrir un autre ni sortir de la page (repère de la PAGE)
    # partie réellement visible (une ligne défilée hors de sa zone n'est pas « sous » le bouton voisin)
    vus = [(b, b.visibleRegion().boundingRect().translated(b.mapTo(page, QPoint(0, 0))))
           for b in page.findChildren(Bouton) if b.isVisible() and b.window() is page.window()]
    vus = [(b, r) for b, r in vus if not r.isEmpty()]
    for i, (b1, r1) in enumerate(vus):
        if r1.right() > page.width() + 1:
            res.append(f"{vue} « {b1.text()} » sort de la page ({r1.right()} > {page.width()})")
        for b2, r2 in vus[i + 1:]:
            x = r1.intersected(r2)
            if x.width() > 1 and x.height() > 1:
                res.append(f"{vue} « {b1.text()} » recouvre « {b2.text()} » ({x.width()}×{x.height()})")
    return res


def test_police_de_tous_les_boutons_de_chaque_onglet(qapp, monkeypatch):
    """Vraie fenêtre, chaque onglet et sous-onglet, pâle et vif, 5 tailles À LA SUITE dans le même processus
    (le mode compact reste posé d'une fenêtre à l'autre : c'est le cas qui laissait la police de l'appli)."""
    import app3.page_terminal as PT
    from app3.terminal import ssh
    import test_tailscale_systeme as TS
    morte = ssh.Cible("127.0.0.1", port_ferme(), "essai", ("/nonexistent",), "/nonexistent", ssh.KeyringMemoire())
    monkeypatch.setattr(PT, "cible_par_defaut", lambda conf=None: morte)
    constats = []
    for nom_theme in ("pale", "vif"):
        for taille in ((960, 600), (1100, 650), (1280, 700), (1366, 768), (1920, 1080)):
            f = fenetre(qapp, nom_theme, taille)
            f.acces._faire = TS.FauxRelais()
            try:
                for cle, page in f.pages.items():
                    f.aller(cle, anime=False)
                    sous = getattr(page, "sous", None)
                    cles_sous = list(getattr(sous, "boutons", {}) or {}) or [None]
                    for k in cles_sous:
                        if k is not None:
                            sous.choisir(k)
                            if hasattr(page, "montrer"):
                                try:
                                    page.montrer(k)
                                except TypeError:
                                    pass
                        attendre(qapp, lambda: False, 0.15)
                        vue = f"{nom_theme} {taille[0]}x{taille[1]} {cle}" + (f"/{k}" if k else "")
                        constats += constats_boutons(f, page, vue)
            finally:
                f.arreter_connexion() if hasattr(f, "arreter_connexion") else None
                fermer(qapp, f)
    assert constats == [], f"{len(constats)} constats :\n" + "\n".join(constats[:60])


def test_police_des_boutons_apres_changement_de_theme_puis_repolish(qapp):
    """v4 : fenêtre ouverte en pâle, thème changé (Réglages), puis un nouveau polish (propriété changée,
    re-parentage) : la feuille de style remettait la police du thème D'AVANT (Plus Jakarta Sans en vif) aux cases à
    cocher (Réglages) et aux jours (Sites) ; cartes.Bouton est couvert par la même garde."""
    from PySide6.QtWidgets import QWidget
    from app3.page_reglages import CaseACocher
    from app3.page_sites import BoutonJour
    from app3.ui.cartes import Bouton
    f = fenetre(qapp, "pale", (1366, 768))
    try:
        for th in ("vif", "pale", "vif"):
            theme.appliquer(qapp, th)
            attendre(qapp, lambda: False, 0.2)
            attendue = theme.police("texte", theme.m("bouton_px"), 550 if not theme.est_vif() else 500)
            ws = f.findChildren(CaseACocher) + f.findChildren(BoutonJour) + f.findChildren(Bouton)
            assert len(f.findChildren(CaseACocher)) >= 1 and len(f.findChildren(BoutonJour)) >= 7
            for w in ws:
                w.style().unpolish(w)
                w.style().polish(w)
            for w in f.findChildren(CaseACocher) + f.findChildren(BoutonJour):
                parent, h = w.parentWidget(), QWidget()
                w.setParent(h)
                w.setParent(parent)
                h.deleteLater()
            faux = sorted({f"{type(w).__name__} {w.font().family()} {w.font().pixelSize()} px" for w in ws
                           if w.font() != attendue})
            assert faux == [], (th, attendue.family(), faux)
    finally:
        fermer(qapp, f)


def constats_largeur(f, vue):
    """v5 : aucune page plus large que sa zone visible ; bord droit de chaque carte ≤ largeur de fenêtre − 8 px."""
    from PySide6.QtWidgets import QScrollArea
    from app3.ui.cartes import Carte
    res = []
    for cle, page in f.pages.items():
        if not page.isVisible():
            continue
        for z in page.findChildren(QScrollArea):
            if z.isVisible() and z.widget() is not None and z.widget().width() > z.viewport().width():
                res.append(f"{vue} {cle} : zone {z.widget().width()} > vue {z.viewport().width()}")
        for c in page.findChildren(Carte):
            if c.isVisible() and not c.visibleRegion().isEmpty():
                droite = c.mapTo(f, QPoint(c.width(), 0)).x()
                if droite > f.width() - 8:
                    res.append(f"{vue} {cle} : carte « {getattr(c, 'titre', '')} » bord droit {droite} > "
                               f"{f.width() - 8}")
    return res


def parcourir(qapp, f, vue, verifier):
    res = []
    for cle, page in f.pages.items():
        f.aller(cle, anime=False)
        sous = getattr(page, "sous", None)
        for k in list(getattr(sous, "boutons", {}) or {}) or [None]:
            if k is not None:
                sous.choisir(k)
                if hasattr(page, "montrer"):
                    try:
                        page.montrer(k)
                    except TypeError:
                        pass
            attendre(qapp, lambda: False, 0.12)
            res += verifier(f, f"{vue} {cle}" + (f"/{k}" if k else ""))
    return res


def test_aucune_page_plus_large_que_sa_zone_visible(qapp, monkeypatch):
    """v5 (verdict v4) : toutes les pages et sous-onglets, pâle et vif, 960×600 et 1366×768, fenêtre ouverte
    directement ET après Réglages › Vif puis Réglages › Pâle (geste réel : sous_theme.choisir). v3/v4 : Réglages en
    vif à 960 faisait 980 px pour une vue de 950 (selon le chemin)."""
    import app3.page_terminal as PT
    from app3.terminal import ssh
    morte = ssh.Cible("127.0.0.1", port_ferme(), "essai", ("/nonexistent",), "/nonexistent", ssh.KeyringMemoire())
    monkeypatch.setattr(PT, "cible_par_defaut", lambda conf=None: morte)
    constats = []
    for taille in ((960, 600), (1366, 768)):
        for nom_theme in ("pale", "vif"):                      # ouverte directement
            f = fenetre(qapp, nom_theme, taille)
            try:
                constats += parcourir(qapp, f, f"direct {nom_theme} {taille[0]}", constats_largeur)
            finally:
                fermer(qapp, f)
        f = fenetre(qapp, "pale", taille, page="reglages")      # changement de thème par le geste de Louis
        try:
            for nom_theme in ("vif", "pale"):
                f.aller("reglages", anime=False)
                f.pages["reglages"].sous_theme.choisir(nom_theme)
                attendre(qapp, lambda: False, 0.4)
                assert theme.est_vif() == (nom_theme == "vif")
                constats += parcourir(qapp, f, f"choisi {nom_theme} {taille[0]}", constats_largeur)
                constats += [x for x in parcourir(qapp, f, f"choisi {nom_theme} {taille[0]}",
                                                   lambda f_, v: constats_boutons(f_, f_.pages[f_.courant], v))
                             if "police" in x or "coupé" in x]
        finally:
            fermer(qapp, f)
    assert constats == [], f"{len(constats)} constats :\n" + "\n".join(constats[:40])


# ================================================================== molette sur les courbes quand la page défile
def molette(w, pos, dy, ctrl=False):
    mod = Qt.KeyboardModifier.ControlModifier if ctrl else Qt.KeyboardModifier.NoModifier
    ev = QWheelEvent(QPointF(pos), QPointF(w.mapToGlobal(pos)), QPoint(0, 0), QPoint(0, dy), Qt.MouseButton.NoButton,
                     mod, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(w, ev)


def courbes_remplies(a):
    from app3.ui.graphique import Serie
    m = time.time()
    pts = [(m - 86400 + i * 600, 50 + (i % 20)) for i in range(144)]
    a.g_bat.definir([Serie("Batterie", pts, "accent", "%", 0)], maintenant=m, debut=m - 86400, fin=m, ymin=0,
                    ymax=100)
    a.g_w.definir([Serie("Machine (batterie)", [(t, 5 + v / 20) for t, v in pts], "accent2", "W", 1)],
                  maintenant=m, debut=m - 86400, fin=m)


@pytest.mark.parametrize("nom_theme", ["pale", "vif"])
def test_molette_sur_les_courbes_fait_defiler_la_page_basse(qapp, nom_theme):
    """960×600 : courbes remplies, zoom poussé au maximum (Ctrl+molette), puis molette vers le bas SANS Ctrl sur le
    graphique (widget sous la souris, childAt) : la page défile, le zoom ne change pas. Ctrl+molette zoome sans
    faire défiler. 1920×1080 (rien à défiler) : la molette zoome comme avant."""
    f = fenetre(qapp, nom_theme, (960, 600))
    try:
        p = f.pages["batterie"]
        a = p.apercu
        courbes_remplies(a)
        attendre(qapp, lambda: False, 0.3)
        sb = a.defile.verticalScrollBar()
        assert sb.maximum() > 0 and sb.value() == 0
        assert a.legende.text().startswith("Ctrl+molette"), a.legende.text()
        g = a.g_bat
        centre = g.mapTo(p, g.rect().center())
        assert p.childAt(centre) is g
        for _ in range(30):                                     # zoom au maximum
            molette(g, g.rect().center(), 120, ctrl=True)
            attendre(qapp, lambda: False, 0.01)
        attendre(qapp, lambda: False, 0.4)
        assert sb.value() == 0, "Ctrl+molette zoome sans faire défiler"
        xlim = tuple(g.xlim)
        molette(g, g.rect().center(), -120)
        attendre(qapp, lambda: False, 0.4)
        assert sb.value() > 0, "molette vers le bas sur le graphique : la page défile"
        assert tuple(g.xlim) == xlim, "et le zoom ne bouge pas"
    finally:
        fermer(qapp, f)
    f = fenetre(qapp, nom_theme, (1920, 1080))
    try:
        a = f.pages["batterie"].apercu
        courbes_remplies(a)
        attendre(qapp, lambda: False, 0.3)
        assert a.defile.verticalScrollBar().maximum() == 0 and a.legende.text().startswith("molette : zoom")
        xlim = tuple(a.g_bat.xlim)
        molette(a.g_bat, a.g_bat.rect().center(), 120)
        attendre(qapp, lambda: False, 0.4)
        assert tuple(a.g_bat.xlim) != xlim, "sans défilement possible, la molette zoome"
    finally:
        fermer(qapp, f)


# ================================================================== 2. alertes : graves d'abord, « (+K) », infobulle
def test_alertes_triees_graves_d_abord_detail_et_repli():
    assert PB.alertes_triees(charge()) == [(GRAVE1, True), (GRAVE2, True), (MINEURE, False)]
    assert PB.alertes_triees(charge(detail=False)) == [(GRAVE1, True), (GRAVE2, True), (MINEURE, False)], \
        "relais sans alertes_detail : repli sur les motifs"
    assert PB.alertes_triees(charge(alertes=())) == []


@pytest.mark.parametrize("nom_theme", ["pale", "vif"])
@pytest.mark.parametrize("largeur", [300, 420, 700])
def test_grave_jamais_cachee_derriere_une_mineure(qapp, nom_theme, largeur):
    """Une mineure LONGUE reçue en premier + 2 graves : la 1re ligne est une grave, en rouge ; « (+1) » visible ;
    liste complète en infobulle (v0 : la mineure prenait les 2 lignes, aucune grave visible)."""
    theme.appliquer(qapp, nom_theme)
    try:
        s = PB.SuiviCharge(None, None)
        c = PB.CarteCharge(s)
        c.resize(largeur + 200, 400)
        c.show()
        c.alertes.resize(largeur, c.alertes.height())
        poser_charge(s, charge())
        lignes = c.alertes.lignes(largeur)
        assert len(lignes) == PB.CHARGE_LIGNES_ALERTES
        assert lignes[0].startswith("⚠ Prise éteinte SANS"), lignes
        assert lignes[1].startswith("⚠ Batterie à 4"), lignes
        assert lignes[-1].endswith("(+1)"), lignes
        roles = [r for _l, r in c.alertes.lignes_roles(largeur)]
        assert roles == ["danger_txt", "danger_txt"], roles
        bulle = c.alertes.toolTip()
        assert bulle.count("⚠") == 3 and bulle.index(GRAVE1) < bulle.index(MINEURE), bulle
        # une seule mineure : rôle « attention », pas de « (+K) »
        poser_charge(s, charge(alertes=(MINEURE,)))
        assert not c.alertes.lignes(largeur)[-1].endswith(")") or "(+" not in c.alertes.lignes(largeur)[-1]
        assert c.alertes.role == "att_txt"
        poser_charge(s, charge(alertes=()))
        assert c.alertes.lignes(largeur) == ["Aucune alerte"] and c.alertes.role == "doux"
        c.close()
        c.deleteLater()
    finally:
        theme.appliquer(qapp, "pale")


def test_alertes_hauteur_fixe_quel_que_soit_le_nombre(qapp):
    s = PB.SuiviCharge(None, None)
    c = PB.CarteCharge(s)
    c.resize(560, 400)
    c.show()
    h = c.alertes.height()
    for al in ((), (MINEURE,), (MINEURE, GRAVE1), (MINEURE, GRAVE1, GRAVE2), tuple(f"alerte {i} " * 50
                                                                                  for i in range(12))):
        poser_charge(s, charge(alertes=al))
        attendre(qapp, lambda: False, 0.02)
        assert c.alertes.height() == h
        assert len(c.alertes.lignes()) <= PB.CHARGE_LIGNES_ALERTES
    assert c.alertes.lignes()[-1].endswith("(+10)")
    c.close()


# ================================================================== 3. Échap
def echap(qapp, w):
    QApplication.sendEvent(w, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    QApplication.sendEvent(w, QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    attendre(qapp, lambda: False, 0.1)


@pytest.mark.parametrize("nom_theme", ["pale", "vif"])
def test_echap_annule_la_confirmation_de_la_carte_charge(qapp, nom_theme):
    f = fenetre(qapp, nom_theme, (1366, 768))
    try:
        p = f.pages["batterie"]
        c = p.apercu.carte_charge
        poser_charge(p.suivi_charge, charge(alertes=()))
        c.boutons["couper"].click()
        assert c.confirmation and c.b_confirmer.isVisible()
        c.boutons["couper"].setFocus(Qt.FocusReason.MouseFocusReason)
        echap(qapp, QApplication.focusWidget() or f)
        assert not c.confirmation and not c.b_confirmer.isVisible() and f.courant == "batterie"
        assert p.annuler_confirmation() is False, "rien à annuler : False (Échap continue son chemin)"
    finally:
        fermer(qapp, f)


@pytest.mark.parametrize("nom_theme", ["pale", "vif"])
def test_echap_annule_la_confirmation_du_coffre(qapp, nom_theme):
    from app3 import page_systeme as PS
    f = fenetre(qapp, nom_theme, (1366, 768), page="systeme")
    try:
        p = f.pages["systeme"]
        p.montrer("coffre")
        assert attendre(qapp, lambda: any(l.isVisible() for l in p.findChildren(PS.LigneCoffre)), 5)
        ligne = next(l for l in p.findChildren(PS.LigneCoffre) if l.isVisible())
        ligne.b_suppr.setEnabled(True)
        ligne.b_suppr.click()
        assert ligne.confirmation and ligne.b_confirmer.isVisible()
        ligne.b_suppr.setFocus(Qt.FocusReason.MouseFocusReason)
        echap(qapp, QApplication.focusWidget() or f)
        assert not ligne.confirmation and not ligne.b_confirmer.isVisible() and ligne.b_suppr.texte == "Supprimer"
        assert f.courant == "systeme" and p.annuler_confirmation() is False
    finally:
        fermer(qapp, f)


# ================================================================== 4. Terminal : double-clic = une tentative
def _souris(top, typ, pos):
    w = top.childAt(pos) or top
    btn = Qt.MouseButton.LeftButton
    btns = btn if typ != QEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton
    QApplication.sendEvent(w, QMouseEvent(typ, QPointF(w.mapFrom(top, pos)), QPointF(top.mapToGlobal(pos)), btn,
                                          btns, Qt.KeyboardModifier.NoModifier))
    return w


def port_ferme():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def terminal_echec_rapide(qapp, monkeypatch, tmp_path):
    """Page Terminal visant un port FERMÉ (connexion refusée tout de suite) ; compte les tentatives réelles."""
    from app3.page_terminal import PageTerminal
    from app3.terminal import ssh
    from app3.terminal.sessions import Sessions
    from PySide6.QtWidgets import QWidget
    tentatives = []
    vrai = ssh.Session._connecter

    def compte(self, *a, **k):
        tentatives.append(time.monotonic())
        return vrai(self, *a, **k)
    monkeypatch.setattr(ssh.Session, "_connecter", compte)
    theme.appliquer(qapp, "pale")
    cible = ssh.Cible("127.0.0.1", port_ferme(), "essai", (str(tmp_path / "aucune_cle"),), str(tmp_path / "hotes"),
                      ssh.KeyringMemoire())
    g = Sessions()
    hote = QWidget()
    hote.resize(1310, 700)
    p = PageTerminal({}, gestion=g, cible=cible, parent=hote)
    p.setGeometry(0, 0, 1310, 700)
    hote.show()
    attendre(qapp, lambda: p.vue.isVisible(), 2)
    yield hote, p, tentatives
    g.tout_fermer()
    hote.close()
    hote.deleteLater()
    attendre(qapp, lambda: False, 0.1)


def test_double_clic_connecter_echec_rapide_une_seule_tentative(qapp, terminal_echec_rapide):
    """Sonde réelle (press, release, 120 ms, press, dblclick, release à childAt) : la 1re tentative échoue AVANT le
    2e appui et le bouton redevient « Reconnecter » sous la souris ; le 2e clic du double-clic ne relance rien.
    v0 : 2 tentatives."""
    hote, p, tentatives = terminal_echec_rapide
    b = p.b_connecter
    pos = b.mapTo(hote, b.rect().center())
    assert _souris(hote, QEvent.Type.MouseButtonPress, pos) is b, "childAt vise bien Connecter"
    _souris(hote, QEvent.Type.MouseButtonRelease, pos)
    attendre(qapp, lambda: False, 0.12)
    assert p.session.etat == "erreur" and b.texte == "Reconnecter" and b.isEnabled(), \
        ("la 1re tentative doit avoir échoué avant le 2e appui", p.session.etat, p.session.message)
    _souris(hote, QEvent.Type.MouseButtonPress, pos)
    _souris(hote, QEvent.Type.MouseButtonDblClick, pos)
    _souris(hote, QEvent.Type.MouseButtonRelease, pos)
    attendre(qapp, lambda: False, 0.5)
    assert len(tentatives) == 1, f"{len(tentatives)} tentatives pour UN double-clic"
    assert b.mapTo(hote, QPoint(0, 0)) == pos - b.rect().center(), "rien ne bouge"
    # un clic séparé, plus tard, réessaie bien (Louis peut toujours réessayer)
    _souris(hote, QEvent.Type.MouseButtonPress, pos)
    _souris(hote, QEvent.Type.MouseButtonRelease, pos)
    assert attendre(qapp, lambda: len(tentatives) == 2 and p.session.etat == "erreur", 3), len(tentatives)


def test_double_clic_sequence_qt_sans_2e_appui_une_seule_tentative(qapp, terminal_echec_rapide):
    """Ce que Qt envoie vraiment sous Windows : press, release, dblclick (à la place du 2e press), release."""
    hote, p, tentatives = terminal_echec_rapide
    b = p.b_connecter
    pos = b.mapTo(hote, b.rect().center())
    _souris(hote, QEvent.Type.MouseButtonPress, pos)
    _souris(hote, QEvent.Type.MouseButtonRelease, pos)
    attendre(qapp, lambda: False, 0.12)
    assert p.session.etat == "erreur"
    _souris(hote, QEvent.Type.MouseButtonDblClick, pos)
    _souris(hote, QEvent.Type.MouseButtonRelease, pos)
    attendre(qapp, lambda: False, 0.5)
    assert len(tentatives) == 1, f"{len(tentatives)} tentatives pour UN double-clic"


def test_clavier_espace_sur_connecter_marche_toujours(qapp, terminal_echec_rapide):
    hote, p, tentatives = terminal_echec_rapide
    p.b_connecter.setFocus()
    for typ in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(p.b_connecter, QKeyEvent(typ, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " "))
    assert attendre(qapp, lambda: len(tentatives) == 1, 3)


# ================================================================== 5. contraste de la note du terminal
def contraste(a, b):
    def lum(c):
        def canal(v):
            v = v / 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * canal(c.red()) + 0.7152 * canal(c.green()) + 0.0722 * canal(c.blue())
    l1, l2 = sorted((lum(a), lum(b)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


@pytest.mark.parametrize("nom_theme", ["pale", "vif"])
def test_note_du_terminal_contraste_4_5(qapp, nom_theme, terminal_echec_rapide):
    hote, p, _t = terminal_echec_rapide
    theme.appliquer(qapp, nom_theme)
    try:
        p._noter("« Terminal » laissée sur le serveur : Sessions du serveur… la retrouve.")
        fond = theme.c("surface") if theme.est_vif() else theme.c("fond")
        r = contraste(theme.c(p.l_aide.role), fond)
        assert r >= 4.5, (p.l_aide.role, round(r, 2))
    finally:
        theme.appliquer(qapp, "pale")
