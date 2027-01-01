"""Tests des onglets Tailscale et Système (J4 lot A2) : fonctions pures, pages avec faux transport (réponses au
format du relais J4), coffre commun avec la 2.0, et la règle du jeton du devis (lu au geste seulement, jamais gardé :
ni en mémoire après le délai, ni dans un journal, ni dans un fichier, ni dans un message d'erreur).

En direct (facultatif) : A2_URL=<relais d'essai sur l'arbre fusionné J4> A2_JETON=<fichier du jeton de TEST>
A2_JETON_DEVIS=<FAUX jeton du devis du banc banc_J14_lotS2.py> : vraie route /v3/jeton-devis, vrai délai de 30 s.
"""
import gc
import hashlib
import json
import logging
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit
from PySide6.QtWidgets import QWidget as QWidget_

from conftest import attendre
from app3 import page_systeme as PS
from app3 import page_tailscale as PT
from app3 import requetes
from app3.ui import cartes, theme

_DEBUT, _FIN = "FAUX-jeton-devis-", "x7Qp2LmN9sRt4VwZ"     # factice : jamais le vrai


def jeton_faux():
    """Fabriqué à chaque appel : le module ne garde pas le jeton entier (sinon la fouille de la mémoire le
    trouverait dans les variables globales du test)."""
    return _DEBUT + _FIN


LONGUEUR = len(_DEBUT) + len(_FIN)


# ================================================================== réponses au format du relais (J4 lot S2)
def rep_tailscale(sans=(), en_plus=()):
    apps = [
        {"nom": "atelier", "ip": "100.64.0.10", "os": "linux", "proprietaire": "Louis Factice", "partage": False,
         "role": "serveur", "en_ligne": True, "actif": False, "vu": None, "vu_il_y_a_s": None},
        {"nom": "pc-fixe", "ip": "100.64.0.22", "os": "windows", "proprietaire": "louis.factice@exemple.fr",
         "partage": False, "role": "appareil", "en_ligne": True, "actif": True, "vu": None, "vu_il_y_a_s": None},
        {"nom": "pc-portable", "ip": "100.64.0.21", "os": "windows", "proprietaire": "Louis Factice",
         "partage": False, "role": "appareil", "en_ligne": False, "actif": False, "vu": "2026-12-24T10:00:00",
         "vu_il_y_a_s": 3600},
        {"nom": "pc-romain", "ip": "100.64.0.26", "os": "windows", "proprietaire": "romain.factice", "partage": True,
         "role": "appareil", "en_ligne": True, "actif": False, "vu": None, "vu_il_y_a_s": None},
    ]
    apps = [a for a in apps if a["nom"] not in sans] + list(en_plus)
    return {"heure": "2026-12-24T22:00:00", "disponible": True, "message": "", "appareils": apps,
            "connectes": [{"nom": "pc-fixe", "ip": "100.64.0.22", "proprietaire": "louis.factice@exemple.fr",
                           "pourquoi": ["tailscale", "site:devis", "site:famille"], "sites": ["devis", "famille"],
                           "derniere": "2026-12-24T21:58:00"}],
            "nb_en_ligne": sum(1 for a in apps if a["en_ligne"])}


def rep_systeme(securite=None):
    return {"heure": "2026-12-24T22:00:00", "duree_ms": 40,
            "resume": {"niveau": "attention", "texte": "À voir : sauvegardes",
                       "parties": {"majsys": "ok", "securite": "ok", "disque": "ok", "latence": "ok",
                                   "sauvegardes": "attention", "supervision": "ok", "root": "attention"}},
            "majsys": {"nb": 2, "nb_securite": 1, "paquets": [
                {"nom": "apt", "version": "3.0.4", "depuis": "3.0.3", "securite": True},
                {"nom": "tailscale", "version": "1.92.1", "depuis": "1.90.9", "securite": False}],
                "redemarrage": {"requis": True}, "derniere_maj": "2026-11-30T14:44:58", "verifie": "2026-12-24T21:59:00",
                "resume": {"niveau": "attention", "texte": "2 mises à jour, dont 1 de sécurité"}},
            "securite": securite if securite is not None else {
                "recent": {"refus_1h": 1, "refus_24h": 3, "reussies_24h": 2},
                "dernieres_reussies": [{"quand": "2026-12-24T17:00:00", "utilisateur": "louis", "ip": "100.64.0.21",
                                        "methode": "clé", "appareil": None}],
                "serie": {"en_cours": False}, "ssh": {"actif": True, "ecoute": ["0.0.0.0"]},
                "resume": {"niveau": "ok", "texte": "Rien d'anormal"}},
            "disque": {"disques": [{"nom": "nvme0", "modele": "SSD factice", "capacite_o": 256e9, "usure_pct": 3,
                                    "temperature_c": 38, "heures": 6012, "ecrit_to": 9.6, "reserve_pct": 100,
                                    "erreurs_media": 0}],
                       "resume": {"niveau": "ok", "texte": "Disque en bonne santé"}},
            "sauvegardes": {"resume": {"niveau": "attention", "texte": "Orbit : à regarder"},
                            "elements": [{"id": "devis", "nom": "Serveur de devis", "derniere": "2026-12-24T20:00:00",
                                          "etat": "ok", "detail": "contrôlée"},
                                         {"id": "orbit", "nom": "Orbit", "derniere": None, "etat": "absente",
                                          "detail": "aucune sauvegarde trouvée"}],
                            "disque_externe": {"present": False, "detail": "même SSD"}},
            "supervision": {"active": True, "relances_24h": 0, "gardiens": [
                {"unite": "orbit-gardien", "nom": "Gardien d'Orbit", "etat": "ok", "detail": "actif",
                 "battement": {"disponible": True, "age_s": 12}, "relances": []},
                {"unite": "cloud-gardien", "nom": "Gardien du cloud", "etat": "fige", "detail": "battement figé ; x",
                 "battement": {"disponible": True, "age_s": 900}, "relances": [], "alerte": None}]},
            "root": {"installe": True, "sha256": "ab" * 32, "sha256_reference": "ab" * 32, "conforme": True,
                     "modifie_le": "2026-12-20T10:00:00", "taille_o": 4096, "message": ""}}


