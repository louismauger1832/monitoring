"""Page Batterie : ce qu'offre la fenêtre ~/Projet/linux/fenetre/batterie.pyw, dans le style de l'appli.

Données : GET /v2/batterie?h= et GET /v2/conso?h= (contrat v2 § 5.4 et 5.5 ; calculs de batterie_historique faits
par le relais : repères A, B…, phases, pente, prévision). Rien n'est recalculé ici sauf l'affichage :
  - courbe lissée (pourcentage tiré des Wh, comme batterie.pyw ; tracé en cubique monotone, sans dépassement),
    bleu = décharge, vert = charge, gris = branchée pleine, zones grises = PC éteint ;
  - repères A, B… sur la courbe, pente de chaque phase écrite dessus, prévision en pointillés jusqu'à 0 % ou 100 % ;
  - cartes Pente (%/h et W), Suite Un = U0 ± r·n, Prévision, Seuil bas (3 %) ;
  - tableau des phases (clic : la phase est montrée sur la courbe), maximum / minimum ;
  - périodes 6 h · 12 h · 24 h · 3 j · 7 j, molette = zoom autour de la souris, glisser = déplacer,
    double-clic = toute la période, survol = valeur, état, W et pente de la phase ;
  - courbe des watts (consommation) alignée sur la même fenêtre de temps, moyenne / min / max, Wh consommés.
Dessin au QPainter (pas de matplotlib : l'appli reste légère pour le .exe du J4).
"""
import bisect
import math
import threading
import time
from datetime import datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from . import client, formats as F, theme
from .pages import ESPACE, Page, SENS_BATTERIE, ligne
from .widgets import (DOUX, Flot, GrilleSouple, Puce, Segments, Verre, alpha, anim_valeur, definir_ton, etiquette, melange,
                      stopper, texte)

B = QFont.Weight.Bold
DB = QFont.Weight.DemiBold
PERIODES = [("6 h", 6), ("12 h", 12), ("24 h", 24), ("3 j", 72), ("7 j", 168)]
RAFRAICHIR_MS = 60_000
TROU = 20 * 60
GENRES = {"decharge": ("↘", "Décharge"), "charge": ("↗", "Charge"), "pleine": ("→", "Branchée, pleine"),
          "branchee": ("→", "Branchée"), "eteint": ("✕", "PC éteint")}
ETAT_TEXTE = {"charge": "en charge", "decharge": "sur batterie", "pleine": "branchée, pleine",
              "branchee": "branchée, sans charger"}


# ---------------------------------------------------------------------------------------------- outils
def ep(x):
    d = F.iso(x)
    return d.timestamp() if d else None


def hm(t, date=False):
    return time.strftime("%d/%m %H:%M" if date else "%H:%M", time.localtime(t)) if t is not None else "—"


def duree_h(s):
    """Secondes -> « 2 h 05 » (comme bh.duree)."""
    if s is None:
        return "—"
    h = s / 3600
    return f"{int(h)} h {int(round((h % 1) * 60)):02d}"


def signe(x, dec=1, unite=""):
    if x is None:
        return "—"
    return ("+" if x >= 0 else "−") + F.nombre(abs(x), dec) + unite


def couleur_etat(t, etat):
    return {"charge": t["vert"], "decharge": t["bleu"]}.get(etat, t["gris"])


def couleur_repere(t, code):
    return {"creux": t["vert"], "pic": t["vert"], "decharge": t["bleu"], "bas": t["rouge"]}.get(code, t["gris"])


def chemin_lisse(pts):
    """Cubique monotone (Fritsch-Carlson) par les points (x croissants) : lisse, sans dépasser les valeurs."""
    chemin = QPainterPath()
    if not pts:
        return chemin
    chemin.moveTo(QPointF(*pts[0]))
    n = len(pts)
    if n == 1:
        return chemin
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    d = []
    for i in range(n - 1):
        dx = xs[i + 1] - xs[i]
        d.append((ys[i + 1] - ys[i]) / dx if dx > 1e-9 else 0.0)
    m = [0.0] * n
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, n - 1):
        m[i] = 0.0 if d[i - 1] * d[i] <= 0 else (d[i - 1] + d[i]) / 2
    for i in range(n - 1):
        if d[i] == 0:
            m[i] = m[i + 1] = 0.0
            continue
        a, b = m[i] / d[i], m[i + 1] / d[i]
        s = a * a + b * b
        if s > 9:
            tau = 3 / math.sqrt(s)
            m[i], m[i + 1] = tau * a * d[i], tau * b * d[i]
    for i in range(n - 1):
        dx = xs[i + 1] - xs[i]
        if dx <= 1e-9:
            chemin.lineTo(QPointF(xs[i + 1], ys[i + 1]))
            continue
        chemin.cubicTo(QPointF(xs[i] + dx / 3, ys[i] + m[i] * dx / 3),
                       QPointF(xs[i + 1] - dx / 3, ys[i + 1] - m[i + 1] * dx / 3), QPointF(xs[i + 1], ys[i + 1]))
    return chemin


def graduations(t0, t1):
    """Graduations du temps selon la largeur visible (comme axe_heures de batterie.pyw) : [(epoch, texte)]."""
    h = (t1 - t0) / 3600
    if h <= 1.5:
        pas_min, fmt = 15, "%H:%M"
    elif h <= 3:
        pas_min, fmt = 30, "%H:%M"
    else:
        pas = 1 if h <= 8 else 2 if h <= 14 else 3 if h <= 30 else 6 if h <= 48 else 12 if h <= 96 else 24
        pas_min, fmt = pas * 60, "%Hh" if h <= 30 else "%d/%m %Hh" if h <= 96 else "%d/%m"
    d = datetime.fromtimestamp(t0).replace(minute=0, second=0, microsecond=0)
    res = []
    pas_boucle = timedelta(minutes=15 if pas_min < 60 else 60)
    while d.timestamp() <= t1:
        ts = d.timestamp()
        minutes = d.hour * 60 + d.minute
        if ts >= t0 and minutes % pas_min == 0:
            res.append((ts, d.strftime(fmt)))
        d += pas_boucle
    return res


