"""Cartes « bulles » et petits éléments communs (Monitoring 3.0).

Pâle : bulle de verre clair (fond blanc 62 %, bord fin, rayon 20, ombre très douce), titre gris à gauche, étiquette
en pilule à droite. Néo-terminal : cadre fin dont le titre est posé sur le filet du haut (« ── Batterie ──── [ … ] »).

    Carte(titre, etiquette=None)           carte vide ; ajouter le contenu dans carte.corps (QVBoxLayout)
    carte.definir_titre(t) / definir_etiquette(t) / definir_legende([(texte, jeton_couleur)])
    CarteChiffre(titre, etiquette=None)    carte + grand chiffre + détail ; .definir(valeur, unite, detail, ton)
                                           .poser_droite(widget) (anneau…) ; .poser_dessous(widget) (graphique…)
    Chiffre                                grand chiffre + unité à 45 % (Plus Jakarta Sans / JetBrains Mono)
    JaugeBatterie                          anneau (pâle) ou 20 segments (néo-terminal)
    BarreMemoire                           pile utilisée / cache / libre + graduations + légende
    Texte(texte, role, px, graisse)        étiquette de texte qui suit le thème (role = jeton de couleur)
    TexteLeger(texte, role, px, graisse)   même rendu, pour un texte qui change souvent (pas de remise en page)
    Pastille(ton) ; Etiquette(texte, ton) ; Bouton(texte, genre)   genre : "" | primaire | danger
    GrandeIcone(nom)                       grande icône centrée (pages pas encore construites)
    TexteStatut(texte, role)               ligne d'état repeinte seule (« relevé à … »), coupée par « … »
    SousOnglets([(cle, texte)])            LE sous-menu (boutons exclusifs) : Processus, Historique, Batterie
    Legende([(texte, jeton)])              légende « ■ texte » d'un graphique (même dessin que celle des cartes)
    Grille(page=True)                      conteneur en grille (écart du thème, marges de page) qui dessine
                                           l'ombre des cartes (rendue une fois par taille, voir ombre_carte)
"""
import math

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFontMetrics, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from . import icones, theme


# ------------------------------------------------------------------------------------------------ texte
class Texte(QLabel):
    """QLabel qui suit le thème : couleur par jeton (texte, doux, discret, accent, ok_txt…), police par rôle."""

    def __init__(self, texte="", role="texte", px=None, graisse=500, famille="texte", parent=None):
        super().__init__(texte, parent)
        self.role, self.px, self.graisse, self.famille = role, px, graisse, famille
        self.setTextFormat(Qt.TextFormat.PlainText)
        theme.coller(self, self._theme)
        self._theme()

    def definir_role(self, role):
        self.role = role
        self._theme()

    def _theme(self, *_a):
        px = self.px if self.px is not None else theme.m("texte_px")
        if isinstance(px, str):
            px = theme.m(px)
        self.setFont(theme.police(self.famille, px, self.graisse))
        q = theme.c(self.role)
        self.setStyleSheet(f"color: rgba({q.red()},{q.green()},{q.blue()},{q.alpha()}); background: transparent;")


class TexteLeger(QWidget):
    """Ligne de texte qui change souvent (chiffres vivants) : changer le texte ne repeint qu'elle, SANS recalculer la
    mise en page de la carte (un QLabel le fait à chaque setText). Même hauteur qu'un Texte ; coupée par « … »."""

    def __init__(self, texte="", role="texte", px=None, graisse=500, famille="texte", parent=None):
        super().__init__(parent)
        self._t = texte
        self.role, self.px, self.graisse, self.famille = role, px, graisse, famille
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        theme.coller(self, self._theme)
        self._theme()

    def _theme(self, *_a):
        px = self.px if self.px is not None else theme.m("texte_px")
        if isinstance(px, str):
            px = theme.m(px)
        self.f = theme.police(self.famille, px, self.graisse)
        self.fm = QFontMetricsF(self.f)
        self.setFixedHeight(QFontMetrics(self.f).height())
        self.update()

    def text(self):
        return self._t

    def setText(self, t):
        """Ne repeint que ce qui change : de la fin du début commun (« Par fil : ») à la fin du plus long des deux
        textes (texte aligné à gauche et entier ; sinon toute la ligne)."""
        if t == self._t:
            return
        avant, self._t = self._t, t
        fm = self.fm
        fin = max(fm.horizontalAdvance(avant), fm.horizontalAdvance(t))
        if getattr(self, "droite", False) or fin > self.width():
            self.update()
            return
        n = 0
        while n < min(len(avant), len(t)) and avant[n] == t[n]:
            n += 1
        debut = max(0, int(fm.horizontalAdvance(t[:n])) - 3)
        self.update(debut, 0, int(fin) + 3 - debut, self.height())

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self.f)
        p.setPen(theme.c(self.role))
        r = QRectF(self.rect())
        t = self._t if self.fm.horizontalAdvance(self._t) <= r.width() else \
            self.fm.elidedText(self._t, Qt.TextElideMode.ElideRight, r.width())
        p.drawText(r, theme.AL_G, t)
        p.end()


class Pastille(QWidget):
    def __init__(self, ton="ok", parent=None):
        super().__init__(parent)
        self.ton = ton
        self.setFixedSize(8, 8)
        theme.coller(self, lambda *_a: self.update())

    def definir(self, ton):
        self.ton = ton
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.c(self.ton))
        p.drawEllipse(QRectF(0, 0, 8, 8))
        p.end()


