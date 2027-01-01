"""Onglet Batterie (J3 lot V) : niveau, autonomie (pente et watts), état, ce qui consomme ; courbes batterie + watts
avec la précision de la 2.0 ; sous-menu « Statistiques » (30 derniers jours).

Besoin (Louis, points 1, 28, 29) : il ouvre l'onglet pour savoir combien de temps il reste et pourquoi ça descend ;
il veut des statistiques du mois dans un sous-menu ; les graphiques gardent l'ordonnée, l'infobulle accrochée à la
courbe, le zoom, la pente %/h, la moyenne et le trait « maintenant ».

Règles toujours vraies :
  1. Un chiffre estimé le dit : la part de chaque groupe est une ESTIMATION (part du processeur × watts RAPL) et la
     carte porte « estimé » ; l'autonomie dit de quoi elle est tirée (pente des dernières minutes ou watts).
  2. Une coupure voulue (batterie vide, Louis débranche le serveur) n'est pas une erreur : elle est comptée et
     nommée « batterie vide (voulu) », sans couleur d'alerte.
  3. Rien ne bouge sous la souris : tailles fixes ; les deux courbes avancent ensemble (zoom / glisser sur l'une
     déplace l'autre) ; le changement de période ne change pas la taille des cartes.
  4. Économe : rien n'est demandé tant que l'onglet est caché ; l'aperçu relit l'historique par morceaux (minutes qui
     manquent) une fois par minute ; les statistiques sont lues à l'ouverture du sous-menu, gardées 10 min.
  5. Un trou dans l'historique (PC éteint, relevé arrêté) est montré comme un trou, jamais relié par un trait.
Architecture : une page à deux vues (« Aperçu » / « Statistiques », une seule montrée) choisies dans l'en-tête ; les
calculs (pente, parts, statistiques) sont des fonctions pures testées seules. Comparé à : statistiques calculées par
le relais (rejeté pour ce jalon : aucune route ne les donne ; demandé au lot S si utile) ; deux onglets séparés
(rejeté : Louis demande un sous-menu dans l'onglet Batterie).
Limite connue : l'état d'une minute passée est déduit (watts de batterie présents = sur batterie), donc le temps sur
batterie est compté au pas de 5 min (« ≈ »).

J22 (Louis, 01/01/2027) : « heures sur batterie par jour » montait à 30 h et il n'aime pas les barres.
  Cause trouvée (vérifiée sur la vraie base historique.db le 01/01/2027) : le CALCUL était juste (au plus 20,1 h un
  jour, par construction ≤ 24 h : une tranche de 5 min alignée sur l'epoch est comptée une fois et ne chevauche
  jamais minuit) ; c'est l'AXE qui montait à 30 h : ymax libre + graduation « ronde » (20,1 -> pas de 10 -> 30 h).
  Le relais n'y est pour rien. Règles toujours vraies (statistiques) :
    6. Un jour compte au plus la durée de ce jour (24 h ; 23 / 25 h aux changements d'heure) : chaque tranche de
       5 min est comptée une seule fois, dans le jour calendaire local de son début ; l'axe « par jour » est FIXE
       de 0 à 24 h (jamais une graduation au-delà).
    7. Courbes continues (« analogiques »), jamais de barres : niveau réel de la batterie sur 30 jours (couleur
       selon charge / décharge) et heures sur batterie de chaque jour en courbe lissée ; un jour sans aucun relevé
       est un TROU (pas un 0) ; un jour relevé sans décharge vaut 0 h.
"""
import re
import time
from datetime import datetime, timedelta

import uuid

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from .requetes import en_dict
from .ui import cartes, theme
from .ui.cartes import SousOnglets
from .ui.graphique import Graphique, Serie
from .ui.listes import CONFIRMATION_S, OrdreStable
from .ui.theme import duree_txt, nombre
from .vue_ensemble import Alerte, CarteVue, Histo, _num, borner, duree_min, etats_batterie, textes_batterie

CLES_SUIVIES = frozenset({"*", "batterie", "conso_w", "cpu", "groupes"})
PERIODES = {"12 h": (12 * 3600, 60), "24 h": (24 * 3600, 60), "7 j": (7 * 86400, 300)}
PERIODE_DEFAUT = "24 h"
PERIODE_HISTO_MS = 60_000
STATS_DUREE_S = 30 * 86400
STATS_PAS = 300
STATS_GARDE_S = 600
HEURES_JOUR_MAX = 24             # axe « heures sur batterie par jour » fixe : 0 à 24 h (règle 6)
PENTE_FENETRE_S = 3600
NB_GROUPES = 6
LEGENDE_MOLETTE = {False: "molette : zoom · glisser : déplacer · double-clic : revenir",
                   True: "Ctrl+molette : zoom · molette : page · glisser : déplacer · double-clic : revenir"}
MARGE_AXE = 56                   # px : les deux courbes empilées de l'aperçu gardent leurs axes du temps alignés
CAUSES = {"batterie_vide": "batterie vide (voulu)"}


# ------------------------------------------------------------------ calculs (sans Qt)
def avec_trous(points, pas):
    """(points avec None aux trous, [(t0, t1)] des trous) : un écart de plus de 2,5 pas = PC éteint / pas de relevé."""
    res, trous = [], []
    prec = None
    for t, v in points:
        if prec is not None and t - prec > 2.5 * pas:
            res.append((prec + pas, None))
            trous.append((prec + pas, t))
        res.append((t, v))
        prec = t
    return res, trous


