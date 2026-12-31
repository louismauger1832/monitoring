"""Barre d'onglets de Monitoring 3.0 (barre C) et horloge de l'animation de changement d'onglet.

Règles toujours vraies (conception du 24/12/2026) :
1. Un onglet ne bouge jamais sous la souris : la largeur de chaque onglet est calculée avec la graisse « actif »
   pour tous ; changer d'onglet ne déplace rien. La zone d'état (à droite) a une largeur fixe, celle du plus long
   texte possible (ETATS) : un changement de connexion ne déplace rien non plus. Seuls un redimensionnement ou un
   changement de thème recalculent la place.
2. Une seule horloge (Horloge, 260 ms) pilote tout : trait qui glisse (OutCubic), fondu des couleurs, œil qui
   s'ouvre, contenu qui remonte de 6 px, titre retapé (néo-terminal). `poser(ms)` donne une image déterministe
   (captures image par image, tests).
3. Un clic pendant l'animation repart de l'endroit où l'on est (position du trait et couleurs courantes) : pas de saut.
4. Au repos, aucun minuteur : la barre ne coûte rien tant qu'on ne la touche pas. Seule exception : le curseur ▍
   du titre en néo-terminal (cadre.Entete) clignote toutes les 530 ms en ne repeignant que lui ; il s'arrête dès que
   la fenêtre est cachée ou réduite, et repart quand elle revient.

Interface :
    barre = BarreOnglets(onglets, on_change)      onglets : [(cle, titre[, icone])], NamedTuple Onglet ou dict
    barre.change                                   Signal(str) : clé du nouvel onglet (émis au début de l'animation)
    barre.choisir(cle, anime=True) ; barre.actif() ; barre.cles()   choisir = demande (-> barre.aiguilleur s'il
                                                   est posé, sinon poser_actif) ; poser_actif = montrer + animer
    barre.definir_etat(texte, ton)                 à droite : « Serveur en ligne », ton ok | attention | danger | eteint
    barre.horloge                                  Horloge partagée (le cadre y inscrit titre et contenu)
    barre.traiter_touche(evenement) -> bool        chiffres 1-9, 0 (si aucun champ de saisie ne les a pris)
"""
import math
import time

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QKeySequence, QLinearGradient, QPainter, QPen, QShortcut
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from . import icones, theme


def sortie_cubique(p):
    """OutCubic (1 - (1-p)^3), comme la maquette."""
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def borne(p):
    return max(0.0, min(1.0, p))


class Horloge(QObject):
    """Horloge unique de l'animation de changement d'onglet. Les participants ont une méthode poser(ms).

    D9 (J6) : le temps est celui de la montre (time.monotonic) compté DÈS demarrer(), photo de la page comprise ;
    une image toutes les 16 ms ; le repos (poser(1e9), fini) arrive à « duree » après le clic, quoi que coûte la
    1re image (avec QVariantAnimation, le compte ne commençait qu'au 1er tic suivant : 330 à 440 ms au lieu de 260)."""
    fini = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.duree = theme.ANIM["duree"]
        self.participants = []
        self.el = 1e9                     # temps écoulé depuis le dernier départ (1e9 = au repos)
        self._t0 = None
        self._tic = QTimer(self)
        self._tic.setTimerType(Qt.TimerType.PreciseTimer)
        self._tic.setInterval(16)
        self._tic.timeout.connect(self._avancer)

    def inscrire(self, participant):
        if participant not in self.participants:
            self.participants.append(participant)

    def demarrer(self, anime=True):
        self._tic.stop()
        if anime:
            self._t0 = time.monotonic()
            self._tic.start()
            self.poser(0.0)
        else:
            self._t0 = None
            self.poser(1e9)
            self.fini.emit()

    def _avancer(self):
        if self._t0 is None:
            self._tic.stop()
            return
        el = (time.monotonic() - self._t0) * 1000
        if el >= self.duree:
            self._fin()
        else:
            self.poser(el)

    def en_cours(self):
        return self._tic.isActive()

    def arreter(self):
        """Fige l'animation (captures image par image) : ensuite seul poser(ms) fait avancer."""
        self._tic.stop()
        self._t0 = None

    def poser(self, el):
        self.el = el
        for p in self.participants:
            p.poser(el)

    def _fin(self):
        self._tic.stop()
        self._t0 = None
        self.poser(1e9)
        self.fini.emit()


