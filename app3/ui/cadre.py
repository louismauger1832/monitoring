"""Cadre visuel de la fenêtre : la Fenetre de l'appli (app3/fenetre.py) EST un Cadre ; il assemble l'animation complète.

    cadre = Cadre(onglets, on_change=None)
    cadre.ajouter_page(cle, widget, sous_titre="", droite=None)   droite : widget d'en-tête à droite (Actualiser…)
    cadre.aller(cle, anime=True)   SEUL endroit qui change l'onglet : clic, chiffres, Ctrl+chiffre, flèches,
                                   barre.choisir() et cadre.choisir() y arrivent tous (barre.aiguilleur)
    cadre.courant ; cadre.onglet_change (Signal(str)) ; cadre.barre ; cadre.entete ; cadre.pile
    cadre.definir_sous_titre(cle, texte)

Composition (de haut en bas) : BarreOnglets · Entete (titre + sous-titre à gauche, widget de la page à droite) ·
PileAnimee (la page). Fond : dégradés du verre léger (pâle) ou noir uni (néo-terminal), dessinés ici.
La pile occupe toute la largeur jusqu'en bas : chaque page pose elle-même les marges de page (theme.marges_page(),
cartes.Grille le fait), pour que l'ombre des cartes ait la place d'être dessinée sans être rognée.

Animation (une seule horloge, celle de la barre) : le contenu et l'en-tête passent de 45 % à 100 % d'opacité en
remontant de 6 px ; en néo-terminal le titre s'efface puis se retape lettre par lettre, puis un curseur ▍ clignote
(530 ms). Le contenu est photographié UNE fois au début (grab) puis peint en fondu : la vraie page n'est pas
repeinte 15 fois ; elle reprend la main à la fin (souris et clavier normaux).
"""
import math
import struct

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFontMetricsF, QImage, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from . import theme
from .barre import BarreOnglets, borne, sortie_cubique


def progression_contenu(el):
    a = theme.ANIM
    return sortie_cubique(borne((el - a["contenu_debut"]) / a["contenu_duree"]))