def pente_recente(bat, etats, maintenant, fenetre_s=PENTE_FENETRE_S):
    """(genre, %/h, minutes) de la dernière phase de charge ou de décharge, sur au plus `fenetre_s` avant maintenant
    (régression linéaire) ; None si moins de 10 min de points dans la phase."""
    if not bat:
        return None
    i = len(bat) - 1
    genre = etats[i] if i < len(etats) else None
    if genre not in ("en décharge", "en charge"):
        return None
    pts = []
    while i >= 0 and (etats[i] == genre) and bat[i][0] >= maintenant - fenetre_s:
        if _num(bat[i][1]):
            pts.append(bat[i])
        i -= 1
    if len(pts) < 3 or pts[0][0] - pts[-1][0] < 600:
        return None
    mt = sum(t for t, _v in pts) / len(pts)
    mv = sum(v for _t, v in pts) / len(pts)
    den = sum((t - mt) ** 2 for t, _v in pts)
    if den <= 0:
        return None
    r = sum((t - mt) * (v - mv) for t, v in pts) / den * 3600
    return ("decharge" if genre == "en décharge" else "charge"), r, int((pts[0][0] - pts[-1][0]) // 60)


def textes_autonomie(b, pente):
    """Carte Autonomie : (chiffre, unité, légende, [détails]). Chiffre = celui du relevé (autonomie_min /
    pleine_dans_min, calculés sur la puissance MOYENNE d'une minute : releve/mesures.py, Batterie.lire), sinon la
    pente. La formule écrite en dérive (W moyen = énergie ÷ durée) : elle est donc toujours cohérente avec le
    chiffre ; la puissance instantanée (puissance_w, qui saute d'une lecture à l'autre) n'entre dans aucun calcul."""
    b = b if isinstance(b, dict) else {}
    etat, pct = b.get("etat"), b.get("pct")
    e, pleine = b.get("energie_wh"), b.get("pleine_wh")
    par_watts = None
    if etat == "decharge":
        par_watts = b.get("autonomie_min")
    elif etat == "charge":
        par_watts = b.get("pleine_dans_min")
    if not _num(par_watts) or par_watts <= 0:
        par_watts = None
    par_pente = None
    if pente and _num(pct) and abs(pente[1]) > 0.05:
        if pente[0] == "decharge" and pente[1] < 0 and etat == "decharge":
            par_pente = pct / -pente[1] * 60
        elif pente[0] == "charge" and pente[1] > 0 and etat == "charge":
            par_pente = (100 - pct) / pente[1] * 60
    principal = par_watts if par_watts is not None else par_pente
    if etat not in ("decharge", "charge"):
        valeur, legende = "—", "Sur secteur : rien à calculer" if b.get("secteur") or etat in ("pleine", "secteur") \
            else "État inconnu"
    else:
        valeur = duree_min(principal) or "—"
        legende = ("Reste sur batterie" if etat == "decharge" else "Avant la charge complète")
    pente_txt = "Pente —"
    if pente:
        pente_txt = f"Pente {'+' if pente[1] >= 0 else '−'}{nombre(abs(pente[1]), 1)} %/h ({pente[2]} min)"
        if par_pente is not None:
            pente_txt += f" → ≈ {duree_min(par_pente)}"
    watts_txt, note = "Watts —", ""
    if etat == "decharge" and par_watts is not None and _num(e):
        w = e / (par_watts / 60)
        watts_txt = f"Watts {nombre(e, 1)} Wh ÷ {nombre(w, 1)} W → ≈ {duree_min(par_watts)}"
        note = "W : puissance moyenne (moy. 1 min)"
    elif etat == "charge" and par_watts is not None and _num(e) and _num(pleine) and pleine > e:
        w = (pleine - e) / (par_watts / 60)
        watts_txt = f"Watts {nombre(pleine - e, 1)} Wh ÷ {nombre(w, 1)} W → ≈ {duree_min(par_watts)}"
        note = "W : puissance moyenne (moy. 1 min)"
    elif etat not in ("decharge", "charge"):
        watts_txt = "Watts : sur secteur, non mesurés"
    return valeur, "", legende, [pente_txt, watts_txt, note]


def texte_part(part, watts):
    """« ≈ 0,4 W · 12 % » : part estimée, au dixième de watt (le centième serait une fausse précision, et ferait
    repeindre la ligne à chaque relevé)."""
    return (f"≈ {nombre(watts, 1 if watts >= 0.1 else 2)} W · " if _num(watts) else "") + f"{nombre(100 * part, 0)} %"


def nom_court(g):
    """« devis », « Claude · session c17 », « nginx » à partir d'un groupe cgroups du relevé."""
    nom = g.get("nom") if isinstance(g.get("nom"), str) and g.get("nom") else None
    gid = str(g.get("id") or "?")
    if nom is None:
        nom = gid
        for fin in (".service", ".scope", ".slice"):
            if nom.endswith(fin):
                nom = nom[:-len(fin)]
        if nom.startswith("session-"):
            nom = "session " + nom[len("session-"):]
    if g.get("type") == "claude" and not nom.lower().startswith("claude"):
        nom = "Claude · " + nom
    return nom


def parts_conso(groupes, cpu_pct, rapl_w, bat_w=None, n=NB_GROUPES):
    """Ce qui consomme, ESTIMÉ : part du processeur de chaque groupe (cpu du groupe ÷ cpu de la machine) × watts du
    processeur (RAPL). Rend {"lignes": [(nom, type, cpu %, part 0-1, watts ou None)], "autres": (part, W),
    "reste_w": W hors processeur (batterie − RAPL) ou None}."""
    liste = [g for g in (groupes or []) if isinstance(g, dict) and _num(g.get("cpu"))]
    somme = sum(g["cpu"] for g in liste)
    total = max(cpu_pct if _num(cpu_pct) else 0.0, somme)
    lignes = []
    for g in sorted(liste, key=lambda g: -g["cpu"])[:n]:
        part = g["cpu"] / total if total > 0 else 0.0
        lignes.append((nom_court(g), g.get("type"), g["cpu"], part, part * rapl_w if _num(rapl_w) else None))
    part_aff = sum(l[3] for l in lignes)
    autres = max(0.0, 1.0 - part_aff) if total > 0 else 0.0
    reste = (bat_w - rapl_w) if _num(bat_w) and _num(rapl_w) and bat_w > rapl_w else None
    return {"lignes": lignes, "autres": (autres, autres * rapl_w if _num(rapl_w) else None), "reste_w": reste}


def stats_mois(bat, conso, rapl, coupures, maintenant, duree_s=STATS_DUREE_S, pas=STATS_PAS):
    """Statistiques des `duree_s` dernières secondes, au pas `pas` (5 min) :
    bat / conso : [(t, v)] (batterie %, watts de batterie) ; rapl : [(t, W)] ; coupures : événements arret_pc."""
    debut = maintenant - duree_s
    bat = [(t, v) for t, v in bat if _num(t) and t >= debut and _num(v)]
    conso = [(t, v) for t, v in conso if _num(t)]
    rapl = [(t, v) for t, v in rapl if _num(t)]
    sur_bat = {t for t, v in conso if t >= debut and _num(v) and v > 0}
    mesure_s = len(bat) * pas
    batterie_s = len(sur_bat) * pas
    secteur_s = max(0, mesure_s - batterie_s)
    vals = [v for t, v in conso if t >= debut and _num(v) and v > 0]
    vr = [v for t, v in rapl if t >= debut and _num(v)]
    par_jour = heures_par_jour(sur_bat, {t for t, _v in bat}, debut, maintenant, pas)
    liste = []
    for e in coupures or []:
        if not isinstance(e, dict) or not _num(e.get("t")) or e["t"] < debut:
            continue
        det = e.get("detail") if isinstance(e.get("detail"), dict) else {}
        liste.append({"t": e["t"], "cause": CAUSES.get(det.get("cause"), "cause inconnue"),
                      "voulu": det.get("cause") in CAUSES, "eteint_s": det.get("eteint_s")
                      if _num(det.get("eteint_s")) else None})
    liste.sort(key=lambda c: -c["t"])
    return {"mesure_s": mesure_s, "batterie_s": batterie_s, "secteur_s": secteur_s,
            "eteint_s": max(0, duree_s - mesure_s), "conso_moy_w": sum(vals) / len(vals) if vals else None,
            "rapl_moy_w": sum(vr) / len(vr) if vr else None, "par_jour": par_jour,
            "jour_en_cours": par_jour[-1][0] if par_jour and _jour(maintenant) == _jour(par_jour[-1][0]) else None,
            "coupures": liste, "voulues": sum(1 for c in liste if c["voulu"])}


JOUR_EN_COURS = "aujourd'hui, en cours (jour pas fini)"


def _jour(t):
    """Minuit local du jour calendaire de t (epoch)."""
    return datetime.fromtimestamp(t).replace(hour=0, minute=0, second=0, microsecond=0)


def heures_par_jour(sur_bat, mesures, debut, maintenant, pas=STATS_PAS):
    """[(t, heures | None)] pour chaque jour calendaire local de la fenêtre (règle 6) : t = midi du jour (l'heure
    actuelle pour aujourd'hui s'il n'est pas midi) ; heures = tranches sur batterie × pas, chaque tranche comptée
    une fois, dans le jour de son début, bornées par la durée réelle du jour ; None = aucun relevé ce jour-là
    (PC éteint : un trou, pas un 0).
    Correction C3 (J22) : le premier point est le premier jour COMPLET de la fenêtre (minuit local qui suit `debut`,
    ou `debut` s'il tombe à minuit) : la fenêtre commence à maintenant − 30 j, son premier jour n'était couvert qu'en
    partie (6 h au lieu de 24 h : faux creux). Seul le dernier point (aujourd'hui) est partiel : stats_mois le dit
    dans « jour_en_cours »."""
    compte, vus = {}, set()
    for t in sur_bat:
        j = _jour(t)
        compte[j] = compte.get(j, 0) + 1
    for t in mesures:
        vus.add(_jour(t))
    vus.update(compte)
    res = []
    j = _jour(debut)
    if j.timestamp() < debut:
        j = _jour(j.timestamp() + 36 * 3600)     # minuit suivant (36 h : sûr même un jour de 23 / 25 h)
    fin = _jour(maintenant)
    while j <= fin:
        suivant = j + timedelta(days=1)          # minuit suivant (heure locale : jours de 23 / 25 h gérés)
        duree_h = (suivant.timestamp() - j.timestamp()) / 3600
        midi = j.replace(hour=12).timestamp()
        t = min(midi, maintenant) if j == fin else midi
        if j in vus:
            res.append((t, min(duree_h, compte.get(j, 0) * pas / 3600)))
        else:
            res.append((t, None))
        j = suivant
    return res


def heures(s):
    if not _num(s):
        return "—"
    h = s / 3600
    return f"{nombre(h, 1)} h" if h < 10 else f"{nombre(h, 0)} h"


# ------------------------------------------------------------------ widgets
class ListeConso(QWidget):
    """Ce qui consomme : une ligne par groupe (nom + étiquette, barre de part, « ≈ 0,42 W · 12 % »), hauteur fixe.
    Ordre : la règle commune (ui.listes.OrdreStable) : gelé souris dessus, sinon écart minimal ; « Autres » en bas."""
    N = NB_GROUPES + 1

    def __init__(self, parent=None):
        super().__init__(parent)
        self.donnees = {"lignes": [], "autres": (0.0, None), "reste_w": None}
        self.ordre = OrdreStable()
        self.gele = False
        self.vues = []                # ce qui est dessiné, ligne par ligne (repeinte des seules lignes changées)
        theme.coller(self, self._theme)
        self._theme()

    def enterEvent(self, e):
        self.gele = True
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.gele = False
        super().leaveEvent(e)

    def _theme(self, *_a):
        self.h = 24 if theme.compact() else 28
        self.setMinimumHeight(self.h * self.N)
        self.update()

    def definir(self, d):
        """d : parts_conso(...) ; les lignes sont remises dans l'ordre affiché (règle commune, cpu du groupe)."""
        par_nom = {l[0]: l for l in d["lignes"]}
        self.ordre.reclasser({nom: l[2] for nom, l in par_nom.items()}, True, gele=self.gele)
        lignes = [par_nom[k] if k in par_nom else (k, "eteint", None, 0.0, None) for k in self.ordre.cles][:NB_GROUPES]
        self.donnees = d = dict(d, lignes=lignes)
        vues = [(nom, typ, texte_part(part, watts), int(part * 400)) for nom, typ, _c, part, watts in self._toutes()]
        if vues == self.vues:
            return
        avant, self.vues = self.vues, vues
        if len(avant) != len(vues):
            self.update()
            return
        for i, (a, n) in enumerate(zip(avant, vues)):
            if a != n:
                self.update(0, i * self.h, self.width(), self.h)

    def _toutes(self):
        lignes = list(self.donnees["lignes"])
        if lignes:
            autres = self.donnees["autres"]
            lignes.append(("Autres", None, None, autres[0], autres[1]))
        return lignes[:self.N]

    def textes(self):
        return [l[0] for l in self.donnees["lignes"]]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lignes = self._toutes()
        if not lignes:
            p.setPen(theme.c("doux"))
            p.setFont(theme.police("texte", 13, 500))
            p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, "Groupes pas encore mesurés")
            p.end()
            return
        fn = theme.police("texte", 13, 600)
        fv = theme.police("mono", 12.5, 600)
        fmv = QFontMetricsF(fv)
        W = self.width()
        wv = fmv.horizontalAdvance("≈ 00,00 W · 100 %") + 4
        wn = min(190, W * .42)
        xb, wb = wn + 10, max(20, W - wn - 10 - wv - 12)
        region = e.region()
        for i, (nom, typ, _cpu, part, watts) in enumerate(lignes):
            y = i * self.h
            if not region.intersects(QRect(0, int(y), W, self.h)):
                continue
            p.setFont(fn)
            p.setPen(theme.c("texte" if typ not in (None, "eteint") else "doux"))
            p.drawText(QRectF(0, y, wn, self.h), theme.AL_G,
                       QFontMetricsF(fn).elidedText(borner(nom, 120), Qt.TextElideMode.ElideRight, wn))
            jeton = "accent2" if typ == "claude" else "ok" if typ == "site" else "eteint" if typ in (None, "eteint") \
                else "accent"
            barre = QRectF(xb, y + self.h / 2 - 4, wb, 8)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.c("surface2"))
            p.drawRoundedRect(barre, 0 if theme.est_vif() else 4, 0 if theme.est_vif() else 4)
            p.setBrush(theme.c(jeton))
            p.drawRoundedRect(QRectF(barre.left(), barre.top(), max(2.0, wb * min(1.0, part)), 8),
                              0 if theme.est_vif() else 4, 0 if theme.est_vif() else 4)
            p.setFont(fv)
            p.setPen(theme.c("doux"))
            txt = texte_part(part, watts)
            p.drawText(QRectF(W - wv, y, wv, self.h), theme.AL_D, txt)
        p.end()