def preparer(bat, conso=None):
    """Réponse de /v2/batterie (normalisée) -> structure de dessin (epoch partout)."""
    pts = [(ep(p["t"]), p["pct"], p["wh"], p["w"], p["etat"]) for p in bat["points"] if ep(p["t"]) is not None]
    pts.sort(key=lambda r: r[0])
    cap = bat.get("capacite_estimee_wh")
    if not cap:
        ratios = sorted(r[2] * 100 / r[1] for r in pts if r[2] is not None and r[1] and r[1] >= 50)
        cap = ratios[len(ratios) // 2] if ratios else None
    lisse = [min(100.0, max(0.0, r[2] / cap * 100)) if cap and r[2] is not None else float(r[1]) for r in pts]
    m = bat.get("maintenant") or {}
    maintenant = ep(m.get("releve")) or (pts[-1][0] if pts else time.time())
    h = bat["h"]
    reperes = []
    for r in bat["reperes"]:
        t = ep(r["t"])
        if t is not None:
            reperes.append(dict(r, t=t))
    noms = {r["lettre"]: r for r in reperes}
    phases = []
    for k, ph in enumerate(bat["phases"]):
        t0, t1 = ep(ph["debut"]), ep(ph["fin"])
        if t0 is None or t1 is None:
            continue
        suivante = bat["phases"][k + 1]["lettre"] if k + 1 < len(bat["phases"]) else None
        rep = noms.get(ph["lettre"])
        phases.append(dict(ph, t0=t0, t1=t1, nom=(rep["nom"] if rep else "Début de la période"),
                           code=(rep["code"] if rep else "debut"), jusqu=suivante))
    pv = bat.get("prevision")
    prev = None
    if pv:
        prev = dict(pv, t0e=ep(pv["t0"]) or maintenant, t_base=ep(pv["t_bas"]), t_videe=ep(pv["t_vide"]),
                    t_pleine=ep(pv["t_plein"]))
    return {"h": h, "pts": pts, "ts": [r[0] for r in pts], "lisse": lisse, "cap": cap, "maintenant": maintenant,
            "debut": maintenant - h * 3600, "reperes": reperes, "phases": phases, "prev": prev,
            "trous": [(ep(x["debut"]), ep(x["fin"])) for x in bat["trous"] if ep(x["debut"]) and ep(x["fin"])],
            "extremes": bat.get("extremes") or {}, "brut": bat, "seuil": bat.get("seuil_bas") or 3,
            "etat": (m.get("etat") or (pts[-1][4] if pts else None)), "m": m,
            "conso": conso}


# ---------------------------------------------------------------------------------------------- graphique de base
class GraphiqueTemps(QWidget):
    """Axe du temps commun : vue (xlim) animée, molette = zoom, glisser = déplacer, double-clic = tout voir."""
    vue_changee = Signal(float, float)
    clic_temps = Signal(float)
    MARGES = (50, 16, 16, 30)          # gauche, haut, droite, bas

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.d = None
        self.xlim = None
        self.ylim = None
        self.zoome = False
        self._anim = None
        self._appui = None
        self._souris = None
        self.suiveur = False            # True : suit la vue d'un autre graphique (conso)

    # -- dessin en cache (03/12/2026, testeur : la page Batterie faisait 8 images > 33 ms en glissant) ---------------
    # La courbe est dessinée une fois dans une image ; tout appel à update() (données, vue, souris, sélection)
    # la périme. Un simple déplacement de la page (glissement) ou un repeint du parent la réutilise.
    def update(self, *a):
        self._cache_img = None
        super().update(*a)

    def paintEvent(self, e):
        from PySide6.QtGui import QPixmap
        ratio = self.devicePixelRatioF()
        cle = (self.width(), self.height(), ratio, theme.courant()["nom"])
        if getattr(self, "_cache_img", None) is None or self._cache_cle != cle:
            img = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
            img.setDevicePixelRatio(ratio)
            img.fill(Qt.GlobalColor.transparent)
            self._cible = img
            self._peindre(e)
            self._cible = None
            self._cache_img, self._cache_cle = img, cle
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache_img)
        p.end()

    # -- vue -------------------------------------------------------------------------------------------------------
    def zone(self):
        g, h, d, b = self.MARGES
        return QRectF(g, h, max(10, self.width() - g - d), max(10, self.height() - h - b))

    def vue_defaut(self):
        d = self.d
        largeur = d["h"] * 3600
        return (d["debut"], d["maintenant"] + largeur * 0.12)

    def bornes(self):
        d = self.d
        lo = min([d["debut"]] + d["ts"][:1])
        return lo, self.vue_defaut()[1]

    def X(self, t):
        z = self.zone()
        a, b = self.xlim
        return z.left() + (t - a) / (b - a) * z.width()

    def T(self, x):
        z = self.zone()
        a, b = self.xlim
        return a + (x - z.left()) / z.width() * (b - a)

    def Y(self, v):
        z = self.zone()
        lo, hi = self.ylim or self.ylim_defaut()
        return z.bottom() - (v - lo) / (hi - lo) * z.height()

    def ylim_defaut(self):
        return (-4.0, 108.0)

    def ylim_auto(self, xlim):
        return None

    def definir(self, d, garder=False):
        self.d = d
        if d is None:
            self.update()
            return
        if not (garder and self.zoome and self.xlim):
            self.xlim, self.ylim, self.zoome = self.vue_defaut(), None, False
        else:
            self.ylim = self.ylim_auto(self.xlim)
        self.update()

    def animer_vers(self, xcible, ycible=None, duree=350):
        if self.xlim is None:
            self.xlim, self.ylim = xcible, ycible
            self.update()
            return
        x0, y0 = self.xlim, self.ylim or self.ylim_defaut()
        y1 = ycible or self.ylim_defaut()
        stopper(self._anim)

        def pas(k):
            k = float(k)
            self.xlim = tuple(a + (b - a) * k for a, b in zip(x0, xcible))
            self.ylim = tuple(a + (b - a) * k for a, b in zip(y0, y1))
            self.update()
            self.vue_changee.emit(*self.xlim)

        def fin():
            self.ylim = ycible
            self.update()
        self._anim = anim_valeur(self, 0.0, 1.0, duree, DOUX, pas, fin)

    def suivre(self, a, b):
        """Vue imposée par un autre graphique (la conso suit la batterie)."""
        if self.d is None:
            return
        self.xlim = (a, b)
        self.update()

    # -- souris ----------------------------------------------------------------------------------------------------
    def wheelEvent(self, e):
        if self.d is None or self.suiveur:
            return
        dy = e.angleDelta().y()
        if not dy:
            return
        t = self.T(e.position().x())
        base = self.xlim
        f = 0.75 if dy > 0 else 1 / 0.75
        lo, hi = self.bornes()
        largeur = min(max((base[1] - base[0]) * f, 1800), hi - lo)
        k = (t - base[0]) / (base[1] - base[0])
        x0 = min(max(t - k * largeur, lo), hi - largeur)
        cible = (x0, x0 + largeur)
        defaut = self.vue_defaut()
        self.zoome = abs(largeur - (defaut[1] - defaut[0])) > 60 or abs(x0 - defaut[0]) > 60
        self.animer_vers(cible, self.ylim_auto(cible) if self.zoome else None, 220)
        e.accept()

    def mousePressEvent(self, e):
        if self.d is None or e.button() != Qt.MouseButton.LeftButton:
            return
        self._appui = (e.position().x(), self.xlim, False)

    def mouseMoveEvent(self, e):
        self._souris = e.position()
        if self._appui and not self.suiveur:
            x_px, xlim0, bouge = self._appui
            if not bouge and abs(e.position().x() - x_px) < 5:
                return
            self._appui = (x_px, xlim0, True)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            dt = (e.position().x() - x_px) / self.zone().width() * (xlim0[1] - xlim0[0])
            lo, hi = self.bornes()
            x0 = min(max(xlim0[0] - dt, lo), hi - (xlim0[1] - xlim0[0]))
            self.xlim = (x0, x0 + xlim0[1] - xlim0[0])
            self.zoome = True
            self.vue_changee.emit(*self.xlim)
        self.update()

    def mouseReleaseEvent(self, e):
        appui, self._appui = self._appui, None
        self.unsetCursor()
        if not appui or self.d is None:
            return
        if appui[2]:
            self.ylim = self.ylim_auto(self.xlim)
            self.update()
        else:
            self.clic_temps.emit(self.T(e.position().x()))

    def mouseDoubleClickEvent(self, e):
        if self.d is None or self.suiveur:
            return
        self._appui = None
        self.zoome = False
        self.animer_vers(self.vue_defaut(), None)

    def leaveEvent(self, e):
        self._souris = None
        self.update()

    # -- dessin commun -------------------------------------------------------------------------------------------
    def dessiner_axe_temps(self, p, t):
        z = self.zone()
        p.setFont(theme.police(11.5, DB))
        a, b = self.xlim
        prec = -1e9
        for ts, txt in graduations(a, b):
            x = self.X(ts)
            p.setPen(QPen(alpha(t["piste"], t["piste"].alphaF() * .6), 1))
            p.drawLine(QPointF(x, z.top()), QPointF(x, z.bottom()))
            if x - prec < 46:
                continue
            prec = x
            p.setPen(t["tres_discret"])
            p.drawText(QRectF(x - 50, z.bottom() + 6, 100, 18), Qt.AlignmentFlag.AlignHCenter, txt)

    def bulle(self, p, t, x, y, lignes, couleur):
        """Infobulle de survol (verre sombre / clair) près du point."""
        f = theme.police(12.5)
        fg = theme.police(12.5, B)
        from PySide6.QtGui import QFontMetricsF
        fm, fmg = QFontMetricsF(f), QFontMetricsF(fg)
        lw = max(fmg.horizontalAdvance(lignes[0]), *(fm.horizontalAdvance(l) for l in lignes[1:])) if len(lignes) > 1 \
            else fmg.horizontalAdvance(lignes[0])
        w, h = lw + 26, 14 + 19 * len(lignes)
        z = self.zone()
        bx = x + 16 if x + 16 + w < z.right() else x - 16 - w
        by = min(max(z.top() + 4, y - h / 2), z.bottom() - h - 4)
        r = QRectF(bx, by, w, h)
        p.setPen(QPen(t["puce_bord"], 1))
        fond = QColor(t["fond"])
        fond.setAlphaF(.93)
        p.setBrush(fond)
        p.drawRoundedRect(r, 12, 12)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(couleur)
        p.drawRoundedRect(QRectF(bx + 8, by + 10, 3, h - 20), 1.5, 1.5)
        for i, l in enumerate(lignes):
            p.setFont(fg if i == 0 else f)
            p.setPen(t["texte"] if i == 0 else t["discret"])
            p.drawText(QRectF(bx + 18, by + 7 + 19 * i, w - 22, 19), Qt.AlignmentFlag.AlignVCenter, l)

    def message_vide(self, p, t, txt):
        p.setPen(t["discret"])
        p.setFont(theme.police(14))
        p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, txt)


