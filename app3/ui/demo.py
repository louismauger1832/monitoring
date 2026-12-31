"""Démonstration de l'apparence de Monitoring 3.0 avec de FAUSSES données (aucune donnée réelle, aucun réseau).

Reprend la vue d'ensemble des maquettes 11a (pâle) et terminal C (néo-terminal) avec les composants Qt du lot B,
plus une page Batterie (pente %/h, moyenne, « maintenant », prévision, zoom lié batterie + conso) et une page
Réglages (bascule du thème). Les autres onglets montrent leur icône.

    python ui/demo.py [--theme pale|vif] [--taille 1366x768] [--onglet ensemble]
                      [--capture fichier.png] [--survol hist|cpu|conso|batterie]
Raccourcis : 1-9, 0 ou Ctrl+chiffre pour les onglets ; T pour basculer le thème.
"""
import argparse
import math
import os
import sys
from datetime import datetime

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "ui"

from PySide6.QtCore import Qt, QTimer                     # noqa: E402
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget   # noqa: E402

from ui import cartes, theme                               # noqa: E402
from ui.cadre import Cadre                                 # noqa: E402
from ui.graphique import Graphique, Serie                  # noqa: E402

ONGLETS = [("ensemble", "Vue d'ensemble"), ("processus", "Processus"), ("batterie", "Batterie"),
           ("sites", "Sites"), ("tailscale", "Tailscale"), ("terminal", "Terminal"), ("claude", "Claude"),
           ("notes", "Bloc-notes"), ("systeme", "Système"), ("reglages", "Réglages")]

# ------------------------------------------------------------------------------------------------ fausses données
FIN = datetime(2026, 12, 24, 14, 32).timestamp()           # « maintenant » des maquettes


def _bruit(i, a=1.0):
    return a * (math.sin(i * 1.7) * .5 + math.sin(i * .53 + 1) * .35 + math.sin(i * 3.1 + 2) * .15)


CPU60 = [max(4, min(96, 20 + _bruit(i, 7) + (30 if 38 <= i <= 41 else 0))) for i in range(59)] + [23]
CONSO30 = [3.2 + _bruit(i + 7, .45) + (.6 if 18 <= i <= 20 else 0) for i in range(29)] + [3.2]


def _batt(t):
    if t < -7:
        return 64 - (t + 12) * 8.4
    if t < -1.17:
        return min(100, 22 + (t + 7) * 13.4)
    return 100 - (t + 1.17) / 1.1 * 13 if t > -1.1 else 100


BATT72 = [round(_batt(-12 + i / 6), 1) for i in range(73)]
BATT72[-1] = 87
CPU72 = [max(5, min(95, 15 + _bruit(i + 3, 6) + (60 if 52 <= i <= 54 else 0))) for i in range(73)]


def etats(v):
    out = []
    for i, x in enumerate(v):
        p = v[i - 1] if i else x
        out.append("pleine" if x >= 99.9 else "en charge" if x > p + .05 else "en décharge")
    return out


SITES = [("ok", "Devis", "L'Atelier · en ligne depuis 12 j", "En ligne", "Éteindre", ""),
         ("ok", "Famille", "La Maisonnée · en ligne depuis 3 j", "En ligne", "Éteindre", ""),
         ("eteint", "Orbit", "Éteint depuis 18:42", "Éteint", "Allumer", "primaire"),
         ("attention", "Cloud", "Extinction programmée à 23:00", "Programmé", "Éteindre", "")]
PROCS = [("chromium", "48213", "14,2 %", "612 Mo", "09:12"), ("python3 relais.py", "1187", "6,8 %", "88 Mo",
         "lun. 08:03"), ("php-fpm8.4", "2290", "3,1 %", "143 Mo", "lun. 08:03"),
         ("mariadbd", "1012", "1,9 %", "231 Mo", "lun. 08:02"), ("tailscaled", "884", "0,9 %", "46 Mo", "lun. 08:02")]
