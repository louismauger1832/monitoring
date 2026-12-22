"""v0.9.x (J10 lot L) : forme 3D du fond, choix de Louis « pattern D mais uniquement dodécaèdre » (demande d'origine :
« un cercle géométrique genre octone en 3D qui pivote et bouge tout seul et ça se suivrait avec la souris »).

Un DODÉCAÈDRE seul au style « cristal » du pattern D (~/essais/monitoring_formes3d/pattern_D.png) : faces pleines très
peu opaques en dégradé des couleurs de la palette courante (bleu → violet → rose en Nuit), arêtes fines lumineuses,
plus pâles et plus fines à l'arrière (profondeur), léger halo, reflet discret sur la face la plus éclairée.

Projection perspective en Python + QPainter (aucun OpenGL), rendue à mi-définition dans une QImage transparente puis
agrandie (lissage) par widgets.Fond, qui la pose dans son état affiché (même mécanisme que la lueur du lot H).

Ce module ne fait que DESSINER une image à partir d'un état (angles, taille, couleurs) : le mouvement (rotation,
dérive, respiration, suivi de la souris) et les pauses sont dans widgets.Fond (_avancer_forme).

J10 lot M (Louis : « pour le dodecaedre je le veux moins visible (gere l'opacité) et je veux qu'il pivote et bouge a
droite a gauche plus souvent. [Il] reste au meme endroit je veux que sa trajectoire u0 soit une courbe (parabole ou
ligne droite) et qu'en meme temps ca varie avec la souris ») : OPACITE (toute la forme, sombre et clair), angles()
(rotation plus rapide qui change de sens) et Trajet (u0 → u1 → u2… en segments paraboliques et droits alternés)."""
import bisect
import math

from PySide6.QtCore import QLineF, QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPen, QPolygonF, QRadialGradient

PHI = (1 + 5 ** .5) / 2
CAMERA = 4.2                       # distance de la caméra (rayon de la forme = 1) : perspective douce
REMPLISSAGE = .80                  # part de l'image occupée par le diamètre du solide (le reste : halo)
LUMIERE = (-.5, -.7, .6)           # haut gauche, vers l'observateur (z vers l'observateur), normalisée plus bas


def _norm(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / n, v[1] / n, v[2] / n)


LUMIERE = _norm(LUMIERE)


def _geometrie():
    """Dodécaèdre régulier (rayon 1) : 20 sommets (±1, ±1, ±1), (0, ±1/φ, ±φ) et permutations ; 12 faces
    pentagonales (sommets ordonnés autour de chaque face, normale vers l'extérieur) ; 30 arêtes."""
    a, b = 1 / PHI, PHI
    v = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    v += [(0, s * a, t * b) for s in (-1, 1) for t in (-1, 1)]
    v += [(s * a, t * b, 0) for s in (-1, 1) for t in (-1, 1)]
    v += [(s * b, 0, t * a) for s in (-1, 1) for t in (-1, 1)]
    v = [_norm(p) for p in v]
    # arêtes : paires de sommets à la distance minimale
    d2 = lambda p, q: (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2
    dmin = min(d2(v[i], v[j]) for i in range(20) for j in range(i + 1, 20))
    aretes = [(i, j) for i in range(20) for j in range(i + 1, 20) if d2(v[i], v[j]) < dmin * 1.01]
    # faces : centres = 12 directions de l'icosaèdre dual ; les 5 sommets les plus proches de chaque direction
    ico = [(0, s * PHI, t) for s in (-1, 1) for t in (-1, 1)] + [(s, 0, t * PHI) for s in (-1, 1) for t in (-1, 1)] \
        + [(s * PHI, t, 0) for s in (-1, 1) for t in (-1, 1)]
    faces = []
    for c in ico:
        c = _norm(c)
        proches = sorted(range(20), key=lambda i: -(v[i][0] * c[0] + v[i][1] * c[1] + v[i][2] * c[2]))[:5]
        # ordre autour de la face, sens direct vu de l'extérieur
        ref = _norm((v[proches[0]][0] - c[0], v[proches[0]][1] - c[1], v[proches[0]][2] - c[2]))
        ref2 = (c[1] * ref[2] - c[2] * ref[1], c[2] * ref[0] - c[0] * ref[2], c[0] * ref[1] - c[1] * ref[0])
        proches.sort(key=lambda i: math.atan2(sum(v[i][k] * ref2[k] for k in range(3)),
                                              sum(v[i][k] * ref[k] for k in range(3))))
        faces.append((tuple(proches), c))
    return v, faces, aretes


SOMMETS, FACES, ARETES = _geometrie()
# faces voisines de chaque arête (pour savoir si une arête est à l'avant ou à l'arrière)
_FACES_ARETE = {}
for _n, (_f, _c) in enumerate(FACES):
    for _k in range(5):
        _a, _b = _f[_k], _f[(_k + 1) % 5]
        _FACES_ARETE.setdefault((min(_a, _b), max(_a, _b)), []).append(_n)


def rotation(ax, ay, az):
    """Matrice Rz · Ry · Rx."""
    cx, sx, cy, sy, cz, sz = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay), math.cos(az), math.sin(az)
    return ((cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx),
            (sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx),
            (-sy, cy * sx, cy * cx))