# ---------------------------------------------------------------------------------------------- courbe batterie
class CourbeBatterie(GraphiqueTemps):
    phase_cliquee = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(300)
        self.sel = None
        self.message = "Chargement de l'historique…"
        self.clic_temps.connect(self._clic)

    def ylim_defaut(self):
        return (-4.0, 108.0)

    def ylim_auto(self, xlim):
        d = self.d
        vis = [d["lisse"][i] for i, t in enumerate(d["ts"]) if xlim[0] <= t <= xlim[1]]
        if not vis:
            return None
        bas, haut = min(vis), max(vis)
        marge = max(2.0, (haut - bas) * 0.15)
        return (max(-4.0, bas - marge), min(108.0, haut + marge))

    def _clic(self, t):
        if not self.d:
            return
        for i, ph in enumerate(self.d["phases"]):
            if ph["t0"] <= t <= ph["t1"]:
                self.phase_cliquee.emit(i)
                return

    def montrer_phase(self, i):
        self.sel = i
        self.update()

    def _peindre(self, e):
        t = theme.courant()
        p = QPainter(self._cible)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = self.d
        if d is None or not d["pts"]:
            self.message_vide(p, t, self.message if d is None else "Aucun relevé sur la période.")
            p.end()
            return
        z = self.zone()
        lo, hi = self.ylim or self.ylim_defaut()
        # grille des %
        p.setFont(theme.police(11.5, DB))
        if self.ylim is None:
            majeurs, mineurs = [0, 20, 40, 60, 80, 100], [10, 30, 50, 70, 90]
        else:
            pas = next(x for x in (1, 2, 2.5, 5, 10, 20) if (hi - lo) / x <= 6)
            majeurs = [v * pas for v in range(math.ceil(lo / pas), math.floor(hi / pas) + 1)]
            mineurs = []
        for v in mineurs:
            p.setPen(QPen(alpha(t["piste"], t["piste"].alphaF() * .5), 1))
            p.drawLine(QPointF(z.left(), self.Y(v)), QPointF(z.right(), self.Y(v)))
        for v in majeurs:
            y = self.Y(v)
            p.setPen(QPen(t["piste"], 1))
            p.drawLine(QPointF(z.left(), y), QPointF(z.right(), y))
            p.setPen(t["tres_discret"])
            p.drawText(QRectF(0, y - 9, z.left() - 10, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{F.nombre(v, 0 if float(v).is_integer() else 1)} %")
        self.dessiner_axe_temps(p, t)
        p.save()
        p.setClipRect(z.adjusted(-2, -12, 2, 2))
        # trous (PC éteint)
        for a, b in d["trous"]:
            r = QRectF(self.X(a), z.top(), self.X(b) - self.X(a), z.height())
            p.fillRect(r, alpha(t["gris"], .10))
            if r.width() > 70:
                p.setPen(t["tres_discret"])
                p.setFont(theme.police(11, DB))
                p.drawText(r.adjusted(0, 6, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                           "PC éteint")
        # zone de prévision et « maintenant »
        xm = self.X(d["maintenant"])
        p.fillRect(QRectF(xm, z.top(), z.right() - xm + 4, z.height()), alpha(t["gris"], .05))
        p.setPen(QPen(alpha(t["discret"], .45), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(xm, z.top()), QPointF(xm, z.bottom()))
        # phase choisie : bande colorée
        if self.sel is not None and self.sel < len(d["phases"]):
            ph = d["phases"][self.sel]
            c = couleur_etat(t, ph["genre"])
            p.fillRect(QRectF(self.X(ph["t0"]), z.top(), self.X(ph["t1"]) - self.X(ph["t0"]), z.height()),
                       alpha(c, .11))
        # courbe : morceaux continus de même état, reliés au relevé précédent
        pts, ts = d["pts"], d["ts"]
        a, b = self.xlim
        i0 = max(0, bisect.bisect_left(ts, a) - 2)
        i1 = min(len(ts), bisect.bisect_right(ts, b) + 2)
        morceaux, cour = [], [i0]
        for i in range(i0 + 1, i1):
            trou = ts[i] - ts[i - 1] > TROU
            if trou or pts[i][4] != pts[cour[0]][4]:
                morceaux.append(cour)
                cour = [i] if trou else [i - 1, i]
            else:
                cour.append(i)
        morceaux.append(cour)
        for idx in morceaux:
            if not idx:
                continue
            etat = pts[idx[-1]][4]
            c = couleur_etat(t, etat)
            xy = [(self.X(ts[i]), self.Y(d["lisse"][i])) for i in idx]
            ch = chemin_lisse(xy)
            if len(xy) > 1:
                rempli = QPainterPath(ch)
                rempli.lineTo(QPointF(xy[-1][0], z.bottom()))
                rempli.lineTo(QPointF(xy[0][0], z.bottom()))
                rempli.closeSubpath()
                g = QLinearGradient(0, z.top(), 0, z.bottom())
                g.setColorAt(0, alpha(c, .30 if t["nom"] == "sombre" else .22))
                g.setColorAt(1, alpha(c, 0))
                p.fillPath(rempli, QBrush(g))
            p.setPen(QPen(c, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(ch)
        # phase choisie : trait épaissi
        if self.sel is not None and self.sel < len(d["phases"]):
            ph = d["phases"][self.sel]
            idx = [i for i in range(i0, i1) if ph["t0"] <= ts[i] <= ph["t1"]]
            if len(idx) > 1 and ph["genre"] != "eteint":
                p.setPen(QPen(couleur_etat(t, ph["genre"]), 3.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawPath(chemin_lisse([(self.X(ts[i]), self.Y(d["lisse"][i])) for i in idx]))
        # prévision en pointillés
        occupe = []                      # étiquettes déjà posées (pas de chevauchement)
        pv = d["prev"]
        if pv is not None:
            cible = None
            if pv["t_videe"] is not None:
                cible = (pv["t_videe"], 0, t["rouge"] if pv["base"] == "segment" else t["gris"])
            elif pv["t_pleine"] is not None:
                cible = (pv["t_pleine"], 100, t["vert"])
            if cible:
                col = t["gris"] if pv["base"] == "derniere_decharge" else couleur_etat(t, "decharge" if cible[1] == 0
                                                                                        else "charge")
                stylo = QPen(col, 1.6, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.RoundCap)
                stylo.setDashPattern([1.5, 3.5])
                p.setPen(stylo)
                u0 = pv["u0"] if pv["u0"] is not None else 100
                p.drawLine(QPointF(self.X(pv["t0e"]), self.Y(u0)), QPointF(self.X(cible[0]), self.Y(cible[1])))
                if a <= cible[0] <= b:
                    c = QPointF(self.X(cible[0]), self.Y(cible[1]))
                    p.setPen(QPen(t["fond"], 2))
                    p.setBrush(cible[2])
                    p.drawEllipse(c, 5, 5)
                    etq = f"{cible[1]} % · {hm(cible[0])}"
                    p.setFont(theme.police(11.5, B))
                    from PySide6.QtGui import QFontMetricsF
                    lw = QFontMetricsF(p.font()).horizontalAdvance(etq) + 16
                    x0 = c.x() - lw - 10 if c.x() - lw - 10 > z.left() else c.x() + 10
                    r = QRectF(x0, c.y() - 30 if cible[1] == 0 else c.y() + 10, lw, 20)
                    fond = QColor(t["fond"])
                    fond.setAlphaF(.82)
                    p.setPen(QPen(alpha(cible[2], .4), 1))
                    p.setBrush(fond)
                    p.drawRoundedRect(r, 10, 10)
                    p.setPen(cible[2])
                    p.drawText(r, Qt.AlignmentFlag.AlignCenter, etq)
                    occupe.append(r)
        # pente de chaque phase, écrite sur la courbe
        largeur = b - a
        for k, ph in enumerate(d["phases"]):
            if ph["r"] is None or ph["genre"] not in ("charge", "decharge"):
                continue
            v0, v1 = max(ph["t0"], a), min(ph["t1"], b)
            if v1 - v0 < largeur * 0.07 and k != self.sel:
                continue
            if v1 <= v0:
                continue
            tm = (v0 + v1) / 2
            j = min(range(max(0, bisect.bisect_left(ts, tm) - 1), min(len(ts), bisect.bisect_left(ts, tm) + 1)),
                    key=lambda i: abs(ts[i] - tm))
            c = couleur_etat(t, ph["genre"])
            x, y = self.X(ts[j]), self.Y(d["lisse"][j])
            txt = signe(ph["r"], 1, " %/h")
            p.setFont(theme.police(11.5, B))
            from PySide6.QtGui import QFontMetricsF
            w = QFontMetricsF(p.font()).horizontalAdvance(txt) + 14
            essais = ([QRectF(x + 8, y - 30, w, 20), QRectF(x + 8, y + 10, w, 20), QRectF(x - w - 8, y + 10, w, 20)]
                      if ph["genre"] == "decharge" else
                      [QRectF(x + 10, y - 4, w, 20), QRectF(x - w - 10, y - 4, w, 20), QRectF(x + 10, y + 18, w, 20)])
            r = next((q for q in essais if not any(q.intersects(o) for o in occupe)), None)
            if r is None:
                continue
            occupe.append(r)
            fond = QColor(t["fond"])
            fond.setAlphaF(.78)
            p.setPen(QPen(alpha(c, .35), 1))
            p.setBrush(fond)
            p.drawRoundedRect(r, 10, 10)
            p.setPen(c)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)
        # repères A, B…
        prec_x, prec_haut = None, False
        for rp in d["reperes"]:
            if not a <= rp["t"] <= b:
                continue
            i = bisect.bisect_left(ts, rp["t"])
            i = min(max(i, 0), len(ts) - 1)
            v = d["lisse"][i] if abs(ts[i] - rp["t"]) < 400 else rp["pct"]
            x, y = self.X(rp["t"]), self.Y(v)
            haut = v <= 92
            dx = 0
            if prec_x is not None and x - prec_x < 28 and haut == prec_haut:
                if 8 < v <= 92:
                    haut = not haut
                else:
                    dx = 22
            prec_x, prec_haut = x, haut
            c = couleur_repere(t, rp["code"])
            p.setPen(QPen(t["fond"], 1.8))
            p.setBrush(c)
            p.drawEllipse(QPointF(x, y), 4.2, 4.2)
            cl = QPointF(x + dx, y - 19 if haut else y + 19)
            fond = QColor(t["fond"])
            fond.setAlphaF(.88)
            p.setBrush(fond)
            p.setPen(QPen(alpha(c, .7), 1.2))
            rl = 9.5 if len(rp["lettre"]) < 2 else 12
            p.drawEllipse(cl, rl, rl)
            p.setPen(c)
            p.setFont(theme.police(11, B))
            p.drawText(QRectF(cl.x() - 14, cl.y() - 9, 28, 18), Qt.AlignmentFlag.AlignCenter, rp["lettre"])
        p.restore()
        # aide
        p.setFont(theme.police(11.5, DB if self.zoome else QFont.Weight.Normal))
        p.setPen(t["orange"] if self.zoome else t["tres_discret"])
        aide = ("zoom · double-clic : revenir à la période" if self.zoome else
                "molette : zoom · glisser : déplacer · double-clic : tout voir")
        p.drawText(QRectF(z.left(), 0, z.width(), 15), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, aide)
        # survol
        s = self._souris
        if s is not None and self._appui is None and z.contains(s):
            tt = self.T(s.x())
            i = bisect.bisect_left(ts, tt)
            i = min(range(max(i - 1, 0), min(i + 1, len(ts) - 1) + 1), key=lambda j: abs(ts[j] - tt))
            r = pts[i]
            x, y = self.X(r[0]), self.Y(d["lisse"][i])
            c = couleur_etat(t, r[4])
            p.setPen(QPen(alpha(t["discret"], .5), 1))
            p.drawLine(QPointF(x, z.top()), QPointF(x, z.bottom()))
            p.setPen(QPen(t["fond"], 2.5))
            p.setBrush(c)
            p.drawEllipse(QPointF(x, y), 5.5, 5.5)
            lignes = [hm(r[0], True), f"{r[1]} %  ·  {ETAT_TEXTE.get(r[4], r[4])}"
                      + (f"  ·  {F.nombre(r[3], 1)} W" if r[3] is not None and r[4] != "pleine" else "")]
            ph = next((ph for ph in d["phases"] if ph["t0"] <= r[0] <= ph["t1"]), None)
            if ph and ph["r"] is not None and ph["genre"] in ("charge", "decharge"):
                de = ph["lettre"] or "début"
                jusqu = ph["jusqu"] or "maintenant"
                lignes.append(f"{de} → {jusqu} : {signe(ph['r'], 1, ' %/h')}  ({signe(ph['w'], 2, ' W')})")
            self.bulle(p, t, x, y, lignes, c)
        p.end()


# ---------------------------------------------------------------------------------------------- courbe conso
class CourbeConso(GraphiqueTemps):
    MARGES = (50, 10, 16, 28)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.suiveur = True
        self.vmax = 10

    def definir(self, d, garder=False):
        if d is not None and d.get("conso"):
            ws = [p["w"] for p in d["conso"]["points"] if p["w"] is not None]
            self.vmax = max(5, math.ceil((max(ws) if ws else 5) / 5) * 5)
        super().definir(d, garder)

    def ylim_defaut(self):
        return (0.0, float(self.vmax))

    def _peindre(self, e):
        t = theme.courant()
        p = QPainter(self._cible)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = self.d
        if d is None or not d.get("conso") or self.xlim is None:
            self.message_vide(p, t, "Consommation : chargement…" if d is None else "Pas de mesure de consommation.")
            p.end()
            return
        z = self.zone()
        p.setFont(theme.police(11.5, DB))
        pas = 5 if self.vmax <= 20 else 10
        for v in range(0, self.vmax + 1, pas):
            y = self.Y(v)
            p.setPen(QPen(t["piste"], 1))
            p.drawLine(QPointF(z.left(), y), QPointF(z.right(), y))
            p.setPen(t["tres_discret"])
            p.drawText(QRectF(0, y - 9, z.left() - 10, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{v} W")
        self.dessiner_axe_temps(p, t)
        p.save()
        p.setClipRect(z.adjusted(-2, -2, 2, 2))
        c = d["conso"]
        pts = [(ep(x["t"]), x["w"], x["etat"]) for x in c["points"]]
        pts = [x for x in pts if x[0] is not None]
        a, b = self.xlim
        morceaux, cour = [], []
        for i, x in enumerate(pts):
            if x[1] is None or (cour and (x[0] - cour[-1][0] > TROU or x[2] != cour[-1][2])):
                if len(cour) > 0:
                    morceaux.append(cour)
                cour = [] if x[1] is None else [x]
            else:
                cour.append(x)
        if cour:
            morceaux.append(cour)
        for m in morceaux:
            if m[-1][0] < a or m[0][0] > b:
                continue
            col = couleur_etat(t, m[0][2])
            xy = [(self.X(x[0]), self.Y(x[1])) for x in m]
            if len(xy) == 1:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(QPointF(*xy[0]), 2, 2)
                continue
            ch = QPainterPath()
            ch.moveTo(QPointF(*xy[0]))
            for q in xy[1:]:
                ch.lineTo(QPointF(*q))
            rempli = QPainterPath(ch)
            rempli.lineTo(QPointF(xy[-1][0], z.bottom()))
            rempli.lineTo(QPointF(xy[0][0], z.bottom()))
            g = QLinearGradient(0, z.top(), 0, z.bottom())
            g.setColorAt(0, alpha(col, .26))
            g.setColorAt(1, alpha(col, 0))
            p.fillPath(rempli, QBrush(g))
            p.setPen(QPen(col, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(ch)
        moy = c["decharge"]["moyenne"]
        if moy is not None:
            stylo = QPen(alpha(t["bleu"], .8), 1, Qt.PenStyle.DashLine)
            p.setPen(stylo)
            p.drawLine(QPointF(z.left(), self.Y(moy)), QPointF(z.right(), self.Y(moy)))
            p.setFont(theme.police(11, DB))
            p.setPen(t["bleu"])
            p.drawText(QRectF(z.left() + 6, self.Y(moy) - 17, 260, 15), Qt.AlignmentFlag.AlignLeft,
                       f"moyenne sur batterie {F.nombre(moy, 1)} W")
        xm = self.X(d["maintenant"])
        p.setPen(QPen(alpha(t["discret"], .45), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(xm, z.top()), QPointF(xm, z.bottom()))
        p.restore()
        s = self._souris
        if s is not None and z.contains(s) and pts:
            tt = self.T(s.x())
            ts = [x[0] for x in pts]
            i = bisect.bisect_left(ts, tt)
            i = min(range(max(i - 1, 0), min(i + 1, len(ts) - 1) + 1), key=lambda j: abs(ts[j] - tt))
            x0, w, etat = pts[i]
            x = self.X(x0)
            p.setPen(QPen(alpha(t["discret"], .5), 1))
            p.drawLine(QPointF(x, z.top()), QPointF(x, z.bottom()))
            if w is not None:
                p.setPen(QPen(t["fond"], 2))
                p.setBrush(couleur_etat(t, etat))
                p.drawEllipse(QPointF(x, self.Y(w)), 4.5, 4.5)
            self.bulle(p, t, x, self.Y(w) if w is not None else z.center().y(),
                       [hm(x0, True), (f"{F.nombre(w, 1)} W · " if w is not None else "pas de mesure · ")
                        + ETAT_TEXTE.get(etat, etat or "")], couleur_etat(t, etat))
        p.end()


# ---------------------------------------------------------------------------------------------- tableau des phases
class TableauPhases(QWidget):
    """Points remarquables et phases (comme le tableau de batterie.pyw) ; clic = montrer sur la courbe."""
    choisie = Signal(int)
    LIGNES = 7
    RH = 32
    HAUT = 58

    def __init__(self, parent=None):
        super().__init__(parent)
        self.d = None
        self.sel = None
        self.defil = 0.0
        self._cible = 0.0
        self._anim = None
        self.setMouseTracking(True)
        self._survol = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.HAUT + self.RH * 2 + 34)

    def definir(self, d, garder=False):
        self.d = d
        n = len(d["phases"]) if d else 0
        self.setFixedHeight(self.HAUT + self.RH * max(1, min(n, self.LIGNES)) + 34)
        if not garder:
            self.defil = self._cible = self.defil_max()      # les plus récentes visibles
        self.defil = min(self.defil, self.defil_max())
        self.update()

    def defil_max(self):
        n = len(self.d["phases"]) if self.d else 0
        return max(0, (n - self.LIGNES) * self.RH)

    def wheelEvent(self, e):
        if not self.defil_max():
            return
        self._cible = min(max(self._cible - e.angleDelta().y() / 120 * self.RH * 2, 0), self.defil_max())
        stopper(self._anim)
        self._anim = anim_valeur(self, self.defil, self._cible, 260, DOUX, self._m)
        e.accept()

    def _m(self, v):
        self.defil = float(v)
        self.update()

    def ligne_sous(self, y):
        if y < self.HAUT or y > self.HAUT + self.RH * self.LIGNES:
            return None
        i = int((y - self.HAUT + self.defil) // self.RH)
        return i if self.d and 0 <= i < len(self.d["phases"]) else None

    def mouseMoveEvent(self, e):
        i = self.ligne_sous(e.position().y())
        if i != self._survol:
            self._survol = i
            self.update()

    def leaveEvent(self, e):
        self._survol = None
        self.update()

    def mousePressEvent(self, e):
        i = self.ligne_sous(e.position().y())
        if i is not None:
            self.choisie.emit(i)

    def montrer(self, i):
        self.sel = i
        if i is not None and self.d:
            haut, bas = i * self.RH, (i + 1) * self.RH
            if haut < self.defil:
                self._cible = haut
            elif bas > self.defil + self.LIGNES * self.RH:
                self._cible = bas - self.LIGNES * self.RH
            if self._cible != self.defil:
                stopper(self._anim)
                self._anim = anim_valeur(self, self.defil, self._cible, 260, DOUX, self._m)
        self.update()

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        d = self.d
        p.setFont(theme.police(13.5, B))
        p.setPen(t["texte"])
        n_rep = len(d["reperes"]) if d else 0
        p.drawText(QRectF(0, 0, w, 22), Qt.AlignmentFlag.AlignVCenter,
                   f"Points remarquables · {n_rep} sur la période")
        p.setFont(theme.police(11.5))
        p.setPen(t["tres_discret"])
        p.drawText(QRectF(0, 0, w, 22), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   "clic sur une ligne : la montrer sur la courbe · molette : défiler")
        if not d:
            p.end()
            return
        larges = w >= 760
        fr = [0, 34 / w, .21, .33, .41, .69, .785, .89] if larges else [0, 34 / w, .23, .37, .45, .71, .82, None]
        xs = [None if f is None else f * w for f in fr]
        titres = ("", "Point", "Quand", "Niveau", "Ensuite (jusqu'au point suivant)" if larges else "Ensuite", "Durée",
                  "Pente", "Puissance")
        p.setFont(theme.police(10.5, B, espacement=0.8))
        p.setPen(t["tres_discret"])
        for x, ti in zip(xs, titres):
            if x is not None and ti:
                p.drawText(QRectF(x, 30, 260, 18), Qt.AlignmentFlag.AlignVCenter, ti.upper())
        p.setPen(QPen(t["piste"], 1))
        p.drawLine(QPointF(0, self.HAUT - 4), QPointF(w, self.HAUT - 4))
        n = len(d["phases"])
        bas_tab = self.HAUT + self.RH * max(1, min(n, self.LIGNES))
        p.save()
        p.setClipRect(QRectF(0, self.HAUT - 2, w, bas_tab - self.HAUT + 2))
        from PySide6.QtGui import QFontMetricsF
        for i, ph in enumerate(d["phases"]):
            y = self.HAUT + i * self.RH - self.defil
            if y < self.HAUT - self.RH or y > bas_tab:
                continue
            c = couleur_etat(t, ph["genre"])
            r = QRectF(0, y + 1, w - 8, self.RH - 2)
            if i == self.sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(alpha(c, .16))
                p.drawRoundedRect(r, 11, 11)
            elif i == self._survol:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(t["survol"])
                p.drawRoundedRect(r, 11, 11)
            yc = y + self.RH / 2
            if ph["lettre"]:
                cr = couleur_repere(t, ph["code"])
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(alpha(cr, .20))
                p.drawEllipse(QPointF(xs[0] + 14, yc), 11, 11)
                p.setPen(cr)
                p.setFont(theme.police(11.5, B))
                p.drawText(QRectF(xs[0], yc - 10, 28, 20), Qt.AlignmentFlag.AlignCenter, ph["lettre"])
            f = theme.police(13)
            fb = theme.police(13, B)
            fm = QFontMetricsF(f)

            def ecrire(x, txt, coul, gras=False, largeur=None):
                p.setFont(fb if gras else f)
                p.setPen(coul)
                lw = largeur if largeur else w - x
                txt = QFontMetricsF(p.font()).elidedText(txt, Qt.TextElideMode.ElideRight, lw - 6)
                p.drawText(QRectF(x, y, lw, self.RH), Qt.AlignmentFlag.AlignVCenter, txt)
            ecrire(xs[1], ph["nom"], t["texte"], largeur=xs[2] - xs[1])
            ecrire(xs[2], hm(ph["t0"], True), t["texte"], largeur=xs[3] - xs[2])
            ecrire(xs[3], f"{ph['u0']} %" if ph["u0"] is not None else "—", t["texte"], True, xs[4] - xs[3])
            fleche, genre = GENRES.get(ph["genre"], ("·", ph["genre"]))
            suite = f"{fleche}  {genre}" + (f"  {ph['u0']} → {ph['u1']} %" if ph["genre"] in ("charge", "decharge")
                                             else "")
            jusqu = f"jusqu'à {ph['jusqu']}" if ph["jusqu"] else "jusqu'à maintenant"
            ecrire(xs[4], suite, c, largeur=xs[5] - xs[4])
            ls = fm.horizontalAdvance(suite) + 10
            if xs[4] + ls < xs[5] - 40:
                p.setFont(theme.police(11.5))
                p.setPen(t["tres_discret"])
                p.drawText(QRectF(xs[4] + ls, y, xs[5] - xs[4] - ls, self.RH), Qt.AlignmentFlag.AlignVCenter,
                           QFontMetricsF(p.font()).elidedText(jusqu, Qt.TextElideMode.ElideRight, xs[5] - xs[4] - ls - 6))
            ecrire(xs[5], duree_h(ph["t1"] - ph["t0"]), t["texte"], largeur=xs[6] - xs[5])
            if ph["r"] is not None and ph["genre"] in ("charge", "decharge"):
                txt = signe(ph["r"], 1, " %/h")      # fenêtre étroite : les W restent dans le survol de la courbe
                ecrire(xs[6], txt, c, True, (xs[7] - xs[6]) if xs[7] else None)
                if xs[7] is not None and ph["w"] is not None:
                    ecrire(xs[7], signe(ph["w"], 2, " W"), t["discret"])
            else:
                ecrire(xs[6], "—", t["tres_discret"])
        p.restore()
        # barre de défilement
        if self.defil_max():
            hb = bas_tab - self.HAUT
            lb = max(24, hb * hb / (hb + self.defil_max()))
            yb = self.HAUT + (hb - lb) * self.defil / self.defil_max()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(t["piste"])
            p.drawRoundedRect(QRectF(w - 4, yb, 4, lb), 2, 2)
        ex = d["extremes"]
        mx, mn = ex.get("max"), ex.get("min")
        if mx and mn:
            p.setFont(theme.police(12))
            p.setPen(t["discret"])
            p.drawText(QRectF(0, bas_tab + 8, w, 22), Qt.AlignmentFlag.AlignVCenter,
                       f"Maximum {mx['pct']} % le {hm(ep(mx['t']), True)}   ·   minimum {mn['pct']} % le "
                       f"{hm(ep(mn['t']), True)}")
        p.end()


# ---------------------------------------------------------------------------------------------- cartes chiffrées
class CarteChiffre(Verre):
    def __init__(self, titre, parent=None):
        super().__init__(parent, padding=(16, 14, 12, 14))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        self.titre = texte(titre, 12.5, DB, role="discret")
        self.valeur = texte("—", 19, B, chiffres=True)
        self.sous = texte("", 12.5, role="tres_discret", retour=True)
        self.sous.setMinimumWidth(1)          # passe à la ligne : quatre cartes de front
        v.addWidget(self.titre)
        v.addWidget(self.valeur)
        v.addWidget(self.sous)
        v.addStretch(1)

    def set(self, valeur, sous="", ton=None):
        self.valeur.setText(valeur)
        self.sous.setText(sous)
        definir_ton(self.valeur, ton)


# ---------------------------------------------------------------------------------------------- page
class PageBatterie(Page):
    titre = "Batterie"
    sous_titre = "Courbe, repères, pente, suite et prévision, comme la fenêtre batterie ; consommation en watts"
    _recu = Signal(object, object, str, str, int, bool)

    def __init__(self, connexion, conf=None, parent=None):
        super().__init__(parent)
        self.cnx = connexion
        self.conf = conf if conf is not None else {}
        try:
            h = int(self.conf.get("periode_batterie", "24"))
        except (TypeError, ValueError):
            h = 24
        self.periode = next((i for i, (_, x) in enumerate(PERIODES) if x == h), 2)
        self.d = None
        self._jeton = 0
        self._charge_a = None
        # entête : niveau, état, période
        self.tete = Verre(padding=(26, 18, 24, 18), survol=False)
        # testeur 04/12 n° 12 : niveau et période côte à côte, l'une sous l'autre si la page est étroite
        ht = self._ht = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.tete)
        ht.setContentsMargins(0, 0, 0, 0)
        ht.setSpacing(18)
        gauche = QVBoxLayout()
        gauche.setSpacing(0)
        gauche.addWidget(etiquette("Batterie du serveur"))
        self.niveau = texte("—", 44, B, chiffres=True)
        self.puce = Puce("—")
        self.releve = texte("", 12.5, role="discret", chiffres=True)
        bloc = QVBoxLayout()
        bloc.setSpacing(5)
        bloc.addStretch(1)
        bloc.addWidget(self.puce)
        bloc.addWidget(self.releve)
        bloc.addStretch(1)
        lg = QHBoxLayout()
        lg.setSpacing(16)
        lg.addWidget(self.niveau)
        lg.addLayout(bloc)
        lg.addStretch(1)
        gauche.addLayout(lg)
        ht.addLayout(gauche, 1)
        droite = QVBoxLayout()
        droite.setSpacing(6)
        self.segments = Segments([x for x, _ in PERIODES], self.periode, 56, 38)
        self.segments.choisi.connect(self._periode)
        self.maj_txt = texte("", 12, role="tres_discret")
        self.maj_txt.setAlignment(Qt.AlignmentFlag.AlignRight)
        droite.addStretch(1)
        droite.addWidget(self.segments, 0, Qt.AlignmentFlag.AlignRight)
        droite.addWidget(self.maj_txt)
        droite.addStretch(1)
        ht.addLayout(droite)
        self.colonne.addWidget(self.tete)
        # courbe
        self.c_courbe = Verre(padding=(12, 14, 16, 10), survol=False)
        vc = QVBoxLayout(self.c_courbe)
        vc.setContentsMargins(0, 0, 0, 0)
        self.courbe = CourbeBatterie()
        vc.addWidget(self.courbe)
        self.c_courbe.setMinimumHeight(360)
        self.colonne.addWidget(self.c_courbe)
        # cartes
        self.g_cartes = GrilleSouple(185, ESPACE, 4, permises=(4, 2, 1))
        self.c_pente = CarteChiffre("Pente")
        self.c_suite = CarteChiffre("Suite")
        self.c_prev = CarteChiffre("Prévision")
        self.c_bas = CarteChiffre("Seuil bas")
        for c in (self.c_pente, self.c_suite, self.c_prev, self.c_bas):
            self.g_cartes.ajouter(c)
        self.colonne.addWidget(self.g_cartes)
        # tableau
        self.c_tab = Verre(padding=(22, 16, 18, 12), survol=False)
        vt = QVBoxLayout(self.c_tab)
        vt.setContentsMargins(0, 0, 0, 0)
        self.tableau = TableauPhases()
        vt.addWidget(self.tableau)
        from .depliant import Mosaique, rendre_repliable           # 1.6
        rendre_repliable(self.c_tab, "Phases de charge", "journal")
        # conso
        self.c_conso = Verre(padding=(18, 16, 18, 12), survol=False)
        vw = QVBoxLayout(self.c_conso)
        vw.setContentsMargins(0, 0, 0, 0)
        vw.setSpacing(8)
        self.w_inst = Puce("—")
        self.conso = CourbeConso()
        vw.addWidget(self.w_inst, 0, Qt.AlignmentFlag.AlignLeft)
        vw.addWidget(self.conso)
        boite = QWidget()
        self.stats = Flot(boite, 8)          # puces qui passent à la ligne (jamais plus larges que la page)
        self.p_dech = Puce("")
        self.p_charge = Puce("")
        self.p_wh = Puce("")
        self.p_sans = Puce("")
        for x in (self.p_dech, self.p_charge, self.p_wh, self.p_sans):
            self.stats.addWidget(x)
        vw.addWidget(boite)
        rendre_repliable(self.c_conso, "Consommation", "eclair")
        self.g_detail = Mosaique()
        self.g_detail.ajouter(self.c_tab, self.c_conso)
        self.colonne.addWidget(self.g_detail)
        self.colonne.addStretch(1)
        # liaisons
        self.courbe.vue_changee.connect(self.conso.suivre)
        self.courbe.phase_cliquee.connect(self._choisir_phase)
        self.tableau.choisie.connect(self._choisir_phase)
        self._recu.connect(self._afficher)
        self.minuteur = QTimer(self)
        self.minuteur.timeout.connect(self._tic)
        self.minuteur.start(RAFRAICHIR_MS)
        self.etat_niveau = None

    def cartes(self):
        return [self.tete, self.c_courbe, *self.g_cartes.elements, *self.g_detail.tuiles()]

    LARGEUR_ENTETE = 790          # testeur 04/12 n° 12 : en dessous (fenêtre 1000×700, 960×640), entête sur 2 rangs

    def resizeEvent(self, e):
        super().resizeEvent(e)
        sens = (QBoxLayout.Direction.TopToBottom if self.viewport().width() < self.LARGEUR_ENTETE
                else QBoxLayout.Direction.LeftToRight)
        if self._ht.direction() != sens:
            self._ht.setDirection(sens)

    def showEvent(self, e):
        super().showEvent(e)
        if self.d is None or self._charge_a is None or time.monotonic() - self._charge_a > 50:
            self.charger(garder=self.d is not None)

    def _tic(self):
        if self.isVisible():
            self.charger(garder=True)

    def _periode(self, i):
        self.periode = i
        self.conf["periode_batterie"] = str(PERIODES[i][1])
        try:
            from . import config
            if self.conf.get("relais"):
                config.ecrire(self.conf)
        except Exception:  # noqa: BLE001 un réglage non écrit ne doit rien casser
            pass
        self.courbe.sel = self.tableau.sel = None
        self.charger(garder=False)

    def charger(self, garder=False):
        if not self.cnx.relais:
            return
        self._jeton += 1
        j, h = self._jeton, PERIODES[self.periode][1]
        relais, jeton = self.cnx.relais, self.cnx.jeton
        if self.d is None:
            self.courbe.message = "Chargement de l'historique…"
            self.courbe.update()

        def travail():
            try:
                b = client.lire_batterie(relais, jeton, h)
                try:
                    c = client.lire_conso(relais, jeton, h)
                except client.ErreurRelais:
                    c = None
                self._recu.emit(b, c, "", "", j, garder)
            except client.ErreurRelais as e:
                self._recu.emit(None, None, e.genre, e.message, j, garder)
            except Exception as e:  # noqa: BLE001
                self._recu.emit(None, None, "format", f"Erreur inattendue : {type(e).__name__}", j, garder)

        threading.Thread(target=travail, daemon=True).start()

    def _afficher(self, bat, conso, genre, message, j, garder):
        if j != self._jeton:
            return
        if bat is None:
            if self.d is None:
                self.courbe.message = ("Historique indisponible : " + message +
                                       ("\nLe relais en service n'a peut-être pas encore la route /v2/batterie."
                                        if genre == "introuvable" else ""))
                self.courbe.update()
                self.conso.update()
            self.maj_txt.setText("échec de la mise à jour : " + message[:60])
            return
        self._charge_a = time.monotonic()
        animer = self.d is not None and not garder
        ancien = self.courbe.xlim
        d = preparer(bat, conso)
        sel = self.courbe.sel if garder else None
        self.d = d
        self.courbe.sel = self.tableau.sel = sel if sel is not None and sel < len(d["phases"]) else None
        if animer and ancien:
            self.courbe.d = d
            self.courbe.zoome = False
            self.conso.definir(d)
            self.courbe.xlim = ancien
            self.courbe.animer_vers(self.courbe.vue_defaut(), None)
        else:
            self.courbe.definir(d, garder)
            self.conso.definir(d, garder)
        if self.courbe.xlim:
            self.conso.suivre(*self.courbe.xlim)
        self.tableau.definir(d, garder)
        self.maj_txt.setText(f"{len(d['pts'])} relevés · mis à jour à {time.strftime('%H:%M')}")
        self._entete()
        self._cartes()
        n = len(self.d["phases"])
        self.c_tab.volet.entete.set_resume("charges et décharges", None, str(n))
        self._stats()

    def _choisir_phase(self, i):
        sel = None if self.courbe.sel == i else i
        self.courbe.montrer_phase(sel)
        self.tableau.montrer(sel)

    # -- remplissage -----------------------------------------------------------------------------------------------
    def maj(self, etat):
        super().maj(etat)
        self.etat_niveau = etat["systeme"]["batterie"]
        self._entete()

    def _entete(self):
        t = theme.courant()
        b = self.etat_niveau
        m = self.d["m"] if self.d else {}
        niveau = b["niveau"] if b and b["niveau"] is not None else m.get("pct")
        etat = (b["etat"] if b and b["etat"] else None) or m.get("etat")
        self.niveau.setText(f"{niveau} %" if niveau is not None else "—")
        if etat:
            ton = {"charge": "ok", "decharge": "info", "pleine": "arret", "branchee": "arret"}.get(etat, "inconnu")
            if etat == "decharge" and niveau is not None and niveau <= (self.d["seuil"] if self.d else 3) + 7:
                ton = "panne"
            self.puce.set({"charge": "En charge", "decharge": "Sur batterie", "pleine": "Branchée · pleine",
                           "branchee": "Branchée, sans charger"}.get(etat, etat), ton)
        else:
            self.puce.set("état inconnu", "inconnu")
        if m:
            morceaux = []
            if m.get("wh") is not None:
                morceaux.append(f"{F.nombre(m['wh'], 1)} Wh")
            if m.get("w") is not None and etat != "pleine":
                morceaux.append(f"{F.nombre(m['w'], 1)} W")
            morceaux.append("relevé à " + F.heure(m.get("releve"))[:5])
            self.releve.setText("  ·  ".join(morceaux))
        else:
            self.releve.setText("niveau donné par /v2/etat" if niveau is not None else "niveau inconnu")

    def _cartes(self):
        d = self.d
        pv = d["prev"]
        etat = d["etat"]
        seuil = d["seuil"]
        t = theme.courant()
        if etat in ("pleine", "branchee"):
            # 03/12/2026 : « branchée, ne charge pas » sous 100 % : le niveau actuel, pas 100 (même correctif que
            # batterie.pyw et /v2/batterie, A3 du J2)
            pct = (pv or {}).get("u0") or (d.get("m") or {}).get("pct")
            quoi = "pleine" if etat == "pleine" or (pct is not None and pct >= 100) else "ne charge pas"
            self.c_pente.set("0 % / h", f"branchée, {quoi} : reste à {pct if pct is not None else 100} %", "arret")
        if pv is None:
            if etat not in ("pleine", "branchee"):
                self.c_pente.set("…", "pas assez de relevés (il faut 10 min)")
            for c in (self.c_suite, self.c_prev, self.c_bas):
                c.set("—", "")
            return
        r = pv["r"]
        s = "−" if r < 0 else "+"
        sur = duree_h(pv["sur_s"]) if pv["sur_s"] is not None else "—"
        if pv["base"] == "derniere_decharge":
            self.c_suite.set(f"Un = {pv['u0'] if pv.get('u0') is not None else 100} {s} {F.nombre(abs(r), 1)}n",
                             f"si débranchée maintenant (dernière décharge : {signe(r, 1, ' % / h')})")
        else:
            mot = "perdus" if r < 0 else "gagnés"
            self.c_pente.set(f"{signe(r, 1, ' % / h')}", f"{mot} · {signe(pv['w'], 2, ' W')} · sur {sur}",
                             "info" if r < 0 else "ok")
            self.c_suite.set(f"Un = {pv['u0']} {s} {F.nombre(abs(r), 1)}n",
                             f"n = heures depuis {hm(pv['t0e'])}")
        maintenant = d["maintenant"]
        gris = pv["base"] == "derniere_decharge"
        if pv["t_pleine"] is not None:
            self.c_prev.set(f"Un = 100 % · {hm(pv['t_pleine'])}",
                            f"dans {duree_h(pv['t_pleine'] - maintenant)} · la charge ralentit vers la fin", "ok")
            self.c_bas.set("—", "en charge")
        elif pv["t_videe"] is not None:
            self.c_prev.set(f"Un = 0 % · {hm(pv['t_videe'])}",
                            f"dans {duree_h(pv['t_videe'] - maintenant)} · {hm(pv['t_videe'], True)}",
                            "arret" if gris else None)
            if pv["t_base"] is not None:
                self.c_bas.set(f"{seuil} % · {hm(pv['t_base'])}",
                               f"à brancher avant · dans {duree_h(pv['t_base'] - maintenant)}",
                               "arret" if gris else "attention")
            else:
                self.c_bas.set(f"≤ {seuil} %", "à brancher tout de suite", "panne")
        else:
            self.c_prev.set("stable", "pente presque nulle")
            self.c_bas.set("—", "")

    def _stats(self):
        c = self.d.get("conso")
        if not c:
            for x in (self.p_dech, self.p_charge, self.p_wh, self.p_sans):
                x.hide()
            self.w_inst.set("conso indisponible")
            self.c_conso.volet.entete.set_resume("mesure indisponible", None, "—")
            return
        de, ch = c["decharge"], c["charge"]
        i = c["instantane"]
        if i["mesure"] and i["w"] is not None:
            self.w_inst.set(f"{F.nombre(i['w'], 1)} W · {ETAT_TEXTE.get(i['etat'], i['etat'] or '')}",
                            "ok" if i["etat"] == "charge" else "info")
            self.c_conso.volet.entete.set_resume(ETAT_TEXTE.get(i["etat"], i["etat"] or ""), None, f"{F.nombre(i['w'], 1)} W")
        else:
            self.w_inst.set("sur secteur : pas de mesure", None)
            self.c_conso.volet.entete.set_resume("sur secteur, pas de mesure", None, "—")
        if de["n"]:
            self.p_dech.set(f"Sur batterie : {F.nombre(de['moyenne'], 1)} W en moyenne · {F.nombre(de['min'], 1)} "
                            f"à {F.nombre(de['max'], 1)} W", "info")
            self.p_dech.show()
        else:
            self.p_dech.hide()
        if ch["n"]:
            self.p_charge.set(f"En charge : {F.nombre(ch['moyenne'], 1)} W", "ok")
            self.p_charge.show()
        else:
            self.p_charge.hide()
        if c["energie_sortie_wh"] is not None:
            self.p_wh.set(f"{F.nombre(c['energie_sortie_wh'], 1)} Wh consommés sur batterie")
            self.p_wh.show()
        self.p_sans.set(f"{c['sans_mesure']} relevés sur secteur (sans mesure)")
        self.p_sans.setVisible(bool(c["sans_mesure"]))

    def rafraichir_theme(self):
        super().rafraichir_theme()
        for w in (self.courbe, self.conso, self.tableau):
            w.update()
        if self.d:
            self._entete()
            self._stats()
