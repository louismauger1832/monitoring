"""Composant graphique unique de Monitoring 3.0 (toutes les courbes : cartes, 12 h, batterie, conso, historique).

Règles (Louis, besoin 29 ; plan § A) :
- ordonnée TOUJOURS graduée avec son unité (« 100 % », « 2,5 W ») ; axe du temps gradué selon la largeur visible ;
- infobulle accrochée à la courbe : point sur chaque série, trait vertical, heure, valeur exacte de chaque série ;
- gardés de l'appli 2.0 (batterie.py : GraphiqueTemps / CourbeBatterie / CourbeConso) : zoom à la molette autour du
  curseur, glisser pour se déplacer, double-clic pour revenir à la vue d'origine, pente en %/h par phase, moyenne en
  pointillé, trait « maintenant » (et zone de l'avenir grisée), prévision en pointillé, trous (PC éteint).

Performance : la couche fixe (axes, courbes, étiquettes) est dessinée une fois dans une image ; le survol ne
redessine que le trait, les points et l'infobulle (widget à part, qui peut déborder de la carte comme la maquette).
Au-delà de 3 points par pixel, la courbe garde le min et le max de chaque colonne (pas de pic perdu).

    g = Graphique(interactif=True)
    g.definir([Serie("Batterie", pts, "accent", "%", 0, etats=..., pente=True), Serie(...)],
              maintenant=t, debut=t-12*3600, fin=None, ymin=0, ymax=100)
    g.vue_changee(a, b) / g.suivre(a, b)      deux graphiques qui avancent ensemble (batterie + conso)
    g.clic_temps(t)                           clic simple (sans glisser) à l'instant t
    g.survoler(x) / g.quitter()               survol simulé (captures, tests)
"""
import bisect
import math
import time
from datetime import datetime, timedelta

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme

FORME_DEFAUT = {"pale": "lisse", "vif": "marches"}
ETATS_PENTE = {"charge": "charge", "en charge": "charge", "decharge": "decharge", "en décharge": "decharge",
               "décharge": "decharge"}


