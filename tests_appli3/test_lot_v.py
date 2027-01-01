"""Tests du J3 lot V : Vue d'ensemble (alertes, courbe 12 h, gourmands + Arrêter) et onglet Batterie (aperçu,
statistiques). Fonctions pures, widgets hors écran, puis bout en bout contre le banc du lot V (relais d'essai
~/essais/mv3s, faux relevé, fausse base de 31 jours, jeton de TEST, arrêt d'un `sleep` lancé ici).

Chaque règle de la conception (docstrings de vue_ensemble.py et page_batterie.py) a son test :
  R1 un mot = une mesure · R2 rien ne bouge sous la souris (ordre gelé, cible figée au 1er clic, tailles fixes) ·
  R3 une coupure voulue n'est pas une alerte, grave = notification une fois · R4 page cachée = aucune requête,
  historique par morceaux · R5 hors ligne : chiffres grisés · trous montrés comme des trous.
"""
import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QEnterEvent
from PySide6.QtTest import QTest

from conftest import attendre
from app3 import page_batterie as pb
from app3 import vue_ensemble as ve
from app3.etat import Etat


# ------------------------------------------------------------------ outils
_GARDES = []
class FauxAcces:
    """Remplace requetes.Acces : note les chemins demandés ; réponses posées par le test (ou rien)."""

    def __init__(self, reponses=None):
        self.lus, self.envoyes = [], []
        self.reponses = reponses or {}
        self.en_attente = []

    def lire(self, chemin, rappel, cle=None):
        self.lus.append(chemin)
        for debut, rep in self.reponses.items():
            if chemin.startswith(debut):
                rappel(*rep(chemin)) if callable(rep) else rappel(*rep)
                return len(self.lus)
        self.en_attente.append((chemin, rappel))
        return len(self.lus)

    def en_vol(self, cle):
        return False

    def arreter(self):
        self.arrete = True

    def envoyer(self, chemin, corps, rappel, delai=15, cle=None):
        self.envoyes.append((chemin, corps))
        self.en_attente.append((chemin, rappel))


class FauxNotifieur:
    def __init__(self):
        self.envoyees = []
        self.calme = 0

    def notifier(self, titre, texte):
        self.envoyees.append(texte)

    def calmer(self):
        self.calme += 1


def site(sid, code=200, https=200, pastille=None, services=()):
    return {"id": sid, "nom": sid.capitalize(), "local": {"code": code}, "https": {"code": https},
            "pastille": {"etat": pastille} if pastille else None, "services": list(services)}


def etat_base(t=1_800_000_000.0, **plus):
    d = {"v": 3, "t": t, "cpu": {"pct": 20.0, "par_fil": [20, 20], "charge": [0.5, 0.4, 0.3], "temp_c": 48},
         "ram": {"utilise_mo": 1869, "total_mo": 7299, "swap_mo": 0, "swap_total_mo": 11632},
         "batterie": {"pct": 87, "etat": "decharge", "secteur": False, "energie_wh": 46.9, "pleine_wh": 53.3,
                      "puissance_w": 2.7, "autonomie_min": 440, "sante_pct": 95, "cycles": 67},
         "conso_w": {"cpu_rapl": 3.15, "batterie": 2.7},
         "processus": {"t": t, "top": [], "nb": 200},
         "groupes": {"t": t, "liste": [{"id": "devis.service", "type": "site", "cpu": 6.0},
                                       {"id": "session-c17.scope", "type": "claude", "cpu": 4.0}]},
         "sites": [site("devis"), site("orbit")], "services": [{"nom": "devis", "actif": "active"}],
         "tailscale": {"dns_ok": True, "appareils": []}, "relais": {"frais": True}}
    d.update(plus)
    return d


def proc(pid, cpu, nom=None, user="louis", debut=1000, groupe="service"):
    return {"pid": pid, "nom": nom or f"p{pid}", "user": user, "cpu": cpu, "ram_mo": 100, "debut": debut,
            "groupe": groupe, "unite": "x.service"}


