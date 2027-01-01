"""J16 lot A (30/12/2026) : carte Charge de l'onglet Batterie, seuils dans Réglages, pastille de la Vue.

Tests de forme CONTRE LE RELAIS D'ESSAI J16 (copie ~/Projet/tension_servs/work/j16/tension_servs) avec le VRAI
service de charge (working/charge/charge.py --essai) et le faux Shelly (banc_charge.py) ; jamais la vraie prise.
Règles prouvées (page_batterie.py, section « charge ») : 1 état LU seulement ; 2 un geste = un id (double-clic,
client lent, réponse perdue : un seul effet) ; 3 trois boutons fixes, Couper confirmé ailleurs ; 4 rien ne bouge
(mapTo dans la PAGE, 904 à 1310 px, pâle et vif, textes de 9000 caractères) ; 5 lu seulement quand affiché.

    cd ~/Projet/monitoring/working && QT_QPA_PLATFORM=offscreen timeout 15m venv/bin/python -m pytest \
        tests_appli3/test_charge.py -q -p no:cacheprovider
"""
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from conftest import attendre
from app3 import client, page_batterie as PB, requetes
from app3.etat import Etat
from app3.page_reglages import CarteSeuils, lire_seuils
from app3.requetes import Acces
from app3.ui import theme
from app3.vue_ensemble import Alertes

LARGEURS = (904, 1000, 1150, 1310)


# ------------------------------------------------------------------ banc (module) : relais J16 + service + faux Shelly
@pytest.fixture(scope="module")
def bc(tmp_path_factory):
    from banc_charge import BancCharge, PORT_FAUX, PORT_RELAIS, libre
    if not (libre(PORT_FAUX) and libre(PORT_RELAIS)):
        pytest.skip("ports du banc de charge occupés")
    b = BancCharge(tmp_path_factory.mktemp("charge_a"), lecture=0.5, toggle=900, renouvellement=300, duree_s=1500)
    try:
        b.lancer(service=False)
        b.lancer_service()
        yield b
    finally:
        b.arreter()


@pytest.fixture(autouse=True)
def remise(request):
    """Avant chaque test qui utilise le banc : réseau OK, auto 5/95, batterie 50 %, prise allumée."""
    if "bc" in request.fixturenames:
        b = request.getfixturevalue("bc")
        b.faux("reseau?etat=ok")
        b.niveau(50)
        b.ecrire_intention("auto")
        b.faux("regler?output=1")
        attendre(QApplication.instance() or QApplication([]),
                 lambda: (b.get().get("intention") or {}).get("rev") == 0 and b.get()["prise"].get("allumee"), 10)
    yield