# ------------------------------------------------------------------------------------------------ en-tête
class Entete(QWidget):
    """Titre de la page (h1) + sous-titre ; à droite, le widget propre à la page."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.titre = ""
        self.titre_avant = ""
        self.sous = ""
        self._el = 1e9
        self._curseur = True
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.addStretch(1)
        self.droites = QStackedWidget()
        self.droites.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.lay.addWidget(self.droites, 0, Qt.AlignmentFlag.AlignBottom)
        self._vides = {}
        self.clignotement = QTimer(self)
        self.clignotement.setInterval(theme.ANIM["clignote"])
        self.clignotement.timeout.connect(self._clignoter)
        self.curseur_w = Curseur(self)
        self._fenetre_suivie = None
        self._cache_repos = None
        self._pos_curseur = QPointF(0, 0)
        theme.coller(self, self._theme)
        self._theme()

    def _theme(self, *_a):
        self.f_h1 = theme.police("texte", theme.m("h1_px"), theme.m("h1_graisse"))
        self.f_sous = theme.police("texte", theme.m("sous_px"), 500)
        self.h_h1 = theme.m("h1_px") * 1.15                  # h1 line-height 1.15, puis .sous margin-top 3px
        # + remonte_px : pendant le fondu, le texte part 6 px plus bas ; le sous-titre reste entier à chaque image
        self.setFixedHeight(int(math.ceil(self.h_h1 + 3 + theme.m("sous_px") * 1.4 + 1 + theme.ANIM["remonte_px"])))
        self._maj_clignotement()
        self.update()

    # ---- curseur ▍ (néo-terminal) : le seul minuteur au repos, arrêté si la fenêtre est cachée ou réduite
    def _doit_clignoter(self):
        w = self.window()
        return theme.est_vif() and self.isVisible() and not (w is not None and w.isMinimized())

    def _maj_clignotement(self):
        if self._doit_clignoter():
            if not self.clignotement.isActive():
                self._curseur = True
                self.clignotement.start()
        else:
            self.clignotement.stop()

    def showEvent(self, e):
        super().showEvent(e)
        w = self.window()
        if w is not self._fenetre_suivie:
            if self._fenetre_suivie is not None:
                self._fenetre_suivie.removeEventFilter(self)
            self._fenetre_suivie = w
            w.installEventFilter(self)
        self._maj_clignotement()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._maj_clignotement()

    def eventFilter(self, obj, e):
        if obj is self._fenetre_suivie and e.type() in (QEvent.Type.WindowStateChange, QEvent.Type.Hide,
                                                         QEvent.Type.Show):
            self._maj_clignotement()
        return False

    def definir(self, titre, sous, anime=True):
        self.titre_avant = self.titre if anime else titre
        self.titre, self.sous = titre, sous
        self.update()

    def ajouter_droite(self, cle, w):
        if w is None:
            w = QWidget()
        self._vides[cle] = self.droites.addWidget(w)

    def montrer_droite(self, cle):
        if cle in self._vides:
            self.droites.setCurrentIndex(self._vides[cle])

    def poser(self, el):
        self._el = el
        self._curseur = True
        self.clignotement.stop()               # le clignotement repart après la frappe (phase remise à zéro)
        self._maj_clignotement()
        if el < theme.ANIM["duree"]:
            self.curseur_w.hide()              # pendant la frappe, l'en-tête dessine lui-même le curseur
        self.update()

    def _clignoter(self):
        if not self._doit_clignoter():
            self.clignotement.stop()
            return
        if self._el >= theme.ANIM["duree"]:
            self._curseur = not self._curseur
            if self.curseur_w.isVisible():
                self.curseur_w.update()        # D10 : seul le petit widget opaque du curseur est repeint
            else:
                self.update(self._zone_curseur())

    def _zone_curseur(self):
        """Rectangle du curseur ▍ (mémorisé au dernier dessin) : le clignotement ne repeint que lui."""
        r = getattr(self, "_rect_curseur", None)
        return r if r is not None else self.rect()

    def texte_visible(self):
        """Néo-terminal : effacement (60 ms) puis frappe (170 ms) ; pâle : le nouveau titre tout de suite."""
        a = theme.ANIM
        el = self._el
        if not theme.est_vif() or el >= a["effacer"] + a["taper"]:
            return self.titre
        if el < a["effacer"]:
            n = round(len(self.titre_avant) * (1 - el / a["effacer"]))
            return self.titre_avant[:n]
        k = borne((el - a["effacer"]) / a["taper"])
        n = int(-(-len(self.titre) * k // 1))
        return self.titre[:n]

    def _dessiner(self, p, el, curseur):
        """Titre (+ invite ~/ et curseur ▍ en néo-terminal) et sous-titre à l'instant `el` de l'animation.
        Retient la position du curseur (_pos_curseur, _rect_curseur)."""
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        c = progression_contenu(el)
        p.setOpacity(theme.ANIM["opacite_depart"] + (1 - theme.ANIM["opacite_depart"]) * c)
        dy = (1 - c) * theme.ANIM["remonte_px"]
        p.translate(0, dy)
        fm = QFontMetricsF(self.f_h1)
        y_base = (self.h_h1 + fm.ascent() - fm.descent()) / 2
        x = 0.0
        p.setFont(self.f_h1)
        if theme.est_vif():
            p.setPen(theme.c("accent"))
            p.drawText(QPointF(x, y_base), "~/ ")
            x += fm.horizontalAdvance("~/ ")
        txt = self.texte_visible()
        p.setPen(theme.c("texte"))
        p.drawText(QPointF(x, y_base), txt)
        x += fm.horizontalAdvance(txt)
        if theme.est_vif():
            w_c = fm.horizontalAdvance("▍")
            self._pos_curseur = QPointF(x, y_base)
            self._rect_curseur = QRectF(x - 1, dy, w_c + 3, self.h_h1 + 2).toAlignedRect()
            if curseur:
                p.setPen(theme.c("accent"))
                p.drawText(QPointF(x, y_base), "▍")
        # sous-titre
        fs = QFontMetricsF(self.f_sous)
        ys = self.h_h1 + 3 + (theme.m("sous_px") * 1.4 + fs.ascent() - fs.descent()) / 2
        p.setFont(self.f_sous)
        xs = 0.0
        if theme.est_vif():
            p.setPen(theme.c("discret"))
            p.drawText(QPointF(xs, ys), "# ")
            xs += fs.horizontalAdvance("# ")
        p.setPen(theme.c("doux"))
        p.drawText(QPointF(xs, ys), self.sous)

    def _image_repos(self):
        """En-tête au repos SANS le curseur, rendu une fois par (textes, thème, taille) : le clignotement et les
        repeints du fond ne refont pas la mise en forme du texte (règle 4 de barre.py : le repos ne coûte rien)."""
        k = self.devicePixelRatioF()
        cle = (self.titre, self.sous, theme.nom(), theme.compact(), self.width(), self.height(), round(k, 2))
        if self._cache_repos is not None and self._cache_repos[0] == cle:
            _c, pm, self._pos_curseur, self._rect_curseur = self._cache_repos
            return pm
        pm = QPixmap(max(1, int(math.ceil(self.width() * k))), max(1, int(math.ceil(self.height() * k))))
        pm.setDevicePixelRatio(k)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        self._dessiner(p, 1e9, False)
        p.end()
        self._cache_repos = (cle, pm, self._pos_curseur, getattr(self, "_rect_curseur", None))
        return pm

    def paintEvent(self, e):
        p = QPainter(self)
        if self._el >= theme.ANIM["duree"]:
            pm = self._image_repos()
            r = e.rect()
            k = pm.devicePixelRatio()
            p.drawPixmap(QRectF(r), pm, QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k))
            if theme.est_vif():
                self.curseur_w.placer()         # D10 : le curseur au repos est un petit widget opaque à part
            else:
                self.curseur_w.hide()
        else:
            frappe = self._el < theme.ANIM["effacer"] + theme.ANIM["taper"]
            self._dessiner(p, self._el, frappe or self._curseur)
        p.end()


class Curseur(QWidget):
    """D10 (J6) : curseur ▍ du néo-terminal AU REPOS, petit widget OPAQUE posé sur l'en-tête (le fond du néo-terminal
    est uni) : un clignotement (toutes les 530 ms) ne repeint que ces quelques pixels, ni l'en-tête ni la fenêtre
    dessous. Le glyphe est rendu une fois par thème et par taille, puis recopié."""

    def __init__(self, entete):
        super().__init__(entete)
        self.entete = entete
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._image = None
        self.hide()

    def placer(self):
        r = getattr(self.entete, "_rect_curseur", None)
        if r is None or not theme.est_vif():
            self.hide()
            return
        if self.geometry() != r:
            self.setGeometry(r)
            self._image = None
        if not self.isVisible():
            self.show()

    def _glyphe(self):
        k = self.devicePixelRatioF()
        cle = (theme.nom(), self.width(), self.height(), round(k, 2))
        if self._image is None or self._image[0] != cle:
            pm = QPixmap(max(1, int(math.ceil(self.width() * k))), max(1, int(math.ceil(self.height() * k))))
            pm.setDevicePixelRatio(k)
            pm.fill(theme.c("fond"))
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            p.setFont(self.entete.f_h1)
            p.setPen(theme.c("accent"))
            o = self.entete._pos_curseur - QPointF(self.x(), self.y())
            p.drawText(o, "▍")
            p.end()
            self._image = (cle, pm)
        return self._image[1]

    def paintEvent(self, e):
        p = QPainter(self)
        if self.entete._curseur:
            p.drawPixmap(0, 0, self._glyphe())
        else:
            p.fillRect(self.rect(), theme.c("fond"))
        p.end()


# ------------------------------------------------------------------------------------------------ pile animée
class Voile(QWidget):
    """Image du fondu, posée PAR-DESSUS la page pendant l'animation (opaque : la page dessous n'est pas repeinte à
    chaque image ; transparente à la souris). Elle peint le fond de la fenêtre puis la photo de la page."""

    def __init__(self, pile):
        super().__init__(pile)
        self.pile = pile
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, e):
        pile = self.pile
        if pile._photo is None:
            return
        p = QPainter(self)
        fen = self.window()
        if hasattr(fen, "fond_pixmap"):
            o = self.mapTo(fen, QPoint(0, 0))
            p.drawPixmap(QPointF(-o.x(), -o.y()), fen.fond_pixmap())
        else:
            p.fillRect(self.rect(), theme.c("fond"))
        c = progression_contenu(pile._el)
        p.setOpacity(theme.ANIM["opacite_depart"] + (1 - theme.ANIM["opacite_depart"]) * c)
        p.drawPixmap(QPointF(0, pile.decalage()), pile._photo)
        p.end()


class PileAnimee(QWidget):
    """Pile de pages : une seule visible ; au changement, la nouvelle page est montrée en fondu qui remonte.

    Règle (G4, J6) : une page reçoit UN showEvent quand elle devient courante (montrer), et rien d'autre pendant
    l'animation : elle n'est ni cachée ni remontrée pour la photographier. La photo (grab de la page déjà montrée) est
    peinte par un voile posé au-dessus d'elle, retiré à la fin. Les lectures que la page lance à son showEvent
    partent donc une seule fois par changement d'onglet, animé ou non."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pages = {}
        self.courante = None
        self._photo = None
        self._el = 1e9
        self.voile = Voile(self)

    def ajouter(self, cle, w):
        w.setParent(self)
        w.hide()
        self.pages[cle] = w
        if self.courante is None:
            self.courante = cle
            w.setGeometry(self.rect())
            w.show()
        self.voile.raise_()

    def resizeEvent(self, e):
        for w in self.pages.values():
            w.setGeometry(self.rect())
        self.voile.setGeometry(self.rect())
        super().resizeEvent(e)

    def montrer(self, cle):
        """Change de page tout de suite (état), l'apparence suit l'horloge."""
        if cle not in self.pages:
            return
        if self.courante in self.pages and self.courante != cle:
            self.pages[self.courante].hide()
        self.courante = cle
        w = self.pages[cle]
        w.setGeometry(self.rect())
        if w.layout() is not None:
            w.layout().activate()
        w.show()
        self._photo = None

    def poser(self, el):
        self._el = el
        w = self.pages.get(self.courante)
        if w is None:
            return
        if el < theme.ANIM["duree"]:
            if self._photo is None:
                self._photo = w.grab()                 # la page est déjà montrée : ni hide ni show
                self.voile.setGeometry(self.rect())
                self.voile.raise_()
                self.voile.show()
            self.voile.update()
        else:
            self._photo = None
            self.voile.hide()

    def decalage(self):
        """Décalage vertical du contenu (px) à l'instant posé : 6 au départ du fondu, 0 à la fin."""
        return (1 - progression_contenu(self._el)) * theme.ANIM["remonte_px"]


