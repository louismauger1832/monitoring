"""Tests de l'onglet Processus (J3 lot P, corrigé au J3 v2). Deux parties :
  - hors ligne : faux transport (réponses du contrat v3 écrites à la main) passé au client commun requetes.Acces ->
    règles de la page (règle d'ordre commune, 2 clics à deux endroits, double-clic sans effet, raison des refus telle
    quelle, root grisé, aucune demande onglet caché, réseau hors du fil Qt) ;
  - sur le banc (relais d'essai de ~/essais/mv3s, jeton de TEST, RELAIS_ARRET_ESSAI=cible_essai) : vraie liste,
    vraie fiche, vrai arrêt d'un processus d'essai, vrais 403 / 409.
"""
import threading
import time

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from conftest import attendre
from app3 import client, requetes
from app3 import page_processus as PP
from app3.etat import Etat
from app3.ui import theme

T0 = 1798100000


def proc(pid, nom, cpu=0.0, ram=10.0, user="louis", groupe="autres", unite="session-2.scope", debut=None):
    return {"pid": pid, "ppid": 1, "nom": nom, "user": user, "etat": "S", "cpu": cpu, "ram_mo": ram, "fils": 1,
            "debut": debut if debut is not None else T0 - pid, "duree_s": 100 + pid, "unite": unite,
            "groupe": groupe}


class FauxRelais:
    """Transport factice : réponses par route ; note chaque appel (méthode, chemin, corps, fil)."""

    def __init__(self):
        self.liste = []
        self.appels = []
        self.reponse_arret = (200, {"ok": True, "pid": 0, "nom": "x", "signal": "SIGTERM", "duree_s": 0.3,
                                    "message": "arrêté (SIGTERM)"})
        self.arretable = True

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        self.appels.append((methode, chemin, corps, threading.current_thread() is threading.main_thread()))
        if chemin == "/v3/processus" or chemin.startswith("/v3/processus?base="):   # réponse complète (permis)
            return 200, {"t": T0, "nb": len(self.liste), "cpu_total_pct": 12.0, "processus": list(self.liste)}, 100
        if chemin.endswith("/arreter"):
            return self.reponse_arret[0], dict(self.reponse_arret[1]), 10
        if chemin.startswith("/v3/processus/"):
            pid = int(chemin.rsplit("/", 1)[1])
            p = next((x for x in self.liste if x["pid"] == pid), None)
            if p is None:
                return 404, {"erreur": f"Processus {pid} introuvable (terminé ?)"}, 10
            return 200, dict(p, lignee=[{"pid": 1, "nom": "systemd"}], parent={"pid": 1, "nom": "systemd"},
                             enfants=[], nb_enfants=0, arretable=self.arretable and p["user"] != "root",
                             raison_refus=None if self.arretable else "sshd n'est jamais arrêté depuis Monitoring"), 10
        if chemin.startswith("/v3/historique"):
            return 200, {"t": [T0 - 120, T0 - 60], "cpu": [3.0, 4.0], "ram_mo": [50.0, 52.0], "v": [10.0, 20.0],
                         "max": [30.0, 40.0]}, 10
        if chemin.startswith("/v3/evenements"):
            ev = [{"t": T0 - 600, "type": "proc_debut", "sujet": "chromium",
                   "detail": {"pid": 77, "unite": "terminal.service", "parent": "node"}},
                  {"t": T0 - 300, "type": "pic", "sujet": "cc1plus",
                   "detail": {"debut": T0 - 300, "fin": T0 - 250, "duree_s": 50, "cpu_max": 99.0,
                              "coupables": [{"pid": 88, "nom": "cc1plus", "part_pct": 70, "cpu_s": 60.0},
                                            {"pid": 89, "nom": "chromium", "part_pct": 20, "cpu_s": 12.0}]}},
                  {"t": T0 - 100, "type": "proc_fin", "sujet": "chromium",
                   "detail": {"pid": 77, "duree_s": 500, "cpu_max": 40.0}}]
            return 200, {"nb": 3, "tronque": False, "evenements": ev}, 10
        return 404, {"erreur": "Route inconnue"}, 0