# ------------------------------------------------------------------ R3 : alertes
def test_alertes_site_en_panne_grave_mais_coupure_voulue_rien():
    d = etat_base(sites=[site("devis", code=None), site("orbit", code=None, pastille="eteint", services=["orbit"]),
                         site("cloud", https=None), site("famille", pastille="modif")],
                  services=[{"nom": "orbit", "actif": "inactive"}, {"nom": "relais", "actif": "failed"}])
    a = ve.alertes(d)
    textes = {x.texte: x.gravite for x in a}
    assert textes["Devis ne répond pas"] == "grave"
    assert not any("Orbit" in t for t in textes), "site éteint par Louis : jamais une alerte"
    assert "Service orbit : inactive" not in textes, "service d'un site éteint volontairement : pas d'alerte"
    assert textes["Cloud injoignable en HTTPS"] == "mineur"
    assert textes["Famille : travaux annoncés"] == "mineur"
    assert textes["Service relais : failed"] == "mineur"
    assert a[0].gravite == "grave", "graves d'abord"
    assert a[0].onglet == "sites" and a[0].filtre == {"site": "devis"}, "l'alerte ouvre son onglet filtré"


def test_alertes_batterie_faible_seulement_sur_batterie():
    sur_bat = etat_base(batterie={"pct": 8, "etat": "decharge", "secteur": False, "autonomie_min": 30})
    assert [(x.gravite, x.cle) for x in ve.alertes(sur_bat)] == [("grave", "batterie")]
    bas = etat_base(batterie={"pct": 18, "etat": "decharge", "secteur": False})
    assert [(x.gravite, x.cle) for x in ve.alertes(bas)] == [("mineur", "batterie")]
    for b in ({"pct": 8, "etat": "charge", "secteur": True}, {"pct": 5, "etat": "secteur", "secteur": True},
              {"pct": 8, "etat": "decharge", "secteur": True}):
        assert ve.alertes(etat_base(batterie=b)) == [], b


def test_alertes_processeur_sature_longtemps_et_notification_une_fois(qapp):
    e = Etat()
    n = FauxNotifieur()
    al = ve.Alertes(e, n)
    t0 = 1_800_000_000.0

    def envoyer(t, pct):
        e.recevoir("diff" if e.donnees else "complet", etat_base(t=t, cpu={"pct": pct}) if not e.donnees
                   else {"t": t, "cpu": {"pct": pct}})
        qapp.processEvents()

    envoyer(t0, 95)
    assert al.liste == [], "un pic court n'est pas une alerte"
    envoyer(t0 + 70, 95)
    assert [(x.gravite, x.cle) for x in al.liste] == [("mineur", "cpu")]
    envoyer(t0 + 301, 95)
    assert [(x.gravite, x.cle) for x in al.liste] == [("grave", "cpu")]
    assert n.envoyees == ["Processeur à 95 % depuis 5 min"]
    envoyer(t0 + 400, 96)
    assert len(n.envoyees) == 1, "une seule notification tant que l'alerte dure"
    envoyer(t0 + 401, 30)
    assert al.liste == [] and n.calme == 1
    envoyer(t0 + 402, 95)
    assert al.liste == [], "le compteur de durée repart de zéro"
    envoyer(t0 + 710, 95)
    assert al.liste and al.liste[0].gravite == "grave"
    assert len(n.envoyees) == 1, "revenue moins de 10 min après : pas renotifiée"


def test_notifieur_reel_hors_ecran_ne_fait_rien(qapp):
    n = ve.Notifieur()
    assert n.notifier("Monitoring", "essai") is False        # pas de zone de notification hors écran
    assert n.icone is None


# ------------------------------------------------------------------ calculs batterie
def test_etats_batterie_et_pente():
    t = [1000 + 60 * i for i in range(40)]
    bat = [(t[i], 90 - i * 0.2) for i in range(20)] + [(t[i], 86 + (i - 20)) for i in range(20, 30)] \
        + [(t[i], 95) for i in range(30, 40)]
    conso = [(t[i], 3.0) for i in range(20)]
    et = ve.etats_batterie(bat, conso)
    assert et[:20] == ["en décharge"] * 20
    assert set(et[20:30]) == {"en charge"} and set(et[30:]) == {"sur secteur"}
    g, r, mn = pb.pente_recente(bat[:20], et[:20], t[19])
    assert g == "decharge" and abs(r - (-12.0)) < 0.01 and mn == 19
    assert pb.pente_recente(bat, et, t[-1]) is None, "sur secteur : pas de pente"


