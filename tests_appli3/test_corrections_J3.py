"""Corrections du verdict J3 v1 (correcteur, 24/12/2026) qui ne sont pas déjà couvertes par test_processus.py
(P1-P3, P6) et test_lot_v.py (V1-V4, V6) : légendes, « … » dans toutes les colonnes, pluriels, sous-menu unique,
durée de confirmation unique, marge gauche des graphiques, en-tête entier pendant le fondu, fond pâle tramé, états
de la barre, sous-titres. Hors écran, sans réseau."""
import pathlib
import re

from PySide6.QtGui import QFontMetricsF, QImage, QPainter, QPixmap
from PySide6.QtCore import Qt

from conftest import attendre
from app3 import page_batterie as pb
from app3 import page_processus as PP
from app3 import pages, vue_ensemble as ve
from app3.etat import Etat
from app3.onglets import ONGLETS
from app3.ui import barre, cadre, cartes, listes, theme
from app3.ui.graphique import Graphique

APP3 = pathlib.Path(PP.__file__).parent
_GARDES = []


def sources():
    return {f.name: f.read_text(encoding="utf-8") for f in list(APP3.glob("*.py")) + list((APP3 / "ui").glob("*.py"))}


# ------------------------------------------------------------------ P4, P7, V5, V8
def test_legende_historique_et_watts(qapp):
    theme.appliquer(qapp, "pale")
    p = PP.PageProcessus(Etat(), {}, acces=FauxAcces())
    assert p.carte_cpu.legende == [("processeur", "accent"), ("maximum de la minute", "accent2")]
    a = pb.Apercu(Etat(), None)
    assert a.legende_w.items == [("Machine (batterie)", "accent2"), ("Processeur (RAPL)", "accent")]
    _GARDES.extend([p, a])


def test_toute_cellule_coupee_finit_par_points(qapp):
    """P4 : la colonne Détail (largeur fixe) coupe aussi par « … » ; un texte qui tient reste entier."""
    fm = QFontMetricsF(theme.police("texte", 13, 500))
    long_ = "max 97,0 % · 42 s · chromium 71 % · node 29 % · bien plus long que la colonne"
    assert listes.texte_coupe(long_, fm, 210).endswith("…")
    assert listes.texte_coupe("PID 12", fm, 210) == "PID 12"
    assert "texte_coupe(texte, fm, largeur)" in sources()["listes.py"]


def test_pluriels_accordes():
    assert theme.pluriel(1, "agent") == "1 agent" and theme.pluriel(2, "agent") == "2 agents"
    assert theme.pluriel(0, "discussion") == "0 discussion"
    for nom, texte in sources().items():
        assert not re.search(r"[a-zé]\(s\)(?! »)[ ·\"]", texte), f"« (s) » dans {nom}"   # « mot(s) » cité : permis
    assert "Processus hors root" in sources()["page_processus.py"]
    assert "Processus de l'utilisateur" not in sources()["page_processus.py"]


def test_ce_qui_consomme_suit_la_regle_d_ordre(qapp):
    """V8 : souris dessus = ordre gelé ; dehors = reclassé avec écart minimal."""
    lc = pb.ListeConso()
    lc.resize(400, 220)
    d1 = pb.parts_conso([{"id": "a.service", "cpu": 10.0}, {"id": "b.service", "cpu": 5.0}], 20, 3.0)
    lc.definir(d1)
    assert lc.textes() == ["a", "b"]
    lc.gele = True
    lc.definir(pb.parts_conso([{"id": "a.service", "cpu": 1.0}, {"id": "b.service", "cpu": 30.0}], 40, 3.0))
    assert lc.textes() == ["a", "b"], "souris dessus : rien ne bouge"
    lc.gele = False
    lc.definir(pb.parts_conso([{"id": "a.service", "cpu": 1.0}, {"id": "b.service", "cpu": 30.0}], 40, 3.0))
    assert lc.textes() == ["b", "a"]
    _GARDES.append(lc)


def test_mineurs_v8_code_mort_retire():
    s = sources()
    assert "unite = \"\" if valeur" not in s["page_batterie.py"]
    assert "def nom_groupe(groupe):" in s["vue_ensemble.py"]


def test_charge_sans_points_en_vif(qapp):
    """V8 : la ligne « Charge … » de la carte Processeur tient entière en vif (1366 × 768)."""
    from app3.fenetre import Fenetre
    from test_lot_v import etat_base
    for th in ("vif", "pale"):
        theme.appliquer(qapp, th)
        f = Fenetre({"relais": "127.0.0.1:9", "jeton": "x" * 20, "theme": th})
        f.resize(1366, 768)
        f.show()
        f.etat.connexion_changee("en_ligne", {})
        f.etat.recevoir("complet", etat_base(cpu={"pct": 20.0, "par_fil": [100, 100, 100, 100], "charge":
                                                  [3.25, 2.12, 1.05], "temp_c": 48}))
        attendre(qapp, lambda: False, 0.3)
        for ligne in f.pages["vue"].cartes["cpu"].lignes:
            assert QFontMetricsF(ligne.f).horizontalAdvance(ligne.text()) <= ligne.width(), (th, ligne.text())
        f.aller("batterie", anime=False)                 # carte Autonomie : formule et résultat entiers
        attendre(qapp, lambda: False, 0.3)
        lignes = f.pages["batterie"].apercu.autonomie.lignes
        assert "→ ≈ 7 h 20" in lignes[1].text()
        for ligne in lignes:
            assert QFontMetricsF(ligne.f).horizontalAdvance(ligne.text()) <= ligne.width(), (th, ligne.text())
        f.close()
        attendre(qapp, lambda: False, 0.2)
    theme.appliquer(qapp, "pale")


