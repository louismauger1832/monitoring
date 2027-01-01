"""J6 lot C2 (socle) : corrections du 1er passage du testeur (jalons/J17_testeur/rapport_passage1.md). Chaque test
échoue sur le code d'avant (archive/app3_avant_C2_J6_20261230/). Hors écran, sans réseau (faux client)."""
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QFontMetricsF, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from conftest import attendre
from app3 import page_processus as PP
from app3.ui import cartes, graphique, listes, theme

W = Path(__file__).resolve().parent.parent
SERVEUR = Path.home() / "Projet" / "tension_servs"
_GARDES = []


class FauxAcces:
    """Remplace requetes.Acces : note les chemins ; répond (code, d, None) par une fonction du chemin, ou rien."""

    def __init__(self, repondre=None):
        self.lus, self.envoyes, self.repondre = [], [], repondre
        self.octets = 0

    def lire(self, chemin, rappel, cle=None):
        self.lus.append(chemin)
        if self.repondre is not None:
            r = self.repondre(chemin)
            if r is not None:
                self.octets += len(json.dumps(r[1]))
                rappel(*r)
        return len(self.lus)

    def envoyer(self, chemin, corps, rappel, delai=15, cle=None):
        self.envoyes.append(chemin)
        return len(self.envoyes)

    def en_vol(self, cle):
        return False

    def arreter(self):
        pass


def fenetre(qapp, th="pale"):
    from app3.fenetre import Fenetre
    theme.appliquer(qapp, th)
    f = Fenetre({"relais": "127.0.0.1:9", "jeton": "x" * 20, "theme": th})
    f.resize(1366, 768)
    f.show()
    attendre(qapp, lambda: False, 0.2)
    return f


class Evenements(QObject):
    def __init__(self, w):
        super().__init__()
        self.vus = []
        w.installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() in (QEvent.Type.Show, QEvent.Type.Hide):
            self.vus.append("show" if e.type() == QEvent.Type.Show else "hide")
        return False


# ------------------------------------------------------------------ G4
@pytest.mark.parametrize("cle", ["batterie", "claude", "processus", "notes", "sites"])
def test_changement_anime_une_seule_lecture(qapp, cle):
    """G4 : la page qui devient courante reçoit UN showEvent et aucun hideEvent, animé ou non ; donc ses lectures
    partent une seule fois (sur l'ancien code : show, hide, show)."""
    f = fenetre(qapp)
    try:
        page = f.pages[cle]
        ev = Evenements(page)
        f.aller(cle, anime=True)
        assert attendre(qapp, lambda: not f.barre.horloge.en_cours(), 3)
        attendre(qapp, lambda: False, 0.1)
        assert ev.vus == ["show"], ev.vus
        assert page.isVisible() and not f.pile.voile.isVisible() and f.pile._photo is None
        f.aller("vue", anime=False)
        ev.vus = []
        f.aller(cle, anime=False)
        assert ev.vus == ["show"]
    finally:
        f.close()
        attendre(qapp, lambda: False, 0.1)


def test_changement_anime_meme_nombre_de_requetes(qapp):
    """G4, mesure comme s9_debit : 6 allers animés et 6 immédiats vers Claude = autant de /v3/claude."""
    f = fenetre(qapp)
    try:
        faux = FauxAcces()
        f.pages["claude"].acces = faux
        compte = {}
        for anime in (True, False):
            n = len(faux.lus)
            for _ in range(6):
                f.aller("reglages", anime=False)
                f.pages["claude"].t_demande = 0
                f.aller("claude", anime=anime)
                attendre(qapp, lambda: not f.barre.horloge.en_cours(), 3)
                attendre(qapp, lambda: False, 0.05)
            compte[anime] = sum(1 for c in faux.lus[n:] if c.startswith("/v3/claude"))
        assert compte[True] == compte[False] == 6, compte
    finally:
        f.close()
        attendre(qapp, lambda: False, 0.1)


# ------------------------------------------------------------------ G5
def _differentiel():
    sys.path.insert(0, str(SERVEUR))
    import monitoring_v4_processus as V4
    return V4


def proc(pid, cpu, debut=1000, nom=None):
    return {"pid": pid, "ppid": 1, "nom": nom or f"p{pid}", "user": "louis", "etat": "S", "cpu": cpu, "ram_mo": 10.0,
            "fils": 1, "debut": debut, "duree_s": 5, "unite": "x.service", "groupe": "service"}


