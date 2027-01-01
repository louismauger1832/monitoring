"""Fenêtre (fenetre.py) sans réseau : 10 onglets dans le cadre du lot B, clavier, animation, bandeau flottant, état de
connexion sans déplacer les onglets, chiffres grisés hors ligne, thème coché visible, jeton jamais affiché."""
import copy
import threading

import pytest

from PySide6.QtCore import QPoint, QThread, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit, QWidget

from conftest import attendre

from app3 import reglages
from app3.fenetre import Fenetre
from app3.onglets import CLES, ONGLETS
from app3.ui import theme

JETON = "JETON-DE-TEST-qui-ne-doit-jamais-s-afficher"
ETAT = {"v": 3, "t": 1.0, "cpu": {"pct": 23.4, "par_fil": [20.1, 25.0, 22.3, 26.2], "charge": [0.5, 0.4, 0.3],
                                  "temp_c": 48.0},
        "ram": {"utilise_mo": 1869, "total_mo": 7299, "swap_mo": 0, "swap_total_mo": 11632},
        "batterie": {"pct": 87, "etat": "decharge", "secteur": False, "energie_wh": 46.9, "pleine_wh": 53.3,
                     "puissance_w": 2.7, "autonomie_min": 440, "sante_pct": 95, "cycles": 67},
        "conso_w": {"cpu_rapl": 3.15, "batterie": 2.7}, "relais": {"frais": True}}


def fenetre(qapp):
    f = Fenetre({"relais": "http://127.0.0.1:9", "jeton": JETON, "theme": "pale"})
    f.resize(1366, 768)
    f.show()
    qapp.processEvents()
    return f


def textes(w):
    for x in w.findChildren(QWidget):
        for t in (x.toolTip(), x.windowTitle()):
            yield t
        if isinstance(x, (QLabel, QAbstractButton)):
            yield x.text()
        if isinstance(x, QLineEdit):
            yield x.text()
            yield x.placeholderText()


def test_dix_onglets_branches(qapp):
    f = fenetre(qapp)
    try:
        assert len(ONGLETS) == 10 and len(f.pages) == 10 and len(f.pile.pages) == 10
        assert [o.titre for o in ONGLETS] == ["Vue d'ensemble", "Processus", "Batterie", "Sites", "Tailscale",
                                              "Terminal", "Claude", "Bloc-notes", "Système", "Réglages"]
        from PySide6.QtWidgets import QStackedWidget
        assert not [w for w in f.findChildren(QStackedWidget) if w is not f.entete.droites], "une seule pile"
        for cle in CLES:
            f.aller(cle)
            assert f.courant == cle and f.barre.actif() == cle and f.pile.courante == cle
            assert f.pile.pages[cle] is f.pages[cle] and f.entete.titre == f.barre.titre(cle)
    finally:
        f.close()


def test_clavier_1_a_9_et_champs_de_saisie(qapp):
    f = fenetre(qapp)
    try:
        f.activateWindow()
        for o in ONGLETS[:9]:
            QTest.keyClick(f, getattr(Qt, f"Key_{o.raccourci}"))
            assert f.courant == o.cle
        f.aller("reglages")
        champ = f.pages["reglages"].adresse
        champ.setFocus()
        champ.setText("")
        QTest.keyClick(champ, Qt.Key_3)
        assert f.courant == "reglages" and champ.text() == "3", "un chiffre tapé dans un champ reste au champ"
        QTest.keyClick(champ, Qt.Key_2, Qt.ControlModifier)
        attendre(qapp, lambda: f.courant == "processus", 1)
        assert f.courant == "processus", "Ctrl+2 marche même depuis un champ"
    finally:
        f.close()


def test_donnees_passent_par_le_fil_de_l_interface(qapp):
    f = fenetre(qapp)
    fils = []
    f.etat.change.connect(lambda _c: fils.append(QThread.currentThread() is qapp.thread()))
    try:
        t = threading.Thread(target=lambda: f.pont.message.emit("complet", copy.deepcopy(ETAT)))
        t.start()
        t.join(5)
        assert attendre(qapp, lambda: fils, 3)
        assert fils == [True]
        carte = f.pages["vue"].cartes["cpu"]
        assert carte.texte() == "23,4 %"
        assert f.pages["vue"].cartes["batterie"].texte() == "87 %"
        assert f.pages["vue"].cartes["batterie"].details()[0] == "Autonomie ≈ 7 h 20"
        assert f.pages["vue"].cartes["conso"].texte() == "2,7 W"
        assert f.pages["vue"].cartes["ram"].texte() == "26 %"
        f.pont.message.emit("diff", {"cpu": {"pct": 99.0}})
        assert attendre(qapp, lambda: carte.texte() == "99,0 %", 3)
    finally:
        f.close()