def rep_latence(h):
    t0 = 1766600000
    pts = [{"t": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0 + i * 240)), "local": 9,
            "https": (None if i == 5 else 200 + i)} for i in range(20)]
    s = {"id": "orbit", "nom": "Orbit", "local": {"moyenne_ms": 9}, "https": {"moyenne_ms": 210, "max_ms": 219,
                                                                              "p95_ms": 218},
         "nb": 20, "sans_reponse_https": 1, "points": pts}
    return {"heure": pts[-1]["t"], "h": h, "pas_s": 240 if h == 24 else 1800, "depuis": "2026-12-17T22:00:00",
            "sites": [s]}


def rep_applis():
    return {"heure": "2026-12-24T22:00:00", "disponible": True, "applis": [
        {"id": "monitoring", "nom": "Monitoring", "github": {"version": "2.1", "date": "2026-12-24", "erreur": None},
         "installees": [{"pc": "pc-fixe", "version": "2.1", "vu": "2026-12-24T21:00:00", "a_jour": True},
                        {"pc": "pc-portable", "version": "2.0", "vu": "2026-12-23T08:00:00", "a_jour": False}],
         "message": ""},
        {"id": "cartable", "nom": "Cartable", "github": {"version": "1.2.0", "date": "2026-12-23", "erreur": None},
         "installees": [], "message": ""},
        {"id": "atelier", "nom": "Atelier", "github": {"version": "1.10", "date": None, "erreur": None},
         "installees": [], "message": "l'appli n'envoie pas sa version : version installée inconnue"}]}


class FauxRelais:
    """Faux transport de requetes.Acces (et du fil jetable du jeton) : réponses ci-dessus, chemins notés."""

    def __init__(self):
        self.chemins = []
        self.verrou = threading.Lock()
        self.tailscale = rep_tailscale()
        self.systeme = rep_systeme()
        self.code_jeton = 200
        self.latence_lente = None

    def n(self, debut):
        with self.verrou:
            return sum(1 for c in self.chemins if c.startswith(debut))

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        with self.verrou:
            self.chemins.append(chemin)
        if chemin == "/v3/tailscale":
            return 200, json.loads(json.dumps(self.tailscale)), 100
        if chemin == "/v3/systeme":
            return 200, json.loads(json.dumps(self.systeme)), 100
        if chemin.startswith("/v2/latence"):
            h = int(chemin.split("h=")[1])
            if self.latence_lente and h == 24:
                time.sleep(self.latence_lente)
            return 200, rep_latence(h), 100
        if chemin == "/v3/applis":
            return 200, rep_applis(), 100
        if chemin == "/v3/jeton-devis":
            if self.code_jeton != 200:
                return self.code_jeton, {"erreur": "jeton du relais seulement"}, 10
            return 200, {"jeton": jeton_faux(), "masquer_apres_s": 30, "heure": "2026-12-24T22:00:00"}, 60
        return 404, {"erreur": "Route inconnue"}, 0


class FauxKeyring:
    def __init__(self):
        self.d = {}

    def get_password(self, service, nom):
        return self.d.get((service, nom))

    def set_password(self, service, nom, v):
        self.d[(service, nom)] = v

    def delete_password(self, service, nom):
        self.d.pop((service, nom), None)


# ================================================================== fonctions pures
def test_proprietaire_jamais_une_adresse_mail():
    assert PT.proprietaire("louis.factice@exemple.fr") == "louis.factice"
    assert PT.proprietaire("Louis Factice") == "Louis Factice"
    assert PT.proprietaire(None) == "—"


@pytest.mark.skipif(os.environ.get("MONITORING_CI") == "1", reason="copie GitHub : noms masqués, ordre alphabétique différent")
def test_ordre_fixe_serveurs_puis_noms_jamais_par_etat():
    r = rep_tailscale()["appareils"]
    noms = [a["nom"] for a in sorted(r, key=PT.cle_ordre)]
    assert noms == ["atelier", "pc-portable", "pc-fixe", "pc-romain"]
    r[2]["en_ligne"] = True                                   # un appareil qui se connecte ne bouge pas
    assert [a["nom"] for a in sorted(r, key=PT.cle_ordre)] == noms


def test_vu_il_y_a_compte_sur_l_horloge_du_serveur():
    a = rep_tailscale()["appareils"][2]
    assert PT.texte_presence(a, 0) == ("hors ligne · vu il y a 1 h 00", "eteint")
    assert PT.texte_presence(a, 1800) == ("hors ligne · vu il y a 1 h 30", "eteint")
    c = rep_tailscale()["connectes"][0]
    d = PT.detail_connecte(c, "2026-12-24T22:00:00", 60)       # derniere 21:58, réponse 22:00, + 60 s écoulées
    assert d == "louis.factice · échange avec le serveur, devis, site familial · il y a 3 min"


