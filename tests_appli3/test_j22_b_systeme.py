"""J22 lot B, n° 9 (01/01/2027) : Système › Maintenance : « Mettre à jour (N paquets) », « Redémarrer », « Éteindre »
avec confirmation explicite dans une place réservée, grisés avec la raison si le programme root n'est pas installé
(ou si le relais n'a pas « actions_root »), suivi du journal, attente propre du retour du serveur.

Faux transport (aucun réseau, aucun vrai ordre). Les tests échouent sur l'ancien code : il n'y avait pas de vue
Maintenance."""
import importlib.util
import json
import os
import tempfile
import threading
import time

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from conftest import attendre
from app3 import client, requetes
from app3 import page_systeme as PS
from app3.ui import theme
from test_tailscale_systeme import rep_systeme


def _relais_systeme():
    """Module du relais (ActionsRoot) : RELAIS_CODE, sinon la copie de travail J22, sinon ~/Projet/tension_servs."""
    for d in (os.environ.get("RELAIS_CODE"), os.path.expanduser("~/Projet/tension_servs/work/j22/tension_servs"),
              os.path.expanduser("~/Projet/tension_servs")):
        f = os.path.join(d, "monitoring_v4_systeme.py") if d else ""
        if f and os.path.exists(f):
            spec = importlib.util.spec_from_file_location("monitoring_v4_systeme_pour_appli", f)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            if hasattr(m, "ActionsRoot"):
                return m
    return None


SY = _relais_systeme()
LIGNES_OK = ["Lecture des listes de paquets…", "Les paquets suivants seront mis à jour :", "  apt tailscale",
             "2 mis à jour, 0 nouvellement installés, 0 à enlever et 0 non mis à jour."]


def actions(installe=True, en_cours=False, journal=None, conforme=True, code=0, etape=None, arret=None):
    """« actions_root » fabriqué par le VRAI ActionsRoot.etat() du relais (faux programme, essai=True) : mêmes clés,
    mêmes types que la réponse réelle (correction C2 : dernier_journal est une LISTE, debut/fin/code/etape dans maj)."""
    if SY is None:
        pytest.skip("code du relais introuvable (RELAIS_CODE)")
    with tempfile.TemporaryDirectory(prefix="j22_actions_") as d:
        prog = os.path.join(d, "faux_root.py")
        if installe:
            with open(prog, "w") as f:
                f.write("#!/bin/sh\nexit 0\n")
            os.chmod(prog, 0o755)
        ref = prog
        if not conforme:
            ref = os.path.join(d, "reference.py")
            with open(ref, "w") as f:
                f.write("# autre version\n")
        maj = {"en_cours": en_cours, "debut": "2027-01-01T18:00:00", "fin": None if en_cours else "2027-01-01T18:03:00",
               "code": None if en_cours else code,
               "etape": etape or ("apt-get upgrade" if en_cours else ("fini" if code == 0 else "apt-get update en erreur")),
               "redemarrage_requis": False}
        etat = {"maj": maj}
        if arret:
            etat["alimentation"] = {"action": arret, "demande": time.strftime("%Y-%m-%dT%H:%M:%S"), "dans_s": 10}
        with open(os.path.join(d, "etat.json"), "w") as f:
            json.dump(etat, f)
        with open(os.path.join(d, "maj.log"), "w", encoding="utf-8") as f:
            f.write("\n".join(journal if journal is not None else LIGNES_OK) + "\n")
        return SY.ActionsRoot(prog, ref, d, essai=True).etat()


class FauxSysteme:
    """Faux relais : GET /v3/systeme (avec ou sans « actions_root »), POST /v3/systeme/<action>."""

    def __init__(self, ar="defaut"):
        self.ar = actions() if ar == "defaut" else ar
        self.posts = []
        self.code_post = 202
        self.injoignable = False
        self.verrou = threading.Lock()

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        if self.injoignable:
            raise client.ErreurRelais("hors_ligne", "Relais injoignable.")
        if methode == "POST" and chemin.startswith("/v3/systeme/"):
            with self.verrou:
                self.posts.append((chemin, corps))
            if not (isinstance(corps, dict) and corps.get("confirme") is True):
                return 400, {"erreur": "confirmation absente"}, 10
            return self.code_post, {"ok": True} if self.code_post == 202 else {"erreur": f"refus {self.code_post}"}, 10
        if chemin == "/v3/systeme":
            r = rep_systeme()
            if self.ar is not None:
                r["actions_root"] = json.loads(json.dumps(self.ar))
            return 200, r, 100
        return 404, {"erreur": "Route inconnue"}, 0