# ------------------------------------------------------------------------------------------------ cadre
BAYER_4 = (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)
_MOTIF = []


def motif_tramage():
    """Tuile 4 × 4 (16 bits par canal) à AJOUTER (composition Plus) à une image 16 bits avant son passage en 8 bits :
    seuils de Bayer de 0 à 15/16 d'un niveau 8 bits. Le passage en 8 bits arrondit : un dégradé qui ne monte que
    de 3 niveaux sur 400 px devient un mélange régulier de points au lieu de 3 bandes. Écrite octet par octet :
    QImage.fill / setPixelColor arrondissent à 8 bits."""
    if not _MOTIF:
        octets = b"".join(struct.pack("<4H", v, v, v, v) for v in (int((b + .5) / 16 * 257) for b in BAYER_4))
        _MOTIF.append(QImage(octets, 4, 4, 32, QImage.Format.Format_RGBA64_Premultiplied).copy())
    return _MOTIF[0]


class Cadre(QWidget):
    onglet_change = Signal(str)

    def __init__(self, onglets, on_change=None, parent=None):
        super().__init__(parent)
        self.barre = BarreOnglets(onglets, None, self)
        self.barre.aiguilleur = self.aller          # toute demande d'onglet passe par aller()
        self.entete = Entete(self)
        self.pile = PileAnimee(self)
        self.sous_titres = {}
        self._fond = None
        self.courant = self.barre.actif()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.barre)
        self.corps = QVBoxLayout()
        self.ligne_entete = QHBoxLayout()
        self.ligne_entete.addWidget(self.entete)
        self.corps.addLayout(self.ligne_entete)
        self.corps.addWidget(self.pile, 1)
        lay.addLayout(self.corps, 1)
        self.barre.horloge.inscrire(self.entete)
        self.barre.horloge.inscrire(self.pile)
        if on_change is not None:
            self.onglet_change.connect(on_change)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        theme.coller(self, self._theme)
        self._theme()
        self.entete.definir(self.barre.titre(self.courant), "", anime=False)

    def _theme(self, *_a):
        self._fond = None
        cote = theme.m("page_cote")
        self.corps.setContentsMargins(0, theme.m("page_haut"), 0, 0)      # pile : toute la largeur, jusqu'en bas
        self.ligne_entete.setContentsMargins(cote, 0, cote, 0)
        self.corps.setSpacing(theme.m("page_gap"))
        self.update()

    def ajouter_page(self, cle, widget, sous_titre="", droite=None):
        self.pile.ajouter(cle, widget)
        self.sous_titres[cle] = sous_titre
        self.entete.ajouter_droite(cle, droite)
        if cle == self.barre.actif():
            self.entete.definir(self.barre.titre(cle), sous_titre, anime=False)
            self.entete.montrer_droite(cle)

    def definir_sous_titre(self, cle, texte):
        self.sous_titres[cle] = texte
        if cle == self.barre.actif():
            self.entete.sous = texte
            self.entete.update()

    def choisir(self, cle, anime=True):
        self.aller(cle, anime)

    def aller(self, cle, anime=True):
        """SEUL endroit qui change l'onglet courant. En-tête et page d'abord, puis la barre lance l'horloge (la
        photo du fondu est prise sur la nouvelle page)."""
        if cle == self.courant or cle not in self.barre.cles():
            return
        self.courant = cle
        self.entete.definir(self.barre.titre(cle), self.sous_titres.get(cle, ""), anime=anime)
        self.entete.montrer_droite(cle)
        self.pile.montrer(cle)
        self.barre.poser_actif(cle, anime)
        self.onglet_change.emit(cle)

    def keyPressEvent(self, e):
        """Touches remontées jusqu'à la fenêtre. Échap (D7, J6) : la page courante annule sa confirmation en cours
        (protocole : méthode `annuler_confirmation()` de la page ; rend True si elle a annulé quelque chose)."""
        if e.key() == Qt.Key.Key_Escape:
            page = self.pile.pages.get(self.courant)
            if page is not None and hasattr(page, "annuler_confirmation") and page.annuler_confirmation():
                e.accept()
                return
        if not self.barre.traiter_touche(e):
            super().keyPressEvent(e)

    def resizeEvent(self, e):
        self._fond = None
        theme.definir_compact(self.height() < theme.HAUTEUR_COMPACT)
        super().resizeEvent(e)

    def _peindre_fond(self):
        """Fond rendu une fois par taille et par thème. Pâle : dégradés calculés en 16 bits par canal puis TRAMÉS
        (matrice de Bayer 4 × 4) au passage en 8 bits : pas de marches visibles dans ces dégradés très doux."""
        W, H = self.width(), self.height()
        ratio = self.devicePixelRatioF()
        if theme.est_vif():
            pm = QPixmap(max(1, int(W * ratio)), max(1, int(H * ratio)))
            pm.setDevicePixelRatio(ratio)
            pm.fill(theme.c("fond"))
        else:
            img = QImage(max(1, int(W * ratio)), max(1, int(H * ratio)), QImage.Format.Format_RGBA64_Premultiplied)
            img.setDevicePixelRatio(ratio)
            img.fill(theme.c("fond"))
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            # radial-gradient(900px 600px at 12% 8%, c1) , (800px 600px at 92% 20%, c2) , (900px 700px at 60% 105%, c3)
            for (rx, ry, cx, cy, jeton) in ((900, 600, .12, .08, "fond_c1"), (800, 600, .92, .20, "fond_c2"),
                                            (900, 700, .60, 1.05, "fond_c3")):
                p.save()
                p.translate(W * cx, H * cy)
                p.scale(rx / ry, 1.0)
                g = QRadialGradient(QPointF(0, 0), ry)
                c0 = theme.c(jeton)
                g.setColorAt(0, c0)
                c1 = QColor(c0)
                c1.setAlphaF(0)
                g.setColorAt(.6, c1)
                g.setColorAt(1, c1)
                p.fillRect(QRectF(-W * 2, -H * 2, W * 4, H * 4), g)
                p.restore()
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            p.fillRect(QRectF(0, 0, W, H), QBrush(motif_tramage()))
            p.end()
            pm = QPixmap.fromImage(img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied))
            pm.setDevicePixelRatio(ratio)
        self._fond = pm

    def fond_pixmap(self):
        """Fond de la fenêtre (rendu une fois par taille et par thème) ; les cartes opaques s'en servent."""
        if self._fond is None or self._fond.size() != self.size() * self.devicePixelRatioF():
            self._peindre_fond()
        return self._fond

    def paintEvent(self, e):
        self.fond_pixmap()
        p = QPainter(self)
        k = self.devicePixelRatioF()
        for r in e.region():                           # seulement les rectangles à repeindre (pas leur englobant)
            p.drawPixmap(r, self._fond, QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k).toRect())
        p.end()