@pytest.fixture
def page(qapp):
    theme.appliquer(qapp, "pale")
    faux = FauxRelais()
    acces = requetes.Acces(lambda: ("127.0.0.1:1", "jeton-de-test"), faire_=faux)
    p = PP.PageProcessus(Etat(), {}, acces=acces, horloge=lambda: T0)
    p.resize(1300, 640)
    p.faux = faux
    yield p
    p.hide()
    p.deleteLater()


def montrer(qapp, page, liste):
    page.faux.liste = liste
    page.show()
    assert attendre(qapp, lambda: page.releve is not None and not page.acces.en_vol("liste"), 5)


def relever(qapp, page, liste):
    page.faux.liste = liste
    n = page.nb_releves
    assert attendre(qapp, lambda: not page.acces.en_vol("liste"), 5)
    page.demander_liste()
    assert attendre(qapp, lambda: page.nb_releves > n, 5)


def entrer(w):
    QApplication.sendEvent(w, QEnterEvent(QPointF(5, 40), QPointF(5, 40), QPointF(5, 40)))


def sortir(w):
    QApplication.sendEvent(w, QEvent(QEvent.Type.Leave))


def ordre(page):
    return [l["cellules"]["nom"] for l in page.tableau.lignes]


# ------------------------------------------------------------------ hors ligne
def test_regle_ordre_gelee_souris_dessus(qapp, page):
    """Règle 2 (commune) : souris sur la liste -> valeurs sur place, nouveau EN BAS, terminé grisé à sa place ;
    souris dehors -> reclassé au relevé suivant, terminés retirés ; clic d'en-tête -> tri complet."""
    montrer(qapp, page, [proc(10, "a", 50), proc(11, "b", 10), proc(12, "c", 5)])
    assert ordre(page) == ["a", "b", "c"]
    entrer(page.tableau)
    relever(qapp, page, [proc(10, "a", 1), proc(11, "b", 90), proc(13, "nouveau", 99)])
    assert ordre(page) == ["a", "b", "c", "nouveau"], "souris dessus : rien ne bouge, le nouveau va en bas"
    lignes = {l["cellules"]["nom"]: l for l in page.tableau.lignes}
    assert lignes["c"]["gris"] and lignes["c"]["cellules"]["duree"] == "terminé"
    assert lignes["b"]["cellules"]["cpu"] == "90,0", "la valeur change sur place"
    sortir(page.tableau)
    relever(qapp, page, [proc(10, "a", 1), proc(11, "b", 90), proc(13, "nouveau", 99)])
    assert ordre(page) == ["nouveau", "b", "a"], "souris dehors : reclassé, le terminé est retiré"
    page.demander_tri("cpu")       # clic d'en-tête : même colonne -> sens inversé
    assert ordre(page) == ["a", "b", "nouveau"]
    page.demander_tri("nom")
    assert ordre(page) == ["a", "b", "nouveau"]


def test_pic_en_tete_en_deux_releves_et_ecart_minimal(qapp, page):
    """Critère du verdict P3 : souris dehors, un pic arrive en ligne 1 en au plus 2 relevés ; un bruit de moins de
    5 points (ECART_ORDRE) ne fait rien bouger ; un nouveau processus est classé selon SA valeur (bogue l.1022 : il était trié
    avant que sa valeur soit connue)."""
    base = [proc(i, f"p{i}", 40 - i) for i in range(1, 40)]
    montrer(qapp, page, base)
    assert ordre(page)[:3] == ["p1", "p2", "p3"]
    bruit = [dict(p, cpu=p["cpu"] + (1.5 if p["pid"] % 2 == 0 else -1.5)) for p in base]
    relever(qapp, page, bruit)
    assert ordre(page)[:5] == ["p1", "p2", "p3", "p4", "p5"], "écart minimal : le bruit ne fait rien sauter"
    pic = [dict(p, cpu=95.0) if p["pid"] == 37 else p for p in bruit]
    relever(qapp, page, pic)
    if ordre(page)[0] != "p37":
        relever(qapp, page, pic)
    assert ordre(page)[0] == "p37", "le pic est en ligne 1 en au plus 2 relevés"
    relever(qapp, page, pic + [proc(60, "neuf", 80.0)])
    assert ordre(page)[:2] == ["p37", "neuf"], "un nouveau est classé selon sa propre valeur"