def test_latence_trous_et_resume():
    s = rep_latence(24)["sites"][0]
    h, l = PS.points_latence(s)
    assert len(h) == 20 and h[5][1] is None and l[5][1] == 9
    assert PS.resume_latence(s) == "HTTPS moy. 210 ms · p95 218 ms · max 219 ms · local 9 ms · 1 sans réponse"
    assert PS.resume_latence({"nb": 0}) == "Pas encore de mesures sur la période."
    assert PS.ms_txt(1500) == "1,5 s"


def test_versions_installees_par_pc():
    a = rep_applis()["applis"][0]
    lignes = PS.lignes_installees(a, ["pc-portable", "pc-fixe", "serveur"])
    assert [(x[0], x[2], x[3]) for x in lignes] == [("pc-portable", "attention", "2.1 à installer"),
                                                     ("pc-fixe", "ok", "à jour"),
                                                     ("serveur", "eteint", "inconnue")]
    a["installees"].append({"pc": "serveur", "version": "3.0-dev", "vu": None, "a_jour": False})
    assert PS.lignes_installees(a, ["serveur"])[0][3] == "plus récente", "version pas encore publiée"
    assert PS.cle_version("2.10") > PS.cle_version("2.9") and PS.cle_version("2.0") == PS.cle_version("2")


def test_sha256_en_deux_lignes_completes():
    assert "".join(PS.sha_lignes("ab" * 32)) == "ab" * 32


def posees(*listes):
    """Toutes les lignes des listes sont posées (J6, D3 : elles viennent par lots après la réponse)."""
    return all(l.poses == len(l.cles) for l in listes)


# ================================================================== Tailscale (page)
@pytest.fixture
def relais():
    return FauxRelais()


@pytest.fixture
def ts(qapp, relais):
    theme.appliquer(qapp, "pale")
    p = PT.PageTailscale(acces=requetes.Acces(lambda: ("x", "y"), faire_=relais))
    p.resize(1300, 640)
    yield p
    p.hide()
    p.deleteLater()


def textes(w):
    res = []
    for x in w.findChildren(QLabel):
        res.append(x.text())
    for x in w.findChildren(cartes.TexteLeger):
        res.append(x.text())
    return res


@pytest.mark.skipif(os.environ.get("MONITORING_CI") == "1", reason="copie GitHub : noms masqués, ordre alphabétique différent")
def test_tailscale_rien_demande_onglet_cache_puis_lecture(qapp, ts, relais):
    qapp.processEvents()
    assert relais.n("/v3/tailscale") == 0, "onglet jamais affiché : aucune demande"
    ts.show()
    assert attendre(qapp, lambda: ts.rep is not None and posees(ts.appareils, ts.connectes), 5)
    assert relais.n("/v3/tailscale") == 1
    tout = " ".join(textes(ts))
    assert "@" not in tout, "aucune adresse e-mail à l'écran"
    assert "100.64.0.21" in tout and "vu il y a 1 h" in tout
    assert ts.appareils.cles == ["atelier|100.64.0.10", "pc-portable|100.64.0.21", "pc-fixe|100.64.0.22",
                                 "pc-romain|100.64.0.26"]
    assert ts.c_en_ligne.chiffre.valeur == "3"
    ts.hide()
    ts.tic()
    assert relais.n("/v3/tailscale") == 1, "onglet caché : plus de demande"


def test_tailscale_copier_l_adresse(qapp, ts, relais):
    ts.show()
    assert attendre(qapp, lambda: ts.rep is not None and posees(ts.appareils, ts.connectes), 5)
    ligne = ts.appareils.lignes["pc-fixe|100.64.0.22"]
    ligne.copier.click()
    assert QGuiApplication.clipboard().text() == "100.64.0.22"
    assert ligne.copier.texte == "Copié"


def test_tailscale_rien_ne_bouge_sous_la_souris(qapp, ts, relais):
    ts.show()
    assert attendre(qapp, lambda: ts.rep is not None and posees(ts.appareils, ts.connectes), 5)
    for _ in range(5):                                        # mise en page des lignes posées
        qapp.processEvents()
    liste = ts.appareils
    avant = list(liste.cles)
    geo = {k: liste.lignes[k].mapTo(ts, liste.lignes[k].rect().topLeft()) for k in avant}
    liste.gele = lambda: True                                 # souris sur la liste
    nouveau = {"nom": "aaa-nouveau", "ip": "192.0.2.9", "os": "linux", "proprietaire": "X", "role": "appareil",
               "en_ligne": True}
    relais.tailscale = rep_tailscale(sans=("pc-fixe",), en_plus=(nouveau,))
    ts.t_demande = -1e9
    ts.tic()
    assert attendre(qapp, lambda: "aaa-nouveau|192.0.2.9" in liste.cles, 5)
    qapp.processEvents()
    assert liste.cles[:4] == avant, "aucune ligne n'a changé de place"
    assert liste.cles[-1] == "aaa-nouveau|192.0.2.9", "le nouveau s'ajoute en bas"
    assert "pc-fixe|100.64.0.22" in liste.partis, "le disparu reste grisé à sa place"
    assert {k: liste.lignes[k].mapTo(ts, liste.lignes[k].rect().topLeft()) for k in avant} == geo
    n = liste.nb_refaites
    del liste.gele                                            # la souris sort : tout se range
    liste._ranger()
    assert liste.nb_refaites == n + 1
    assert liste.cles == ["atelier|100.64.0.10", "aaa-nouveau|192.0.2.9", "pc-portable|100.64.0.21",
                          "pc-romain|100.64.0.26"]


def test_tailscale_lien_vers_les_journaux_des_sites(qapp, ts, monkeypatch):
    vus = []
    import app3.vue_ensemble as VE
    monkeypatch.setattr(VE, "ouvrir", lambda w, cle, filtre=None: vus.append((cle, filtre)))
    ts.b_journaux.click()
    assert vus == [("sites", {"vue": "logs"})]


