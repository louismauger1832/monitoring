"""J4 (design interactif, demande de Louis du 02/12/2026 : « interactif comme un React Native ») : briques
d'animation physiques communes, dessinées au QPainter.

- Ressort : animation par ressort amorti (raideur, amortissement), reprise à la vitesse courante quand la cible
  change (comme les springs de React Native / Reanimated) : rien ne « saute ».
- Horloge : UN seul minuteur partagé (60 i/s) pour toutes les animations continues (pastilles qui respirent,
  courbes) : sur le PC de Louis ça coûte peu, et rien ne tourne quand la fenêtre est réduite.
- Ondes : onde qui part du point cliqué (retour au toucher), à dessiner dans un QPainterPath.
- ChiffreRoulant : QLabel dont les chiffres qui changent roulent verticalement (compteur), le reste ne bouge pas.
- Courbe : mini-graphe en direct (aire en dégradé, dernier point qui pulse), nouvelle valeur qui glisse.
- ProfondeurVerre (J8, pattern D) : passage d'une page à l'autre, l'ancienne recule et se voile, la nouvelle
  avance ; avec élément partagé (la carte cliquée s'agrandit en page).
"""
import math
import os
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QRegion, QTransform)
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QSizePolicy, QWidget

from . import theme


# ---------------------------------------------------------------------------------------------- vitesse commune
# J10 lot J (Louis, 05/12/2026 : « je veux que les anims soient un peu plus rapides ») : UN réglage pour toute
# l'interface. VITESSE = 1,0 : rythme d'avant (J4 à J10 lot H) ; 1,4 : environ 30 % plus court.
# - Ressort : le temps du ressort avance VITESSE fois plus vite (équivaut à raideur × V² et amortissement × V) :
#   même rapport d'amortissement, donc ni plus ni moins de rebond qu'avant, seulement plus tôt au repos.
# - durées fixes (widgets.anim_valeur, widgets.apparaitre, Ondes, ProfondeurVerre) : divisées par VITESSE.
# Hors champ, volontairement : la dérive lente du fond et sa lueur (widgets.Fond / _Ressort1D, lot H), les
# minuteurs de données, l'Horloge (60 i/s).
VITESSE = 1.4
DUREE_TRANSITION = 0.35 / VITESSE      # ProfondeurVerre : 0,35 s avant le lot J → 0,25 s
DUREE_ONDE = 0.65 / VITESSE            # onde de clic : 0,65 s → 0,46 s


def duree_ms(ms):
    """Durée (ms) d'une animation de l'interface au rythme commun (VITESSE)."""
    return max(1, int(round(ms / VITESSE)))


# ---------------------------------------------------------------------------------------------- cadence de l'écran
# 1.6 (Louis, 22/12/2026 : « je veux que le site soit à 240 Hz constant », choix « 240 en mouvement ») : l'Horloge bat à
# la fréquence de l'écran où se trouve la fenêtre (240 Hz → 4 ms), seulement pendant une animation.
PERIODE_REPLI_MS = 16
PERIODE_MIN_MS = 4            # 250 i/s : au-delà, un minuteur Qt en ms entières ne suit plus


def periode_pour(hz):
    """Période (ms entières) d'un écran à `hz` ; jamais plus lente que les 16 ms d'avant."""
    if not hz or hz < 30:
        return PERIODE_REPLI_MS
    return max(PERIODE_MIN_MS, min(PERIODE_REPLI_MS, int(1000.0 / hz + .01)))


def regler_ecran(hz):
    """Fréquence de l'écran courant (Fenetre : à l'affichage et au changement d'écran)."""
    Horloge.PERIODE_MS = periode_pour(hz)
    Horloge.HZ = float(hz or 60)
    h = Horloge._instance
    if h is not None:
        h.reprendre_cadence()