class ListeCoupures(QWidget):
    """Coupures du mois (arret_pc) : date, cause (« batterie vide (voulu) » sans couleur d'alerte), durée éteint."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.liste = []
        theme.coller(self, lambda *_a: self.update())

    def definir(self, liste):
        if liste != self.liste:
            self.liste = list(liste)
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        h = theme.m("ligne_h") - 8
        if not self.liste:
            p.setPen(theme.c("doux"))
            p.setFont(theme.police("texte", 13, 500))
            p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, "Aucune coupure sur 30 jours")
            p.end()
            return
        fn = theme.police("texte", 13, 600)
        fd = theme.police("texte", 12.5, 500)
        stylo = QPen(theme.c("bord"), 1)
        if theme.est_vif():
            stylo.setStyle(Qt.PenStyle.CustomDashLine)
            stylo.setDashPattern([3, 3])
        n = max(1, int(self.height() // h))
        if len(self.liste) > n:
            n = max(1, n - 1)            # la dernière ligne dit « +N »
        W = self.width()
        for i, c in enumerate(self.liste[:n]):
            y = i * h
            if i:
                p.setPen(stylo)
                p.drawLine(QPointF(0, y + .5), QPointF(W, y + .5))
            p.setFont(fn)
            p.setPen(theme.c("texte"))
            p.drawText(QRectF(0, y, 120, h), theme.AL_G,
                       time.strftime("%d/%m %H:%M", time.localtime(c["t"])))
            p.setFont(fd)
            p.setPen(theme.c("doux"))
            p.drawText(QRectF(120, y, W - 120 - 110, h), theme.AL_G,
                       c["cause"])
            p.drawText(QRectF(W - 110, y, 110, h), theme.AL_D,
                       f"éteint {heures(c['eteint_s'])}" if c["eteint_s"] is not None else "")
        if len(self.liste) > n:
            p.setPen(theme.c("doux"))
            p.setFont(fd)
            p.drawText(QRectF(0, n * h, W, h), theme.AL_G,
                       f"+ {len(self.liste) - n} coupures plus anciennes")
        p.end()


class Apercu(QWidget):
    def __init__(self, etat, acces, parent=None, suivi=None):
        super().__init__(parent)
        self.etat, self.acces = etat, acces
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        # C5 (J6, 🟠 1) : la grille est DANS une zone qui défile verticalement. Elle reçoit toujours au moins sa
        # hauteur minimale (somme des minima des cartes, éléments à hauteur fixe compris) : sous ~700 px de haut,
        # Qt ne peut donc plus écraser une carte au point de superposer ses textes et ses boutons ; la page défile.
        # Même architecture que Réglages. Au-dessus de cette hauteur, rien ne change (la grille remplit la zone).
        g = cartes.Grille()
        self.grille = g
        self.defile = QScrollArea()
        self.defile.setWidgetResizable(True)
        self.defile.setFrameShape(QScrollArea.Shape.NoFrame)
        self.defile.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.defile.setWidget(g)
        self.niveau = CarteVue("Niveau", g)
        self.jauge = cartes.JaugeBatterie(0)
        self.niveau.widget.poser_droite(self.jauge)
        self.autonomie = CarteVue("Autonomie", g)
        self.carte_conso = cartes.Carte("Ce qui consomme", "estimé")
        self.conso = ListeConso()
        self.note_conso = cartes.TexteLeger("", "doux", 12, 500)
        self.carte_conso.corps.addWidget(self.conso, 1)
        self.carte_conso.corps.addWidget(self.note_conso)
        g.ajouter(self.niveau.widget, 0, 0)
        g.ajouter(self.autonomie.widget, 0, 1)
        g.ajouter(self.carte_conso, 0, 2, 1, 2)
        # courbes
        self.carte_courbes = cartes.Carte("Batterie et consommation")
        haut = QHBoxLayout()
        haut.setSpacing(6)
        self.periodes = SousOnglets([(nom, nom) for nom in PERIODES], courant=PERIODE_DEFAUT)
        self.periodes.change.connect(self.choisir_periode)
        self.boutons_periode = self.periodes.boutons
        haut.addWidget(self.periodes)
        # J16 lot A : la carte des courbes n'a plus que 2 colonnes : légende coupée « … » (infobulle) si besoin
        self.legende = TexteBorne(1, "doux", 12, 500, droite=True)
        self.legende.setText(LEGENDE_MOLETTE[False])
        haut.addWidget(self.legende, 1)
        self.carte_courbes.corps.addLayout(haut)
        self.g_bat = Graphique(interactif=True, hauteur_min="graph_hist_min", avenir=.12, marge_gauche_min=MARGE_AXE)
        self.g_w = Graphique(interactif=True, hauteur_min="graph_min", avenir=.12, marge_gauche_min=MARGE_AXE)
        self.legende_w = cartes.Legende([("Machine (batterie)", "accent2"), ("Processeur (RAPL)", "accent")])
        for gr in (self.g_bat, self.g_w):
            gr.message = "Historique en cours de lecture…"
        self.g_bat.vue_changee.connect(self.g_w.suivre)
        self.g_w.vue_changee.connect(self.g_bat.suivre)
        for gr in (self.g_bat, self.g_w):
            gr.installEventFilter(self)            # molette : page d'abord quand elle défile (C5 v2)
        self.carte_courbes.corps.addWidget(self.g_bat, 3)
        self.carte_courbes.corps.addWidget(self.legende_w)
        self.carte_courbes.corps.addWidget(self.g_w, 2)
        g.ajouter(self.carte_courbes, 1, 0, 1, 2)
        # J16 lot A : carte Charge à droite des courbes, sous « Ce qui consomme » (mêmes 2 colonnes)
        self.carte_charge = CarteCharge(suivi if suivi is not None else SuiviCharge(acces, etat, self))
        g.ajouter(self.carte_charge, 1, 2, 1, 2)
        self.carte_charge.suivi.abonner(self.carte_charge, CHARGE_PERIODE_MS)
        for k in range(4):
            g.grille.setColumnStretch(k, 1)
        g.grille.setRowStretch(1, 1)
        lay.addWidget(self.defile, 1)
        self.defile.verticalScrollBar().rangeChanged.connect(lambda *_a: self._legende_molette())

        self.periode = PERIODE_DEFAUT
        duree, pas = PERIODES[self.periode]
        self.histos = {s: Histo(acces, s, duree, pas, self._histo_recu) for s in ("batterie", "conso", "rapl")}
        self.pente = None
        self._minuteur = QTimer(self)
        self._minuteur.setInterval(PERIODE_HISTO_MS)
        self._minuteur.timeout.connect(self.demander_historique)
        self.nb_rafraichissements = 0
        self.nb_courbes = 0
        for c in (self.niveau, self.autonomie):
            c.montrer("—", "", "", ["", "", ""])
        etat.change.connect(self._sur_change)
        etat.connexion_change.connect(self._sur_connexion)

    def maintenant(self):
        t = self.etat.valeur("t")
        return t if _num(t) else time.time()

    # ---- molette (C5 v2) : UNE règle, lisible dans la légende. Quand l'Aperçu défile (fenêtre basse), la molette
    # fait défiler la page partout, courbes comprises, et Ctrl + molette zoome. Sinon (rien à faire défiler) la
    # molette zoome comme avant. Rejeté : « défiler quand le zoom est à sa limite » (le même geste changerait de
    # sens au milieu d'un mouvement de molette, la page partirait sous la souris sans prévenir).
    def page_defile(self):
        return self.defile.verticalScrollBar().maximum() > 0

    def _legende_molette(self):
        self.legende.setText(LEGENDE_MOLETTE[self.page_defile()])

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.Wheel and obj in (self.g_bat, self.g_w) and self.page_defile() \
                and not (e.modifiers() & Qt.KeyboardModifier.ControlModifier):
            QApplication.sendEvent(self.defile.verticalScrollBar(), e)
            return True
        return super().eventFilter(obj, e)

    def _sur_connexion(self):
        gris = self.etat.connexion != "en_ligne"
        for c in (self.niveau, self.autonomie):
            c.griser(gris)
        if not gris and self.isVisible():
            self.demander_historique()

    def _sur_change(self, cles):
        if self.isVisible() and cles & CLES_SUIVIES:
            self.rafraichir(cles)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.rafraichir(frozenset({"*"}))
        self.demander_historique()
        self._minuteur.start()

    def hideEvent(self, ev):
        self._minuteur.stop()
        super().hideEvent(ev)

    def rafraichir(self, cles):
        d = self.etat.donnees
        tout = "*" in cles
        self.nb_rafraichissements += 1
        b = d.get("batterie") if isinstance(d.get("batterie"), dict) else {}
        if tout or "batterie" in cles:
            v, u, leg, det = textes_batterie(b)
            self.niveau.montrer(v, u, leg, det)
            if _num(b.get("pct")) and b["pct"] != self.jauge.pct:
                self.jauge.definir(b["pct"])
            self.autonomie.montrer(*textes_autonomie(b, self.pente))
        if tout or cles & {"groupes", "conso_w", "cpu"}:
            c = d.get("conso_w") if isinstance(d.get("conso_w"), dict) else {}
            parts = parts_conso(self.etat.valeur("groupes", "liste", defaut=[]), self.etat.valeur("cpu", "pct"),
                                c.get("cpu_rapl"), c.get("batterie"))
            self.conso.definir(parts)
            rapl = c.get("cpu_rapl")
            note = f"Part du processeur ({nombre(rapl, 2)} W RAPL) selon son utilisation" if _num(rapl) \
                else "Part du processeur selon son utilisation"
            if parts["reste_w"] is not None:
                note += f" · reste de la machine ≈ {nombre(parts['reste_w'], 1)} W"
            _poser(self.note_conso, note)

    # ---- période et historique
    def choisir_periode(self, nom):
        if nom not in PERIODES:
            return
        if self.periodes.courant != nom:
            self.periodes.choisir(nom)               # le sous-menu rappelle choisir_periode
            return
        self.periode = nom
        duree, pas = PERIODES[nom]
        for h in self.histos.values():
            h.changer(duree, pas)
        for gr in (self.g_bat, self.g_w):
            gr.zoome = False
        self.demander_historique()

    def demander_historique(self):
        if self.acces is None or self.etat.connexion == "hors_ligne":
            return
        m = self.maintenant()
        for h in self.histos.values():
            h.demander(m)

    def _histo_recu(self, _h):
        if any(h.en_cours for h in self.histos.values()):
            return
        self.dessiner()

    def dessiner(self):
        m = self.maintenant()
        duree, pas = PERIODES[self.periode]
        bat = self.histos["batterie"].liste()
        conso = self.histos["conso"].liste()
        etats = etats_batterie(bat, conso)
        self.pente = pente_recente(bat, etats, m)
        b = self.etat.valeur("batterie", defaut={})
        self.autonomie.montrer(*textes_autonomie(b, self.pente))
        bat_t, trous = avec_trous(bat, pas)
        etats_t = []
        k = 0
        for t, v in bat_t:
            if v is None:
                etats_t.append(None)
            else:
                etats_t.append(etats[k])
                k += 1
        prevision = None
        if isinstance(b, dict) and _num(b.get("pct")) and self.pente:
            g, r, _mn = self.pente
            if g == "decharge" and r < 0 and b.get("etat") == "decharge":
                prevision = [(m, b["pct"]), (m + b["pct"] / -r * 3600, 0)]
            elif g == "charge" and r > 0 and b.get("etat") == "charge":
                prevision = [(m, b["pct"]), (m + (100 - b["pct"]) / r * 3600, 100)]
        erreur = next((h.erreur for h in self.histos.values() if h.erreur), None)
        self.g_bat.message = erreur or "Aucune donnée sur la période"
        self.g_w.message = erreur or "Aucune mesure de watts sur la période"
        self.g_bat.definir([Serie("Batterie", bat_t, "accent", "%", 0, etats=etats_t, pente=True, prevision=prevision,
                                  couleurs_etats={"en charge": "ok"})],
                           maintenant=m, debut=m - duree, fin=m, ymin=0, ymax=100, trous=trous)
        conso_t, _tr = avec_trous(conso, pas)
        rapl_t, _tr2 = avec_trous(self.histos["rapl"].liste(), pas)
        self.g_w.definir([Serie("Machine (batterie)", conso_t, "accent2", "W", 1, moyenne=True,
                                suffixe="sur batterie"),
                          Serie("Processeur (RAPL)", rapl_t, "accent", "W", 2, aire=False)],
                         maintenant=m, debut=m - duree, fin=m, trous=trous)
        self.nb_courbes += 1


def _poser(etiquette, texte):
    if etiquette.text() != texte:
        etiquette.setText(texte)


class Statistiques(QWidget):
    """Sous-menu « Statistiques » : 30 derniers jours, lus à l'ouverture (6 requêtes), gardés 10 min."""

    def __init__(self, etat, acces, parent=None):
        super().__init__(parent)
        self.etat, self.acces = etat, acces
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        g = cartes.Grille(self)
        self.cartes = {"batterie": CarteVue("Sur batterie", g, 2), "secteur": CarteVue("Sur secteur", g, 2),
                       "conso": CarteVue("Conso moyenne", g, 2), "coupures": CarteVue("Coupures", g, 2),
                       "sante": CarteVue("Santé", g, 2)}
        for i, c in enumerate(self.cartes.values()):
            g.ajouter(c.widget, 0, i)
            c.montrer("—", "", "lecture…", ["", ""])
        # règle 7 : deux courbes continues qui avancent ensemble (zoom / glisser sur l'une déplace l'autre)
        self.carte_jours = cartes.Carte("30 derniers jours")
        self.carte_jours.definir_legende([("niveau", "accent"), ("en charge", "ok"), ("heures sur batterie", "accent2")])
        self.t_niveau = cartes.Texte("Niveau de la batterie", "discret", 12, 600)
        self.carte_jours.corps.addWidget(self.t_niveau)
        self.g_niveau = Graphique(interactif=True, hauteur_min="graph_min", date_bulle=True, largeur_min_s=3 * 3600,
                                  marge_gauche_min=MARGE_AXE)
        self.g_niveau.message = "Statistiques en cours de lecture…"
        self.carte_jours.corps.addWidget(self.g_niveau, 3)
        self.t_jours = cartes.Texte("Heures sur batterie, chaque jour (24 h au plus)", "discret", 12, 600)
        self.carte_jours.corps.addWidget(self.t_jours)
        self.g_jours = Graphique(interactif=True, hauteur_min="graph_min", date_bulle=True, largeur_min_s=3 * 3600,
                                 marge_gauche_min=MARGE_AXE)
        self.g_jours.message = "Statistiques en cours de lecture…"
        self.carte_jours.corps.addWidget(self.g_jours, 2)
        self.g_niveau.vue_changee.connect(self.g_jours.suivre)
        self.g_jours.vue_changee.connect(self.g_niveau.suivre)
        g.ajouter(self.carte_jours, 1, 0, 1, 3)
        self.carte_coupures = cartes.Carte("Coupures du PC", "arret_pc")
        self.coupures = ListeCoupures()
        self.carte_coupures.corps.addWidget(self.coupures, 1)
        g.ajouter(self.carte_coupures, 1, 3, 1, 2)
        for k in range(5):
            g.grille.setColumnStretch(k, 1)
        g.grille.setRowStretch(1, 1)
        lay.addWidget(g, 1)
        self.donnees = {}
        self.attendues = 0
        self.lu_a = None
        self.erreur = None
        self.resultat = None
        self.nb_lectures = 0

    def showEvent(self, ev):
        super().showEvent(ev)
        self.lire()

    def maintenant(self):
        t = self.etat.valeur("t")
        return t if _num(t) else time.time()

    def lire(self, forcer=False):
        if self.acces is None or self.attendues:
            return False
        if not forcer and self.lu_a is not None and time.monotonic() - self.lu_a < STATS_GARDE_S:
            return False
        m = int(self.maintenant())
        de = m - STATS_DUREE_S
        mi = m - STATS_DUREE_S // 2
        self.donnees = {"batterie": [], "conso": [], "rapl": [], "coupures": []}
        self.erreur = None
        demandes = [("batterie", f"/v3/historique?serie=batterie&de={de}&a={mi}&pas={STATS_PAS}"),
                    ("batterie", f"/v3/historique?serie=batterie&de={mi}&a={m}&pas={STATS_PAS}"),
                    ("conso", f"/v3/historique?serie=conso&de={de}&a={mi}&pas={STATS_PAS}"),
                    ("conso", f"/v3/historique?serie=conso&de={mi}&a={m}&pas={STATS_PAS}"),
                    ("rapl", f"/v3/historique?serie=rapl&de={de}&a={m}&pas=3600"),
                    ("coupures", f"/v3/evenements?type=arret_pc&de={de}&a={m}&n=500")]
        self.attendues = len(demandes)
        self.nb_lectures += 1
        for cle, chemin in demandes:
            self.acces.lire(chemin, lambda code, d, err, c=cle: self._recu(c, code, d, err))
        return True

    def _recu(self, cle, code, d, erreur):
        self.attendues -= 1
        if code == 200 and isinstance(d, dict):
            if cle == "coupures":
                self.donnees["coupures"] += d.get("evenements") or []
            else:
                self.donnees[cle] += list(zip(d.get("t") or [], d.get("v") or []))
        else:
            self.erreur = (d.get("erreur") if isinstance(d, dict) else None) or erreur or f"code {code}"
        if self.attendues == 0:
            self.lu_a = time.monotonic()
            self.montrer()

    def montrer(self):
        m = self.maintenant()
        s = stats_mois(sorted(set(self.donnees["batterie"])), sorted(set(self.donnees["conso"])),
                       self.donnees["rapl"], self.donnees["coupures"], m)
        self.resultat = s
        duree = STATS_DUREE_S
        pct = (lambda x: f"{nombre(100 * x / s['mesure_s'], 0)} % du temps mesuré" if s["mesure_s"] else "—")
        self.cartes["batterie"].montrer(*heures(s["batterie_s"]).split(" "), "≈ 30 derniers jours",
                                        [pct(s["batterie_s"]), f"Sans relevé : {heures(s['eteint_s'])}"])
        self.cartes["secteur"].montrer(*heures(s["secteur_s"]).split(" "), "≈ 30 derniers jours",
                                       [pct(s["secteur_s"]), f"Mesuré : {heures(s['mesure_s'])} sur "
                                                            f"{heures(duree)}"])
        self.cartes["conso"].montrer(nombre(s["conso_moy_w"], 1), "W", "Machine, sur batterie",
                                     [f"RAPL : {nombre(s['rapl_moy_w'], 2)} W en moyenne",
                                      "processeur seul" if s["rapl_moy_w"] is not None else ""])
        n = len(s["coupures"])
        self.cartes["coupures"].montrer(str(n), "", "Arrêts du PC",
                                        [f"dont {s['voulues']} voulues" if n else "Aucune coupure",
                                         f"Dernière : {time.strftime('%d/%m %H:%M', time.localtime(s['coupures'][0]['t']))}"
                                         if n else ""])
        b = self.etat.valeur("batterie", defaut={})
        b = b if isinstance(b, dict) else {}
        self.cartes["sante"].montrer(nombre(b.get("sante_pct")), "%", "Capacité / neuve",
                                     [f"{nombre(b.get('cycles'))} cycles de charge",
                                      f"Pleine : {nombre(b.get('pleine_wh'), 1)} Wh"])
        msg = f"Historique indisponible : {self.erreur}" if self.erreur else None
        self.g_niveau.message = msg or "Aucun relevé de la batterie sur 30 jours"
        self.g_jours.message = msg or "Aucun relevé sur 30 jours"
        bat = sorted({t: v for t, v in self.donnees["batterie"] if _num(t) and _num(v)}.items())
        etats = etats_batterie(bat, sorted(set(self.donnees["conso"])))
        bat_t, trous = avec_trous(bat, STATS_PAS)
        etats_t, k = [], 0
        for _t, v in bat_t:
            if v is None:
                etats_t.append(None)
            else:
                etats_t.append(etats[k])
                k += 1
        self.g_niveau.definir([Serie("Batterie", bat_t, "accent", "%", 0, etats=etats_t,
                                     couleurs_etats={"en charge": "ok"}, forme={"pale": "lisse", "vif": "ligne"})],
                              maintenant=m, debut=m - duree, fin=m, ymin=0, ymax=100, trous=trous)
        jours = s["par_jour"]
        en_cours = s.get("jour_en_cours")
        etats_j = [JOUR_EN_COURS if t == en_cours else "" for t, _h in jours]   # C3 : aujourd'hui, partiel
        self.g_jours.definir([Serie("Sur batterie", jours, "accent2", "h", 1, forme={"pale": "lisse", "vif": "ligne"},
                                    aire=True, suffixe="ce jour-là", moyenne=True, texte_moyenne="moyenne",
                                    etats=etats_j)],
                             maintenant=m, debut=m - duree, fin=m, ymin=0, ymax=HEURES_JOUR_MAX)
        self.coupures.definir(s["coupures"])