def _app(m, p):
    return (m[0][0] * p[0] + m[0][1] * p[1] + m[0][2] * p[2],
            m[1][0] * p[0] + m[1][1] * p[1] + m[1][2] * p[2],
            m[2][0] * p[0] + m[2][1] * p[1] + m[2][2] * p[2])


def _mel(a, b, t, alpha=1.0):
    t = max(0.0, min(1.0, t))
    c = QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * t, a.greenF() + (b.greenF() - a.greenF()) * t,
                        a.blueF() + (b.blueF() - a.blueF()) * t)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


ARETE_CLAIR = .45                       # correcteur J10 : opacité des arêtes en thème clair (avant 0,8)
NIVEAUX_ARETES = 5                      # lot M : profondeur des arêtes arrondie à 6 niveaux (0..5)
OPACITE = .5                            # J10 lot M : « moins visible » : toute la forme (faces, arêtes, halo, reflet)
                                        # × 0,5, en sombre comme en clair


# ---------------------------------------------------------------------------------------------- mouvement (lot M)
# Rotation : vitesse moyenne + deux oscillations par axe dont l'amplitude de vitesse dépasse la moyenne : le solide
# pivote plus vite qu'au lot L (tours de 62 / 48 / 150 s) et change de sens toutes les quelques secondes.
# (tour moyen (s), [(amplitude (rad), période (s), phase)…]) par axe x, y, z
# Correction du relecteur (lot M) : amplitudes × ~0,7 (pointe ~1,1 rad/s au lieu de 1,55) : moins d'images de
# rotation à refaire sur un PC lent, toujours ~10 changements de sens par minute.
# Lot N (Louis) : retour aux vitesses de la v2 du lot M (moyenne ~0,43 rad/s, pointes ~1,1) ; le plafond par image
# (widgets.Fond._avancer_rotation, 7 px par sommet) protège les PC lents : ils tournent moins vite, sans sauter.
# Périodes des oscillations ÷ 2,2 (amplitudes d'angle ÷ autant : mêmes vitesses) : un PC lent, plafonné à ~0,33 rad/s,
# garde ainsi ≥ 8 changements de sens par minute en temps réel (~26-32 par minute à pleine vitesse).
ROTATION = ((26.0, ((.78 / 2.2, 9.0 / 2.2, 0.0), (.30 / 2.2, 5.3 / 2.2, 1.7))),
            (21.0, ((.90 / 2.2, 11.0 / 2.2, 2.4), (.34 / 2.2, 6.1 / 2.2, .6))),
            (70.0, ((.40 / 2.2, 13.0 / 2.2, 4.1), (.18 / 2.2, 7.7 / 2.2, 3.0))))


def angles(tau):
    """Angles (x, y, z, rad) au temps `tau` (s) : continus, dérivée = vitesse de rotation qui change de signe."""
    res = []
    for tour, osc in ROTATION:
        a = 2 * math.pi * tau / tour
        for amp, per, ph in osc:
            a += amp * (math.sin(2 * math.pi * tau / per + ph) - math.sin(ph))      # 0 à tau = 0 (aucun saut)
        res.append(a)
    return tuple(res)