def test_double_clic_sur_arreter_n_envoie_rien(qapp, page):
    """Sonde du relecteur J3 : deux clics à 120 ms au même endroit = 0 POST (le 2e tombe sur « Annuler »)."""
    montrer(qapp, page, [proc(10, "cible", 50), proc(11, "autre", 10)])
    page.choisir((10, T0 - 10))
    assert attendre(qapp, lambda: page.fiche_donnees is not None, 5)
    b = page.fiche.b_arreter
    geo = b.geometry()
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    assert page.fiche.b_confirmer.isVisible() and b.texte == "Annuler" and b.geometry() == geo, \
        "1er clic : « Annuler » au même endroit, « Confirmer l'arrêt » ailleurs"
    assert not page.fiche.b_confirmer.geometry().intersects(geo)
    QTest.mouseClick(b, Qt.MouseButton.LeftButton, delay=120)
    attendre(qapp, lambda: False, 0.5)
    assert not [a for a in page.faux.appels if a[1].endswith("/arreter")], "un double-clic n'arrête rien"
    assert page.arret is None and b.texte == "Arrêter" and not page.fiche.b_confirmer.isVisible()


def test_ligne_sous_la_souris_ne_bouge_pas(qapp, page):
    """Le geste de Louis : souris posée sur une ligne pendant que les relevés arrivent -> même processus dessous."""
    montrer(qapp, page, [proc(i, f"p{i}", 100 - i) for i in range(1, 30)])
    entrer(page.tableau)
    y = page.tableau.y_de(5) + 5
    page.tableau.mouseMoveEvent(QMouseEvent(QMouseEvent.Type.MouseMove, QPointF(50, y), QPointF(50, y),
                                            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                            Qt.KeyboardModifier.NoModifier))
    avant = page.tableau.lignes[page.tableau.ligne_a(y)]["cle"]
    for k in range(5):            # les CPU s'inversent complètement
        relever(qapp, page, [proc(i, f"p{i}", i * (k + 2)) for i in range(1, 30)])
        assert page.tableau.lignes[page.tableau.ligne_a(y)]["cle"] == avant
    page.tableau.mousePressEvent(QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(50, y), QPointF(50, y),
                                             Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                             Qt.KeyboardModifier.NoModifier))
    assert page.selection == avant


def test_arret_en_deux_clics_avec_nom_et_debut(qapp, page):
    montrer(qapp, page, [proc(10, "cible", 50), proc(11, "autre", 10)])
    cle = (10, T0 - 10)
    page.choisir(cle)
    assert attendre(qapp, lambda: page.fiche_donnees is not None, 5)
    assert page.fiche.b_arreter.isEnabled()
    page.fiche.b_arreter.click()
    qapp.processEvents()
    assert not [a for a in page.faux.appels if a[1].endswith("/arreter")], "1er clic : rien n'est envoyé"
    assert page.fiche.b_arreter.texte == "Annuler" and page.fiche.b_confirmer.isVisible()
    assert "cible (PID 10)" in page.fiche.message.text()
    page.faux.reponse_arret = (200, {"ok": True, "pid": 10, "nom": "cible", "signal": "SIGTERM", "duree_s": 0.3,
                                     "message": "arrêté (SIGTERM)"})
    page.fiche.b_confirmer.click()
    assert attendre(qapp, lambda: page.fiche.message.role == "ok_txt", 5)
    posts = [a for a in page.faux.appels if a[1].endswith("/arreter")]
    assert posts == [("POST", "/v3/processus/10/arreter", {"nom": "cible", "debut": T0 - 10}, False)]
    assert "arrêté (SIGTERM)" in page.fiche.message.text()
    assert cle in page._termines


