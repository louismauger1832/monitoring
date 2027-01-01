"""J6 lot C3 (30/12/2026) : corrections des pages après le 1er passage du testeur (jalons/J17_testeur).

Chaque test refait le constat du testeur et échoue sur l'ancien code (archive jalons/J18_corrections/
archive_C3_avant_*) : C3_ANCIEN=<copie de working/ avec l'ancien app3> pour le rejouer sur l'ancien code.
D3 (gels) : les mutations sont celles du proxy du testeur (scripts/proxy.py, `muter`), recopiées ici.
"""
import gc
import json
import os
import sys
import time

if os.environ.get("C3_ANCIEN"):
    sys.path.insert(0, os.environ["C3_ANCIEN"])

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from conftest import attendre
from app3 import page_batterie as PB
from app3 import page_blocnotes as PN
from app3 import page_claude as PC
from app3 import page_reglages as PR
from app3 import page_systeme as PS
from app3 import page_tailscale as PT
from app3 import requetes
from app3 import vue_ensemble as VE
from app3.etat import Etat
from app3.ui import theme

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(ICI, "..", "tests_serveur"))


# ================================================================== D2 : valeurs nulles
def test_d2_historique_nuls_ni_exception_ni_lecture_eternelle():
    vus = []
    h = VE.Histo(None, "cpu", 3600, 60, vus.append)
    t0 = int(time.time()) - 600
    h._recu(200, {"t": [None, t0, "x", float("nan"), t0 + 60], "v": [1, None, 3, 4, "y"], "a": None}, None)
    assert vus == [h], "le rappel est appelé : la courbe quitte « en cours de lecture »"
    assert h.liste() == [(t0, None), (t0 + 60, None)] and h.dernier == t0 + 60
    h._recu(200, {"t": None, "v": None}, None)
    assert len(vus) == 2


def test_d2_statistiques_avec_t_nul():
    s = PB.stats_mois([(None, 50), (1000, 40)], [(None, 3.0), (1000, 2.0)], [(None, 1.0)], [], 2000,
                      duree_s=3600, pas=300)
    assert s["mesure_s"] == 300 and s["batterie_s"] == 300


# ================================================================== D4 : accord
def test_d4_chaque_mot_accorde():
    t = "23 connexion(s) réussie(s) (dont 23 Tailscale SSH), 1 refusée(s), 3 refus(s)"
    assert PS.sans_parentheses(t) == "23 connexions réussies (dont 23 Tailscale SSH), 1 refusée, 3 refus"


# ================================================================== D6 : légende de la couleur du trait
def test_d6_legende_batterie_couleur_du_dernier_trait():
    couleurs = {"en charge": "ok", "en décharge": "attention"}
    assert VE.legende_courbe(["en charge", "en décharge"], couleurs)[1] == ("batterie", "attention")
    assert VE.legende_courbe(["en décharge", "en charge"], couleurs)[1] == ("batterie", "ok")
    assert VE.legende_courbe([], couleurs)[1] == ("batterie", "ok")


# ================================================================== D11
def test_d11_etat_inconnu_jamais_sur_secteur():
    for b in ({"pct": 50}, {"pct": 50, "etat": None}, {"pct": 50, "etat": "inconnu"}):
        assert "Sur secteur" not in VE.textes_batterie(b)[3], b
    assert "Sur secteur" in VE.textes_batterie({"pct": 100, "etat": "pleine"})[3]


def test_d11_notes_de_la_meme_seconde_dans_l_ordre(tmp_path):
    from datetime import datetime
    c = PN.Carnet(tmp_path / "carnet.json", horloge=lambda: datetime(2026, 12, 30, 20, 0, 0))
    ids = [c.creer(f"note {i}") for i in range(5)]
    vue = {o["id"]: o for o in c.attente}
    a_faire = PN.notes_de(vue, PN.PROJETS, PN.TOUTES)       # J22 : onglet Projets (à faire), sous-onglet Toutes
    assert [n["texte"] for n in a_faire] == ["note 4", "note 3", "note 2", "note 1", "note 0"]
    import re
    assert all(re.match(r"^[A-Za-z0-9_-]{8,40}$", i) for i in ids), "accepté par le relais"