def test_autonomie_dit_ses_deux_sources():
    b = {"pct": 50, "etat": "decharge", "energie_wh": 26.6, "puissance_w": 3.0, "autonomie_min": 532}
    v, _u, leg, det = pb.textes_autonomie(b, ("decharge", -10.0, 45))
    assert v == "8 h 52" and leg == "Reste sur batterie"
    assert det[0] == "Pente −10,0 %/h (45 min) → ≈ 5 h 00"
    assert det[1] == "Watts 26,6 Wh ÷ 3,0 W → ≈ 8 h 52" and det[2] == "W : puissance moyenne (moy. 1 min)"
    # décision engineer (J3 v3) : chiffre = autonomie_min du relevé (moyenne 1 min) ; la formule en dérive
    v, _u, _l, det = pb.textes_autonomie({"pct": 87, "etat": "decharge", "energie_wh": 46.9, "puissance_w": 2.7,
                                          "autonomie_min": 440}, None)
    assert v == "7 h 20" and det[1] == "Watts 46,9 Wh ÷ 6,4 W → ≈ 7 h 20"
    v, _u, _l, det = pb.textes_autonomie({"pct": 87, "etat": "decharge", "autonomie_min": 440}, None)
    assert v == "7 h 20" and det[1] == "Watts —"
    v, _u, _l, det = pb.textes_autonomie({"pct": 60, "etat": "charge", "energie_wh": 30.0, "pleine_wh": 53.3,
                                          "pleine_dans_min": 70}, None)
    assert v == "1 h 10" and det[1] == "Watts 23,3 Wh ÷ 20,0 W → ≈ 1 h 10"
    v, _u, leg, _d = pb.textes_autonomie({"pct": 100, "etat": "pleine", "secteur": True}, None)
    assert v == "—" and leg.startswith("Sur secteur")


def test_autonomie_stable_quand_la_puissance_instantanee_saute():
    """puissance_w ±30 % d'un relevé à l'autre, autonomie_min (moyenne 1 min) stable à ±1 : le chiffre affiché ne
    bouge pas de plus d'une minute, et la formule écrite reste cohérente avec lui."""
    import random
    r = random.Random(3)
    vus = set()
    for _ in range(200):
        b = {"pct": 87, "etat": "decharge", "energie_wh": 46.9, "puissance_w": 6.4 * (0.7 + 0.6 * r.random()),
             "autonomie_min": 440 + r.choice((-1, 0, 1))}
        v, _u, _l, det = pb.textes_autonomie(b, None)
        vus.add(v)
        w = float(det[1].split("÷ ")[1].split(" W")[0].replace(",", "."))
        assert abs(46.9 / w * 60 - b["autonomie_min"]) <= 5, det[1]
    assert vus <= {"7 h 19", "7 h 20", "7 h 21"}, vus


def test_ce_qui_consomme_est_une_part_estimee():
    d = pb.parts_conso([{"id": "devis.service", "type": "site", "cpu": 10.0},
                        {"id": "session-c17.scope", "type": "claude", "cpu": 5.0}], 25.0, 4.0, 6.0)
    noms = [l[0] for l in d["lignes"]]
    assert noms == ["devis", "Claude · session c17"]
    assert abs(d["lignes"][0][3] - 0.4) < 1e-9 and abs(d["lignes"][0][4] - 1.6) < 1e-9
    assert abs(d["autres"][0] - 0.4) < 1e-9 and abs(d["reste_w"] - 2.0) < 1e-9
    assert pb.parts_conso([], None, None)["lignes"] == []


def test_statistiques_du_mois():
    m = 2_000_000_000
    bat = [(m - 3600 + 300 * i, 50) for i in range(12)]          # 1 h mesurée
    conso = [(m - 3600 + 300 * i, 3.0) for i in range(4)]        # dont 20 min sur batterie
    coupures = [{"t": m - 7200, "detail": {"cause": "batterie_vide", "eteint_s": 5400}},
                {"t": m - 9000, "detail": {}}, {"t": m - 40 * 86400, "detail": {"cause": "batterie_vide"}}]
    s = pb.stats_mois(bat, conso, [(m - 3600, 3.0), (m, 2.0)], coupures, m)
    assert s["mesure_s"] == 3600 and s["batterie_s"] == 1200 and s["secteur_s"] == 2400
    assert s["conso_moy_w"] == 3.0 and s["rapl_moy_w"] == 2.5
    assert [c["cause"] for c in s["coupures"]] == ["batterie vide (voulu)", "cause inconnue"]
    assert s["voulues"] == 1 and s["eteint_s"] == 30 * 86400 - 3600


