"""Tests de l'onglet Sites (J4 lot A1). Deux parties :
  - hors ligne : faux transport (réponses du contrat écrites à la main) passé au client commun requetes.Acces, état
    du flux posé dans etat.Etat -> règles de la page (ordre fixe, boutons immobiles, 2 clics à deux endroits,
    double-clic = 0 action, refus tel quel, cloud sans pause, hors ligne, aucune demande onglet caché, réseau hors du
    fil Qt, programmation, logs, incidents) ;
  - sur le banc J4 (tests_appli3/banc_j4.py : arbre fusionné J4 + gardiens d'essai, faux systemctl, jeton de TEST) :
    vraie pause gelée avec heure de fin, reprise, éteint durable puis allumage, vrais 403 / 409 affichés tels quels,
    double-clic sans ordre déposé, programmation (ajout, suspension, suppression), logs, incidents.
"""
import json
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest

from conftest import attendre
from app3 import page_sites as PS
from app3 import requetes
from app3.etat import Etat
from app3.ui import theme
from app3.ui.listes import CONFIRMATION_S

T0 = 1798100000.0


def site(sid, code=200, ms=10, https=200, services=None):
    return {"id": sid, "nom": sid, "adresse": f"https://{sid}.exemple", "local": {"code": code, "ms": ms},
            "https": {"code": https, "ms": 80}, "pastille": None, "services": services or [sid]}


def etat_flux(pastilles=None, actions=None, dernieres=None, sites=None):
    return {"v": 3, "t": T0, "sites": sites if sites is not None else [site(s) for s in PS.ORDRE_SITES],
            "pastilles": pastilles or {}, "actions_en_cours": actions or {}, "dernieres_actions": dernieres or []}


class FauxRelais:
    """Transport factice : réponses par route ; note chaque appel (méthode, chemin, corps, fil principal ?)."""

    def __init__(self):
        self.appels = []
        self.reponse_site = (202, {"ok": True, "id_action": "a-20261224-120000-orbit", "action": "pause"})
        self.taches = []
        self.reponse_ajout = None

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        self.appels.append((methode, chemin, corps, threading.current_thread() is threading.main_thread()))
        if chemin.startswith("/v3/site/"):
            return self.reponse_site[0], dict(self.reponse_site[1]), 10
        if chemin == "/v3/programmation" and methode == "GET":
            return 200, {"heure": "2026-12-24T12:00:00", "max": 20, "taches": list(self.taches)}, 10
        if chemin == "/v3/programmation" and methode == "POST":
            if self.reponse_ajout:
                return self.reponse_ajout[0], dict(self.reponse_ajout[1]), 10
            t = dict(corps, id=f"p-{len(self.taches):08x}", actif=True, derniere=None,
                     prochaine="2026-12-25T08:00:00")
            self.taches.append(t)
            return 201, {"ok": True, "id": t["id"], "max": 20, "taches": list(self.taches)}, 10
        if chemin.startswith("/v3/programmation/"):
            ident = chemin.rsplit("/", 1)[1]
            if methode == "DELETE":
                self.taches = [t for t in self.taches if t["id"] != ident]
            else:
                for t in self.taches:
                    if t["id"] == ident:
                        t["actif"] = corps["actif"]
            return 200, {"ok": True, "max": 20, "taches": list(self.taches)}, 10
        if chemin.startswith("/v3/logs/"):
            return 200, {"site": "famille", "installe": True, "nb": 3, "tronque": False, "connexions": [
                {"t": T0 - 10, "ip": "100.1.1.1", "appareil": "pc-fixe", "proprietaire": "Louis", "methode": "GET",
                 "page": "/", "code": 200, "ms": 4},
                {"t": T0 - 20, "ip": "100.2.2.2", "appareil": None, "proprietaire": None, "methode": "GET",
                 "page": "(inconnue)", "code": 404, "ms": 2},
                {"t": T0 - 30, "ip": "100.1.1.1", "appareil": "pc-fixe", "proprietaire": "Louis", "methode": "POST",
                 "page": "(masquée)", "code": 403, "ms": 3}],
                "appareils": [{"appareil": "pc-fixe", "ip": "100.1.1.1", "proprietaire": "Louis", "nb": 2,
                               "derniere": "2026-12-24T12:00:00"},
                              {"appareil": None, "ip": "100.2.2.2", "proprietaire": None, "nb": 1,
                               "derniere": "2026-12-24T11:59:00"}], "message": ""}, 10
        if chemin.startswith("/v2/incidents"):
            return 200, {"jours": 7, "sites": [
                {"id": "orbit", "nom": "Orbit", "surveille_depuis": "2026-12-01T00:00:00", "minutes_observees": 9000,
                 "minutes_hors_ligne": 8.0, "disponibilite": 99.91, "nb": 1,
                 "incidents": [{"debut": "2026-12-23T10:00", "fin": "2026-12-23T10:08", "duree_min": 8.0,
                                "action": "relancé par le gardien", "cause": "panne"}]},
                {"id": "devis", "nom": "Devis", "surveille_depuis": None, "minutes_observees": 0,
                 "minutes_hors_ligne": 0, "disponibilite": None, "nb": 0, "incidents": []}]}, 10
        if chemin.startswith("/v2/historique") and getattr(self, "historique_qui", False):
            return 200, {"jours": 7, "nb": 1, "evenements": [
                {"quand": "2026-12-30T10:00:00", "qui": "louis", "site": "orbit", "quoi": "Pause Orbit",
                 "resultat": "ok", "detail": ""}]}, 10
        if chemin.startswith("/v2/historique"):
            return 200, {"jours": 7, "nb": 2, "evenements": [
                {"quand": "2026-12-24T11:00:00", "qui": "louis", "site": "orbit", "quoi": "Pause Orbit",
                 "resultat": "ok", "detail": "En pause (gel systemd)"},
                {"quand": "2026-12-24T10:00:00", "qui": "gardien", "site": "devis", "quoi": "Relance automatique",
                 "resultat": "ok", "detail": ""}]}, 10
        return 404, {"erreur": "Route inconnue"}, 0

    def envois(self, debut="/v3/site/"):
        return [a for a in self.appels if a[1].startswith(debut) and a[0] != "GET"]


@pytest.fixture
def page(qapp):
    theme.appliquer(qapp, "pale")
    faux = FauxRelais()
    acces = requetes.Acces(lambda: ("127.0.0.1:1", "jeton-de-test"), faire_=faux)
    e = Etat()
    e.connexion = "en_ligne"
    p = PS.PageSites(e, {}, acces=acces, horloge=lambda: T0)
    p.resize(1300, 680)
    p.faux = faux
    yield p
    p.hide()
    p.deleteLater()


def poser(qapp, page, **k):
    page.etat.recevoir("complet", etat_flux(**k))
    attendre(qapp, lambda: False, 0.05)


def montrer(qapp, page, **k):
    page.show()
    poser(qapp, page, **k)


def etats_txt(page):
    return [(l["cellules"]["nom"], l["pilules"]["etat"][0]) for l in page.tableau.lignes]