# ================================================================================================ charge (J16 lot A)
# Charge du PC serveur pilotée par la prise Shelly (départ ~/Projet/monitoring/working/jalons/J16_charge/depart.md ;
# contrat : relais tension_servs/work/j16/tension_servs/monitoring_v3_charge.py, GET / POST /v3/charge).
#
# Besoin (Louis, besoins_louis.md point 36 + ajout du 30/12) : dans l'onglet Batterie, voir si la prise charge le PC
# (allumée / éteinte, watts), depuis quand c'est lu, si elle se rallumera seule, le mode (automatique entre X et Y %,
# charge forcée, coupure demandée), ce qui va se passer ensuite et ce qui cloche ; pouvoir « Charger », « Couper »,
# revenir en « Automatique » ; régler les seuils (Réglages) ; le tout depuis le lycée, sur un partage de connexion lent.
# Ce qui ne doit jamais arriver : un état supposé montré comme lu ; un double-clic ou un rejeu qui fait deux ordres ;
# une coupure en un seul clic ; un refus du relais maquillé ; un bouton qui bouge ou change de sens sous la souris ;
# des données dépensées quand Louis ne regarde pas.
# Règles toujours vraies :
#   1. L'état affiché est celui LU (GET /v3/charge) ; après un geste, la carte relit le GET et montre la réponse du
#      relais telle quelle (message, 400, 409…), jamais l'effet espéré.
#   2. Un geste = UN id d'intention, tiré au geste et gardé pour tous ses envois : les nouveaux essais après une panne
#      réseau, et le même geste recliqué après un échec réseau, portent le même id (le relais rejoue sans effet).
#      Une seule demande d'ordre en vol (requetes.Acces, clé « charge_ordre ») ; les 3 boutons sont grisés pendant.
#   3. Trois boutons à place et largeur fixes (Charger, Couper, Automatique), jamais renommés : grisés avec la raison
#      en infobulle quand ils ne servent à rien. « Couper » ouvre une confirmation dans une place RÉSERVÉE dessous
#      (« Confirmer », « Annuler »), qui ne recouvre aucun des trois ; « Couper » est grisé pendant la confirmation :
#      le 2e clic d'un double-clic tombe sur un bouton inactif (0 ordre). Aucun délai pour masquer un double-clic.
#   4. Rien ne bouge sous la souris : chaque ligne de texte a une hauteur fixe (coupée « … », texte complet en
#      infobulle) ; la confirmation et le message ont leur place réservée.
#   5. Économe : /v3/charge est lu toutes les 10 s seulement quand la carte est affichée (60 s quand la Vue
#      d'ensemble est affichée, pour sa pastille « Charge »), au plus une lecture en vol, rien fenêtre réduite.
# Architecture retenue : UN objet sans dessin (SuiviCharge) possède l'état lu et le geste en cours ; la carte, la
# carte des seuils (Réglages) et la pastille de la Vue l'écoutent (une seule source, un seul endroit qui envoie).
# Comparé à : chaque page lit et envoie elle-même (rejeté : deux états, deux ids pour un même geste, lectures en
# double) ; bouton unique Charger / Couper qui bascule (rejeté : règle 3, le 2e clic ferait l'inverse) ;
# état « optimiste » mis à jour au clic (rejeté : règle 1, départ J16 « jamais supposé »).
CHARGE_PERIODE_MS = 10_000           # carte affichée
CHARGE_PERIODE_VUE_MS = 60_000       # Vue d'ensemble affichée (pastille)
CHARGE_ESSAIS = 3                    # envois d'un même geste (même id) si le réseau ne répond pas
CHARGE_REESSAIS_MS = (2000, 5000)
CHARGE_BAS_MAX, CHARGE_ECART_MIN = 80, 5   # bornes du relais (charge.py) quand le GET ne les publie pas
CHARGE_SEUILS_DEFAUT = {"bas": 5, "haut": 95}
CHARGE_ACTIONS = (("charger", "Charger"), ("couper", "Couper"), ("auto", "Automatique"))
CHARGE_TEXTES_CONFIRMER = ("Confirmer", "Annuler")
CHARGE_LIGNES_ALERTES = 2