def test_liste_differentielle_avec_le_vrai_differentiel_du_relais():
    """G5 : l'appli suit /v3/processus?base= (monitoring_v4_processus.Differentiel du relais en service) : après
    chaque relevé, sa liste vaut exactement la liste complète (nouveaux, partis, PID réutilisé, champs changés) ;
    duree_s recalculé ; un différentiel incohérent fait repartir d'une liste complète."""
    V4 = _differentiel()
    t = [2000.0]
    vrai = {"liste": [proc(1, 5.0), proc(2, 1.0), proc(3, 0.0)]}

    def produire():                       # comme le relais : duree_s = t − début (absent des « maj »)
        return {"t": t[0], "nb": len(vrai["liste"]), "cpu_total_pct": 10.0,
                "processus": [dict(p, duree_s=int(t[0] - p["debut"])) for p in vrai["liste"]]}
    diff = V4.Differentiel(produire)
    ld = PP.ListeDifferentielle()
    tailles = []

    def relever():
        chemin = ld.chemin()
        base = chemin.split("base=")[1] if "base=" in chemin else None
        r = json.loads(json.dumps(diff.reponse(base)))
        tailles.append(len(json.dumps(r)))
        liste = ld.appliquer(r)
        attendu = {p["pid"]: dict(p, duree_s=int(t[0] - p["debut"])) for p in vrai["liste"]}
        assert {p["pid"]: p for p in liste} == attendu
        return r
    assert relever()["differentiel"] is False
    t[0] += 2
    vrai["liste"][0]["cpu"] = 50.0                                     # maj
    assert relever()["differentiel"] is True and ld.chemin() == "/v3/processus?base=2002.0"
    t[0] += 2
    vrai["liste"] = [p for p in vrai["liste"] if p["pid"] != 2] + [proc(4, 3.0)]   # parti + nouveau
    assert relever()["differentiel"] is True
    t[0] += 2
    vrai["liste"][0] = proc(1, 0.0, debut=1105, nom="autre")             # PID réutilisé
    assert relever()["differentiel"] is True
    assert max(tailles[1:]) < tailles[0], "un différentiel est plus petit qu'une liste complète"
    # incohérent (nb faux) : refusé, liste oubliée, la demande suivante est complète
    assert ld.appliquer({"differentiel": True, "base": ld.t, "t": ld.t + 2, "nb": 99, "nouveaux": [], "maj": [],
                         "partis": []}) is None
    assert ld.chemin() == "/v3/processus"
    # base annoncée différente de la nôtre : refusé aussi
    ld.appliquer(produire())
    assert ld.appliquer({"differentiel": True, "base": 1.0, "t": 2.0, "nb": 3}) is None


def test_page_processus_demande_le_differentiel(qapp):
    """G5 dans la page : 1re demande complète, ensuite ?base= ; un différentiel refusé est relu en entier."""
    from app3.etat import Etat
    V4 = _differentiel()
    t = [100.0]
    liste = [proc(i, 30.0 - i) for i in range(1, 40)]

    def produire():
        return {"t": t[0], "nb": len(liste), "cpu_total_pct": 10.0, "processus": [dict(p) for p in liste]}
    diff = V4.Differentiel(produire)

    def repondre(chemin):
        if chemin.startswith("/v3/processus/"):
            return None
        if chemin.startswith("/v3/processus"):
            base = chemin.split("base=")[1] if "base=" in chemin else None
            return 200, json.loads(json.dumps(diff.reponse(base))), None
        return None
    faux = FauxAcces(repondre)
    theme.appliquer(qapp, "pale")
    p = PP.PageProcessus(Etat(), {}, acces=faux, horloge=lambda: t[0])
    p.resize(1300, 640)
    p.show()
    attendre(qapp, lambda: p.releve is not None, 2)
    for _ in range(5):
        t[0] += 2
        liste[3]["cpu"] += 1
        p.demander_liste()
    assert faux.lus[0] == "/v3/processus" and all("base=" in c for c in faux.lus[1:6]), faux.lus[:6]
    assert p.diff.nb_differentiels == 5 and len(p.lignes_visibles()) == 39
    assert p._proc[(4, 1000)]["cpu"] == liste[3]["cpu"]
    p.hide()
    _GARDES.append(p)