def vitesse_angulaire(tau, axe, h=1e-3):
    """Vitesse de rotation (rad/s) autour de l'axe `axe` (0, 1, 2) au temps `tau` (essais)."""
    return (angles(tau + h)[axe] - angles(tau - h)[axe]) / (2 * h)


def _alea(i, k):
    """Nombre « au hasard » dans [0, 1[, toujours le même pour (i, k) : trajectoire reproductible (tests, planches)."""
    x = math.sin(i * 12.9898 + k * 78.233 + 4.1414) * 43758.5453
    return x - math.floor(x)


class Trajet:
    """Trajectoire de la forme dans le carré unité [0, 1]² (0 = bord gauche / haut, 1 = bord droit / bas de la zone
    permise, que widgets.Fond fait correspondre à la fenêtre sans que la forme en sorte).

    Points u0 → u1 → u2… : chaque nouvelle cible est à 22-40 % de la largeur de la zone (× `longueur` sur un PC lent),
    en balayage gauche ↔ droite (demi-tour au bord de la zone), à une hauteur au hasard ; un segment sur deux est une PARABOLE (courbe de Bézier quadratique : point de
    contrôle décalé perpendiculairement de 25 à 45 % de la longueur, d'un côté ou de l'autre, ramené dans le carré :
    la courbe reste dans l'enveloppe de ses 3 points, donc dans le carré), l'autre une LIGNE DROITE. Durée d'un segment
    4 à 7 s ; parcours en douceur (cosinus : départ et arrivée sans à-coup). Tout ne dépend que du temps : même
    position pour le même tau."""
    DUREE = (4.0, 7.0)
    HISTORIQUE = 100                # segments gardés derrière le temps courant (plus vieux : oubliés, mémoire bornée)
    DEPART = (.86, .5)              # u0 : à droite, à mi-hauteur (place du lot L : aucun saut à la mise à jour)

    def __init__(self):
        self._debuts = [0.0]        # début de chaque segment (s)
        self._points = [self.DEPART]
        self._base = 0              # indice du premier segment gardé (historique tronqué)
        self._sens = -1             # sens du balayage (départ à droite : vers la gauche)
        self.longueur = 1.0         # relecteur : < 1 (PC lent, trajet ralenti) → segments suivants plus courts, pour
                                    # garder une nouvelle cible toutes les quelques secondes sans sauts

    def _point(self, i):
        i -= self._base
        while len(self._points) <= i:
            j = len(self._points) + self._base
            px, py = self._points[-1]
            k = max(.3, min(1.0, self.longueur))
            ecart = (.22 + .18 * _alea(j, 1)) * k   # relecteur : segments plus courts (22 à 40 % de la zone)
            x = px + self._sens * ecart
            if not 0.0 <= x <= 1.0:                 # bord atteint : demi-tour (balayage gauche ↔ droite)
                self._sens = -self._sens
                x = px + self._sens * ecart
            x = max(0.0, min(1.0, x))
            y = py + (.2 + .6 * _alea(j, 2) - py) * k
            self._points.append((x, y))
        return self._points[i]

    def _segment(self, tau):
        """Indice (absolu) du segment qui contient `tau`."""
        while self._debuts[-1] <= tau:
            j = len(self._debuts) + self._base
            self._debuts.append(self._debuts[-1] + self.DUREE[0] + (self.DUREE[1] - self.DUREE[0]) * _alea(j, 3))
        i = max(0, bisect.bisect_right(self._debuts, tau) - 1)
        if i > 2 * self.HISTORIQUE:                    # relecteur : historique tronqué (pas de croissance sans fin)
            self._point(i + self._base + 1)            # points calculés jusque-là d'abord (ils s'enchaînent)
            k = i - self.HISTORIQUE
            del self._debuts[:k]
            del self._points[:k]
            self._base += k
            i -= k
        return i + self._base

    def _debut(self, i):
        return self._debuts[i - self._base]

    def controle(self, i):
        """Point de contrôle du segment i (None : ligne droite). Segments pairs : droits ; impairs : paraboles."""
        if i % 2 == 0:
            return None
        (x0, y0), (x1, y1) = self._point(i), self._point(i + 1)
        dx, dy = x1 - x0, y1 - y0
        long_ = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / long_, dx / long_
        k = (.25 + .20 * _alea(i, 4)) * long_ * (1 if _alea(i, 5) < .5 else -1)
        cx, cy = (x0 + x1) / 2 + nx * k * 2, (y0 + y1) / 2 + ny * k * 2       # sommet de la courbe à ~k du milieu
        return (max(0.0, min(1.0, cx)), max(0.0, min(1.0, cy)))

    def position(self, tau):
        """(u, v) dans [0, 1]² au temps `tau` (s ; < 0 compté comme 0)."""
        tau = max(0.0, tau)
        i = self._segment(tau)
        t0, t1 = self._debut(i), self._debut(i + 1)
        s = max(0.0, min(1.0, (tau - t0) / (t1 - t0)))
        s = .5 - .5 * math.cos(math.pi * s)          # douceur au départ et à l'arrivée
        (x0, y0), (x1, y1) = self._point(i), self._point(i + 1)
        c = self.controle(i)
        if c is None:
            return (x0 + (x1 - x0) * s, y0 + (y1 - y0) * s)
        a, b, d = (1 - s) ** 2, 2 * s * (1 - s), s * s
        return (a * x0 + b * c[0] + d * x1, a * y0 + b * c[1] + d * y1)

    def segment(self, tau):
        """(indice, début, fin, droit ?) du segment en cours (essais, planches)."""
        i = self._segment(max(0.0, tau))
        return i, self._debut(i), self._debut(i + 1), self.controle(i) is None