# ================================================================== Système (page)
@pytest.fixture
def coffre():
    ecrit = {}
    c = PS.Coffre(kr=FauxKeyring(), lire_brut=lambda: dict(ecrit), ecrire=lambda **k: ecrit.update(k))
    c.ecrit = ecrit
    return c


@pytest.fixture
def sy(qapp, relais, coffre):
    theme.appliquer(qapp, "pale")
    p = PS.PageSysteme(acces=requetes.Acces(lambda: ("x", "jeton-relais-test"), faire_=relais), coffre=coffre)
    p.resize(1300, 640)
    yield p
    p.hide()
    p.deleteLater()


def test_systeme_etat_toutes_les_parties(qapp, sy, relais):
    sy.show()
    v = sy.vues["etat"]
    assert attendre(qapp, lambda: v.rep is not None, 5)
    assert relais.n("/v3/systeme") == 1 and relais.n("/v2/latence") == 0 and relais.n("/v3/applis") == 0, \
        "seule la vue affichée lit"
    assert relais.n("/v3/jeton-devis") == 0, "le jeton n'est jamais lu sans geste"
    assert v.c_maj.chiffre.valeur == "2" and "Redémarrage requis" in v.maj_lignes[0].text()
    assert v.root_etat.texte == "Installé" and "".join(t.text() for t in v.root_sha) == "ab" * 32
    assert [w.pastille.ton for w in (v.sauv.lignes["devis"], v.sauv.lignes["orbit"])] == ["ok", "danger"]
    assert v.gard.lignes["cloud-gardien"].pastille.ton == "danger"
    assert "À voir : sauvegardes" in sy.statut.text()


def test_systeme_une_partie_en_panne_ne_cache_pas_les_autres(qapp, sy, relais):
    relais.systeme = rep_systeme(securite={"erreur": "journal SSH illisible"})
    sy.show()
    v = sy.vues["etat"]
    assert attendre(qapp, lambda: v.rep is not None, 5)
    assert "lecture impossible : journal SSH illisible" in v.c_secu.detail.text()
    assert v.c_maj.chiffre.valeur == "2" and v.c_disque.chiffre.valeur == "3"


def test_systeme_latence_24h_7j(qapp, sy, relais):
    sy.show()
    sy.montrer("latence")
    v = sy.vues["latence"]
    assert attendre(qapp, lambda: v.rep is not None, 5)
    g = v.cartes["orbit"].graphique
    assert [s.nom for s in g.series] == ["HTTPS", "local"] and g.series[0].vs[5] is None
    assert v.cartes["orbit"].resume.text().startswith("HTTPS moy. 210 ms")
    v.periodes.choisir("168")
    assert attendre(qapp, lambda: v.rep is not None and v.rep["h"] == 168, 5)
    assert relais.n("/v2/latence?h=168") == 1


def test_systeme_latence_reponse_d_une_periode_quittee_ignoree(qapp, sy, relais):
    relais.latence_lente = .4
    sy.show()
    sy.montrer("latence")
    v = sy.vues["latence"]
    v.periodes.choisir("168")                                 # avant que la réponse 24 h n'arrive
    assert attendre(qapp, lambda: relais.n("/v2/latence?h=24") == 1 and not v.acces.en_vol("latence24"), 5)
    assert attendre(qapp, lambda: v.rep is not None and v.rep["h"] == 168, 5)
    qapp.processEvents()
    assert v.rep["h"] == 168 and v.h == 168


def test_systeme_applis(qapp, sy, relais):
    sy.show()
    sy.montrer("applis")
    v = sy.vues["applis"]
    assert attendre(qapp, lambda: v.rep is not None, 5)
    c = v.cartes["monitoring"]
    assert c.chiffre.valeur == "2.1" and c.detail.text() == "publiée le 24/12/2026"
    assert c.pcs.lignes["pc-portable"].etiquette.texte == "2.1 à installer"
    assert v.cartes["atelier"].message.text().startswith("l'appli n'envoie pas sa version")