def page(qapp, faux, th="pale", largeur=1300):
    theme.appliquer(qapp, th)
    p = PS.PageSysteme(acces=requetes.Acces(lambda: ("x", "jeton-de-test"), faire_=faux))
    p.resize(largeur, 700)
    p.show()
    p.montrer("maintenance")
    v = p.vues["maintenance"]
    assert attendre(qapp, lambda: v.rep is not None or not v.en_ligne and v.statut[0], 5)
    for _ in range(3):
        qapp.processEvents()
    return p, v


def fermer(qapp, p):
    p.hide()
    p.acces.arreter()
    p.deleteLater()
    qapp.processEvents()
    theme.appliquer(qapp, "pale")


def sonde_double_clic(qapp, racine, widget):
    """press, release, 120 ms, press, dblclick, release, envoyés au widget sous la souris (childAt)."""
    centre = widget.mapTo(racine, QPoint(widget.width() // 2, widget.height() // 2))
    cible = racine.childAt(centre) or racine
    pos = QPointF(cible.mapFrom(racine, centre))
    for genre, t in ((QEvent.Type.MouseButtonPress, 0), (QEvent.Type.MouseButtonRelease, 40),
                     (QEvent.Type.MouseButtonPress, 160), (QEvent.Type.MouseButtonDblClick, 160),
                     (QEvent.Type.MouseButtonRelease, 200)):
        if t == 160 and genre == QEvent.Type.MouseButtonPress:
            attendre(qapp, lambda: False, .12)
        ev = QMouseEvent(genre, pos, cible.mapToGlobal(pos), Qt.MouseButton.LeftButton,
                         Qt.MouseButton.NoButton if genre == QEvent.Type.MouseButtonRelease else Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier)
        ev.setTimestamp(90000 + t)
        QApplication.sendEvent(cible, ev)
        qapp.processEvents()
    return cible


def test_vue_maintenance_et_bouton_depuis_l_etat(qapp):
    f = FauxSysteme()
    p, v = page(qapp, f)
    try:
        assert "Entretien" in [b.texte for b in p.sous.boutons.values()]
        assert v.b_maj.texte == "Mettre à jour (2 paquets)" and v.b_maj.isEnabled()
        assert v.b_redemarrer.isEnabled() and v.b_eteindre.isEnabled()
        assert "2 mis à jour" in v.journal.toPlainText() and "réussie" in v.t_journal_info.text()
        assert "Redémarrage requis" in v.t_redemarrage.text()
        p.montrer("etat")
        assert attendre(qapp, lambda: p.vues["etat"].rep is not None, 5)
        p.vues["etat"].b_maintenance.click()
        assert p.vue() == "maintenance"
    finally:
        fermer(qapp, p)


@pytest.mark.parametrize("ar, attendu", [(None, "relais à mettre à jour"), ("absent", "pas installé"),
                                         ("different", "différent de la copie relue")])
def test_grise_avec_la_raison_sans_programme_root(qapp, ar, attendu):
    # C2 : conforme faux -> le relais met permis=false : boutons grisés avec la raison (l'ancien code les laissait
    # actifs, puis le relais répondait 503)
    ar = {"absent": lambda: actions(installe=False), "different": lambda: actions(conforme=False)}.get(ar, lambda: ar)()
    f = FauxSysteme(ar)
    p, v = page(qapp, f)
    try:
        for b in (v.b_maj, v.b_redemarrer, v.b_eteindre):
            assert not b.isEnabled() and attendu in b.toolTip(), (b.texte, b.toolTip())
        assert attendu in v.t_alim_etat.text()
        v.armer("redemarrer")
        assert v.armee is None and not f.posts, "aucune confirmation ne s'ouvre"
    finally:
        fermer(qapp, p)


@pytest.mark.parametrize("th", ["pale", "vif"])
@pytest.mark.parametrize("largeur", [904, 1310])
def test_redemarrer_confirmation_double_clic_et_rien_ne_bouge(qapp, th, largeur):
    f = FauxSysteme()
    p, v = page(qapp, f, th, largeur)
    try:
        suivis = (v.b_maj, v.b_redemarrer, v.b_eteindre, v.conf_alim, v.conf_maj)

        def geo():
            return [(w.mapTo(p, QPoint(0, 0)), w.size()) for w in suivis]
        avant = geo()
        cible = sonde_double_clic(qapp, p, v.b_redemarrer)
        assert cible is v.b_redemarrer, "childAt vise bien Redémarrer"
        assert v.armee == "redemarrer" and not f.posts, "double-clic : la confirmation s'ouvre, rien n'est envoyé"
        assert not v.b_redemarrer.isEnabled() and not v.b_eteindre.isEnabled() and not v.b_maj.isEnabled()
        z = v.conf_alim
        assert z.b_confirmer.isVisible() and "Redémarrer le serveur maintenant" in z.question.text()
        assert "environ 1 minute" in z.question.text() and "reprises automatiquement" in z.question.text()
        r_conf = z.b_confirmer.geometry().translated(z.b_confirmer.mapTo(p, QPoint(0, 0)) - z.b_confirmer.pos())
        r_red = v.b_redemarrer.geometry().translated(v.b_redemarrer.mapTo(p, QPoint(0, 0)) - v.b_redemarrer.pos())
        assert not r_conf.intersects(r_red), "« Confirmer » ne recouvre pas le bouton cliqué"
        assert geo() == avant, "rien n'a bougé"
        sonde_double_clic(qapp, p, z.b_confirmer)
        assert attendre(qapp, lambda: len(f.posts) >= 1 and not v.acces.en_vol("systeme_action"), 5)
        attendre(qapp, lambda: False, .2)
        assert f.posts == [("/v3/systeme/redemarrer", {"confirme": True})], "un double-clic = une seule demande"
        assert "Redémarrage demandé" in v.t_alim_etat.text() and geo() == avant
        assert not v.b_redemarrer.isEnabled(), "suivi en cours : pas de 2e demande"
    finally:
        fermer(qapp, p)


def test_attente_propre_du_retour_du_serveur(qapp):
    f = FauxSysteme()
    p, v = page(qapp, f)
    try:
        v.armer("redemarrer")
        v.conf_alim.b_confirmer.click()
        assert attendre(qapp, lambda: v.suivi is not None, 5)
        assert v._minuteur.interval() == int(PS.PERIODE_SUIVI_S * 1000), "sondage serré pendant le suivi"
        v.t_demande = -1e9
        v.tic()                                      # le relais répond encore (ancien démarrage) : pas « revenu »
        assert attendre(qapp, lambda: not v.acces.en_vol("systeme_maint"), 5)
        assert v.suivi is not None and "revenu" not in v.t_alim_etat.text()
        f.injoignable = True
        v.tic()
        assert attendre(qapp, lambda: v.suivi and v.suivi["injoignable"], 5)
        assert "injoignable pour l'instant" in v.t_alim_etat.text()
        f.injoignable = False
        v.tic()
        assert attendre(qapp, lambda: v.suivi is None, 5)
        assert "Serveur revenu" in v.t_alim_etat.text() and v.b_redemarrer.isEnabled()
        assert v._minuteur.interval() == int(PS.PERIODE_MAINT_S * 1000)
    finally:
        fermer(qapp, p)


def test_mise_a_jour_confirmee_puis_suivie(qapp):
    f = FauxSysteme()
    p, v = page(qapp, f)
    try:
        v.b_maj.click()
        assert v.armee == "maj" and v.conf_maj.b_confirmer.isVisible() and not v.conf_alim.b_confirmer.isVisible()
        v.conf_maj.b_annuler.click()
        assert v.armee is None and not f.posts and v.b_maj.isEnabled()
        v.b_maj.click()
        f.ar = actions(en_cours=True, journal=["Lecture des listes de paquets…"] * 5000 + ["x" * 5000])
        v.conf_maj.b_confirmer.click()
        assert attendre(qapp, lambda: f.posts and v.actions and v.actions["maj_en_cours"]
                        and v.journal.toPlainText().endswith("x"), 5)
        assert v.b_maj.texte == "Mise à jour en cours…" and not v.b_maj.isEnabled()
        assert not v.b_redemarrer.isEnabled() and "en cours" in v.b_redemarrer.toolTip()
        assert v.journal.blockCount() <= PS.JOURNAL_LIGNES, "journal géant borné"
        assert max(len(l) for l in v.journal.toPlainText().split("\n")) <= PS.JOURNAL_LARGEUR
    finally:
        fermer(qapp, p)


@pytest.mark.parametrize("code, mot", [(409, "refus 409"), (503, "refus 503"), (500, "refus 500")])
def test_refus_du_relais_montre(qapp, code, mot):
    f = FauxSysteme()
    f.code_post = code
    p, v = page(qapp, f)
    try:
        v.armer("eteindre")
        v.confirmer()
        assert attendre(qapp, lambda: mot in v.t_alim_etat.text(), 5), v.t_alim_etat.text()
        assert v.suivi is None and v.b_eteindre.isEnabled()
    finally:
        fermer(qapp, p)


def test_C2_echec_de_la_mise_a_jour_montre_avec_l_etape(qapp):     # ancien code : échec jamais montré
    f = FauxSysteme(actions(code=100, etape="apt-get update en erreur",
                            journal=["Err:1 http://deb.debian.org trixie InRelease", "E: échec du téléchargement"]))
    p, v = page(qapp, f)
    try:
        t = v.t_journal_info.text()
        assert "échec (code 100)" in t and "apt-get update en erreur" in t and "commencée 18:00" in t, t
        assert v.t_journal_info.role == "danger_txt"
        assert "E: échec du téléchargement" in v.journal.toPlainText()
        assert v.b_maj.isEnabled(), "un échec passé n'empêche pas de relancer"
    finally:
        fermer(qapp, p)


def test_C2_mise_a_jour_en_cours_et_arret_demande_suivent_le_relais(qapp):
    f = FauxSysteme(actions(en_cours=True))
    p, v = page(qapp, f)
    try:
        assert "en cours : apt-get upgrade" in v.t_journal_info.text()
        assert not v.b_maj.isEnabled() and not v.b_redemarrer.isEnabled()
        f.ar = actions(arret="redemarrer")                       # C1 : minuterie de redémarrage en cours
        v.t_demande = -1e9
        v.tic()
        assert attendre(qapp, lambda: v.actions and v.actions["arret_en_attente"], 5)
        assert not v.b_maj.isEnabled() and "redémarrage demandé" in v.b_maj.toolTip().lower(), v.b_maj.toolTip()
        assert not v.b_eteindre.isEnabled()
        v.armer("maj")
        assert v.armee is None and not f.posts
    finally:
        fermer(qapp, p)


def _coupes(v):
    """Textes de la vue coupés par « … » (TexteBorne : coupe ; ligne simple : plus large que sa place)."""
    res = []
    for w in v.findChildren(QWidget):
        if not w.isVisible() or not hasattr(w, "text"):
            continue
        if isinstance(w, PS.TexteBorne):       # texte entier affiché ? (un « … » écrit dans le texte n'est pas une coupe)
            if " ".join(" ".join(w.lignes()).split()) != " ".join(w.text().split()):
                res.append(w.text())
        elif hasattr(w, "fm") and w.text() and w.fm.horizontalAdvance(w.text()) > w.width() + 0.5:
            res.append(w.text())
    return res


@pytest.mark.parametrize("th", ["pale", "vif"])
@pytest.mark.parametrize("largeur", [904, 1310])
def test_C5_aucun_texte_coupe(qapp, th, largeur):                # ancien code : question, raison, intro coupées
    cas = [("normal", actions()), ("sans_root", actions(installe=False)), ("different", actions(conforme=False)),
           ("echec", actions(code=100)), ("en_cours", actions(en_cours=True)), ("arret", actions(arret="eteindre")),
           ("ancien_relais", None)]
    for nom, ar in cas:
        f = FauxSysteme(ar)
        p, v = page(qapp, f, th, largeur)
        try:
            assert _coupes(v) == [], (nom, _coupes(v))
            if nom == "normal":
                for action in ("redemarrer", "eteindre", "maj"):
                    v.armer(action)
                    qapp.processEvents()
                    assert v.armee == action
                    assert _coupes(v) == [], (action, _coupes(v))
                    v.annuler_confirmation()
        finally:
            fermer(qapp, p)


def test_confirmation_oubliee_en_quittant_la_vue_et_par_echap(qapp):
    f = FauxSysteme()
    p, v = page(qapp, f)
    try:
        v.armer("eteindre")
        assert "bouton du PC" in v.conf_alim.question.text() and "aucun allumage à distance" in v.conf_alim.question.text()
        assert p.annuler_confirmation() is True and v.armee is None
        v.armer("eteindre")
        p.montrer("etat")
        assert v.armee is None and not f.posts
    finally:
        fermer(qapp, p)