# ------------------------------------------------------------------ état (sans Qt)
def test_etat_d_un_site():
    ok = site("orbit")
    assert PS.etat_site(ok, None, None)["code"] == "en_ligne"
    assert PS.etat_site(site("orbit", code=None), None, None)["code"] == "panne"
    assert PS.etat_site(site("orbit", https=None), None, None)["code"] == "https"
    e = PS.etat_site(ok, {"etat": "eteint", "pause": {"jusqua": "2026-12-24T14:30:00"}}, None, T0)
    assert e["code"] == "pause" and "14:30" in e["texte"], "pause avec son heure de fin"
    assert PS.etat_site(ok, {"etat": "eteint", "pause": {"jusqua": None}}, None)["texte"] == "Pause"
    assert PS.etat_site(ok, {"etat": "eteint", "durable": True}, None)["texte"] == "Éteint durable"
    assert PS.etat_site(ok, {"etat": "eteint"}, None)["code"] == "eteint"
    assert PS.etat_site(ok, {"etat": "gardien", "par": "gardien"}, None)["texte"] == "Un gardien agit"
    assert PS.etat_site(ok, None, {"sens": "off", "etape": "pris"})["code"] == "action"
    assert PS.etat_site(None, None, None)["code"] == "inconnu"


def test_actions_permises():
    assert PS.actions_permises("cloud", "en_ligne")["pause"] == PS.RAISON_SANS_PAUSE
    assert PS.actions_permises("cloud", "pause")["reprise"] == PS.RAISON_SANS_PAUSE
    p = PS.actions_permises("orbit", "pause")
    assert p["reprise"] is None and p["allumer"] is None and p["relancer"] is not None
    d = PS.actions_permises("devis", "durable")
    assert [a for a, r in d.items() if r is None] == ["allumer"]
    assert all(r for r in PS.actions_permises("orbit", "action").values())


def test_pastille_des_extras_d_abord():
    d = {"pastilles": {"famille": {"etat": "eteint", "durable": True}}}
    assert PS.pastille_de(d, "site", {"pastille": {"etat": "normal"}})["durable"] is True
    assert PS.pastille_de({}, "site", {"pastille": {"etat": "modif"}})["etat"] == "modif"


# ------------------------------------------------------------------ liste et fiche
def test_ordre_fixe_et_pastilles(qapp, page):
    montrer(qapp, page, pastilles={"orbit": {"etat": "eteint", "pause": {"jusqua": "2026-12-24T23:30:00"}},
                                   "famille": {"etat": "eteint", "durable": True}},
            sites=[site("cloud"), site("orbit"), site("site"), site("devis", code=503)])
    assert etats_txt(page) == [("Devis", "Ne répond pas"), ("Site familial", "Éteint durable"),
                               ("Orbit", "Pause · 23:30"), ("Cloud", "En ligne")], "ordre fixe, quel que soit le relevé"
    assert page.tableau.lignes[0]["cellules"]["local"] == "code 503"
    assert page.tableau.lignes[3]["cellules"]["local"] == "10 ms"


def dans_page(page, w):
    """Rectangle de w dans la PAGE (mapTo) : c'est ce qui est sous la souris de Louis."""
    return QRect(w.mapTo(page, QPoint(0, 0)), w.size())


def dans_fiche(page, w):
    return QRect(w.mapTo(page.fiche, QPoint(0, 0)), w.size())