def test_trous_montres_comme_des_trous():
    pts, trous = pb.avec_trous([(0, 1), (60, 2), (600, 3), (660, 4)], 60)
    assert pts == [(0, 1), (60, 2), (120, None), (600, 3), (660, 4)] and trous == [(120, 600)]


# ------------------------------------------------------------------ R4 : historique par morceaux
def test_histo_demande_seulement_ce_qui_manque():
    acces = FauxAcces()
    recus = []
    h = ve.Histo(acces, "cpu", 43200, 60, recus.append)
    assert h.demander(100_000) and "de=56800" in acces.lus[-1]
    assert not h.demander(100_000), "une seule demande à la fois"
    _c, rappel = acces.en_attente.pop()
    rappel(200, {"t": [99_000, 99_060], "v": [10, 11], "a": 100_000}, None)
    assert h.liste() == [(99_000, 10), (99_060, 11)] and recus == [h]
    h.demander(100_060)
    assert "de=99060" in acces.lus[-1], "relit depuis le dernier point reçu"
    _c, rappel = acces.en_attente.pop()
    rappel(503, {"erreur": "Historique indisponible : historique.db absent"}, None)
    assert h.erreur.startswith("Historique indisponible") and h.liste()


def test_page_cachee_ne_demande_rien(qapp):
    e = Etat()
    acces = FauxAcces()
    v = ve.VueEnsemble(e, acces, notifieur=FauxNotifieur())
    e.connexion_changee("en_ligne", {})
    e.recevoir("complet", etat_base())
    qapp.processEvents()
    assert acces.lus == [] and v.nb_rafraichissements == 0, "page jamais montrée : ni dessin ni requête"
    v.resize(1300, 700)
    v.show()
    qapp.processEvents()
    assert sorted(c.split("serie=")[1].split("&")[0] for c in acces.lus) == ["batterie", "conso", "cpu"]
    assert all("pas=60" in c for c in acces.lus)
    v.hide()
    assert not v._minuteur.isActive()
    _GARDES.append(v)          # gardé en vie : pas de destruction C++ pendant la série


# ------------------------------------------------------------------ R2 : top 5, gel sous la souris, 2 clics
def entrer(w):
    QTest.qWait(1)
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(w, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))


def sortir(w):
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(w, QEvent(QEvent.Type.Leave))


def test_gourmands_ordre_gele_sous_la_souris(qapp):
    acces = FauxAcces()
    g = ve.ListeGourmands(acces)
    g.resize(620, 260)
    g.show()
    g.definir([proc(1, 50), proc(2, 40), proc(3, 30)])
    assert [p["pid"] for p in g.lignes if p] == [1, 2, 3]
    entrer(g)
    g.definir([proc(3, 90), proc(2, 41)])            # 3 passe devant, 1 a disparu
    assert [p["pid"] for p in g.lignes if p] == [1, 2, 3], "rien ne bouge sous la souris"
    assert g.lignes[0].get("termine") and g.lignes[2]["cpu"] == 90, "chiffres à jour, disparu = terminé"
    assert g.boutons[0].isHidden(), "pas d'arrêt pour un processus terminé"
    sortir(g)
    g.definir([proc(3, 90), proc(2, 41)])
    assert [p["pid"] for p in g.lignes if p] == [3, 2]
    _GARDES.append(g)          # gardé en vie : pas de destruction C++ pendant la série