class Etiquette(QWidget):
    """Pilule d'état (« En ligne », « Programmé »). Néo-terminal : texte coloré seul."""
    TONS = {"ok": ("ok", "ok_txt"), "attention": ("attention", "att_txt"), "danger": ("danger", "danger_txt"),
            "eteint": ("eteint", "doux"), "neutre": ("bord", "doux")}

    def __init__(self, texte, ton="neutre", parent=None):
        super().__init__(parent)
        self.texte, self.ton = texte, ton
        theme.coller(self, self._theme)
        self._theme()

    def definir(self, texte, ton=None):
        self.texte = texte
        if ton:
            self.ton = ton
        self._theme()

    def _theme(self, *_a):
        self.f = theme.police("texte", 12, 600 if not theme.est_vif() else 500)
        w = QFontMetricsF(self.f).horizontalAdvance(self.texte)
        self.setFixedSize(QSize(int(math.ceil(w + (20 if not theme.est_vif() else 2))), 24))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        base, txt = self.TONS.get(self.ton, self.TONS["neutre"])
        r = QRectF(.5, .5, self.width() - 1, self.height() - 1)
        if not theme.est_vif():
            if self.ton == "neutre" or self.ton == "eteint":
                p.setPen(QPen(theme.c("bord"), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
            else:
                p.setPen(QPen(theme.alpha(theme.c(base), .5), 1))
                p.setBrush(theme.alpha(theme.c(base), .13))
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            coul = theme.c(txt)
        else:
            coul = theme.c("eteint") if self.ton == "eteint" else theme.c(txt)
        p.setFont(self.f)
        p.setPen(coul)
        p.drawText(QRectF(0, 0, self.width(), self.height()), Qt.AlignmentFlag.AlignCenter, self.texte)
        p.end()


def police_bouton():
    """LA police des boutons du thème actif (toute largeur de bouton se calcule avec elle)."""
    return theme.police("texte", theme.m("bouton_px"), 550 if not theme.est_vif() else 500)


def bords_bouton(b=None):
    """Largeur prise par la feuille de style autour du texte du bouton `b` (marges theme.MARGE_BOUTON + 1 px de bord
    de chaque côté). Sans bouton : celle d'un bouton ordinaire."""
    if b is not None and b.property("serre") and theme.est_vif():
        marge = theme.MARGE_BOUTON["serre_vif"]
    elif b is not None and b.property("serre"):
        marge = theme.MARGE_BOUTON[""]
    else:
        g = b.property("genre") if b is not None else ""
        marge = theme.MARGE_BOUTON["danger" if g == "danger" else ""]
    return 2 * marge + 2


_ETAT_THEME = theme._etat
_CHANGEMENT_POLICE = QEvent.Type.FontChange


class GardePolice(object):
    """Mixin des boutons du thème (cartes.Bouton, page_sites.BoutonJour, page_reglages.CaseACocher) : leur police est
    TOUJOURS police_bouton() (C5 v3-v4). La feuille de style remet, à chaque nouveau polish (re-parentage, zone qui
    défile, propriété changée), la police qu'avait le widget à son 1er polish : celle de l'appli, ou celle du thème
    d'AVANT un changement de thème. La garde est au seul endroit où la police peut changer (FontChange). À placer
    AVANT la classe Qt : class X(GardePolice, QPushButton)."""

    def changeEvent(self, e):
        super().changeEvent(e)
        # bascule d'abord (simple lecture) : pendant appliquer(), des milliers d'événements passent ici ; e.type()
        # coûte une conversion d'énumération Python à chaque appel
        if _ETAT_THEME["bascule"] or e.type() != _CHANGEMENT_POLICE:
            return
        f = police_bouton()
        if self.font() != f:
            self.setFont(f)


def _reposer_polices():
    """Fin d'un changement de thème : tout bouton gardé dont la police n'est pas celle du thème la reprend (une
    passe ; la garde s'était tue pendant la bascule)."""
    app = QApplication.instance()
    if app is None:
        return
    f = police_bouton()
    for w in app.allWidgets():
        if isinstance(w, GardePolice) and w.font() != f:
            w.setFont(f)


theme.APRES_BASCULE.append(_reposer_polices)


class Bouton(GardePolice, QPushButton):
    """Bouton du thème (32 px de haut au moins). Néo-terminal : « [ texte ] ».

    Règle (C5 v3) : sa police est TOUJOURS police_bouton() (GardePolice). Sans la garde, la police dépendait de
    l'ordre des fenêtres et les largeurs fixes calculées en 13 px coupaient le texte."""

    def __init__(self, texte, genre="", parent=None):
        super().__init__(parent)
        self.texte = texte
        if genre:
            self.setProperty("genre", genre)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        theme.coller(self, self._theme)
        self._theme()

    def definir_texte(self, t):
        self.texte = t
        self._theme()

    def _theme(self, *_a):
        self.setText(f"[ {self.texte} ]" if theme.est_vif() else self.texte)
        self.updateGeometry()                   # largeur minimale relue (minimumSizeHint) : texte ou genre changé
        self.style().unpolish(self)
        self.style().polish(self)
        # APRÈS le polish (J6) : la feuille de style remet à l'unpolish la police qu'elle avait gardée (celle du
        # thème d'avant) ; posée avant, la police du nouveau thème était perdue (vif écrit en Plus Jakarta Sans)
        self.setFont(police_bouton())

    def minimumSizeHint(self):
        """C5 v5 : jamais plus étroit que son texte, calculé AU MOMENT où la disposition le demande, avec la police,
        le texte et le genre du moment (une seule source : v3 le figeait à la construction, avant que la police du
        thème vif soit chargée, d'où 178 ou 187 px selon le chemin). 84 px au moins pour les boutons ordinaires."""
        s = super().minimumSizeHint()
        # bords du genre ordinaire (les plus larges) sauf choix « serré » : le genre peut changer sans remise en page
        bords = bords_bouton(self) if self.property("serre") else bords_bouton()
        texte = QFontMetrics(self.font()).horizontalAdvance(self.text()) + bords
        return QSize(max(s.width(), texte, 84 if self.property("genre") != "danger" else 0), s.height())


# ------------------------------------------------------------------------------------------------ cartes
# Ombre de la bulle pâle (CSS : 0 1px 2px + 0 10px 28px rgba(40,55,100,.05)). Rendue UNE fois par taille de carte
# et par thème dans un pixmap (cache de la Grille), puis seulement recopiée dans la zone à repeindre.
OMBRE_DY, OMBRE_FLOU = 10, 28                 # décalage vers le bas, flou CSS (écart type = flou / 2)
OMBRE_COTE = OMBRE_FLOU                       # au-delà de 2 écarts types, l'ombre est invisible (< 0,1 %)
OMBRE_HAUT = OMBRE_FLOU - OMBRE_DY
OMBRE_BAS = OMBRE_FLOU + OMBRE_DY


def _phi(x):
    return .5 * (1 + math.erf(x / math.sqrt(2)))


def _profil(longueur, debut, fin, sigma, total):
    """Arrêts d'un dégradé 1D : opacité d'un segment [debut, fin] flouté (gaussienne), sur [0, total]."""
    xs = set()
    for bord in (debut, fin):
        for k in range(-12, 13):
            x = bord + k * 2 * sigma / 12
            if 0 <= x <= total:
                xs.add(round(x, 2))
    xs.update((0.0, float(total)))
    return [(x / total, _phi((x - debut) / sigma) - _phi((x - fin) / sigma)) for x in sorted(xs)]


def ombre_carte(w, h, ratio=1.0):
    """Image de l'ombre d'une carte w × h, de taille (w + 2·OMBRE_COTE) × (h + OMBRE_HAUT + OMBRE_BAS) ; la carte
    elle-même est découpée (son fond translucide ne montre pas l'ombre, comme box-shadow). 16 bits par canal :
    l'opacité ne dépasse pas 0,05, en 8 bits chaque étape l'arrondirait à 1/255 (marches visibles)."""
    from PySide6.QtGui import QImage, QLinearGradient
    om = theme.c("ombre")
    W, H = w + 2 * OMBRE_COTE, h + OMBRE_HAUT + OMBRE_BAS
    img = QImage(max(1, int(math.ceil(W * ratio))), max(1, int(math.ceil(H * ratio))),
                 QImage.Format.Format_RGBA64_Premultiplied)
    img.setDevicePixelRatio(ratio)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    sigma = OMBRE_FLOU / 2
    # grande ombre : flou gaussien d'un rectangle = produit de deux profils 1D (horizontal, puis vertical en
    # DestinationIn) ; exact pour un rectangle, l'arrondi de 20 px est noyé dans un flou de 28 px
    gx = QLinearGradient(0, 0, W, 0)
    for t, a in _profil(W, OMBRE_COTE, OMBRE_COTE + w, sigma, W):
        gx.setColorAt(t, theme.alpha(om, a))
    p.fillRect(QRectF(0, 0, W, H), gx)
    gy = QLinearGradient(0, 0, 0, H)
    noir = QColor(0, 0, 0)
    for t, a in _profil(H, OMBRE_HAUT + OMBRE_DY, OMBRE_HAUT + OMBRE_DY + h, sigma, H):
        gy.setColorAt(t, theme.alpha(noir, a))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    p.fillRect(QRectF(0, 0, W, H), gy)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    # petite ombre nette (0 1px 2px)
    ray = theme.m("carte_rayon")
    carte = QRectF(OMBRE_COTE, OMBRE_HAUT, w, h)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(theme.alpha(om, .9))
    p.drawRoundedRect(carte.adjusted(-.5, .5, .5, 1.5), ray + .5, ray + .5)
    # la carte elle-même : pas d'ombre dessous
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    p.setBrush(QColor(0, 0, 0))
    p.drawRoundedRect(carte.adjusted(.5, .5, -.5, -.5), ray, ray)
    p.end()
    return img


_OMBRES = {}                                    # (w, h, échelle, thème) -> image : partagé par toutes les grilles


def ombre_carte_gardee(w, h, ratio=1.0):
    """ombre_carte, gardée pour toutes les grilles (les vues ont souvent des cartes de mêmes tailles)."""
    cle = (w, h, round(ratio, 2), theme.nom())
    im = _OMBRES.get(cle)
    if im is None:
        if len(_OMBRES) > 64:                       # tailles d'avant un redimensionnement
            _OMBRES.clear()
        im = _OMBRES[cle] = ombre_carte(w, h, ratio)
    return im


class Carte(QWidget):
    """Carte « bulle ». Le titre et l'étiquette sont dessinés ; le contenu va dans self.corps."""

    def __init__(self, titre="", etiquette=None, parent=None):
        super().__init__(parent)
        self.titre = titre
        self.etiquette = etiquette
        self.legende = None
        self._cache_cadre = None
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.corps = QVBoxLayout(self)
        self.corps.setSpacing(theme.m("carte_gap"))
        theme.coller(self, self._theme)
        self._theme()

    def definir_titre(self, t):
        self.titre = t
        self.update()

    def definir_etiquette(self, t):
        self.etiquette = t
        self.update()

    def definir_legende(self, items):
        """items : [(texte, jeton_couleur)] ; remplace l'étiquette (carte « 12 dernières heures »)."""
        self.legende = items
        self.update()

    def hauteur_titre(self):
        return 18 if theme.est_vif() else 20

    def _theme(self, *_a):
        ph, pc = theme.m("carte_pad_h"), theme.m("carte_pad_c")
        haut = ph + self.hauteur_titre() + theme.m("carte_gap")
        bas = ph if not theme.est_vif() else (10 if theme.compact() else 14)
        self.corps.setContentsMargins(pc, haut, pc, bas)
        self.corps.setSpacing(theme.m("carte_gap"))
        self.f_titre = theme.police("texte", theme.m("titre_px"), theme.m("titre_graisse"))
        self.f_tag = theme.police("texte", theme.m("tag_px"), 500 if not theme.est_vif() else 400)
        self.update()

    def _sous_la_carte(self):
        """(fond de la fenêtre, grille) si la carte est posée sur une Grille dans un Cadre : la carte peut alors se
        peindre OPAQUE (fond de la fenêtre + ombres de la grille + son cadre, composés une fois) ; sinon None."""
        g = self.parentWidget()
        fen = self.window()
        if isinstance(g, Grille) and hasattr(fen, "fond_pixmap"):
            return fen, g
        return None

    def paintEvent(self, e):
        """Le cadre (fond, bord, titre, étiquette) est rendu une fois par (taille, thème, textes, place) ; un chiffre
        qui change ne fait que recopier la zone à repeindre. Posée sur une Grille dans le Cadre, la carte compose
        dans ce rendu ce qui est dessous (fond de la fenêtre, ombres) et se déclare opaque : Qt ne repeint plus la
        fenêtre, la pile, la page et la grille sous un chiffre qui change (coût au repos de la Vue d'ensemble)."""
        k = self.devicePixelRatioF()
        dessous = self._sous_la_carte()
        if dessous is not None:
            fen, g = dessous
            o = self.mapTo(fen, QPoint(0, 0))
            ombres = g.ombres()
            place = (o.x(), o.y(), fen.width(), fen.height(), g.generation)
        else:
            place = None
        if self.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent) != (dessous is not None):
            self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, dessous is not None)
        cle = (self.width(), self.height(), round(k, 2), theme.nom(), theme.compact(), self.titre, self.etiquette,
               tuple(self.legende or ()), place)
        if self._cache_cadre is None or self._cache_cadre[0] != cle:
            pm = QPixmap(max(1, int(math.ceil(self.width() * k))), max(1, int(math.ceil(self.height() * k))))
            pm.setDevicePixelRatio(k)
            pm.fill(Qt.GlobalColor.transparent)
            pc = QPainter(pm)
            if dessous is not None:
                pc.drawPixmap(QPointF(-o.x(), -o.y()), fen.fond_pixmap())
                if ombres is not None:
                    pc.drawPixmap(QPointF(-self.x(), -self.y()), ombres)
            self._dessiner_cadre(pc)
            pc.end()
            self._cache_cadre = (cle, pm)
        pm = self._cache_cadre[1]
        p = QPainter(self)
        for r in e.region():                           # rectangles touchés seulement (pas leur englobant)
            p.drawPixmap(QRectF(r), pm, QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k))
        p.end()

    def _dessiner_cadre(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        vif = theme.est_vif()
        W, H = self.width(), self.height()
        pc = theme.m("carte_pad_c")
        th = self.hauteur_titre()
        if not vif:
            ray = theme.m("carte_rayon")
            r = QRectF(.5, .5, W - 1, H - 1)
            p.setBrush(theme.c("carte_fond"))
            p.setPen(QPen(theme.c("carte_bord"), 1))
            p.drawRoundedRect(r, ray, ray)
            ty = theme.m("carte_pad_h")
            # titre
            p.setFont(self.f_titre)
            p.setPen(theme.c("titre_carte"))
            p.drawText(QRectF(pc, ty, W - 2 * pc, th), theme.AL_G,
                       self.titre)
            droite = W - pc
            if self.legende:
                self._legende(p, droite, ty, th)
            elif self.etiquette:
                p.setFont(self.f_tag)
                w = QFontMetricsF(self.f_tag).horizontalAdvance(self.etiquette) + 18
                tr = QRectF(droite - w, ty + th / 2 - 10.5, w, 21)
                p.setBrush(theme.c("verre_fort"))
                p.setPen(QPen(theme.c("carte_bord"), 1))
                p.drawRoundedRect(tr.adjusted(.5, .5, -.5, -.5), 10.5, 10.5)
                p.setPen(theme.c("doux"))
                p.drawText(tr, Qt.AlignmentFlag.AlignCenter, self.etiquette)
        else:
            ligne = th / 2
            bord = theme.c("bord")
            p.fillRect(QRectF(0, ligne, W, H - ligne), theme.c("surface"))
            p.setPen(QPen(bord, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawLine(QPointF(.5, ligne), QPointF(.5, H - .5))
            p.drawLine(QPointF(W - .5, ligne), QPointF(W - .5, H - .5))
            p.drawLine(QPointF(.5, H - .5), QPointF(W - .5, H - .5))
            # ── titre ──────── [ étiquette ] ─
            p.setFont(self.f_titre)
            wt = QFontMetricsF(self.f_titre).horizontalAdvance(self.titre)
            p.drawLine(QPointF(0, ligne + .5), QPointF(12, ligne + .5))
            x = 12 + 8
            p.setPen(theme.c("titre_carte"))
            p.drawText(QRectF(x, 0, wt + 2, th), theme.AL_G, self.titre)
            x += wt + 8
            fin = W
            if self.legende:
                fin = self._legende(p, W - 12, 0, th) - 8
            elif self.etiquette:
                p.setFont(self.f_tag)
                txt = f"[ {self.etiquette} ]"
                w = QFontMetricsF(self.f_tag).horizontalAdvance(txt)
                p.setPen(theme.c("doux"))
                p.drawText(QRectF(W - 12 - w, 0, w + 1, th), theme.AL_G,
                           txt)
                fin = W - 12 - w - 8
            p.setPen(QPen(bord, 1))
            if fin > x:
                p.drawLine(QPointF(x, ligne + .5), QPointF(fin, ligne + .5))

    def _legende(self, p, droite, y, h):
        return dessiner_legende(p, self.legende, droite, y, h)


def dessiner_legende(p, items, droite, y, h):
    """Légende « ■ batterie ■ processeur » alignée à droite ; renvoie l'abscisse de son bord gauche."""
    f = theme.police("texte", 12, 500)
    fm = QFontMetricsF(f)
    p.setFont(f)
    x = droite
    for texte, jeton in reversed(items):
        w = fm.horizontalAdvance(texte)
        x -= w
        p.setPen(theme.c("doux"))
        p.drawText(QRectF(x, y, w + 2, h), theme.AL_G, texte)
        x -= 6 + 8
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.c(jeton))
        p.drawRoundedRect(QRectF(x, y + h / 2 - 4, 8, 8), 0 if theme.est_vif() else 2, 0 if theme.est_vif() else 2)
        x -= 14
    return x + 14


class Legende(QWidget):
    """Légende d'un graphique, posée au-dessus de lui (alignée à droite) : [(texte, jeton_couleur)]."""

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.items = list(items)
        self.setFixedHeight(18)
        theme.coller(self, lambda *_a: self.update())

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        dessiner_legende(p, self.items, self.width(), 0, self.height())
        p.end()


class TexteStatut(TexteLeger):
    """Ligne d'état qui change toutes les 2 s (« relevé à … ») : repeinte seule, sans remise en page de l'onglet
    (un QLabel recalcule toute la page à chaque setText). Largeur prise dans la mise en page (stretch)."""

    def __init__(self, texte="", role="doux", px=12.5, graisse=500, droite=True, parent=None):
        super().__init__(texte, role, px, graisse, "texte", parent)
        self.droite = droite

    def definir_role(self, role):
        if role != self.role:
            self.role = role
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self.f)
        p.setPen(theme.c(self.role))
        r = QRectF(self.rect())
        al = Qt.AlignmentFlag.AlignRight if self.droite else Qt.AlignmentFlag.AlignLeft
        p.drawText(r, al | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetricsF(self.f).elidedText(self._t, Qt.TextElideMode.ElideLeft if self.droite
                                                    else Qt.TextElideMode.ElideRight, r.width()))
        p.end()


class SousOnglets(QWidget):
    """LE sous-menu de l'appli : boutons exclusifs (« Utilisateur · Root · Historique », « 1 h · 6 h · 24 h »,
    « Aperçu · Statistiques »). change(cle) seulement quand le choix change."""
    change = Signal(str)

    def __init__(self, choix, parent=None, courant=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        # D7 (J6) : groupe NON exclusif pour Qt (un groupe exclusif ne laisse Tab entrer que sur le bouton coché) ;
        # l'exclusivité est tenue ici, dans choisir() : Tab passe par chaque choix, Espace / Entrée le choisit.
        self.groupe = QButtonGroup(self)
        self.groupe.setExclusive(False)
        self.boutons = {}
        for cle, texte in choix:
            b = Bouton(texte)
            b.setProperty("serre", True)     # C5 v3 : marges serrées en vif (les crochets font la marge)
            b._theme()
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            b.clicked.connect(lambda _=False, c=cle: self.choisir(c))
            self.groupe.addButton(b)
            self.boutons[cle] = b
            lay.addWidget(b)
        self.courant = courant if courant is not None else choix[0][0]
        self.boutons[self.courant].setChecked(True)

    def choisir(self, cle):
        for k, b in self.boutons.items():
            if b.isChecked() != (k == cle):
                b.setChecked(k == cle)
        if cle != self.courant:
            self.courant = cle
            self.change.emit(cle)


class Chiffre(QWidget):
    """Grand chiffre + unité (45 %, graisse 500, couleur douce), sur une ligne de base commune."""

    def __init__(self, valeur="—", unite="", parent=None):
        super().__init__(parent)
        self.valeur, self.unite, self.ton = valeur, unite, None
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        theme.coller(self, self._theme)
        self._theme()

    def definir(self, valeur, unite=None, ton=None):
        """Nouvelle valeur (0,7 s) : polices gardées, largeur minimale recalculée seulement si le texte change."""
        unite = self.unite if unite is None else unite
        if (valeur, unite, ton) == (self.valeur, self.unite, self.ton):
            return
        texte_change = (valeur, unite) != (self.valeur, self.unite)
        self.valeur, self.unite, self.ton = valeur, unite, ton
        if texte_change:
            w = self._largeur()
            if w > self.minimumWidth():          # la largeur minimale ne fait que grandir (remise à zéro au
                self.setMinimumWidth(w)          # changement de thème) : pas de remise en page à chaque chiffre
        self.update()

    def _largeur(self):
        return int(QFontMetricsF(self.f_v).horizontalAdvance(self.valeur)
                   + QFontMetricsF(self.f_u).horizontalAdvance(self.unite) + 6)

    def _theme(self, *_a):
        px = theme.m("gros_px")
        esp = -3 if theme.est_vif() else -2
        self.f_v = theme.police("chiffres", px, theme.m("gros_graisse"), espacement=esp)
        self.f_u = theme.police("chiffres", px * theme.m("unite_ratio"), 400 if theme.est_vif() else 500)
        self.fm_v = QFontMetricsF(self.f_v)
        self.setFixedHeight(int(math.ceil(px * 1.0 + 2)))
        self.setMinimumWidth(self._largeur())
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        fm = self.fm_v
        base = (self.height() + fm.capHeight()) / 2
        p.setFont(self.f_v)
        p.setPen(theme.c(self.ton) if self.ton else theme.c("texte"))
        p.drawText(QPointF(0, base), self.valeur)
        x = fm.horizontalAdvance(self.valeur) + 3
        if self.unite:
            p.setFont(self.f_u)
            p.setPen(theme.c("doux"))
            p.drawText(QPointF(x, base), self.unite)
        p.end()


class CarteChiffre(Carte):
    """Carte d'indicateur : grand chiffre, détail (13 px), puis un widget dessous (graphique) ou à droite (anneau)."""

    def __init__(self, titre, etiquette=None, parent=None):
        super().__init__(titre, etiquette, parent)
        # Grille : chiffre (ligne 0), écart (ligne 1), légende (ligne 2) ; widget de droite en colonne 1. La légende
        # ne partage sa ligne avec le widget de droite que s'il est assez haut pour descendre jusqu'à elle (anneau du
        # pâle, 64 px) ; à côté du chiffre seulement (jauge à segments du vif, 16 px), elle prend toute la largeur
        # (J6 : « En décha… » coupé à côté d'une jauge qui n'était pas sur sa ligne).
        g = QGridLayout()
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(0)
        g.setColumnStretch(0, 1)
        self.chiffre = Chiffre()
        self.detail = Texte("", "doux", "detail_px", 500)
        self._espace = QWidget()
        g.addWidget(self.chiffre, 0, 0)
        g.addWidget(self._espace, 1, 0)
        g.addWidget(self.detail, 2, 0)
        self._haut = g
        self._droite = None
        self._replacer = QTimer(self)
        self._replacer.setSingleShot(True)
        self._replacer.setInterval(0)
        self._replacer.timeout.connect(self._placer_droite)
        self.corps.addLayout(g)
        self._dessous = None
        theme.coller(self, self._ecarts)
        self._ecarts()

    def _ecarts(self, *_a):
        self._espace.setFixedHeight(theme.m("detail_haut") + (8 if not theme.compact() else 4) - 2)
        if self._droite is not None:
            self._replacer.start()                    # après le changement de taille du widget de droite (thème)

    def _placer_droite(self):
        w, g = self._droite, self._haut
        if w is None:
            return
        g.removeWidget(w)
        g.removeWidget(self.detail)
        haut_chiffre = self.chiffre.minimumHeight() + self._espace.minimumHeight()
        if w.minimumHeight() <= haut_chiffre:
            g.addWidget(w, 0, 1, 1, 1, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
            g.addWidget(self.detail, 2, 0, 1, 2)
        else:
            g.addWidget(w, 0, 1, 3, 1, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
            g.addWidget(self.detail, 2, 0, 1, 1)

    def definir(self, valeur, unite=None, detail=None, ton=None):
        self.chiffre.definir(valeur, unite, ton)
        if detail is not None and self.detail.text() != detail:
            self.detail.setText(detail)

    def poser_droite(self, w):
        self._droite = w
        self._haut.addWidget(w, 0, 1)
        self._placer_droite()

    def poser_dessous(self, w, etirer=1):
        self._dessous = w
        self.corps.addWidget(w, etirer)


# ------------------------------------------------------------------------------------------------ jauges
class JaugeBatterie(QWidget):
    """Pâle : anneau 64 px (trait 6, bout rond). Néo-terminal : 20 segments verts de 16 px."""

    def __init__(self, pct=0, parent=None):
        super().__init__(parent)
        self.pct = pct
        theme.coller(self, self._theme)
        self._theme()

    def definir(self, pct):
        self.pct = pct
        self.update()

    def _theme(self, *_a):
        if theme.est_vif():
            self.setMinimumSize(100, 16)
            self.setMaximumSize(16777215, 16)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        else:
            self.setMinimumSize(64, 64)
            self.setMaximumSize(64, 64)
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.updateGeometry()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pct = max(0, min(100, self.pct or 0))
        if not theme.est_vif():
            r = QRectF(6, 6, 52, 52)
            p.setPen(QPen(theme.c("surface2"), 6))
            p.drawEllipse(r)
            stylo = QPen(theme.c("accent"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(stylo)
            p.drawArc(r, 90 * 16, -int(360 * 16 * pct / 100))
        else:
            n, gap = 20, 3
            w = (self.width() - gap * (n - 1)) / n
            pleins = int(round(pct / 100 * n * 0.98))
            p.setPen(Qt.PenStyle.NoPen)
            for k in range(n):
                p.setBrush(theme.c("ok") if k < pleins else theme.c("surface2"))
                p.drawRect(QRectF(k * (w + gap), 0, w, 16))
        p.end()


class BarreMemoire(QWidget):
    """Pile mémoire : utilisée (accent), cache (accent3), libre ; graduations 0 / milieu / total ; légende."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.utilise, self.cache, self.total = 0.0, 0.0, 1.0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        theme.coller(self, self._theme)
        self._theme()

    def definir(self, utilise_go, cache_go, total_go):
        self.utilise, self.cache, self.total = utilise_go, cache_go, max(.001, total_go)
        self.update()

    def _theme(self, *_a):
        self.setFixedHeight(64 if not theme.est_vif() else 64)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W = self.width()
        vif = theme.est_vif()
        h = 14 if vif else 8
        y = 4
        fu, fc = self.utilise / self.total, (self.utilise + self.cache) / self.total
        if not vif:
            chemin = QPainterPath()
            chemin.addRoundedRect(QRectF(0, y, W, h), 4, 4)
            p.setClipPath(chemin)
            p.fillRect(QRectF(0, y, W, h), theme.c("surface2"))
            p.fillRect(QRectF(0, y, W * fu, h), theme.c("accent"))
            p.fillRect(QRectF(W * fu, y, W * (fc - fu), h), theme.c("accent3"))
            p.setClipping(False)
        else:
            x = 0.0
            while x < W:
                f = (x + 3) / W
                col = theme.c("accent") if f <= fu else theme.c("accent3") if f <= fc else theme.c("surface2")
                p.fillRect(QRectF(x, y, min(6, W - x), h), col)
                x += 8
        f = theme.police("mono", theme.m("axe_px"), 500)
        p.setFont(f)
        p.setPen(theme.c("doux"))
        ya = y + h + 6
        moitie = self.total / 2
        textes = [("0 Go", Qt.AlignmentFlag.AlignLeft), (f"{theme.nombre(moitie, 1)} Go", Qt.AlignmentFlag.AlignHCenter),
                  (f"{theme.nombre(self.total, 1)} Go", Qt.AlignmentFlag.AlignRight)]
        for t, al in textes:
            p.drawText(QRectF(0, ya, W, 16), al | Qt.AlignmentFlag.AlignTop, t)
        # légende
        fl = theme.police("texte", 12, 500)
        p.setFont(fl)
        fm = QFontMetricsF(fl)
        x = 0.0
        yl = ya + 22
        for t, jeton in (("utilisée", "accent"), ("cache", "accent3"), ("libre", "surface2")):
            p.setPen(Qt.PenStyle.NoPen if jeton != "surface2" else QPen(theme.c("bord"), 1))
            p.setBrush(theme.c(jeton))
            p.drawRoundedRect(QRectF(x + .5, yl + 4.5, 7, 7), 0 if vif else 2, 0 if vif else 2)
            p.setPen(theme.c("doux"))
            p.drawText(QRectF(x + 14, yl, 200, 16), theme.AL_G, t)
            x += 14 + fm.horizontalAdvance(t) + 14
        p.end()


# ------------------------------------------------------------------------------------------------ grille
class Grille(QWidget):
    """Conteneur en grille : écart du thème (14 / 10 px en pâle) ; dessine l'ombre des cartes (pâle).

    page=True (défaut) : la grille est la racine d'une page du cadre et pose les marges de page (theme.marges_page) ;
    l'ombre des cartes (28 px de côté) tient dans ces marges au lieu d'être rognée au bord de la grille.

    Coût au repos (un chiffre qui change toutes les 0,7 s repeint la grille sous lui) : les ombres de TOUTES les cartes
    sont composées une fois par disposition (tailles et places des cartes, thème) dans un seul pixmap 8 bits, tramé
    au passage du 16 bits (pas de marches) ; une repeinte ne fait que recopier les rectangles touchés de ce pixmap."""

    def __init__(self, parent=None, page=True):
        super().__init__(parent)
        self.page = page
        self.grille = QGridLayout(self)
        self.grille.setContentsMargins(0, 0, 0, 0)
        self._compo = None            # (clé de disposition, QPixmap des ombres)
        self._a_verifier = False      # un événement a pu changer la disposition : clé à revoir au prochain besoin
        self.generation = 0           # change à chaque nouvelle composition (cartes opaques : leur rendu suit)
        theme.coller(self, self._theme)
        self._theme()

    def _theme(self, *_a):
        g = theme.m("grille_gap")
        self.grille.setHorizontalSpacing(g)
        self.grille.setVerticalSpacing(g)
        self.grille.setContentsMargins(*(theme.marges_page() if self.page else (0, 0, 0, 0)))
        self._compo = None
        self.update()

    def ajouter(self, w, ligne, col, hauteur=1, largeur=1):
        self.grille.addWidget(w, ligne, col, hauteur, largeur)
        w.installEventFilter(self)                    # une carte déplacée, redimensionnée, montrée : ombres à refaire
        return w

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide):
            self._a_verifier = True                   # la disposition a peut-être changé : clé revue au besoin
        return False

    def resizeEvent(self, e):
        self._a_verifier = True
        super().resizeEvent(e)

    def _cle(self):
        geos = [ch.geometry() for ch in self.findChildren(Carte, options=Qt.FindChildOption.FindDirectChildrenOnly)
                if not ch.isHidden()]
        return (round(self.devicePixelRatioF(), 2), theme.nom(), self.width(), self.height(),
                tuple((g.x(), g.y(), g.width(), g.height()) for g in geos)), geos

    def _composer(self, cartes_):
        """Pixmap de toutes les ombres (16 bits, tramé puis 8 bits) pour la disposition courante."""
        from .cadre import motif_tramage
        k = self.devicePixelRatioF()
        img = QImage(max(1, int(math.ceil(self.width() * k))), max(1, int(math.ceil(self.height() * k))),
                     QImage.Format.Format_RGBA64_Premultiplied)
        img.setDevicePixelRatio(k)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        for g in cartes_:
            p.drawImage(QPointF(g.x() - OMBRE_COTE, g.y() - OMBRE_HAUT), ombre_carte_gardee(g.width(), g.height(), k))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.fillRect(QRectF(0, 0, self.width(), self.height()), QBrush(motif_tramage()))
        p.end()
        pm = QPixmap.fromImage(img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied))
        pm.setDevicePixelRatio(k)
        return pm

    def ombres(self):
        """Pixmap des ombres de toutes les cartes (None en néo-terminal : pas d'ombre)."""
        if theme.c("ombre").alpha() == 0:
            return None
        if self._compo is None or self._a_verifier:
            self._a_verifier = False
            cle, geos = self._cle()
            if self._compo is None or self._compo[0] != cle:
                self._compo = (cle, self._composer(geos))
                self.generation += 1
        return self._compo[1]

    def preparer_ombres(self):
        """Compose les ombres d'avance, page encore cachée (même disposition qu'à l'affichage : la grille est mise
        en page) : la première ouverture de la vue n'a plus ce calcul à faire (J6)."""
        chaine, w = [], self
        while w is not None and not w.isWindow():
            chaine.append(w)
            w = w.parentWidget()
        for w in reversed(chaine):                    # de la page vers la grille : chaque niveau mis en page
            if w.layout() is not None:
                w.layout().activate()
        self.ombres()

    def paintEvent(self, e):
        """Recopie seulement les rectangles à repeindre (e.region()) du pixmap des ombres."""
        pm = self.ombres()
        if pm is None:
            return
        k = pm.devicePixelRatio()
        p = QPainter(self)
        for r in e.region():
            p.drawPixmap(QRectF(r), pm, QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k))
        p.end()


class GrandeIcone(QWidget):
    """Grande icône centrée (96 px au plus), en accent ; halo en néo-terminal. Pages pas encore construites."""

    def __init__(self, nom, parent=None):
        super().__init__(parent)
        self.nom = nom
        theme.coller(self, lambda *_a: self.update())

    def paintEvent(self, e):
        p = QPainter(self)
        s = max(1, min(96, self.height() - 10))
        icones.dessiner(p, QRectF((self.width() - s) / 2, (self.height() - s) / 2, s, s), self.nom,
                        theme.c("accent"), lueur=1.0 if theme.est_vif() else 0.0)
        p.end()


# ------------------------------------------------------------------------------------------------ listes
def _stylo_separateur():
    from PySide6.QtGui import QPen as _QPen
    st = _QPen(theme.c("bord"), 1)
    if theme.est_vif():
        st.setStyle(Qt.PenStyle.CustomDashLine)
        st.setDashPattern([3, 3])
    return st


class Lignes(QWidget):
    """Lignes empilées séparées par un filet (plein en pâle, tirets en néo-terminal), hauteur mini du thème.

    colonnes=2 : deux colonnes côte à côte (appareils Tailscale), écart 22 px."""

    def __init__(self, colonnes=1, parent=None):
        super().__init__(parent)
        self.colonnes = colonnes
        self.grille = QGridLayout(self)
        self.grille.setContentsMargins(0, 0, 0, 0)
        self.grille.setHorizontalSpacing(22)
        self.grille.setVerticalSpacing(0)
        self.n = 0
        theme.coller(self, lambda *_a: self.update())

    def ajouter(self, w):
        w.setMinimumHeight(theme.m("ligne_h") - (4 if self.colonnes > 1 else 0))
        self.grille.addWidget(w, self.n // self.colonnes, self.n % self.colonnes)
        self.grille.setRowStretch(self.n // self.colonnes, 1)
        self.n += 1
        return w

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(_stylo_separateur())
        for i in range(self.n):
            if i < self.colonnes:
                continue
            it = self.grille.itemAt(i)
            if it is None or it.widget() is None:
                continue
            g = it.widget().geometry()
            y = g.top() + .5
            p.drawLine(QPointF(g.left(), y), QPointF(g.right() + 1, y))
        p.end()


class Ligne(QWidget):
    """Ligne de liste : pastille · nom + détail · (éléments à droite)."""

    def __init__(self, nom, detail="", ton=None, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        if ton:
            self.pastille = Pastille(ton)
            lay.addWidget(self.pastille)
        tx = QVBoxLayout()
        tx.setSpacing(0)
        tx.setContentsMargins(0, 0, 0, 0)
        self.nom = Texte(nom, "texte", "texte_px", 600)
        self.detail = Texte(detail, "doux", 12.5, 500)
        tx.addStretch(1)
        tx.addWidget(self.nom)
        if detail:
            tx.addWidget(self.detail)
        tx.addStretch(1)
        lay.addLayout(tx, 1)
        self.lay = lay

    def ajouter(self, w):
        self.lay.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
        return w


class TableauSimple(QWidget):
    """Tableau léger : en-têtes doux, lignes de 40 px séparées par un filet ; cellules texte ou widget.

    colonnes : [(titre, alignement "g" | "d", jeton_couleur, graisse)] ; ajouter_ligne([cellule, ...])."""

    def __init__(self, colonnes, parent=None):
        super().__init__(parent)
        self.colonnes = colonnes
        self.grille = QGridLayout(self)
        self.grille.setContentsMargins(0, 0, 0, 0)
        self.grille.setHorizontalSpacing(20)
        self.grille.setVerticalSpacing(0)
        self.lignes = 0
        for k, (titre, al, _j, _g) in enumerate(colonnes):
            t = Texte(titre, "discret" if theme.est_vif() else "doux", 12.5, 500)
            t.setAlignment((Qt.AlignmentFlag.AlignRight if al == "d" else Qt.AlignmentFlag.AlignLeft)
                           | Qt.AlignmentFlag.AlignVCenter)
            t.setMinimumHeight(24)
            self.grille.addWidget(t, 0, k)
        theme.coller(self, lambda *_a: self.update())

    def ajouter_ligne(self, cellules):
        self.lignes += 1
        for k, cel in enumerate(cellules):
            titre, al, jeton, graisse = self.colonnes[k] if k < len(self.colonnes) else ("", "d", "texte", 500)
            if isinstance(cel, str):
                w = Texte(cel, jeton, 13.5, graisse, "mono" if al == "d" else "texte")
                w.setAlignment((Qt.AlignmentFlag.AlignRight if al == "d" else Qt.AlignmentFlag.AlignLeft)
                               | Qt.AlignmentFlag.AlignVCenter)
            else:
                w = cel
            w.setMinimumHeight(theme.m("ligne_h") - 2)
            self.grille.addWidget(w, self.lignes, k,
                                  alignment=(Qt.AlignmentFlag.AlignRight if al == "d" else Qt.AlignmentFlag())
                                  | Qt.AlignmentFlag.AlignVCenter)
            self.grille.setRowStretch(self.lignes, 1)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(_stylo_separateur())
        for r in range(1, self.lignes + 1):
            rect = self.grille.cellRect(r, 0)
            y = rect.top() + .5
            p.drawLine(QPointF(0, y), QPointF(self.width(), y))
        p.end()