# ================================================================== coffre (le même que la 2.0)
def test_coffre_meme_entrees_que_la_2_0(qapp):
    """La 3.0 lit ce que la 2.0 a rangé (libellés dans config.json, valeurs dans keyring « Monitoring-coffre ») et
    inversement : aucune valeur recopiée."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app import coffre as coffre20
    kr = FauxKeyring()
    conf = {}
    c20 = coffre20.Coffre(conf, kr=kr, ecrire=lambda c: None)
    ident = c20.ajouter("Jeton Orbit")
    c20.definir_valeur(ident, "valeur-factice-orbit")
    c30 = PS.Coffre(kr=kr, lire_brut=lambda: dict(conf), ecrire=lambda **k: conf.update(k))
    assert c30.libelle(ident) == "Jeton Orbit" and c30.lire_valeur(ident) == "valeur-factice-orbit"
    i2 = c30.ajouter("Clé d'API")
    c30.definir_valeur(i2, "valeur-factice-api")
    c20b = coffre20.Coffre(conf, kr=kr, ecrire=lambda c: None)
    assert c20b.libelle(i2) == "Clé d'API" and c20b.lire_valeur(i2) == "valeur-factice-api"
    assert set(kr.d) == {(PS.SERVICE_COFFRE, ident), (PS.SERVICE_COFFRE, i2)}, "un seul exemplaire de chaque valeur"
    assert "valeur-factice" not in json.dumps(conf), "aucune valeur dans config.json"


def test_coffre_supprimer_en_deux_clics_a_deux_endroits(qapp, sy, coffre):
    sy.show()
    sy.montrer("coffre")
    qapp.processEvents()
    assert attendre(qapp, lambda: posees(sy.vues["coffre"].coffre.liste), 5)
    l = next(iter(sy.vues["coffre"].coffre.liste.lignes.values()))
    n = len(coffre.entrees())
    place_suppr = l.b_suppr.geometry()
    l.b_suppr.click()
    qapp.processEvents()
    assert l.b_suppr.texte == "Annuler" and l.b_suppr.geometry() == place_suppr, "« Annuler » au même endroit"
    assert l.b_confirmer.isVisible() and not l.b_remplacer.isVisible()
    assert not l.b_confirmer.mapTo(l, l.b_confirmer.rect().topLeft()).x() >= place_suppr.left(), "Confirmer à gauche"
    l.b_suppr.click()                                         # 2e clic au même endroit = Annuler (double-clic sûr)
    assert len(coffre.entrees()) == n and l.b_suppr.texte == "Supprimer"
    l.b_suppr.click()
    l.b_confirmer.click()
    assert len(coffre.entrees()) == n - 1


def test_coffre_valeur_affichee_10s_puis_masquee(qapp, sy, coffre, monkeypatch):
    monkeypatch.setattr(PS, "COFFRE_AFFICHE_S", 0.3)
    ident = coffre.entrees()[0]["id"]
    coffre.definir_valeur(ident, "valeur-factice-coffre")
    sy.show()
    sy.montrer("coffre")
    qapp.processEvents()
    assert attendre(qapp, lambda: posees(sy.vues["coffre"].coffre.liste), 5)
    l = sy.vues["coffre"].coffre.liste.lignes[ident]
    l.maj()
    assert l.val.text() == PS.MASQUE
    l.b_voir.click()
    assert l.val.text() == "valeur-factice-coffre"
    assert attendre(qapp, lambda: l.val.text() == PS.MASQUE, 3)


# ================================================================== jeton du devis : la règle 1
def empreinte(v):
    return hashlib.sha256(v.encode("utf-8")).hexdigest()


EMPREINTE = empreinte(jeton_faux())


def references_vivantes(empreinte_cible=EMPREINTE, longueur=LONGUEUR):
    """Où le jeton est-il encore référencé ? Conteneurs suivis par le ramasse-miettes, variables locales de TOUS les
    cadres de TOUS les fils (y compris les fils de requetes.Acces), textes de tous les widgets, presse-papiers."""
    vus = []

    def egal(x):
        return isinstance(x, str) and len(x) == longueur and empreinte(x) == empreinte_cible

    def fouiller(o, chemin, prof=0):
        if prof > 4:
            return
        if egal(o):
            vus.append(chemin)
        elif isinstance(o, dict):
            for k, v in list(o.items()):
                fouiller(v, f"{chemin}[{k!r}]", prof + 1)
        elif isinstance(o, (list, tuple, set, frozenset)):
            for i, v in enumerate(list(o)):
                fouiller(v, f"{chemin}[{i}]", prof + 1)
    gc.collect()
    for o in gc.get_objects():
        if isinstance(o, dict) and any(egal(v) for v in list(o.values())):
            vus.append(f"dict {list(o)[:6]}")
        elif isinstance(o, (list, tuple, set)) and any(egal(v) for v in list(o)):
            vus.append(f"{type(o).__name__} de {len(o)}")
    for tid, cadre in sys._current_frames().items():
        f = cadre
        while f is not None:
            for nom, v in list(f.f_locals.items()):
                fouiller(v, f"fil {tid} {f.f_code.co_name}:{nom}")
            f = f.f_back
    for w in QApplication.allWidgets():
        txt = getattr(w, "text", None)
        textes_w = [txt()] if callable(txt) else []
        if isinstance(w, QLineEdit):
            textes_w.append(w.placeholderText())
        for t in textes_w + [w.toolTip()]:
            if not isinstance(t, str):
                continue
            if egal(t):
                vus.append(f"widget {type(w).__name__}")
    if egal(QGuiApplication.clipboard().text()):
        vus.append("presse-papiers")
    return vus


class Collecteur(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lignes = []

    def emit(self, r):
        self.lignes.append(self.format(r))


def fichiers_contenant(dossiers, texte, depuis=0.0):
    """Fichiers (modifiés depuis `depuis`) qui contiennent le texte. Les journaux de l'outil qui lance les tests
    (dossiers « tasks » de Claude, qui recopient les sorties de commandes) ne sont pas ceux de l'appli : ignorés."""
    res = []
    for d in dossiers:
        for racine, _ds, fs in os.walk(d):
            if os.sep + "tasks" in racine:
                continue
            for f in fs:
                p = os.path.join(racine, f)
                try:
                    if os.path.getmtime(p) >= depuis and texte.encode() in open(p, "rb").read():
                        res.append(p)
                except OSError:
                    pass
    return res


@pytest.fixture
def jeton_page(qapp, sy):
    sy.show()
    sy.montrer("coffre")
    qapp.processEvents()
    return sy.vues["coffre"].jeton