def test_arreter_en_deux_clics_vise_le_processus_du_premier_clic(qapp):
    acces = FauxAcces()
    g = ve.ListeGourmands(acces)
    g.resize(620, 260)
    g.show()
    acces.reponses["/v3/processus/10"] = (200, {"pid": 10, "debut": 111, "arretable": True}, None)
    g.definir([proc(10, 50, "chromium", debut=111), proc(11, 40)])
    geo = g.boutons[0].geometry()
    g.boutons[0].click()
    assert acces.envoyes == [] and g.boutons[0].texte == "Annuler", "1er clic : « Annuler » sous le curseur"
    assert acces.lus[-1] == "/v3/processus/10", "1er clic : fiche lue (arrêtable ?)"
    assert g.b_confirmer.isVisible() and not g.b_confirmer.geometry().intersects(geo), "Confirmer ailleurs"
    assert g.boutons[0].geometry() == geo, "le bouton ne bouge pas"
    g.definir([proc(12, 99), proc(11, 40), proc(10, 30, "chromium", debut=111)])   # l'ordre change
    assert g.lignes[0]["pid"] == 10, "la ligne en confirmation reste en place"
    g.b_confirmer.click()
    assert acces.envoyes == [("/v3/processus/10/arreter", {"nom": "chromium", "debut": 111})]
    assert g.boutons[0].texte == "Arrêt…" and not g.boutons[0].isEnabled()
    _c, rappel = acces.en_attente.pop()
    rappel(403, {"erreur": "Arrêt refusé : processus protégé (relais)"}, None)
    assert g.dernier_resultat() == "Arrêt refusé : processus protégé (relais)", "raison du relais affichée telle quelle"
    _GARDES.append(g)          # gardé en vie : pas de destruction C++ pendant la série


def test_confirmation_expire_et_root_grise(qapp):
    acces = FauxAcces()
    g = ve.ListeGourmands(acces)
    g.resize(620, 260)
    g.show()
    g.definir([proc(1, 50), proc(2, 40, user="root")])
    assert not g.boutons[1].isEnabled() and "root" in g.boutons[1].toolTip()
    g.boutons[0].click()
    assert g.cible is not None and g._delai.interval() == 6000, "une seule durée de confirmation : 6 s"
    g._delai.timeout.emit()                    # 6 s écoulées
    assert g.cible is None and g.boutons[0].texte == "Arrêter" and acces.envoyes == []
    _GARDES.append(g)          # gardé en vie : pas de destruction C++ pendant la série


def test_double_clic_dans_le_top5_n_envoie_rien(qapp):
    """Sonde du relecteur J3 (V1) : 2 clics à 120 ms au même endroit = 0 POST, même si le relais dit « arrêtable »
    tout de suite ; Arrêter puis Confirmer = 1 POST."""
    acces = FauxAcces({"/v3/processus/7": (200, {"pid": 7, "debut": 1, "arretable": True}, None)})
    g = ve.ListeGourmands(acces)
    g.resize(600, 300)
    g.show()
    g.definir([{"pid": 7, "nom": "chromium", "cpu": 50, "ram_mo": 100, "user": "louis", "debut": 1}])
    qapp.processEvents()
    QTest.mouseClick(g.boutons[0], Qt.MouseButton.LeftButton)
    QTest.mouseClick(g.boutons[0], Qt.MouseButton.LeftButton, delay=120)
    qapp.processEvents()
    assert acces.envoyes == [] and g.cible is None
    g.boutons[0].click()
    QTest.mouseClick(g.b_confirmer, Qt.MouseButton.LeftButton)
    assert acces.envoyes == [("/v3/processus/7/arreter", {"nom": "chromium", "debut": 1})]
    _GARDES.append(g)


def test_top5_refus_du_relais_au_lieu_de_confirmer(qapp):
    """V3 : au 1er clic la fiche est lue ; un processus que le relais refuse d'arrêter (tableau-agents.service)
    n'a jamais de « Confirmer » : la raison est écrite à la place."""
    acces = FauxAcces({"/v3/processus/8": (200, {"pid": 8, "debut": 1, "arretable": False,
                                                 "raison_refus": "tableau-agents.service est protégé"}, None)})
    g = ve.ListeGourmands(acces)
    g.resize(600, 300)
    g.show()
    g.definir([{"pid": 8, "nom": "python3", "cpu": 30, "ram_mo": 50, "user": "louis", "debut": 1,
                "unite": "tableau-agents.service"}])
    g.boutons[0].click()
    assert not g.b_confirmer.isVisible() and g.cible["etape"] == "refus"
    assert g.detail(0)[0] == "Arrêt impossible : tableau-agents.service est protégé"
    g.boutons[0].click()                      # « Annuler »
    assert g.cible is None and acces.envoyes == []
    _GARDES.append(g)