# ------------------------------------------------------------------ P6 : un seul sous-menu
def test_un_seul_composant_de_sous_menu(qapp):
    s = sources()
    assert "class SousOnglets" in s["cartes.py"] and "class Tableau" in s["listes.py"]
    assert "class TexteStatut" in s["cartes.py"]
    for nom in ("page_processus.py", "page_batterie.py", "page_claude.py"):
        assert "class SousOnglets" not in s[nom] and "class Tableau" not in s[nom] and "QButtonGroup" not in s[nom]
    pb_ = pb.PageBatterie(Etat(), None)
    assert isinstance(pb_.sous, cartes.SousOnglets) and isinstance(pb_.apercu.periodes, cartes.SousOnglets)
    pb_.apercu.periodes.boutons["7 j"].click()
    assert pb_.apercu.periode == "7 j"
    pb_.montrer("stats")
    assert pb_.vue() == "stats" and pb_.sous.courant == "stats"
    _GARDES.append(pb_)


# ------------------------------------------------------------------ commun
def test_une_seule_duree_de_confirmation(qapp):
    s = sources()
    assert "CONFIRMATION_MS" not in "".join(s.values())
    assert listes.CONFIRMATION_S == 6
    assert ve.CONFIRMATION_S is listes.CONFIRMATION_S and PP.CONFIRMATION_S is listes.CONFIRMATION_S


def test_marge_gauche_min_du_graphique(qapp):
    g = Graphique(marge_gauche_min=90)
    g.resize(400, 200)
    g.definir([], maintenant=1000, debut=0)
    assert g._mise_en_page()["L"] >= 90
    assert "GraphiqueAligne" not in "".join(sources().values())
    a = pb.Apercu(Etat(), None)
    assert a.g_bat.marge_gauche_min == a.g_w.marge_gauche_min == pb.MARGE_AXE
    _GARDES.extend([g, a])


def test_sous_titre_entier_a_chaque_image_du_fondu(qapp):
    """Réserve J2 n° 1 : pendant le fondu le texte part remonte_px plus bas ; aucune encre sous le bas de l'en-tête,
    à aucune image (pâle et vif), avec des jambages (« gjpqy »)."""
    for th in ("pale", "vif"):
        theme.appliquer(qapp, th)
        e = cadre.Entete()
        e.resize(900, e.height())
        e.definir("Processus gjpqy", "liste triable, fiche, root, historique · gjpqy", anime=False)
        h = e.height()
        for el in range(0, theme.ANIM["duree"] + 1, 20):
            pm = QPixmap(900, h + 24)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            e._dessiner(p, el, False)
            p.end()
            img = pm.toImage()
            dessous = [x for y in range(h, h + 24) for x in range(0, 900, 2) if (img.pixel(x, y) >> 24) & 0xFF]
            assert not dessous, (th, el, "sous-titre coupé en bas de l'en-tête")
        _GARDES.append(e)
    theme.appliquer(qapp, "pale")


def test_fond_pale_trame(qapp):
    """Réserve J2 n° 4 : dégradés du fond pâle tramés au passage en 8 bits (beaucoup de petits va-et-vient d'un
    niveau le long d'une ligne, au lieu de quelques marches)."""
    theme.appliquer(qapp, "pale")
    c = cadre.Cadre([o for o in ONGLETS])
    c.resize(1366, 768)
    c._peindre_fond()
    img = c._fond.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    for y in (200, 500):
        v = [(img.pixel(x, y) >> 8) & 0xFF for x in range(0, 1366)]
        demi_tours = sum(1 for i in range(1, len(v) - 1) if (v[i] - v[i - 1]) * (v[i + 1] - v[i]) < 0)
        assert demi_tours > 100, demi_tours
    _GARDES.append(c)


def test_etat_de_la_barre_vient_de_barre_etats(qapp):
    from app3.fenetre import Fenetre
    s = sources()["fenetre.py"]
    assert "from .ui.barre import ETATS" in s and '"Serveur en ligne"' not in s and '"Hors ligne"' not in s
    f = Fenetre({"relais": "127.0.0.1:9", "jeton": "x" * 20, "theme": "pale"})
    for etat in ("en_ligne", "hors_ligne", "connexion"):
        f.etat.connexion_changee(etat, {})
        assert f.barre.etat_texte in barre.ETATS
    f.close()


def test_sous_titres_un_seul_dictionnaire(qapp):
    # J5 lot B (25/12/2026) : « pleines » lues dans la vraie fenêtre (toutes les pages sont construites depuis J5)
    from app3.fenetre import Fenetre
    s = sources()["pages.py"]
    assert s.count("SOUS_TITRES") >= 2 and "SOUS_TITRES.update" not in s
    f = Fenetre({"relais": "127.0.0.1:9", "jeton": "x" * 20, "theme": "pale"})
    vides = {c for c, p in f.pages.items() if isinstance(p, pages.PageVide)}
    f.close()
    assert set(pages.JALON) == vides, "JALON : seulement les pages encore vides"
    assert all(pages.sous_titre(o.cle) and o.cle in pages.SOUS_TITRES for o in ONGLETS if o.cle not in vides)


class FauxAcces:
    def lire(self, chemin, rappel, cle=None):
        return 1

    def envoyer(self, chemin, corps, rappel, delai=15, cle=None):
        return 1

    def en_vol(self, cle):
        return False