# ---------------------------------------------------------------------------------------------- horloge partagée
class _HorlogeBase(QObject):
    """Minuteur partagé. 03/12/2026 (testeur) : les abonnés sont gardés dans une liste et ceux dont le widget a été
    détruit en pleine animation sont retirés tout seuls (avant : 39 abonnés fantômes, horloge jamais arrêtée)."""
    PERIODE_MS = 16
    _instance = None

    @classmethod
    def get(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__(QApplication.instance())
        self.t = QTimer(self)
        self.t.setTimerType(Qt.TimerType.PreciseTimer)
        self.t.timeout.connect(self._tic)
        self._abonnes = []
        self._dernier = time.perf_counter()

    def abonner(self, fn):
        if fn not in self._abonnes:
            self._abonnes.append(fn)
        if not self.t.isActive():
            self._dernier = time.perf_counter()
            self.t.start(self.PERIODE_MS)

    def desabonner(self, fn):
        try:
            self._abonnes.remove(fn)
        except ValueError:
            pass
        if not self._abonnes:
            self.t.stop()

    @property
    def nb_abonnes(self):
        return len(self._abonnes)

    def _vivant(self, fn):
        proprio = getattr(fn, "__self__", None)
        if isinstance(proprio, QObject):
            try:
                import shiboken6
                return shiboken6.isValid(proprio)
            except Exception:  # noqa: BLE001
                return True
        return True

    def _dt(self):
        maintenant = time.perf_counter()
        dt = min(0.05, maintenant - self._dernier)    # au plus 50 ms : pas de saut après un gel
        self._dernier = maintenant
        return dt

    def _tic(self):
        if not self._permis():
            return
        dt = self._dt()
        for fn in list(self._abonnes):
            if not self._vivant(fn):
                self.desabonner(fn)
                continue
            try:
                fn(dt)
            except RuntimeError:                       # objet C++ détruit pendant l'appel
                self.desabonner(fn)
        if not self._abonnes:
            self.t.stop()

    def _permis(self):
        return True


class Horloge(_HorlogeBase):
    """Ressorts, transitions, ondes : une image par rafraîchissement de l'écran (regler_ecran).

    PC qui ne suit pas (images plus longues que la période) : la période s'allonge juste ce qu'il faut (16 ms au plus)
    pour garder un rythme régulier ; la pleine cadence est retentée à l'animation suivante. `mesure` : (images/s,
    pire écart en ms) de la dernière animation d'au moins 0,15 s."""
    PERIODE_MS = PERIODE_REPLI_MS
    HZ = 60.0
    _instance = None

    def __init__(self):
        super().__init__()
        self.mesure = None
        self._n = 0
        self._debut = self._avant = 0.0
        self._pire = 0.0
        self._fenetre = []

    def reprendre_cadence(self):
        if self.t.isActive() and self.t.interval() != self.PERIODE_MS:
            self.t.setInterval(self.PERIODE_MS)
        self._fenetre = []

    def abonner(self, fn):
        if not self.t.isActive():
            self._n = 0
            self._pire = 0.0
            self._fenetre = []
            self._debut = self._avant = time.perf_counter()
        super().abonner(fn)

    def _tic(self):
        maintenant = time.perf_counter()
        ecart = (maintenant - self._avant) * 1000
        self._avant = maintenant
        self._n += 1
        if self._n > 1:
            self._pire = max(self._pire, ecart)
            self._fenetre.append(ecart)
        if len(self._fenetre) >= 12:
            moyen = sum(self._fenetre) / len(self._fenetre)
            self._fenetre = []
            if moyen > 1.35 * self.t.interval() and self.t.interval() < PERIODE_REPLI_MS:
                self.t.setInterval(min(PERIODE_REPLI_MS, int(math.ceil(moyen))))
        duree = maintenant - self._debut
        if self._n > 2 and duree >= .15:
            self.mesure = (self._n / duree, self._pire)
        super()._tic()


class AnimValeur(QObject):
    """Valeur animée d'une durée fixe, sur l'Horloge (1.6). Remplace QVariantAnimation, que Qt bat à ~60 i/s quoi que
    fasse l'écran. Se détruit à la fin ou à l'arrêt ; `stop()` n'appelle pas `fini`."""

    def __init__(self, parent, debut, fin, ms, courbe, quand, fini=None, delai=0):
        super().__init__(parent)
        self.a, self.b, self.ms, self.courbe = float(debut), float(fin), max(1, ms), courbe
        self.quand, self.fini = quand, fini
        self.t = -float(delai)
        self.active = True
        if delai <= 0:
            quand(self.a)
        Horloge.get().abonner(self._pas)

    def _pas(self, dt):
        if not self.active:
            return
        self.t += dt * 1000
        if self.t < 0:
            return
        k = min(1.0, self.t / self.ms)
        try:
            self.quand(self.a + (self.b - self.a) * self.courbe.valueForProgress(k) if k < 1 else self.b)
            if k >= 1 and self.active:
                self.stop()
                if self.fini:
                    self.fini()
        except RuntimeError:                      # widget détruit
            self.stop()

    def stop(self):
        if not self.active:
            return
        self.active = False
        Horloge.get().desabonner(self._pas)
        try:
            self.deleteLater()
        except RuntimeError:
            pass


class HorlogeLente(_HorlogeBase):
    """Animations d'ambiance (respiration, point qui pulse) : 15 images/s ; rien quand la fenêtre n'est pas active."""
    PERIODE_MS = 66
    _instance = None

    def _permis(self):
        app = QApplication.instance()
        return not (app and app.activeWindow() is None and os.environ.get("QT_QPA_PLATFORM") != "offscreen")


def phase():
    """Temps continu (s) pour les animations cycliques (respiration)."""
    return time.perf_counter()


# ---------------------------------------------------------------------------------------------- ressort
class Ressort(QObject):
    """Valeur qui rejoint sa cible comme un ressort amorti. `quand(v)` à chaque pas ; `fini()` à l'arrêt.

    Réglages type (comme React Native) : raideur 180-420, amortissement 18-28 (≈ 2·√raideur = sans rebond).
    Raideur / amortissement donnés au rythme d'origine : le pas applique VITESSE (lot J).
    """

    def __init__(self, parent, valeur=0.0, raideur=260.0, amortissement=22.0, quand=None, fini=None):
        super().__init__(parent)
        self.valeur = float(valeur)
        self.cible = float(valeur)
        self.vitesse = 0.0
        self.k = raideur
        self.c = amortissement
        self.quand = quand
        self.fini = fini
        self._actif = False

    def vers(self, cible, vitesse=None):
        self.cible = float(cible)
        if vitesse is not None:
            self.vitesse = float(vitesse)
        if not self._actif:
            self._actif = True
            Horloge.get().abonner(self._pas)

    def poser(self, v):
        self.valeur = self.cible = float(v)
        self.vitesse = 0.0
        if self.quand:
            self.quand(self.valeur)

    def _pas(self, dt):
        try:
            # quelques sous-pas : stable même à 20 i/s ; temps du ressort × VITESSE (lot J, voir en tête)
            h = dt * VITESSE / 4
            for _ in range(4):
                a = -self.k * (self.valeur - self.cible) - self.c * self.vitesse
                self.vitesse += a * h
                self.valeur += self.vitesse * h
            if abs(self.valeur - self.cible) < 1e-3 and abs(self.vitesse) < 1e-2:
                self.valeur = self.cible
                self.vitesse = 0.0
                self._actif = False
                Horloge.get().desabonner(self._pas)
                if self.quand:
                    self.quand(self.valeur)
                if self.fini:
                    self.fini()
                return
            if self.quand:
                self.quand(self.valeur)
        except RuntimeError:          # widget détruit
            self._actif = False
            Horloge.get().desabonner(self._pas)


# ---------------------------------------------------------------------------------------------- ondes
class Ondes:
    """Ondes de clic d'un widget : `lancer(pos)`, puis `dessiner(p, chemin, couleur)` dans paintEvent."""
    DUREE = DUREE_ONDE

    def __init__(self, widget):
        self.w = widget
        self.liste = []          # [pos, t0]
        self._abonne = False

    def lancer(self, pos):
        self.liste.append([QPointF(pos), phase()])
        if not self._abonne:
            self._abonne = True
            Horloge.get().abonner(self._tic)

    def _tic(self, dt):
        try:
            maintenant = phase()
            self.liste = [o for o in self.liste if maintenant - o[1] < self.DUREE]
            self.w.update()
            if not self.liste:
                self._abonne = False
                Horloge.get().desabonner(self._tic)
        except RuntimeError:
            self._abonne = False
            Horloge.get().desabonner(self._tic)

    def dessiner(self, p, chemin, couleur, force=0.22):
        if not self.liste:
            return
        r = chemin.boundingRect()
        rmax = math.hypot(r.width(), r.height())
        maintenant = phase()
        p.save()
        p.setClipPath(chemin)
        p.setPen(Qt.PenStyle.NoPen)
        for pos, t0 in self.liste:
            k = min(1.0, (maintenant - t0) / self.DUREE)
            e = 1 - (1 - k) ** 3
            c = QColor(couleur)
            c.setAlphaF(force * (1 - k))
            p.setBrush(c)
            p.drawEllipse(pos, rmax * e, rmax * e)
        p.restore()


# ---------------------------------------------------------------------------------------------- chiffres qui roulent
class ChiffreRoulant(QLabel):
    """QLabel dont les caractères qui changent roulent (ancien qui monte et s'efface, nouveau qui arrive d'en
    dessous) : les compteurs « vivent » à chaque mesure. Texte identique ou premier affichage : rien ne bouge.

    J8 correcteur (texte fantôme « à l'instant » sous « il y a 2 s » dans la pilule « En direct ») : entre deux textes
    de forme différente (mots changés, pas seulement les nombres), le roulement caractère par caractère posait les
    lettres de l'ancien texte aux places des nouvelles (mélange illisible pendant ~0,5 s). Désormais le texte entier
    monte et s'efface, le nouveau arrive entier ; seuls les nombres d'un même gabarit roulent chiffre par chiffre."""

    def __init__(self, t="", parent=None):
        super().__init__(t, parent)
        self._entier = False
        self._ancien = None
        self._k = 1.0
        self._monte = True
        self._r = Ressort(self, 1.0, 230, 24, quand=self._maj)

    def setText(self, t):
        t = str(t)
        avant = self.text()
        if t == avant:
            return
        super().setText(t)
        if not avant or avant == "—" or not self.isVisible():
            self._ancien = None
            return
        self._ancien = avant
        self._entier = _gabarit(t) != _gabarit(avant)       # mots différents : fondu du texte entier
        self._monte = _nombre(t) >= _nombre(avant)
        self._r.poser(0.0)
        self._r.vers(1.0)

    def _maj(self, k):
        self._k = k
        if k >= 1.0:
            self._ancien = None
        self.update()

    def paintEvent(self, e):
        if self._ancien is None or self._k >= 1.0:
            return super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self.font())
        couleur = self.palette().color(self.foregroundRole())
        fm = QFontMetricsF(self.font())
        neuf, vieux = self.text(), self._ancien
        largeur = fm.horizontalAdvance(neuf)
        r = QRectF(self.contentsRect())
        al = self.alignment()
        if al & Qt.AlignmentFlag.AlignRight:
            x0 = r.right() - largeur
        elif al & Qt.AlignmentFlag.AlignHCenter:
            x0 = r.center().x() - largeur / 2
        else:
            x0 = r.left()
        base = r.center().y() + (fm.ascent() - fm.descent()) / 2
        h = fm.height() * .8
        k = max(0.0, min(1.25, self._k))
        sens = -1 if self._monte else 1
        if self._entier:
            lv = fm.horizontalAdvance(vieux)
            xv = (r.right() - lv if al & Qt.AlignmentFlag.AlignRight else
                  r.center().x() - lv / 2 if al & Qt.AlignmentFlag.AlignHCenter else r.left())
            c1 = QColor(couleur)
            c1.setAlphaF(couleur.alphaF() * max(0.0, 1 - k))
            p.setPen(c1)
            p.drawText(QPointF(xv, base + sens * h * k), vieux)
            c2 = QColor(couleur)
            c2.setAlphaF(couleur.alphaF() * min(1.0, k))
            p.setPen(c2)
            p.drawText(QPointF(x0, base - sens * h * (1 - k)), neuf)
            p.end()
            return
        # aligne les deux textes à droite pour les chiffres (unités fixes), sinon caractère par caractère
        vieux = vieux.rjust(len(neuf)) if len(vieux) < len(neuf) else vieux
        decal = len(vieux) - len(neuf)
        x = x0
        for i, ch in enumerate(neuf):
            w = fm.horizontalAdvance(ch)
            ancien = vieux[i + decal] if 0 <= i + decal < len(vieux) else " "
            if ancien == ch:
                p.setPen(couleur)
                p.drawText(QPointF(x, base), ch)
            else:
                c1 = QColor(couleur)
                c1.setAlphaF(couleur.alphaF() * max(0.0, 1 - k))
                p.setPen(c1)
                p.drawText(QPointF(x, base + sens * h * k), ancien)
                c2 = QColor(couleur)
                c2.setAlphaF(couleur.alphaF() * min(1.0, k))
                p.setPen(c2)
                p.drawText(QPointF(x, base - sens * h * (1 - k)), ch)
            x += w
        p.end()