def test_top5_depuis_et_noms_sans_chevauchement(qapp):
    """V3 « depuis » dans le détail ; V4 : nom et détail placés selon la hauteur des polices (le bas des jambages
    du nom reste au-dessus du haut des capitales de « PID »), pâle et vif."""
    from app3.ui import theme
    for th in ("pale", "vif"):
        theme.appliquer(qapp, th)
        g = ve.ListeGourmands(FauxAcces())
        g.resize(620, 260)
        g.definir([proc(1, 20, "python3", debut=1000), proc(2, 10, "php-fpm8.4", debut=1000)], maintenant=1000 + 3720)
        assert "depuis 1 h 02" in g.detail(0)[0]
        base_n, base_d = g._bases(g.haut_entete())
        assert base_n + g.fm_n.descent() <= base_d - g.fm_d.capHeight(), th
        assert base_d + g.fm_d.descent() <= g.haut_entete() + g.h, th
        _GARDES.append(g)
    theme.appliquer(qapp, "pale")


# ------------------------------------------------------------------ fenêtre : navigation, tailles fixes
def ouvrir_fenetre(qapp):
    """Fenêtre réelle, relais injoignable, accès au relais remplacé par FauxAcces (aucune requête réseau).
    Une exception dans closeEvent (FauxAcces sans arreter()) faisait planter Qt plus loin : FauxAcces a arreter()."""
    from app3.fenetre import Fenetre
    f = Fenetre({"relais": "127.0.0.1:9", "jeton": "x" * 20, "theme": "pale"})
    f.acces = FauxAcces()
    for cle in ("vue", "batterie"):
        page = f.pages[cle]
        for o in ([page, page.gourmands] if cle == "vue" else [page.apercu, page.stats]):
            o.acces = f.acces
        for h in (page.histos.values() if cle == "vue" else page.apercu.histos.values()):
            h.acces = f.acces
    f.resize(1366, 768)
    f.show()
    f.etat.connexion_changee("en_ligne", {})
    f.etat.recevoir("complet", etat_base(processus={"t": 1, "top": [proc(7, 30, "chromium")], "nb": 1}))
    attendre(qapp, lambda: f.pages["vue"].cartes["cpu"].texte() == "20,0 %", 3)
    return f


def test_chaque_chiffre_ouvre_son_onglet_filtre(qapp):
    f = ouvrir_fenetre(qapp)
    try:
        _test_chaque_chiffre_ouvre_son_onglet_filtre(qapp, f)
    finally:
        attendre(qapp, lambda: False, 0.4)
        f.close()