def post(b, corps):
    req = urllib.request.Request(b.url + "/v3/charge", data=json.dumps(corps).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + b.jeton, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as ex:
        return ex.code, json.loads(ex.read())


def en_ligne():
    e = Etat()
    e.connexion_changee("en_ligne", {})
    return e


def page(qapp, b, largeur=1310, nom_theme="pale", acces=None):
    theme.appliquer(qapp, nom_theme)
    etat = en_ligne()
    acces = acces or Acces(lambda: (b.url, b.jeton))
    p = PB.PageBatterie(etat, acces)
    p.resize(largeur, 760)
    p.show()
    s = p.suivi_charge
    assert attendre(qapp, lambda: s.donnees is not None, 15), f"GET /v3/charge non lu : {s.code} {s.erreur}"
    return p, s, p.apercu.carte_charge


def fermer(qapp, p):
    p.suivi_charge.arreter()
    p.apercu._minuteur.stop()
    p.suivi_charge.acces.arreter()
    p.close()
    p.deleteLater()
    attendre(qapp, lambda: False, 0.1)


def relire(qapp, s):
    n = s.nb_lectures
    s.lire()
    assert attendre(qapp, lambda: s.nb_lectures > n and not s.acces.en_vol("charge_lire"), 10)
    attendre(qapp, lambda: False, 0.05)


def fini(qapp, s, limite=20):
    return attendre(qapp, lambda: not s.occupe() and not s.acces.en_vol("charge_lire"), limite)


# ------------------------------------------------------------------ sonde du relecteur : vraie séquence de double-clic
def _souris(top, typ, pos):
    w = top.childAt(pos) or top
    btn = Qt.MouseButton.LeftButton
    btns = btn if typ != QEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton
    ev = QMouseEvent(typ, QPointF(w.mapFrom(top, pos)), QPointF(top.mapToGlobal(pos)), btn, btns,
                     Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(w, ev)
    return w


def double_clic(qapp, top, pos, ecart_ms=120):
    """press, release, 120 ms, press, dblclick, release, au widget sous la souris (childAt de la PAGE)."""
    w = _souris(top, QEvent.Type.MouseButtonPress, pos)
    _souris(top, QEvent.Type.MouseButtonRelease, pos)
    attendre(qapp, lambda: False, ecart_ms / 1000)
    _souris(top, QEvent.Type.MouseButtonPress, pos)
    _souris(top, QEvent.Type.MouseButtonDblClick, pos)
    _souris(top, QEvent.Type.MouseButtonRelease, pos)
    attendre(qapp, lambda: False, 0.05)
    return w


def rect_page(w, p):
    return QRect(w.mapTo(p, QPoint(0, 0)), w.size())


def places(c, p):
    ws = dict(c.boutons, confirmer=c.b_confirmer, annuler=c.b_annuler, message=c.message, alertes=c.alertes,
              prochaine=c.prochaine, mode=c.mode, minuterie=c.minuterie, lu=c.lu)
    return {k: rect_page(w, p) for k, w in ws.items()}


# ================================================================== fonctions pures
GET_TYPE = {"v": 1, "prise": {"joignable": True, "allumee": False, "w": 0.0, "minuterie": {"type": None,
            "debut": 1, "duree_s": 900, "reste_s": 725}, "lu_il_y_a_s": 3.2, "source_lecture": "service"},
            "batterie": {"pct": 62}, "intention": {"mode": "couper", "rev": 3}, "mode_effectif": "couper",
            "seuils": {"bas": 5, "haut": 95}, "seuil_bas_min": 5, "prochaine_action": "coupée jusqu'à 5 %",
            "service": {"actif": True}, "alertes": []}


def test_textes_minuterie_sans_timer_type_et_modes():
    t = PB.textes_charge(GET_TYPE)
    assert t["minuterie"] == "Rallumage seul : 12 min"          # lu sans timer_type (correction du lot S)
    assert t["lu"] == "Lu il y a 3 s"
    assert t["etiquette"] == ("Éteinte", "eteint") and t["puissance"] == "0,0 W"
    assert t["mode"] == "Coupure (reprise à 5 %)"
    assert PB.minuterie_txt(GET_TYPE["prise"], ecoule_s=700) == "Rallumage seul : 25 s"
    sans = dict(GET_TYPE["prise"], minuterie=None)
    assert PB.textes_charge(dict(GET_TYPE, prise=sans))["etiquette"] == ("Éteinte", "attention")
    assert PB.minuterie_txt(sans) == "Pas de rallumage seul"
    # intention réécrite en « auto » par le service (couper levé au seuil bas) : la carte suit le GET
    d = dict(GET_TYPE, intention={"mode": "auto", "rev": 4}, mode_effectif="auto")
    assert PB.textes_charge(d)["mode"] == "Auto 5 – 95 %"
    d = dict(GET_TYPE, intention={"mode": "couper"}, mode_effectif="auto")
    assert PB.textes_charge(d)["mode"].endswith("appliqué : auto")
    assert PB.mode_txt("charger", {"bas": 5, "haut": 95}).startswith("Charge forcée")
    inj = dict(GET_TYPE, prise={"joignable": False, "allumee": None, "lu_a": None, "source_lecture": "relais"})
    t = PB.textes_charge(inj)
    assert t["etiquette"] == ("Injoignable", "danger") and t["puissance"] == "— W"
    assert t["lu"].startswith("Prise injoignable")


def test_raisons_des_boutons_grises():
    r = PB.raisons_boutons(GET_TYPE)
    assert r["couper"] == "Coupure déjà demandée." and r["charger"] is None and r["auto"] is None
    r = PB.raisons_boutons(dict(GET_TYPE, intention={"mode": "auto"}, batterie={"pct": 4}))
    assert "seuil bas" in r["couper"] and "Déjà en automatique" in r["auto"]
    r = PB.raisons_boutons(dict(GET_TYPE, intention={"mode": "auto"}, batterie={"pct": None}))
    assert "inconnu" in r["couper"]
    assert set(PB.raisons_boutons(GET_TYPE, en_ligne=False).values()) == {"Hors ligne : aucun ordre possible."}
    assert all("Envoi en cours" in v for v in PB.raisons_boutons(GET_TYPE, occupe=True).values())
    assert all(v for v in PB.raisons_boutons(None).values())
    r = PB.raisons_boutons(dict(GET_TYPE, intention={"mode": "auto"}), confirmation=True)
    assert all(v for v in r.values()), "pendant la confirmation, les 3 boutons sont grisés"


def test_id_d_intention_conforme_au_contrat():
    import re
    vus = {PB.nouvel_id() for _ in range(200)}
    assert len(vus) == 200 and all(re.match(r"^[A-Za-z0-9_.:-]{6,64}$", i) for i in vus)


def test_lire_seuils_et_alertes_vue():
    assert lire_seuils(" 20", "90 ") == ({"bas": 20, "haut": 90}, None)
    assert lire_seuils("", "90")[0] is None
    assert PB.alertes_vue([]) == []
    a = PB.alertes_vue(["Prise injoignable depuis 15:02 : état inconnu", "initial_state = off"])
    assert len(a) == 1 and a[0].cle == "charge" and a[0].gravite == "mineur" and a[0].texte.endswith("(+1)")
    assert a[0].onglet == "batterie"
    assert PB.alertes_charge(404, {"erreur": "Route inconnue"}) == []        # relais pas encore à jour : rien
    assert PB.alertes_charge(500, {"erreur": "Module de charge indisponible"})


def test_alertes_externes_de_la_vue_mineures_sans_notification(qapp):
    class N:
        envoyees = []

        def notifier(self, *a):
            self.envoyees.append(a)

        def calmer(self):
            pass
    e = en_ligne()
    al = Alertes(e, N())
    al.poser_externes(PB.alertes_vue(["Prise injoignable"]))
    assert [a.cle for a in al.liste] == ["charge"] and not N.envoyees
    al.poser_externes([])
    assert al.liste == []


def test_texte_borne_hauteur_fixe_et_infobulle(qapp):
    w = PB.TexteBorne(2, "doux", 12.5)
    w.resize(240, w.height())
    h = w.height()
    long_ = "mot " * 2500                                    # 10 000 caractères
    w.setText(long_)
    lignes = w.lignes()
    assert w.height() == h and len(lignes) == 2 and lignes[-1].endswith("…")
    assert w.toolTip() == long_, "texte complet en infobulle quand il est coupé"
    w.setText("court")
    assert w.toolTip() == "" and w.lignes() == ["court"]
    w.setText("x" * 9000)                                    # un seul « mot » démesuré : coupé aussi
    assert len(w.lignes()) == 1 and w.lignes()[0].endswith("…") and w.toolTip()


# ================================================================== contre le relais d'essai J16 (forme du contrat)
def test_forme_du_get_lue_par_la_carte(qapp, bc):
    d = bc.get()
    for cle in ("prise", "batterie", "intention", "mode_effectif", "seuils", "seuil_bas_min", "prochaine_action",
                "service", "alertes"):
        assert cle in d, cle
    for cle in ("joignable", "allumee", "w", "minuterie", "lu_il_y_a_s", "source_lecture"):
        assert cle in d["prise"], cle
    assert set(d["seuils"]) == {"bas", "haut"} and isinstance(d["alertes"], list)
    p, s, c = page(qapp, bc)
    try:
        assert s.code == 200 and s.donnees["v"] == 1
        assert c.pilule.texte == "Allumée" and c.puissance.text().endswith(" W") and c.puissance.text() != "— W"
        assert c.lu.text().startswith("Lu il y a")
        assert c.mode.text() == "Auto 5 – 95 %"
        assert c.prochaine.text().startswith("Ensuite : ")
        assert not c.boutons["charger"].isHidden() and c.boutons["charger"].isEnabled()
        assert not c.boutons["auto"].isEnabled() and "Déjà en automatique" in c.boutons["auto"].toolTip()
        assert any("initial_state" in a[0] for a in s.alertes), "alerte de configuration du faux Shelly (off)"
        assert "initial_state" in c.alertes.text() or "initial_state" in c.alertes.toolTip()
    finally:
        fermer(qapp, p)


def test_charger_puis_automatique_etat_relu(qapp, bc):
    bc.faux("regler?output=0")
    p, s, c = page(qapp, bc)
    try:
        rev0 = bc.intention().get("rev", 0)
        c.boutons["charger"].click()
        assert s.occupe() and all(not b.isEnabled() for b in c.boutons.values()), "grisés pendant l'envoi"
        assert fini(qapp, s)
        assert s.resultat["code"] == 200 and c.message.text().startswith("Charge forcée")
        assert bc.intention()["mode"] == "charger" and bc.intention()["rev"] == rev0 + 1
        assert attendre(qapp, lambda: bc.sortie() is True, 15), "le service a rallumé la fausse prise"
        assert attendre(qapp, lambda: (relire(qapp, s) or True) and c.pilule.texte == "Allumée", 10)
        assert not c.boutons["charger"].isEnabled() and c.boutons["charger"].toolTip() == "Déjà en charge forcée."
        c.boutons["auto"].click()
        assert fini(qapp, s) and bc.intention()["mode"] == "auto"
        assert c.mode.text().startswith("Auto 5 – 95 %")   # tant que le service n'a pas relu :
        assert attendre(qapp, lambda: (relire(qapp, s) or True) and     # « · appliqué : charge forcée » (LU)
                        c.mode.text() == "Auto 5 – 95 %", 10)
    finally:
        fermer(qapp, p)


@pytest.mark.parametrize("nom_theme", ["pale", "vif"])
@pytest.mark.parametrize("largeur", LARGEURS)
def test_double_clic_couper_ne_coupe_pas_puis_confirmer_une_seule_fois(qapp, bc, largeur, nom_theme):
    p, s, c = page(qapp, bc, largeur, nom_theme)
    try:
        attendre(qapp, lambda: False, 0.2)
        avant = places(c, p)
        couper = avant["couper"]
        for k in ("charger", "auto", "confirmer", "annuler"):
            assert not avant[k].intersects(couper), f"{k} recouvre Couper"
        assert rect_page(c, p).contains(avant["annuler"]) and rect_page(c, p).contains(avant["confirmer"]), \
            "la confirmation tient dans la carte"
        rev0, n0 = bc.intention().get("rev", 0), s.nb_envois
        w = double_clic(qapp, p, couper.center())
        assert w is c.boutons["couper"], "childAt vise bien Couper"
        assert c.confirmation and s.nb_envois == n0, "un double-clic sur Couper n'envoie RIEN"
        assert not c.boutons["couper"].isEnabled() and c.b_confirmer.isVisible()
        assert places(c, p) == avant, "rien n'a bougé dans la page"
        w = double_clic(qapp, p, avant["confirmer"].center())
        assert w is c.b_confirmer
        assert fini(qapp, s)
        assert s.nb_envois == n0 + 1, "un double-clic sur Confirmer = UN envoi"
        assert bc.intention()["rev"] == rev0 + 1 and bc.intention()["mode"] == "couper"
        assert places(c, p) == avant
        assert attendre(qapp, lambda: bc.sortie() is False, 15)
        # double-clic sur Charger : un seul envoi (le bouton est grisé dès le 1er clic)
        relire(qapp, s)
        w = double_clic(qapp, p, avant["charger"].center())
        assert w is c.boutons["charger"]
        assert fini(qapp, s) and s.nb_envois == n0 + 2 and bc.intention()["rev"] == rev0 + 2
        assert places(c, p) == avant
    finally:
        fermer(qapp, p)


def test_annuler_et_delai_de_confirmation(qapp, bc):
    p, s, c = page(qapp, bc)
    try:
        n0 = s.nb_envois
        c.boutons["couper"].click()
        assert c.confirmation and c.b_annuler.isVisible()
        c.b_annuler.click()
        assert not c.confirmation and not c.b_confirmer.isVisible() and s.nb_envois == n0
        c.boutons["couper"].click()
        c._minuteur_confirm.setInterval(200)
        c._minuteur_confirm.start()
        assert attendre(qapp, lambda: not c.confirmation, 3), "la confirmation s'annule seule"
        c.boutons["couper"].click()
        p.hide()                                             # onglet quitté : confirmation annulée
        assert not c.confirmation and s.nb_envois == n0
    finally:
        fermer(qapp, p)


def test_couper_refuse_409_sous_le_seuil_bas_tel_quel(qapp, bc):
    p, s, c = page(qapp, bc)
    try:
        assert c.boutons["couper"].isEnabled()
        bc.niveau(4)                                         # la batterie tombe entre la lecture et le geste
        code, attendu = post(bc, {"intention": "couper"})    # ce que le relais répond (409 : sans effet)
        assert code == 409
        rev0 = bc.intention().get("rev", 0)
        c.boutons["couper"].click()
        c.b_confirmer.click()
        assert fini(qapp, s)
        assert s.resultat["code"] == 409 and c.message.text() == attendu["erreur"], "refus montré tel quel"
        assert c.message.role == "danger_txt" and bc.intention().get("rev", 0) == rev0
        assert not c.boutons["couper"].isEnabled() and "seuil bas" in c.boutons["couper"].toolTip()
    finally:
        fermer(qapp, p)


def test_prise_injoignable_alerte_visible_et_pastille(qapp, bc):
    p, s, c = page(qapp, bc)
    vu = []
    s.alertes_changees.connect(lambda l: vu.append(PB.alertes_vue(l)))
    try:
        bc.faux("reseau?etat=coupe")
        assert attendre(qapp, lambda: bc.get()["prise"].get("joignable") is False, 15)
        relire(qapp, s)
        assert c.pilule.texte == "Injoignable" and c.pilule.ton == "danger"
        assert c.lu.text().startswith("Prise injoignable") and c.puissance.text() == "— W"
        assert "injoignable" in (c.alertes.toolTip() or c.alertes.text()).lower()
        assert vu and vu[-1] and "injoignable" in vu[-1][0].texte.lower()
        assert "inconnue" in c.minuterie.text()
    finally:
        bc.faux("reseau?etat=ok")
        fermer(qapp, p)


def test_minuterie_de_rallumage_affichee(qapp, bc):
    p, s, c = page(qapp, bc)
    try:
        c.boutons["couper"].click()
        c.b_confirmer.click()
        assert fini(qapp, s)
        assert attendre(qapp, lambda: bc.sortie() is False, 15)
        assert attendre(qapp, lambda: (relire(qapp, s) or True) and c.minuterie.text().startswith("Rallumage seul"), 10)
        assert c.minuterie.text() in ("Rallumage seul : 15 min", "Rallumage seul : 14 min")
        assert c.pilule.texte == "Éteinte" and c.mode.text().startswith("Coupure (reprise")
    finally:
        fermer(qapp, p)


class Lent:
    """faire_ de requetes.Acces : POST /v3/charge retardé de `delai` s (partage de connexion du lycée) ; perdre=N :
    les N premiers POST arrivent au relais mais leur réponse est perdue (délai dépassé côté appli)."""

    def __init__(self, delai=3.0, perdre=0, couper_tout=False):
        self.delai, self.perdre, self.couper_tout = delai, perdre, couper_tout
        self.ids = []

    def __call__(self, relais, jeton, methode, chemin, corps=None, delai=requetes.DELAI_S):
        if methode == "POST" and chemin == "/v3/charge":
            self.ids.append(corps.get("id"))
            time.sleep(self.delai)
            if self.couper_tout:
                raise client.ErreurRelais("hors_ligne", "Relais injoignable (essai).")
            r = requetes.faire(relais, jeton, methode, chemin, corps, delai)
            if self.perdre > 0:
                self.perdre -= 1
                raise client.ErreurRelais("delai", "Le relais ne répond pas (délai dépassé).")
            return r
        return requetes.faire(relais, jeton, methode, chemin, corps, delai)


def test_client_lent_3s_clics_repetes_un_seul_ordre(qapp, bc):
    lent = Lent(3.0)
    p, s, c = page(qapp, bc, acces=Acces(lambda: (bc.url, bc.jeton), faire_=lent))
    try:
        bc.faux("regler?output=0")                          # éteinte sans filet : le service réarme d'abord
        assert attendre(qapp, lambda: bc.faux("etat")["statut"].get("timer_type") == "toggle_after", 10)
        attendre(qapp, lambda: False, 0.6)                   # (son « couper » de sécurité, hors de ce geste)
        relire(qapp, s)
        rev0, j0 = bc.intention().get("rev", 0), len(bc.journal())
        t0 = time.monotonic()
        c.boutons["charger"].click()
        for _ in range(5):                                   # Louis s'impatiente pendant les 3 s
            attendre(qapp, lambda: False, 0.3)
            for b in c.boutons.values():
                b.click()
            assert all("Envoi en cours" in b.toolTip() for b in c.boutons.values())
        assert fini(qapp, s, 20) and time.monotonic() - t0 >= 3
        assert len(lent.ids) == 1 and bc.intention()["rev"] == rev0 + 1
        assert attendre(qapp, lambda: bc.sortie() is True, 15)
        ordres = [e for e in bc.journal()[j0:] if e.get("ordre") in ("allumer", "couper")]
        assert [e["ordre"] for e in ordres] == ["allumer"]
    finally:
        fermer(qapp, p)


def test_reponse_perdue_rejeu_meme_id_un_seul_effet(qapp, bc):
    lent = Lent(0.2, perdre=2)
    p, s, c = page(qapp, bc, acces=Acces(lambda: (bc.url, bc.jeton), faire_=lent))
    try:
        rev0 = bc.intention().get("rev", 0)
        c.boutons["couper"].click()
        c.b_confirmer.click()
        assert attendre(qapp, lambda: "nouvel essai" in c.message.text(), 5), "le nouvel essai est annoncé"
        assert fini(qapp, s, 30)
        assert len(lent.ids) == 3 and len(set(lent.ids)) == 1, "3 envois, le MÊME id"
        assert bc.intention()["rev"] == rev0 + 1, "un seul effet"
        assert s.resultat["code"] == 200 and "rejeu sans effet" in c.message.text()
    finally:
        fermer(qapp, p)


def test_relais_injoignable_puis_reclic_meme_id(qapp, bc):
    lent = Lent(0.1, couper_tout=True)
    p, s, c = page(qapp, bc, acces=Acces(lambda: (bc.url, bc.jeton), faire_=lent))
    try:
        rev0 = bc.intention().get("rev", 0)
        c.boutons["charger"].click()
        assert fini(qapp, s, 30) and s.resultat["code"] == 0
        assert "MÊME ordre" in c.message.text() and c.message.role == "danger_txt"
        assert len(lent.ids) == PB.CHARGE_ESSAIS and len(set(lent.ids)) == 1
        lent.couper_tout = False                             # le réseau revient : Louis reclique
        c.boutons["charger"].click()
        assert fini(qapp, s, 20) and s.resultat["code"] == 200
        assert set(lent.ids) == {lent.ids[0]}, "même geste recliqué : même id"
        assert bc.intention()["rev"] == rev0 + 1
        c.boutons["auto"].click()                            # un AUTRE geste : un nouvel id
        assert fini(qapp, s, 20) and len(set(lent.ids)) == 2
    finally:
        fermer(qapp, p)


def test_seuils_envoyes_seulement_sur_appliquer_refus_tel_quel(qapp, bc):
    p, s, c = page(qapp, bc)
    hote = QWidget()
    try:
        cs = CarteSeuils(hote)
        hote.resize(640, 320)
        cs.resize(640, 320)
        cs.brancher(s)
        hote.show()
        assert attendre(qapp, lambda: cs.bas.text() == "5" and cs.haut.text() == "95", 10)
        assert not cs.b_appliquer.isEnabled() and "déjà appliqués" in cs.b_appliquer.toolTip()
        assert "bas 5–80 %" in cs.bornes.text()
        n0, rev0 = s.nb_envois, bc.intention().get("rev", 0)
        cs.bas.setText("3")
        cs._edite()
        attendre(qapp, lambda: False, 0.5)
        assert s.nb_envois == n0, "rien n'est envoyé en tapant"
        code, attendu = post(bc, {"seuils": {"bas": 3, "haut": 95}})
        assert code == 400
        cs.b_appliquer.click()
        assert fini(qapp, s)
        assert cs.message.text() == attendu["erreur"] and cs.message.role == "danger_txt", "refus tel quel"
        assert cs.bas.text() == "3", "le champ tapé reste (pas écrasé par la relecture)"
        cs.bas.setText("50")
        cs.haut.setText("52")
        cs._edite()
        code, attendu = post(bc, {"seuils": {"bas": 50, "haut": 52}})
        cs.b_appliquer.click()
        assert fini(qapp, s) and cs.message.text() == attendu["erreur"]
        assert bc.intention().get("rev", 0) == rev0
        cs.bas.setText("20")
        cs.haut.setText("90")
        cs._edite()
        cs.b_appliquer.click()
        assert fini(qapp, s)
        assert bc.get()["seuils"] == {"bas": 20, "haut": 90} and bc.intention()["rev"] == rev0 + 1
        assert attendre(qapp, lambda: not cs.touche and not cs.b_appliquer.isEnabled(), 5)
        assert c.mode.text() == "Auto 20 – 90 %", "la carte Charge suit la même source"
        cs.bas.setText("")
        cs._edite()
        assert not cs.b_appliquer.isEnabled() and "entiers" in cs.b_appliquer.toolTip()
    finally:
        hote.close()
        fermer(qapp, p)


def test_textes_longs_rien_ne_bouge(qapp, bc):
    p, s, c = page(qapp, bc, 904)
    try:
        attendre(qapp, lambda: False, 0.2)
        avant = places(c, p)
        long_ = "très long " * 900
        d = dict(s.donnees, prochaine_action=long_, alertes=[long_, "deuxième " * 400],
                 prise=dict(s.donnees["prise"], lu_il_y_a_s=123456))
        s.donnees = d
        s.resultat = {"genre": "charger", "code": 409, "texte": "refus " * 2000, "role": "danger_txt"}
        c.maj()
        attendre(qapp, lambda: False, 0.1)
        assert places(c, p) == avant, "textes de 9000 caractères : rien ne bouge"
        assert c.prochaine.toolTip() == "Ensuite : " + long_ and c.message.toolTip().startswith("refus")
        assert c.alertes.toolTip().count("⚠") == 2
    finally:
        fermer(qapp, p)


class AccesCompteur:
    """Faux Acces (aucun réseau) : compte les GET et répond 200 avec la forme du relais (GET_TYPE)."""

    def __init__(self):
        self.lectures = 0
        self._vol = set()

    def lire(self, chemin, rappel, cle=None):
        self.lectures += 1
        rappel(200, dict(GET_TYPE), None)
        return self.lectures

    def envoyer(self, *a, **k):
        raise AssertionError("aucun envoi attendu")

    def en_vol(self, cle):
        return False


def test_rythme_lu_seulement_quand_affiche(qapp):
    a = AccesCompteur()
    s = PB.SuiviCharge(a, en_ligne())
    carte, vue = QWidget(), QWidget()
    s.abonner(carte, PB.CHARGE_PERIODE_MS)
    s.abonner(vue, PB.CHARGE_PERIODE_VUE_MS)
    assert not s._minuteur.isActive() and a.lectures == 0, "rien n'est lu tant que rien n'est affiché"
    vue.show()
    assert s._minuteur.isActive() and s._minuteur.interval() == 60_000 and a.lectures == 1
    carte.show()
    assert s._minuteur.interval() == 10_000
    assert a.lectures == 1, "lecture récente : pas de 2e lecture à l'apparition"
    carte.hide()
    assert s._minuteur.interval() == 60_000
    vue.hide()
    assert not s._minuteur.isActive()
    # cadence réelle (période raccourcie pour l'essai) : lit tant que visible, s'arrête dès qu'il est caché
    s.abonner(carte, 150)
    carte.show()
    n = a.lectures
    attendre(qapp, lambda: False, 1.0)
    assert 4 <= a.lectures - n <= 9
    carte.hide()
    n = a.lectures
    attendre(qapp, lambda: False, 0.6)
    assert a.lectures == n
    e = s.etat
    carte.show()
    e.connexion_changee("hors_ligne", {})
    n = a.lectures
    attendre(qapp, lambda: False, 0.6)
    assert a.lectures == n, "hors ligne : aucune lecture"
    s.arreter()
    carte.close()
    vue.close()


def test_apercu_abonne_a_10s_et_vue_a_60s(qapp, bc):
    from app3.fenetre import Fenetre
    f = Fenetre({"relais": bc.url, "jeton": bc.jeton, "theme": "pale"})
    try:
        f.resize(1366, 768)
        f.show()
        f.demarrer_connexion()
        assert attendre(qapp, f.a_jour, 20)
        s = f.pages["batterie"].suivi_charge
        assert attendre(qapp, lambda: f.pages["vue"] in s.abonnes, 5), "la Vue est branchée"
        assert s.abonnes[f.pages["batterie"].apercu.carte_charge] == 10_000
        assert attendre(qapp, lambda: s.donnees is not None, 10)
        assert s._minuteur.interval() == 60_000, "Vue affichée : 60 s"
        assert attendre(qapp, lambda: any(a.cle == "charge" for a in f.pages["vue"].alertes.liste), 10), \
            "pastille « Charge » (initial_state=off du faux Shelly)"
        f.aller("batterie", anime=False)
        assert attendre(qapp, lambda: s._minuteur.interval() == 10_000, 3)
        f.aller("processus", anime=False)
        assert attendre(qapp, lambda: not s._minuteur.isActive(), 3), "ni Batterie ni Vue : aucune lecture"
    finally:
        f.arreter_connexion()
        f.acces.arreter()
        f.pages["batterie"].suivi_charge.arreter()
        f.close()
        f.deleteLater()
        attendre(qapp, lambda: False, 0.2)


def test_route_absente_404_boutons_grises(qapp):
    class Acces404(AccesCompteur):
        def lire(self, chemin, rappel, cle=None):
            self.lectures += 1
            rappel(404, {"erreur": "Route inconnue"}, None)
            return self.lectures
    s = PB.SuiviCharge(Acces404(), en_ligne())
    c = PB.CarteCharge(s)
    c.show()
    s.lire()
    assert s.donnees is None and "indisponible" in c.lu.text() and "404" in c.lu.text()
    assert all(not b.isEnabled() and "404" in b.toolTip() for b in c.boutons.values())
    assert s.alertes == []
    c.close()


# ================================================================== verdict v1 (relecteur, 30/12/2026)
def test_id_garde_apres_echec_expire_si_le_rev_change_contre_relais(qapp, bc):
    """Obligatoire 1 : 3 réponses perdues alors que l'ordre est arrivé, puis l'intention change ailleurs : un NOUVEAU
    « Couper » doit partir avec un NOUVEL id et être appliqué (v1 : l'ancien id était rejoué, l'ordre perdu)."""
    lent = Lent(0.1, perdre=PB.CHARGE_ESSAIS)
    p, s, c = page(qapp, bc, acces=Acces(lambda: (bc.url, bc.jeton), faire_=lent))
    try:
        c.boutons["couper"].click()
        c.b_confirmer.click()
        assert fini(qapp, s, 30) and s.resultat["code"] == 0
        assert len(set(lent.ids)) == 1 and bc.intention()["mode"] == "couper"     # arrivé malgré tout
        code, d = post(bc, {"intention": "auto"})                                 # ailleurs (autre PC, service)
        assert code == 200
        rev = d["rev"]
        relire(qapp, s)
        assert s.dernier_echec is None, "rev changé (l'ordre est arrivé, puis un autre) : l'id gardé ne sert plus"
        c.boutons["couper"].click()
        c.b_confirmer.click()
        assert fini(qapp, s, 20) and s.resultat["code"] == 200
        assert len(set(lent.ids)) == 2, "nouvel id"
        assert bc.intention()["rev"] == rev + 1 and bc.intention()["mode"] == "couper", "nouvel ordre appliqué"
    finally:
        fermer(qapp, p)


def test_id_garde_expire_au_bout_de_120_s(qapp):
    t = [1000.0]

    class A(AccesCompteur):
        def __init__(self):
            super().__init__()
            self.ids, self.cb = [], None

        def envoyer(self, ch, corps, cb, delai=None, cle=None):
            self.ids.append(corps["id"])
            self.cb = cb
            return 1
    a = A()
    s = PB.SuiviCharge(a, en_ligne(), horloge=lambda: t[0])
    s.lire()                                                 # état lu (rev 3), qui ne change pas ensuite
    s.envoyer("charger", {"intention": "charger"})
    for _ in range(PB.CHARGE_ESSAIS):
        a.cb(0, None, "délai")
        s._reessai.stop()
        if s.geste:
            s._poster()
    s.envoyer("charger", {"intention": "charger"})
    assert a.ids[-1] == a.ids[0], "même geste recliqué tôt : même id"
    for _ in range(PB.CHARGE_ESSAIS):
        a.cb(0, None, "délai")
        s._reessai.stop()
        if s.geste:
            s._poster()
    t[0] += PB.ECHEC_GARDE_S + 1
    s.envoyer("charger", {"intention": "charger"})
    assert a.ids[-1] != a.ids[0], "après 120 s : nouvel id"
    s.arreter()


@pytest.mark.parametrize("code_echec", [0, 401])
def test_lecture_echouee_30_s_age_reel_et_echec_dit(qapp, code_echec):
    """Demandé 5 : âge = lu_il_y_a_s + temps écoulé ; 30 s d'échecs de lecture, appli en ligne : dit à l'écran."""
    t = [5000.0]

    class A(AccesCompteur):
        rep = 200

        def lire(self, chemin, rappel, cle=None):
            self.lectures += 1
            if self.rep == 200:
                rappel(200, dict(GET_TYPE), None)
            else:
                rappel(self.rep, None, "Relais injoignable (essai).")
            return self.lectures
    a = A()
    s = PB.SuiviCharge(a, en_ligne(), horloge=lambda: t[0])
    c = PB.CarteCharge(s)
    c.resize(500, 400)
    c.show()
    s.lire()
    assert c.lu.text() == "Lu il y a 3 s"
    a.rep = code_echec
    for _ in range(3):                                       # 3 lectures ratées, 10 s d'écart : 30 s d'échec
        t[0] += 10
        s.lire()
    assert s.etat.connexion == "en_ligne" and s.donnees is not None
    assert c.lu.text().startswith("Lu il y a 33 s · dernière lecture échouée à "), c.lu.text()
    assert c.lu.text().endswith(time.strftime("%H:%M"))
    a.rep = 200
    s.lire()
    assert c.lu.text() == "Lu il y a 3 s", "relu : l'échec n'est plus dit"
    s.arreter()
    c.close()


def test_deux_alertes_graves_notifiees_les_autres_mineures(qapp):
    """Demandé 6 : prise éteinte sans rallumage, batterie sous le seuil bas et prise éteinte = GRAVES (notifiées)."""
    textes = ["Prise éteinte SANS rallumage automatique : le PC ne charge pas.", "Batterie à 4 % et prise éteinte.",
              "initial_state = off : après une coupure de courant la prise peut rester éteinte (régler initial_state=on).",
              "Cloud Shelly activé : la prise peut être commandée depuis Internet (désactiver le cloud).",
              "Prise injoignable depuis 15:02 : état inconnu."]
    a = PB.alertes_vue(textes)
    assert sorted(x.cle for x in a if x.gravite == "grave") == ["charge:bas_eteinte", "charge:sans_filet"]
    mineures = [x for x in a if x.gravite == "mineur"]
    assert len(mineures) == 1 and mineures[0].texte.startswith("Charge : initial_state") and \
        mineures[0].texte.endswith("(+2)")

    class N:
        envoyees = []

        def notifier(self, titre, texte):
            self.envoyees.append(texte)

        def calmer(self):
            pass
    al = Alertes(en_ligne(), N())
    al.poser_externes(a)
    assert len(N.envoyees) == 2 and all(t.startswith("Charge : ") for t in N.envoyees)
    assert [x.gravite for x in al.liste][:2] == ["grave", "grave"]
    al.poser_externes(PB.alertes_vue(textes[2:]))
    assert len(N.envoyees) == 2, "les mineures ne sont pas notifiées"


def test_graves_reconnues_sur_les_phrases_du_relais(qapp, bc):
    """Les phrases viennent du relais d'essai J16 lui-même (service arrêté, prise éteinte sans filet, 4 %)."""
    bc.arreter_un("service")
    try:
        bc.faux("regler?output=0")
        bc.niveau(4)
        assert attendre(qapp, lambda: any("SANS rallumage" in x for x in bc.get()["alertes"]), 40)  # service muet
        d = bc.get()
        assert "alertes_detail" not in d, "relais J16 (avant J6) : sans alertes_detail -> repli sur les motifs"
        cles = sorted(x.cle for x in PB.alertes_vue(PB.alertes_charge(200, d)) if x.gravite == "grave")
        assert cles == ["charge:bas_eteinte", "charge:sans_filet"], d["alertes"]
    finally:
        bc.niveau(50)
        bc.lancer_service()


@pytest.mark.parametrize("etat_prise", ["allumee", "coupee"])
def test_textes_courts_non_coupes_a_904_vif(qapp, bc, etat_prise):
    p, s, c = page(qapp, bc, 904, "vif")
    try:
        if etat_prise == "coupee":
            c.boutons["couper"].click()
            c.b_confirmer.click()
            assert fini(qapp, s)
            assert attendre(qapp, lambda: (relire(qapp, s) or True) and c.minuterie.text().startswith("Rallumage"),
                            15)
        attendre(qapp, lambda: False, 0.2)
        for nom in ("lu", "minuterie", "mode"):
            w = getattr(c, nom)
            w.lignes()
            assert not w.coupe, f"{nom} coupé à 904 px en vif : {w.text()!r} ({w.width()} px)"
    finally:
        theme.appliquer(qapp, "pale")
        fermer(qapp, p)


# ================================================================== J6 : gravité donnée par le relais (alertes_detail)
RELAIS_J6 = Path.home() / "Projet" / "tension_servs" / "work" / "j16b" / "tension_servs"


@pytest.fixture(scope="module")
def bc6(tmp_path_factory):
    from banc_charge import BancCharge, libre
    if not (libre(8553) and libre(8554)):
        pytest.skip("ports 8553 / 8554 occupés")
    b = BancCharge(tmp_path_factory.mktemp("charge_j6"), lecture=0.5, toggle=900, renouvellement=300, duree_s=900,
                   relais_dir=RELAIS_J6, port_faux=8553, port_relais=8554)
    try:
        b.lancer()
        yield b
    finally:
        b.arreter()


def test_gravite_du_relais_prioritaire_motifs_en_repli():
    d = {"alertes": ["Batterie à 5 % et prise éteinte.", "Cloud Shelly activé."],
         "alertes_detail": [{"texte": "Batterie à 5 % et prise éteinte.", "gravite": "mineur"},
                            {"texte": "Cloud Shelly activé.", "gravite": "mineur"}]}
    assert [a.gravite for a in PB.alertes_vue(PB.alertes_charge(200, d))] == ["mineur"], \
        "passage normal à 5 % : le relais dit mineur, le motif ne l'emporte pas"
    d["alertes_detail"][0]["gravite"] = "grave"
    a = PB.alertes_vue(PB.alertes_charge(200, d))
    assert [x.gravite for x in a] == ["grave", "mineur"] and a[0].cle == "charge:bas_eteinte"
    sans = {"alertes": d["alertes"]}                       # relais plus ancien : repli sur GRAVES_CHARGE
    assert [x.gravite for x in PB.alertes_vue(PB.alertes_charge(200, sans))] == ["grave", "mineur"]
    assert PB.bornes_seuils({"seuil_bas_min": 5, "seuil_bas_max": 70, "ecart_min": 10}) == (5, 70, 10)
    assert PB.bornes_seuils({"seuil_bas_min": 5}) == (5, 80, 5)


class Notif:
    def __init__(self):
        self.envoyees = []

    def notifier(self, titre, texte):
        self.envoyees.append(texte)

    def calmer(self):
        pass


def _suivre_j6(qapp, b, duree_s, cond_fin=None):
    """Lit /v3/charge toutes les 0,3 s (appli réelle : SuiviCharge -> alertes_vue -> Alertes de la Vue)."""
    s = PB.SuiviCharge(Acces(lambda: (b.url, b.jeton)), en_ligne())
    n = Notif()
    al = Alertes(en_ligne(), n)
    s.alertes_changees.connect(lambda l: al.poser_externes(PB.alertes_vue(l)))
    vus = []
    fin = time.monotonic() + duree_s
    while time.monotonic() < fin:
        s.lire()
        attendre(qapp, lambda: not s.acces.en_vol("charge_lire"), 5)
        vus.append(list(s.alertes))
        if cond_fin is not None and cond_fin(n):
            break
        attendre(qapp, lambda: False, 0.3)
    d = s.donnees
    s.acces.arreter()
    s.arreter()
    return n, vus, d


def _couper_avec_filet(qapp, b):
    b.faux("mode?refuse_on=0")
    b.faux("regler?output=1")
    b.niveau(96)
    assert attendre(qapp, lambda: b.sortie() is False and
                    b.faux("etat")["statut"].get("timer_started_at") is not None, 15), "coupure à 96 % avec filet"


def test_j6_passage_normal_a_5_pourcent_aucune_grave(qapp, bc6):
    _couper_avec_filet(qapp, bc6)
    bc6.niveau(5)
    n, vus, d = _suivre_j6(qapp, bc6, 6)
    assert bc6.sortie() is True, "le service a rallumé à 5 %"
    assert "alertes_detail" in d and "seuil_bas_max" in d and "ecart_min" in d
    assert PB.bornes_seuils(d) == (d["seuil_bas_min"], d["seuil_bas_max"], d["ecart_min"])
    assert n.envoyees == [], f"aucune notification grave sur un passage normal ; vu : {vus}"
    bc6.niveau(50)


def test_j6_prise_maintenue_eteinte_au_seuil_bas_une_grave(qapp, bc6):
    _couper_avec_filet(qapp, bc6)
    bc6.faux("mode?refuse_on=1")                           # relais de la prise bloqué : elle RESTE éteinte
    try:
        bc6.niveau(5)
        n, vus, d = _suivre_j6(qapp, bc6, 20, cond_fin=lambda n: n.envoyees)
        assert bc6.sortie() is False
        assert len(n.envoyees) == 1 and n.envoyees[0].startswith("Charge : Batterie à 5 % et prise éteinte"), vus
        assert any(g == "grave" for g in [x["gravite"] for x in d["alertes_detail"]])
    finally:
        bc6.faux("mode?refuse_on=0")
        bc6.niveau(50)