def test_d11_ajouter_inactif_se_voit(qapp):
    theme.appliquer(qapp, "pale")
    b = PS.cartes.Bouton("Ajouter", "primaire")
    PN.poser_actif(b, False, "primaire")
    assert not b.isEnabled() and (b.property("genre") or "") == "", "inactif : bouton neutre, pas bleu"
    PN.poser_actif(b, True, "primaire")
    assert b.isEnabled() and b.property("genre") == "primaire"


def coupe_sans_points(label):
    """Le texte affiché tient-il dans l'étiquette ? Sinon, finit-il par « … » ?"""
    from PySide6.QtGui import QFontMetricsF
    t = label.text()
    return QFontMetricsF(label.font()).horizontalAdvance(t) > label.contentsRect().width() + 1 and not t.endswith("…")


def test_d11_textes_coupes_par_points_en_vif_a_960(qapp):
    theme.appliquer(qapp, "vif")
    try:
        p = PS.CarteLatence("orbit", "Orbit")
        p.resize(210, 260)
        p.show()
        r = {"nb": 3, "https": {"moyenne_ms": 210, "p95_ms": 300, "max_ms": 1500}, "local": {"moyenne_ms": 12},
             "sans_reponse_https": 2, "points": []}
        p.definir(r, "2026-12-30T20:00:00", 24)
        qapp.processEvents()
        assert not coupe_sans_points(p.resume), p.resume.text()
        assert p.resume.toolTip().startswith("HTTPS moy. 210 ms"), "texte entier en infobulle"
        c = VE.CarteVue("Consommation", None)
        c.widget.resize(200, 160)
        c.widget.show()
        c.montrer("3,2", "W", "Machine entière (batterie)", ["", ""])
        qapp.processEvents()
        assert not coupe_sans_points(c.widget.detail), c.widget.detail.text()
        c.widget.resize(600, 160)
        qapp.processEvents()
        assert c.widget.detail.text() == "Machine entière (batterie)", "entier dès que la place revient"
        p.deleteLater()
        c.widget.deleteLater()
    finally:
        theme.appliquer(qapp, "pale")


# ================================================================== D1 : vraie case à cocher
def test_d1_notification_case_a_cocher(qapp, tmp_path, monkeypatch):
    from app3 import alertes
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    p = PR.PageReglages({"relais": "http://127.0.0.1:8565", "jeton": "x" * 20, "theme": "pale"}, Etat())
    try:
        b = p.b_notif
        texte = b.text()
        etat0 = b.isChecked()
        b.click()
        b.click()                                            # double-clic : l'état revient… et cela se voit
        assert b.isChecked() == etat0 == alertes.notif_active()
        assert b.text() == texte == "Notifier les alertes graves", "libellé fixe : la case dit l'état"
        b.click()
        assert b.isChecked() != etat0 and alertes.notif_active() == b.isChecked()
        from PySide6.QtWidgets import QAbstractButton
        assert isinstance(b, QAbstractButton) and b.isCheckable()
    finally:
        p.deleteLater()


# ================================================================== D3 : réponses géantes, gels ≤ 100 ms
LONG = "Texte-très-long-sans-espace-" * 80 + " fin"