ECHEC_GARDE_S = 120                  # un id gardé après un échec réseau expire au bout de 2 min


def rev_de(d):
    i = d.get("intention") if isinstance(d, dict) else None
    return i.get("rev") if isinstance(i, dict) else None


def _ent(x):
    return isinstance(x, int) and not isinstance(x, bool)


def nouvel_id():
    """Id d'intention (6 à 64 caractères [A-Za-z0-9_.:-], contrat charge.RE_ID)."""
    return "app-" + uuid.uuid4().hex[:20]


def bornes_seuils(d):
    """(bas_min, bas_max, ecart_min) : bornes publiées par le relais, sinon celles de charge.py."""
    d = d if isinstance(d, dict) else {}
    bas_min = d.get("seuil_bas_min") if _ent(d.get("seuil_bas_min")) else CHARGE_SEUILS_DEFAUT["bas"]
    bas_max = d.get("seuil_bas_max") if _ent(d.get("seuil_bas_max")) else CHARGE_BAS_MAX
    ecart = d.get("ecart_min") if _ent(d.get("ecart_min")) else CHARGE_ECART_MIN
    return bas_min, bas_max, ecart


def seuils_de(d):
    s = (d or {}).get("seuils") if isinstance(d, dict) else None
    if isinstance(s, dict) and _ent(s.get("bas")) and _ent(s.get("haut")):
        return {"bas": s["bas"], "haut": s["haut"]}
    return dict(CHARGE_SEUILS_DEFAUT)


def mode_txt(mode, s):
    """Texte court (colonne de 200 px) : « Auto 5 – 95 % », « Charge forcée », « Coupure (reprise à 5 %) »."""
    if mode == "charger":
        return "Charge forcée"
    if mode == "couper":
        return f"Coupure (reprise à {s['bas']} %)"
    if mode == "auto":
        return f"Auto {s['bas']} – {s['haut']} %"
    return "Mode inconnu"


def minuterie_txt(prise, ecoule_s=0.0):
    """« Rallumage seul : 14 min » (prise éteinte, minuterie de la prise) ; ecoule_s = temps depuis la lecture.
    La forme de « minuterie » est celle de charge.resume_prise (le type peut manquer : lu sans timer_type)."""
    p = prise if isinstance(prise, dict) else {}
    m = p.get("minuterie") if isinstance(p.get("minuterie"), dict) else None
    if p.get("joignable") is False:
        return "Minuterie : inconnue"
    if m is None or not _num(m.get("reste_s")):
        return "Pas de rallumage seul" if p.get("allumee") is False else "Aucune minuterie"
    reste = max(0.0, m["reste_s"] - max(0.0, ecoule_s))
    quand = duree_txt(reste) if reste >= 1 else "maintenant"
    if p.get("allumee") is False:
        return f"Rallumage seul : {quand}"
    return f"Bascule seule : {quand}"


def lu_txt(d, en_ligne=True, recu_t=None, ecoule_s=0.0, echec_t=None):
    """Âge RÉEL de la lecture de la prise (lu_il_y_a_s + temps écoulé depuis la réception) ; une lecture qui échoue
    alors que l'appli est en ligne est dite (« dernière lecture échouée à HH:MM »)."""
    p = d.get("prise") if isinstance(d, dict) and isinstance(d.get("prise"), dict) else {}
    if not en_ligne and recu_t:
        return "Hors ligne · reçu à " + time.strftime("%H:%M:%S", time.localtime(recu_t))
    if p.get("joignable") is False:
        t = "Prise injoignable"
    else:
        age = p.get("lu_il_y_a_s")
        qui = " (relais)" if p.get("source_lecture") == "relais" else ""
        t = f"Lu{qui} il y a {duree_txt(max(0, age) + max(0.0, ecoule_s))}" if _num(age) else f"Lu{qui} : heure ?"
    if echec_t:
        t += " · dernière lecture échouée à " + time.strftime("%H:%M", time.localtime(echec_t))
    return t


def etiquette_prise(p):
    """(texte, ton) de la pilule d'état."""
    p = p if isinstance(p, dict) else {}
    if p.get("joignable") is False:
        return "Injoignable", "danger"
    if p.get("allumee") is True:
        return "Allumée", "ok"
    if p.get("allumee") is False:
        return "Éteinte", "eteint" if isinstance(p.get("minuterie"), dict) else "attention"
    return "—", "neutre"


def textes_charge(d, en_ligne=True, recu_t=None, ecoule_s=0.0, echec_t=None):
    """Ce que montre la carte, à partir d'une réponse 200 de GET /v3/charge (sans Qt : testé seul)."""
    d = d if isinstance(d, dict) else {}
    p = d.get("prise") if isinstance(d.get("prise"), dict) else {}
    s = seuils_de(d)
    intention = d.get("intention") if isinstance(d.get("intention"), dict) else {}
    mode = intention.get("mode")
    service = d.get("service") if isinstance(d.get("service"), dict) else {}
    w = p.get("w")
    puissance = f"{nombre(w, 1)} W" if _num(w) and p.get("joignable") is not False else "— W"
    m = mode_txt(mode, s)
    eff = d.get("mode_effectif")
    if eff in ("auto", "charger", "couper") and eff != mode:
        m += " · appliqué : " + {"auto": "auto", "charger": "charge", "couper": "coupure"}[eff]
    if service.get("actif") is False:
        m += " · service arrêté"
    pa = d.get("prochaine_action")
    prochaine = ("Ensuite : " + pa) if isinstance(pa, str) and pa else \
        ("Ensuite : rien (service de charge arrêté, aucune décision)" if service.get("actif") is False
         else "Ensuite : —")
    b = d.get("batterie") if isinstance(d.get("batterie"), dict) else {}
    alertes = [a for a in (d.get("alertes") or []) if isinstance(a, str) and a]
    return {"puissance": puissance, "etiquette": etiquette_prise(p), "lu": lu_txt(d, en_ligne, recu_t, ecoule_s, echec_t),
            "minuterie": minuterie_txt(p, ecoule_s), "mode": m, "prochaine": prochaine, "alertes": alertes,
            "batterie": f"Batterie {nombre(b.get('pct'))} %" if _num(b.get("pct")) else "Batterie —"}