def _fini(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def points_valides(points):
    """D2 (J6) : SEULE règle pour les points reçus du relais, partagée par toutes les courbes : [(indice, (t, v))]
    des points dont l'heure est un nombre fini ; une valeur qui n'est pas un nombre fini devient None (un trou, montré
    comme un trou). Un point illisible (pas un couple, heure nulle) est écarté, jamais une exception."""
    res = []
    for i, p in enumerate(points or ()):
        try:
            t, v = p
        except (TypeError, ValueError):
            continue
        if not _fini(t):
            continue
        res.append((i, (float(t), float(v) if _fini(v) else None)))
    return res


class Serie(object):
    """Une série de points (t en secondes epoch, v ou None pour un trou).

    couleur : jeton du thème (accent, accent2, ok…) ; forme : "lisse" | "ligne" | "marches" | "barres", ou dict
    {"pale": …, "vif": …} (par défaut lisse en pâle, marches en néo-terminal) ; etats : texte par point montré dans
    l'infobulle (« en décharge ») et qui découpe les phases de pente ; pente=True : pente de chaque phase écrite sur
    la courbe (unité/h) ; moyenne : None, True (moyenne visible) ou une valeur ; prevision : [(t, v), (t, v)] en
    pointillé ; suffixe : texte ajouté dans l'infobulle (« sur batterie ») ; couleurs_etats : {"en charge": "ok"}
    colore chaque morceau selon l'état de ses points (courbe batterie de l'appli 2.0).
    """

    def __init__(self, nom, points, couleur="accent", unite="", dec=1, forme=None, aire=True, etats=None,
                 suffixe="", moyenne=None, texte_moyenne="moyenne", pente=False, prevision=None,
                 couleurs_etats=None):
        points = list(points or ())
        gardes = points_valides(points)
        if etats is not None and len(etats) == len(points) and len(gardes) != len(points):
            etats = [etats[i] for i, _p in gardes]          # les états restent alignés sur les points gardés
        pts = sorted((p for _i, p in gardes), key=lambda r: r[0])
        self.nom, self.couleur, self.unite, self.dec = nom, couleur, unite, dec
        self.ts = [r[0] for r in pts]
        self.vs = [r[1] for r in pts]
        self.forme = forme if forme is not None else FORME_DEFAUT
        self.aire, self.etats, self.suffixe = aire, etats, suffixe
        self.moyenne, self.texte_moyenne, self.pente, self.prevision = moyenne, texte_moyenne, pente, prevision
        self.couleurs_etats = couleurs_etats or {}

    def couleur_point(self, i):
        """Jeton de couleur du point i : celui de son état s'il en a un (« en charge » -> ok), sinon la série."""
        if self.couleurs_etats and self.etats and i < len(self.etats):
            return self.couleurs_etats.get(self.etats[i], self.couleur)
        return self.couleur

    def forme_courante(self):
        if isinstance(self.forme, dict):
            return self.forme.get(theme.nom(), "lisse")
        return self.forme

    def valeurs_entre(self, a, b):
        i0 = bisect.bisect_left(self.ts, a)
        i1 = bisect.bisect_right(self.ts, b)
        return [v for v in self.vs[i0:i1] if v is not None]

    def proche(self, t, tolerance=None):
        """Indice du point le plus proche de t (None si aucun, ou plus loin que la tolérance)."""
        if not self.ts:
            return None
        i = bisect.bisect_left(self.ts, t)
        cand = [j for j in (i - 1, i) if 0 <= j < len(self.ts)]
        j = min(cand, key=lambda k: abs(self.ts[k] - t))
        if tolerance is not None and abs(self.ts[j] - t) > tolerance:
            return None
        return j


# ------------------------------------------------------------------------------------------------ outils
def chemin_lisse(pts):
    """Cubique monotone (Fritsch-Carlson) : lisse sans dépasser les valeurs (repris de l'appli 2.0)."""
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


def graduations_temps(t0, t1, largeur_px=600):
    """Graduations de l'axe du temps selon la durée visible : [(epoch, texte)]."""
    h = (t1 - t0) / 3600
    if h <= 0:
        return []
    if h <= .4:
        pas_min, fmt = 5, "%H:%M"
    elif h <= 1.6:
        pas_min, fmt = 15, "%H:%M"
    elif h <= 3:
        pas_min, fmt = 30, "%H:%M"
    else:
        pas = 1 if h <= 8 else 2 if h <= 14 else 3 if h <= 30 else 6 if h <= 48 else 12 if h <= 96 else 24
        if h > 24 * 8:
            pas = 24 * max(1, int(round(h / 24 / 7)))
        pas_min, fmt = pas * 60, "%Hh" if h <= 30 else "%d/%m %Hh" if h <= 96 else "%d/%m"
    # moins de place : pas doublé
    while (t1 - t0) / (pas_min * 60) * 46 > largeur_px and pas_min < 60 * 24 * 60:
        pas_min *= 2
    d = datetime.fromtimestamp(t0).replace(second=0, microsecond=0)
    d = d.replace(minute=(d.minute // 5) * 5) if pas_min < 60 else d.replace(minute=0)
    res = []
    pas_boucle = timedelta(minutes=5 if pas_min < 60 else 60)
    limite = 0
    while d.timestamp() <= t1 and limite < 5000:
        limite += 1
        ts = d.timestamp()
        minutes = d.hour * 60 + d.minute
        if ts >= t0 and (minutes % pas_min == 0 if pas_min <= 1440 else
                         (d.hour == 0 and d.minute == 0 and d.toordinal() % (pas_min // 1440) == 0)):
            res.append((ts, d.strftime(fmt)))
        d += pas_boucle
    return res


def pas_rond(etendue, n_max):
    """Pas « rond » (1, 2, 2,5, 5 × 10^k) donnant au plus n_max intervalles."""
    if etendue <= 0:
        return 1.0
    brut = etendue / max(1, n_max)
    e = 10 ** math.floor(math.log10(brut))
    for k in (1, 2, 2.5, 5, 10):
        if k * e >= brut - 1e-12:
            return k * e
    return 10 * e


def decimales(pas):
    if pas >= 1 and abs(pas - round(pas)) < 1e-9:
        return 0
    return 1 if abs(pas * 10 - round(pas * 10)) < 1e-9 else 2


def heure(t, date=False):
    return time.strftime("%d/%m %H:%M" if date else "%H:%M", time.localtime(t))


def signe(x, dec=1, unite=""):
    return ("+" if x >= 0 else "−") + theme.nombre(abs(x), dec) + unite


# ------------------------------------------------------------------------------------------------ infobulle
class Bulle(QWidget):
    """Infobulle du survol : fille de la fenêtre (peut déborder de la carte), transparente à la souris."""
    OMBRE = 14

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.entete, self.lignes = "", []
        self.hide()

    def definir(self, entete, lignes):
        """lignes : [(QColor, nom, valeur, suite)]"""
        self.entete, self.lignes = entete, lignes
        px = theme.m("bulle_px")
        self.f = theme.police("texte", px, 500)
        self.fg = theme.police("texte", px, 700)
        self.fv = theme.police("mono" if theme.est_vif() else "texte", px, 650)
        fm, fmg, fmv = QFontMetricsF(self.f), QFontMetricsF(self.fg), QFontMetricsF(self.fv)
        w = fmg.horizontalAdvance(entete)
        for _c, nom, val, suite in lignes:
            w = max(w, 11 + fm.horizontalAdvance(nom + " ") + 5 + fmv.horizontalAdvance(val)
                    + (fm.horizontalAdvance(" · " + suite) if suite else 0))
        self.lh = 19
        self.boite = QSize(int(math.ceil(w + 24 + 2)), int(16 + self.lh * (1 + len(lignes))))
        o = self.OMBRE
        self.resize(self.boite.width() + 2 * o, self.boite.height() + 2 * o)

    def placer(self, x, y):
        """Place le coin haut-gauche de la boîte (sans l'ombre) en (x, y), coordonnées du parent."""
        o = self.OMBRE
        par = self.parentWidget()
        if par is not None:
            x = max(2, min(x, par.width() - self.boite.width() - 2))
            y = max(2, min(y, par.height() - self.boite.height() - 2))
        self.move(int(x - o), int(y - o))
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        o = self.OMBRE
        r = QRectF(o + .5, o + .5, self.boite.width() - 1, self.boite.height() - 1)
        vif = theme.est_vif()
        ray = 0 if vif else 12
        if not vif:                                      # ombre 0 6px 20px rgba(20,30,60,.14)
            p.setPen(Qt.PenStyle.NoPen)
            for k in range(6, 0, -1):
                q = QColor(20, 30, 60)
                q.setAlphaF(.14 / 6 * 1.3)
                p.setBrush(q)
                s = k * 1.6
                p.drawRoundedRect(r.adjusted(-s + 2, -s + 6, s - 2, s + 4), ray + s, ray + s)
        p.setBrush(theme.c("bulle_fond"))
        p.setPen(QPen(theme.c("bulle_bord"), 1))
        p.drawRoundedRect(r, ray, ray)
        x0 = r.left() + 12
        y = r.top() + 8
        p.setFont(self.fg)
        p.setPen(theme.c("texte"))
        p.drawText(QRectF(x0, y, r.width(), self.lh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self.entete)
        fm, fmv = QFontMetricsF(self.f), QFontMetricsF(self.fv)
        for k, (coul, nom, val, suite) in enumerate(self.lignes):
            yy = y + self.lh * (k + 1)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(coul)
            p.drawRoundedRect(QRectF(x0, yy + self.lh / 2 - 6, 3, 12), 0 if vif else 1.5, 0 if vif else 1.5)
            x = x0 + 11
            p.setFont(self.f)
            p.setPen(theme.c("doux"))
            p.drawText(QRectF(x, yy, 400, self.lh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, nom)
            x += fm.horizontalAdvance(nom + " ") + 5
            p.setFont(self.fv)
            p.setPen(theme.c("texte"))
            p.drawText(QRectF(x, yy, 400, self.lh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, val)
            if suite:
                x += fmv.horizontalAdvance(val)
                p.setFont(self.f)
                p.setPen(theme.c("doux"))
                p.drawText(QRectF(x, yy, 400, self.lh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           " · " + suite)
        p.end()


# ------------------------------------------------------------------------------------------------ graphique
class Graphique(QWidget):
    vue_changee = Signal(float, float)
    clic_temps = Signal(float)

    def __init__(self, parent=None, interactif=True, mineurs=None, date_bulle=None, largeur_min_s=300,
                 avenir=0.0, hauteur_min=None, marge_gauche_min=0):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.interactif = interactif
        self.mineurs = mineurs                # None = automatique (oui si haut d'au moins 110 px)
        self.date_bulle = date_bulle          # None = date dans l'infobulle si la période dépasse 6 h
        self.largeur_min_s = largeur_min_s
        self.avenir = avenir                  # part de la largeur laissée après « maintenant » (prévision)
        self.hauteur_min = hauteur_min        # jeton de mesure (graph_min | graph_hist_min) ou px
        self.marge_gauche_min = marge_gauche_min  # px : graphiques empilés dont les axes du temps restent alignés
        self.series = []
        self.maintenant = None
        self.debut = self.fin = None
        self.ymin_fixe = self.ymax_fixe = None
        self.y_zero = True
        self.trous = []
        self.xlim = None
        self.ylim_zoom = None
        self.zoome = False
        self.suiveur = False
        self._appui = None
        self._souris = None
        self._image = None
        self._cle_image = None
        self._bulle = None
        self._anim = None
        self.message = "Aucune donnée"
        theme.coller(self, self._theme)
        self._theme()

    # ------------------------------------------------------------------------------------------- données
    def definir(self, series, maintenant=None, debut=None, fin=None, ymin=None, ymax=None, y_zero=True,
                trous=None, garder_vue=True):
        """Remplace les séries. garder_vue : si l'utilisateur a zoomé, la vue reste où il l'a mise."""
        self.series = list(series)
        tous = [t for s in self.series for t in s.ts]
        self.maintenant = maintenant if maintenant is not None else (max(tous) if tous else time.time())
        self.debut = debut if debut is not None else (min(tous) if tous else self.maintenant - 3600)
        self.fin = fin if fin is not None else self.maintenant
        self.ymin_fixe, self.ymax_fixe, self.y_zero = ymin, ymax, y_zero
        self.trous = trous or []
        if not (garder_vue and self.zoome and self.xlim):
            self.xlim = self.vue_defaut()
            self.zoome = False
            self.ylim_zoom = None
        self.rafraichir()

    def vue_defaut(self):
        a, b = self.debut, self.fin
        if self.avenir:
            b = b + (b - a) * self.avenir
        if b - a < 1:
            b = a + 1
        return (a, b)

    def bornes(self):
        tous = [t for s in self.series for t in s.ts[:1]] + [self.debut]
        return min(tous), self.vue_defaut()[1]

    def suivre(self, a, b):
        self.xlim = (a, b)
        self.zoome = True
        self.rafraichir()

    def rafraichir(self):
        self._image = None
        self.update()
        if self._bulle is not None and self._bulle.isVisible() and self._souris is not None:
            self._placer_bulle()

    def _theme(self, *_a):
        hm = self.hauteur_min
        if isinstance(hm, str):
            self.setMinimumHeight(theme.m(hm))
        elif hm:
            self.setMinimumHeight(hm)
        self.rafraichir()

    def sizeHint(self):
        return QSize(300, self.minimumHeight() or 120)

    # ------------------------------------------------------------------------------------------- repères
    def _mise_en_page(self):
        """Marges et graduations de l'ordonnée (calculées pour la vue courante)."""
        H = self.height()
        mini = H < 110
        T = 6 if mini else 8
        B = 17 if mini else 20
        R = 6
        lo, hi = self.ylim()
        h_trace = max(10, H - T - B)
        n_max = 2 if h_trace < 60 else 3 if h_trace < 90 else 5 if h_trace < 150 else 6
        if self.ymin_fixe is not None and self.ymax_fixe is not None and not self.zoome:
            etendue = hi - lo
            pas = pas_rond(etendue, n_max)
            if etendue / pas > n_max + 1e-9:
                pas = pas_rond(etendue, n_max)
        else:
            pas = pas_rond(hi - lo, n_max)
        majeurs = []
        v = math.ceil(lo / pas - 1e-9) * pas
        while v <= hi + 1e-9:
            majeurs.append(round(v, 6))
            v += pas
        mineurs = []
        if (self.mineurs if self.mineurs is not None else h_trace >= 110) and len(majeurs) > 1:
            mineurs = [round(a + pas / 2, 6) for a in majeurs[:-1]]
        unite = self.series[0].unite if self.series else ""
        dec = decimales(pas)
        etiquettes = [f"{theme.nombre(v, 0 if abs(v - round(v)) < 1e-9 else dec)}\u00a0{unite}".strip()
                      for v in majeurs]
        f = theme.police("mono", theme.m("axe_px"), 500)
        fm = QFontMetricsF(f)
        L = max([fm.horizontalAdvance(t) for t in etiquettes] + [20]) + 7 + 4
        L = max(L, 40 if mini else 46, self.marge_gauche_min)
        return {"T": T, "B": B, "R": R, "L": L, "majeurs": majeurs, "mineurs": mineurs, "etiquettes": etiquettes,
                "f": f, "mini": mini}

    def ylim(self):
        if self.ylim_zoom is not None:
            return self.ylim_zoom
        if self.ymin_fixe is not None and self.ymax_fixe is not None:
            return (self.ymin_fixe, self.ymax_fixe)
        return self._ylim_auto(self.xlim or self.vue_defaut())

    def _ylim_auto(self, xlim):
        vals = []
        for s in self.series:
            vals += s.valeurs_entre(xlim[0], xlim[1])
            if s.prevision:
                vals += [v for _t, v in s.prevision]
        if not vals:
            return (0.0, 1.0)
        lo, hi = min(vals), max(vals)
        if self.y_zero and not self.zoome:
            lo = min(0.0, lo)
        if self.ymin_fixe is not None and not self.zoome:
            lo = self.ymin_fixe
        if self.ymax_fixe is not None and not self.zoome:
            hi = max(hi, self.ymax_fixe) if self.ymin_fixe is None else self.ymax_fixe
        if hi - lo < 1e-9:
            hi = lo + 1
        pas = pas_rond(hi - lo, 4)
        lo2 = math.floor(lo / pas + 1e-9) * pas
        hi2 = math.ceil(hi / pas - 1e-9) * pas
        if self.zoome:
            # zoom : on borne à la plage fixe si elle existe (0-100 %)
            if self.ymin_fixe is not None:
                lo2 = max(lo2, self.ymin_fixe)
            if self.ymax_fixe is not None:
                hi2 = min(hi2, self.ymax_fixe)
            if hi2 - lo2 < 1e-9:
                hi2 = lo2 + pas
        return (lo2, hi2)

    def zone(self, mp=None):
        mp = mp or self._mise_en_page()
        return QRectF(mp["L"], mp["T"], max(10, self.width() - mp["L"] - mp["R"]),
                      max(10, self.height() - mp["T"] - mp["B"]))

    def X(self, t, z=None):
        z = z or self._z
        a, b = self.xlim
        return z.left() + (t - a) / (b - a) * z.width()

    def T_(self, x, z=None):
        z = z or self._z
        a, b = self.xlim
        return a + (x - z.left()) / z.width() * (b - a)

    def Y(self, v, z=None):
        z = z or self._z
        lo, hi = self._yl
        return z.bottom() - (v - lo) / (hi - lo) * z.height()

    # ------------------------------------------------------------------------------------------- dessin
    def paintEvent(self, ev):
        if self.xlim is None:
            self.xlim = self.vue_defaut() if self.debut is not None else (0, 1)
        ratio = self.devicePixelRatioF()
        cle = (self.width(), self.height(), ratio, theme.nom(), theme.compact())
        if self._image is None or self._cle_image != cle:
            img = QPixmap(max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio)))
            img.setDevicePixelRatio(ratio)
            img.fill(Qt.GlobalColor.transparent)
            q = QPainter(img)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            self._peindre_fixe(q)
            q.end()
            self._image, self._cle_image = img, cle
        p = QPainter(self)
        p.drawPixmap(0, 0, self._image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._peindre_survol(p)
        p.end()

    def _peindre_fixe(self, p):
        mp = self._mise_en_page()
        self._mp = mp
        z = self._z = self.zone(mp)
        self._yl = self.ylim()
        if not any(s.ts for s in self.series):
            p.setPen(theme.c("doux"))
            p.setFont(theme.police("texte", 13, 500))
            p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        grille, doux = theme.c("grille"), theme.c("doux")
        # graduations de l'ordonnée
        p.setFont(mp["f"])
        for v in mp["mineurs"]:
            p.setPen(QPen(theme.alpha(grille, .45), 1))
            y = round(self.Y(v)) + .5
            p.drawLine(QPointF(z.left(), y), QPointF(z.right(), y))
        lo = self._yl[0]
        for v, txt in zip(mp["majeurs"], mp["etiquettes"]):
            y = round(self.Y(v)) + .5
            p.setPen(QPen(theme.alpha(doux, .55) if abs(v - lo) < 1e-9 else grille, 1))
            p.drawLine(QPointF(z.left(), y), QPointF(z.right(), y))
            p.setPen(doux)
            p.drawText(QRectF(0, y - 9, z.left() - 7, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       txt)
        # axe du temps
        a, b = self.xlim
        prec = -1e9
        for ts, txt in graduations_temps(a, b, z.width()):
            x = self.X(ts)
            if x < z.left() - .5 or x > z.right() + .5:
                continue
            p.setPen(QPen(theme.alpha(doux, .55), 1))
            p.drawLine(QPointF(x, z.bottom()), QPointF(x, z.bottom() + 4))
            w_txt = QFontMetricsF(mp["f"]).horizontalAdvance(txt)
            xc = min(max(x, w_txt / 2 + 1), self.width() - w_txt / 2 - 1)     # jamais coupé au bord
            if xc - prec < w_txt + 8:
                continue
            prec = xc
            p.setPen(doux)
            p.drawText(QRectF(xc - 50, z.bottom() + 3, 100, mp["B"] - 3),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, txt)
        p.save()
        p.setClipRect(z.adjusted(-2, -8, 2, 1))
        # trous (PC éteint)
        for t0, t1 in self.trous:
            r = QRectF(self.X(t0), z.top(), self.X(t1) - self.X(t0), z.height())
            p.fillRect(r, theme.alpha(theme.c("eteint"), .12))
            if r.width() > 70 and not mp["mini"]:
                p.setPen(doux)
                p.setFont(theme.police("texte", 11, 500))
                p.drawText(r.adjusted(0, 4, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                           "PC éteint")
        # avenir grisé + trait « maintenant »
        if self.maintenant is not None and a < self.maintenant < b:
            xm = self.X(self.maintenant)
            p.fillRect(QRectF(xm, z.top(), z.right() - xm, z.height()), theme.alpha(theme.c("eteint"), .07))
            p.setPen(QPen(theme.alpha(doux, .5), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(xm, z.top()), QPointF(xm, z.bottom()))
        # séries
        for s in self.series:
            self._peindre_serie(p, s, z)
        occupe = []
        for s in self.series:
            if s.prevision:
                self._peindre_prevision(p, s, z, occupe)
        for s in self.series:
            if s.moyenne is not None and s.moyenne is not False:
                self._peindre_moyenne(p, s, z, occupe)
        for s in self.series:
            if s.pente and s.etats:
                self._peindre_pentes(p, s, z, occupe)
        p.restore()
        if self.zoome and not mp["mini"]:
            p.setFont(theme.police("texte", 11, 600))
            p.setPen(theme.c("att_txt"))
            p.drawText(QRectF(z.left(), 0, z.width(), 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       "zoom · double-clic : revenir")

    def _morceaux(self, s, a, b, z):
        """Morceaux continus (sans trou) visibles, réduits à ~2 points par pixel (min et max gardés)."""
        n = len(s.ts)
        i0 = max(0, bisect.bisect_left(s.ts, a) - 1)
        i1 = min(n, bisect.bisect_right(s.ts, b) + 1)
        morceaux, cour = [], []
        for i in range(i0, i1):
            v = s.vs[i]
            if v is None:
                if cour:
                    morceaux.append(cour)
                cour = []
                continue
            cour.append((s.ts[i], v, i))
        if cour:
            morceaux.append(cour)
        res = []
        largeur = max(1.0, z.width())
        for m in morceaux:
            if len(m) > 3 * largeur:
                col = {}
                ordre = []
                for t, v, i in m:
                    k = int(self.X(t, z))
                    if k not in col:
                        col[k] = [(t, v, i), (t, v, i)]
                        ordre.append(k)
                    else:
                        lo_, hi_ = col[k]
                        if v < lo_[1]:
                            col[k][0] = (t, v, i)
                        if v > hi_[1]:
                            col[k][1] = (t, v, i)
                m2 = []
                for k in ordre:
                    lo_, hi_ = col[k]
                    m2 += sorted({lo_, hi_}, key=lambda r: r[0])
                m = m2
            res.append(m)
        return res

    def _peindre_serie(self, p, s, z):
        a, b = self.xlim
        coul = theme.c(s.couleur)
        forme = s.forme_courante()
        bas = z.bottom()
        morceaux = []
        for m in self._morceaux(s, a, b, z):
            if not s.couleurs_etats:
                morceaux.append((s.couleur, m))
                continue
            cour, jeton = [m[0]], s.couleur_point(m[0][2])
            for r in m[1:]:
                j = s.couleur_point(r[2])
                if j != jeton:
                    morceaux.append((jeton, cour + [r]))       # le morceau suivant part du même point
                    cour, jeton = [r], j
                else:
                    cour.append(r)
            morceaux.append((jeton, cour))
        for jeton, m in morceaux:
            coul = theme.c(jeton)
            xy = [(self.X(t), self.Y(v)) for t, v, _i in m]
            if forme == "barres":
                pas_px = z.width() / max(1, (b - a) / max(1.0, self._pas_typique(s)))
                bw = max(1.0, pas_px - 1.5)
                p.setPen(Qt.PenStyle.NoPen)
                q = QColor(coul)
                q.setAlphaF(.85)
                p.setBrush(q)
                for x, y in xy:
                    p.drawRect(QRectF(x - bw / 2, y, bw, bas - y))
                continue
            if len(xy) == 1:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(coul)
                p.drawEllipse(QPointF(*xy[0]), 2, 2)
                continue
            if forme == "lisse":
                ch = chemin_lisse(xy)
            else:
                ch = QPainterPath()
                ch.moveTo(QPointF(*xy[0]))
                for k in range(1, len(xy)):
                    if forme == "marches":
                        ch.lineTo(QPointF(xy[k][0], xy[k - 1][1]))
                    ch.lineTo(QPointF(*xy[k]))
            if s.aire and forme in ("lisse", "ligne"):
                rempli = QPainterPath(ch)
                rempli.lineTo(QPointF(xy[-1][0], bas))
                rempli.lineTo(QPointF(xy[0][0], bas))
                rempli.closeSubpath()
                g = QLinearGradient(0, z.top(), 0, bas)
                g.setColorAt(0, theme.alpha(coul, .22))
                g.setColorAt(1, theme.alpha(coul, 0))
                p.fillPath(rempli, QBrush(g))
            ep = 1.8 if not theme.est_vif() else 1.6
            p.setPen(QPen(coul, ep, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin if forme != "marches" else Qt.PenJoinStyle.MiterJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(ch)

    def _pas_typique(self, s):
        if len(s.ts) < 2:
            return 60.0
        k = max(1, len(s.ts) // 50)
        ecarts = sorted(s.ts[i + 1] - s.ts[i] for i in range(0, len(s.ts) - 1, k))
        return max(1.0, ecarts[len(ecarts) // 2])

    def _pastille_texte(self, p, r, coul, txt):
        fond = QColor(theme.c("fond") if theme.est_vif() else theme.c("surface"))
        fond.setAlphaF(.85)
        p.setPen(QPen(theme.alpha(coul, .45), 1))
        p.setBrush(fond)
        rr = 0 if theme.est_vif() else r.height() / 2
        p.drawRoundedRect(r, rr, rr)
        p.setPen(coul)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)

    def _peindre_moyenne(self, p, s, z, occupe):
        a, b = self.xlim
        if s.moyenne is True:
            vals = s.valeurs_entre(a, b)
            if not vals:
                return
            moy = sum(vals) / len(vals)
        else:
            moy = float(s.moyenne)
        coul = theme.c(s.couleur)
        y = self.Y(moy)
        stylo = QPen(theme.alpha(coul, .85), 1, Qt.PenStyle.CustomDashLine)
        stylo.setDashPattern([4, 3])
        p.setPen(stylo)
        p.drawLine(QPointF(z.left(), y), QPointF(z.right(), y))
        if self._mp["mini"]:
            return
        f = theme.police("texte", 11, 600)
        p.setFont(f)
        txt = f"{s.texte_moyenne} {theme.nombre(moy, s.dec)}\u00a0{s.unite}"
        w = QFontMetricsF(f).horizontalAdvance(txt) + 4
        r = QRectF(z.left() + 6, y - 22, w + 12, 18)
        if r.top() < z.top():
            r.moveTop(y + 4)
        self._pastille_texte(p, r, coul, txt)
        occupe.append(r)

    def _peindre_prevision(self, p, s, z, occupe):
        (t0, v0), (t1, v1) = s.prevision[0], s.prevision[-1]
        coul = theme.c(s.couleur)
        stylo = QPen(coul, 1.6, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.RoundCap)
        stylo.setDashPattern([1.5, 3.5])
        p.setPen(stylo)
        p.drawLine(QPointF(self.X(t0), self.Y(v0)), QPointF(self.X(t1), self.Y(v1)))
        a, b = self.xlim
        if a <= t1 <= b and not self._mp["mini"]:
            c = QPointF(self.X(t1), self.Y(v1))
            p.setPen(QPen(theme.c("surface"), 2))
            p.setBrush(coul)
            p.drawEllipse(c, 4.5, 4.5)
            f = theme.police("texte", 11.5, 700)
            p.setFont(f)
            txt = f"{theme.nombre(v1, 0)}\u00a0{s.unite} · {heure(t1)}"
            w = QFontMetricsF(f).horizontalAdvance(txt) + 16
            x0 = c.x() - w - 10 if c.x() - w - 10 > z.left() else c.x() + 10
            r = QRectF(x0, c.y() - 26 if v1 <= (self._yl[0] + self._yl[1]) / 2 else c.y() + 8, w, 20)
            self._pastille_texte(p, r, coul, txt)
            occupe.append(r)

    def phases(self, s):
        """Phases de charge / décharge de la série : [(i0, i1, genre, pente unité/h)] (régression linéaire)."""
        res = []
        if not s.etats:
            return res
        i = 0
        n = len(s.ts)
        while i < n:
            g = ETATS_PENTE.get(s.etats[i])
            j = i
            while j + 1 < n and ETATS_PENTE.get(s.etats[j + 1]) == g and s.vs[j + 1] is not None:
                j += 1
            if g and j - i >= 2:
                pts = [(s.ts[k], s.vs[k]) for k in range(i, j + 1) if s.vs[k] is not None]
                mt = sum(t for t, _v in pts) / len(pts)
                mv = sum(v for _t, v in pts) / len(pts)
                num = sum((t - mt) * (v - mv) for t, v in pts)
                den = sum((t - mt) ** 2 for t, _v in pts)
                if den > 0:
                    res.append((i, j, g, num / den * 3600))
            i = j + 1
        return res

    def pente_au(self, s, i):
        for i0, i1, g, r in self.phases(s):
            if i0 <= i <= i1:
                return g, r
        return None

    def _peindre_pentes(self, p, s, z, occupe):
        a, b = self.xlim
        largeur = b - a
        f = theme.police("texte", 11.5, 700)
        p.setFont(f)
        fm = QFontMetricsF(f)
        for i0, i1, g, r in self.phases(s):
            v0, v1 = max(s.ts[i0], a), min(s.ts[i1], b)
            if v1 - v0 < largeur * .07:
                continue
            tm = (v0 + v1) / 2
            j = s.proche(tm)
            if j is None or s.vs[j] is None:
                continue
            x, y = self.X(s.ts[j]), self.Y(s.vs[j])
            txt = signe(r, 1, f"\u00a0{s.unite}/h")
            w = fm.horizontalAdvance(txt) + 14
            coul = theme.c("ok") if g == "charge" else theme.c(s.couleur)
            essais = ([QRectF(x + 8, y - 28, w, 20), QRectF(x + 8, y + 8, w, 20), QRectF(x - w - 8, y + 8, w, 20)]
                      if g == "decharge" else
                      [QRectF(x - w - 10, y - 4, w, 20), QRectF(x + 10, y - 4, w, 20), QRectF(x + 10, y + 16, w, 20)])
            rr = next((q for q in essais if z.contains(q) and not any(q.intersects(o) for o in occupe)), None)
            if rr is None:
                continue
            occupe.append(rr)
            self._pastille_texte(p, rr, coul, txt)

    def _peindre_survol(self, p):
        s = self._souris
        if s is None or self._appui is not None or not any(x.ts for x in self.series) or not hasattr(self, "_z"):
            return
        z = self._z
        if not (z.left() - 2 <= s.x() <= z.right() + 2):
            return
        info = self._infos_survol(s.x())
        if info is None:
            return
        x, pts = info["x"], info["points"]
        stylo = QPen(theme.alpha(theme.c("doux"), .7), 1)
        p.setPen(stylo)
        p.drawLine(QPointF(round(x) + .5, z.top()), QPointF(round(x) + .5, z.bottom()))
        bord = theme.c("fond") if theme.est_vif() else theme.c("surface")
        for coul, y in pts:
            p.setPen(QPen(bord, 2.5))
            p.setBrush(coul)
            p.drawEllipse(QPointF(x, y), 5, 5)

    def _infos_survol(self, xs):
        z = self._z
        t = self.T_(xs)
        ref = next((s for s in self.series if s.ts), None)
        if ref is None:
            return None
        i = ref.proche(t)
        if i is None:
            return None
        t_ref = ref.ts[i]
        x = self.X(t_ref)
        pas = self._pas_typique(ref)
        points, lignes = [], []
        for s in self.series:
            j = s.proche(t_ref, tolerance=max(pas, self._pas_typique(s)) * 1.5)
            if j is None or s.vs[j] is None:
                lignes.append((theme.c(s.couleur), s.nom, "—", "pas de mesure"))
                continue
            v = s.vs[j]
            y = self.Y(v)
            points.append((theme.c(s.couleur_point(j)), y))
            suite = []
            if s.etats and j < len(s.etats) and s.etats[j]:
                suite.append(s.etats[j])
            if s.suffixe:
                suite.append(s.suffixe)
            if s.pente:
                pr = self.pente_au(s, j)
                if pr:
                    suite.append(signe(pr[1], 1, f"\u00a0{s.unite}/h"))
            lignes.append((theme.c(s.couleur_point(j)), s.nom, f"{theme.nombre(v, s.dec)}\u00a0{s.unite}", " · ".join(suite)))
        a, b = self.xlim
        date = self.date_bulle if self.date_bulle is not None else (b - a > 6 * 3600)
        return {"x": x, "t": t_ref, "points": points, "lignes": lignes, "entete": heure(t_ref, date),
                "ymin": min([y for _c, y in points] + [z.center().y()]) if points else z.center().y(),
                "multi": len(self.series) > 1}

    def _placer_bulle(self):
        if self._souris is None or not hasattr(self, "_z"):
            return
        info = self._infos_survol(self._souris.x())
        fen = self.window()
        if info is None or fen is None:
            if self._bulle:
                self._bulle.hide()
            return
        if self._bulle is None or self._bulle.parentWidget() is not fen:
            self._bulle = Bulle(fen)
        b = self._bulle
        b.definir(info["entete"], info["lignes"])
        bw, bh = b.boite.width(), b.boite.height()
        z = self._z
        x = info["x"]
        bx = x + 14 if self.mapTo(fen, QPointF(x + 14 + bw, 0)).x() <= fen.width() - 4 else x - 14 - bw
        if info["multi"]:
            by = min(max(z.top(), info["ymin"] - bh / 2), z.bottom() - bh)
        else:
            by = info["ymin"] - bh - 12
            if self.mapTo(fen, QPointF(0, by)).y() < 2:
                by = info["ymin"] + 14
        pos = self.mapTo(fen, QPointF(bx, by))
        b.placer(pos.x(), pos.y())

    # ------------------------------------------------------------------------------------------- souris
    def survoler(self, x):
        """Survol simulé à l'abscisse x (px du widget) : captures et tests."""
        if self._image is None:
            self.grab()
        self._souris = QPointF(x, self.height() / 2)
        self.update()
        self._placer_bulle()

    def quitter(self):
        self._souris = None
        if self._bulle is not None:
            self._bulle.hide()
        self.update()

    def leaveEvent(self, e):
        self.quitter()

    def hideEvent(self, e):
        self.quitter()
        super().hideEvent(e)

    def mouseMoveEvent(self, e):
        self._souris = e.position()
        if self._appui and self.interactif and not self.suiveur:
            x_px, xlim0, bouge = self._appui
            if not bouge and abs(e.position().x() - x_px) < 5:
                return
            self._appui = (x_px, xlim0, True)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._bulle:
                self._bulle.hide()
            dt = (e.position().x() - x_px) / self._z.width() * (xlim0[1] - xlim0[0])
            lo, hi = self.bornes()
            x0 = min(max(xlim0[0] - dt, lo), hi - (xlim0[1] - xlim0[0]))
            self.xlim = (x0, x0 + xlim0[1] - xlim0[0])
            self.zoome = True
            self.ylim_zoom = None
            self.vue_changee.emit(*self.xlim)
            self.rafraichir()
            return
        self.update()
        self._placer_bulle()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.xlim:
            self._appui = (e.position().x(), self.xlim, False)

    def mouseReleaseEvent(self, e):
        appui, self._appui = self._appui, None
        self.unsetCursor()
        if not appui:
            return
        if appui[2]:
            self.ylim_zoom = self._ylim_auto(self.xlim)
            self.rafraichir()
        elif hasattr(self, "_z"):
            self.clic_temps.emit(self.T_(e.position().x()))

    def mouseDoubleClickEvent(self, e):
        if not self.interactif or self.suiveur:
            return
        self._appui = None
        self.zoome = False
        self.animer_vers(self.vue_defaut(), None)

    def wheelEvent(self, e):
        if not self.interactif or self.suiveur or not self.xlim or not hasattr(self, "_z"):
            e.ignore()
            return
        dy = e.angleDelta().y()
        if not dy:
            e.ignore()
            return
        t = self.T_(e.position().x())
        base = self.xlim
        f = .75 if dy > 0 else 1 / .75
        lo, hi = self.bornes()
        largeur = min(max((base[1] - base[0]) * f, self.largeur_min_s), hi - lo)
        k = (t - base[0]) / (base[1] - base[0])
        x0 = min(max(t - k * largeur, lo), hi - largeur)
        cible = (x0, x0 + largeur)
        defaut = self.vue_defaut()
        self.zoome = abs(largeur - (defaut[1] - defaut[0])) > 1 or abs(x0 - defaut[0]) > 1
        self.animer_vers(cible, self._ylim_auto(cible) if self.zoome else None, 220)
        e.accept()

    def animer_vers(self, xcible, ycible=None, duree=300):
        if self._anim is not None:
            self._anim.stop()
        x0 = self.xlim
        y0 = self.ylim()
        y1 = ycible if ycible is not None else (
            (self.ymin_fixe, self.ymax_fixe) if self.ymin_fixe is not None and self.ymax_fixe is not None
            else self._ylim_auto(xcible))
        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(duree)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def pas(k):
            k = float(k)
            self.xlim = tuple(a + (b - a) * k for a, b in zip(x0, xcible))
            self.ylim_zoom = tuple(a + (b - a) * k for a, b in zip(y0, y1))
            self.vue_changee.emit(*self.xlim)
            self.rafraichir()

        def fin():
            self.xlim = xcible
            self.ylim_zoom = ycible
            self.rafraichir()
        anim.valueChanged.connect(pas)
        anim.finished.connect(fin)
        self._anim = anim
        anim.start()