def _gabarit(t):
    """Forme d'un texte sans ses nombres : « il y a 2 s » et « il y a 12 s » ont le même gabarit."""
    sortie = []
    for c in t:
        c = "#" if c.isdigit() or c in ",." else c
        if not (c == "#" and sortie and sortie[-1] == "#"):
            sortie.append(c)
    return "".join(sortie).strip()


def _nombre(t):
    chiffres = "".join(c for c in t if c.isdigit() or c in ",.")
    try:
        return float(chiffres.replace(",", ".")) if chiffres else 0.0
    except ValueError:
        return 0.0


# ---------------------------------------------------------------------------------------------- courbe en direct
class Courbe(QWidget):
    """Mini-graphe en direct (60 dernières mesures) : aire en dégradé, trait lissé, dernier point qui pulse ;
    une nouvelle valeur fait glisser la courbe vers la gauche (ressort)."""

    def __init__(self, titre="", unite="", maxi=None, couleur="bleu", parent=None):
        super().__init__(parent)
        self.titre, self.unite, self.maxi, self.nom_couleur = titre, unite, maxi, couleur
        self.valeurs = []
        self._glisse = 0.0
        self._r = Ressort(self, 0.0, 120, 18, quand=self._maj)
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._vivant = False

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(160, 70)

    def remplir(self, valeurs):
        """Toutes les valeurs d'un coup (changement de page) : pas d'animation."""
        self.valeurs = [v for v in valeurs if v is not None][-60:]
        self.update()

    def ajouter(self, v):
        if v is None:
            return
        self.valeurs = (self.valeurs + [float(v)])[-60:]
        if len(self.valeurs) > 2 and self.isVisible():
            self._r.poser(1.0)
            self._r.vers(0.0)
        self.update()

    def _maj(self, v):
        self._glisse = v
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        if not self._vivant:
            self._vivant = True
            HorlogeLente.get().abonner(self._tic)

    def hideEvent(self, e):
        super().hideEvent(e)
        if self._vivant:
            self._vivant = False
            HorlogeLente.get().desabonner(self._tic)

    def _tic(self, dt):
        try:
            # seul le point qui pulse change : on ne redessine que son coin
            if getattr(self, "_dernier_pt", None) is not None:
                x, y = self._dernier_pt
                self.update(int(x) - 12, int(y) - 12, 24, 24)
        except RuntimeError:
            HorlogeLente.get().desabonner(self._tic)

    def paintEvent(self, e):
        t = theme.courant()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 18, -2, -4)
        coul = t.get(self.nom_couleur, t["bleu"])
        # titre et dernière valeur
        p.setFont(theme.police(11.5, QFont.Weight.DemiBold))
        p.setPen(t["discret"])
        p.drawText(QRectF(r.left(), 0, r.width(), 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self.titre)
        if self.valeurs:
            dern = self.valeurs[-1]
            txt = (f"{dern:.0f}" if abs(dern) >= 10 else f"{dern:.1f}".replace(".", ",")) + self.unite
            p.setPen(t["texte"])
            p.drawText(QRectF(r.left(), 0, r.width(), 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, txt)
        if len(self.valeurs) < 2:
            p.setPen(QPen(t["piste"], 1.2, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))
            p.end()
            return
        vals = self.valeurs
        if self.maxi is not None:
            haut, bas = self.maxi, 0.0
        else:                                       # échelle autour des valeurs (température : 40-55 °C)
            ecart = max(2.0, max(vals) - min(vals))
            haut, bas = max(vals) + ecart * .35, min(vals) - ecart * .6
        n = len(vals)
        pas = r.width() / max(19, n - 1)     # peu de mesures : la courbe occupe quand même la largeur
        x_fin = r.right() + self._glisse * pas
        pts = [QPointF(x_fin - (n - 1 - i) * pas, r.bottom() - (v - bas) / max(1e-9, haut - bas) * r.height())
               for i, v in enumerate(vals)]
        chemin = QPainterPath(pts[0])
        for a, b in zip(pts, pts[1:]):                      # lissage : courbes de Bézier à mi-chemin
            mx = (a.x() + b.x()) / 2
            chemin.cubicTo(QPointF(mx, a.y()), QPointF(mx, b.y()), b)
        p.save()
        p.setClipRect(r.adjusted(-1, -6, 1, 4))
        aire = QPainterPath(chemin)
        aire.lineTo(QPointF(pts[-1].x(), r.bottom()))
        aire.lineTo(QPointF(pts[0].x(), r.bottom()))
        aire.closeSubpath()
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        c1, c2 = QColor(coul), QColor(coul)
        c1.setAlphaF(.32)
        c2.setAlphaF(0)
        g.setColorAt(0, c1)
        g.setColorAt(1, c2)
        p.fillPath(aire, QBrush(g))
        p.setPen(QPen(coul, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(chemin)
        p.restore()
        # dernier point qui pulse
        k = (math.sin(phase() * 2 * math.pi / 1.6) + 1) / 2
        dp = pts[-1]
        self._dernier_pt = (dp.x(), dp.y())
        halo = QColor(coul)
        halo.setAlphaF(.18 + .22 * k)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(dp, 5 + 3 * k, 5 + 3 * k)
        p.setBrush(coul)
        p.drawEllipse(dp, 3.2, 3.2)
        p.end()


# ---------------------------------------------------------------------------------------------- curseur réel
def curseur_dans(widget):
    """(dedans, position locale) d'après la VRAIE position du curseur (QCursor), pas les événements de souris :
    au-dessus d'un texte, la carte ne reçoit pas les mouvements (testeur, 03/12/2026). En rendu sans écran
    (essais), on ne sait pas : (None, None)."""
    from PySide6.QtGui import QCursor, QGuiApplication
    if QGuiApplication.platformName() == "offscreen":
        return None, None
    try:
        pos = widget.mapFromGlobal(QCursor.pos())
    except RuntimeError:
        return False, None
    return widget.isVisible() and widget.rect().contains(pos), pos


class FiletSurvol(QObject):
    """Filet de sécurité du survol (testeur, 03/12/2026) : tant que l'élément est allumé, toutes les 250 ms on vérifie
    que le curseur est encore dessus ; sinon on appelle `sortie()` (Qt rate parfois l'événement de sortie : bord de
    fenêtre, barre de titre, mise à l'échelle)."""

    def __init__(self, widget, sortie):
        super().__init__(widget)
        self.w, self.sortie = widget, sortie
        self.t = QTimer(self)
        self.t.timeout.connect(self._verifier)

    def armer(self):
        self.t.start(250)

    def desarmer(self):
        self.t.stop()

    def _verifier(self):
        dedans, _ = curseur_dans(self.w)
        if dedans is False:
            self.t.stop()
            self.sortie()


# ---------------------------------------------------------------------------------------------- transition « profondeur verre »
def _ressort_temps(k, amorti=.85):
    """Ressort amorti en fonction du temps (0 → 1, léger dépassement), comme la planche du pattern D."""
    if k >= 1:
        return 1.0
    return 1 - math.exp(-6 * k * amorti) * math.cos(2 * math.pi * 1.25 * k * (1 - amorti * .5))


class _MarquePeinte(QObject):
    """Note sur la fenêtre qu'elle a reçu au moins un dessin (sa mémoire d'affichage existe alors)."""

    EFFACER = (QEvent.Hide, QEvent.WinIdChange, QEvent.PlatformSurface)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Paint:
            obj.setProperty("_monitoring_peinte", True)
        elif t in self.EFFACER:                  # fenêtre native cachée / recréée : nouvelle mémoire d'affichage
            obj.setProperty("_monitoring_peinte", False)
        return False


_MARQUE = None


def _fenetre_prete(fen):
    global _MARQUE
    try:
        wh = fen.windowHandle()
        if wh is None or not wh.isExposed() or not fen.isVisible():
            return False
        if fen.property("_monitoring_peinte"):
            return True
        if _MARQUE is None:
            _MARQUE = _MarquePeinte()
        if not fen.property("_monitoring_filtre"):
            fen.installEventFilter(_MARQUE)      # permanent : remet / efface la marque à chaque dessin / recréation
            fen.setProperty("_monitoring_filtre", True)
        fen.update()
    except RuntimeError:
        pass
    return False


def image_affichee(widget):
    """Pixels DÉJÀ affichés de `widget` (mémoire d'affichage de la fenêtre) : simple copie (2-8 ms en Full HD), rien
    n'est redessiné. Pendant une transition, c'est l'image composée à l'écran (clics rapides sans saut).
    Repli si la mémoire d'affichage n'est pas une image : widget.grab()."""
    fen = widget.window()
    # 06/12/2026 (plantage chez Louis, « access violation » dans paintDevice()) : sous Windows, la mémoire d'affichage
    # n'existe qu'après le premier dessin de la fenêtre ; avant (1re mesure reçue juste après show()), paintDevice()
    # lit un pointeur vide et tue l'appli sans message. On ne la lit donc que si la fenêtre est exposée ET a déjà été
    # dessinée au moins une fois (repéré par _MarquePeinte) ; sinon grab().
    if not _fenetre_prete(fen):
        return widget.grab()
    try:
        bs = fen.backingStore()
        # garde sans état (relecteur 06/12) : mémoire neuve (fenêtre native recréée) = taille vide ou différente
        if bs is None or bs.size().isEmpty() or bs.size() != fen.size():
            return widget.grab()
        dev = bs.paintDevice()
    except (RuntimeError, AttributeError):
        dev = None
    if isinstance(dev, QImage) and not dev.isNull():
        dpr = dev.devicePixelRatio()
        o = widget.mapTo(fen, QPoint(0, 0))
        zone = QRect(round(o.x() * dpr), round(o.y() * dpr), round(widget.width() * dpr), round(widget.height() * dpr))
        if dev.rect().contains(zone):
            im = dev.copy(zone)
            im.setDevicePixelRatio(dpr)
            return QPixmap.fromImage(im)
    return widget.grab()


def _dessiner_fond_sous(p, widget):
    """Fond de la fenêtre sous `widget` (widgets.Fond.dessiner_sous), sinon couleur de fond du thème."""
    fen = widget.window()
    if hasattr(fen, "dessiner_sous"):
        fen.dessiner_sous(p, widget)
    else:
        p.fillRect(widget.rect(), theme.courant()["fond"])


def image_page(page, zone=None, bande=None, image=None):
    """Image OPAQUE de la page posée sur le fond de la fenêtre (pleine définition) : la poser ensuite coûte une copie,
    pas un mélange de transparences. `zone` : widget dont on prend le fond (la pile). `bande` = (i, n) : seulement la
    i-ième bande horizontale sur n, dans `image` (rendu étalé sur plusieurs images : ~10 ms par bande au lieu de
    25-60 ms d'un coup)."""
    dpr = page.devicePixelRatioF()
    if image is None:
        image = QPixmap(max(1, round(page.width() * dpr)), max(1, round(page.height() * dpr)))
        image.setDevicePixelRatio(dpr)
    i, n = bande if bande is not None else (0, 1)
    y0, y1 = page.height() * i // n, page.height() * (i + 1) // n
    p = QPainter(image)
    p.setClipRect(QRect(0, y0, page.width(), y1 - y0))
    _dessiner_fond_sous(p, zone if zone is not None else page)
    p.end()
    p = QPainter(image)
    page.render(p, QPoint(0, y0), QRegion(0, y0, page.width(), y1 - y0), QWidget.RenderFlag.DrawChildren)
    p.end()
    return image


class ProfondeurVerre(QWidget):
    """J8 (pattern D choisi par Louis, ~350 ms) : l'ancienne page recule (échelle 1 → 0,94) et se voile en s'effaçant,
    la nouvelle avance (1,05 → 1) en apparaissant, ressort amorti. Avec `source` (carte cliquée) : la nouvelle page
    apparaît à travers la carte qui grandit jusqu'à la page (élément partagé).

    Fluidité (testeur J7 : 85-200 ms de gel par passage ; objectif : aucune image > 33 ms) :
    - ancienne page = copie des pixels déjà affichés (image_affichee, 3-8 ms), aucun rendu ;
    - nouvelle page = UN rendu étalé en bandes sur les premières images (pas dans le clic) ; la vraie page reste en
      place dessous, mises à jour coupées (rien n'est redessiné dessous), puis reprend vie par bandes sous le calque
      qui se retire (chaque image ne redessine qu'une bande de la vraie page) : la dernière image est la page vivante ;
    - calque opaque ; images opaques (fond compris) posées sans lissage (FastTransformation) ; jamais « mise à
      l'échelle + transparence » dans le même dessin (chemin lent de Qt, 13-15 ms en Full HD 150 %) : on pose
      l'image à l'échelle telle quelle, puis le fond par-dessus en transparence sans mise à l'échelle ;
    - dessin en pixels réels (images au ratio 1, repère 1/ratio) : à 125 / 150 %, Qt prend alors le chemin rapide
      pour la transparence (4,5 ms au lieu de 15 ms par image pleine taille) ;
    - un seul calque par pile : un clic pendant le passage repart de l'image à l'écran vers la nouvelle cible."""
    DUREE = DUREE_TRANSITION     # 0,25 s depuis le lot J (0,35 s avant)
    BANDES_RENDU = 4         # rendu de la nouvelle page étalé sur 4 images
    BANDES_RETRAIT = 4       # la vraie page reprend vie en 4 bandes
    K_RETRAIT = .72          # nouvelle page opaque, à l'échelle 1 (± 0,2 %) : le calque peut se retirer

    def __init__(self, pile):
        super().__init__(pile)
        self.pile = pile
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # calque opaque : il peint chaque pixel, donc rien n'est redessiné dessous (fond, pages) à chaque image
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.avant = self.apres = self.fond = self.tampon = self.page = None
        self.source = self.source_img = None
        self.t = 0.0
        self.d = 1.0
        self.rendu = 0           # bandes de la nouvelle page déjà rendues
        self.retrait = -1        # -1 : pas commencé ; sinon bandes de la vraie page rendues à la vie
        self._abonne = False
        self._nom_theme = None
        self.hide()

    # -------------------------------------------------------------- pilotage
    @classmethod
    def de(cls, pile):
        t = getattr(pile, "_profondeur", None)
        try:
            if t is not None and t.pile is pile:
                return t
        except RuntimeError:
            pass
        t = pile._profondeur = cls(pile)
        return t

    @classmethod
    def arreter(cls, pile):
        """Page changée sans animation (ou fenêtre cachée) : fin immédiate, la page courante redevient vivante."""
        t = getattr(pile, "_profondeur", None)
        if t is not None:
            try:
                t._terminer()
            except RuntimeError:
                pass

    def lancer(self, avant, page, source=None):
        """`avant` : image de la pile AVANT le changement (image_affichee), `page` : nouvelle page déjà courante,
        `source` : QRect (coordonnées de la pile) de la carte cliquée, ou None."""
        precedente = self.page
        if precedente is not None and precedente is not page:
            try:
                precedente.setUpdatesEnabled(True)            # cible abandonnée (clic rapide) : déjà cachée
            except RuntimeError:
                pass
        self.avant, self.apres, self.page = avant, None, page
        self.d = avant.devicePixelRatio()
        avant.setDevicePixelRatio(1.0)               # pixels réels (voir la note de la classe)
        self.source = QRectF(source) if source is not None else None
        self.source_img = None
        if source is not None:
            d = self.d
            self.source_img = avant.copy(QRect(round(source.x() * d), round(source.y() * d),
                                               round(source.width() * d), round(source.height() * d)))
        self.t = 0.0
        self.rendu = 0
        self.retrait = -1
        self._nom_theme = theme.courant()["nom"]
        self.setGeometry(self.pile.rect())
        page.setUpdatesEnabled(False)            # la vraie page n'est pas redessinée sous le calque
        self.show()
        self.raise_()
        self.update()
        if not self._abonne:
            self._abonne = True
            Horloge.get().abonner(self._tic)

    def _tic(self, dt):
        try:
            if self.page is None:
                self._desabonner()
                return
            if self.retrait < 0 and (self.pile.size() != self.size() or theme.courant()["nom"] != self._nom_theme):
                self._terminer()
                return
            self.t += dt
            if self.rendu < self.BANDES_RENDU:
                self._rendre_bande()
            elif self.retrait < 0 and self.t >= self.DUREE * self.K_RETRAIT:
                self.retrait = 0
                self.page.setUpdatesEnabled(True)            # la vraie page : redessinée là où le calque se retire
            if self.retrait >= 0:
                self.retrait += 1
                if self.retrait >= self.BANDES_RETRAIT:
                    self._terminer()
                    return
                h = self.pile.height()
                haut = h * self.retrait // self.BANDES_RETRAIT
                self.setGeometry(0, haut, self.pile.width(), h - haut)
            self.update()
        except RuntimeError:
            self._desabonner()
        except Exception:  # noqa: BLE001  jamais de page laissée figée (mises à jour coupées) sur une erreur
            self._terminer()
            raise

    def _rendre_bande(self):
        page = self.page
        if self.rendu == 0:
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
            if self.fond is None or self.fond.size() != self.avant.size():
                self.fond = self._image_fond()
            self.apres = QPixmap(self.avant.size())
            self.apres.setDevicePixelRatio(self.d)
        else:
            self.apres.setDevicePixelRatio(self.d)
        page.setUpdatesEnabled(True)
        image_page(page, self.pile, (self.rendu, self.BANDES_RENDU), self.apres)
        page.setUpdatesEnabled(False)
        self.apres.setDevicePixelRatio(1.0)
        self.rendu += 1

    def _image_fond(self):
        pm = QPixmap(self.avant.size())
        pm.setDevicePixelRatio(self.d)
        p = QPainter(pm)
        _dessiner_fond_sous(p, self.pile)
        p.end()
        pm.setDevicePixelRatio(1.0)
        return pm

    def _desabonner(self):
        if self._abonne:
            self._abonne = False
            Horloge.get().desabonner(self._tic)

    def _terminer(self):
        self._desabonner()
        page, self.page = self.page, None
        self.avant = self.apres = self.source_img = self.tampon = None
        self.fond = None                          # le fond peut changer (lueur, thème) : refait au prochain passage
        self.retrait = -1
        self.hide()
        if page is not None:
            try:
                page.setUpdatesEnabled(True)       # la vraie page, vivante (nette)
            except RuntimeError:
                pass

    @property
    def en_cours(self):
        return self.page is not None

    # -------------------------------------------------------------- dessin
    def _poser(self, p, img, echelle, r):
        """Image opaque posée à l'échelle, centrée, SANS transparence (chemin rapide) ; le fond comble les bords."""
        if abs(echelle - 1.0) < .004:
            p.drawPixmap(0, 0, img)
            return
        cible = QRectF(0, 0, r.width() * echelle, r.height() * echelle)
        cible.moveCenter(r.center())
        if echelle < 1.0 and self.fond is not None:
            p.save()
            p.setClipRegion(QRegion(r.toRect()).subtracted(QRegion(cible.toAlignedRect().adjusted(1, 1, -1, -1))))
            p.drawPixmap(0, 0, self.fond)
            p.restore()
        p.drawPixmap(cible, img, QRectF(img.rect()))

    def _voiler(self, p, opacite):
        """Fond posé par-dessus en transparence, sans mise à l'échelle : (1 - opacite) de fond, chemin rapide."""
        if opacite < .995 and self.fond is not None:
            p.setOpacity(1 - opacite)
            p.drawPixmap(0, 0, self.fond)
            p.setOpacity(1.0)

    def paintEvent(self, e):
        p = QPainter(self)
        if self.avant is None:
            _dessiner_fond_sous(p, self)
            p.end()
            return
        p.setWorldTransform(QTransform.fromScale(1 / self.d, 1 / self.d))     # repère en pixels réels
        if self.retrait >= 0 and self.apres is not None:
            # la vraie page reprend vie au-dessus : le calque ne montre plus que le bas de la nouvelle page, 1:1
            y = round(self.y() * self.d)
            p.drawPixmap(0, 0, self.apres, 0, y, self.apres.width(), self.apres.height() - y)
            p.end()
            return
        r = QRectF(self.avant.rect())
        k = max(0.0, min(1.0, self.t / self.DUREE))
        kk = _ressort_temps(k)
        oa = 1 - min(1.0, k * 1.8)                                    # ancienne page (opacité)
        voile = .35 * min(1.0, k * 2) * (1 - k)                       # voile couleur du fond, fondu dans l'opacité
        oa *= 1 - voile
        prete = self.apres is not None and self.rendu >= self.BANDES_RENDU
        # nouvelle page (opacité) ; lot J (0,25 s) : départ à k = 0,22 (≈ 55 ms, comme avant) pour que l'image,
        # rendue en 4 bandes (≈ 67 ms à 60 i/s), n'arrive pas déjà à moitié opaque ; pleine à k ≈ 0,7 comme avant
        on = min(1.0, max(0.0, k - .22) * 2.1) if prete else 0.0
        e1 = 1 - .06 * min(1.0, k * 1.5)
        e2 = 1.05 - .05 * kk
        carte = self.source is not None
        kc = 1 - (1 - min(1.0, k / self.K_RETRAIT)) ** 3          # carte qui grandit : douce, finie au retrait
        if on >= 1.0 and (not carte or kc >= 1.0):
            self._poser(p, self.apres, 1.0 if carte else e2, r)      # nouvelle page seule
            p.end()
            return
        # 1. ancienne page qui recule et s'efface (ou le fond seul)
        if oa > 0.01:
            self._poser(p, self.avant, e1, r)
            self._voiler(p, oa)
        elif self.fond is not None:
            p.drawPixmap(0, 0, self.fond)
        else:
            p.fillRect(r, theme.courant()["fond"])
        # 2. nouvelle page qui avance en apparaissant
        if on > 0.01:
            if carte:
                p.setOpacity(on)
                self._dessiner_carte(p, r, k, kc)
                p.setOpacity(1.0)
            elif abs(e2 - 1.0) < .004:
                p.setOpacity(on)
                p.drawPixmap(0, 0, self.apres)
                p.setOpacity(1.0)
            else:
                # image à l'échelle dans un tampon (sans transparence), puis tampon en transparence sans échelle
                if self.tampon is None or self.tampon.size() != self.apres.size():
                    self.tampon = QPixmap(self.apres.size())
                pt = QPainter(self.tampon)
                self._poser(pt, self.apres, e2, r)
                pt.end()
                p.setOpacity(on)
                p.drawPixmap(0, 0, self.tampon)
                p.setOpacity(1.0)
        p.end()

    def _dessiner_carte(self, p, r, k, kk):
        """Élément partagé : la nouvelle page apparaît à travers la carte cliquée qui grandit jusqu'à la page
        (`kk` : avancée douce de la carte, 1 au retrait du calque)."""
        d = self.d
        s = QRectF(self.source.x() * d, self.source.y() * d, self.source.width() * d, self.source.height() * d)
        rr = QRectF(s.left() + (r.left() - s.left()) * kk, s.top() + (r.top() - s.top()) * kk,
                    s.width() + (r.width() - s.width()) * kk, s.height() + (r.height() - s.height()) * kk)
        rayon = (theme.RAYON * (1 - k) + 2) * d
        chemin = QPainterPath()
        chemin.addRoundedRect(rr, rayon, rayon)
        p.save()
        p.setClipPath(chemin)
        p.drawPixmap(QRectF(r), self.apres, QRectF(self.apres.rect()))
        if self.source_img is not None and k < .3:          # l'image de la carte s'efface vite en grandissant
            p.setOpacity(p.opacity() * (1 - k / .3))
            p.drawPixmap(rr, self.source_img, QRectF(self.source_img.rect()))
        p.restore()
        bord = QColor(theme.courant()["lisere_haut"])
        bord.setAlphaF(bord.alphaF() * (1 - k))
        p.setOpacity(1.0)
        p.setPen(QPen(bord, 1.2 * d))
        p.drawPath(chemin)


# ---------------------------------------------------------------------------------------------- focus clavier
class AnneauFocus(QWidget):
    """Anneau bleu autour de l'élément atteint au clavier (Tab / Maj+Tab) ; rien après un clic (testeur, 03/12/2026 :
    aucun repère de focus). Un seul calque transparent au-dessus de la fenêtre.

    J8 (lot 4, fluidité) : plus de filtre d'événements sur TOUTE l'appli (appelé pour chaque événement, dont chaque
    dessin : +15-20 % sur le dessin d'une page). On écoute QApplication.focusChanged : focus pris sans bouton de souris
    enfoncé, depuis un autre élément de la fenêtre = clavier ; le filtre ne surveille que la fenêtre et la cible.

    J8 correcteur : l'anneau restait en place après un défilement / une remise en page d'un parent, et un clic sur une
    zone sans focus ne le cachait plus. Tant que l'anneau est AFFICHÉ (navigation au clavier seulement), un filtre
    d'appli est posé : clic ou molette n'importe où = anneau caché ; déplacement / taille / affichage d'un parent de la
    cible = anneau replacé à l'image suivante (cible invisible = caché). Anneau caché = filtre retiré : rien au repos."""

    def __init__(self, fenetre):
        super().__init__(fenetre)
        self.f = fenetre
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.cible = None
        self._filtre_appli = False
        self._replacer = QTimer(self)          # un seul replacement par image, même après 50 déplacements de parents
        self._replacer.setSingleShot(True)
        self._replacer.setInterval(0)
        self._replacer.timeout.connect(self._placer)
        fenetre.installEventFilter(self)
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._focus_change)
        self.hide()

    def _focus_change(self, ancien, nouveau):
        try:
            if self.cible is not None and nouveau is not self.cible:
                self._cacher()
            if ((isinstance(nouveau, QAbstractButton) or getattr(nouveau, "anneau_focus", False))   # + Segments
                    and nouveau.window() is self.f and ancien is not None
                    and ancien.window() is self.f and QApplication.mouseButtons() == Qt.MouseButton.NoButton):
                self.cible = nouveau
                nouveau.installEventFilter(self)
                self._placer()
        except RuntimeError:
            self._cacher()

    _CACHENT = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.Wheel)
    _BOUGENT = (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.LayoutRequest)

    def eventFilter(self, obj, ev):
        typ = ev.type()
        if obj is self.f and typ in (QEvent.Type.Hide, QEvent.Type.Close):
            self._cacher()
        elif self.cible is not None:
            if typ in self._CACHENT:
                self._cacher()                 # clic / molette n'importe où (filtre d'appli tant qu'il est affiché)
            elif typ in self._BOUGENT and obj is not self:
                try:
                    if obj is self.cible or obj is self.f or (isinstance(obj, QWidget) and obj.isAncestorOf(self.cible)):
                        self._replacer.start()
                except RuntimeError:
                    self._cacher()
        return False

    def _poser_filtre_appli(self, oui):
        app = QApplication.instance()
        if app is None or oui == self._filtre_appli:
            return
        if oui:
            app.installEventFilter(self)
        else:
            app.removeEventFilter(self)
        self._filtre_appli = oui

    def _cacher(self):
        if self.cible is not None:
            try:
                self.cible.removeEventFilter(self)
            except RuntimeError:
                pass
        self.cible = None
        self._replacer.stop()
        self._poser_filtre_appli(False)
        self.hide()

    def _placer(self):
        try:
            if self.cible is None or not self.cible.isVisible():
                self._cacher()
                return
            o = self.cible.mapTo(self.f, QPoint(0, 0))
            geo = QRect(o.x() - 4, o.y() - 4, self.cible.width() + 8, self.cible.height() + 8)
            if geo != self.geometry() or not self.isVisible():
                self.setGeometry(geo)
                self.show()
                self.raise_()
                self.update()
            self._poser_filtre_appli(True)
        except RuntimeError:
            self._cacher()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QColor(theme.courant()["bleu"])
        p.setPen(QPen(c, 2))
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        rayon = min(16.0, r.height() / 2)
        p.drawRoundedRect(r, rayon, rayon)
        p.end()