def test_confirmation_annulee_si_la_selection_change(qapp, page):
    montrer(qapp, page, [proc(10, "cible", 50), proc(11, "autre", 10)])
    page.choisir((10, T0 - 10))
    assert attendre(qapp, lambda: page.fiche_donnees is not None, 5)
    page.fiche.b_arreter.click()
    assert page.arret is not None
    page.choisir((11, T0 - 11))
    assert page.arret is None and page.fiche.b_arreter.texte == "Arrêter"
    assert attendre(qapp, lambda: page.fiche_donnees is not None, 5)
    page.fiche.b_arreter.click()               # 1er clic sur le nouveau : toujours rien d'envoyé
    qapp.processEvents()
    assert not [a for a in page.faux.appels if a[1].endswith("/arreter")]


@pytest.mark.parametrize("code,texte", [(403, "Arrêt refusé : sshd n'est jamais arrêté depuis Monitoring"),
                                        (409, "Le PID 10 a été réutilisé par un autre programme : liste à relire")])
def test_raison_du_refus_telle_que_le_relais_la_donne(qapp, page, code, texte):
    montrer(qapp, page, [proc(10, "cible", 50)])
    page.choisir((10, T0 - 10))
    assert attendre(qapp, lambda: page.fiche_donnees is not None, 5)
    page.faux.reponse_arret = (code, {"erreur": texte})
    page.fiche.b_arreter.click()
    page.fiche.b_confirmer.click()
    assert attendre(qapp, lambda: page.fiche.message.role == "danger_txt", 5)
    assert page.fiche.message.text() == texte


def test_refus_annonce_par_la_fiche(qapp, page):
    montrer(qapp, page, [proc(10, "sshd", 1)])
    page.faux.arretable = False
    page.choisir((10, T0 - 10))
    assert attendre(qapp, lambda: page.fiche_donnees is not None, 5)
    assert not page.fiche.b_arreter.isEnabled()
    assert "sshd n'est jamais arrêté" in page.fiche.message.text()


def test_root_a_part_et_arret_grise(qapp, page):
    montrer(qapp, page, [proc(10, "bash", 5), proc(1, "systemd", 1, user="root", groupe="systeme")])
    assert ordre(page) == ["bash"], "Utilisateur : pas de root"
    page.sous.choisir("root")
    assert ordre(page) == ["systemd"]
    page.choisir((1, T0 - 1))
    assert attendre(qapp, lambda: page.fiche_donnees is not None, 5)
    assert not page.fiche.b_arreter.isEnabled()
    assert page.fiche.message.text() == PP.TEXTE_ROOT
    page.fiche.b_arreter.click()
    qapp.processEvents()
    assert not [a for a in page.faux.appels if a[1].endswith("/arreter")]


def test_aucune_demande_onglet_cache_et_reseau_hors_fil(qapp, page):
    montrer(qapp, page, [proc(10, "a", 1)])
    page.hide()
    n = len(page.faux.appels)
    page.tic()
    assert not page._minuteur.isActive()
    t = time.monotonic() + 2.5
    while time.monotonic() < t:
        qapp.processEvents()
        time.sleep(0.05)
    assert len(page.faux.appels) == n, "onglet caché : aucune demande"
    assert all(not dans_fil_qt for *_x, dans_fil_qt in page.faux.appels), "le réseau ne passe jamais dans le fil Qt"


def test_une_seule_demande_en_vol_par_sorte(qapp):
    bloque = threading.Event()
    recus = []

    def lent(*a):
        bloque.wait(3)
        return 200, {"processus": []}, 0
    a = requetes.Acces(lambda: ("x", "y"), faire_=lent)
    assert a.lire("/v3/processus", lambda *r: recus.append(r), cle="liste") is not None
    assert a.lire("/v3/processus", lambda *r: recus.append(r), cle="liste") is None, "pas d'empilement"
    bloque.set()
    assert attendre(qapp, lambda: not a.en_vol("liste") and recus, 5)
    a.arreter()


def test_un_seul_client_reseau():
    """Verdict P6 : plus de Demandeur ni de requete() à part ; toutes les pages passent par requetes.Acces."""
    import pathlib
    import re
    app3 = pathlib.Path(PP.__file__).parent
    n = sum(len(re.findall(r"class Demandeur|def requete", f.read_text(encoding="utf-8"))) for f in app3.glob("*.py"))
    assert n == 0