def raisons_boutons(d, en_ligne=True, indispo=None, occupe=False, confirmation=False):
    """{action: None (actif) ou raison du gris} pour Charger / Couper / Automatique (sans Qt)."""
    commun = None
    if not en_ligne:
        commun = "Hors ligne : aucun ordre possible."
    elif indispo:
        commun = indispo
    elif not isinstance(d, dict):
        commun = "État de la charge pas encore lu."
    elif occupe:
        commun = "Envoi en cours : attendre la réponse du relais."
    if commun:
        return {a: commun for a, _t in CHARGE_ACTIONS}
    if confirmation:
        r = "Confirmer ou annuler la coupure d'abord (dessous)."
        return {"charger": r, "couper": "Confirmation ouverte : « Confirmer » ou « Annuler » dessous.", "auto": r}
    s = seuils_de(d)
    mode = (d.get("intention") or {}).get("mode") if isinstance(d.get("intention"), dict) else None
    pct = (d.get("batterie") or {}).get("pct") if isinstance(d.get("batterie"), dict) else None
    res = {"charger": None, "couper": None, "auto": None}
    if mode == "charger":
        res["charger"] = "Déjà en charge forcée."
    if mode == "couper":
        res["couper"] = "Coupure déjà demandée."
    elif not _num(pct):
        res["couper"] = "Niveau de batterie inconnu : le relais refuserait (la prise reste allumée)."
    elif pct <= s["bas"]:
        res["couper"] = (f"Batterie à {nombre(pct)} %, au seuil bas ({s['bas']} %) ou dessous : la prise reste "
                         "allumée tant que la batterie n'est pas remontée.")
    if mode == "auto":
        res["auto"] = f"Déjà en automatique (coupure à {s['haut']} %, relance à {s['bas']} %)."
    return res


def bulles_actives(d):
    s = seuils_de(d)
    return {"charger": "Forcer la charge : prise allumée jusqu'à nouvel ordre.",
            "couper": (f"Couper la charge (confirmation demandée). Reprise forcée à {s['bas']} % ; la prise se "
                       "rallume aussi d'elle-même 15 min au plus après la dernière nouvelle du service."),
            "auto": f"Revenir en automatique : coupure à {s['haut']} %, relance à {s['bas']} %."}


def alertes_charge(code, d):
    """[(texte, gravité ou None)] des alertes de charge pour la Vue (vide si rien à signaler ou route absente : 404).
    Gravité : celle du relais (« alertes_detail », J6, même ordre que « alertes ») ; None = relais plus ancien sans
    ce champ : alertes_vue la déduit alors des motifs GRAVES_CHARGE (repli)."""
    if code == 200 and isinstance(d, dict):
        textes = [a for a in (d.get("alertes") or []) if isinstance(a, str) and a]
        det = d.get("alertes_detail")
        if isinstance(det, list) and all(isinstance(x, dict) and isinstance(x.get("texte"), str) for x in det):
            return [(x["texte"], x.get("gravite") if x.get("gravite") in ("grave", "mineur") else None)
                    for x in det if x["texte"]]
        return [(t, None) for t in textes]
    if code in (403, 500, 502, 503):
        return [(f"charge pilotée indisponible ({(d or {}).get('erreur') or code})", "mineur")]
    return []


# Les deux seuls cas où le PC peut s'éteindre faute de charge (décision de l'engineer, verdict v1) : GRAVES (notifiés).
# Depuis J6 le relais donne la gravité (alertes_detail) ; ces motifs ne servent qu'en REPLI (relais plus ancien).
GRAVES_CHARGE = (("sans_filet", re.compile(r"^Prise éteinte SANS rallumage automatique")),
                 ("bas_eteinte", re.compile(r"^Batterie à \d+ % et prise éteinte")))


def gravite_charge(texte):
    for cle, motif in GRAVES_CHARGE:
        if motif.search(texte or ""):
            return cle
    return None


def alertes_triees(d):
    """[(texte, grave)] des alertes d'une réponse 200 de GET /v3/charge, GRAVES D'ABORD (C5, 🟠 2), ordre du relais
    gardé à gravité égale. Gravité : celle du relais (alertes_detail), sinon les motifs GRAVES_CHARGE (repli)."""
    res = [(t, g == "grave" or (g is None and gravite_charge(t) is not None)) for t, g in alertes_charge(200, d)]
    return [x for x in res if x[1]] + [x for x in res if not x[1]]


def alertes_vue(alertes):
    """Alertes de la Vue : une GRAVE (notifiée) par alerte grave ; toutes les autres en UNE pastille mineure
    « Charge : … (+N) ». `alertes` : [(texte, gravité ou None)] (alertes_charge) ou [texte] ; gravité None = repli
    sur les motifs GRAVES_CHARGE (relais sans « alertes_detail »)."""
    res, mineures = [], []
    for a in alertes or []:
        t, g = (a, None) if isinstance(a, str) else (a[0], a[1])
        motif = gravite_charge(t)
        if g is None:
            g = "grave" if motif else "mineur"
        if g == "grave":
            res.append(Alerte("grave", "charge:" + (motif or t[:40]), "Charge : " + t, "batterie", {"vue": "apercu"}))
        else:
            mineures.append(t)
    if mineures:
        t = "Charge : " + mineures[0][:1].lower() + mineures[0][1:]
        if len(mineures) > 1:
            t += f" (+{len(mineures) - 1})"
        res.append(Alerte("mineur", "charge", t, "batterie", {"vue": "apercu"}))
    return res


class SuiviCharge(QObject):
    """LA source de l'état de charge dans l'appli : lit GET /v3/charge, envoie les gestes (POST, id stable).

    abonner(widget, periode_ms) : lu toutes les `periode_ms` tant qu'un abonné est visible (la plus courte gagne),
    et dès qu'il apparaît si la dernière lecture date ; periode_ms=None : lu à l'apparition seulement (Réglages).
    envoyer(genre, corps) -> False si un geste est déjà en cours (rien n'est envoyé)."""
    change = Signal()
    alertes_changees = Signal(list)

    def __init__(self, acces, etat=None, parent=None, horloge=time.monotonic):
        super().__init__(parent)
        self.acces, self.etat, self.horloge = acces, etat, horloge
        self.donnees = None            # dernière réponse 200 du GET
        self.code = None               # code de la dernière lecture (0 = relais injoignable)
        self.erreur = None
        self.recu_m = None             # horloge (monotone) de la dernière réponse 200
        self.recu_t = None             # heure murale de la dernière réponse 200
        self.geste = None              # {"genre", "id", "corps", "essai"} : un seul à la fois
        self.dernier_echec = None      # {"id", "corps", "rev", "t"} : geste sans réponse (réseau) : recliqué = même
        #                                id, TANT QUE le rev lu n'a pas changé et moins de ECHEC_GARDE_S (verdict v1)
        self.echec_t = None            # heure murale de la dernière lecture échouée (0 / 401), None après un 200
        self.resultat = None           # {"genre", "code", "texte", "role", "rev"} du dernier geste
        self.alertes = []
        self.abonnes = {}
        self.nb_lectures = 0
        self.nb_envois = 0
        self._minuteur = QTimer(self)
        self._minuteur.timeout.connect(self._tic)
        self._reessai = QTimer(self)
        self._reessai.setSingleShot(True)
        self._reessai.timeout.connect(self._poster)
        if etat is not None:
            etat.connexion_change.connect(self._sur_connexion)

    # ---- lecture
    def en_ligne(self):
        return self.etat is None or self.etat.connexion == "en_ligne"

    def indisponible(self):
        """Raison pour laquelle la route manque (relais sans /v3/charge, module en panne) ; None sinon."""
        if self.code in (None, 0, 200, 401):
            return None
        return f"Charge pilotée indisponible sur ce relais ({self.code} : {self.erreur or 'refus'})."

    def abonner(self, widget, periode_ms):
        if widget in self.abonnes:
            self.abonnes[widget] = periode_ms
        else:
            self.abonnes[widget] = periode_ms
            widget.installEventFilter(self)
        self._regler()
        if widget.isVisible():
            self.lire_si_vieux(periode_ms)

    def eventFilter(self, obj, e):
        t = e.type()
        if obj in self.abonnes and t in (QEvent.Type.Show, QEvent.Type.Hide):
            self._regler()
            if t == QEvent.Type.Show:
                self.lire_si_vieux(self.abonnes[obj])
        return False

    def _visibles(self):
        res = []
        for w, p in list(self.abonnes.items()):
            try:
                if w.isVisible():
                    res.append(p)
            except RuntimeError:          # widget détruit
                self.abonnes.pop(w, None)
        return res

    def _regler(self):
        periodes = [p for p in self._visibles() if p]
        if not periodes:
            self._minuteur.stop()
            return
        p = min(periodes)
        if not self._minuteur.isActive() or self._minuteur.interval() != p:
            self._minuteur.start(p)

    def lire_si_vieux(self, periode_ms=None):
        age = None if self.recu_m is None else self.horloge() - self.recu_m
        if age is None or periode_ms is None or age * 1000 >= periode_ms / 2:
            self.lire()

    def _tic(self):
        if self._visibles() and not _reduite(self.abonnes):
            self.lire()

    def lire(self):
        if self.acces is None or not self.en_ligne():
            return False
        n = self.acces.lire("/v3/charge", self._recu, cle="charge_lire")
        if n is not None:
            self.nb_lectures += 1
        return n is not None

    def _recu(self, code, d, erreur):
        code, d = en_dict(code, d, erreur)
        self.code = code
        if code == 200:
            self.donnees, self.erreur, self.echec_t = d, None, None
            self.recu_m, self.recu_t = self.horloge(), time.time()
            e = self.dernier_echec
            if e is not None and rev_de(d) != e["rev"]:
                self.dernier_echec = None   # l'intention a changé (ce geste arrivé, ou un autre) : l'id ne sert plus
        else:
            self.erreur = d.get("erreur") or f"code {code}"
            if code in (0, 401):
                self.echec_t = time.time()  # les dernières données restent, avec leur âge réel et l'échec dit
            else:
                self.donnees = None         # route absente ou en panne : plus rien de lu n'est montré comme vrai
        a = alertes_charge(code, d) if code not in (0, 401) else self.alertes
        if a != self.alertes:
            self.alertes = a
            self.alertes_changees.emit(list(a))
        self.change.emit()

    def _sur_connexion(self):
        if self.en_ligne() and self._visibles():
            self.lire()
        self.change.emit()

    def ecoule_s(self):
        return 0.0 if self.recu_m is None else max(0.0, self.horloge() - self.recu_m)

    # ---- gestes (règle 2)
    def occupe(self):
        return self.geste is not None

    def envoyer(self, genre, corps):
        if self.geste is not None or self.acces is None:
            return False
        e = self.dernier_echec
        if e is not None and self.horloge() - e["t"] > ECHEC_GARDE_S:
            e = self.dernier_echec = None
        ident = e["id"] if e is not None and e["corps"] == corps else nouvel_id()
        self.geste = {"genre": genre, "id": ident, "corps": dict(corps), "essai": 1}
        self.resultat = {"genre": genre, "code": None, "texte": "Envoi au relais…", "role": "doux", "rev": None}
        self._poster()
        self.change.emit()
        return True

    def _poster(self):
        g = self.geste
        if g is None:
            return
        corps = dict(g["corps"], id=g["id"])
        n = self.acces.envoyer("/v3/charge", corps, self._recu_geste, cle="charge_ordre")
        if n is None:                       # un envoi précédent du même geste est encore en vol : on l'attend
            self._reessai.start(CHARGE_REESSAIS_MS[0])
            return
        self.nb_envois += 1

    def _recu_geste(self, code, d, erreur):
        code, d = en_dict(code, d, erreur)
        g = self.geste
        if g is None:
            return
        if code == 0 and g["essai"] < CHARGE_ESSAIS:
            delai = CHARGE_REESSAIS_MS[min(g["essai"] - 1, len(CHARGE_REESSAIS_MS) - 1)]
            g["essai"] += 1
            self.resultat = {"genre": g["genre"], "code": 0, "role": "att_txt", "rev": None,
                             "texte": f"Pas de réponse du relais ({d.get('erreur') or 'réseau'}) : nouvel essai "
                                      f"{g['essai']}/{CHARGE_ESSAIS} du MÊME ordre (aucun doublon possible)…"}
            self._reessai.start(delai)
            self.change.emit()
            return
        self.geste = None
        if code == 0:
            self.dernier_echec = {"id": g["id"], "corps": g["corps"], "rev": rev_de(self.donnees),
                                  "t": self.horloge()}
            texte = (f"{d.get('erreur') or 'Relais injoignable.'} L'ordre n'est peut-être pas arrivé : recliquer "
                     "renvoie le MÊME ordre (aucun doublon).")
            self.resultat = {"genre": g["genre"], "code": 0, "texte": texte, "role": "danger_txt", "rev": None}
        elif code == 200:
            self.dernier_echec = None
            texte = d.get("message") or "Ordre déposé."
            if d.get("rejoue"):
                texte += " (déjà reçu : rejeu sans effet)"
            self.resultat = {"genre": g["genre"], "code": 200, "texte": texte, "role": "ok_txt", "rev": d.get("rev")}
        else:
            self.dernier_echec = None
            self.resultat = {"genre": g["genre"], "code": code, "role": "danger_txt", "rev": None,
                             "texte": d.get("erreur") or d.get("message") or f"Le relais a répondu {code}."}
        self.lire()                         # règle 1 : on montre l'état relu, jamais l'effet espéré
        self.change.emit()

    def arreter(self):
        self._minuteur.stop()
        self._reessai.stop()