def _test_chaque_chiffre_ouvre_son_onglet_filtre(qapp, f):
    """Navigation filtrée sur la VRAIE page Processus (verdict V2 / P2)."""
    pp = f.pages["processus"]
    liste = [proc(9, 60, "gros", debut=900), proc(7, 30, "chromium", debut=1000)]
    for p in liste:
        p["duree_s"] = 3720
    f.acces.reponses["/v3/processus/"] = lambda ch: (200, dict(next(p for p in liste if ch.endswith(f"/{p['pid']}")),
                                                               arretable=True, lignee=[]), None)
    # t cohérent avec le relais : duree_s = t − début (le client la recalcule ainsi, J6 G5)
    f.acces.reponses["/v3/processus"] = (200, {"t": 4720, "processus": liste}, None)
    f.acces.reponses["/v3/historique"] = (200, {"t": [], "v": [], "max": []}, None)
    f.acces.reponses["/v3/evenements"] = (200, {"evenements": []}, None)
    pp.acces = f.acces
    QTest.mouseClick(f.pages["vue"].cartes["cpu"].widget, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert f.courant == "processus" and pp.tri == ("cpu", True) and pp.vue == "utilisateur"
    f.aller("vue", anime=False)
    QTest.mouseClick(f.pages["vue"].cartes["ram"].widget, Qt.MouseButton.LeftButton)
    assert f.courant == "processus" and pp.tri == ("ram", True)
    f.aller("vue", anime=False)
    QTest.mouseClick(f.pages["vue"].cartes["conso"].widget, Qt.MouseButton.LeftButton)
    assert f.courant == "batterie" and f.pages["batterie"].vue() == "apercu"
    f.pages["batterie"].montrer("stats")
    f.aller("vue", anime=False)
    QTest.mouseClick(f.pages["vue"].cartes["batterie"].widget, Qt.MouseButton.LeftButton)
    assert f.courant == "batterie" and f.pages["batterie"].vue() == "apercu"
    f.aller("vue", anime=False)
    qapp.processEvents()
    g = f.pages["vue"].gourmands
    QTest.mouseClick(g, Qt.MouseButton.LeftButton, pos=QPoint(20, g.haut_entete() + 10))
    assert f.courant == "processus"
    assert attendre(qapp, lambda: pp.selection == (7, 1000) and pp.fiche_donnees is not None, 3)
    assert pp.tableau.selection == (7, 1000) and pp.tableau.ligne((7, 1000)) is not None
    assert "depuis 1 h 02" in pp.fiche.vivant.text(), "« depuis » dans la fiche"
    f.aller("vue", anime=False)
    t = f.pages["vue"].maintenant() - 3 * 3600
    f.pages["vue"].courbe.clic_temps.emit(t)
    assert f.courant == "processus" and pp.vue == "historique"
    assert attendre(qapp, lambda: pp.g_hist_cpu.zoome, 3)
    a, b = pp.g_hist_cpu.xlim
    assert a < t < b and b - a <= 2 * 3600, "Historique centré sur l'heure cliquée"


def test_alerte_ne_deplace_rien_et_cliquable(qapp):
    f = ouvrir_fenetre(qapp)
    try:
        _test_alerte_ne_deplace_rien_et_cliquable(qapp, f)
    finally:
        attendre(qapp, lambda: False, 0.4)
        f.close()


def _test_alerte_ne_deplace_rien_et_cliquable(qapp, f):
    v = f.pages["vue"]
    qapp.processEvents()
    avant = [c.widget.geometry() for c in v.cartes.values()] + [v.carte_courbe.geometry(), v.carte_top.geometry()]
    f.etat.recevoir("diff", {"sites": [site("devis", code=None), site("orbit")]})
    qapp.processEvents()
    assert v.bandeau.textes() == ["Devis ne répond pas"]
    apres = [c.widget.geometry() for c in v.cartes.values()] + [v.carte_courbe.geometry(), v.carte_top.geometry()]
    assert apres == avant, "une alerte ne pousse rien"
    v.bandeau.repaint()
    zone, _a = v.bandeau.zones[0]
    QTest.mouseClick(v.bandeau, Qt.MouseButton.LeftButton, pos=zone.center().toPoint())
    assert f.courant == "sites"


def test_hors_ligne_chiffres_grises(qapp):
    f = ouvrir_fenetre(qapp)
    try:
        _test_hors_ligne_chiffres_grises(qapp, f)
    finally:
        attendre(qapp, lambda: False, 0.4)
        f.close()


def _test_hors_ligne_chiffres_grises(qapp, f):
    f.aller("batterie", anime=False)
    qapp.processEvents()
    f.etat.connexion_changee("hors_ligne", {"message": "coupé"})
    assert f.pages["batterie"].apercu.niveau.widget.chiffre.ton == "eteint"
    assert f.pages["vue"].cartes["cpu"].widget.chiffre.ton == "eteint"


# ------------------------------------------------------------------ bout en bout sur le banc du lot V
@pytest.fixture(scope="module")
def banc_v(tmp_path_factory):
    from banc_v import BancV
    b = BancV(tmp_path_factory.mktemp("banc3v"), duree_vivant=900)
    try:
        b.lancer()
        yield b
    finally:
        b.arreter()


@pytest.fixture(scope="module")
def fen_banc(qapp, banc_v):
    from app3.fenetre import Fenetre
    f = Fenetre({"relais": banc_v.url, "jeton": banc_v.jeton, "theme": "pale"})
    f.resize(1366, 768)
    f.show()
    f.demarrer_connexion()
    assert attendre(qapp, f.a_jour, 20)
    yield f
    f.arreter_connexion()
    f.close()


def test_banc_courbe_12h_et_gourmands(qapp, fen_banc):
    v = fen_banc.pages["vue"]
    assert attendre(qapp, lambda: v.nb_courbes > 0, 20)
    cpu, bat = v.courbe.series
    assert len(cpu.ts) >= 700 and len(bat.ts) >= 700, "12 h au pas de 1 min"
    assert cpu.ts[-1] - cpu.ts[0] >= 11.5 * 3600
    assert attendre(qapp, lambda: sum(1 for p in v.gourmands.lignes if p) == 5, 5)
    n = sum(h.nb_lectures for h in v.histos.values())
    v.demander_historique()
    assert attendre(qapp, lambda: not any(h.en_cours for h in v.histos.values()), 10)
    assert sum(h.nb_lectures for h in v.histos.values()) == n + 3 and v.nb_courbes >= 2
    assert len(v.courbe.series[0].ts) >= 700, "la relecture par morceau garde les 12 h"


def test_banc_batterie_et_statistiques(qapp, fen_banc, banc_v):
    f = fen_banc
    f.aller("batterie", anime=False)
    ap = f.pages["batterie"].apercu
    assert attendre(qapp, lambda: ap.nb_courbes > 0, 20)
    (bat,) = ap.g_bat.series
    assert len([v for v in bat.vs if v is not None]) >= 1300, "24 h au pas de 1 min"
    assert set(e for e in bat.etats if e) <= {"en décharge", "en charge", "sur secteur"}
    assert ap.autonomie.texte() == "7 h 20"
    assert ap.autonomie.details()[1] == "Watts 46,9 Wh ÷ 6,4 W → ≈ 7 h 20", "formule et résultat cohérents"
    vue = fen_banc.pages["vue"].cartes["conso"]
    assert vue.texte() == "6,4 W", "carte Consommation et carte Autonomie : mêmes watts sur le banc"
    assert ap.conso.textes(), "ce qui consomme : groupes du faux relevé"
    f.pages["batterie"].montrer("stats")
    st = f.pages["batterie"].stats
    assert attendre(qapp, lambda: st.resultat is not None, 20)
    s = st.resultat
    assert st.erreur is None
    assert 24 <= len(s["coupures"]) <= 26 and s["voulues"] == len(s["coupures"]), "coupures batterie vide = voulues"
    attendu = banc_v.resume_base["minutes_batterie"] * 60 * 30 / 31
    assert abs(s["batterie_s"] - attendu) / attendu < 0.06, (s["batterie_s"], attendu)
    assert s["mesure_s"] <= 30 * 86400 and s["secteur_s"] > 0
    assert st.cartes["coupures"].texte() == str(len(s["coupures"]))
    assert st.cartes["sante"].texte() == "95 %"
    assert not st.lire(), "gardées 10 min : pas relues à chaque ouverture"


def _debut_proc(pid):
    hz = os.sysconf("SC_CLK_TCK")
    btime = next(int(l.split()[1]) for l in Path("/proc/stat").read_text().splitlines() if l.startswith("btime"))
    start = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19])
    return int(btime + start / hz)