def test_jeton_lu_seulement_au_geste_puis_oublie_apres_le_delai(qapp, sy, relais, jeton_page, monkeypatch, capfd):
    monkeypatch.setattr(PS, "JETON_AFFICHE_S", 1)            # le vrai délai (30 s) : test en direct plus bas
    debut = time.time() - 1
    log = Collecteur()
    logging.getLogger().addHandler(log)
    logging.getLogger().setLevel(logging.DEBUG)
    try:
        qapp.processEvents()
        assert relais.n("/v3/jeton-devis") == 0, "aucune lecture avant le geste"
        assert jeton_page.valeur.text() == PS.MASQUE
        jeton_page.b_voir.click()
        assert attendre(qapp, jeton_page.affiche, 5)
        assert relais.n("/v3/jeton-devis") == 1, "une lecture par geste"
        assert empreinte(jeton_page.valeur.text()) == EMPREINTE
        assert jeton_page.compte.text() == "recaché dans 1 s"
        assert attendre(qapp, lambda: not jeton_page.affiche(), 4), "recaché au bout du délai"
        for _ in range(5):
            qapp.processEvents()
        assert references_vivantes() == [], "plus aucune référence au jeton après le délai"
        assert relais.n("/v3/jeton-devis") == 1, "jamais relu sans geste (aucun cache, aucune relecture)"
    finally:
        logging.getLogger().removeHandler(log)
    sortie = capfd.readouterr()
    assert _FIN not in sortie.out + sortie.err, "jamais écrit sur la sortie"
    assert not any(_FIN in l for l in log.lignes), "jamais dans un journal"
    assert fichiers_contenant([os.environ["MONITORING_DOSSIER"]], _FIN) == [], "rien dans les réglages"
    dossiers = [tempfile.gettempdir(), str(Path.home() / ".config"), str(Path(__file__).resolve().parent.parent)]
    assert fichiers_contenant(dossiers, _FIN, debut) == [], "aucun fichier écrit pendant le test ne le contient"


def test_jeton_copie_puis_presse_papiers_vide(qapp, relais, jeton_page, monkeypatch):
    jeton_page.b_copier.click()
    assert attendre(qapp, lambda: empreinte(QGuiApplication.clipboard().text()) == EMPREINTE, 5)
    assert not jeton_page.affiche(), "Copier ne montre pas le jeton"
    pp = PS.presse_papiers()
    assert pp.empreinte == EMPREINTE and references_vivantes() == ["presse-papiers"], "seule l'empreinte est gardée"
    pp.t.start(200)                                           # délai raccourci (30 s en vrai)
    assert attendre(qapp, lambda: QGuiApplication.clipboard().text() == "", 3)
    assert references_vivantes() == []


def test_presse_papiers_ne_vide_pas_ce_que_louis_a_copie_ensuite(qapp):
    pp = PS.presse_papiers()
    pp.copier("secret-factice", 30)
    QGuiApplication.clipboard().setText("autre chose")
    assert pp.effacer() is False and QGuiApplication.clipboard().text() == "autre chose"


def test_jeton_recache_quand_la_page_est_quittee(qapp, sy, jeton_page):
    jeton_page.b_voir.click()
    assert attendre(qapp, jeton_page.affiche, 5)
    sy.hide()
    assert jeton_page.valeur.text() == PS.MASQUE
    assert references_vivantes() == []


def test_jeton_reponse_apres_cacher_jamais_montree(qapp, sy, relais, jeton_page):
    lent = FauxRelais()

    def faire(*a):
        time.sleep(.3)
        return lent(*a)
    jeton_page.acces._faire = faire
    jeton_page.b_voir.click()
    jeton_page.b_voir.click()                                 # 2e clic (double-clic) : annule la lecture en cours
    assert jeton_page.attente is None
    assert attendre(qapp, lambda: lent.n("/v3/jeton-devis") == 1, 3)
    for _ in range(20):
        qapp.processEvents()
        time.sleep(.02)
    assert not jeton_page.affiche() and references_vivantes() == []


def test_jeton_refuse_message_sans_secret(qapp, relais, jeton_page):
    relais.code_jeton = 403
    jeton_page.b_voir.click()
    assert attendre(qapp, lambda: jeton_page.message.text() != "", 5)
    assert jeton_page.message.text() == "Jeton indisponible : jeton du relais seulement"
    assert not jeton_page.affiche()
    assert "jeton-relais-test" not in jeton_page.message.text()


# ================================================================== en direct (banc A2)
A2_URL = os.environ.get("A2_URL", "")
A2_JETON = os.environ.get("A2_JETON", "")
A2_JETON_DEVIS = os.environ.get("A2_JETON_DEVIS", "")
direct = pytest.mark.skipif(not (A2_URL and A2_JETON and A2_JETON_DEVIS),
                            reason="A2_URL / A2_JETON / A2_JETON_DEVIS absents (banc A2 non lancé)")


@direct
def test_direct_jeton_vrai_delai_30s(qapp, coffre):
    """Vraie route /v3/jeton-devis (FAUX jeton du banc), vrai délai de 30 s ; puis aucune trace."""
    cible = empreinte(Path(A2_JETON_DEVIS).read_text(encoding="utf-8").strip())
    longueur = len(Path(A2_JETON_DEVIS).read_text(encoding="utf-8").strip())
    acces = requetes.Acces(lambda j=Path(A2_JETON).read_text(encoding="utf-8").strip(): (A2_URL, j))
    p = PS.PageSysteme(acces=acces, coffre=coffre)
    p.resize(1366, 700)
    p.show()
    p.montrer("coffre")
    cj = p.vues["coffre"].jeton
    try:
        cj.b_voir.click()
        assert attendre(qapp, cj.affiche, 10), cj.message.text()
        assert empreinte(cj.valeur.text()) == cible
        t0 = time.monotonic()
        assert attendre(qapp, lambda: not cj.affiche(), 35)
        assert 29 <= time.monotonic() - t0 <= 32, "recaché au bout de 30 s"
        for _ in range(5):
            qapp.processEvents()
        assert references_vivantes(cible, longueur) == [], "plus aucune référence au jeton après 30 s"
    finally:
        p.hide()
        acces.arreter()
        p.deleteLater()