def couleurs_theme(t):
    """(bleu, violet, rose, sombre) lus dans le thème courant (dict de theme.py) : couleurs opaques de la palette."""
    def opaque(q):
        q = QColor(q)
        q.setAlphaF(1.0)
        return q
    sombre = QColor(t["fond"]).lightnessF() < .5
    return opaque(t["bleu"]), opaque(t["tache2"]), opaque(t["rose"]), sombre


def cle_couleurs(t):
    """Clé de cache : change quand la palette ou le mode change."""
    return tuple(QColor(t[k]).rgba() for k in ("fond", "bleu", "tache2", "rose"))


class Dodecaedre:
    """Dessin du dodécaèdre « cristal ». `image(angles, n, t, decalage)` : QImage n × n transparente (prémultipliée)."""

    def __init__(self):
        self._halo = {}                # (n, clé couleurs) → QImage du halo (dégradés pré-dessinés : une copie par image)
        self._degrades = {}

    def _couleurs(self, t):
        cle = cle_couleurs(t)
        c = self._degrades.get(cle)
        if c is None:
            bleu, violet, rose, sombre = couleurs_theme(t)
            blanc = QColor(255, 255, 255)
            if sombre:
                faces = (bleu, violet, rose)
                aretes = tuple(_mel(x, blanc, .08) for x in (bleu, violet, rose))
                force = {"face": 1.0, "arete": 1.0, "halo": 1.0, "reflet": 1.0}
            else:                       # clair : arêtes plus foncées (le blanc ne se verrait pas), faces plus pâles
                # correcteur J10 : en clair, la forme se voit surtout À TRAVERS les cartes de verre (pâles) : arêtes
                # nettement moins opaques (0,8 → 0,45) et moins foncées (0,15 → 0,08). Réglage global au thème clair :
                # le fond ne connaît pas la place des cartes, une découpe carte par carte coûterait à chaque image.
                fonce = QColor(t["texte"])
                fonce.setAlphaF(1.0)
                faces = (bleu, violet, rose)
                aretes = tuple(_mel(x, fonce, .08) for x in (bleu, violet, rose))
                force = {"face": .9, "arete": ARETE_CLAIR, "halo": .75, "reflet": .9}
            force = {k: v * OPACITE for k, v in force.items()}       # lot M : moins visible
            c = (faces, aretes, force, sombre)
            if len(self._degrades) > 16:
                self._degrades.clear()
            self._degrades[cle] = c
        return c

    def _image_halo(self, n, t):
        cle = (n, cle_couleurs(t))
        img = self._halo.get(cle)
        if img is None:
            faces, _, force, sombre = self._couleurs(t)
            img = QImage(n, n, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            centre = QPointF(n / 2, n / 2)
            for coul, a, r in ((faces[2], .14, .50), (faces[0], .14, .36)):      # rose large + bleu au cœur
                g = QRadialGradient(centre, n * r)
                for pos, k in ((0, 1.0), (.45, .55), (.75, .18), (1, 0)):
                    g.setColorAt(pos, _mel(coul, coul, 0, a * k * force["halo"]))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(g))
                p.drawEllipse(centre, n * r, n * r)
            p.end()
            if len(self._halo) > 8:
                self._halo.clear()
            self._halo[cle] = img
        return img

    def projeter(self, angles, n, echelle=1.0, decalage=(0.0, 0.0)):
        """Sommets tournés (x, y, z) et projetés (QPointF dans l'image n × n)."""
        m = rotation(*angles)
        pts = [_app(m, p) for p in SOMMETS]
        ech = n * .5 * REMPLISSAGE * echelle
        cx, cy = n / 2 + decalage[0], n / 2 + decalage[1]
        proj = []
        for x, y, z in pts:
            k = CAMERA / (CAMERA - z) * ech
            proj.append(QPointF(cx + x * k, cy + y * k))
        return m, pts, proj

    def image(self, angles, n, t, echelle=1.0, decalage=(0.0, 0.0)):
        """Image n × n de la forme aux `angles` (rad), couleurs du thème `t` ; `echelle` = respiration ; `decalage` =
        fraction de pixel de l'image (placement au pixel près par le fond, sans saut de 1 px)."""
        img = QImage(n, n, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        try:
            self.dessiner(p, angles, n, t, echelle, decalage)
        finally:
            p.end()
        return img

    def image_solide(self, angles, n, t, echelle=1.0, decalage=(0.0, 0.0), halo_cuit=False):
        """Le solide, recadré sur ses sommets projetés : (QImage, x, y) où (x, y) est le coin de l'image dans le repère
        de l'image n × n. `halo_cuit` (lot M, correction du relecteur) : un halo doux est dessiné DANS l'image, nul au
        bord du cadre ; la forme qui se déplace n'a plus de halo à recomposer à part (zone redessinée plus petite)."""
        projete = self.projeter(angles, n, echelle, decalage)
        proj = projete[2]
        marge = 2 + 1.5 * max(.7, n / 170.0)
        x0 = max(0, int(min(q.x() for q in proj) - marge))
        y0 = max(0, int(min(q.y() for q in proj) - marge))
        x1 = min(n, int(max(q.x() for q in proj) + marge) + 1)
        y1 = min(n, int(max(q.y() for q in proj) + marge) + 1)
        img = QImage(max(1, x1 - x0), max(1, y1 - y0), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        try:
            p.translate(-x0, -y0)
            if halo_cuit:
                self._halo_cuit(p, t, n / 2 + decalage[0], n / 2 + decalage[1], x0, y0, x1, y1)
            self.dessiner(p, angles, n, t, echelle, decalage, halo=False, projete=projete)
        finally:
            p.end()
        return img, x0, y0

    def _halo_cuit(self, p, t, cx, cy, x0, y0, x1, y1):
        """Halo doux (rose large + bleu au cœur, mêmes forces que le halo d'origine), nul au bord du cadre."""
        faces, _, force, _ = self._couleurs(t)
        r = max(1.0, min(cx - x0, x1 - cx, cy - y0, y1 - cy))
        centre = QPointF(cx, cy)
        p.setPen(Qt.PenStyle.NoPen)
        for coul, a, k_r in ((faces[2], .14, 1.0), (faces[0], .14, .72)):
            g = QRadialGradient(centre, r * k_r)
            for pos, k in ((0, 1.0), (.45, .55), (.75, .18), (1, 0)):
                g.setColorAt(pos, _mel(coul, coul, 0, a * k * force["halo"]))
            p.setBrush(QBrush(g))
            p.drawEllipse(centre, r * k_r, r * k_r)

    def image_halo(self, n, t):
        """Halo seul, n × n (dégradés pré-dessinés, une image par taille et par thème)."""
        return self._image_halo(n, t)

    def dessiner(self, p, angles, n, t, echelle=1.0, decalage=(0.0, 0.0), halo=True, projete=None):
        faces_c, aretes_c, force, sombre = self._couleurs(t)
        if halo:
            p.drawImage(QPointF(decalage[0], decalage[1]), self._image_halo(n, t))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        m, pts, proj = projete if projete is not None else self.projeter(angles, n, echelle, decalage)
        # dégradé de la palette en diagonale de l'image (un seul pinceau pour toutes les faces : opacité par face)
        g = QLinearGradient(QPointF(n * .15, n * .1), QPointF(n * .85, n * .9))
        g.setColorAt(0, faces_c[0])
        g.setColorAt(.5, faces_c[1])
        g.setColorAt(1, faces_c[2])
        pinceau = QBrush(g)
        ga = QLinearGradient(QPointF(n * .3, n * .12), QPointF(n * .7, n * .88))     # arêtes : bleu → rose
        ga.setColorAt(0, aretes_c[0])
        ga.setColorAt(.5, _mel(aretes_c[0], aretes_c[2], .5))
        ga.setColorAt(1, aretes_c[2])
        pinceau_a = QBrush(ga)
        normales = [_app(m, c) for (_, c) in FACES]
        ordre = sorted(range(len(FACES)), key=lambda i: normales[i][2])        # arrière d'abord
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pinceau)
        meilleure, lum_max = None, 0.0
        for i in ordre:
            nz = normales[i]
            lum = abs(nz[0] * LUMIERE[0] + nz[1] * LUMIERE[1] + nz[2] * LUMIERE[2])
            avant = nz[2] > 0
            a = (.07 + .09 * lum) if avant else (.04 + .035 * lum)
            p.setOpacity(a * force["face"])
            p.drawPolygon(QPolygonF([proj[k] for k in FACES[i][0]]))
            if avant and lum > lum_max:
                meilleure, lum_max = i, lum
        # reflet discret : bande claire en travers de la face la plus éclairée
        if meilleure is not None and lum_max > .5:
            f = FACES[meilleure][0]
            c0 = proj[f[0]]
            c1 = QPointF((proj[f[2]].x() + proj[f[3]].x()) / 2, (proj[f[2]].y() + proj[f[3]].y()) / 2)
            gr = QLinearGradient(c0, c1)
            blanc = QColor(255, 255, 255)
            k = .20 * (lum_max - .5) / .5 * force["reflet"]
            gr.setColorAt(0, _mel(blanc, blanc, 0, 0))
            gr.setColorAt(.42, _mel(blanc, blanc, 0, k))
            gr.setColorAt(.58, _mel(blanc, blanc, 0, 0))
            p.setOpacity(1.0)
            p.setBrush(QBrush(gr))
            p.drawPolygon(QPolygonF([proj[k2] for k2 in f]))
        # arêtes : plus pâles et plus fines à l'arrière (profondeur), arrière d'abord
        zs = [q[2] for q in pts]
        zmin, zmax = min(zs), max(zs)
        etendue = (zmax - zmin) or 1.0
        lw = max(.7, n / 170.0)                  # épaisseur proportionnelle à la taille de l'image
        stylo = QPen(pinceau_a, lw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        # lot M (correction du relecteur) : profondeur arrondie à 6 niveaux, un seul appel de dessin par niveau (6 au
        # lieu de 30 : l'image coûte moins, la forme peut avancer plus souvent) ; rendu identique à l'œil
        niveaux = {}
        for a_, b_ in ARETES:
            z = ((pts[a_][2] + pts[b_][2]) / 2 - zmin) / etendue
            if normales[_FACES_ARETE[(a_, b_)][0]][2] <= 0 and normales[_FACES_ARETE[(a_, b_)][1]][2] <= 0:
                z *= .6                                  # arête de l'arrière
            niveaux.setdefault(round(z * NIVEAUX_ARETES), []).append(QLineF(proj[a_], proj[b_]))
        for niv in sorted(niveaux):
            z = niv / float(NIVEAUX_ARETES)
            stylo.setWidthF(lw * (.55 + .85 * z))
            p.setPen(stylo)
            p.setOpacity(min(1.0, (.22 + .8 * z) * force["arete"]))
            p.drawLines(niveaux[niv])
        p.setOpacity(1.0)