def test_banc_arreter_un_vrai_processus_d_essai(qapp, fen_banc):
    g = fen_banc.pages["vue"].gourmands
    cible = subprocess.Popen(["sleep", "300"], start_new_session=True)
    try:
        time.sleep(0.2)
        top = [proc(cible.pid, 99.0, "sleep", debut=_debut_proc(cible.pid))]
        fen_banc.aller("vue", anime=False)
        qapp.processEvents()
        g.cible = None
        sortir(g)
        g.definir(top)
        g.boutons[0].click()
        assert attendre(qapp, lambda: g.b_confirmer.isVisible(), 15), g.detail(0)
        g.b_confirmer.click()
        assert attendre(qapp, lambda: bool(g.dernier_resultat()), 15)
        assert "arrêté" in g.dernier_resultat(), g.dernier_resultat()
        assert cible.wait(5) == -signal.SIGTERM
    finally:
        if cible.poll() is None:
            os.killpg(cible.pid, signal.SIGKILL)
            cible.wait(5)
    # processus du faux relevé : PID inexistant -> le relais répond 404, l'appli affiche sa phrase
    g.resultats.clear()
    g.definir([proc(4_000_000, 50.0, "fantome", debut=1)])
    g.boutons[0].click()
    assert attendre(qapp, lambda: g.cible is not None and g.cible["etape"] != "verif", 15)
    assert g.cible["etape"] == "refus" and "introuvable" in g.detail(0)[0], g.detail(0)
    assert not g.b_confirmer.isVisible()
    g.boutons[0].click()