def test_page_cachee_ne_se_redessine_pas_puis_rattrape(qapp):
    f = fenetre(qapp)
    try:
        f.pont.message.emit("complet", copy.deepcopy(ETAT))
        vue = f.pages["vue"]
        assert attendre(qapp, lambda: vue.cartes["cpu"].texte() == "23,4 %", 3)
        f.aller("processus")
        n = vue.nb_rafraichissements
        for i in range(20):
            f.pont.message.emit("diff", {"cpu": {"pct": float(i)}})
        attendre(qapp, lambda: False, 0.3)
        assert vue.nb_rafraichissements == n, "page cachée : aucun dessin"
        f.aller("vue")
        qapp.processEvents()
        assert vue.cartes["cpu"].texte() == "19,0 %", "rattrape la dernière valeur en redevenant visible"
    finally:
        f.close()


def test_bandeau_flotte_sans_rien_pousser(qapp):
    f = fenetre(qapp)
    try:
        f.pont.message.emit("complet", copy.deepcopy(ETAT))
        f.pont.connexion.emit("en_ligne", {})
        attendre(qapp, lambda: f.etat.connexion == "en_ligne", 2)
        assert not f.bandeau.isVisible()
        avant = f.pile.geometry(), f.pages["vue"].cartes["cpu"].widget.geometry()
        f.pont.connexion.emit("hors_ligne", {"genre": "hors_ligne", "message": "Relais injoignable.",
                                             "prochain_essai_s": 8})
        assert attendre(qapp, lambda: f.bandeau.isVisible(), 2)
        assert (f.pile.geometry(), f.pages["vue"].cartes["cpu"].widget.geometry()) == avant
        t = f.bandeau.texte.text()
        assert t.startswith("Hors ligne · dernières données à ") and "Nouvel essai à " in t
        assert f.pages["vue"].cartes["cpu"].texte() == "23,4 %", "les dernières valeurs restent affichées"
        assert f.bandeau.geometry().bottom() <= f.height() and f.bandeau.bouton.isVisible()
        for largeur in (1366, 1440, 960):                        # texte entier visible, même sur 2 lignes
            f.resize(largeur, 768)
            qapp.processEvents()
            t = f.bandeau.texte
            assert t.height() >= t.heightForWidth(t.width()), f"texte du bandeau coupé à {largeur} px"
            assert f.bandeau.bouton.geometry().bottom() <= f.bandeau.height()
        f.resize(1366, 768)
        qapp.processEvents()
        f.pont.connexion.emit("en_ligne", {})
        assert attendre(qapp, lambda: not f.bandeau.isVisible(), 2)
    finally:
        f.close()


def test_jeton_jamais_affiche(qapp):
    f = fenetre(qapp)
    try:
        for cle in CLES:
            f.aller(cle)
            qapp.processEvents()
            assert not any(JETON in (t or "") for t in textes(f))
        assert "jeton enregistré" in f.pages["reglages"].resume.text()
    finally:
        f.close()