def _reduite(abonnes):
    for w in abonnes:
        try:
            win = w.window()
        except RuntimeError:
            continue
        if win is not None and bool(win.windowState() & Qt.WindowState.WindowMinimized):
            return True
    return False


class TexteBorne(QWidget):
    """Texte de N lignes au plus, à HAUTEUR FIXE (règle 4) : coupé par « … » sur la dernière ligne, texte complet
    en infobulle quand il est coupé. Dessiné (pas de sélection possible), repeint seulement s'il change."""

    def __init__(self, lignes=1, role="doux", px=12.5, graisse=500, famille="texte", parent=None, droite=False):
        super().__init__(parent)
        self.n, self.role, self.px, self.graisse, self.famille = lignes, role, px, graisse, famille
        self.droite = droite
        self._t = ""
        self.coupe = False
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        theme.coller(self, self._theme)
        self._theme()

    def _theme(self, *_a):
        self.f = theme.police(self.famille, self.px, self.graisse)
        self.fm = QFontMetricsF(self.f)
        self.setFixedHeight(int(round(self.n * self.fm.lineSpacing())) + 1)
        self.update()

    def text(self):
        return self._t

    def setText(self, t):
        t = t or ""
        if t != self._t:
            self._t = t
            self._bulle()
            self.update()

    def definir_role(self, role):
        if role != self.role:
            self.role = role
            self.update()

    def lignes(self, largeur=None):
        """Lignes affichées (coupure aux mots ; la dernière finit par « … » si le texte ne tient pas)."""
        w = max(10.0, float(largeur if largeur is not None else self.width()))
        fm = self.fm
        mots = []
        for i, para in enumerate(self._t.split("\n")):
            if i:
                mots.append("\n")
            mots += para.split(" ")
        res, cour = [], ""
        k = 0
        while k < len(mots) and len(res) < self.n:
            m = mots[k]
            if m == "\n":
                res.append(cour)
                cour = ""
                k += 1
                continue
            essai = (cour + " " + m) if cour else m
            if fm.horizontalAdvance(essai) <= w or not cour:
                cour = essai
                k += 1
            else:
                res.append(cour)
                cour = ""
        reste = k < len(mots)
        if cour and len(res) < self.n:
            res.append(cour)
        elif cour:
            reste = True
        if reste and res:
            fin = res[-1] + " " + " ".join(x for x in mots[k:] if x != "\n")
            res[-1] = fm.elidedText(fin + " …", Qt.TextElideMode.ElideRight, w)
        res = [fm.elidedText(r, Qt.TextElideMode.ElideRight, w) if fm.horizontalAdvance(r) > w else r for r in res]
        self.coupe = reste or any(r.endswith("…") for r in res)
        return res

    def _bulle(self):
        self.lignes()
        b = self._t if self.coupe else ""
        if self.toolTip() != b:
            self.setToolTip(b)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._bulle()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self.f)
        p.setPen(theme.c(self.role))
        h = self.fm.lineSpacing()
        for i, ligne in enumerate(self.lignes()):
            p.drawText(QRectF(0, i * h, self.width(), h), theme.AL_D if self.droite else theme.AL_G, ligne)
        p.end()


class LignesAlertes(TexteBorne):
    """Alertes de la carte Charge, N lignes à HAUTEUR FIXE (C5, 🟠 2). Règle : une alerte grave n'est jamais cachée
    derrière une mineure. Les alertes arrivent triées (graves d'abord : alertes_triees) ; une seule alerte peut
    prendre les N lignes ; à partir de deux, UNE ligne par alerte (coupée « … »), et la dernière ligne finit par
    « (+K) » quand K alertes ne tiennent pas (le « (+K) » est réservé avant la coupe : il se voit toujours).
    Liste complète en infobulle dès que quelque chose est coupé ou caché. Couleur par ligne : grave = danger."""

    def __init__(self, lignes=2, parent=None):
        super().__init__(lignes, "att_txt", 12.5, 600, parent=parent)
        self.alertes = []

    def poser(self, alertes, vide="Aucune alerte"):
        """alertes : [(texte, grave)] dans l'ordre d'affichage ; vide : texte quand il n'y en a aucune."""
        alertes = [(t, bool(g)) for t, g in alertes]
        texte = "\n".join("⚠ " + t for t, _g in alertes) if alertes else (vide or "")
        if alertes == self.alertes and texte == self._t:
            return
        self.alertes = alertes
        self.role = "danger_txt" if any(g for _t, g in alertes) else ("att_txt" if alertes else "doux")
        self._t = texte
        self._bulle()
        self.update()

    def lignes_roles(self, largeur=None):
        """[(ligne affichée, rôle)]."""
        al = self.alertes
        if len(al) < 2:
            r = self.role
            return [(x, r) for x in TexteBorne.lignes(self, largeur)]
        w = max(10.0, float(largeur if largeur is not None else self.width()))
        fm = self.fm
        montrees = al[:self.n]
        caches = len(al) - len(montrees)
        res, coupe = [], caches > 0
        for i, (t, g) in enumerate(montrees):
            ligne = "⚠ " + t
            suffixe = f" (+{caches})" if caches and i == len(montrees) - 1 else ""
            place = w - (fm.horizontalAdvance(suffixe) if suffixe else 0.0)
            if fm.horizontalAdvance(ligne) > place:
                ligne = fm.elidedText(ligne, Qt.TextElideMode.ElideRight, max(10.0, place))
                coupe = True
            res.append((ligne + suffixe, "danger_txt" if g else "att_txt"))
        self.coupe = coupe
        return res

    def lignes(self, largeur=None):
        return [x for x, _r in self.lignes_roles(largeur)]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self.f)
        h = self.fm.lineSpacing()
        for i, (ligne, role) in enumerate(self.lignes_roles()):
            p.setPen(theme.c(role))
            p.drawText(QRectF(0, i * h, self.width(), h), theme.AL_G, ligne)
        p.end()


def _poser_bouton(b, actif, bulle):
    if b.isEnabled() != actif:
        b.setEnabled(actif)
    if b.toolTip() != bulle:
        b.setToolTip(bulle)