def test_jeton_jamais_dans_un_message():
    try:
        requetes.faire("127.0.0.1:1", "JETON_SECRET_DE_TEST", "GET", "/v3/processus", delai=1)
        assert False, "le relais d'essai n'existe pas"
    except client.ErreurRelais as ex:
        assert "JETON_SECRET_DE_TEST" not in ex.message
    code, d = requetes.en_dict(None, None, "Relais injoignable (connexion refusée).")
    assert code == 0 and "JETON" not in str(d)


def test_historique_evenements_et_coupables(qapp, page):
    montrer(qapp, page, [proc(10, "a", 1)])
    page.sous.choisir("historique")
    assert attendre(qapp, lambda: page.hist["evenements"] is not None and len(page.tableau_ev.lignes) == 3, 5)
    assert [l["cellules"]["type"] for l in page.tableau_ev.lignes] == ["Arrêté", "Pic", "Démarré"]
    pic = page.tableau_ev.lignes[1]["cle"]
    page.tableau_ev.choisir(pic)
    assert [b.texte for b in page.boutons_coupables] == ["cc1plus · 70 %", "chromium · 20 %"]
    assert page.g_hist_cpu.xlim[0] <= T0 - 300 and page.g_hist_cpu.xlim[1] >= T0 - 250, "le graphique montre le pic"
    page.boutons_coupables[1].click()
    assert page.filtre.text() == "chromium"
    assert attendre(qapp, lambda: len(page.tableau_ev.lignes) == 3, 2), "démarrage, arrêt et pic de chromium"
    page.filtre.setText("cc1plus")
    assert [l["cellules"]["type"] for l in page.tableau_ev.lignes] == ["Pic"]
    assert len(page.g_hist_cpu.series) == 2 and page.g_hist_charge.series, "CPU réel + max, charge à part"
    page.choisir_periode(7 * 86400)
    assert attendre(qapp, lambda: any(f"de={T0 - 7 * 86400}" in a[1] for a in page.faux.appels), 3)


def test_formats():
    assert PP.duree_txt(59) == "59 s" and PP.duree_txt(3700) == "1 h 01" and PP.duree_txt(90000) == "1 j 1 h"
    assert PP.ram_txt(2048) == "2,0 Go" and PP.ram_txt(5.5) == "5,5 Mo" and PP.cpu_txt(None) == "—"


# ------------------------------------------------------------------ sur le banc
@pytest.fixture(scope="module")
def banc3(tmp_path_factory):
    from banc_j3 import BancJ3
    b = BancJ3(tmp_path_factory.mktemp("bancj3"))
    try:
        b.tout_lancer()
        yield b
    finally:
        b.arreter()


@pytest.fixture
def page_banc(qapp, banc3):
    theme.appliquer(qapp, "pale")
    p = PP.PageProcessus(Etat(), {"relais": banc3.url, "jeton": banc3.jeton})
    p.resize(1300, 640)
    p.show()
    assert attendre(qapp, lambda: p.releve is not None, 15)
    yield p
    p.hide()
    p.deleteLater()


def cle_nom(page, nom):
    return next(k for k in page._ordre if page._proc[k].get("nom") == nom and k not in page._termines)


def test_banc_liste_fiche_et_etiquette_claude(qapp, page_banc, banc3):
    p = page_banc
    k = cle_nom(p, "cible_essai")
    assert k[0] == banc3.cible
    assert p._proc[k]["groupe"] == "claude", "lancé depuis une session Claude : étiquette Claude"
    assert next(l for l in p.tableau.lignes if l["cle"] == k)["pilules"]["groupe"] == ("Claude", "accent")
    p.choisir(k)
    assert attendre(qapp, lambda: p.fiche_donnees is not None, 10)
    assert p.fiche_donnees.get("arretable") is True and p.fiche.b_arreter.isEnabled()
    assert "timeout" in p.fiche.lignes["lignee"].text()