# Textes possibles de la zone d'état : sa largeur est celle du plus long (règle 1).
ETATS = ("Serveur en ligne", "Connexion…", "Hors ligne", "Mesures figées")


class BarreOnglets(QWidget):
    change = Signal(str)

    def __init__(self, onglets, on_change=None, parent=None, nom_appli="Monitoring"):
        super().__init__(parent)
        self.onglets = []
        for o in onglets:
            if isinstance(o, dict):
                cle, titre, ico = o["cle"], o["titre"], o.get("icone", o["cle"])
            else:
                cle, titre = o[0], o[1]
                ico = o[2] if len(o) > 2 else cle
            self.onglets.append({"cle": cle, "titre": titre, "icone": ico})
        if not self.onglets:
            raise ValueError("BarreOnglets : au moins un onglet")
        self.nom_appli = nom_appli
        self.etat_texte, self.etat_ton = "Serveur en ligne", "ok"
        self._actif = 0
        self._survol = -1
        self._geo = None
        # état de l'animation : position de départ (x, w) du repère, couleurs de départ de chaque onglet
        self._de_geo = None
        self._a_depart = [1.0 if i == 0 else 0.0 for i in range(len(self.onglets))]
        self._a = list(self._a_depart)
        self._de = 0
        self._el = 1e9
        self.horloge = Horloge(self)
        self.horloge.inscrire(self)
        self.aiguilleur = None            # Cadre.aller : seul endroit qui change l'onglet (voir choisir)
        if on_change is not None:
            self.change.connect(on_change)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._raccourcis = []
        for i in range(min(10, len(self.onglets))):
            touche = str((i + 1) % 10)
            sc = QShortcut(QKeySequence("Ctrl+" + touche), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(lambda i=i: self.choisir(self.onglets[i]["cle"]))
            self._raccourcis.append(sc)
        theme.coller(self, self._theme_change)
        self._theme_change()

    # ------------------------------------------------------------------------------------------- interface
    def cles(self):
        return [o["cle"] for o in self.onglets]

    def actif(self):
        return self.onglets[self._actif]["cle"]

    def titre(self, cle):
        return next(o["titre"] for o in self.onglets if o["cle"] == cle)

    def choisir(self, cle, anime=True):
        """Demande l'onglet `cle` (clic, clavier, raccourci ou code). Dans un Cadre, la demande va à Cadre.aller(),
        seul endroit qui change l'onglet (barre, en-tête et page ensemble) ; une barre seule la pose elle-même."""
        if self.aiguilleur is not None:
            self.aiguilleur(cle, anime)
        else:
            self.poser_actif(cle, anime)

    def poser_actif(self, cle, anime=True):
        """Montre `cle` comme onglet actif et lance l'animation. Appelé par choisir() ou par Cadre.aller()."""
        i = self.cles().index(cle)
        if i == self._actif:
            return
        geo = self._geometrie()
        # départ = là où l'on est maintenant (règle 3)
        self._de_geo = self._repere_courant(geo)
        self._a_depart = list(self._a)
        self._de = self._actif
        self._actif = i
        self.change.emit(cle)
        self.horloge.demarrer(anime)

    def definir_etat(self, texte, ton="ok"):
        """Change le texte / la pastille d'état. La géométrie n'est PAS recalculée (règle 1) : seul le fond en cache
        (où l'état est dessiné) est refait, et seule la zone d'état est repeinte."""
        if (texte, ton) == (self.etat_texte, self.etat_ton):
            return
        self.etat_texte, self.etat_ton = texte, ton
        if self._geo is not None:
            self._geo.pop("cache_fond", None)
            self.update(self._geo["etat"].adjusted(-2, -6, 2, 6).toAlignedRect())
        else:
            self.update()

    def traiter_touche(self, e):
        """Chiffre 1-9 / 0 sans modificateur -> onglet. À appeler depuis keyPressEvent de la fenêtre."""
        if e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            return False
        t = e.text()
        if len(t) == 1 and t.isdigit():
            i = (int(t) - 1) % 10
            if i < len(self.onglets):
                self.choisir(self.onglets[i]["cle"])
                return True
        return False

    # ------------------------------------------------------------------------------------------- animation
    def poser(self, el):
        self._el = el
        e = sortie_cubique(el / theme.ANIM["duree"])
        n = len(self.onglets)
        cible = [1.0 if i == self._actif else 0.0 for i in range(n)]
        self._a = [a0 + (a1 - a0) * e for a0, a1 in zip(self._a_depart, cible)]
        self.update()

    def ouverture_oeil(self):
        """L'œil de Vue d'ensemble s'ouvre quand on y arrive (scaleY .08 -> 1)."""
        oeil = self._index_oeil()
        if oeil is None or self._actif != oeil or self._el >= theme.ANIM["duree"] or self._de == oeil:
            return 1.0
        a = theme.ANIM
        return sortie_cubique(borne((self._el - a["oeil_debut"]) / a["oeil_duree"]))

    def _index_oeil(self):
        return next((i for i, o in enumerate(self.onglets) if icones.ALIAS.get(o["icone"], o["icone"]) == "ensemble"),
                    None)

    def _repere_courant(self, geo):
        e = sortie_cubique(self._el / theme.ANIM["duree"])
        r1 = geo["items"][self._actif]
        if self._de_geo is None or self._el >= theme.ANIM["duree"]:
            return (r1.x(), r1.width())
        x0, w0 = self._de_geo
        return (x0 + (r1.x() - x0) * e, w0 + (r1.width() - w0) * e)

    # ------------------------------------------------------------------------------------------- géométrie
    def _theme_change(self, *_a):
        self._geo = None
        h = theme.m("barre_h") + theme.m("barre_haut")
        self.setFixedHeight(h)
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        return QSize(1200, theme.m("barre_h") + theme.m("barre_haut"))

    def resizeEvent(self, e):
        self._geo = None
        super().resizeEvent(e)

    def _polices(self, niveau):
        px = theme.m("onglet_px") - (1.5 if niveau >= 3 else 0)       # 13,5 -> 12 px (entier : net partout)
        return (theme.police("texte", px, theme.m("onglet_graisse")),
                theme.police("texte", px, theme.m("onglet_graisse_actif")))

    def _geometrie(self):
        if self._geo is not None:
            return self._geo
        W = self.width()
        haut = theme.m("barre_haut")
        H = theme.m("barre_h")
        marge = theme.m("barre_marge")
        cy = haut + H / 2
        # bloc gauche : logo + nom
        f_nom = theme.police("texte", theme.m("marque_px"), 700)
        logo = theme.m("logo")
        w_nom = QFontMetricsF(f_nom).horizontalAdvance(self.nom_appli)
        gauche = QRectF(marge, cy - logo / 2, logo + 10 + w_nom, logo)
        f_etat = theme.police("texte", theme.m("etat_px"), 500)
        fm_etat = QFontMetricsF(f_etat)
        w_etat_txt = math.ceil(max(fm_etat.horizontalAdvance(t) for t in ETATS + (self.etat_texte,)))
        # repli quand la place manque (fenêtre étroite, 10 onglets) : d'abord les marges intérieures se resserrent
        # (jusqu'à 6 px), puis police -1 px (marges jusqu'à 4 px), puis l'état se réduit à sa pastille, enfin icônes
        # seules (nom en infobulle). Calculé au redimensionnement seulement : rien ne bouge en changeant d'onglet.
        n = len(self.onglets)
        ico = theme.m("onglet_icone")
        cpad = theme.m("capsule_pad")
        cpad_h = cpad + (2 if theme.est_vif() else 0)            # padding 4px 6px du néo-terminal
        ecart = theme.m("capsule_ecart")
        base = theme.m("onglet_pad")
        for niveau, (moins_px, pad_min, etat_complet, avec_texte) in enumerate(
                ((0, 6, True, True), (1, 4, True, True), (1, 4, False, True), (0, 6, False, False))):
            f_n, f_a = self._polices(3 if moins_px else 0)
            fm = QFontMetricsF(f_a)
            gap = theme.m("onglet_gap") - (2 if moins_px else 0)
            nus = [ico + ((gap + math.ceil(fm.horizontalAdvance(o["titre"]))) if avec_texte else 0)
                   for o in self.onglets]
            w_etat = 8 + (8 + w_etat_txt if etat_complet else 0)
            libre_g = gauche.right() + 20
            libre_d = W - marge - w_etat - 20
            place = libre_d - libre_g - ecart * (n - 1) - 2 * cpad_h - sum(nus)
            pad = min(base, math.floor(place / (2 * n)))
            if pad >= pad_min or niveau == 3:
                pad = max(pad, 2)
                break
        largeurs = [w + 2 * pad for w in nus]
        w_caps = sum(largeurs) + ecart * (n - 1) + 2 * cpad_h
        x0 = (W - w_caps) / 2
        if x0 < libre_g or x0 + w_caps > libre_d:
            x0 = libre_g + (libre_d - libre_g - w_caps) / 2
        h_item = theme.m("onglet_h")
        caps = QRectF(x0, cy - h_item / 2 - cpad, w_caps, h_item + 2 * cpad)
        items = []
        x = x0 + cpad_h
        for w in largeurs:
            items.append(QRectF(x, cy - h_item / 2, w, h_item))
            x += w + ecart
        etat = QRectF(W - marge - w_etat, cy - 10, w_etat, 20)
        self._geo = {"niveau": niveau, "gauche": gauche, "logo": logo, "f_nom": f_nom, "caps": caps,
                     "items": items, "pad": pad, "gap": gap, "ico": ico, "texte": avec_texte,
                     "f_n": f_n, "f_a": f_a, "etat": etat, "f_etat": f_etat, "etat_complet": etat_complet}
        return self._geo

    def index_sous(self, pos):
        for i, r in enumerate(self._geometrie()["items"]):
            if r.contains(QPointF(pos)):
                return i
        return -1

    # ------------------------------------------------------------------------------------------- souris / clavier
    def mouseMoveEvent(self, e):
        i = self.index_sous(e.position())
        if i != self._survol:
            self._survol = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            g = self._geometrie()
            if i >= 0 and not g["texte"]:
                QToolTip.showText(e.globalPosition().toPoint(), self.onglets[i]["titre"], self)
            self.update()

    def leaveEvent(self, e):
        if self._survol != -1:
            self._survol = -1
            self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            i = self.index_sous(e.position())
            if i >= 0:
                self.choisir(self.onglets[i]["cle"])

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            n = len(self.onglets)
            i = (self._actif + (1 if k == Qt.Key.Key_Right else -1)) % n
            self.choisir(self.onglets[i]["cle"])
            return
        if not self.traiter_touche(e):
            super().keyPressEvent(e)

    def forcer_survol(self, i):
        """Captures : simule la souris sur l'onglet i (-1 = aucune)."""
        self._survol = i
        self.update()

    # ------------------------------------------------------------------------------------------- dessin
    # Tout ce qui ne bouge pas est en cache, rangé dans la géométrie (perdue au redimensionnement, au changement de
    # thème ou d'état) : le fond (logo, nom, état, capsule) et chaque onglet en 3 états (normal, survolé, actif).
    # Une image d'animation = le fond + le repère + un fondu d'opacité entre deux vignettes par onglet.
    def _pixmap(self, w, h):
        from PySide6.QtGui import QPixmap
        k = self.devicePixelRatioF()
        pm = QPixmap(max(1, int(math.ceil(w * k))), max(1, int(math.ceil(h * k))))
        pm.setDevicePixelRatio(k)
        pm.fill(Qt.GlobalColor.transparent)
        return pm

    def _fond(self, g):
        pm = g.get("cache_fond")
        if pm is not None:
            return pm
        W, H = self.width(), self.height()
        pm = self._pixmap(W, H)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        # fond de la barre (néo-terminal : surface + filet du bas ; pâle : transparent sur le dégradé)
        fond = theme.c("barre_fond")
        if fond.alpha():
            p.fillRect(QRectF(0, 0, W, H), fond)
            p.setPen(QPen(theme.c("barre_bord"), 1))
            p.drawLine(QPointF(0, H - .5), QPointF(W, H - .5))
        # logo (carré arrondi, dégradé accent -> rose) + nom
        gr = g["gauche"]
        lg = g["logo"]
        dg = QLinearGradient(gr.left(), gr.top(), gr.left() + lg, gr.top() + lg)
        dg.setColorAt(0, theme.c("accent"))
        dg.setColorAt(1, theme.c("accent2"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dg)
        p.drawRoundedRect(QRectF(gr.left(), gr.top(), lg, lg), 7, 7)
        p.setFont(g["f_nom"])
        p.setPen(theme.c("texte"))
        p.drawText(QRectF(gr.left() + lg + 10, gr.top() - 4, gr.width(), lg + 8),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.nom_appli)
        # état à droite
        er = g["etat"]
        ton = self.etat_ton if self.etat_ton in ("ok", "attention", "danger", "eteint") else "eteint"
        p.setBrush(theme.c(ton))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(er.left() + 4, er.center().y()), 4, 4)
        if g["etat_complet"]:
            p.setFont(g["f_etat"])
            p.setPen(theme.c("doux"))
            zone = QRectF(er.left() + 16, er.top() - 4, er.width() - 16, er.height() + 8)
            txt = QFontMetricsF(g["f_etat"]).elidedText(self.etat_texte, Qt.TextElideMode.ElideRight, zone.width())
            p.drawText(zone, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, txt)
        # capsule
        caps = g["caps"]
        rc = min(theme.m("capsule_rayon"), caps.height() / 2)
        p.setBrush(theme.c("seg"))
        p.setPen(QPen(theme.c("carte_bord"), 1))
        p.drawRoundedRect(caps.adjusted(.5, .5, -.5, -.5), rc, rc)
        p.end()
        g["cache_fond"] = pm
        return pm

    MARGE_VIGNETTE = 8

    def _vignette(self, g, i, etat, ouv=1.0):
        """Onglet i dessiné seul : etat n (normal) | s (survolé) | a (actif : accent, gras, halo en néo-terminal)."""
        cache = g.setdefault("cache_vign", {})
        cle = (i, etat, ouv)
        pm = cache.get(cle)
        if pm is not None:
            return pm
        o, r = self.onglets[i], g["items"][i]
        mv = self.MARGE_VIGNETTE
        pm = self._pixmap(r.width() + 2 * mv, r.height() + 2 * mv)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        vif = theme.est_vif()
        doux, accent, texte = theme.c("doux"), theme.c("accent"), theme.c("texte")
        if etat == "a":
            coul_txt, coul_ico, lueur = (accent if vif else theme.c("onglet_texte_actif")), accent, (1.0 if vif else 0)
        elif etat == "s":
            coul_txt, coul_ico, lueur = texte, (texte if vif else doux), 0.0
        else:
            coul_txt, coul_ico, lueur = doux, doux, 0.0
        f = g["f_a"] if etat == "a" else g["f_n"]
        fm = QFontMetricsF(f)
        w_txt = fm.horizontalAdvance(o["titre"]) if g["texte"] else 0
        w_grp = g["ico"] + (g["gap"] + w_txt if g["texte"] else 0)
        cx, cy = mv + r.width() / 2, mv + r.height() / 2
        ir = QRectF(cx - w_grp / 2, cy - g["ico"] / 2, g["ico"], g["ico"])
        icones.dessiner(p, ir, o["icone"], coul_ico, ouverture=ouv, lueur=lueur)
        if g["texte"]:
            p.setFont(f)
            p.setPen(coul_txt)
            p.drawText(QRectF(ir.right() + g["gap"], mv, w_txt + 4, r.height()),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, o["titre"])
        p.end()
        cache[cle] = pm
        g.setdefault("texte_droite", {})[i] = (ir.right() + g["gap"] + w_txt - mv, cy - fm.height() / 2 - mv) \
            if g["texte"] else (ir.right() - mv, ir.top() - mv)
        return pm

    def paintEvent(self, ev):
        g = self._geometrie()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.drawPixmap(0, 0, self._fond(g))
        # repère de l'onglet actif (bulle blanche du pâle + trait de 2 px)
        x, w = self._repere_courant(g)
        r0 = g["items"][0]
        rep = QRectF(x, r0.top(), w, r0.height())
        if not theme.est_vif():
            ri = rep.height() / 2
            p.setPen(Qt.PenStyle.NoPen)
            for k, a in ((3, .025), (2, .03), (1, .035)):          # ombre 0 1px 3px rgba(30,40,80,.08)
                p.setBrush(QColor(30, 40, 80, int(255 * a)))
                p.drawRoundedRect(rep.adjusted(-k * .5, -k * .3 + 1, k * .5, k * .5 + 1), ri + k, ri + k)
            p.setBrush(theme.c("onglet_actif_fond"))
            p.setPen(QPen(theme.c("carte_bord"), 1))
            p.drawRoundedRect(rep, ri, ri)
        tl, th, tb = theme.m("trait_l"), theme.m("trait_h"), theme.m("trait_bas")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.c("accent"))
        p.drawRoundedRect(QRectF(rep.center().x() - tl / 2, rep.bottom() - tb - th, tl, th), 1, 1)
        # onglets : fondu d'opacité entre la vignette normale (ou survolée) et la vignette active
        oeil = self.ouverture_oeil()
        i_oeil = self._index_oeil()
        mv = self.MARGE_VIGNETTE
        for i, r in enumerate(g["items"]):
            a = self._a[i]
            ouv = round(oeil * 20) / 20 if i == i_oeil else 1.0       # 21 images de l'œil au plus
            pos = QPointF(r.left() - mv, r.top() - mv)
            repos = "s" if (i == self._survol and i != self._actif) else "n"
            if a < .995:
                p.setOpacity(1 - a)
                p.drawPixmap(pos, self._vignette(g, i, repos, ouv))
            if a > .005:
                p.setOpacity(a)
                p.drawPixmap(pos, self._vignette(g, i, "a", ouv))
            p.setOpacity(1.0)
            # raccourci clavier : petite étiquette au survol seulement
            if i == self._survol and i < 10 and (theme.est_vif() or i != self._actif):
                self._vignette(g, i, "n", ouv)
                xd, yh = g["texte_droite"][i]
                fb = theme.police("texte", 11, 500)
                cle = str((i + 1) % 10)
                bw = QFontMetricsF(fb).horizontalAdvance(cle) + 8 + 2
                br = QRectF(r.left() + xd + 15 - bw, r.top() + yh - 13 + 2, bw, 17)
                p.setPen(QPen(theme.c("bord"), 1))
                p.setBrush(theme.c("badge_fond"))
                p.drawRoundedRect(br.adjusted(.5, .5, -.5, -.5), 4, 4)
                p.setFont(fb)
                p.setPen(theme.c("discret"))
                p.drawText(br, Qt.AlignmentFlag.AlignCenter, cle)
        p.end()