def muter(v, mode, prof=0):
    """Copie de jalons/J17_testeur/scripts/proxy.py (mêmes mutations que le testeur)."""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if prof == 0 and (k.startswith("_") or k == "v"):
                out[k] = x
            else:
                out[k] = muter(x, mode, prof + 1)
        return out
    if isinstance(v, list):
        if mode == "geants" and v:
            res = []
            for i in range(300):
                e = v[i % len(v)]
                if isinstance(e, dict):
                    e = dict(e)
                    for cle in ("pid", "id", "nom", "titre", "texte"):
                        if cle in e and isinstance(e[cle], (int, str)):
                            e[cle] = (e[cle] + 100000 * (i + 1)) if isinstance(e[cle], int) else f"{e[cle]}-{i}"
                res.append(e)
            return res
        return [muter(x, mode, prof + 1) for x in v]
    if mode == "nuls":
        return None
    if mode == "longs" and isinstance(v, str):
        return v + "-" + LONG
    return v


def reponses_banc():
    import test_claude as TC
    import test_tailscale_systeme as TS
    t0 = int(time.time()) // 60 * 60
    hist = {"t": [t0 - 60 * i for i in range(720)][::-1], "v": [30 + (i % 7) for i in range(720)], "a": t0}
    return {"/v3/tailscale": TS.rep_tailscale(), "/v3/systeme": TS.rep_systeme(), "/v2/latence": TS.rep_latence(24),
            "/v3/applis": TS.rep_applis(), "/v3/claude": TC.reponse(), "/v3/historique": hist,
            "/v3/evenements": {"nb": 2, "evenements": [{"t": t0 - 600, "type": "arret_pc", "sujet": "pc",
                                                           "detail": {"cause": "batterie", "eteint_s": 60}}]}}


class Faux(object):
    def __init__(self, mode):
        self.mode, self.base = mode, reponses_banc()

    def __call__(self, relais, jeton, methode, chemin, corps, delai):
        for prefixe, r in self.base.items():
            if chemin.startswith(prefixe):
                r = json.loads(json.dumps(r))
                return 200, (r if self.mode == "aucune" else muter(r, self.mode)), 100
        return 404, {"erreur": "Route inconnue"}, 0


class Sonde(object):
    """Comme la sonde du testeur (s7_robustesse.py) : minuteur de 10 ms, plus long écart entre deux tics."""

    def __init__(self):
        self.t = QTimer()
        self.t.setInterval(10)
        self.t.timeout.connect(self._tic)
        self.prec, self.pire = time.monotonic(), 0.0
        self.t0, self.longs = self.prec, []
        self.t.start()

    def _tic(self):
        m = time.monotonic()
        if m - self.prec > 0.05:
            self.longs.append((round(self.prec - self.t0, 2), round(1000 * (m - self.prec))))
        self.pire = max(self.pire, m - self.prec)
        self.prec = m

    def zero(self):
        self.prec, self.pire, self.t0, self.longs = time.monotonic(), 0.0, time.monotonic(), []