# ================================================================== corrections du relecteur (v2)
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QContextMenuEvent, QKeySequence  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from app3.ui.cartes import Carte  # noqa: E402


def page_sys(qapp, largeur, th="pale", relais=None, coffre_plein=True, hauteur=700):
    theme.appliquer(qapp, th)
    relais = relais or FauxRelais()
    ecrit = {}
    c = PS.Coffre(kr=FauxKeyring(), lire_brut=lambda: dict(ecrit), ecrire=lambda **k: ecrit.update(k))
    if coffre_plein:
        for e in c.entrees():
            c.definir_valeur(e["id"], "valeur-factice-" + e["id"])
    p = PS.PageSysteme(acces=requetes.Acces(lambda: ("x", "jr"), faire_=relais), coffre=c)
    p.resize(largeur, hauteur)
    p.show()
    p.montrer("coffre")
    assert attendre(qapp, lambda: posees(p.vues["coffre"].coffre.liste), 5)
    for _ in range(5):
        qapp.processEvents()
    return p, relais, c


def fermer(qapp, p):
    p.hide()
    p.deleteLater()
    qapp.processEvents()


def test_jeton_ni_selection_ni_menu_ni_ctrl_c(qapp):
    p, _r, _c = page_sys(qapp, 1300)
    cj = p.vues["coffre"].jeton
    try:
        cj.b_voir.click()
        assert attendre(qapp, cj.affiche, 5)
        QGuiApplication.clipboard().setText("avant")
        v = cj.valeur
        assert v.contextMenuPolicy() == Qt.ContextMenuPolicy.NoContextMenu and v.focusPolicy() == Qt.FocusPolicy.NoFocus
        for w in (v, cj, cj.zone_valeur, cj.zone_valeur.viewport()):
            QTest.mouseDClick(w, Qt.MouseButton.LeftButton)
            QTest.keySequence(w, QKeySequence(QKeySequence.StandardKey.SelectAll))
            QTest.keySequence(w, QKeySequence(QKeySequence.StandardKey.Copy))
            QApplication.sendEvent(w, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5)))
            qapp.processEvents()
        assert QApplication.activePopupWidget() is None, "aucun menu contextuel"
        assert QGuiApplication.clipboard().text() == "avant", "le jeton n'atteint pas le presse-papiers sans Copier"
        cj.cacher()
        assert references_vivantes() == ["presse-papiers"] or references_vivantes() == []
        assert empreinte(QGuiApplication.clipboard().text()) != EMPREINTE
    finally:
        QGuiApplication.clipboard().clear()
        fermer(qapp, p)


def boutons_page(p):
    cj = p.vues["coffre"].jeton
    bs = {"voir": cj.b_voir, "copier": cj.b_copier}
    for k, l in p.vues["coffre"].coffre.liste.lignes.items():
        for n in ("b_voir", "b_copier", "b_remplacer", "b_suppr"):
            bs[f"{k}.{n}"] = getattr(l, n)
    return bs


@pytest.mark.parametrize("th", ["pale", "vif"])
@pytest.mark.parametrize("largeur", [960, 1100, 1366])
def test_jeton_long_rien_ne_bouge(qapp, th, largeur):
    for n in (43, 64, 128, 512):
        rel = FauxRelais()
        jeton_n = ("J" + "abcdefghij0123456789" * 30)[:n]
        rel_appel = rel.__call__

        def faire(*a, _j=jeton_n, _f=rel_appel):
            if a[3] == "/v3/jeton-devis":
                return 200, {"jeton": _j, "masquer_apres_s": 30}, 60
            return _f(*a)
        p, _r, _c = page_sys(qapp, largeur, th, relais=faire)
        try:
            cj = p.vues["coffre"].jeton
            avant = {k: (b.mapTo(p, QPoint(0, 0)), b.size()) for k, b in boutons_page(p).items()}
            cj.b_voir.click()
            assert attendre(qapp, cj.affiche, 5)
            for _ in range(5):
                qapp.processEvents()
            apres = {k: (b.mapTo(p, QPoint(0, 0)), b.size()) for k, b in boutons_page(p).items()}
            assert apres == avant, f"{n} caractères à {largeur} px ({th}) : un bouton a bougé"
            assert cj.valeur.text() == jeton_n, "le jeton est entier"
            z = cj.zone_valeur
            h = cj.valeur.heightForWidth(z.viewport().width())
            assert cj.valeur.height() >= h - 1, "toutes ses lignes existent (lisible, en défilant au besoin)"
            assert z.verticalScrollBar().maximum() >= max(0, h - z.viewport().height() - 2)
            for k, b in boutons_page(p).items():
                carte = cj if k in ("voir", "copier") else p.vues["coffre"].coffre
                assert b.mapTo(carte, QPoint(b.width(), 0)).x() <= carte.width() - 4, f"{k} sort de sa carte"
        finally:
            fermer(qapp, p)


def clic_a(p, pt):
    w = p.childAt(pt)
    if w is not None:
        QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, w.mapFrom(p, pt))
    return w


def attendre_ms(qapp, ms):
    fin = time.monotonic() + ms / 1000
    while time.monotonic() < fin:
        qapp.processEvents()
        time.sleep(.005)