APPAREILS = [("ok", "serveur", "192.0.2.1 · ce serveur"), ("ok", "PC lycée", "192.0.2.7 · vous"),
             ("ok", "iPhone", "192.0.2.9 · en ligne"), ("ok", "PC du patron", "192.0.2.12 · utilise Devis"),
             ("eteint", "PC fixe", "192.0.2.4 · il y a 3 h"), ("eteint", "Tablette", "192.0.2.15 · il y a 2 j")]


# ------------------------------------------------------------------------------------------------ pages
class PageEnsemble(QWidget):
    def __init__(self):
        super().__init__()
        g = cartes.Grille(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(g)
        self.g = g
        # 4 indicateurs
        batt = cartes.CarteChiffre("Batterie", "En décharge")
        batt.definir("87", "%", "7 h 20 restantes · −11,8 %/h")
        self.jauge = cartes.JaugeBatterie(87)
        self.batt = batt
        cpu = cartes.CarteChiffre("Processeur", "60 min")
        cpu.definir("23", "%", "2 cœurs · 48 °C")
        self.g_cpu = Graphique(interactif=True, hauteur_min="graph_min", date_bulle=False)
        self.g_cpu.definir([Serie("Processeur", [(FIN - (59 - i) * 60, v) for i, v in enumerate(CPU60)], "accent",
                                  "%", 1, forme={"pale": "lisse", "vif": "barres"})],
                           maintenant=FIN, ymin=0, ymax=100)
        cpu.poser_dessous(self.g_cpu)
        conso = cartes.CarteChiffre("Consommation", "processeur")
        conso.definir("3,2", "W", "Moyenne sur 1 h : 3,6 W")
        self.g_conso = Graphique(interactif=True, hauteur_min="graph_min", date_bulle=False)
        self.g_conso.definir([Serie("Consommation", [(FIN - (29 - i) * 60, v) for i, v in enumerate(CONSO30)],
                                    "accent", "W", 1, forme={"pale": "lisse", "vif": "barres"},
                                    suffixe="sur batterie")], maintenant=FIN, ymin=0, ymax=5)
        conso.poser_dessous(self.g_conso)
        mem = cartes.CarteChiffre("Mémoire", "7,7 Go")
        mem.definir("66", "%", "5,1 Go utilisés · échange 0,3 Go")
        bm = cartes.BarreMemoire()
        bm.definir(5.1 - 1.2, 1.2 + 0.9, 7.7)
        mem.poser_dessous(bm, 0)
        mem.corps.addStretch(1)
        self.mem = mem
        for k, w in enumerate((batt, cpu, conso, mem)):
            g.ajouter(w, 0, k)
        # 12 dernières heures
        hist = cartes.Carte("12 dernières heures")
        hist.definir_legende([("batterie", "accent"), ("processeur", "accent2")])
        t0 = FIN - 720 * 60
        self.g_hist = Graphique(interactif=True, hauteur_min="graph_hist_min", date_bulle=True)
        self.g_hist.definir([
            Serie("Batterie", [(t0 + i * 600, v) for i, v in enumerate(BATT72)], "accent", "%", 0,
                  etats=etats(BATT72), pente=True),          # 12 h : une couleur par série (comme la maquette)
            Serie("Processeur", [(t0 + i * 600, round(v, 1)) for i, v in enumerate(CPU72)], "accent2", "%", 1,
                  aire=False)], maintenant=FIN, ymin=0, ymax=100)
        hist.corps.addWidget(self.g_hist, 1)
        g.ajouter(hist, 1, 0, 1, 2)
        # sites
        sites = cartes.Carte("Sites", "3 sur 4 en ligne")
        ls = cartes.Lignes()
        for ton, nom, det, etq, bouton, genre in SITES:
            ligne = cartes.Ligne(nom, det, ton)
            ligne.ajouter(cartes.Etiquette(etq, {"eteint": "eteint"}.get(ton, ton)))
            ligne.ajouter(cartes.Bouton(bouton, genre))
            ls.ajouter(ligne)
        sites.corps.addWidget(ls, 1)
        g.ajouter(sites, 1, 2, 1, 2)
        # processus
        proc = cartes.Carte("Processus les plus gourmands", "5 sur 214")
        tab = cartes.TableauSimple([("Processus", "g", "texte", 550), ("PID", "d", "texte", 500),
                                    ("Processeur", "d", "fort", 600), ("Mémoire", "d", "texte", 500),
                                    ("Depuis", "g", "texte", 500), ("", "d", "texte", 500)])
        for nom, pid, cpu_, ram, dep in PROCS:
            tab.ajouter_ligne([nom, pid, cpu_, ram, dep, cartes.Bouton("Arrêter", "danger")])
        tab.grille.setColumnStretch(0, 1)
        proc.corps.addWidget(tab, 1)
        self.proc = proc
        # tailscale
        ts = cartes.Carte("Tailscale", "4 sur 6 en ligne")
        lt = cartes.Lignes(colonnes=2)
        for ton, nom, det in APPAREILS:
            lt.ajouter(cartes.Ligne(nom, det, ton))
        ts.corps.addWidget(lt, 1)
        self.ts = ts
        self._disposer()
        g.grille.setRowStretch(1, 1)
        g.grille.setRowStretch(2, 1)
        for k in range(4):
            g.grille.setColumnStretch(k, 1)
        theme.coller(self, self._theme)
        self._theme()

    def _disposer(self):
        # > 1320 px : « proc proc ts ts » ; sinon « proc proc proc ts » (maquette ; la page a toute la largeur)
        large = self.width() > 1320 or self.width() == 0
        g = self.g.grille
        g.removeWidget(self.proc)
        g.removeWidget(self.ts)
        if large:
            self.g.ajouter(self.proc, 2, 0, 1, 2)
            self.g.ajouter(self.ts, 2, 2, 1, 2)
        else:
            self.g.ajouter(self.proc, 2, 0, 1, 3)
            self.g.ajouter(self.ts, 2, 3, 1, 1)

    def _theme(self, *_a):
        # pâle : anneau à droite du chiffre ; néo-terminal : 20 segments sous le chiffre
        self.jauge.setParent(None)
        if theme.est_vif():
            self.batt.poser_dessous(self.jauge, 0)
        else:
            self.batt.poser_droite(self.jauge)
        self.batt.corps.addStretch(1)


class PageBatterie(QWidget):
    def __init__(self):
        super().__init__()
        g = cartes.Grille(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(g)
        c1 = cartes.Carte("Niveau de la batterie", "24 h")
        c1.definir_legende([("en décharge", "accent"), ("en charge", "ok")])
        t0 = FIN - 24 * 3600
        pts, et = [], []
        for i in range(24 * 12 + 1):
            h = -24 + i / 12
            v = _batt(max(-12, h)) if h > -12 else 40 + (h + 24) * 2.2 + (0 if h < -18 else -(h + 18) * 6.6)
            pts.append((t0 + i * 300, round(max(2, min(100, v)), 1)))
        pts[-1] = (FIN, 87)
        vs = [v for _t, v in pts]
        et = etats(vs)
        self.g1 = Graphique(interactif=True, hauteur_min=230, avenir=.12, largeur_min_s=1800)
        self.g1.definir([Serie("Batterie", pts, "accent", "%", 0, etats=et, pente=True,
                               couleurs_etats={"en charge": "ok"},
                               prevision=[(FIN, 87), (FIN + 7.3 * 3600, 0)])],
                        maintenant=FIN, debut=t0, ymin=0, ymax=100,
                        trous=[(t0 + 5.5 * 3600, t0 + 6.4 * 3600)])
        c1.corps.addWidget(self.g1, 1)
        c2 = cartes.Carte("Consommation", "W")
        cpts = [(t0 + i * 300, round(3.1 + _bruit(i, .5) + (1.4 if 200 <= i <= 210 else 0), 2))
                for i in range(24 * 12 + 1)]
        self.g2 = Graphique(interactif=True, hauteur_min=150, avenir=.12)
        self.g2.suiveur = True
        self.g2.definir([Serie("Consommation", cpts, "accent2", "W", 1, moyenne=True,
                               texte_moyenne="moyenne sur batterie", suffixe="sur batterie")],
                        maintenant=FIN, debut=t0, ymin=0)
        self.g1.vue_changee.connect(self.g2.suivre)
        c2.corps.addWidget(self.g2, 1)
        g.ajouter(c1, 0, 0)
        g.ajouter(c2, 1, 0)
        g.grille.setRowStretch(0, 3)
        g.grille.setRowStretch(1, 2)


class PageVide(QWidget):
    """Page des onglets non encore construits : grande icône + texte (aucune fausse fonction)."""

    def __init__(self, cle, titre):
        super().__init__()
        self.cle, self.titre = cle, titre
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        g = cartes.Grille(self)
        c = cartes.Carte(titre, "J3 à J5")
        self.ic = cartes.GrandeIcone(cle)
        c.corps.addWidget(self.ic, 1)
        c.corps.addWidget(cartes.Texte("Contenu construit aux jalons suivants.", "doux", 13, 500), 0,
                          Qt.AlignmentFlag.AlignHCenter)
        g.ajouter(c, 0, 0)
        lay.addWidget(g)


class PageReglages(QWidget):
    def __init__(self, app):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        c = cartes.Carte("Apparence", "thème")
        ligne = QHBoxLayout()
        bp = cartes.Bouton("Pâle")
        bv = cartes.Bouton("Néo-terminal")
        bp.clicked.connect(lambda: theme.appliquer(app, "pale"))
        bv.clicked.connect(lambda: theme.appliquer(app, "vif"))
        ligne.addWidget(bp)
        ligne.addWidget(bv)
        ligne.addStretch(1)
        c.corps.addLayout(ligne)
        c.corps.addWidget(cartes.Texte("Les deux thèmes ont la même âme : mêmes blocs, mêmes chiffres, même trait "
                                       "d'accent sous l'onglet actif.", "doux", 13, 500))
        c.corps.addStretch(1)
        g = cartes.Grille(self)
        g.ajouter(c, 0, 0)
        lay.addWidget(g)


def droite_ensemble():
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(14)
    lay.addWidget(cartes.Texte("Mis à jour il y a 2 s", "doux", 13, 500))
    lay.addWidget(cartes.Bouton("Actualiser"))
    return w


class FenetreDemo(Cadre):
    def __init__(self, app):
        super().__init__(ONGLETS)
        self.app = app
        self.setWindowTitle("Monitoring 3.0 · démonstration (fausses données)")
        self.pages = {"ensemble": PageEnsemble(), "batterie": PageBatterie(), "reglages": PageReglages(app)}
        sous = "serveur · Debian 13 · allumé depuis 3 j 4 h"
        for cle, titre in ONGLETS:
            w = self.pages.get(cle) or PageVide(cle, titre)
            self.ajouter_page(cle, w, sous, droite_ensemble() if cle == "ensemble" else None)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_T and not e.modifiers():
            theme.basculer(self.app)
            return
        super().keyPressEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        p = self.pages.get("ensemble")
        if p is not None:
            QTimer.singleShot(0, p._disposer)


def creer(app, nom_theme="pale", taille=(1440, 900), onglet="ensemble"):
    theme.appliquer(app, nom_theme, compact_=taille[1] < theme.HAUTEUR_COMPACT)
    f = FenetreDemo(app)
    f.resize(*taille)
    if onglet != "ensemble":
        f.choisir(onglet, anime=False)
    return f


def principal(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="pale", choices=["pale", "vif"])
    ap.add_argument("--taille", default="1440x900")
    ap.add_argument("--onglet", default="ensemble")
    ap.add_argument("--capture")
    ap.add_argument("--survol", choices=["hist", "cpu", "conso", "batterie"])
    a = ap.parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    w, h = (int(x) for x in a.taille.lower().split("x"))
    f = creer(app, a.theme, (w, h), a.onglet)
    f.show()
    if a.capture:
        for _ in range(5):
            app.processEvents()
        if a.survol:
            pe, pb = f.pages["ensemble"], f.pages["batterie"]
            g = {"hist": pe.g_hist, "cpu": pe.g_cpu, "conso": pe.g_conso, "batterie": pb.g1}[a.survol]
            g.survoler(g.width() * .62)
            app.processEvents()
        f.grab().save(a.capture)
        return 0
    return app.exec()


if __name__ == "__main__":
    sys.exit(principal())