def tourner(qapp, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        qapp.processEvents()
        time.sleep(0.002)


def etat_faux(mode):
    import banc_v3
    e = Etat()
    e.recevoir("complet", muter(banc_v3.Faux().etat(), mode))
    return e


def pages(mode):
    acces = requetes.Acces(lambda: ("x", "jeton-de-test"), faire_=Faux(mode))
    e = etat_faux(mode)
    res = [("vue", VE.VueEnsemble(e, acces)), ("batterie", PB.PageBatterie(e, acces)),
           ("tailscale", PT.PageTailscale(e, {}, acces=acces)), ("claude", PC.PageClaude(e, {}, acces=acces))]
    ps = PS.PageSysteme(e, {}, acces=acces)
    for v in ("etat", "latence", "applis", "coffre"):
        res.append((f"systeme-{v}", (ps, v)))
    return res, acces, e


GELS = {}
LONGS = {}                         # (mode, page) -> [(instant après l'ouverture, ms)] des tours de plus de 50 ms


def relire(p, vue):
    """Redemande tout de suite ce que la page lit (comme à la fin de sa période)."""
    cible = p.vues[vue] if vue else p
    if hasattr(cible, "t_demande"):
        cible.t_demande = -1e9
    if hasattr(cible, "tic"):
        cible.tic()
    for h in getattr(cible, "histos", {}).values():
        h.points, h.dernier = {}, None
    if hasattr(cible, "demander_historique"):
        cible.demander_historique()


@pytest.mark.parametrize("mode", ["geants", "longs", "nuls"])
def test_d3_gels_au_plus_100_ms(qapp, mode):
    """La page est ouverte avec des réponses normales (sa 1re peinture, coût du socle ui, est mesurée à part et
    seulement notée), puis reçoit les réponses mutées du testeur (relecture + relevé) : aucun tour de boucle de
    plus de 100 ms pendant ces réceptions."""
    import banc_v3
    theme.appliquer(qapp, "pale" if mode != "longs" else "vif")
    liste, acces, e = pages("aucune")
    faux = acces._faire
    sonde = Sonde()
    pires, ouvertures = {}, {}
    try:
        for nom, p in liste:
            vue = None
            if isinstance(p, tuple):
                p, vue = p
            faux.mode = "aucune"
            p.resize(1366, 700)
            sonde.zero()
            p.show()
            if vue:
                p.montrer(vue)
            tourner(qapp, 1.2)
            ouvertures[nom] = round(sonde.pire * 1000)
            faux.mode = mode
            gc.collect()                 # ramasse-miettes des pages précédentes : pas mis sur le compte de celle-ci
            sonde.zero()
            relire(p, vue)
            e.recevoir("complet", muter(banc_v3.Faux().etat(), mode))
            tourner(qapp, 1.5)
            e.recevoir("complet", muter(banc_v3.Faux().etat(), mode))      # un relevé de plus
            tourner(qapp, .6)
            pires[nom] = round(sonde.pire * 1000)
            LONGS[(mode, nom)] = sonde.longs
            if vue in (None, "coffre"):
                p.hide()
    finally:
        sonde.t.stop()
        acces.arreter()
    GELS[mode] = pires
    print(mode, "réception", pires, "| 1re ouverture (socle)", ouvertures)
    print({k: v for k, v in LONGS.items() if k[0] == mode and v})
    assert max(pires.values()) <= 100, f"{mode} : {pires}"


# ================================================================== Système › État à 960 × 600
def lignes_coupees(vue):
    """Lignes de texte de la vue qui ne tiennent pas en entier (elles seraient coupées par « … »)."""
    from PySide6.QtGui import QFontMetricsF
    res = []
    for w in vue.findChildren(PS.cartes.TexteLeger):
        if w.isVisible() and w.text() and w.fm.horizontalAdvance(w.text()) > w.width() + 1:
            res.append(w.text())
    return res


@pytest.mark.parametrize("th", ["pale", "vif"])
def test_systeme_etat_960x600_peu_de_lignes_coupees(qapp, th):
    import test_tailscale_systeme as TS
    theme.appliquer(qapp, th)
    theme.definir_compact(True)                # fenêtre de 600 px de haut : mode compact
    rel = TS.FauxRelais()
    sy = TS.rep_systeme()
    sy["securite"]["resume"]["texte"] = "23 connexion(s) réussie(s) (dont 23 Tailscale SSH), 3 refusée(s)"
    rel.systeme = sy
    p = PS.PageSysteme(acces=requetes.Acces(lambda: ("x", "y"), faire_=rel))
    try:
        p.resize(960, 470)                     # place de la page dans une fenêtre de 960 × 600
        p.show()
        v = p.vues["etat"]
        assert attendre(qapp, lambda: v.rep is not None, 5)
        for _ in range(5):
            qapp.processEvents()
        coupees = lignes_coupees(v)
        print(th, len(coupees), coupees)
        assert len(coupees) <= 2, coupees      # avant : 10 (vif) / 6 (pâle) sur cette réponse ; après : 1 / 0
    finally:
        theme.definir_compact(False)
        p.hide()
        p.deleteLater()


def test_d11_ajouter_inactif_des_l_ouverture(qapp, tmp_path, monkeypatch):
    """Zone vide à l'ouverture : « Ajouter » est inactif ET neutre (avant : actif et bleu jusqu'à la 1re frappe)."""
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    theme.appliquer(qapp, "pale")
    acces = requetes.Acces(lambda: ("x", "y"), faire_=lambda *a: (404, {"erreur": "Route inconnue"}, 0))
    p = PN.PageBlocNotes(Etat(), {}, acces=acces)
    try:
        assert not p.b_ajouter.isEnabled() and (p.b_ajouter.property("genre") or "") == ""
        p.zone.setPlainText("une idée")
        assert p.b_ajouter.isEnabled() and p.b_ajouter.property("genre") == "primaire"
    finally:
        acces.arreter()
        p.deleteLater()


# ================================================================== v2 : rien de caché dans les notes ni le coffre
def ouvrir_en_defilant(qapp, liste, ligne):
    """Fait défiler la liste jusqu'à la ligne, puis clique au centre de sa partie visible (geste de Louis)."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    def visible():
        liste.zone.ensureWidgetVisible(ligne, 0, 0)
        return not ligne.visibleRegion().boundingRect().isEmpty()
    attendre(qapp, visible, 2)
    r = ligne.visibleRegion().boundingRect()
    assert not r.isEmpty(), f"ligne atteignable en défilant ({ligne.isVisible()}, {ligne.geometry()}, " \
                            f"{liste.zone.verticalScrollBar().value()}/{liste.zone.verticalScrollBar().maximum()})"
    QTest.mouseClick(ligne, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, r.center())


def test_v2_aucune_note_cachee_120_toutes_40_corbeille(qapp, tmp_path, monkeypatch):
    from datetime import datetime, timedelta
    from app3.page_tailscale import POSEUR
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    theme.appliquer(qapp, "pale")
    t0 = datetime(2026, 12, 30, 20, 0, 0)
    c = PN.Carnet(tmp_path / "carnet.json", horloge=lambda: t0)
    acces = requetes.Acces(lambda: ("x", "y"), faire_=lambda *a: (503, {"erreur": "faux relais"}, 0))
    p = PN.PageBlocNotes(Etat(), {}, acces=acces, carnet=c)
    sonde = Sonde()
    try:
        p.resize(1366, 700)
        p.show()                                             # 1re ouverture (socle ui) : hors mesure, comme D3
        tourner(qapp, .5)
        ids = [c.creer(f"note factice {i:03d}") for i in range(160)]
        for i, nid in enumerate(ids):
            if i % 3 == 0 and i < 120:
                c.modifier(nid, fait=True)
            if i >= 120:
                c.modifier(nid, supprimee=True)
        gc.collect()
        sonde.zero()
        p.rafraichir()                                       # 160 notes arrivent d'un coup
        # J22 : les faites sont dans Finalisés, la corbeille est un onglet à part ; toujours : rien de caché
        faites = [nid for i, nid in enumerate(ids[:120]) if i % 3 == 0]
        a_faire = [nid for nid in ids[:120] if nid not in faites]
        for onglet, attendues in ((PN.PROJETS, a_faire), (PN.FINALISES, faites), (PN.ONGLET_CORBEILLE, ids[120:])):
            p.choisir_onglet(onglet)
            p.choisir_projet(PN.TOUTES) if onglet != PN.ONGLET_CORBEILLE else None
            assert attendre(qapp, lambda: p.liste.poses == len(p.liste.cles), 10)
            assert not p.liste.reste.isVisible() and "non affichée" not in p.liste.reste.text()
            montrees = list(p.liste.cles)
            assert sorted(montrees) == sorted(attendues), "toutes les notes sont dans la liste"
            for nid in attendues:
                ouvrir_en_defilant(qapp, p.liste, p.liste.lignes[nid])
                assert p.choisie == nid, "chaque note s'ouvre"
        assert sonde.pire <= 0.100, f"gel {round(sonde.pire * 1000)} ms {sonde.longs[:12]}"
    finally:
        sonde.t.stop()
        acces.arreter()
        p.hide()
        p.deleteLater()
        POSEUR.file.clear()


def test_v2_coffre_40_entrees_toutes_atteignables(qapp):
    ecrit = {}
    kr = type("K", (), {"d": {}, "get_password": lambda s, a, b: s.d.get((a, b)),
                         "set_password": lambda s, a, b, v: s.d.__setitem__((a, b), v),
                         "delete_password": lambda s, a, b: s.d.pop((a, b), None)})()
    cf = PS.Coffre(kr=kr, lire_brut=lambda: dict(ecrit), ecrire=lambda **k: ecrit.update(k))
    for e in cf.entrees():
        cf.definir_valeur(e["id"], "valeur-factice-" + e["id"])
    theme.appliquer(qapp, "pale")
    acces = requetes.Acces(lambda: ("x", "y"), faire_=lambda *a: (503, {"erreur": "x"}, 0))
    p = PS.PageSysteme(acces=acces, coffre=cf)
    sonde = Sonde()
    try:
        p.resize(1366, 700)
        p.show()
        p.montrer("coffre")                                  # 1re ouverture (socle ui) : hors mesure, comme D3
        liste = p.vues["coffre"].coffre.liste
        assert attendre(qapp, lambda: liste.poses == len(liste.cles) == 5, 10)
        tourner(qapp, .3)
        for i in range(35):
            cf.ajouter(f"entrée factice {i:02d}")
        for e in cf.entrees():
            cf.definir_valeur(e["id"], "valeur-factice-" + e["id"])
        gc.collect()
        sonde.zero()
        p.vues["coffre"].coffre.reconstruire()               # 35 entrées de plus d'un coup
        assert attendre(qapp, lambda: liste.poses == len(liste.cles) == 40, 10)
        assert not liste.reste.isVisible()
        for e in cf.entrees():
            l = liste.lignes[e["id"]]
            ouvrir_en_defilant(qapp, liste, l.b_voir)
            assert l.val.text() == "valeur-factice-" + e["id"], "chaque entrée se voit"
            l.masquer()
        assert sonde.pire <= 0.100, f"gel {round(sonde.pire * 1000)} ms {sonde.longs[:12]}"
    finally:
        sonde.t.stop()
        acces.arreter()
        p.hide()
        p.deleteLater()


def test_v2_echap_annule_l_arret_en_attente(qapp):
    """Échap (protocole du socle : annuler_confirmation) annule un « Arrêter » en attente dans la Vue d'ensemble ;
    rien n'est envoyé ; un 2e Échap ne trouve plus rien (False)."""
    import test_lot_v as LV
    acces = LV.FauxAcces()
    g = VE.ListeGourmands(acces)
    g.resize(620, 260)
    g.show()
    acces.reponses["/v3/processus/10"] = (200, {"pid": 10, "debut": 111, "arretable": True}, None)
    g.definir([LV.proc(10, 50, "chromium", debut=111), LV.proc(11, 40)])
    assert g.annuler_confirmation() is False, "rien en attente"
    g.boutons[0].click()
    assert g.b_confirmer.isVisible() and g.boutons[0].texte == "Annuler"
    assert g.annuler_confirmation() is True
    assert not g.b_confirmer.isVisible() and g.boutons[0].texte == "Arrêter" and g.cible is None
    assert acces.envoyes == [] and g.annuler_confirmation() is False
    LV._GARDES.append(g)


def test_v2_choix_exclusifs_parcourus_au_clavier(qapp, tmp_path, monkeypatch):
    """D7 : aucun QButtonGroup exclusif dans les pages (Tab n'entrait que sur le bouton coché) ; l'exclusivité est
    tenue par le code : thème (sous-menu commun) et projets du bloc-notes."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QButtonGroup
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    r = PR.PageReglages({"relais": "http://127.0.0.1:8565", "jeton": "x" * 20, "theme": "pale"}, Etat())
    acces = requetes.Acces(lambda: ("x", "y"), faire_=lambda *a: (503, {"erreur": "x"}, 0))
    n = PN.PageBlocNotes(Etat(), {}, acces=acces)
    try:
        for page in (r, n):
            assert not [g for g in page.findChildren(QButtonGroup) if g.exclusive()], "pas de groupe exclusif"
        vus = []
        r.theme_choisi.connect(vus.append)
        assert all(b.focusPolicy() == Qt.FocusPolicy.StrongFocus for b in r.boutons_theme.values())
        r.boutons_theme["vif"].click()
        assert vus == ["vif"] and not r.boutons_theme["pale"].isChecked() and r.boutons_theme["vif"].isChecked()
        n.rafraichir()
        assert all(b.focusPolicy() == Qt.FocusPolicy.StrongFocus for b in n.boutons.values())
        # J22 : Projets · Finalisés (sous-menu commun) et Corbeille à part : un seul onglet coché, jamais aucun
        assert n.b_onglet_corbeille.focusPolicy() == Qt.FocusPolicy.StrongFocus
        n.b_onglet_corbeille.click()
        coches = [k for k, b in n.onglets.boutons.items() if b.isChecked()]
        assert n.onglet == PN.ONGLET_CORBEILLE and coches == [] and n.b_onglet_corbeille.isChecked()
        n.b_onglet_corbeille.click()                        # 2e clic : reste choisi (exclusif, jamais rien de coché)
        assert n.onglet == PN.ONGLET_CORBEILLE and n.b_onglet_corbeille.isChecked()
        n.onglets.boutons[PN.FINALISES].click()
        assert n.onglet == PN.FINALISES and not n.b_onglet_corbeille.isChecked()
        assert [k for k, b in n.onglets.boutons.items() if b.isChecked()] == [PN.FINALISES]
        n.boutons[PN.TOUTES].click()
        n.boutons[PN.TOUTES].click()                        # 2e clic : le sous-onglet reste choisi
        assert [k for k, b in n.boutons.items() if b.isChecked()] == [PN.TOUTES]
    finally:
        acces.arreter()
        r.deleteLater()
        n.deleteLater()


def test_v2_vue_960_vif_legendes_entieres_et_noms_lisibles(qapp):
    """Vif à 960 px (vraie police vif des boutons) : aucune légende de carte coupée par « … » ; la colonne des noms du
    top 5 garde au moins 130 px (la colonne Processeur a la largeur de ses valeurs)."""
    import banc_v3
    theme.appliquer(qapp, "vif")
    try:
        e = Etat()
        e.recevoir("complet", banc_v3.Faux().etat())
        v = VE.VueEnsemble(e, None)
        v.resize(960, 520)
        v.show()
        e.recevoir("complet", banc_v3.Faux().etat())
        tourner(qapp, .5)
        legendes = {nom: c.widget.detail.text() for nom, c in v.cartes.items()}
        assert not [t for t in legendes.values() if t.endswith("…")], legendes
        g = v.gourmands
        col = g._colonnes()
        assert col["nom"][1] >= 130, col          # v1 : ≈ 102 px (colonne « Processeur » à la largeur du titre)
        for proc in [{"nom": "chromium-navigateur", "groupe": "service"}, {"nom": "mariadbd-serveur", "groupe": "site"},
                     {"nom": "python3-long-nom", "groupe": "claude"}]:
            aff, etiquette, _wt = g.nom_affiche(proc, col["nom"][1])
            assert len(aff.rstrip("…")) >= 8, (aff, etiquette, col)   # au moins 8 caractères du nom, étiquette entière
        v.hide()
        v.deleteLater()
    finally:
        theme.appliquer(qapp, "pale")