def double_clic(w, pos=None):
    """Deux appuis-relâchements au même point, espacés de 120 ms (QTest.mouseDClick n'émet aucun clicked sous
    Qt 6 hors écran : il ne prouvait rien)."""
    pos = pos if pos is not None else w.rect().center()
    QTest.mousePress(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    QTest.mouseRelease(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    QTest.mousePress(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos, 120)
    QTest.mouseRelease(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)


def coins(w):
    """Les 4 coins de w, à 3 px du bord."""
    r = w.rect()
    return [QPoint(3, 3), QPoint(r.width() - 4, 3), QPoint(3, r.height() - 4), QPoint(r.width() - 4, r.height() - 4)]


@pytest.fixture(params=["pale", "vif"])
def page_t(qapp, request):
    """Page construite APRÈS l'application du thème (comme une fenêtre neuve du testeur) : changer de thème sur une
    page déjà construite laisse aux ui.cartes.Bouton la police de l'ancien thème (défaut du socle signalé au lot C2),
    et les mesures du vif se faisaient alors avec la police du pâle."""
    theme.appliquer(qapp, request.param)
    faux = FauxRelais()
    acces = requetes.Acces(lambda: ("127.0.0.1:1", "jeton-de-test"), faire_=faux)
    e = Etat()
    e.connexion = "en_ligne"
    p = PS.PageSites(e, {}, acces=acces, horloge=lambda: T0)
    p.resize(1300, 680)
    p.faux = faux
    yield p
    p.hide()
    acces.arreter()
    p.deleteLater()
    theme.appliquer(qapp, "pale")


def positions_fiche(page):
    return {a: dans_page(page, b) for a, b in list(page.fiche.boutons.items()) + [("confirmer", page.fiche.b_confirmer)]}


def test_boutons_immobiles(qapp, page_t):
    """Règle 2 : les 5 boutons et « Confirmer » gardent leur place DANS LA PAGE quels que soient l'état et la
    confirmation, à plusieurs largeurs, en pâle et en vif."""
    page = page_t
    nom = theme.nom()
    montrer(qapp, page)
    for largeur in (904, 1100, 1310):
        page.resize(largeur, 680)
        poser(qapp, page)
        page.choisir("orbit")
        attendre(qapp, lambda: False, 0.1)
        pos = {a: dans_page(page, b) for a, b in page.fiche.boutons.items()}
        for k in ({"pastilles": {"orbit": {"etat": "eteint", "pause": {"jusqua": None}}}},
                  {"pastilles": {"orbit": {"etat": "eteint", "durable": True}}},
                  {"actions": {"orbit": {"sens": "on", "etape": "pris"}}}, {}):
            poser(qapp, page, **k)
            attendre(qapp, lambda: False, 0.05)
            assert {a: dans_page(page, b) for a, b in page.fiche.boutons.items()} == pos, (nom, largeur, k)
        page.clic_action("pause")
        attendre(qapp, lambda: False, 0.1)
        assert {a: dans_page(page, b) for a, b in page.fiche.boutons.items()} == pos, \
            f"la confirmation ne pousse rien ({nom}, {largeur})"
        assert dans_page(page, page.fiche.b_confirmer).right() <= dans_page(page, page.fiche).right()
        assert dans_page(page, page.fiche.durees).right() <= dans_page(page, page.fiche).right(), \
            f"la ligne des durées tient dans la fiche ({nom}, {largeur})"
        page.annuler_confirmation()


@pytest.mark.parametrize("largeur", [1100, 1310])
def test_pastille_longue_ne_deplace_aucun_bouton(qapp, page_t, largeur):
    """Verdict v1, point 2 : un message de pastille de 100 caractères apparaît puis disparaît PENDANT une
    confirmation : les 5 boutons et « Confirmer » ne bougent pas dans la page."""
    page = page_t
    nom = theme.nom()
    montrer(qapp, page)
    page.resize(largeur, 680)
    poser(qapp, page)
    page.choisir("orbit")
    page.clic_action("eteindre")
    attendre(qapp, lambda: False, 0.1)
    avant = positions_fiche(page)
    poser(qapp, page, pastilles={"orbit": {"etat": "modif", "message": "travaux " + "x" * 92}})
    attendre(qapp, lambda: False, 0.1)
    assert positions_fiche(page) == avant, f"pastille longue ({nom}, {largeur})"
    poser(qapp, page)
    attendre(qapp, lambda: False, 0.1)
    assert positions_fiche(page) == avant, f"pastille retirée ({nom}, {largeur})"
    assert page.confirmation is not None
    page.annuler_confirmation()


@pytest.mark.parametrize("action", ["eteindre", "pause", "relancer"])
def test_double_clic_n_envoie_rien(qapp, page, action):
    """Sonde du relecteur : deux appuis à 120 ms au même endroit = 0 ordre (le 2e tombe sur « Annuler »)."""
    montrer(qapp, page)
    page.choisir("orbit")
    b = page.fiche.boutons[action]
    pos = dans_page(page, b)
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    attendre(qapp, lambda: False, 0.05)
    assert b.texte == "Annuler" and dans_page(page, b) == pos and page.fiche.b_confirmer.isVisible()
    assert not dans_page(page, page.fiche.b_confirmer).intersects(pos), "« Confirmer » jamais sous le 1er clic"
    if action == "pause":
        assert not dans_page(page, page.fiche.durees).intersects(pos)
    QTest.mouseClick(b, Qt.MouseButton.LeftButton, delay=120)
    attendre(qapp, lambda: False, 0.4)
    assert page.faux.envois() == [], "un double-clic n'envoie aucune action"
    assert page.confirmation is None and b.texte == PS.TEXTE_ACTION[action]
    for coin in coins(b):
        double_clic(b, coin)
        attendre(qapp, lambda: False, 0.2)
    assert page.faux.envois() == [] and page.confirmation is None


def test_pilule_eteint_durable_lisible():
    """Pâle : la pilule « Éteint durable » a un contraste >= 3:1 et ne se confond pas avec le gris des boutons
    grisés (jeton « eteint »)."""
    from PySide6.QtWidgets import QApplication
    theme.appliquer(QApplication.instance() or QApplication([]), "pale")

    def lum(q):
        def c(v):
            v /= 255
            return v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4
        return .2126 * c(q.red()) + .7152 * c(q.green()) + .0722 * c(q.blue())

    e = PS.etat_site(site("devis"), {"etat": "eteint", "durable": True}, None)
    texte = theme.c(e["ton"])
    a = .13
    fond = [round(255 * (1 - a) + getattr(texte, k)() * a) for k in ("red", "green", "blue")]
    from PySide6.QtGui import QColor
    l1, l2 = sorted((lum(texte), lum(QColor(*fond))), reverse=True)
    assert (l1 + .05) / (l2 + .05) >= 3, "contraste de la pilule « Éteint durable »"
    assert texte.name() != theme.c("eteint").name(), "distincte du gris des boutons grisés"


def test_textes_de_pastille():
    assert PS.pastille_txt({"etat": "eteint", "pause": {"jusqua": "x"}, "par": "gardien"}, "louis") == \
        "en pause (demandée par Louis)"
    assert PS.pastille_txt({"etat": "eteint", "pause": {"jusqua": "x"}}, "programme") == "en pause (programmée)"
    assert PS.pastille_txt({"etat": "eteint", "pause": {"jusqua": "x"}}) == "en pause (voulue)"
    assert PS.pastille_txt({"etat": "eteint", "durable": True, "par": "gardien"}, "louis") == \
        "éteint durable (demandé par Louis)"
    assert PS.pastille_txt({"etat": "eteint", "durable": True}, "programme") == "éteint durable (programmé)"
    assert PS.pastille_txt({"etat": "eteint", "durable": True}) == "éteint durable (voulu)"
    assert PS.pastille_txt({"etat": "gardien", "par": "gardien"}) == "un gardien agit"


def test_deux_clics_envoient_une_pause_et_suivent_le_resultat(qapp, page):
    montrer(qapp, page)
    page.choisir("orbit")
    QTest.mouseClick(page.fiche.boutons["pause"], Qt.MouseButton.LeftButton)
    assert page.fiche.durees.isVisible()
    page.fiche.durees.choisir("30")
    QTest.mouseClick(page.fiche.b_confirmer, Qt.MouseButton.LeftButton)
    assert attendre(qapp, lambda: page.faux.envois() and page.confirmation is None, 5)
    m, chemin, corps, fil_principal = page.faux.envois()[0]
    assert (m, chemin, corps) == ("POST", "/v3/site/orbit/pause", {"duree_min": 30})
    assert not fil_principal, "réseau hors du fil de l'interface"
    assert "ordre déposé" in page.fiche.message.text()
    poser(qapp, page, dernieres=[{"id_action": "a-20261224-120000-orbit", "cible": "orbit", "sens": "pause",
                                  "ok": True, "message": "En pause (gel systemd)", "duree_s": 0}])
    assert page.fiche.message.text().startswith("Pause : En pause (gel systemd)")
    assert page.fiche.message.role == "ok_txt"
    assert page.tableau_actions.lignes[0]["cellules"]["site"] == "Orbit"


def test_pause_sans_limite_sans_duree(qapp, page):
    montrer(qapp, page)
    page.choisir("devis")
    page.clic_action("pause")
    page.fiche.durees.choisir("0")
    page.clic_confirmer()
    assert attendre(qapp, lambda: page.faux.envois(), 5)
    assert page.faux.envois()[0][2] == {}


@pytest.mark.parametrize("code,texte", [(409, "Une action est déjà en cours sur cette cible"),
                                        (403, "Pas de pause pour le cloud (Nextcloud tourne en root) : utiliser "
                                              "Éteindre"),
                                        (409, "Site éteint par Louis : rien à mettre en pause (« Allumer » d'abord)")])
def test_refus_tel_quel(qapp, page, code, texte):
    montrer(qapp, page)
    page.faux.reponse_site = (code, {"erreur": texte})
    page.choisir("orbit")
    page.clic_action("relancer")
    page.clic_confirmer()
    assert attendre(qapp, lambda: page.confirmation is None, 5)
    assert page.fiche.message.text() == texte and page.fiche.message.role == "danger_txt"


def test_cloud_sans_pause_et_hors_ligne(qapp, page):
    montrer(qapp, page)
    page.choisir("cloud")
    b = page.fiche.boutons["pause"]
    assert not b.isEnabled() and b.toolTip() == PS.RAISON_SANS_PAUSE
    page.clic_action("pause")
    assert page.confirmation is None, "un bouton grisé ne lance rien"
    page.etat.connexion_changee("hors_ligne", {})
    attendre(qapp, lambda: False, 0.05)
    assert not any(b.isEnabled() for b in page.fiche.boutons.values())


def test_confirmation_annulee_si_site_change_ou_delai(qapp, page):
    montrer(qapp, page)
    page.choisir("orbit")
    page.clic_action("eteindre")
    page.choisir("devis")
    assert page.confirmation is None and not page.fiche.b_confirmer.isVisible()
    page.clic_action("eteindre")
    assert page._minuteur_confirm.interval() == CONFIRMATION_S * 1000 and page._minuteur_confirm.isActive()
    page._minuteur_confirm.timeout.emit()
    assert page.confirmation is None
    page.clic_action("eteindre")
    page.sous.choisir("logs")
    assert page.confirmation is None, "quitter la vue annule"
    assert page.faux.envois() == []


def test_navigation_depuis_la_vue_d_ensemble(qapp, page):
    montrer(qapp, page, sites=[site(s, services=[s, f"tailscale-{s}"]) for s in PS.ORDRE_SITES])
    page.sous.choisir("logs")
    page.filtrer({"service": "tailscale-cloud"})
    assert page.vue == "etat" and page.selection == "cloud"
    page.filtrer({"site": "site"})
    assert page.selection == "site" and page.fiche.nom.text() == "Site familial"


def test_navigation_vers_les_logs_depuis_tailscale(qapp, page):
    """Bouton « Journaux des sites » de Tailscale : ouvrir(self, "sites", {"vue": "logs"})."""
    montrer(qapp, page)
    page.filtrer({"vue": "logs"})
    assert page.vue == "logs" and page.sous.courant == "logs" and page.vues["logs"].isVisible()
    assert attendre(qapp, lambda: any(a[1].startswith("/v3/logs/") for a in page.faux.appels), 5)
    page.filtrer({"vue": "logs", "site": "cloud"})
    assert page.logs["site"] == "cloud" and page.logs_site.courant == "cloud"
    page.filtrer({"site": "orbit"})
    assert page.vue == "etat" and page.selection == "orbit"


def test_acces_ne_garde_aucune_reponse_livree(qapp):
    """Le fil d'Acces attend la requête suivante (parfois des heures) : une réponse livrée ne doit plus être
    référencée par lui (preuve du lot A2, scratchpad/a2/preuve_acces.py)."""
    import gc
    import weakref

    class Reponse(dict):
        pass

    refs, livre = [], []

    def faire(relais, jeton, methode, chemin, corps, delai):
        d = Reponse(gros="x" * 1000)
        refs.append(weakref.ref(d))
        return 200, d, 10

    a = requetes.Acces(lambda: ("127.0.0.1:1", "jeton-de-test"), faire_=faire)
    try:
        a.lire("/v3/logs/site", lambda c, d, e: livre.append(c))
        a.supprimer("/v3/programmation/p-0000abcd", lambda c, d, e: livre.append(c), cle="prog_ordre")
        assert attendre(qapp, lambda: len(livre) == 2, 5)
        attendre(qapp, lambda: False, 0.2)
        gc.collect()
        assert all(r() is None for r in refs), "une réponse livrée reste référencée par le fil d'Acces"
        assert not a.en_vol("prog_ordre")
    finally:
        a.arreter()


def test_aucune_demande_onglet_cache(qapp, page):
    page.hide()
    for v in ("programmation", "logs", "incidents"):
        page.vue = v
        page.tic()
    attendre(qapp, lambda: False, 0.2)
    assert page.faux.appels == [], "rien n'est demandé quand l'onglet n'est pas affiché"
    page.vue = "etat"
    page.show()
    attendre(qapp, lambda: False, 0.2)
    assert page.faux.appels == [], "la vue Sites lit le flux : aucune demande"


# ------------------------------------------------------------------ programmation
def test_corps_tache():
    c = PS.corps_tache("orbit", "pause", "regulier", "7h05", [4, 0, 0], duree_min=30)
    assert c == {"cible": "orbit", "action": "pause", "quand": "regulier", "heure": "07:05", "jours": [0, 4],
                 "duree_min": 30}
    c = PS.corps_tache("devis", "eteindre", "une_fois", "23:59", date_txt="25/12/2026")
    assert c == {"cible": "devis", "action": "eteindre", "quand": "une_fois", "heure": "23:59", "date": "2026-12-25"}
    for args in (("x", "allumer", "regulier", "25:00", [1]), ("x", "allumer", "regulier", "08:00", []),
                 ("x", "allumer", "une_fois", "08:00", None, "31/02/2026")):
        with pytest.raises(ValueError):
            PS.corps_tache(*args)
    assert PS.quand_txt({"quand": "regulier", "jours": [0, 1, 2, 3, 4]}) == "en semaine"
    assert PS.quand_txt({"quand": "regulier", "jours": list(range(7))}) == "tous les jours"
    assert PS.quand_txt({"quand": "une_fois", "date": "2026-12-25"}) == "le 25/12/2026"
    assert PS.action_prog_txt({"action": "pause", "duree_min": 90}) == "Pause 1 h 30"
    assert PS.action_prog_txt({"action": "pause", "duree_min": None}) == "Pause sans limite"


def test_programmation_ajout_double_clic_suspension_suppression(qapp, page):
    montrer(qapp, page)
    page.sous.choisir("programmation")
    assert attendre(qapp, lambda: page.prog["liste"] is not None, 5)
    page.f_site.choisir("orbit")
    page.f_action.choisir("pause")
    page.f_duree.choisir("120")
    page.f_heure.setText("07:30")
    QTest.mouseClick(page.b_ajouter, Qt.MouseButton.LeftButton)
    QTest.mouseClick(page.b_ajouter, Qt.MouseButton.LeftButton, delay=120)       # double-clic : 1 seule tâche
    assert attendre(qapp, lambda: len(page.tableau_prog.lignes) == 1 and not page.acces.en_vol("prog_ajout"), 5)
    attendre(qapp, lambda: False, 0.3)
    ajouts = page.faux.envois("/v3/programmation")
    assert len(ajouts) == 1 and ajouts[0][2] == {"cible": "orbit", "action": "pause", "quand": "regulier",
                                                 "heure": "07:30", "jours": [0, 1, 2, 3, 4], "duree_min": 120}
    assert not page.b_ajouter.isEnabled(), "même formulaire : pas de 2e ajout identique"
    l = page.tableau_prog.lignes[0]["cellules"]
    assert (l["site"], l["action"], l["quand"], l["heure"]) == ("Orbit", "Pause 2 h", "en semaine",
                                                                "07:30")
    ident = page.tableau_prog.lignes[0]["cle"]
    page.tableau_prog.choisir(ident)
    QTest.mouseClick(page.b_suspendre, Qt.MouseButton.LeftButton)
    assert attendre(qapp, lambda: page.faux.taches[0]["actif"] is False and page.tableau_prog.lignes[0]["gris"], 5)
    assert page.b_reprendre.isEnabled() and not page.b_suspendre.isEnabled()
    # suppression : double-clic = 0 DELETE ; 2 clics à deux endroits = 1 DELETE
    b = page.b_supprimer
    geo = b.geometry()
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    assert b.texte == "Annuler" and b.geometry() == geo and page.b_confirmer_suppr.isVisible()
    QTest.mouseClick(b, Qt.MouseButton.LeftButton, delay=120)
    attendre(qapp, lambda: False, 0.3)
    assert not [a for a in page.faux.appels if a[0] == "DELETE"]
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    QTest.mouseClick(page.b_confirmer_suppr, Qt.MouseButton.LeftButton)
    assert attendre(qapp, lambda: page.tableau_prog.lignes == [], 5)
    assert len([a for a in page.faux.appels if a[0] == "DELETE"]) == 1


def test_supprimer_double_clic_aux_coins_toutes_largeurs(qapp, page_t):
    """Verdict v1, point 1 : pages de 904 à 1310 px (pas de 50, + 1310), pâle et vif ; deux appuis à 120 ms sur les
    4 coins de « Supprimer » (3 px du bord) = 0 DELETE ; « Supprimer » ne bouge pas dans la page au 1er clic, et
    « Confirmer la suppression » ne le recouvre jamais."""
    page = page_t
    nom = theme.nom()
    page.faux.taches = [{"id": "p-0000abcd", "cible": "orbit", "action": "pause", "quand": "regulier",
                         "heure": "01:00", "jours": list(range(7)), "duree_min": 360, "actif": True,
                         "derniere": None, "prochaine": "2026-12-25T01:00:00"}]
    montrer(qapp, page)
    page.sous.choisir("programmation")
    assert attendre(qapp, lambda: len(page.tableau_prog.lignes) == 1, 5)
    page.tableau_prog.choisir("p-0000abcd")
    b = page.b_supprimer
    for largeur in list(range(904, 1311, 50)) + [1310]:
        page.resize(largeur, 680)
        attendre(qapp, lambda: False, 0.08)
        for coin in coins(b):
            avant = dans_page(page, b)
            QTest.mouseClick(b, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, coin)
            attendre(qapp, lambda: False, 0.05)
            assert page.b_confirmer_suppr.isVisible() and b.texte == "Annuler", (nom, largeur)
            assert dans_page(page, b) == avant, f"« Supprimer » a bougé au 1er clic ({nom}, {largeur})"
            assert not dans_page(page, page.b_confirmer_suppr).intersects(avant), (nom, largeur)
            QTest.mouseClick(b, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, coin, 120)
            attendre(qapp, lambda: False, 0.05)
            assert page.prog["suppression"] is None, (nom, largeur, coin)
    assert not [a for a in page.faux.appels if a[0] == "DELETE"], "aucun DELETE par double-clic"


def test_formulaire_refus_et_cloud(qapp, page):
    montrer(qapp, page)
    page.sous.choisir("programmation")
    page.f_site.choisir("cloud")
    assert not page.f_action.boutons["pause"].isEnabled()
    page.f_action.choisir("pause")
    assert not page.b_ajouter.isEnabled() and page.message_ajout.text() == PS.RAISON_SANS_PAUSE
    page.f_action.choisir("allumer")
    attendre(qapp, lambda: False, 0.1)
    geo = (page.f_heure.geometry(), page.f_duree.geometry(), page.b_ajouter.geometry())
    page.f_quand.choisir("une_fois")
    attendre(qapp, lambda: False, 0.1)
    assert page.f_date.isVisible() and not page.zone_jours.isVisible()
    assert (page.f_heure.geometry(), page.f_duree.geometry(), page.b_ajouter.geometry()) == geo, \
        "changer « Quand » ne déplace rien dessous"
    assert page.t_jours.text() == "Date"
    page.f_date.setText("01/01/2020")
    page.faux.reponse_ajout = (400, {"erreur": "date et heure déjà passées"})
    page.ajouter_tache()
    assert attendre(qapp, lambda: page.message_ajout.text() == "date et heure déjà passées", 5)
    assert page.message_ajout.role == "danger_txt"


# ------------------------------------------------------------------ logs et incidents
def test_logs_inconnue_masquee_et_filtre(qapp, page):
    montrer(qapp, page)
    page.sous.choisir("logs")
    page.logs_site.choisir("site")
    assert attendre(qapp, lambda: len(page.tableau_logs.lignes) == 3, 5)
    chemins = [a[1] for a in page.faux.appels if a[1].startswith("/v3/logs/")]
    assert chemins[-1].startswith("/v3/logs/site?de=") and f"a={int(T0)}" in chemins[-1] and "&n=500" in chemins[-1]
    pages = {l["cellules"]["page"]: l["bulles"]["page"] for l in page.tableau_logs.lignes}
    assert pages["(inconnue)"] == PS.BULLE_INCONNUE and pages["(masquée)"] == PS.BULLE_MASQUEE
    assert "(inconnue)" in page.aide_logs.toolTip() and "(masquée)" in page.aide_logs.toolTip()
    assert page.tableau_logs.lignes[1]["cellules"]["appareil"] == "100.2.2.2", "appareil inconnu : son adresse"
    page.tableau_appareils.choisir("pc-fixe")
    assert [l["cellules"]["appareil"] for l in page.tableau_logs.lignes] == ["pc-fixe", "pc-fixe"]
    page.choisir_appareil(None)
    assert len(page.tableau_logs.lignes) == 3
    page.logs_periode.choisir("2592000")
    assert attendre(qapp, lambda: f"de={int(T0) - 2592000}" in [a[1] for a in page.faux.appels][-1], 5)


def test_incidents_et_historique(qapp, page):
    montrer(qapp, page)
    page.sous.choisir("incidents")
    assert attendre(qapp, lambda: page.inc["incidents"] is not None and page.inc["historique"] is not None, 5)
    assert [l["cellules"]["site"] for l in page.tableau_dispo.lignes] == ["Devis", "Orbit"], "ordre fixe"
    assert page.tableau_dispo.lignes[1]["cellules"]["dispo"] == "99,91 %"
    assert page.tableau_pannes.lignes[0]["pilules"]["cause"] == ("panne", "danger")
    assert len(page.tableau_histo.lignes) == 2
    page.tableau_dispo.choisir("devis")
    assert page.tableau_pannes.lignes == [] and len(page.tableau_histo.lignes) == 1
    page.choisir_site_incidents(None)
    assert len(page.tableau_histo.lignes) == 2


def test_un_seul_client_reseau():
    src = Path(PS.__file__).read_text(encoding="utf-8")
    assert "urllib.request" not in src and "http.client" not in src and "import socket" not in src
    assert 'get("jeton")' not in src and '["jeton"]' not in src, "la page ne lit jamais le jeton"


# ================================================================== banc J4 (relais d'essai + gardiens d'essai)
@pytest.fixture(scope="module")
def banc4(tmp_path_factory):
    from banc_j4 import BancJ4
    b = BancJ4(tmp_path_factory.mktemp("bj4"), duree_s=900)
    try:
        b.tout_lancer()
        yield b
    finally:
        b.arreter()


@pytest.fixture(scope="module")
def fen(qapp, banc4):
    from app3.fenetre import Fenetre
    theme.appliquer(qapp, "pale")
    f = Fenetre({"relais": banc4.url, "jeton": banc4.jeton, "theme": "pale"})
    f.resize(1366, 768)
    f.show()
    f.demarrer_connexion()
    assert attendre(qapp, f.a_jour, 20)
    f.aller("sites", anime=False)
    yield f
    f.close()


def ordres(banc4):
    return sorted(p.name for p in (banc4.b / "ordres").glob("a-*.json"))


def etat_de(page, sid):
    return page.etats()[sid][1]


def deux_clics(qapp, page, sid, action, duree=None):
    page.choisir(sid)
    assert attendre(qapp, lambda: page.fiche.boutons[action].isEnabled(), 10), f"{action} grisé sur {sid}"
    QTest.mouseClick(page.fiche.boutons[action], Qt.MouseButton.LeftButton)
    if duree is not None:
        page.fiche.durees.choisir(duree)
    QTest.mouseClick(page.fiche.b_confirmer, Qt.MouseButton.LeftButton)
    assert attendre(qapp, lambda: page.confirmation is None, 15)


def test_banc_double_clic_aucun_ordre(qapp, fen, banc4):
    page = fen.pages["sites"]
    avant = ordres(banc4)
    page.choisir("orbit")
    assert attendre(qapp, lambda: page.fiche.boutons["eteindre"].isEnabled(), 10)
    double_clic(page.fiche.boutons["eteindre"])
    QTest.mouseClick(page.fiche.boutons["relancer"], Qt.MouseButton.LeftButton)
    QTest.mouseClick(page.fiche.boutons["relancer"], Qt.MouseButton.LeftButton, delay=120)
    attendre(qapp, lambda: False, 1.5)
    assert ordres(banc4) == avant, "aucun ordre déposé par un double-clic"


def test_banc_pause_heure_de_fin_puis_reprise(qapp, fen, banc4):
    page = fen.pages["sites"]
    deux_clics(qapp, page, "orbit", "pause", "30")
    assert attendre(qapp, lambda: etat_de(page, "orbit")["code"] == "pause", 20), etat_de(page, "orbit")
    fin = banc4.statut()["orbit"]["pause"]["jusqua"]
    assert etat_de(page, "orbit")["texte"] == f"Pause · {PS.heure_iso(fin)}", "heure de fin (date si après minuit)"
    assert any("freeze orbit" in l for l in banc4.appels_systemctl())
    assert attendre(qapp, lambda: page.fiche.message.role == "ok_txt", 15), page.fiche.message.text()
    deux_clics(qapp, page, "orbit", "reprise")
    assert attendre(qapp, lambda: etat_de(page, "orbit")["code"] == "en_ligne", 20), etat_de(page, "orbit")


def test_banc_eteint_durable_puis_allumer(qapp, fen, banc4):
    page = fen.pages["sites"]
    deux_clics(qapp, page, "site", "eteindre")
    assert attendre(qapp, lambda: etat_de(page, "site")["code"] == "durable", 25), etat_de(page, "site")
    assert any("disable site-familial" in l for l in banc4.appels_systemctl())
    assert [a for a, r in PS.actions_permises("site", "durable").items() if r is None] == ["allumer"]
    assert attendre(qapp, lambda: page.fiche.boutons["allumer"].isEnabled(), 5)
    assert not page.fiche.boutons["pause"].isEnabled() and not page.fiche.boutons["eteindre"].isEnabled()
    # le relais refuse aussi la pause d'un site éteint par Louis : son 409 s'affiche tel quel
    page.confirmation = {"site": "site", "action": "pause", "etape": "confirmer"}
    page.clic_confirmer()
    assert attendre(qapp, lambda: page.confirmation is None, 10)
    assert page.fiche.message.text() == "Site éteint par Louis : rien à mettre en pause (« Allumer » d'abord)"
    deux_clics(qapp, page, "site", "allumer")
    assert attendre(qapp, lambda: etat_de(page, "site")["code"] in ("en_ligne", "https"), 25), etat_de(page, "site")


def test_banc_403_cloud_tel_quel(qapp, fen, banc4):
    page = fen.pages["sites"]
    page.choisir("cloud")
    assert not page.fiche.boutons["pause"].isEnabled()
    page.confirmation = {"site": "cloud", "action": "pause", "etape": "confirmer"}      # le bouton est grisé : on
    page.clic_confirmer()                                                               # force pour voir le relais
    assert attendre(qapp, lambda: page.confirmation is None, 10)
    assert page.fiche.message.text() == "Pas de pause pour le cloud (Nextcloud tourne en root) : utiliser Éteindre"


def test_banc_programmation(qapp, fen, banc4):
    page = fen.pages["sites"]
    page.sous.choisir("programmation")
    assert attendre(qapp, lambda: page.prog["liste"] is not None, 10)
    page.f_site.choisir("devis")
    page.f_action.choisir("eteindre")
    page.f_quand.choisir("une_fois")
    page.f_date.setText("31/12/2026")
    page.f_heure.setText("23:30")
    page.ajouter_tache()
    assert attendre(qapp, lambda: len(page._taches()) == 1, 10), page.message_ajout.text()
    t = json.loads((banc4.b / "programmation.json").read_text())["taches"][0]
    assert (t["cible"], t["action"], t["quand"], t["date"], t["heure"]) == ("devis", "eteindre", "une_fois",
                                                                           "2026-12-31", "23:30")
    page.tableau_prog.choisir(t["id"])
    page.activer_tache(False)
    assert attendre(qapp, lambda: page._taches()[0]["actif"] is False, 10)
    page.clic_supprimer()
    page.clic_confirmer_suppression()
    assert attendre(qapp, lambda: page._taches() == [], 10)
    page.sous.choisir("etat")


def test_banc_logs_et_incidents(qapp, fen, banc4):
    page = fen.pages["sites"]
    page.sous.choisir("logs")
    page.logs_site.choisir("site")
    assert attendre(qapp, lambda: page.logs["donnees"] is not None and page.logs["site"] == "site", 10)
    assert page.tableau_logs.lignes, page.message_logs.text()
    page.logs_site.choisir("devis")
    assert attendre(qapp, lambda: page.logs["donnees"] is not None and page.logs["donnees"].get("site") == "devis",
                    10)
    textes = json.dumps([l["cellules"] for l in page.tableau_logs.lignes], ensure_ascii=False)
    assert "Dupont" not in textes, "aucun nom de client (nom factice du banc)"
    page.sous.choisir("incidents")
    assert attendre(qapp, lambda: page.inc["incidents"] is not None and page.inc["historique"] is not None, 15)
    assert len(page.tableau_dispo.lignes) == 4 and page.tableau_pannes.lignes
    assert any(l["pilules"]["qui"][0] == "Louis" for l in page.tableau_histo.lignes), "nos ordres du banc"
    page.sous.choisir("etat")


# ================================================================== J6 lot C1 (1er passage du testeur : G1, G2, G3, réserves A1)
def _defauts(page, vue):
    """Sonde du testeur (J17 s2_captures.py), restreinte à la vue : widget visible qui sort de sa carte ou de la
    page, bouton ou libellé dont le texte ne tient pas, boutons frères qui se recouvrent, étiquette de carte qui
    recouvre son titre (géométrie exacte du dessin de ui.cartes.Carte)."""
    from PySide6.QtGui import QFontMetrics, QFontMetricsF
    from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget
    from app3.ui import cartes as C
    racine = page.vues[vue]
    pb = []
    boutons = {}
    for w in racine.findChildren(QWidget):
        if not w.isVisible() or w.width() <= 0:
            continue
        r = dans_page(page, w)
        anc = w.parentWidget()
        while anc is not None and anc is not page and not isinstance(anc, C.Carte):
            anc = anc.parentWidget()
        borne = dans_page(page, anc) if isinstance(anc, C.Carte) else page.rect()
        if r.right() > borne.right() + 1 or r.left() < borne.left() - 1:
            pb.append(f"sort {type(w).__name__} {getattr(w, 'text', lambda: '')()!r} {r} > {borne}")
        if isinstance(w, QAbstractButton):
            fm = QFontMetrics(w.font())
            if fm.horizontalAdvance(w.text()) + 8 > w.width():
                pb.append(f"bouton coupé {w.text()!r} {fm.horizontalAdvance(w.text())}+8>{w.width()}")
            boutons.setdefault(id(w.parentWidget()), []).append(w)
        elif isinstance(w, QLabel) and not w.wordWrap() and w.text():
            if QFontMetrics(w.font()).horizontalAdvance(w.text()) > w.contentsRect().width() + 2:
                pb.append(f"libellé coupé {w.text()!r}")
        if isinstance(w, C.Carte) and w.etiquette and not w.legende:
            ft, fg, W = QFontMetricsF(w.f_titre), QFontMetricsF(w.f_tag), w.width()
            if theme.est_vif():
                ok = 20 + ft.horizontalAdvance(w.titre) + 8 <= W - 12 - fg.horizontalAdvance(f"[ {w.etiquette} ]")
            else:
                pc = theme.m("carte_pad_c")
                ok = pc + ft.horizontalAdvance(w.titre) + 8 <= W - pc - fg.horizontalAdvance(w.etiquette) - 18
            if not ok:
                pb.append(f"étiquette sur le titre {w.titre!r} / {w.etiquette!r} ({W} px)")
    for liste in boutons.values():
        for i, a in enumerate(liste):
            for b in liste[i + 1:]:
                if dans_page(page, a).intersects(dans_page(page, b)):
                    pb.append(f"recouvrement {a.text()!r} / {b.text()!r}")
    return pb


def imposer(qapp, page, largeur, hauteur):
    """Taille IMPOSÉE comme dans la vraie fenêtre (la pile du cadre comprime la page à sa largeur) : une page seule
    au premier niveau ne descend jamais sous sa largeur minimale, ce qui cachait G3 (mesuré : cartes à 446 px dans
    Fenetre à 960 au lieu de leur minimum 518)."""
    from PySide6.QtWidgets import QWidget
    if page.parentWidget() is None:
        page._support = QWidget()
        page.setParent(page._support)
        page._support.show()
        page.show()
    page._support.resize(largeur, hauteur)
    page.setGeometry(0, 0, largeur, hauteur)
    attendre(qapp, lambda: False, 0.06)
    assert page.width() == largeur


def _une_tache(faux):
    faux.taches = [{"id": "p-0000abcd", "cible": "site", "action": "pause", "quand": "regulier", "heure": "01:00",
                    "jours": [0, 1, 2, 3, 4], "duree_min": 360, "actif": True, "derniere": None,
                    "prochaine": "2026-12-31T01:00:00"}]


LARGEURS_C1 = sorted(set(list(range(960, 1367, 50)) + [1016, 1093, 1156, 1366]))   # largeur de PAGE (= fenêtre)


def test_c1_g1_une_fois_regulier_ne_deplace_rien(qapp, page_t):
    """G1 : « Une fois » / « Régulier » ne déplacent ni le formulaire ni la liste (960 à 1366 px, pâle et vif) ;
    120 ms après le clic, le bouton cliqué est toujours sous la souris (le 2e clic d'un double-clic retombe dessus)."""
    page = page_t
    nom = theme.nom()
    from PySide6.QtWidgets import QAbstractButton
    montrer(qapp, page)
    page.sous.choisir("programmation")
    for largeur in LARGEURS_C1:
        imposer(qapp, page, largeur, 450)
        page.f_quand.choisir("regulier")
        attendre(qapp, lambda: False, 0.06)
        suivis = ([page.carte_ajout, page.carte_prog, page.f_heure, page.f_duree, page.b_ajouter]
                  + list(page.f_quand.boutons.values()) + list(page.f_site.boutons.values()))
        avant = [dans_page(page, w) for w in suivis]
        for cle in ("une_fois", "regulier"):
            b = page.f_quand.boutons[cle]
            centre = b.mapTo(page, b.rect().center())
            QTest.mouseClick(b, Qt.MouseButton.LeftButton)
            attendre(qapp, lambda: False, 0.12)
            assert [dans_page(page, w) for w in suivis] == avant, f"{cle} déplace le formulaire ({nom}, {largeur})"
            sous = page.childAt(centre)
            while sous is not None and not isinstance(sous, QAbstractButton):
                sous = sous.parentWidget()
            assert sous is b, f"après 120 ms, autre chose sous la souris ({nom}, {largeur})"


@pytest.mark.parametrize("vue", ["programmation", "logs", "incidents", "etat"])
def test_c1_g2_g3_rien_ne_deborde_a_960_et_125(qapp, page_t, vue):
    """G2 (Logs), G3 (Programmation) et les deux autres vues : page de 960 px (fenêtre minimale), 1093 px
    (1366×768 à 125 %) et 1366 px, hauteur 450 (fenêtre de 600), pâle et vif : aucun bouton coupé ni recouvert,
    rien hors de sa carte, aucune étiquette sur un titre, ligne d'état entière."""
    page = page_t
    nom = theme.nom()
    _une_tache(page.faux)
    montrer(qapp, page)
    page.sous.choisir(vue)
    if vue == "logs":
        page.logs_site.choisir("site")
    pret = {"programmation": lambda: page.prog["liste"] is not None, "logs": lambda: page.logs["donnees"] is not None,
            "incidents": lambda: page.inc["incidents"] is not None and page.inc["historique"] is not None,
            "etat": lambda: True}[vue]
    assert attendre(qapp, pret, 5)
    for largeur in (960, 1093, 1366):
        imposer(qapp, page, largeur, 450)
        attendre(qapp, lambda: False, 0.1)
        st = page.statut
        coupe = st.text() and st.fm.horizontalAdvance(st.text()) > st.width() + 1
        assert _defauts(page, vue) + ([f"ligne d'état coupée {st.text()!r}"] if coupe else []) == [], \
            f"{vue} {nom} {largeur}"


def test_c1_pastille_attribuee_selon_qui(qapp, page):
    """Réserve A1 : « programmée » si l'ordre vient d'une tâche, « demandée par Louis » s'il vient de cette page,
    « voulue » sinon (la pastille du gardien ne dit pas qui a voulu)."""
    pause = {"orbit": {"etat": "eteint", "pause": {"jusqua": None}, "par": "gardien"}}
    fin = [{"id_action": "a-20261230-010000-orbit", "cible": "orbit", "sens": "pause", "ok": True,
            "message": "En pause (gel systemd)", "fin": "2026-12-30T01:00:01"}]
    montrer(qapp, page, pastilles=pause, dernieres=fin)
    page.choisir("orbit")
    assert "en pause (voulue)" in page.fiche.lignes["pastille"].text()
    page.faux.taches = [{"id": "p-0000abcd", "cible": "orbit", "action": "pause", "quand": "regulier",
                         "heure": "01:00", "jours": [0], "duree_min": None, "actif": True, "prochaine": None,
                         "derniere": {"id_action": "a-20261230-010000-orbit", "resultat": "ok", "ok": True}}]
    page.charger_programmation()
    assert attendre(qapp, lambda: "en pause (programmée)" in page.fiche.lignes["pastille"].text(), 5), \
        page.fiche.lignes["pastille"].text()
    page.faux.taches = []
    page.charger_programmation()
    attendre(qapp, lambda: "voulue" in page.fiche.lignes["pastille"].text(), 5)
    page._recu_action(202, {"id_action": "a-20261230-020000-orbit"}, "orbit", "pause")
    poser(qapp, page, pastilles=pause, dernieres=[dict(fin[0], id_action="a-20261230-020000-orbit")])
    assert "en pause (demandée par Louis)" in page.fiche.lignes["pastille"].text()


def test_c1_message_programmation_complet_en_infobulle(qapp, page):
    """Réserve A1 : le message de Programmation (3 lignes réservées) coupé par « … » garde le texte complet en
    infobulle ; un message court n'a pas d'infobulle."""
    _une_tache(page.faux)
    montrer(qapp, page)
    imposer(qapp, page, 960, 450)
    page.sous.choisir("programmation")
    assert attendre(qapp, lambda: len(page.tableau_prog.lignes) == 1, 5)
    page.tableau_prog.choisir("p-0000abcd")
    long = "Refus du relais : " + "programmation impossible pour cette raison très longue " * 6
    page.faux.reponse_suspension = (409, {"erreur": long})
    page._recu_ordre_prog(409, {"erreur": long}, "ok")
    attendre(qapp, lambda: False, 0.05)
    assert page.message_prog.toolTip() == long, "texte complet en infobulle"
    assert page.message_prog.text().endswith("…") and len(page.message_prog.text()) < len(long)
    page._recu_ordre_prog(409, {"erreur": "Tâche inconnue"}, "ok")
    assert page.message_prog.text() == "Tâche inconnue" and page.message_prog.toolTip() == ""


def _act(i, sens, fin, ok=True):
    return {"id_action": i, "cible": "orbit", "sens": sens, "ok": ok, "debut": fin, "fin": fin}


def _tache_der(i, action, der_id):
    return {"id": i, "cible": "orbit", "action": action, "quand": "regulier", "heure": "10:00", "jours": [0],
            "actif": True, "derniere": {"id_action": der_id, "resultat": "ok"}}


def _ev(quand, qui, quoi, res="ok"):
    return {"quand": quand, "qui": qui, "site": "orbit", "quoi": quoi, "resultat": res}


SCENARIOS_QUI = [   # relecteur C1 (scratchpad/qui.py) : (nom, dernieres, taches, mes_ordres, historique, attendu)
    ("Louis (page) 10:00 puis tâche pause 10:03",
     [_act("L1", "pause", "2026-12-30T10:00:05"), _act("P1", "pause", "2026-12-30T10:03:05")],
     [_tache_der("t1", "pause", "P1")], ["L1"], None, "programme"),
    ("tâche pause 10:00 puis Louis (page) 10:03",
     [_act("P1", "pause", "2026-12-30T10:00:05"), _act("L1", "pause", "2026-12-30T10:03:05")],
     [_tache_der("t1", "pause", "P1")], ["L1"], None, "louis"),
    ("tâche pause 10:00 puis Louis autre PC 10:01",
     [_act("P1", "pause", "2026-12-30T10:00:05"), _act("L1", "pause", "2026-12-30T10:01:05")],
     [_tache_der("t1", "pause", "P1")], [],
     [_ev("2026-12-30T10:01:00", "louis", "Pause Orbit"), _ev("2026-12-30T10:00:00", "programme", "Pause Orbit")],
     "louis"),
    ("Louis autre PC 10:00 puis tâche Relancer ratée 10:01:30",
     [_act("L1", "pause", "2026-12-30T10:00:05"), _act("R1", "relancer", "2026-12-30T10:01:35", ok=False)],
     [_tache_der("t2", "relancer", "R1")], [],
     [_ev("2026-12-30T10:01:30", "programme", "Relancer Orbit", "echec"),
      _ev("2026-12-30T10:00:00", "louis", "Pause Orbit")], "louis"),
    ("Louis 10:00, appli relancée, historique pas lu", [_act("L1", "pause", "2026-12-30T10:00:05")],
     [_tache_der("t1", "pause", "P0")], [], None, None),
    ("tâche pause 10:00 supprimée ensuite, historique lu", [_act("P1", "pause", "2026-12-30T10:00:05")], [], [],
     [_ev("2026-12-30T10:00:00", "programme", "Pause Orbit")], "programme"),
]


@pytest.mark.parametrize("nom,dernieres,taches,mes,histo,attendu", SCENARIOS_QUI, ids=[s[0] for s in SCENARIOS_QUI])
def test_c1_qui_a_voulu_scenarios_du_relecteur(qapp, page, nom, dernieres, taches, mes, histo, attendu):
    """Historique : seulement les événements réussis du même sens, le plus proche de l'action (relecteur C1)."""
    page.etat.donnees = etat_flux(dernieres=dernieres)
    page.prog["liste"] = {"taches": taches, "max": 20}
    page.mes_ordres = set(mes)
    page.inc["historique"] = {"evenements": histo} if histo is not None else None
    assert page.qui_a_voulu("orbit", {"etat": "eteint", "pause": {"jusqua": "2026-12-30T12:00:00"}}) == attendu


def test_c1_historique_lu_une_fois_pour_attribuer(qapp, page):
    """Pause à attribuer et historique jamais lu : la vue Sites le lit UNE fois (puis au plus toutes les 60 s), et
    la pastille passe de « voulue » à « demandée par Louis »."""
    fin = "2026-12-30T10:00:05"
    page.faux.historique_qui = True
    montrer(qapp, page, pastilles={"orbit": {"etat": "eteint", "pause": {"jusqua": None}}},
            dernieres=[_act("L1", "pause", fin)])
    page.choisir("orbit")
    assert attendre(qapp, lambda: "en pause (demandée par Louis)" in page.fiche.lignes["pastille"].text(), 5), \
        page.fiche.lignes["pastille"].text()
    lus = [a for a in page.faux.appels if a[1].startswith("/v2/historique")]
    assert len(lus) == 1, "historique lu une fois"
    poser(qapp, page, pastilles={"orbit": {"etat": "eteint", "pause": {"jusqua": None}}},
          dernieres=[_act("L1", "pause", fin)])
    attendre(qapp, lambda: False, 0.2)
    assert len([a for a in page.faux.appels if a[1].startswith("/v2/historique")]) == 1, "pas de 2e lecture avant 60 s"
    assert "en pause (demandée par Louis)" in page.fiche.lignes["pastille"].text(), page.fiche.lignes["pastille"].text()


def test_c1_echap_annule_les_confirmations(qapp):
    """Échap (socle J6, ui.cadre.Cadre.keyPressEvent -> page.annuler_confirmation()) : clic sur « Éteindre » puis
    Échap -> 0 action envoyée, le bouton reprend son libellé ; idem pour la suppression d'une tâche ; Échap sans
    confirmation en cours ne fait rien (rend False)."""
    from app3.fenetre import Fenetre
    theme.appliquer(qapp, "pale")
    faux = FauxRelais()
    _une_tache(faux)
    f = Fenetre({"relais": "127.0.0.1:9", "jeton": "x" * 20, "theme": "pale"})
    page = f.pages["sites"]
    page.acces = requetes.Acces(lambda: ("127.0.0.1:1", "jeton-de-test"), faire_=faux)
    page.etat.connexion = "en_ligne"
    try:
        f.resize(1366, 768)
        f.show()
        f.aller("sites", anime=False)
        page.etat.recevoir("complet", etat_flux())
        attendre(qapp, lambda: False, 0.1)
        page.choisir("orbit")
        b = page.fiche.boutons["eteindre"]
        QTest.mouseClick(b, Qt.MouseButton.LeftButton)
        assert b.texte == "Annuler" and page.fiche.b_confirmer.isVisible()
        QTest.keyClick(f, Qt.Key.Key_Escape)
        attendre(qapp, lambda: False, 0.3)
        assert page.confirmation is None and b.texte == "Éteindre" and not page.fiche.b_confirmer.isVisible()
        assert not [a for a in faux.appels if a[1].startswith("/v3/site/")], "aucune action envoyée"
        assert page.annuler_confirmation() is False, "rien à annuler"
        page.sous.choisir("programmation")
        assert attendre(qapp, lambda: len(page.tableau_prog.lignes) == 1, 5)
        page.tableau_prog.choisir("p-0000abcd")
        QTest.mouseClick(page.b_supprimer, Qt.MouseButton.LeftButton)
        assert page.b_supprimer.texte == "Annuler"
        QTest.keyClick(f, Qt.Key.Key_Escape)
        attendre(qapp, lambda: False, 0.3)
        assert page.prog["suppression"] is None and page.b_supprimer.texte == "Supprimer"
        assert not page.b_confirmer_suppr.isVisible()
        assert not [a for a in faux.appels if a[0] == "DELETE"], "aucune suppression envoyée"
    finally:
        page.acces.arreter()
        f.close()