def test_banc_403_et_409_du_vrai_relais(qapp, page_banc, banc3):
    p = page_banc
    k = cle_nom(p, "cible_essai")
    # 409 : la ligne croit à un autre début (PID réutilisé) -> le relais refuse, raison montrée telle quelle
    faux = (k[0], k[1] - 100)
    p._proc[faux] = dict(p._proc[k], debut=k[1] - 100)
    p._ordre.append(faux)
    p.choisir(faux)
    assert attendre(qapp, lambda: p.fiche_donnees is not None, 10)
    p.fiche_donnees = dict(p.fiche_donnees, arretable=True, _erreur=None)    # forcer l'essai du relais
    p._montrer_bouton()
    p.clic_arreter()
    p.clic_confirmer()
    assert attendre(qapp, lambda: p.fiche.message.role == "danger_txt", 15)
    assert p.fiche.message.text() == f"Le PID {k[0]} a été réutilisé par un autre programme : liste à relire"
    # 403 : un processus hors RELAIS_ARRET_ESSAI
    autre = next(c for c in p._ordre if p._proc[c].get("user") != "root" and p._proc[c].get("nom") == "bash")
    p.choisir(autre)
    assert attendre(qapp, lambda: p.fiche_donnees is not None, 10)
    assert not p.fiche.b_arreter.isEnabled() and "Arrêt impossible" in p.fiche.message.text()
    p.fiche_donnees = dict(p.fiche_donnees, arretable=True)
    p._montrer_bouton()
    p.clic_arreter()
    p.clic_confirmer()
    assert attendre(qapp, lambda: p.fiche.message.role == "danger_txt", 15)
    assert p.fiche.message.text().startswith("Arrêt refusé : "), p.fiche.message.text()


def test_banc_arret_reel_du_processus_d_essai(qapp, page_banc, banc3):
    p = page_banc
    k = cle_nom(p, "cible_essai")
    p.choisir(k)
    assert attendre(qapp, lambda: p.fiche_donnees is not None and p.fiche.b_arreter.isEnabled(), 10)
    p.fiche.b_arreter.click()
    p.fiche.b_confirmer.click()
    assert attendre(qapp, lambda: p.fiche.message.role in ("ok_txt", "danger_txt"), 20)
    assert p.fiche.message.role == "ok_txt", p.fiche.message.text()
    assert "arrêté" in p.fiche.message.text()
    assert attendre(qapp, lambda: not __import__("os").path.exists(f"/proc/{k[0]}/stat")
                    or "(cible_essai)" not in open(f"/proc/{k[0]}/stat").read(), 5), "le processus est bien arrêté"
    assert k in p._termines and not p.fiche.b_arreter.isEnabled()


def test_banc_historique(qapp, page_banc):
    p = page_banc
    p.sous.choisir("historique")
    p.choisir_periode(7 * 86400)
    assert attendre(qapp, lambda: p.hist["evenements"] is not None and p.g_hist_cpu.series
                    and p.g_hist_cpu.series[0].ts, 15)
    types = {l["cellules"]["type"] for l in p.tableau_ev.lignes}
    assert {"Démarré", "Arrêté", "Pic"} <= types
    assert all("SECRET" not in str(l) for l in p.tableau_ev.lignes), "aucune ligne de commande ne ressort"


def test_releve_ne_repeint_que_les_lignes_changees(qapp, page):
    """Coût au repos : un relevé identique ne repeint aucune ligne ; un CPU qui change ne repeint que sa ligne."""
    liste = [proc(i, f"p{i}", 30 - i) for i in range(1, 25)]
    montrer(qapp, page, liste)
    attendre(qapp, lambda: False, 0.3)
    n = page.tableau.nb_lignes_peintes
    relever(qapp, page, [dict(p) for p in liste])
    attendre(qapp, lambda: False, 0.3)
    assert page.tableau.nb_lignes_peintes == n, "rien n'a changé : rien n'est repeint"
    liste2 = [dict(p) for p in liste]
    liste2[3]["cpu"] += 1.0                      # sous l'écart minimal : la ligne garde sa place
    relever(qapp, page, liste2)
    attendre(qapp, lambda: False, 0.3)
    assert page.tableau.nb_lignes_peintes - n == 1, "seule la ligne changée est repeinte"