# ------------------------------------------------------------------ G6
def test_sortie_code_zero_apres_une_copie(tmp_path):
    """G6 : fenêtre fermée après la copie d'un secret (QMimeData), puis sortie de Python SANS app.exec() (comme
    pytest ou un script) : code 0 (l'ancien code sortait en erreur de segmentation, code 139)."""
    script = tmp_path / "s.py"
    script.write_text(f"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["MONITORING_DOSSIER"] = {str(tmp_path)!r}
os.environ["MONITORING_COFFRE_ESSAI"] = "memoire"
sys.dont_write_bytecode = True
sys.path.insert(0, {str(W)!r})
from PySide6.QtWidgets import QApplication
app = QApplication([])
from app3.fenetre import Fenetre
from app3.page_systeme import presse_papiers
f = Fenetre({{"relais": "127.0.0.1:9", "jeton": "x" * 20, "theme": "pale"}})
f.show()
app.processEvents()
presse_papiers().copier("SECRET_FACTICE_G6")
from PySide6.QtCore import QMimeData
m = QMimeData(); m.setText("texte copié par Louis"); app.clipboard().setMimeData(m)
f.close()
app.processEvents()
print("texte", app.clipboard().text(), flush=True)
""", encoding="utf-8")
    r = subprocess.run([str(W / "venv" / "bin" / "python"), "-B", str(script)], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, (r.returncode, r.stderr[-500:])
    assert "texte texte copié par Louis" in r.stdout, "ce que Louis a copié reste"


# ------------------------------------------------------------------ D2
def test_valeurs_nulles_dans_un_graphique(qapp):
    """D2 : heures nulles ou illisibles écartées, valeurs illisibles = trous ; jamais d'exception."""
    pts = [(None, 1), (10, 2), ("x", 3), (20, None), (30, "?"), (40, float("nan")), (50, 5), (None, None), "ab", 7]
    s = graphique.Serie("cpu", pts)
    assert s.ts == [10.0, 20.0, 30.0, 40.0, 50.0] and s.vs == [2.0, None, None, None, 5.0]
    s2 = graphique.Serie("bat", [(None, 1), (10, 2), (20, 3)], etats=["a", "b", "c"])
    assert s2.etats == ["b", "c"], "les états restent alignés sur les points gardés"
    g = graphique.Graphique()
    g.resize(400, 200)
    g.definir([s, graphique.Serie("vide", [(None, None)])], maintenant=60, debut=0)
    g.show()
    qapp.processEvents()
    g.grab()
    _GARDES.append(g)


# ------------------------------------------------------------------ D5
def _lum(h):
    h = h.lstrip("#")
    r, gg, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = (lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * f(r) + 0.7152 * f(gg) + 0.0722 * f(b)


def contraste(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_contrastes_pale():
    """D5 : en pâle, texte essentiel ≥ 4,5:1 (bouton coché, en-tête trié, primaire) et grisé ≥ 3:1, mesurés sur le
    fond des cartes, le fond de la page et le fond d'un bouton coché."""
    c = theme.COULEURS["pale"]
    fond = c["fond"]
    carte = "#fbfcfd"                     # blanc 62 % sur le fond
    coche = "#eaeffb"                     # accent 14 % sur une carte
    for jeton in ("accent_txt", "primaire"):
        for f in (fond, carte, coche):
            assert contraste(c[jeton], f) >= 4.5, (jeton, f, contraste(c[jeton], f))
    for f in (fond, carte, coche):
        assert contraste(c["eteint_txt"], f) >= 3.0, (f, contraste(c["eteint_txt"], f))
    assert contraste("#ffffff", c["primaire"]) >= 4.5 and contraste("#ffffff", c["primaire_survol"]) >= 4.5
    src = (W / "app3" / "ui" / "listes.py").read_text(encoding="utf-8")
    assert 'theme.c("accent_txt") if actif' in src and 'jeton = "eteint_txt" if gris' in src


def test_bouton_coche_ecrit_en_accent_txt(qapp):
    theme.appliquer(qapp, "pale")
    qss = qapp.styleSheet()
    bloc = qss.split("QPushButton:checked", 1)[1].split("}", 1)[0]
    q = theme.c("accent_txt")
    assert f"rgba({q.red()},{q.green()},{q.blue()}" in bloc.replace(" ", ""), bloc


# ------------------------------------------------------------------ D7
def test_echap_annule_la_confirmation_d_arret(qapp):
    """D7 : Échap (remonté jusqu'à la fenêtre) annule « Confirmer l'arrêt » de la page Processus."""
    f = fenetre(qapp)
    try:
        f.aller("processus", anime=False)
        pp = f.pages["processus"]
        cle = (10, 1000)
        pp._proc[cle] = proc(10, 50.0)
        pp.ordre.cles.append(cle)
        pp.selection = cle
        pp.fiche_donnees = {"arretable": True}
        pp._montrer_fiche()
        pp.clic_arreter()
        assert pp.arret is not None and pp.fiche.b_confirmer.isVisible()
        QApplication.sendEvent(pp.fiche.b_arreter, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                                                              Qt.KeyboardModifier.NoModifier))
        assert pp.arret is None and not pp.fiche.b_confirmer.isVisible() and pp.fiche.b_arreter.texte == "Arrêter"
        assert f.courant == "processus"
    finally:
        f.close()


def test_tab_parcourt_tous_les_choix_d_un_sous_menu(qapp):
    """D7 : Tab passe par chaque bouton d'un sous-menu (pas seulement le coché) ; Espace choisit."""
    from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget
    w = QWidget()
    lay = QVBoxLayout(w)
    avant = QLineEdit()
    s = cartes.SousOnglets((("a", "Un"), ("b", "Deux"), ("c", "Trois")))
    apres = QLineEdit()
    for x in (avant, s, apres):
        lay.addWidget(x)
    w.show()
    w.activateWindow()
    avant.setFocus()
    qapp.processEvents()
    vus = []
    for _ in range(5):
        w.focusNextChild()
        qapp.processEvents()
        vus.append(QApplication.focusWidget())
    assert [v for v in vus[:3]] == [s.boutons["a"], s.boutons["b"], s.boutons["c"]], vus
    s.boutons["c"].click()
    assert s.courant == "c" and [b.isChecked() for b in s.boutons.values()] == [False, False, True]
    s.boutons["c"].click()                       # recliquer le choix courant ne le décoche pas
    assert s.boutons["c"].isChecked()
    _GARDES.append(w)


# ------------------------------------------------------------------ D8
def test_survol_remis_a_zero_quand_la_liste_est_cachee(qapp):
    t = listes.Tableau([listes.Colonne("nom", "Nom")])
    t.resize(300, 200)
    t.definir([{"cle": 1, "cellules": {"nom": "a"}}, {"cle": 2, "cellules": {"nom": "b"}}])
    t.show()
    y = t.y_de(0) + 5
    QApplication.sendEvent(t, QMouseEvent(QEvent.Type.MouseMove, QPointF(20, y), QPointF(20, y),
                                          Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                          Qt.KeyboardModifier.NoModifier))
    t.souris_dessus = True
    assert t.survol == 0
    t.hide()                                     # changement d'onglet, sans Leave
    assert t.survol == -1 and not t.souris_dessus
    _GARDES.append(t)


# ------------------------------------------------------------------ D9
def test_transition_au_repos_en_300_ms(qapp):
    """D9 : du clic au repos, 300 ms au plus (médiane de 5 changements vers des pages lourdes)."""
    f = fenetre(qapp)
    try:
        durees = []
        for cle in ("processus", "batterie", "processus", "vue", "processus"):
            attendre(qapp, lambda: False, 0.3)
            t0 = time.monotonic()
            f.aller(cle if f.courant != cle else "reglages", anime=True)
            assert attendre(qapp, lambda: not f.barre.horloge.en_cours(), 3)
            durees.append((time.monotonic() - t0) * 1000)
        assert statistics.median(durees) <= 300, durees
    finally:
        f.close()


# ------------------------------------------------------------------ D10
def test_curseur_vif_ne_repeint_que_lui(qapp):
    """D10 : le clignotement du curseur ▍ ne repeint que le rectangle du curseur, sans la fenêtre dessous ni la
    page (en-tête opaque au repos)."""
    f = fenetre(qapp, "vif")
    try:
        f.aller("reglages", anime=False)
        attendre(qapp, lambda: False, 0.3)

        class Peintures(QObject):
            n = {}

            def eventFilter(self, o, e):
                if e.type() == QEvent.Type.Paint:
                    Peintures.n[type(o).__name__] = Peintures.n.get(type(o).__name__, 0) + 1
                return False
        pe = Peintures()
        qapp.installEventFilter(pe)
        for _ in range(4):
            f.entete._clignoter()
            qapp.processEvents()
        qapp.removeEventFilter(pe)
        assert Peintures.n.get("Curseur", 0) >= 4 and not Peintures.n.get("Entete") and not Peintures.n.get("Fenetre"), \
            Peintures.n
    finally:
        f.close()
        theme.appliquer(qapp, "pale")


# ------------------------------------------------------------------ police des boutons au changement de thème
def test_boutons_prennent_la_police_du_nouveau_theme(qapp):
    """Signalé par C1 (J6) : après un changement de thème dans une Fenetre vivante, chaque ui.cartes.Bouton prend la
    famille de police du nouveau thème (avant : crochets du vif, mais Plus Jakarta Sans gardée)."""
    f = fenetre(qapp, "pale")
    try:
        for th in ("vif", "pale", "vif"):
            f.choisir_theme(th)
            attendre(qapp, lambda: False, 0.1)
            attendue = theme.police("texte", theme.m("bouton_px"), 500).family()
            familles = {b.font().family() for b in f.findChildren(cartes.Bouton)}
            assert familles == {attendue}, (th, familles)
    finally:
        f.close()
        theme.appliquer(qapp, "pale")


# ------------------------------------------------------------------ D11 (pics de l'historique)
def test_pic_sans_valeur_n_ecrit_pas_max_tiret():
    """D11 : un pic sans cpu_max (ou sans durée, ou sans part) n'écrit pas « max — % » ni un morceau vide."""
    assert PP.detail_pic({"cpu_max": 97.0, "duree_s": 42, "coupables": [{"nom": "chromium", "part_pct": 71}]}) == \
        "max 97,0 % · 42 s · chromium 71 %"
    d = PP.detail_pic({"cpu_max": None, "duree_s": 42, "coupables": [{"nom": "chromium"}]})
    assert d == "42 s · chromium" and "—" not in d
    assert PP.detail_pic({"coupables": []}) == "—"
    assert PP.detail_pic({"cpu_max": "?", "duree_s": None}) == "—"


# ------------------------------------------------------------------ première ouverture d'une vue (ombres)
def test_premiere_ouverture_sans_calcul_des_ombres(qapp, monkeypatch):
    """J6 (signalé par C3) : les ombres des vues cachées sont composées d'avance ; la première ouverture de
    Tailscale et de Système ne les calcule plus (0 composition), prend 100 ms au plus, et l'image des ombres est la
    même que celle calculée à l'ouverture (même disposition)."""
    from app3.ui.cartes import Grille
    f = fenetre(qapp, "pale")
    try:
        attendre(qapp, lambda: not getattr(f, "_ombres_file", None), 5)
        attendre(qapp, lambda: False, 0.2)
        appels = []
        orig = Grille._composer
        monkeypatch.setattr(Grille, "_composer", lambda self, g: appels.append(1) or orig(self, g))
        for cle in ("tailscale", "systeme"):
            t0 = time.perf_counter()
            f.aller(cle, anime=False)
            f.repaint()
            qapp.processEvents()
            dt = (time.perf_counter() - t0) * 1000
            assert dt <= 100, (cle, dt)
            assert appels == [], f"{cle} : les ombres ont été composées à l'ouverture"
            for g in f.pages[cle].findChildren(Grille):
                if g.isVisible() and g._compo is not None:
                    _cle, geos = g._cle()
                    assert g._compo[0] == _cle
                    assert g._compo[1].toImage() == orig(g, geos).toImage(), "même rendu"
    finally:
        f.close()


# ------------------------------------------------------------------ fermeture propre
def test_fermer_une_fenetre_pendant_le_flux_sans_exception(qapp, tmp_path, capfd):
    """Relecteur C3 (J6) : fermer puis détruire une Fenetre pendant que le flux tourne (et que les ombres des vues
    cachées se préparent) ne laisse aucun rappel vers l'objet détruit : aucune exception, aucun « Internal C++
    object already deleted ». Banc V sur le port 8560 (plage du lot C2), jeton de TEST."""
    from banc_v import BancV
    from app3.fenetre import Fenetre
    vues = []
    ancien = sys.excepthook
    sys.excepthook = lambda t, v, tb: vues.append(f"{t.__name__}: {v}")
    banc = BancV(tmp_path / "banc", port=8560, duree_vivant=120)
    try:
        banc.lancer()
        for attente in (0.0, 0.05, 1.0, 3.0):
            f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": "pale"})
            f.resize(1366, 768)
            f.show()
            f.demarrer_connexion()
            attendre(qapp, lambda: False, attente)
            f.close()
            f.deleteLater()
            attendre(qapp, lambda: False, 1.0)
    finally:
        sys.excepthook = ancien
        banc.arreter()
    err = capfd.readouterr().err
    assert not vues, vues
    assert "already deleted" not in err and "Traceback" not in err, err[-800:]


def test_duree_ne_derive_pas_sur_des_intervalles_non_entiers():
    """G5 (verdict v2) : 3 000 relevés différentiels à intervalles non entiers (0,7 à 2,3 s) : duree_s reste égal à
    t − début (avant : arrondi cumulé, jusqu'à 27 s d'écart)."""
    import random
    V4 = _differentiel()
    r = random.Random(7)
    t = [5000.0]
    vivants = {pid: proc(pid, 1.0, debut=4900 + pid) for pid in range(1, 40)}

    def produire():
        return {"t": t[0], "nb": len(vivants), "cpu_total_pct": 1.0,
                "processus": [dict(p, duree_s=int(t[0] - p["debut"])) for p in vivants.values()]}
    diff = V4.Differentiel(produire)
    ld = PP.ListeDifferentielle()
    pire = 0
    for _ in range(3000):
        t[0] += r.choice([0.7, 1.9, 2.1, 2.0, 2.3])
        ch = ld.chemin()
        liste = ld.appliquer(json.loads(json.dumps(diff.reponse(ch.split("base=")[1] if "base=" in ch else None))))
        for p in liste:
            pire = max(pire, abs(p["duree_s"] - int(t[0] - p["debut"])))
    assert ld.nb_differentiels > 2900 and pire <= 1, pire


@pytest.mark.parametrize("th", ["vif", "pale"])
def test_legendes_des_cartes_entieres_a_960(qapp, th):
    """Verdict v2 : à 960 px, aucune légende des cartes de la Vue n'est coupée (« En décha… ») ; en vif la jauge
    à segments n'est qu'à côté du chiffre, la légende prend toute la largeur ; en pâle l'anneau reste à côté du
    chiffre et de la légende. Changement de thème dans la même fenêtre compris."""
    from app3.fenetre import Fenetre
    from test_lot_v import etat_base
    autre = "pale" if th == "vif" else "vif"
    theme.appliquer(qapp, autre)
    f = Fenetre({"relais": "127.0.0.1:9", "jeton": "x" * 20, "theme": autre})
    try:
        f.resize(960, 600)
        f.show()
        f.etat.connexion_changee("en_ligne", {})
        f.etat.recevoir("complet", etat_base())
        attendre(qapp, lambda: False, 0.3)
        f.choisir_theme(th)
        attendre(qapp, lambda: False, 0.3)
        v = f.pages["vue"]
        # « Machine entière (batterie) » et « Utilisation réelle de la machine » sont plus longs que leur carte en
        # vif à 960 (textes de vue_ensemble.py, lot C3) : seule la place donnée par le socle est vérifiée ici.
        d = v.cartes["batterie"].widget.detail
        texte = getattr(d, "_texte_plein", None) or d.text()
        assert QFontMetricsF(d.font()).horizontalAdvance(texte) <= d.width(), (th, texte, d.width())
        carte_w = v.cartes["batterie"].widget.width()
        if th == "vif":
            assert d.width() >= carte_w - 2 * theme.m("carte_pad_c") - 2, "légende sur toute la largeur de la carte"
        carte = v.cartes["batterie"].widget
        j = v.jauge.mapTo(carte, QPoint(0, 0))
        assert j.x() + v.jauge.width() <= carte.width() - 4, "la jauge reste dans sa carte"
    finally:
        f.close()
        theme.appliquer(qapp, "pale")


def test_aide_processus_coupee_par_points_et_infobulle(qapp):
    """Verdict v2 : l'aide en bas de la liste Processus est coupée par « … » quand elle ne tient pas (jamais rognée
    au milieu d'un mot), son texte complet est en infobulle."""
    from app3.etat import Etat
    theme.appliquer(qapp, "vif")
    p = PP.PageProcessus(Etat(), {}, acces=FauxAcces())
    p.resize(904, 600)
    p.show()
    attendre(qapp, lambda: False, 0.2)
    a = p.aide
    assert isinstance(a, cartes.TexteLeger) and a.toolTip() == a.text()
    assert a.width() < a.fm.horizontalAdvance(a.text()), "assez étroit pour devoir couper"
    img = a.grab()
    assert a.fm.elidedText(a.text(), Qt.TextElideMode.ElideRight, a.width()).endswith("…")
    assert not img.isNull()
    p.hide()
    _GARDES.append(p)
    theme.appliquer(qapp, "pale")