class CarteCharge(cartes.Carte):
    """Carte « Charge » de l'Aperçu (2 colonnes de la grille, sous « Ce qui consomme »), chaque élément à hauteur
    fixe. En haut à gauche, les textes : watts + pilule d'état ; depuis quand c'est lu ; minuterie de la prise ;
    mode ; prochaine action (2 lignes) ; alertes (2 lignes, graves d'abord). En haut à droite, les 3 boutons en
    colonne (Charger, Couper, Automatique), puis, dans la même colonne, la place réservée de la confirmation
    (« Confirmer », « Annuler » : jamais sur un des 3 boutons). Dessous, sur toute la largeur, le message du dernier
    geste (2 lignes). Hauteur minimale respectée : l'Aperçu défile plutôt que de l'écraser (C5)."""
    LARGEUR_TEXTES_MIN = 200

    def __init__(self, suivi, parent=None):
        super().__init__("Charge", "prise Shelly", parent)
        self.suivi = suivi
        self.confirmation = False
        c = self.corps
        dessus = QHBoxLayout()
        dessus.setSpacing(14)
        textes = QVBoxLayout()
        textes.setSpacing(theme.m("carte_gap") - 3)
        haut = QHBoxLayout()
        haut.setSpacing(10)
        self.puissance = cartes.TexteLeger("— W", "texte", 20, 700, "mono")
        self.pilule = cartes.Etiquette("—")
        haut.addWidget(self.puissance, 1)
        haut.addWidget(self.pilule, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        textes.addLayout(haut)
        self.lu = TexteBorne(1, "doux", 12.5)
        self.minuterie = TexteBorne(1, "texte", 13, 600)
        self.mode = TexteBorne(1, "texte", 13, 600)
        self.prochaine = TexteBorne(2, "doux", 12.5)
        self.alertes = LignesAlertes(CHARGE_LIGNES_ALERTES)
        for w in (self.lu, self.minuterie, self.mode, self.prochaine, self.alertes):
            textes.addWidget(w)
        dessus.addLayout(textes, 1)
        # les 3 boutons : colonne fixe à droite (règle 3)
        self.zone_boutons = QWidget()
        self.zone_boutons.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        gb = QVBoxLayout(self.zone_boutons)
        gb.setContentsMargins(0, 0, 0, 0)
        self.colonne = gb
        self.boutons = {}
        for a, t in CHARGE_ACTIONS:
            b = cartes.Bouton(t, "danger" if a == "couper" else "")
            b.clicked.connect(lambda _=False, a=a: self.clic(a))
            self.boutons[a] = b
            gb.addWidget(b)
        # C5 (J6) : confirmation dans la MÊME colonne, place réservée sous « Automatique » (jamais sur un des 3
        # boutons : le 2e clic d'un double-clic sur Couper retombe sur Couper, grisé). Près de Couper : visible avec
        # lui, même quand l'Aperçu défile (fenêtre basse). La carte y gagne la hauteur d'une rangée de boutons.
        self.zone_confirmer = QWidget()
        self.zone_confirmer.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lc = QVBoxLayout(self.zone_confirmer)
        lc.setContentsMargins(0, 0, 0, 0)
        lc.setSpacing(8)
        self.b_confirmer = cartes.Bouton("Confirmer", "danger")
        self.b_annuler = cartes.Bouton("Annuler")
        self.b_confirmer.clicked.connect(self.clic_confirmer)
        self.b_annuler.clicked.connect(self.annuler_confirmation)
        for b in (self.b_confirmer, self.b_annuler):
            sp = b.sizePolicy()
            sp.setRetainSizeWhenHidden(True)
            b.setSizePolicy(sp)
            b.hide()
            lc.addWidget(b)
        gb.addWidget(self.zone_confirmer)
        gb.addStretch(1)
        dessus.addWidget(self.zone_boutons, 0, Qt.AlignmentFlag.AlignTop)
        c.addLayout(dessus)
        self.message = TexteBorne(2, "doux", 12.5)
        c.addWidget(self.message)
        c.addStretch(1)
        self._minuteur_confirm = QTimer(self)
        self._minuteur_confirm.setSingleShot(True)
        self._minuteur_confirm.timeout.connect(self.annuler_confirmation)
        self.nb_maj = 0
        suivi.change.connect(self.maj)
        theme.coller(self, self._largeurs)
        self._largeurs()
        self.maj()

    def _largeurs(self, *_a):
        """Une largeur par sorte de bouton, quel que soit le texte (vif = police mono, plus large) : rien ne bouge."""
        fm = QFontMetrics(cartes.police_bouton())   # LA police des boutons (gardée par cartes.Bouton, C5 v3)

        def larg(textes):
            return max(84, max(fm.horizontalAdvance(f"[ {t} ]" if theme.est_vif() else t) for t in textes) + 30)
        lb = max(larg([t for _a, t in CHARGE_ACTIONS]), larg(CHARGE_TEXTES_CONFIRMER))
        for b in list(self.boutons.values()) + [self.b_confirmer, self.b_annuler]:
            b.setFixedWidth(lb)
        self.zone_boutons.setFixedWidth(lb)
        # C5 v2 : écart de la colonne réduit en mode compact (fenêtre basse) : à 960×600, Couper, Confirmer et
        # Annuler tiennent tous les trois dans la zone visible sans défiler (8 px de marge mesurée en pâle)
        ecart = 4 if theme.compact() else 8
        self.colonne.setSpacing(ecart)
        self.zone_confirmer.layout().setSpacing(ecart)
        self.zone_confirmer.setFixedSize(lb, 2 * (theme.m("bouton_h") + 2) + ecart)
        self.setMinimumWidth(self.LARGEUR_TEXTES_MIN + 14 + lb + 2 * theme.m("carte_pad_c") + 4)

    # ---- gestes
    def clic(self, action):
        r = self._raisons()
        if r.get(action) is not None:
            return
        if action == "couper":
            self.confirmation = True
            self._minuteur_confirm.start(CONFIRMATION_S * 1000)
            self.maj()
            return
        self.suivi.envoyer(action, {"intention": action})

    def clic_confirmer(self):
        if not self.confirmation:
            return
        self.confirmation = False
        self._minuteur_confirm.stop()
        if not self.suivi.envoyer("couper", {"intention": "couper"}):
            self.maj()

    def annuler_confirmation(self):
        """Annule la confirmation de Couper (Annuler, délai, onglet quitté, Échap) ; True si elle était ouverte."""
        self._minuteur_confirm.stop()
        if self.confirmation:
            self.confirmation = False
            self.maj()
            return True
        return False

    def hideEvent(self, e):
        super().hideEvent(e)
        if not e.spontaneous():
            self.annuler_confirmation()

    # ---- affichage
    def _raisons(self):
        s = self.suivi
        return raisons_boutons(s.donnees, s.en_ligne(), s.indisponible(), s.occupe(), self.confirmation)

    def maj(self):
        s = self.suivi
        self.nb_maj += 1
        if s.donnees is not None:
            t = textes_charge(s.donnees, s.en_ligne(), s.recu_t, s.ecoule_s(), s.echec_t)
            self.puissance.setText(t["puissance"])
            if (self.pilule.texte, self.pilule.ton) != t["etiquette"]:
                self.pilule.definir(*t["etiquette"])
            self.lu.setText(t["lu"])
            self.minuterie.setText(t["minuterie"])
            self.mode.setText(t["mode"])
            self.prochaine.setText(t["prochaine"])
            self.alertes.poser(alertes_triees(s.donnees))
        else:
            indispo = s.indisponible()
            self.puissance.setText("— W")
            if (self.pilule.texte, self.pilule.ton) != ("—", "neutre"):
                self.pilule.definir("—", "neutre")
            self.lu.setText(indispo or (s.erreur and f"Lecture impossible : {s.erreur}") or
                            ("Hors ligne" if not s.en_ligne() else "Lecture de l'état de la charge…"))
            for w in (self.minuterie, self.mode, self.prochaine):
                w.setText("")
            self.alertes.poser([], vide="")
        raisons = self._raisons()
        bulles = bulles_actives(s.donnees)
        for a, b in self.boutons.items():
            _poser_bouton(b, raisons[a] is None, raisons[a] or bulles[a])
        if self.confirmation:
            self.b_confirmer.show()
            self.b_annuler.show()
            _poser_bouton(self.b_confirmer, True, "Couper la charge maintenant.")
            _poser_bouton(self.b_annuler, True, "Ne pas couper.")
            sb = seuils_de(s.donnees)["bas"]
            self.message.setText(f"« Confirmer » pour couper la charge (reprise forcée à {sb} %) ; annulé au bout "
                                 f"de {CONFIRMATION_S}\u00a0s.")
            self.message.definir_role("att_txt")
        else:
            self.b_confirmer.hide()
            self.b_annuler.hide()
            r = s.resultat if s.resultat is not None and s.resultat.get("genre") != "seuils" else None
            self.message.setText(r["texte"] if r else "")
            self.message.definir_role(r["role"] if r else "doux")


class PageBatterie(QWidget):
    """Onglet Batterie : « Aperçu » et « Statistiques » (boutons dans l'en-tête : `droite`)."""

    def __init__(self, etat, acces=None, parent=None):
        super().__init__(parent)
        self.etat, self.acces = etat, acces
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.suivi_charge = SuiviCharge(acces, etat, self)   # J16 lot A : LA source de l'état de charge
        self.apercu = Apercu(etat, acces, suivi=self.suivi_charge)   # une seule des deux vues est montrée (pas de 2e pile :
        self.stats = Statistiques(etat, acces)         # la seule pile de pages est celle du cadre)
        self.stats.hide()
        lay.addWidget(self.apercu)
        lay.addWidget(self.stats)
        self.droite = QWidget()
        self.droite.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        ld = QHBoxLayout(self.droite)
        ld.setContentsMargins(0, 0, theme.m("page_cote"), 0)
        self.sous = SousOnglets((("apercu", "Aperçu"), ("stats", "Statistiques")))
        self.sous.change.connect(self.montrer)
        self.boutons = self.sous.boutons
        ld.addWidget(self.sous)
        self._branche = QTimer(self)                 # J16 lot A : pastille « Charge » de la Vue, branchée une fois
        self._branche.setSingleShot(True)           # la fenêtre finie (la Vue est créée avant cette page)
        self._branche.timeout.connect(self.brancher_vue)
        self._branche.start(0)

    def brancher_vue(self, vue=None):
        """La Vue d'ensemble lit /v3/charge toutes les 60 s quand elle est affichée et montre une pastille
        « Charge » (mineure, sans notification) si une alerte est active (vue_ensemble.Alertes.poser_externes)."""
        if vue is None:
            pages = getattr(self.window(), "pages", None)
            vue = pages.get("vue") if isinstance(pages, dict) else None
        al = getattr(vue, "alertes", None)
        if al is None or not hasattr(al, "poser_externes"):
            return False
        self.suivi_charge.alertes_changees.connect(lambda l: al.poser_externes(alertes_vue(l)))
        self.suivi_charge.abonner(vue, CHARGE_PERIODE_VUE_MS)
        return True

    def vue(self):
        return "stats" if not self.stats.isHidden() else "apercu"

    def annuler_confirmation(self):
        """Échap (protocole du socle, ui.cadre.Cadre.keyPressEvent) : annule la confirmation de Couper de la carte
        Charge ; True si elle était ouverte (C5, 🟡 1)."""
        return self.apercu.carte_charge.annuler_confirmation()

    def montrer(self, cle):
        if self.sous.courant != cle:
            self.sous.choisir(cle)                   # le sous-menu rappelle montrer
            return
        montre, cache = (self.stats, self.apercu) if cle == "stats" else (self.apercu, self.stats)
        cache.hide()
        montre.show()

    def filtrer(self, filtre):
        """{"vue": "apercu" | "watts" | "stats"} (Vue d'ensemble : carte Batterie, carte Consommation)."""
        v = (filtre or {}).get("vue")
        self.montrer("stats" if v == "stats" else "apercu")