@pytest.mark.parametrize("sous_la_souris", [True, False])
def test_coffre_double_clic_sur_confirmer_une_seule_suppression(qapp, sous_la_souris):
    p, _r, c = page_sys(qapp, 1300)
    cc = p.vues["coffre"].coffre
    try:
        liste = cc.liste
        ident = liste.cles[1]
        lg = liste.lignes[ident]
        if sous_la_souris:
            liste.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
            lg.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
        n = len(c.entrees())
        clic_a(p, lg.b_suppr.mapTo(p, lg.b_suppr.rect().center()))
        attendre_ms(qapp, 120)
        pt = lg.b_confirmer.mapTo(p, lg.b_confirmer.rect().center())
        clic_a(p, pt)
        attendre_ms(qapp, 120)
        clic_a(p, pt)                                         # 2e clic du double-clic, au même endroit
        attendre_ms(qapp, 200)
        assert len(c.entrees()) == n - 1, "une seule suppression"
        assert not cc.edition.isVisible(), "aucune édition ouverte par le 2e clic"
        assert "None" not in " ".join(textes(cc)), "jamais « None »"
        assert lg.supprimee and not any(b.isEnabled() for b in (lg.b_voir, lg.b_copier, lg.b_remplacer, lg.b_suppr))
        assert lg.val.text() == "supprimée"
    finally:
        fermer(qapp, p)


def etiquette_croise_titre(carte):
    """Géométrie du dessin de ui.cartes.Carte, recalculée ici (indépendamment de page_tailscale)."""
    from PySide6.QtGui import QFontMetricsF
    if not carte.etiquette or carte.legende or not carte.isVisible():
        return False
    W = carte.width()
    ft, fg = QFontMetricsF(carte.f_titre), QFontMetricsF(carte.f_tag)
    if theme.est_vif():
        droite_titre = 20 + ft.horizontalAdvance(carte.titre) + 2
        gauche_eti = W - 12 - fg.horizontalAdvance(f"[ {carte.etiquette} ]")
    else:
        pc = theme.m("carte_pad_c")
        droite_titre = pc + ft.horizontalAdvance(carte.titre)
        gauche_eti = W - pc - (fg.horizontalAdvance(carte.etiquette) + 18)
    return gauche_eti < droite_titre + 6


@pytest.mark.parametrize("th", ["pale", "vif"])
def test_etiquettes_ne_croisent_jamais_le_titre(qapp, th):
    """Mêmes pages redimensionnées de 960 à 1440 px (comme Louis qui élargit la fenêtre)."""
    theme.appliquer(qapp, th)
    rel = FauxRelais()
    ts_ = PT.PageTailscale(acces=requetes.Acces(lambda: ("x", "y"), faire_=rel))
    sy_, _r, _c = page_sys(qapp, 1440, th, relais=rel)
    try:
        ts_.resize(1440, 640)
        ts_.show()
        assert attendre(qapp, lambda: ts_.rep is not None, 5)
        for vue in ("etat", "applis"):
            sy_.montrer(vue)
            assert attendre(qapp, lambda: sy_.vues[vue].rep is not None, 5)
        for largeur in (1440, 1366, 1280, 1200, 1100, 1040, 960):
            ts_.resize(largeur, 640)
            sy_.resize(largeur, 700)
            for pg, vue in [(ts_, None)] + [(sy_, v) for v in ("etat", "latence", "applis", "coffre")]:
                if vue:
                    pg.montrer(vue)
                for _ in range(4):
                    qapp.processEvents()
                for carte in pg.findChildren(Carte):
                    assert not etiquette_croise_titre(carte), f"{largeur} px {th} : « {carte.titre} » / " \
                                                              f"« {carte.etiquette} »"
    finally:
        fermer(qapp, ts_)
        fermer(qapp, sy_)


@pytest.mark.parametrize("th", ["pale", "vif"])
def test_boutons_du_coffre_dans_leur_carte(qapp, th):
    p, _r, _c = page_sys(qapp, 1366, th, hauteur=600)
    try:
        for largeur in (1366, 1280, 1200, 1100, 1040, 1000, 960, 1366):
            p.resize(largeur, 600)
            for _ in range(4):
                qapp.processEvents()
            cc = p.vues["coffre"].coffre
            for k, l in cc.liste.lignes.items():
                for b in (l.b_voir, l.b_copier, l.b_remplacer, l.b_suppr):
                    assert b.mapTo(cc, QPoint(b.width(), 0)).x() <= cc.width() - 4, f"{largeur} px {th} : déborde"
    finally:
        fermer(qapp, p)


def test_etat_960_lignes_sans_chevauchement(qapp):
    """960 × 600 (mode compact) : dans chaque carte de l'état, aucun texte ne recouvre un autre."""
    theme.definir_compact(True)
    try:
        for th in ("pale", "vif"):
            p, _r, _c = page_sys(qapp, 960, th, hauteur=460)
            try:
                p.montrer("etat")
                assert attendre(qapp, lambda: p.vues["etat"].rep is not None, 5)
                for _ in range(5):
                    qapp.processEvents()
                for carte in p.vues["etat"].findChildren(Carte):
                    ws = [w for w in carte.findChildren(QWidget_) if w.isVisible() and
                          isinstance(w, (QLabel, cartes.TexteLeger, cartes.Chiffre))]
                    rects = [(w, w.geometry().translated(w.parentWidget().mapTo(carte, QPoint(0, 0)))) for w in ws]
                    for i, (a, ra) in enumerate(rects):
                        for b, rb in rects[i + 1:]:
                            if a.isAncestorOf(b) or b.isAncestorOf(a):
                                continue
                            assert not ra.intersects(rb), f"{th} « {carte.titre} » : chevauchement"
            finally:
                fermer(qapp, p)
    finally:
        theme.definir_compact(False)


def test_tailscale_etat_avant_le_proprietaire():
    a = rep_tailscale()["appareils"][2]
    assert PT.detail_appareil(a).startswith("hors ligne · vu il y a 1 h 00 · Louis Factice")