def test_reglages_gardent_le_reste_du_config_2_0(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    (tmp_path / "config.json").write_text(json.dumps({"relais": "http://1.2.3.4:8095", "jeton": "abc",
                                                      "theme": "sombre", "palette": "nuit"}), encoding="utf-8")
    c = reglages.lire()
    assert c == {"relais": "http://1.2.3.4:8095", "jeton": "abc", "theme": "pale"}
    reglages.ecrire(v3_theme="vif")
    d = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert d == {"relais": "http://1.2.3.4:8095", "jeton": "abc", "theme": "sombre", "palette": "nuit",
                 "v3_theme": "vif"}
    assert reglages.lire()["theme"] == "vif"


def test_jeton_repris_du_coffre_2_0(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    b = {"relais": "x", "jeton": "", "coffre_libelles": json.dumps([{"id": "c1", "libelle": "Code admin devis"},
                                                                     {"id": "c2", "libelle": "Jeton du relais"}])}

    class FauxKeyring:
        @staticmethod
        def get_password(service, nom):
            return {"c2": " du-coffre "}.get(nom) if service == "Monitoring-coffre" else None
    assert reglages._jeton_du_coffre(b, FauxKeyring) == "du-coffre"
    assert reglages._jeton_du_coffre({}, FauxKeyring) == ""


def test_mesures_figees_signalees(qapp):
    """Relais joignable mais relevé arrêté (relais.frais faux) : jamais un chiffre vieux sans le dire."""
    f = fenetre(qapp)
    try:
        f.pont.message.emit("complet", dict(copy.deepcopy(ETAT), t=1798106882.0, relais={"frais": True}))
        f.pont.connexion.emit("en_ligne", {})
        assert attendre(qapp, lambda: f.etat.connexion == "en_ligne", 2)
        assert not f.bandeau.isVisible()
        f.pont.message.emit("diff", {"relais": {"frais": False}})
        assert attendre(qapp, lambda: f.bandeau.isVisible(), 2)
        assert f.bandeau.texte.text().startswith("Mesures du serveur figées depuis ")
        assert not f.bandeau.bouton.isVisible()
        f.pont.message.emit("diff", {"relais": {"frais": True}})
        assert attendre(qapp, lambda: not f.bandeau.isVisible(), 2)
    finally:
        f.close()


# ------------------------------------------------------------------ corrections du relecteur (J2, verdict v1)
def xs_onglets(barre, recalcul=True):
    if recalcul:
        barre._geo = None                         # recalcul forcé : la place ne dépend pas du texte d'état
    return [r.x() for r in barre._geometrie()["items"]]


def test_onglets_immobiles_quand_la_connexion_change(qapp):
    """Point 1 / 9 : en ligne, connexion, hors ligne, mesures figées : aucun onglet ne bouge (≤ 0,5 px)."""
    f = fenetre(qapp)
    try:
        for largeur in (1366, 1440):
            f.resize(largeur, 768)
            qapp.processEvents()
            f.pont.message.emit("complet", copy.deepcopy(ETAT))
            f.pont.connexion.emit("en_ligne", {})
            assert attendre(qapp, lambda: f.barre.etat_texte == "Serveur en ligne", 2)
            ref = xs_onglets(f.barre)
            for geste, attendu in (
                    (lambda: f.pont.connexion.emit("hors_ligne", {"message": "x", "prochain_essai_s": 4}), "Hors ligne"),
                    (lambda: f.pont.connexion.emit("connexion", {}), "Connexion…"),
                    (lambda: (f.pont.connexion.emit("en_ligne", {}),
                              f.pont.message.emit("diff", {"relais": {"frais": False}})), "Mesures figées"),
                    (lambda: f.pont.message.emit("diff", {"relais": {"frais": True}}), "Serveur en ligne")):
                geste()
                assert attendre(qapp, lambda: f.barre.etat_texte == attendu, 2), (attendu, f.barre.etat_texte)
                for recalcul in (False, True):
                    ecart = max(abs(a - b) for a, b in zip(ref, xs_onglets(f.barre, recalcul)))
                    assert ecart <= 0.5, f"{largeur} px, « {attendu} » : onglets déplacés de {ecart} px"
    finally:
        f.close()


def premiere_ligne_non_vide(img, x0, x1, y0, y1, x_fond, seuil=6):
    """Première ligne où un pixel de [x0, x1) s'écarte du fond de la même ligne (pris en x_fond, hors des cartes :
    le fond pâle est un dégradé)."""
    for y in range(y0, y1):
        fond = img.pixelColor(x_fond, y)
        for x in range(x0, x1, 3):
            c = img.pixelColor(x, y)
            if max(abs(c.red() - fond.red()), abs(c.green() - fond.green()), abs(c.blue() - fond.blue())) > seuil:
                return y
    return None


@pytest.mark.parametrize("nom", ["vif", "pale"])
def test_clic_onglet_titre_retape_et_contenu_decale(qapp, nom):
    """Point 7 : dans la VRAIE Fenetre, un clic sur un onglet retape le titre (néo-terminal) et le contenu part
    6 px plus bas à t = 30 ms (fondu qui remonte), puis reprend sa place."""
    theme.appliquer(qapp, nom)
    f = fenetre(qapp)
    try:
        f.resize(1366, 768)
        qapp.processEvents()
        i = f.barre.cles().index("processus")
        centre = f.barre._geometrie()["items"][i].center()
        QTest.mouseClick(f.barre, Qt.LeftButton, Qt.NoModifier, QPoint(int(centre.x()), int(centre.y())))
        assert f.courant == "processus" and f.barre.actif() == "processus"
        f.barre.horloge.arreter()
        f.barre.horloge.poser(30)
        assert f.pile._photo is not None and abs(f.pile.decalage() - 6) < 1e-9
        # J6 (G4) : la page reste montrée (un seul showEvent) ; pendant le fondu, le voile posé au-dessus peint sa photo
        assert f.pages["processus"].isVisible() and f.pile.voile.isVisible()
        if nom == "vif":
            vu = f.entete.texte_visible()
            assert 0 < len(vu) < len("Vue d'ensemble") and "Vue d'ensemble".startswith(vu), vu
            f.barre.horloge.poser(theme.ANIM["effacer"] + theme.ANIM["taper"] / 2)
            vu = f.entete.texte_visible()
            assert 0 < len(vu) < len("Processus") and "Processus".startswith(vu), vu
            f.barre.horloge.poser(30)
        else:
            assert f.entete.texte_visible() == "Processus"
        g = f.pile.geometry()
        img30 = f.grab().toImage()
        f.barre.horloge.poser(1e9)
        qapp.processEvents()
        img_fin = f.grab().toImage()
        x0, x1 = g.left() + 40, g.left() + 400
        y30 = premiere_ligne_non_vide(img30, x0, x1, g.top(), g.top() + 120, g.left() + 2)
        yfin = premiere_ligne_non_vide(img_fin, x0, x1, g.top(), g.top() + 120, g.left() + 2)
        assert y30 is not None and yfin is not None and y30 - yfin == 6, (y30, yfin)
        assert f.entete.texte_visible() == "Processus" and f.pile._photo is None
        assert f.pages["processus"].isVisible()
    finally:
        f.close()
        theme.appliquer(qapp, "pale")


@pytest.mark.parametrize("nom", ["pale", "vif"])
def test_theme_coche_visible(qapp, nom):
    """Point 3 : dans les Réglages, le thème actif (QPushButton:checked) a bord et texte en accent ; l'autre non."""
    theme.appliquer(qapp, nom)
    f = Fenetre({"relais": "http://127.0.0.1:9", "jeton": JETON, "theme": nom})
    f.resize(1366, 768)
    f.show()
    try:
        f.aller("reglages", anime=False)
        qapp.processEvents()
        accent = theme.c("accent")

        def pixels_accent(b):
            img = b.grab().toImage()
            n = 0
            for y in range(img.height()):
                for x in range(img.width()):
                    c = img.pixelColor(x, y)
                    if abs(c.red() - accent.red()) + abs(c.green() - accent.green()) + abs(c.blue() - accent.blue()) < 40:
                        n += 1
            return n
        actif = f.pages["reglages"].boutons_theme[nom]
        autre = f.pages["reglages"].boutons_theme["vif" if nom == "pale" else "pale"]
        assert actif.isChecked() and not autre.isChecked()
        assert pixels_accent(actif) > 60 and pixels_accent(autre) == 0, (pixels_accent(actif), pixels_accent(autre))
    finally:
        f.close()
        theme.appliquer(qapp, "pale")


def test_chiffres_grises_hors_ligne(qapp):
    """Point 11 : hors ligne (et pendant la reconnexion), les derniers chiffres restent affichés mais grisés."""
    f = fenetre(qapp)
    try:
        f.pont.message.emit("complet", copy.deepcopy(ETAT))
        f.pont.connexion.emit("en_ligne", {})
        chiffre = f.pages["vue"].cartes["cpu"].widget.chiffre
        assert attendre(qapp, lambda: f.pages["vue"].cartes["cpu"].texte() == "23,4 %", 2)
        assert chiffre.ton is None
        f.pont.connexion.emit("hors_ligne", {"message": "x", "prochain_essai_s": 4})
        assert attendre(qapp, lambda: chiffre.ton == "eteint", 2)
        assert f.pages["vue"].cartes["cpu"].texte() == "23,4 %" and chiffre.valeur == "23,4"
        f.pont.connexion.emit("connexion", {})
        attendre(qapp, lambda: False, 0.2)
        assert chiffre.ton == "eteint", "pas de clignotement gris / normal pendant les essais"
        f.pont.message.emit("diff", {"cpu": {"pct": 50.0}})
        f.pont.connexion.emit("en_ligne", {})
        assert attendre(qapp, lambda: chiffre.ton is None and chiffre.valeur == "50,0", 2)
    finally:
        f.close()


def test_theme_apres_fermeture_de_la_fenetre(qapp):
    """Point 5 (non reproduit) : changer de thème après close() / destruction de la fenêtre ou d'un parent ne
    plante pas (theme.coller se détache avec son widget)."""
    import gc
    from PySide6.QtCore import QCoreApplication, QEvent
    from app3.ui import cartes
    f = fenetre(qapp)
    f.setAttribute(Qt.WA_DeleteOnClose)
    f.close()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    theme.appliquer(qapp, "vif")
    g = fenetre(qapp)
    g.close()
    theme.appliquer(qapp, "pale")
    g.show()
    qapp.processEvents()
    g.close()
    parent = QWidget()
    garde = (cartes.Texte("x", parent=parent), cartes.Bouton("y", parent=parent))
    parent.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    for _ in range(20):
        cartes.Etiquette("t")
        cartes.Carte("c")
    gc.collect()
    theme.appliquer(qapp, "vif")
    theme.appliquer(qapp, "pale")
    assert len(garde) == 2
